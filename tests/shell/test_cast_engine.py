"""Cast: the engine process end to end, in its test mode (KITE_CAST_TEST=1:
a pretend display on 127.0.0.1, the GStreamer test picture instead of
wf-recorder, pretend screens). A scripted sink in this test connects to the
engine's control port, does M1 to M7 like a TV, receives the RTP, and the
frames are decoded. Also the JSON-lines protocol, the projection-mode
change, our own and the display's TEARDOWN, a killed engine and
`kite-cast --restore`."""
import json
import os
import queue
import signal
import socket
import subprocess
import sys
import threading
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
SHELL = os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "shell")
sys.path.insert(0, SHELL)
sys.path.insert(0, HERE)

from kiteshell.cast import p2p, wfd  # noqa: E402

LAUNCHER = os.path.join(SHELL, "kite-cast")
PEER = p2p.LoopbackP2P.PEER["id"]


# ------------------------------------------------------------- pure parts --
def test_peer_names_and_order():
    assert p2p.peer_name("Living room TV", "LG", "OLED", "aa:bb") == "Living room TV"
    assert p2p.peer_name("", "Microsoft", "Wireless Display Adapter", "aa:bb") == "Microsoft Wireless Display Adapter"
    assert p2p.peer_name(None, None, None, "aa:bb:cc") == "AA:BB:CC"
    peers = [{"id": "2", "name": "bedroom"}, {"id": "1", "name": "Attic"}, {"id": "2", "name": "Bedroom TV"}]
    assert p2p.sorted_peers(peers) == [{"id": "1", "name": "Attic"}, {"id": "2", "name": "Bedroom TV"}]


def test_support_reasons():
    assert p2p.support(False, [], [], False, False) == (False, "no-nm")
    assert p2p.support(True, [], [], True, True) == (False, "no-wifi")
    assert p2p.support(True, ["wlan0"], [], True, True) == (False, "no-p2p")
    assert p2p.support(True, ["wlan0"], ["p2p-dev"], False, False) == (False, "wifi-off")
    assert p2p.support(True, ["wlan0"], ["p2p-dev"], True, False) == (False, "wifi-off")
    assert p2p.support(True, ["wlan0"], ["p2p-dev"], True, True) == (True, None)


# -------------------------------------------------------------- the process --
def free_tcp_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class EngineProcess:
    def __init__(self, tmp_path, port):
        run = tmp_path / "run"
        run.mkdir(mode=0o700, exist_ok=True)
        self.run_dir = str(run)
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(("WAYLAND", "WAYFIRE", "DISPLAY", "PULSE", "DBUS_SESSION"))}
        env.update(HOME=str(tmp_path), XDG_RUNTIME_DIR=self.run_dir, XDG_CONFIG_HOME=str(tmp_path / ".config"),
                   XDG_CACHE_HOME=str(tmp_path / ".cache"), KITE_CAST_TEST="1", KITE_CAST_RTSP_PORT=str(port),
                   KITE_POWER_STATE=str(tmp_path / "power"), DBUS_SESSION_BUS_ADDRESS="unix:path=/nonexistent",
                   NO_AT_BRIDGE="1", PYTHONDONTWRITEBYTECODE="1")
        self.env = env
        self.err = open(str(tmp_path / "engine.log"), "w")
        self.proc = subprocess.Popen([sys.executable, LAUNCHER], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=self.err, env=env)
        self.events = queue.Queue()
        self.all = []
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.proc.stdout:
            ev = json.loads(line)
            self.all.append(ev)
            self.events.put(ev)

    def send(self, **cmd):
        self.proc.stdin.write((json.dumps(cmd) + "\n").encode())
        self.proc.stdin.flush()

    def wait(self, pred, timeout=15):
        end = time.time() + timeout
        while time.time() < end:
            try:
                ev = self.events.get(timeout=max(0.05, end - time.time()))
            except queue.Empty:
                break
            if pred(ev):
                return ev
        raise AssertionError("no such event; got %r; log:\n%s" % (self.all[-8:], self.log()))

    def state(self, name, timeout=15):
        return self.wait(lambda e: e.get("event") == "state" and e["state"] == name, timeout)

    def log(self):
        self.err.flush()
        with open(self.err.name) as f:
            return f.read()[-3000:]

    def restore_file(self):
        return os.path.join(self.run_dir, "kite", "cast.json")

    def close(self):
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait()
        self.err.close()


