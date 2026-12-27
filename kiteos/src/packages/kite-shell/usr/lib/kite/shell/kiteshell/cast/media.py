"""The picture and sound path while casting:

    wf-recorder (screen copy, H.264 encode, AAC) -> MPEG-TS on a pipe
      -> GStreamer in this process: tsdemux -> h264parse / aacparse
      -> mpegtsmux (video PID 0x1011, audio PID 0x1100, as WFD asks)
      -> rtpmp2tpay -> udpsink to the display

The re-mux sets the PIDs Wi-Fi Display needs without encoding again.
wf-recorder copies the screen straight from Wayfire (wlr-screencopy), so no
portal and no "screen is being shared" sign. It is run with -D (a copy at
every frame, not only on damage): with damage tracking a still screen sends
no frames at all, and displays then show nothing or drop the connection.

Encoders, tried in this order until one starts (the winner is remembered
in $XDG_RUNTIME_DIR/kite/cast-encoder until the next start-up):
  vaapi-cbr   h264_vaapi, constant bitrate (needs the GPU's bitrate
              control; Intel's needs the HuC firmware for it)
  vaapi-cqp   h264_vaapi, constant quality (every VA-API driver has it;
              Intel's iHD offers only this when the HuC firmware is not
              in use, as on the Tiger Lake this was built on)
  x264        libx264 ultrafast/zerolatency on the processor
All Constrained Baseline (no CABAC, no B-frames, one slice), a key frame
every second, colour scaled on the GPU with VA-API.

`TestSource` stands in for wf-recorder in tests: GStreamer's test picture
encoded to MPEG-TS, so no compositor is needed.
"""
import json
import os
import signal
import socket
import subprocess

BITRATE = 4000000            # bit/s: Wi-Fi Direct shares the radio with the normal Wi-Fi
# Constant quality has no bitrate cap. Measured at 1080p30 on an Intel
# Tiger Lake (iHD, 2026-12-21): a still desktop 0.14 Mbit/s; colour bars
# scrolling across a 1280x720 window, a hard case, 9.1 Mbit/s at QP 28,
# 7.6 at 32, 6.2 at 35. 32 keeps text sharp and stays within what a Wi-Fi
# Direct link carries beside the normal Wi-Fi.
CQP = 32
START_TIMEOUT = 6            # seconds for wf-recorder to send its first bytes
ENCODERS = ("vaapi-cbr", "vaapi-cqp", "x264")
VIDEO_PID, AUDIO_PID = 0x1011, 0x1100


def level_for(width, height):
    """The H.264 level our stream needs (fps 30 or 60 at these sizes)."""
    return "4" if width * height > 1280 * 720 else "3.1"


