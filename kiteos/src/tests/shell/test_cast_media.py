"""Cast: wf-recorder's arguments, the letterbox, the encoder order, and the
re-mux to RTP checked end to end with the test source (no compositor): the
RTP header, the WFD PIDs and decoded frames of the right size."""
import os
import socket
import struct
import sys
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "shell"))

from kiteshell.cast import media  # noqa: E402


def params(cmd):
    return dict(cmd[i + 1].split("=", 1) for i, a in enumerate(cmd) if a == "-p")


def test_letterbox():
    assert media.letterbox(1920, 1080, 1920, 1080) == (1920, 1080, 0, 0)
    assert media.letterbox(1920, 1200, 1920, 1080) == (1728, 1080, 96, 0)     # 16:10 laptop on a TV
    assert media.letterbox(2560, 1600, 1280, 720) == (1152, 720, 64, 0)
    assert media.letterbox(1366, 768, 1920, 1080) == (1920, 1080, 0, 0)       # near enough 16:9: even sizes
    assert media.letterbox(1080, 1920, 1920, 1080) == (608, 1080, 656, 0)     # a portrait screen
    assert media.letterbox(0, 0, 640, 480) == (640, 480, 0, 0)


def test_vaapi_command_same_size():
    cmd = media.recorder_command("HEADLESS-1", "vaapi-cbr", (1920, 1080), (1920, 1080), 30, "pipe:5")
    assert cmd[:8] == ["wf-recorder", "-o", "HEADLESS-1", "-D", "-r", "30", "-b", "0"]
    assert cmd[cmd.index("-c") + 1] == "h264_vaapi"
    assert params(cmd) == {"profile": "constrained_baseline", "coder": "cavlc", "level": "4", "g": "30",
                           "rc_mode": "CBR", "b": "4000000", "maxrate": "4000000", "bufsize": "2000000"}
    assert cmd[cmd.index("-F") + 1] == "scale_vaapi=w=1920:h=1080:format=nv12:out_range=tv"
    assert cmd[-5:] == ["-m", "mpegts", "-y", "-f", "pipe:5"]
    assert not any(a.startswith("-a") or a == "-C" for a in cmd)                # no sound asked for


def test_vaapi_cqp_letterbox_and_audio():
    cmd = media.recorder_command("eDP-1", "vaapi-cqp", (1920, 1200), (1280, 720), 30, "pipe:7",
                                 audio_device="kite_cast.monitor")
    p = params(cmd)
    assert p["rc_mode"] == "CQP" and p["qp"] == str(media.CQP) and "b" not in p and p["level"] == "3.1"
    assert cmd[cmd.index("-F") + 1] == ("scale_vaapi=w=1152:h=720:format=nv12:out_range=tv,"
                                        "pad_vaapi=w=1280:h=720:x=64:y=0")
    i = cmd.index("-akite_cast.monitor")
    assert cmd[i:i + 6] == ["-akite_cast.monitor", "--audio-backend=pulse", "-C", "aac", "-R", "48000"]


def test_x264_fallback_command():
    cmd = media.recorder_command("eDP-1", "x264", (2560, 1600), (1920, 1080), 30, "pipe:3")
    assert cmd[cmd.index("-c") + 1] == "libx264" and "-x" not in cmd
    p = params(cmd)
    assert (p["preset"], p["tune"], p["profile"], p["g"]) == ("ultrafast", "zerolatency", "baseline", "30")
    assert cmd[cmd.index("-F") + 1] == "scale=1728:1080:flags=fast_bilinear:out_color_matrix=bt709:out_range=tv,pad=1920:1080:96:0,format=yuv420p"
    vga = media.recorder_command("eDP-1", "x264", (640, 480), (640, 480), 60, "pipe:3")
    assert vga[vga.index("-r") + 1] == "60" and params(vga)["g"] == "60" and params(vga)["level"] == "3.1"