class FakeSink:
    """A TV in miniature: the control connection and the RTP port."""
    M3 = ("wfd_video_formats: 00 00 03 10 0001FFFF 1FFFFFFF 00000FFF 00 0000 0000 11 none none\r\n"
          "wfd_audio_codecs: LPCM 00000002 00, AAC 00000001 00\r\n"
          "wfd_client_rtp_ports: RTP/AVP/UDP;unicast %d 0 mode=play\r\n"
          "wfd_display_edid: none\r\n"
          "wfd_connector_type: 05\r\n")

    def __init__(self, port):
        self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.udp.bind(("127.0.0.1", 0))
        self.rtp_port = self.udp.getsockname()[1]
        self.packets = []
        self.stop_rx = False
        end = time.time() + 10
        while True:
            try:
                self.sock = socket.create_connection(("127.0.0.1", port), timeout=10)
                break
            except OSError:
                if time.time() > end:
                    raise
                time.sleep(0.1)
        self.parser = wfd.RtspParser()
        self.inbox = []
        self.cseq = 0
        self.m4 = None
        self.reader = None
        self.queue = queue.Queue()
        self.keepalives = 0

    def recv(self, timeout=10):
        if self.reader is not None:               # after PLAY: from the reader thread
            msg = self.queue.get(timeout=timeout)
            if msg is None:
                raise EOFError("the engine closed the connection")
            return msg
        self.sock.settimeout(timeout)
        while not self.inbox:
            data = self.sock.recv(65536)
            if not data:
                raise EOFError("the engine closed the connection")
            self.inbox += self.parser.feed(data)
        return self.inbox.pop(0)

    def _read_control(self):
        """While playing: answer the engine's keep-alives (M16) like a TV
        does; everything else goes to the test."""
        self.sock.settimeout(None)
        while True:
            try:
                data = self.sock.recv(65536)
            except OSError:
                data = b""
            if not data:
                self.queue.put(None)
                return
            for msg in self.parser.feed(data):
                if msg.is_request and msg.method == "GET_PARAMETER" and not msg.body:
                    self.keepalives += 1
                    self.send(wfd.response(200, msg.cseq))
                else:
                    self.queue.put(msg)

    def send(self, data):
        self.sock.sendall(data)

    def request(self, method, uri, headers=()):
        self.cseq += 1
        self.send(wfd.request(method, uri, self.cseq, headers))
        msg = self.recv()
        assert not msg.is_request and msg.cseq == self.cseq, msg
        return msg

    def negotiate(self):
        m1 = self.recv()
        assert m1.method == "OPTIONS" and m1.get("Require") == "org.wfa.wfd1.0"
        self.send(wfd.response(200, m1.cseq, [("Public", "org.wfa.wfd1.0, GET_PARAMETER, SET_PARAMETER")]))
        m2 = self.request("OPTIONS", "*", [("Require", "org.wfa.wfd1.0")])
        assert m2.status == 200 and "org.wfa.wfd1.0" in m2.get("Public")
        m3 = self.recv()
        assert m3.method == "GET_PARAMETER" and "wfd_video_formats" in m3.body
        self.send(wfd.response(200, m3.cseq, body=self.M3 % self.rtp_port))
        m4 = self.recv()
        assert m4.method == "SET_PARAMETER"
        self.m4 = wfd.parse_parameters(m4.body)
        self.send(wfd.response(200, m4.cseq))
        m5 = self.recv()
        assert m5.body.strip() == "wfd_trigger_method: SETUP"
        self.send(wfd.response(200, m5.cseq))
        url = self.m4["wfd_presentation_url"].split()[0]
        m6 = self.request("SETUP", url, [("Transport", "RTP/AVP/UDP;unicast;client_port=%d-%d"
                                          % (self.rtp_port, self.rtp_port + 1))])
        assert m6.status == 200
        self.session = m6.get("Session").split(";")[0]
        m7 = self.request("PLAY", url, [("Session", self.session)])
        assert m7.status == 200
        assert not self.inbox
        threading.Thread(target=self._rx, daemon=True).start()
        self.reader = threading.Thread(target=self._read_control, daemon=True)
        self.reader.start()

    def _rx(self):
        self.udp.settimeout(0.5)
        while not self.stop_rx:
            try:
                self.packets.append(self.udp.recv(4096))
            except socket.timeout:
                continue
            except OSError:
                break

    def close(self):
        self.stop_rx = True
        for s in (self.sock, self.udp):
            try:
                s.close()
            except OSError:
                pass


