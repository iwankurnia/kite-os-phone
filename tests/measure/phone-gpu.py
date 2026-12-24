#!/usr/bin/python3
# phone-gpu.py: the prototype of SMOOTHER-STREAMING §4 (KiteOS Phone's own
# client). Speaks scrcpy-server itself, as phone-frames.py does, and shows
# the phone's screen in a plain window decoded on the graphics chip with
# GStreamer (appsrc ! h26xparse ! vah26xdec ! waylandsink), then the same
# for the same time with stock scrcpy (software decoding), and prints both
# programs' CPU and the frames they showed.
#   tests/measure/phone-gpu.py [--seconds 20] [--codec h265] [--fps 30]
#                              [--rate 4M] [--max-size 1024] [--sink waylandsink]
#                              [--only gpu|scrcpy] [--display ID]
# Keep something moving on the phone (a video) while it runs: a still screen
# sends no frames. A phone window's app is on its own virtual display (its id
# from `adb shell dumpsys activity activities`, displayId=...). Needs nothing beyond KiteOS's GStreamer (plugins-bad's va,
# python3-gi); one window at a time, closed at the end.
import argparse
import os
import random
import socket
import struct
import subprocess
import sys
import threading
import time

import gi
gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst

TOOLS = "/usr/lib/kite/phone/tools"
ADB = os.path.join(TOOLS, "adb")
SCRCPY = os.path.join(TOOLS, "scrcpy")
SERVER = os.path.join(TOOLS, "scrcpy-server")
VERSION = "5.0.1"
ENV = dict(os.environ, ANDROID_ADB_SERVER_PORT="5039")
TICK = os.sysconf("SC_CLK_TCK")


def adb(serial, *args, check=True, **kw):
    return subprocess.run([ADB] + (["-s", serial] if serial else []) + list(args), env=ENV, check=check,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, **kw)


def recv_exact(sock, n):
    buf = bytearray()
    while len(buf) < n:
        part = sock.recv(n - len(buf))
        if not part:
            raise EOFError("the phone closed the stream")
        buf += part
    return bytes(buf)


def cpu_seconds(pid):
    """user + system CPU of PID and its threads so far, in seconds."""
    with open("/proc/%d/stat" % pid) as f:
        fields = f.read().rsplit(")", 1)[1].split()
    return (int(fields[11]) + int(fields[12])) / TICK