def test_encoder_order_and_cache(tmp_path):
    assert media.encoder_order() == ("vaapi-cbr", "vaapi-cqp", "x264")
    assert media.encoder_order("x264") == ("x264", "vaapi-cbr", "vaapi-cqp")
    assert media.encoder_order("nonsense") == media.ENCODERS
    path = str(tmp_path / "kite" / "cast-encoder")
    assert media.read_encoder_cache(path) is None
    media.write_encoder_cache("vaapi-cqp", path)
    assert media.read_encoder_cache(path) == "vaapi-cqp"
    with open(path, "w") as f:
        f.write("{broken")
    assert media.read_encoder_cache(path) is None


def test_pipeline_description_names_the_wfd_pids():
    d = media.pipeline_description("192.168.49.2", 1028, 40000, True)
    assert "mux.sink_4113" in d and "mux.sink_4352" in d and "alignment=7" in d
    assert "rtpmp2tpay ssrc=1 perfect-rtptime=false" in d and "sync=false" in d
    assert "sink_4352" not in media.pipeline_description("h", 1, 2, False)


# --------------------------------------------------------- end to end --
class RtpReceiver:
    """A display's receiving end in miniature: RTP over UDP on 127.0.0.1."""

    def __init__(self):
        from gi.repository import GLib
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        self.packets = []
        self.source = GLib.io_add_watch(self.sock.fileno(), GLib.IO_IN, self._read)

    def _read(self, *_a):
        self.packets.append(self.sock.recv(4096))
        return True

    def close(self):
        from gi.repository import GLib
        GLib.source_remove(self.source)
        self.sock.close()

    def headers(self):
        out = []
        for p in self.packets:
            seq, ts, ssrc = struct.unpack("!HII", p[2:12])
            out.append((p[0] >> 6, p[1] & 0x7F, seq, ts, ssrc, len(p) - 12))
        return out

    def ts(self):
        return b"".join(p[12:] for p in self.packets)


def ts_pids(data):
    pids = {}
    for i in range(0, len(data) - 187, 188):
        assert data[i] == 0x47
        pid = ((data[i + 1] & 0x1F) << 8) | data[i + 2]
        pids[pid] = pids.get(pid, 0) + 1
    return pids


def decode(data):
    """(frames, width, height) of the H.264 in an MPEG-TS byte string."""
    from gi.repository import Gst
    pipe = Gst.parse_launch("appsrc name=src ! tsdemux ! h264parse ! avdec_h264 ! appsink name=out sync=false")
    src, out = pipe.get_by_name("src"), pipe.get_by_name("out")
    pipe.set_state(Gst.State.PLAYING)
    src.emit("push-buffer", Gst.Buffer.new_wrapped(data))
    src.emit("end-of-stream")
    frames, size = 0, (0, 0)
    while True:
        sample = out.emit("try-pull-sample", 5 * Gst.SECOND)
        if sample is None:
            break
        frames += 1
        s = sample.get_caps().get_structure(0)
        size = (s.get_value("width"), s.get_value("height"))
    pipe.set_state(Gst.State.NULL)
    return frames, size[0], size[1]


def run_loop(seconds, until=None):
    from gi.repository import GLib
    loop = GLib.MainLoop()
    GLib.timeout_add(int(seconds * 1000), loop.quit)
    if until:
        def check():
            if until():
                loop.quit()
                return False
            return True
        GLib.timeout_add(50, check)
    loop.run()


def gst_or_skip():
    pytest.importorskip("gi")
    import gi
    try:
        gi.require_version("Gst", "1.0")
        from gi.repository import Gst
    except (ValueError, ImportError):
        pytest.skip("no GStreamer")
    Gst.init(None)
    for name in ("x264enc", "mpegtsmux", "tsdemux", "rtpmp2tpay", "avdec_h264", "avenc_aac", "h264parse", "aacparse"):
        if Gst.ElementFactory.find(name) is None:
            pytest.skip("no %s" % name)
    return Gst