def gst_or_skip():
    from test_cast_media import gst_or_skip as check
    return check()


def arrived(sink, count, seconds=15, pids=()):
    """Wait for COUNT packets, with all PIDS among them: a busy computer encodes slowly, and the sound may be late."""
    from test_cast_media import ts_pids
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if len(sink.packets) >= count and all(pid in ts_pids(b"".join(p[12:] for p in list(sink.packets))) for pid in pids):
            return
        time.sleep(0.2)


def test_engine_end_to_end(tmp_path):
    gst_or_skip()
    from test_cast_media import decode, ts_pids
    port = free_tcp_port()
    eng = EngineProcess(tmp_path, port)
    sink = None
    try:
        assert eng.wait(lambda e: e["event"] == "ready") == {"event": "ready", "supported": True}
        eng.send(cmd="scan")
        assert eng.wait(lambda e: e["event"] == "displays" and e["list"])["list"] == [
            {"id": PEER, "name": "Test display"}]
        eng.send(cmd="stop-scan")
        eng.send(cmd="connect", id=PEER, mode="duplicate")
        ev = eng.state("connecting")
        assert (ev["id"], ev["name"], ev["mode"], ev["size"], ev["error"]) == (PEER, "Test display", "duplicate",
                                                                             None, None)
        eng.state("negotiating")
        sink = FakeSink(port)
        sink.negotiate()
        assert sink.m4["wfd_video_formats"].startswith("00 00 01 10 00000080 ")
        assert sink.m4["wfd_audio_codecs"] == "AAC 00000001 00"
        ev = eng.state("casting")
        assert ev["size"] == "1920x1080" and ev["mode"] == "duplicate" and ev["error"] is None
        with open(eng.restore_file()) as f:
            assert json.load(f)["display"] == {"id": PEER, "name": "Test display"}
        time.sleep(2.5)
        arrived(sink, 70, 45, (0x1011, 0x1100))
        packets = list(sink.packets)
        assert len(packets) > 40
        ts = b"".join(p[12:] for p in packets)
        pids = ts_pids(ts)
        assert 0x1011 in pids and 0x1100 in pids
        frames, w, h = decode(ts)
        assert frames >= 20 and (w, h) == (1920, 1080), (frames, w, h)

        # Extend: a cast screen appears, the RTP carries on.
        n = len(sink.packets)
        last_seq = int.from_bytes(sink.packets[-1][2:4], "big")
        eng.send(cmd="mode", mode="extend")
        assert eng.wait(lambda e: e["event"] == "screen") == {"event": "screen", "output": "HEADLESS-TEST"}
        ev = eng.wait(lambda e: e["event"] == "state" and e["mode"] == "extend")
        assert ev["state"] == "casting"
        with open(eng.restore_file()) as f:
            assert json.load(f)["outputs"] == [{"name": "HEADLESS-TEST", "display": "Test display"}]
        time.sleep(1.5)
        arrived(sink, n + 30)
        after = sink.packets[n:]
        assert len(after) > 20
        gaps = [(int.from_bytes(b[2:4], "big") - int.from_bytes(a[2:4], "big")) & 0xFFFF
                for a, b in zip([sink.packets[n - 1]] + after, after)]
        assert max(gaps) < 50, "the RTP sequence jumped at the mode change (last %d, gaps %r)" % (last_seq, gaps[:5])

        # Our own end: the TEARDOWN trigger, the display tears down.
        eng.send(cmd="disconnect")
        eng.state("disconnecting")
        trig = sink.recv()
        assert trig.method == "SET_PARAMETER" and "wfd_trigger_method: TEARDOWN" in trig.body
        sink.send(wfd.response(200, trig.cseq))
        sink.request("TEARDOWN", "rtsp://127.0.0.1/wfd1.0/streamid=0", [("Session", sink.session)])
        ev = eng.state("idle")
        assert ev["error"] is None and ev["id"] == PEER
        assert {"event": "screen", "output": None} in eng.all
        assert eng.all.index({"event": "screen", "output": None}) < eng.all.index(ev)     # screen gone first
        assert not os.path.exists(eng.restore_file())
        eng.proc.stdin.close()                      # the shell went away
        assert eng.proc.wait(timeout=10) == 0
    finally:
        if sink:
            sink.close()
        eng.close()