def run_gpu(a, rate):
    scid = random.randrange(1, 0x7FFFFFFF)
    jar = "/data/local/tmp/kitephone-gpu-%08x.jar" % scid
    adb(a.serial, "push", SERVER, jar)
    port = random.randrange(27300, 27400)
    adb(a.serial, "forward", "tcp:%d" % port, "localabstract:scrcpy_%08x" % scid)
    args = ["scid=%08x" % scid, "log_level=info", "audio=false", "control=false",
            "tunnel_forward=true", "video_codec=" + a.codec, "max_fps=%d" % a.fps,
            "video_bit_rate=%d" % rate, "cleanup=true", "max_size=%d" % a.max_size,
            "video_codec_options=priority:int=0,i-frame-interval:int=60,latency:int=1"]
    if a.display is not None:
        args.append("display_id=%d" % a.display)
    server = subprocess.Popen(
        [ADB] + (["-s", a.serial] if a.serial else []) +
        ["shell", "CLASSPATH=" + jar, "app_process", "/", "com.genymobile.scrcpy.Server", VERSION] + args,
        env=ENV, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

    parse = "h264parse" if a.codec == "h264" else "h265parse"
    dec = "vah264dec" if a.codec == "h264" else "vah265dec"
    caps = "video/x-%s,stream-format=byte-stream,alignment=au" % a.codec
    if a.sink == "gtk":
        # as KiteOS Phone's own window would: a GTK 3 window with a GL area
        gi.require_version("Gtk", "3.0")
        sys.argv[1:] = []       # GTK would take --display for an X display's name
        from gi.repository import Gtk
        sink_desc = "glupload ! glcolorconvert ! gtkglsink name=sink sync=false"
    else:
        sink_desc = "%s name=sink sync=false" % a.sink
    pipe = Gst.parse_launch(
        "appsrc name=src is-live=true format=time caps=%s ! %s ! %s name=dec ! %s"
        % (caps, parse, dec, sink_desc))
    if a.sink == "gtk":
        win = Gtk.Window(title="phone-gpu (GTK)")
        win.set_default_size(526, 1024)
        win.add(pipe.get_by_name("sink").get_property("widget"))
        win.show_all()
    src = pipe.get_by_name("src")
    shown = [0]
    sink_pad = pipe.get_by_name("sink").get_static_pad("sink")

    def count(pad, info):
        shown[0] += 1
        return Gst.PadProbeReturn.OK

    sink_pad.add_probe(Gst.PadProbeType.BUFFER, count)
    loop = GLib.MainLoop()
    errors = []

    def on_message(bus, msg):
        if msg.type == Gst.MessageType.ERROR:
            err, dbg = msg.parse_error()
            errors.append("%s (%s)" % (err.message, dbg))
            loop.quit()

    bus = pipe.get_bus()
    bus.add_signal_watch()
    bus.connect("message", on_message)

    sock = None
    received = [0]
    stop = threading.Event()
    try:
        time.sleep(1.5)
        for _ in range(40):
            try:
                sock = socket.create_connection(("127.0.0.1", port), timeout=1)
                if recv_exact(sock, 1) == b"\0":
                    break
            except (OSError, EOFError):
                if sock:
                    sock.close()
                sock = None
                time.sleep(0.1)
        if not sock:
            sys.exit("the server did not answer: " + (server.stdout.read() if server.poll() is not None else ""))
        sock.settimeout(10)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        name = recv_exact(sock, 64).split(b"\0")[0].decode("utf-8", "replace")
        recv_exact(sock, 4)
        print("GPU: phone %s, %s, asked %d fps at %s, %s" % (name, a.codec, a.fps, a.rate, a.sink))
        pipe.set_state(Gst.State.PLAYING)

        def reader():
            config = b""
            first = None
            try:
                while not stop.is_set():
                    head = recv_exact(sock, 12)
                    if head[0] & 0x80:
                        print("picture %dx%d" % struct.unpack(">II", head[4:]))
                        continue
                    pts_flags, size = struct.unpack(">QI", head)
                    data = recv_exact(sock, size)
                    if pts_flags & (1 << 62):       # codec config: goes in front of the next frame
                        config = data
                        continue
                    if config:
                        data, config = config + data, b""
                    pts = (pts_flags & ((1 << 61) - 1)) * 1000      # us -> ns
                    first = pts if first is None else first
                    buf = Gst.Buffer.new_wrapped(data)
                    buf.pts = pts - first
                    received[0] += 1
                    src.emit("push-buffer", buf)
            except (OSError, EOFError) as e:
                if not stop.is_set():
                    errors.append("stream: %s" % e)
            GLib.idle_add(loop.quit)

        threading.Thread(target=reader, daemon=True).start()
        me = os.getpid()
        cpu0, t0 = cpu_seconds(me), time.monotonic()
        GLib.timeout_add(int(a.seconds * 1000), loop.quit)
        loop.run()
        cpu1, t1 = cpu_seconds(me), time.monotonic()
        stop.set()
        caps_out = pipe.get_by_name("dec").get_static_pad("src").get_current_caps()
        print("decoder gives: %s" % (caps_out.to_string()[:160] if caps_out else "nothing"))
    finally:
        pipe.set_state(Gst.State.NULL)
        if sock:
            sock.close()
        server.terminate()
        adb(a.serial, "forward", "--remove", "tcp:%d" % port, check=False)
        adb(a.serial, "shell", "rm", "-f", jar, check=False)

    if errors:
        print("GPU errors: " + "; ".join(errors))
    span = t1 - t0
    print("GPU: %d frames received, %d shown in %.1f s = %.1f fps; CPU %.1f %% of a core (this whole program)"
          % (received[0], shown[0], span, shown[0] / span, 100.0 * (cpu1 - cpu0) / span))


def run_scrcpy(a, rate):
    argv = [SCRCPY, "--no-audio", "--no-control", "--video-codec=" + a.codec, "--max-fps=%d" % a.fps,
            "--video-bit-rate=%d" % rate, "--max-size=%d" % a.max_size, "--print-fps",
            "--window-title=phone-gpu (scrcpy)"]
    if a.serial:
        argv.append("--serial=" + a.serial)
    if a.display is not None:
        argv.append("--display-id=%d" % a.display)
    p = subprocess.Popen(argv, env=ENV, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    fps = []

    def reader():
        for line in p.stdout:
            if "fps" in line and "INFO" in line:
                fps.append(line.strip())

    threading.Thread(target=reader, daemon=True).start()
    time.sleep(4)       # its start: server push, window
    cpu0, t0 = cpu_seconds(p.pid), time.monotonic()
    time.sleep(a.seconds)
    cpu1, t1 = cpu_seconds(p.pid), time.monotonic()
    p.terminate()
    p.wait(10)
    print("scrcpy: CPU %.1f %% of a core; its last fps lines: %s"
          % (100.0 * (cpu1 - cpu0) / (t1 - t0), " | ".join(x.split("INFO:")[-1].strip() for x in fps[-3:])))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--serial")
    ap.add_argument("--seconds", type=float, default=20)
    ap.add_argument("--codec", default="h265", choices=("h264", "h265"))
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--rate", default="4M")
    ap.add_argument("--max-size", type=int, default=1024)
    ap.add_argument("--sink", default="waylandsink", help="waylandsink, glimagesink, or gtk (a GTK 3 window with gtkglsink)")
    ap.add_argument("--only", choices=("gpu", "scrcpy"))
    ap.add_argument("--display", type=int, help="a display id (a phone window's virtual display); default the phone's own screen")
    a = ap.parse_args()
    rate = int(float(a.rate.rstrip("MmKk")) * (1_000_000 if a.rate[-1] in "Mm" else 1000))
    Gst.init(None)
    if a.only != "scrcpy":
        run_gpu(a, rate)
    if a.only != "gpu":
        run_scrcpy(a, rate)


if __name__ == "__main__":
    main()