def test_remux_to_rtp_with_the_wfd_pids_and_continuity():
    gst_or_skip()
    rx = RtpReceiver()
    events = []
    cap = media.Capture(lambda on_exit: media.TestSource(1280, 720, on_exit=on_exit), "127.0.0.1", rx.port,
                        media.free_udp_port(), True, lambda t: events.append(("failed", t)),
                        lambda: events.append("running"))
    cap.start()
    run_loop(2.5)
    end = time.monotonic() + 15                     # a busy computer encodes slowly
    while len(rx.packets) < 60 and time.monotonic() < end:
        run_loop(0.2)
    cap.stop()
    run_loop(0.3)                                   # what is still on its way
    pos = cap.position()
    assert events == ["running"], events
    heads = rx.headers()
    assert len(heads) > 30
    assert {h[:2] for h in heads} == {(2, 33)} and {h[4] for h in heads} == {1}       # RTP v2, MP2T, ssrc 1
    assert {h[5] for h in heads} <= {1316, 188 * 1, 188 * 2, 188 * 3, 188 * 4, 188 * 5, 188 * 6}
    seqs = [h[2] for h in heads]
    assert all((b - a) & 0xFFFF == 1 for a, b in zip(seqs, seqs[1:]))
    pids = ts_pids(rx.ts())
    assert media.VIDEO_PID in pids and media.AUDIO_PID in pids and 0 in pids
    frames, w, h = decode(rx.ts())
    assert frames >= 20 and (w, h) == (1280, 720)

    # A projection-mode change: a new capture carries the RTP numbers on.
    rx.packets.clear()
    cap2 = media.Capture(lambda on_exit: media.TestSource(1280, 720, audio=False, on_exit=on_exit), "127.0.0.1",
                         rx.port, media.free_udp_port(), False, lambda t: events.append(("failed", t)),
                         continue_from=pos)
    cap2.start()
    run_loop(1.5)
    cap2.stop()
    rx.close()
    first = rx.headers()[0]
    assert first[2] == (pos[0] + 1) & 0xFFFF
    assert media.AUDIO_PID not in ts_pids(rx.ts())


def test_a_source_that_dies_is_reported():
    gst_or_skip()

    class Dead:
        def __init__(self, on_exit):
            self.on_exit = on_exit

        def start(self, fd):
            from gi.repository import GLib
            GLib.timeout_add(100, lambda: self.on_exit(255, "avcodec_open2 failed") and False)

        def stop(self, wait=0):
            pass
    failed = []
    cap = media.Capture(Dead, "127.0.0.1", 9, media.free_udp_port(), False, failed.append)
    cap.start()
    run_loop(2, until=lambda: failed)
    assert failed and "avcodec_open2 failed" in failed[0] and "(255)" in failed[0]


def test_a_second_stream_of_one_kind_is_dropped_not_crashing():
    """tsdemux announcing a second audio (or video) stream: the muxer's pad
    is taken already, so the second goes to a fakesink (asking mpegtsmux
    for the same pad gave NULL and linking to it crashed the process)."""
    Gst = gst_or_skip()
    r, w = os.pipe()
    said = []
    try:
        sender = media.Sender(r, "127.0.0.1", 9, 0, True, lambda text: None, log=said.append)

        def pad(caps):
            template = Gst.PadTemplate.new("src", Gst.PadDirection.SRC, Gst.PadPresence.ALWAYS,
                                           Gst.Caps.from_string(caps))
            return Gst.Pad.new_from_template(template, None)
        for _ in range(2):
            sender._pad_added(None, pad("audio/mpeg, mpegversion=(int)4"))
            sender._pad_added(None, pad("video/x-h264"))
        assert said[:2] == ["stream audio/mpeg -> sink_%d" % media.AUDIO_PID,
                            "stream video/x-h264 -> sink_%d" % media.VIDEO_PID]
        assert said[2:] == ["stream audio/mpeg -> dropped", "stream video/x-h264 -> dropped"]
        sender.stop()
    finally:
        os.close(r)
        os.close(w)