def test_display_ends_it_and_errors(tmp_path):
    gst_or_skip()
    port = free_tcp_port()
    eng = EngineProcess(tmp_path, port)
    sink = None
    try:
        eng.wait(lambda e: e["event"] == "ready")
        eng.send(cmd="connect", id="AA:BB:CC:00:00:01", mode="duplicate")
        ev = eng.wait(lambda e: e["event"] == "state" and e["state"] == "idle")
        assert ev["error"] == "The display is no longer there. Make sure it is on and ready to receive."
        eng.send(cmd="scan")
        eng.wait(lambda e: e["event"] == "displays" and e["list"])
        (tmp_path / "power").write_text("saving\n")
        eng.send(cmd="connect", id=PEER, mode="second")
        eng.state("negotiating")
        sink = FakeSink(port)
        sink.negotiate()
        ev = eng.state("casting")
        assert ev["size"] == "1280x720" and ev["mode"] == "second"          # Battery saver: 720p
        sink.request("TEARDOWN", "rtsp://127.0.0.1/wfd1.0/streamid=0", [("Session", sink.session)])
        ev = eng.state("idle")
        assert ev["error"] == "The display ended the connection."
        assert not os.path.exists(eng.restore_file())
        eng.send(cmd="quit")
        assert eng.proc.wait(timeout=10) == 0
    finally:
        if sink:
            sink.close()
        eng.close()


def test_killed_engine_is_restored(tmp_path):
    gst_or_skip()
    port = free_tcp_port()
    eng = EngineProcess(tmp_path, port)
    sink = None
    try:
        eng.wait(lambda e: e["event"] == "ready")
        eng.send(cmd="scan")
        eng.wait(lambda e: e["event"] == "displays" and e["list"])
        eng.send(cmd="connect", id=PEER, mode="extend")
        eng.state("negotiating")
        sink = FakeSink(port)
        sink.negotiate()
        eng.state("casting")
        assert os.path.exists(eng.restore_file())
        os.kill(eng.proc.pid, signal.SIGKILL)
        eng.proc.wait()
        assert os.path.exists(eng.restore_file())          # nothing could undo it
        r = subprocess.run([sys.executable, LAUNCHER, "--restore"], env=eng.env, capture_output=True, timeout=30)
        assert r.returncode == 0 and not os.path.exists(eng.restore_file()), r.stderr
        assert b"HEADLESS-TEST" in r.stderr                   # tried (no compositor in this test)
        r = subprocess.run([sys.executable, LAUNCHER, "--restore"], env=eng.env, capture_output=True, timeout=30)
        assert r.returncode == 0 and r.stderr == b""          # nothing left: nothing done
    finally:
        if sink:
            sink.close()
        eng.close()


