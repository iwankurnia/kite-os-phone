#!/usr/bin/python3
"""Time every video frame a phone sends, without decoding or showing it.

Speaks scrcpy-server's protocol directly (the same server KiteOS Phone
pushes), so the figures are the phone's encoder and the link alone: what
arrives at the laptop before any decoding, drawing or compositing.

  phone-frames.py [--serial S] [--seconds 20] [--codec h264|h265]
                  [--fps 30] [--rate 4M] [--max-size 0] [--display ID] [--save FILE]

Uses KiteOS Phone's own adb server (port 5039) and bundled tools. Scroll a
feed on the phone while it runs. Prints:
  - frames a second and Mbit/s,
  - the phone's own frame spacing (from its timestamps): the encoder's pacing,
  - the spacing of arrivals here: pacing after the link,
  - the link delay spread (arrival minus phone time, less the best seen):
    how long frames waited on the way; its tail is what a video buffer hides
    and what shows as stutter without one,
  - frame sizes, key frames included.
--save writes the raw stream (Annex B) for decoding tests.
"""
import argparse
import os
import random
import socket
import struct
import subprocess
import sys
import time

TOOLS = "/usr/lib/kite/phone/tools"
ADB = os.path.join(TOOLS, "adb")
SERVER = os.path.join(TOOLS, "scrcpy-server")
VERSION = "5.0.1"
ENV = dict(os.environ, ANDROID_ADB_SERVER_PORT="5039")


def adb(serial, *args, check=True, **kw):
    cmd = [ADB] + (["-s", serial] if serial else []) + list(args)
    return subprocess.run(cmd, env=ENV, check=check, capture_output=True, text=True, **kw)


def recv_exact(sock, n):
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise EOFError("stream closed")
        buf += chunk
    return bytes(buf)


def pct(values, p):
    if not values:
        return float("nan")
    s = sorted(values)
    return s[min(len(s) - 1, int(round(p / 100.0 * (len(s) - 1))))]


def summary(name, values, unit="ms"):
    if not values:
        return "%-28s (none)" % name
    return "%-28s p50 %6.1f  p90 %6.1f  p99 %6.1f  max %6.1f %s" % (
        name, pct(values, 50), pct(values, 90), pct(values, 99), max(values), unit)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--serial")
    ap.add_argument("--seconds", type=float, default=20)
    ap.add_argument("--codec", default="h264", choices=("h264", "h265"))
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--rate", default="4M")
    ap.add_argument("--max-size", type=int, default=0)
    ap.add_argument("--display", type=int, help="a display id (a phone window's virtual display); default the phone's own screen")
    ap.add_argument("--save")
    a = ap.parse_args()

    rate = int(float(a.rate.rstrip("MmKk")) * (1_000_000 if a.rate[-1] in "Mm" else 1000))
    scid = random.randrange(1, 0x7FFFFFFF)
    jar = "/data/local/tmp/kitephone-probe-%08x.jar" % scid
    adb(a.serial, "push", SERVER, jar)
    port = random.randrange(27300, 27400)
    adb(a.serial, "forward", "tcp:%d" % port, "localabstract:scrcpy_%08x" % scid)
    args = ["scid=%08x" % scid, "log_level=info", "audio=false", "control=false",
            "tunnel_forward=true", "video_codec=" + a.codec, "max_fps=%d" % a.fps,
            "video_bit_rate=%d" % rate, "cleanup=true",
            "video_codec_options=priority:int=0,i-frame-interval:int=60,latency:int=1"]
    if a.display is not None:
        args.append("display_id=%d" % a.display)
    if a.max_size:
        args.append("max_size=%d" % a.max_size)
    server = subprocess.Popen(
        [ADB] + (["-s", a.serial] if a.serial else []) +
        ["shell", "CLASSPATH=" + jar, "app_process", "/", "com.genymobile.scrcpy.Server", VERSION] + args,
        env=ENV, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    sock = None
    try:
        time.sleep(1.5)     # the server's start; a connection before it listens can hang in adb
        for _ in range(40):
            try:
                sock = socket.create_connection(("127.0.0.1", port), timeout=1)
                if recv_exact(sock, 1) == b"\0":      # the dummy byte: the server is there
                    break
            except (OSError, EOFError):
                if sock:
                    sock.close()
                sock = None
                time.sleep(0.1)
        if not sock:
            sys.exit("the server did not answer: " + (server.stdout.read() if server.poll() is not None else ""))
        sock.settimeout(10)     # a still screen sends nothing: give up after 10 s of that
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        name = recv_exact(sock, 64).split(b"\0")[0].decode("utf-8", "replace")
        recv_exact(sock, 4)     # the codec id; then 12-byte headers, sessions and media
        print("phone %s, %s, asked %d fps at %s" % (name, a.codec, a.fps, a.rate))
        out = open(a.save, "wb") if a.save else None

        frames = []     # (arrival s, pts us, size, key)
        start = time.monotonic()
        while time.monotonic() - start < a.seconds:
            head = recv_exact(sock, 12)
            if head[0] & 0x80:      # a session packet (scrcpy 3+): the picture's size, no data
                print("picture %dx%d" % struct.unpack(">II", head[4:]))
                continue
            pts_flags, size = struct.unpack(">QI", head)
            data = recv_exact(sock, size)
            now = time.monotonic()
            if out:
                out.write(data)
            if pts_flags & (1 << 62):           # codec config, not a frame
                continue
            key = bool(pts_flags & (1 << 61))
            pts = pts_flags & ((1 << 61) - 1)
            frames.append((now, pts, size, key))
        if out:
            out.close()
    finally:
        if sock:
            sock.close()
        server.terminate()
        adb(a.serial, "forward", "--remove", "tcp:%d" % port, check=False)
        adb(a.serial, "shell", "rm", "-f", jar, check=False)

    if len(frames) < 3:
        sys.exit("too few frames (%d): was the phone's screen changing?" % len(frames))
    span = frames[-1][0] - frames[0][0]
    total = sum(f[2] for f in frames)
    arr = [(b[0] - a_[0]) * 1000 for a_, b in zip(frames, frames[1:])]
    enc = [(b[1] - a_[1]) / 1000.0 for a_, b in zip(frames, frames[1:])]
    lag = [f[0] * 1000 - f[1] / 1000.0 for f in frames]
    best = min(lag)
    delay = [x - best for x in lag]
    keys = [f[2] for f in frames if f[3]]
    print("%d frames in %.1f s = %.1f fps, %.2f Mbit/s" % (len(frames), span, (len(frames) - 1) / span,
                                                         total * 8 / span / 1e6))
    print(summary("phone frame spacing", enc))
    print(summary("arrival spacing here", arr))
    print(summary("link delay over best", delay))
    print(summary("frame size", [f[2] / 1024.0 for f in frames], "KiB"))
    print("key frames: %d, largest %.0f KiB" % (len(keys), max(keys) / 1024.0 if keys else 0))
    late = sum(1 for d in delay if d > 50)
    print("frames held up > 50 ms on the way: %d (%.1f %%)" % (late, 100.0 * late / len(delay)))
    gaps = sum(1 for x in arr if x > 1000.0 / a.fps * 2)
    print("arrival gaps over two frame times: %d" % gaps)


if __name__ == "__main__":
    main()