def letterbox(src_w, src_h, dst_w, dst_h):
    """(w, h, x, y): the picture scaled to fit DST keeping its shape, and
    where it sits; even numbers (4:2:0 colour)."""
    if src_w <= 0 or src_h <= 0:
        return dst_w, dst_h, 0, 0
    scale = min(dst_w / src_w, dst_h / src_h)
    w = min(dst_w, int(round(src_w * scale / 2.0)) * 2)
    h = min(dst_h, int(round(src_h * scale / 2.0)) * 2)
    x = ((dst_w - w) // 2) & ~1
    y = ((dst_h - h) // 2) & ~1
    return w, h, x, y


def video_filter(encoder, src, dst):
    """wf-recorder's -F for ENCODER, scaling SRC (w, h) into DST (w, h)
    with black bars as needed. Limited range (tv): what displays expect."""
    dw, dh = dst
    w, h, x, y = letterbox(src[0], src[1], dw, dh)
    if encoder.startswith("vaapi"):
        f = "scale_vaapi=w=%d:h=%d:format=nv12:out_range=tv" % (w, h)
        if (w, h) != (dw, dh):
            f += ",pad_vaapi=w=%d:h=%d:x=%d:y=%d" % (dw, dh, x, y)
        return f
    f = "scale=%d:%d:flags=fast_bilinear:out_color_matrix=bt709:out_range=tv" % (w, h)
    if (w, h) != (dw, dh):
        f += ",pad=%d:%d:%d:%d" % (dw, dh, x, y)
    return f + ",format=yuv420p"


def codec_params(encoder, width, height, fps, bitrate=BITRATE):
    """The -c and -p arguments for ENCODER."""
    level = level_for(width, height)
    gop = str(int(fps))
    if encoder == "x264":
        args = ["-c", "libx264"]          # (not "-x yuv420p": wf-recorder then keeps the full range, too bright on the screen)
        args += [w for name in ("colorspace=bt709", "color_range=tv") for w in ("-p", name)]
        params = [("preset", "ultrafast"), ("tune", "zerolatency"), ("profile", "baseline"), ("level", level),
                  ("g", gop), ("b", str(bitrate)), ("maxrate", str(bitrate)), ("bufsize", str(bitrate // 2))]
    else:
        args = ["-c", "h264_vaapi"]
        params = [("profile", "constrained_baseline"), ("coder", "cavlc"), ("level", level), ("g", gop)]
        if encoder == "vaapi-cbr":
            params += [("rc_mode", "CBR"), ("b", str(bitrate)), ("maxrate", str(bitrate)),
                       ("bufsize", str(bitrate // 2))]
        else:
            params += [("rc_mode", "CQP"), ("qp", str(CQP))]
    for key, value in params:
        args += ["-p", "%s=%s" % (key, value)]
    return args


def recorder_command(output, encoder, src, dst, fps, target, audio_device=None, audio_backend="pulse"):
    """The wf-recorder command: capture OUTPUT (a compositor output name),
    encode with ENCODER at DST size and FPS constant frames a second, and
    write MPEG-TS to TARGET ("pipe:N" for file descriptor N)."""
    cmd = ["wf-recorder", "-o", output, "-D", "-r", str(int(fps)), "-b", "0"]
    cmd += codec_params(encoder, dst[0], dst[1], fps)
    cmd += ["-F", video_filter(encoder, src, dst)]
    if audio_device:
        cmd += ["-a%s" % audio_device, "--audio-backend=%s" % audio_backend, "-C", "aac", "-R", "48000"]
    cmd += ["-m", "mpegts", "-y", "-f", target]
    return cmd


def encoder_cache_path():
    run = os.environ.get("XDG_RUNTIME_DIR") or "/tmp"
    return os.path.join(run, "kite", "cast-encoder")


def read_encoder_cache(path=None):
    try:
        with open(path or encoder_cache_path(), encoding="utf-8") as f:
            name = json.load(f).get("encoder")
        return name if name in ENCODERS else None
    except (OSError, ValueError, AttributeError):
        return None


def write_encoder_cache(name, path=None):
    path = path or encoder_cache_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"encoder": name}, f)
    except OSError:
        pass


def encoder_order(cached=None):
    """ENCODERS with the remembered one first."""
    if cached in ENCODERS:
        return (cached,) + tuple(e for e in ENCODERS if e != cached)
    return ENCODERS


WATCH_MS = 1000                 # while a cast runs: is what comes in also sent?
STUCK_LOOKS = 2                 # that many looks in which it was not: the sound is given up
NO_PICTURE_MS = 6000            # not one picture that long: the cast ends and says so


def free_udp_port():
    """A UDP port nobody uses now: our RTP leaves from it."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.bind(("0.0.0.0", 0))
        return s.getsockname()[1]
    finally:
        s.close()


def pipeline_description(host, port, bind_port, audio):
    """The re-mux and RTP pipeline (for the log and tests; the elements are
    linked by Sender, as tsdemux's pads appear only at run time)."""
    parts = ["fdsrc ! tsdemux", "video: queue ! h264parse config-interval=-1 ! mux.sink_%d" % VIDEO_PID]
    if audio:
        parts.append("audio: queue ! aacparse ! mux.sink_%d" % AUDIO_PID)
    parts.append("mpegtsmux name=mux alignment=7 ! rtpmp2tpay ssrc=1 perfect-rtptime=false ! "
                 "udpsink host=%s port=%d bind-port=%d sync=false" % (host, port, bind_port))
    return "; ".join(parts)


# ----------------------------------------------------------------- run --
class Sender:
    """GStreamer: MPEG-TS from a file descriptor, re-muxed to the WFD PIDs,
    sent as RTP. on_error(text) and on_data() (first TS bytes) are called
    in the GLib main loop. CONTINUE carries the RTP sequence number and time
    stamp over from an earlier sender, so a projection-mode change does not
    look like a new stream to the display."""

    def __init__(self, fd, host, port, bind_port, audio, on_error, on_data=None, continue_from=None, log=None):
        import gi
        gi.require_version("Gst", "1.0")
        from gi.repository import GLib, Gst
        Gst.init(None)
        self.Gst, self.GLib = Gst, GLib
        self.log = log or (lambda text: None)
        self.on_error, self.on_data = on_error, on_data
        self.audio = audio
        self.started = False
        self.pipeline = Gst.Pipeline.new("kite-cast")
        make = Gst.ElementFactory.make
        self.src = make("fdsrc", None)
        self.src.set_property("fd", fd)
        self.demux = make("tsdemux", None)
        self.mux = make("mpegtsmux", None)
        self.mux.set_property("alignment", 7)
        self.pay = make("rtpmp2tpay", None)
        self.pay.set_property("ssrc", 1)
        self.pay.set_property("perfect-rtptime", False)
        if continue_from:
            seq, ts = continue_from
            self.pay.set_property("seqnum-offset", (seq + 1) & 0xFFFF)
            self.pay.set_property("timestamp-offset", (ts + 3000) & 0xFFFFFFFF)
        self.sink = make("udpsink", None)
        self.sink.set_property("host", host)
        self.sink.set_property("port", int(port))
        self.sink.set_property("bind-port", int(bind_port))
        self.sink.set_property("sync", False)
        self.sink.set_property("async", False)
        for e in (self.src, self.demux, self.mux, self.pay, self.sink):
            if e is None:
                raise RuntimeError("a GStreamer element is missing")
            self.pipeline.add(e)
        self.src.link(self.demux)
        self.mux.link(self.pay)
        # Both places in the muxer before anything flows. One asked for when its stream turned up came
        # too late when the sound was first: the stream went out with a list of contents (PMT) that
        # named the sound only, and the display showed no picture.
        self.sound, self.watch = None, 0            # (the sound's last pad, its place in the muxer) while it is sent
        self.seen, self.last, self.stuck, self.idle = {"picture": 0, "sent": 0}, (0, 0), 0, 0
        self.pay.get_static_pad("sink").add_probe(Gst.PadProbeType.BUFFER | Gst.PadProbeType.BUFFER_LIST, self._count, "sent")
        self.places = {pid: self._place(pid) for pid in [VIDEO_PID] + ([AUDIO_PID] if audio else [])}
        self.demux.connect("no-more-pads", self._no_more_pads)
        self.pay.link(self.sink)
        self.demux.connect("pad-added", self._pad_added)
        self.src.get_static_pad("src").add_probe(Gst.PadProbeType.BUFFER, self._first_buffer)
        bus = self.pipeline.get_bus()
        bus.add_signal_watch()
        self.bus_handler = bus.connect("message", self._message)

    def start(self):
        self.pipeline.set_state(self.Gst.State.PLAYING)
        self.watch = self.GLib.timeout_add(WATCH_MS, self._look)

    # The muxer sends a moment only when each stream has something for it: a sound that was promised and
    # does not come, comes late or stops (headphones pulled out) held the picture up for good.
    def _count(self, _pad, _info, what):
        self.seen[what] += 1
        return self.Gst.PadProbeReturn.OK

    def _look(self):
        """Every second while a cast runs: does what comes in also go out?"""
        came, went = self.seen["picture"], self.seen["sent"]
        if came != self.last[0] and went == self.last[1]:
            self.stuck += 1
        elif went != self.last[1]:
            self.stuck = 0
        self.idle = self.idle + 1 if came == 0 else 0
        self.last = (came, went)
        if self.stuck >= STUCK_LOOKS and self.sound is not None:
            self.stuck = 0
            self.log("the sound stands still: the picture goes on without it")
            self._drop_sound()
        elif self.idle * WATCH_MS >= NO_PICTURE_MS:
            self.watch = 0
            self.on_error("the screen capture sent no picture")
            return False
        return True

    def _drop_sound(self):
        """The sound's place in the muxer is given back, and what may still come goes nowhere."""
        out, target = self.sound
        self.sound = None
        out.unlink(target)
        self.mux.release_request_pad(target)
        away = self.Gst.ElementFactory.make("fakesink", None)
        away.set_property("sync", False)
        away.set_property("async", False)
        self.pipeline.add(away)
        out.link(away.get_static_pad("sink"))
        away.sync_state_with_parent()

    def _first_buffer(self, _pad, _info):
        if not self.started:
            self.started = True
            if self.on_data:
                self.GLib.idle_add(lambda: self.on_data() and False)
        return self.Gst.PadProbeReturn.REMOVE

    def _place(self, pid):
        ask = getattr(self.mux, "request_pad_simple", None) or self.mux.get_request_pad
        return ask("sink_%d" % pid)

    def _no_more_pads(self, _demux):
        """The recorder has all its streams: a place that nobody took (no sound after all) would keep the muxer waiting."""
        for pid in [p for p in self.places if p != VIDEO_PID]:
            target = self.places.pop(pid)
            if target is not None:
                self.mux.release_request_pad(target)

    def _pad_added(self, _demux, pad):
        Gst = self.Gst
        caps = pad.get_current_caps() or pad.query_caps(None)
        name = caps.get_structure(0).get_name() if caps and caps.get_size() else ""
        if name == "video/x-h264":
            chain = ["queue", "h264parse"]
            mux_pad = VIDEO_PID
        elif name.startswith("audio/mpeg") and self.audio:
            chain = ["queue", "aacparse"]
            mux_pad = AUDIO_PID
        else:
            chain, mux_pad = ["fakesink"], None
        target = self.places.pop(mux_pad, None) if mux_pad else None
        if mux_pad and target is None:
            # tsdemux announced a second stream of that kind (seen once in the tests; linking it crashed
            # the process), or the muxer has no place for it. The first stream keeps its place.
            chain, mux_pad = ["fakesink"], None
        elements = []
        for kind in chain:
            e = Gst.ElementFactory.make(kind, None)
            if kind == "h264parse":
                e.set_property("config-interval", -1)
            if kind == "fakesink":
                e.set_property("sync", False)
                e.set_property("async", False)
            if kind == "queue" and mux_pad == VIDEO_PID:
                # room for the seconds until a sound that stands still is given up; the recorder writes
                # both into one pipe, so a full queue here would hold the sound up as well
                e.set_property("max-size-time", 0)
                e.set_property("max-size-buffers", 0)
                e.set_property("max-size-bytes", 32 << 20)
            self.pipeline.add(e)
            elements.append(e)
        for a, b in zip(elements, elements[1:]):
            a.link(b)
        if target is not None:
            elements[-1].get_static_pad("src").link(target)
            if mux_pad == AUDIO_PID:
                self.sound = (elements[-1].get_static_pad("src"), target)
            else:
                pad.add_probe(Gst.PadProbeType.BUFFER, self._count, "picture")
        for e in elements:
            e.sync_state_with_parent()
        pad.link(elements[0].get_static_pad("sink"))
        self.log("stream %s -> %s" % (name or "?", "sink_%d" % mux_pad if mux_pad else "dropped"))

    def _message(self, _bus, msg):
        Gst = self.Gst
        if msg.type == Gst.MessageType.ERROR:
            err, debug = msg.parse_error()
            self.log("GStreamer: %s (%s)" % (err.message, debug))
            self.on_error(err.message)
        elif msg.type == Gst.MessageType.EOS:
            self.on_error("the picture stopped")

    def position(self):
        """(last RTP sequence number, last RTP time stamp), to carry on."""
        try:
            return self.pay.get_property("seqnum"), self.pay.get_property("timestamp")
        except TypeError:
            return None

    def stop(self):
        if self.watch:
            self.GLib.source_remove(self.watch)
            self.watch = 0
        bus = self.pipeline.get_bus()
        if self.bus_handler:
            bus.disconnect(self.bus_handler)
            self.bus_handler = None
            bus.remove_signal_watch()
        self.pipeline.set_state(self.Gst.State.NULL)


class RecorderSource:
    """wf-recorder writing MPEG-TS into a pipe. on_exit(code, stderr_tail)
    is called in the main loop when it ends by itself."""

    def __init__(self, command_for_target, on_exit, log=None):
        self.command_for_target = command_for_target
        self.on_exit = on_exit
        self.log = log or (lambda text: None)
        self.proc = None
        self.watch = None
        self.err_path = None
        self.stopping = False

    def start(self, write_fd):
        from gi.repository import GLib
        cmd = self.command_for_target("pipe:%d" % write_fd)
        self.log("run: %s" % " ".join(cmd))
        run = os.environ.get("XDG_RUNTIME_DIR") or "/tmp"
        self.err_path = os.path.join(run, "kite", "cast-recorder-%d.log" % os.getpid())
        os.makedirs(os.path.dirname(self.err_path), exist_ok=True)
        err = open(self.err_path, "w")
        try:
            # stdout to /dev/null: wf-recorder prints "selected region" there.
            self.proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err,
                                         pass_fds=(write_fd,), start_new_session=True)
        finally:
            err.close()
        self.watch = GLib.child_watch_add(GLib.PRIORITY_DEFAULT, self.proc.pid, self._exited)

    def tail(self, lines=6):
        try:
            with open(self.err_path, encoding="utf-8", errors="replace") as f:
                text = [x for x in f.read().splitlines() if x.strip() and not x.startswith("Setting codec option")]
            return "\n".join(text[-lines:])
        except (OSError, TypeError):
            return ""

    def _exited(self, _pid, status):
        self.watch = None
        code = os.waitstatus_to_exitcode(status) if hasattr(os, "waitstatus_to_exitcode") else status
        if self.proc is not None:
            self.proc.returncode = code
        if not self.stopping:
            self.on_exit(code, self.tail())

    def pid(self):
        return self.proc.pid if self.proc else None

    def stop(self, wait=3.0):
        """SIGINT (wf-recorder finishes its file), SIGKILL after WAIT."""
        self.stopping = True
        if self.watch:
            from gi.repository import GLib
            GLib.source_remove(self.watch)
            self.watch = None
        if self.proc is None:
            return
        if self.proc.returncode is None:
            try:
                os.killpg(self.proc.pid, signal.SIGINT)
                self.proc.wait(timeout=wait)
            except subprocess.TimeoutExpired:
                os.killpg(self.proc.pid, signal.SIGKILL)
                self.proc.wait()
            except (ProcessLookupError, ChildProcessError):
                pass
        if self.err_path:
            try:
                os.unlink(self.err_path)
            except OSError:
                pass


class TestSource:
    """Stands in for wf-recorder: the GStreamer test picture (moving ball)
    and a test tone, encoded with x264/AAC and muxed to MPEG-TS the way
    wf-recorder's libavformat does, into the same pipe."""

    def __init__(self, width, height, fps=30, audio=True, on_exit=None, log=None):
        self.width, self.height, self.fps, self.audio = width, height, fps, audio
        self.on_exit = on_exit or (lambda code, tail: None)
        self.pipeline = None
        self.fd = None

    def start(self, write_fd):
        self.fd = os.dup(write_fd)          # the caller closes its own copy, as for a child
        write_fd = self.fd
        import gi
        gi.require_version("Gst", "1.0")
        from gi.repository import Gst
        Gst.init(None)
        desc = ("videotestsrc is-live=true pattern=ball ! video/x-raw,width=%d,height=%d,framerate=%d/1 ! "
                "x264enc tune=zerolatency speed-preset=ultrafast key-int-max=%d bframes=0 ! "
                "video/x-h264,profile=constrained-baseline ! mpegtsmux name=m ! fdsink fd=%d sync=false"
                % (self.width, self.height, self.fps, self.fps, write_fd))
        if self.audio:
            desc += " audiotestsrc is-live=true wave=sine ! audio/x-raw,rate=48000,channels=2 ! avenc_aac ! aacparse ! m."
        self.pipeline = Gst.parse_launch(desc)
        self.pipeline.set_state(Gst.State.PLAYING)

    def pid(self):
        return None

    def stop(self, wait=3.0):
        if self.pipeline is not None:
            from gi.repository import Gst
            self.pipeline.set_state(Gst.State.NULL)
            self.pipeline = None
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


class Capture:
    """One running capture: a source writing into a pipe, and the Sender.

        cap = Capture(make_source, host, port, bind_port, audio, on_failed, on_running)
        cap.start()
        cap.stop()

    MAKE_SOURCE(on_exit) gives a source (RecorderSource or TestSource).
    on_failed(text) when it cannot start or stops by itself; on_running()
    at the first bytes."""

    def __init__(self, make_source, host, port, bind_port, audio, on_failed, on_running=None,
                 continue_from=None, log=None):
        self.make_source = make_source
        self.host, self.port, self.bind_port, self.audio = host, port, bind_port, audio
        self.on_failed, self.on_running = on_failed, on_running or (lambda: None)
        self.continue_from = continue_from
        self.log = log or (lambda text: None)
        self.source = self.sender = None
        self.read_fd = None
        self.running = False
        self.timer = None
        self.done = False

    def start(self):
        from gi.repository import GLib
        r, w = os.pipe()
        self.read_fd = r
        try:
            self.source = self.make_source(self._source_exit)
            self.sender = Sender(r, self.host, self.port, self.bind_port, self.audio, self._sender_error,
                                 self._data, self.continue_from, self.log)
            self.source.start(w)
            self.sender.start()
        finally:
            os.close(w)               # the source has its own copy; EOF when it ends
        self.timer = GLib.timeout_add_seconds(START_TIMEOUT, self._too_slow)

    def _data(self):
        if self.done:
            return
        self.running = True
        if self.timer:
            from gi.repository import GLib
            GLib.source_remove(self.timer)
            self.timer = None
        self.on_running()

    def _too_slow(self):
        self.timer = None
        if not self.running:
            self._fail("the screen capture did not start")
        return False

    def _source_exit(self, code, tail):
        self._fail("the screen capture stopped (%s)%s" % (code, (": " + tail) if tail else ""))

    def _sender_error(self, text):
        self._fail(text)

    def _fail(self, text):
        if self.done:
            return
        self.log(text)
        self.stop()
        self.on_failed(text)

    def position(self):
        return self.sender.position() if self.sender else None

    def stop(self):
        if self.done:
            return
        self.done = True
        if self.timer:
            from gi.repository import GLib
            GLib.source_remove(self.timer)
            self.timer = None
        if self.source is not None:
            self.source.stop()
        if self.sender is not None:
            self.sender.stop()
        if self.read_fd is not None:
            try:
                os.close(self.read_fd)
            except OSError:
                pass
            self.read_fd = None