def test_sigterm_puts_everything_back(tmp_path):
    gst_or_skip()
    port = free_tcp_port()
    eng = EngineProcess(tmp_path, port)
    sink = None
    try:
        eng.wait(lambda e: e["event"] == "ready")
        eng.send(cmd="scan")
        eng.wait(lambda e: e["event"] == "displays" and e["list"])
        eng.send(cmd="connect", id=PEER, mode="extend")
        eng.state("negotiating")
        sink = FakeSink(port)
        sink.negotiate()
        eng.state("casting")
        eng.proc.send_signal(signal.SIGTERM)
        assert eng.proc.wait(timeout=10) == 0
        assert not os.path.exists(eng.restore_file())
    finally:
        if sink:
            sink.close()
        eng.close()


def test_help_and_restore_with_nothing(tmp_path):
    env = dict(os.environ, XDG_RUNTIME_DIR=str(tmp_path), HOME=str(tmp_path), PYTHONDONTWRITEBYTECODE="1")
    r = subprocess.run([sys.executable, LAUNCHER, "--help"], env=env, capture_output=True, timeout=30)
    assert r.returncode == 0 and b'{"cmd": "connect"' in r.stdout and b"--restore" in r.stdout
    r = subprocess.run([sys.executable, LAUNCHER, "--restore"], env=env, capture_output=True, timeout=30)
    assert r.returncode == 0 and r.stderr == b""


def test_launcher_is_executable():
    assert os.access(LAUNCHER, os.X_OK)
    with open(LAUNCHER) as f:
        assert f.readline().strip() == "#!/usr/bin/python3"
    pytest.importorskip("gi")


def test_encoder_fallback_in_process(tmp_path, monkeypatch):
    """VA-API refused (as on a GPU without bitrate control): the engine tries
    the next encoder by itself and remembers the one that worked."""
    gst_or_skip()
    from gi.repository import GLib
    from kiteshell.cast import audio, engine, media, restore, screens
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    tried = []

    class Refused:
        def __init__(self, on_exit):
            self.on_exit = on_exit

        def start(self, fd):
            GLib.timeout_add(50, lambda: self.on_exit(255, "Driver does not support CBR RC mode") and False)

        def stop(self, wait=0):
            pass

    def make_source(output, encoder, src, dst, fps, audio_device, on_exit):
        tried.append(encoder)
        if encoder.startswith("vaapi"):
            return Refused(on_exit)
        return media.TestSource(dst[0], dst[1], fps=fps, audio=False, on_exit=on_exit)

    class NoAwake:
        def hold(self, why):
            return []

        def release(self):
            pass

    port = free_tcp_port()
    events = []
    rfile = restore.RestoreFile(str(tmp_path / "kite" / "cast.json"))
    loop = GLib.MainLoop()
    eng = engine.Engine(lambda line: events.append(json.loads(line)), p2p.LoopbackP2P(),
                        screens.TestScreens(rfile, None, None), audio.TestAudio(), NoAwake(), rfile, make_source,
                        rtsp_port=port, battery_saver=lambda: False, on_quit=loop.quit)
    eng.start()
    eng.command(json.dumps({"cmd": "scan"}))
    GLib.timeout_add(300, lambda: eng.command(json.dumps({"cmd": "connect", "id": PEER, "mode": "extend"})) and False)
    result = {}

    def sink_side():
        sink = FakeSink(port)
        sink.negotiate()
        result["sink"] = sink
    GLib.timeout_add(600, lambda: threading.Thread(target=sink_side, daemon=True).start() and False)

    def check():
        if any(e.get("state") == "casting" for e in events) or len(tried) > 5:
            eng.command(json.dumps({"cmd": "quit"}))
            return False
        return True
    GLib.timeout_add(100, check)
    GLib.timeout_add(20000, loop.quit)
    loop.run()
    if "sink" in result:
        result["sink"].close()
    eng.shutdown_now()
    assert tried == ["vaapi-cbr", "vaapi-cqp", "x264"], tried
    assert any(e.get("state") == "casting" for e in events), events
    assert media.read_encoder_cache() == "x264"


# ------------------------------------------------- in-process harness --
class Harness:
    """The Engine in this process with the test stand-ins, a real GLib main
    loop and a FakeSink in a thread."""

    def __init__(self, tmp_path, monkeypatch, make_source=None, screens_backend=None, p2p_backend=None):
        gst_or_skip()
        from gi.repository import GLib
        from kiteshell.cast import audio, engine, media, restore, screens
        self.GLib, self.engine_mod = GLib, engine
        monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
        self.port = free_tcp_port()
        self.events = []
        self.quit_called = 0
        self.rfile = restore.RestoreFile(str(tmp_path / "kite" / "cast.json"))

        class NoAwake:
            def hold(self, why):
                return []

            def release(self):
                pass

        def test_src(output, encoder, src, dst, fps, audio_device, on_exit):
            return media.TestSource(dst[0], dst[1], fps=fps, audio=False, on_exit=on_exit)
        self.p2p = p2p_backend or p2p.LoopbackP2P()
        self.eng = engine.Engine(lambda line: self.events.append(json.loads(line)), self.p2p,
                                 screens_backend or screens.TestScreens(self.rfile, None, None), audio.TestAudio(),
                                 NoAwake(), self.rfile, make_source or test_src, rtsp_port=self.port,
                                 battery_saver=lambda: False, on_quit=self._quit, remember_encoder=False)
        self.eng.start()
        self.sink = None

    def _quit(self):
        self.quit_called += 1

    def cmd(self, **c):
        self.eng.command(json.dumps(c))

    def run_until(self, pred, timeout=15):
        loop = self.GLib.MainLoop()
        ok = []

        def check():
            if pred():
                ok.append(1)
                loop.quit()
                return False
            return True
        self.GLib.timeout_add(20, check)
        self.GLib.timeout_add(int(timeout * 1000), loop.quit)
        loop.run()
        return bool(ok)

    def state(self):
        st = [e for e in self.events if e["event"] == "state"]
        return st[-1] if st else None

    def cast(self, mode="duplicate"):
        """Scan, connect and negotiate until casting."""
        self.cmd(cmd="scan")
        assert self.run_until(lambda: any(e["event"] == "displays" and e["list"] for e in self.events))
        self.cmd(cmd="connect", id=PEER, mode=mode)
        result = {}

        def sink_side():
            try:
                sink = FakeSink(self.port)
                sink.negotiate()
                result["sink"] = sink
            except Exception as e:                       # noqa: BLE001
                result["error"] = e
        threading.Thread(target=sink_side, daemon=True).start()
        assert self.run_until(lambda: (self.state() or {}).get("state") == "casting" or "error" in result), \
            (self.events[-3:], result)
        self.run_until(lambda: "sink" in result or "error" in result, 5)
        self.sink = result.get("sink")
        return self.sink

    def close(self):
        if self.sink:
            self.sink.close()
        self.eng.shutdown_now()


def test_disconnect_has_a_deadline_and_quit_then_quits(tmp_path, monkeypatch):
    """Review finding 1: whatever the display does, Disconnect ends within
    the deadline, and a quit (stdin closed) during it quits after it."""
    from kiteshell.cast import engine, rtsp as rtsp_mod
    monkeypatch.setattr(engine, "DISCONNECT_DEADLINE", 1.0)
    h = Harness(tmp_path, monkeypatch)
    try:
        h.cast("second")
        # The session never ends (a display that wedges, or a bug): stop()
        # does nothing at all.
        monkeypatch.setattr(rtsp_mod.SourceSession, "stop", lambda self: None)
        h.cmd(cmd="disconnect")
        assert h.state()["state"] == "disconnecting"
        h.cmd(cmd="quit")                                  # EOF on stdin while disconnecting
        assert h.run_until(lambda: h.state()["state"] == "idle", 5), h.events[-3:]
        assert h.quit_called == 1
        assert h.rfile.is_empty() and not os.path.exists(h.rfile.path)
    finally:
        h.close()


def test_play_and_capture_start_do_nothing_once_disconnecting(tmp_path, monkeypatch):
    """Review finding 4 (engine side): a late PLAY must not switch screens
    off, and a capture that starts late must not turn Disconnecting back
    into Casting."""
    from kiteshell.cast import engine, rtsp as rtsp_mod
    monkeypatch.setattr(engine, "DISCONNECT_DEADLINE", 3.0)
    h = Harness(tmp_path, monkeypatch)
    try:
        h.cast("duplicate")
        monkeypatch.setattr(rtsp_mod.SourceSession, "stop", lambda self: None)
        h.cmd(cmd="disconnect")
        applied = []
        monkeypatch.setattr(h.eng.screens, "apply", lambda *a: applied.append(a) or ("X", (1, 1)))
        h.eng._play({"rtp_port": 1, "rtcp_port": None})
        h.eng._capture_running()
        assert applied == [] and h.state()["state"] == "disconnecting"
    finally:
        h.close()


class ManualP2P(p2p.LoopbackP2P):
    """The link comes up (or fails) when the test says."""

    def connect(self, ident, on_up, on_failed):
        self.up_cb, self.fail_cb = on_up, on_failed


def try_connect(port, host="127.0.0.1", source=None):
    s = socket.socket()
    if source:
        s.bind((source, 0))
    s.settimeout(2)
    try:
        s.connect((host, port))
    except OSError:
        s.close()
        return None
    return s


def got_m1(sock, h, wait=1.0):
    """Did the engine start talking (M1) on SOCK? Runs the main loop."""
    sock.setblocking(False)
    data = []

    def poll():
        try:
            d = sock.recv(4096)
            data.append(d if d else b"<closed>")
        except BlockingIOError:
            pass
        except OSError:
            data.append(b"<closed>")
        return bool(data)
    h.run_until(poll, wait)
    return bool(data) and data[0].startswith(b"OPTIONS * RTSP/1.0")


def test_nobody_is_let_in_before_the_link_and_only_the_group_after(tmp_path, monkeypatch):
    """Review finding 2: on a café Wi-Fi nobody may take the screen while we
    wait for the display. Before the link: connections are held, not
    served. After it: only to our group address, from the group's subnet."""
    man = ManualP2P()
    h = Harness(tmp_path, monkeypatch, p2p_backend=man)
    try:
        h.cmd(cmd="scan")
        h.run_until(lambda: any(e["event"] == "displays" and e["list"] for e in h.events))
        h.cmd(cmd="connect", id=PEER, mode="duplicate")
        early = try_connect(h.port)                  # someone else, before the link
        assert early is not None and not got_m1(early, h)
        stranger = try_connect(h.port, source="127.0.0.3")
        man.up_cb("127.0.0.2", "lo", 32)             # our group: 127.0.0.2/32
        assert h.state()["state"] == "negotiating"
        assert not got_m1(early, h) and not got_m1(stranger, h)       # wrong address / wrong subnet
        assert try_connect(h.port, host="127.0.0.1") is None         # the listener now serves 127.0.0.2 only
        wrong_peer = try_connect(h.port, host="127.0.0.2", source="127.0.0.3")
        assert wrong_peer is None or not got_m1(wrong_peer, h)
        good = try_connect(h.port, host="127.0.0.2", source="127.0.0.2")
        assert good is not None and got_m1(good, h)
        for s in (early, stranger, wrong_peer, good):
            if s:
                s.close()
    finally:
        h.close()


def test_a_link_without_an_address_is_a_failure(tmp_path, monkeypatch):
    man = ManualP2P()
    h = Harness(tmp_path, monkeypatch, p2p_backend=man)
    try:
        h.cmd(cmd="scan")
        h.run_until(lambda: any(e["event"] == "displays" and e["list"] for e in h.events))
        h.cmd(cmd="connect", id=PEER, mode="duplicate")
        man.up_cb(None, "p2p-wlan0-0", None)
        assert h.state()["state"] == "idle" and h.state()["error"]
        s = try_connect(h.port)
        assert s is None                               # nothing listens any more
    finally:
        h.close()


def test_any_fault_ends_cleanly_and_commands_keep_working(tmp_path, monkeypatch):
    """Review finding 5: an OSError or TypeError must not escape a command
    (it would drop the stdin watch: no more commands, no EOF)."""
    from kiteshell.cast import screens

    class Broken(screens.TestScreens):
        def apply(self, mode, size, name):
            raise TypeError("a bug")
    h = Harness(tmp_path, monkeypatch)
    try:
        def boom(on):
            raise OSError("no such device")
        monkeypatch.setattr(h.p2p, "scan", boom)
        h.cmd(cmd="scan")                                   # must not raise
        monkeypatch.setattr(h.p2p, "scan", lambda on: None)
        h.eng.screens = Broken(h.rfile, None, None)
        h.eng.screens.on_screen = lambda name: None
        h.p2p.on_peers([dict(p2p.LoopbackP2P.PEER)])
        h.cmd(cmd="connect", id=PEER, mode="second")
        threading.Thread(target=lambda: FakeSink(h.port).negotiate(), daemon=True).start()
        assert h.run_until(lambda: (h.state() or {}).get("state") == "idle", 15), h.events[-3:]
        assert h.state()["error"] == "Something went wrong while casting."
        h.cmd(cmd="scan")                                    # still answering
        assert h.events[-1]["event"] == "displays"
    finally:
        h.close()


def test_two_engines_never_share_the_restore_file(tmp_path):
    """Review finding 8: the Cast page can start a new engine while the old
    one is still quitting. The second waits for the lock; one that cannot
    get it says so and leaves."""
    port = free_tcp_port()
    first = EngineProcess(tmp_path, port)
    second = third = None
    try:
        first.wait(lambda e: e["event"] == "ready")
        env = dict(first.env, KITE_CAST_LOCK_WAIT="1")
        second = subprocess.Popen([sys.executable, LAUNCHER], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, env=env)
        out, _ = second.communicate(timeout=20)
        assert second.returncode != 0
        assert json.loads(out.splitlines()[0]) == {"event": "ready", "supported": False, "reason": "busy"}
        # A kite-cast --restore meanwhile leaves the running engine's file alone.
        with open(os.path.join(first.run_dir, "kite", "cast.json"), "w") as f:
            json.dump({"pid": first.proc.pid, "outputs": [{"name": "HEADLESS-9", "display": "x"}]}, f)
        r = subprocess.run([sys.executable, LAUNCHER, "--restore"], env=first.env, capture_output=True, timeout=30)
        assert r.returncode == 0 and os.path.exists(os.path.join(first.run_dir, "kite", "cast.json"))
        os.unlink(os.path.join(first.run_dir, "kite", "cast.json"))
        # One that waits long enough gets in once the first has gone.
        env = dict(first.env, KITE_CAST_LOCK_WAIT="10")
        third = subprocess.Popen([sys.executable, LAUNCHER], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, env=env)
        time.sleep(1)
        first.send(cmd="quit")
        assert first.proc.wait(timeout=10) == 0
        line = third.stdout.readline()
        assert json.loads(line) == {"event": "ready", "supported": True}
    finally:
        for p in (second, third):
            if p and p.poll() is None:
                p.kill()
                p.wait()
        first.close()


def test_restore_file_of_another_engine_is_not_removed(tmp_path):
    from kiteshell.cast import restore
    path = str(tmp_path / "kite" / "cast.json")
    mine = restore.RestoreFile(path, pid=111)
    other = restore.RestoreFile(path, pid=222)
    other.set_display("AA", "TV")
    mine.remove()                                     # not ours: left alone
    assert os.path.exists(path)
    other.remove()
    assert not os.path.exists(path)
