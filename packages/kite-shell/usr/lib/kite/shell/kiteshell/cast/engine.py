"""kite-cast, the casting engine: one process, a GLib main loop, JSON lines.

Commands on stdin, one JSON object a line:
    {"cmd": "scan"}                 look for displays (and send the list now)
    {"cmd": "stop-scan"}
    {"cmd": "connect", "id": "<peer hw address>", "mode": "duplicate|extend|second"}
    {"cmd": "mode", "mode": "duplicate|extend|second"}     while casting
    {"cmd": "disconnect"}
    {"cmd": "quit"}
End of stdin is "disconnect, restore, exit": the shell going away ends a
cast cleanly.

Events on stdout, one JSON object a line:
    {"event": "ready", "supported": true}
    {"event": "ready", "supported": false, "reason": "no-p2p|no-wifi|wifi-off|no-nm"}
        (sent again whenever that changes, e.g. Wi-Fi switched on)
    {"event": "displays", "list": [{"id": "AA:BB:..", "name": "Living room TV"}]}
        (the whole list on every change, sorted by name)
    {"event": "state", "state": "idle|connecting|negotiating|casting|disconnecting",
     "id": .., "name": .., "mode": .., "size": "1920x1080"|null, "error": null|"text"}
    {"event": "screen", "output": "HEADLESS-1"|null}
Logs go to stderr.

The order of a cast: connecting (the Wi-Fi Direct link), negotiating (the
display connects to TCP 7236 and agrees a mode), casting (the first picture
has gone out). Any failure, the display's own TEARDOWN, Wi-Fi switched off
or a lost link ends in idle with "error" set to a sentence for the person.

Test mode, KITE_CAST_TEST=1: a pretend display on 127.0.0.1
(p2p.LoopbackP2P), the GStreamer test picture instead of wf-recorder,
pretend screens, no logind lock; KITE_CAST_RTSP_PORT moves the control
port. Track B's UI and the tests use it; nothing real is touched.
KITE_CAST_TEST=p2p pretends only the display (and takes no logind lock):
the screens, wf-recorder and the sound are real, for trying the whole path
on a test compositor with a pretend sink on 127.0.0.1.
"""
import ipaddress
import json
import os
import signal
import sys
import traceback

from . import audio, awake, media, p2p, restore, rtsp, screens

MODES = screens.MODES
SINK_WAIT = 40              # seconds from the link to the display's connection
DISCONNECT_DEADLINE = 5     # seconds Disconnect may take before everything is put back anyway

ERRORS = {
    "no-answer": "The display did not answer. Make sure it is on and ready to receive.",
    "gone": "The display is no longer there. Make sure it is on and ready to receive.",
    "teardown": "The display ended the connection.",
    "closed": "The connection to the display was lost.",
    "lost": "The connection to the display was lost.",
    "timeout": "The display stopped answering.",
    "refused": "The display turned the connection down.",
    "format": "The display cannot show a picture this computer can send.",
    "protocol": "The display answered in a way this computer does not understand.",
    "capture": "The screen could not be captured.",
    "port": "Another program is using the casting port (7236).",
    "wifi-off": "Wi-Fi was turned off.",
    "no-address": "The link to the display got no network address.",
    "fault": "Something went wrong while casting.",
}
HELD_MAX = 4                # connections kept waiting for the link to come up


def power_saving():
    try:
        with open(os.environ.get("KITE_POWER_STATE", "/run/kite/power"), encoding="utf-8") as f:
            return f.read().strip() == "saving"
    except OSError:
        return False


def log(text):
    print("kite-cast: %s" % text, file=sys.stderr, flush=True)


class Engine:
    def __init__(self, out, p2p_backend, screens_backend, cast_audio, keep_awake, restore_file, make_source,
                 rtsp_port=None, rtsp_host="0.0.0.0", battery_saver=power_saving, on_quit=None,
                 remember_encoder=True):
        self.out = out
        self.p2p = p2p_backend
        self.screens = screens_backend
        self.audio = cast_audio
        self.awake = keep_awake
        self.file = restore_file
        self.make_source = make_source
        self.rtsp_port = rtsp_port or rtsp.wfd.RTSP_PORT
        self.rtsp_host = rtsp_host
        self.battery_saver = battery_saver
        self.on_quit = on_quit or (lambda: None)
        self.remember_encoder = remember_encoder
        self.state = "idle"
        self.target = None            # {"id", "name"}
        self.mode = "duplicate"
        self.size = None
        self.choice = None
        self.server = None
        self.conn = None
        self.session = None
        self.capture = None
        self.transport = None
        self.link_ip = None
        self.link_net = None
        self.held = []
        self.sink_timer = None
        self.stop_deadline = None
        self.displays = None
        self.peers = []
        self.encoders = None
        self.encoder = None
        self.audio_device = None
        self.queued = None
        self.quitting = False
        self.supported = None
        self.p2p.on_support = self._support
        self.p2p.on_peers = self._peers
        self.p2p.on_down = lambda: self._end("lost")
        self.screens.on_screen = lambda name: self.emit({"event": "screen", "output": name})

    # ------------------------------------------------------------ events
    def emit(self, obj):
        self.out(json.dumps(obj, sort_keys=False) + "\n")

    def emit_state(self, error=None):
        self.emit({"event": "state", "state": self.state,
                   "id": self.target["id"] if self.target else None,
                   "name": self.target["name"] if self.target else None,
                   "mode": self.mode, "size": "%dx%d" % self.size if self.size else None,
                   "error": error})

    def _set(self, state, error=None):
        self.state = state
        self.emit_state(error)

    def _support(self, supported, reason):
        self.supported = supported
        ev = {"event": "ready", "supported": bool(supported)}
        if not supported:
            ev["reason"] = reason
        self.emit(ev)
        if not supported and self.state not in ("idle", "disconnecting"):
            self._end("wifi-off" if reason == "wifi-off" else "lost")

    def _peers(self, peers):
        self.peers = peers
        if peers != self.displays:
            self.displays = [dict(p) for p in peers]
            self.emit({"event": "displays", "list": self.displays})

    # ---------------------------------------------------------- commands
    def start(self):
        self.p2p.start()

    def command(self, line):
        try:
            cmd = json.loads(line)
            name = cmd.get("cmd")
        except (ValueError, AttributeError):
            log("not a command: %r" % line[:200])
            return
        try:
            self._dispatch(name, cmd)
        except Exception:                             # noqa: BLE001 - never lose the command channel
            self._fault("the %r command" % name)

    def _fault(self, what):
        """A bug or an unexpected error: in the log with its traceback, and
        any cast ended cleanly with a sentence for the person."""
        log("fault in %s:\n%s" % (what, traceback.format_exc().rstrip()))
        if self.state != "idle":
            self._end(None, ERRORS["fault"])

    def _dispatch(self, name, cmd):
        if name == "scan":
            self.p2p.scan(True)
            self.emit({"event": "displays", "list": self.displays or []})
        elif name == "stop-scan":
            self.p2p.scan(False)
        elif name == "connect":
            mode = cmd.get("mode") if cmd.get("mode") in MODES else "duplicate"
            self.connect(str(cmd.get("id") or ""), mode)
        elif name == "mode":
            if cmd.get("mode") in MODES:
                self.set_mode(cmd["mode"])
        elif name == "disconnect":
            self.disconnect()
        elif name == "quit":
            self.quit()
        else:
            log("unknown command: %r" % name)

    def connect(self, ident, mode):
        if self.state != "idle":
            if self.target and self.target["id"].upper() == ident.upper():
                self.set_mode(mode)
                return
            self.queued = (ident, mode)
            self.disconnect()
            return
        peer = next((p for p in self.peers if p["id"].upper() == ident.upper()), None)
        self.target = {"id": ident, "name": peer["name"] if peer else ident}
        self.mode, self.size, self.choice = mode, None, None
        self._set("connecting")
        try:
            self.server = rtsp.Server(self._connection, host=self.rtsp_host, port=self.rtsp_port, log=log)
        except OSError as e:
            log("cannot listen on %d: %s" % (self.rtsp_port, e))
            self._end("port")
            return
        self.file.set_display(self.target["id"], self.target["name"])
        self.p2p.connect(ident, self._link_up, self._link_failed)

    def _link_up(self, local_ip, iface, prefix):
        from gi.repository import GLib
        if self.state != "connecting":
            return
        try:
            net = ipaddress.ip_network("%s/%s" % (local_ip, prefix or 32), strict=False)
        except (TypeError, ValueError):
            net = None
        if not local_ip or net is None:
            log("the Wi-Fi Direct link has no IPv4 address (%r/%r on %s)" % (local_ip, prefix, iface))
            self._end("no-address")
            return
        self.link_ip, self.link_net = local_ip, net
        log("Wi-Fi Direct link up (%s, %s/%s); waiting for the display" % (iface, local_ip, net.prefixlen))
        if self.server is not None and iface:
            self.server.restrict(local_ip, iface)
        self._set("negotiating")
        held, self.held = self.held, []
        for conn in held:
            if self.session is None and not conn.closed and self._allowed(conn):
                self._start_session(conn)
            else:
                conn.close()
        if self.session is None:
            self.sink_timer = GLib.timeout_add_seconds(SINK_WAIT, self._sink_never_came)

    def _allowed(self, conn):
        """Only to our group address, only from the group's subnet."""
        try:
            peer_ok = ipaddress.ip_address(conn.peer_ip) in self.link_net
        except ValueError:
            peer_ok = False
        if conn.local_ip != self.link_ip or not peer_ok:
            log("a connection from %s to %s is not from the display's group (%s): refused"
                % (conn.peer_ip, conn.local_ip, self.link_net))
            return False
        return True

    def _link_failed(self, why):
        if self.state in ("connecting", "negotiating"):
            self._end("gone" if why == "gone" else "no-answer")

    def _sink_never_came(self):
        self.sink_timer = None
        if self.session is None and self.state in ("connecting", "negotiating"):
            self._end("no-answer")
        return False

    def _connection(self, conn):
        if self.session is not None or self.state not in ("connecting", "negotiating"):
            conn.close()
            return
        if self.link_ip is None:
            # Before the link is up we cannot tell the display from anyone
            # else on any network: held, unanswered, until it is.
            self.held.append(conn)
            while len(self.held) > HELD_MAX:
                self.held.pop(0).close()
            return
        if not self._allowed(conn):
            conn.close()
            return
        self._start_session(conn)

    def _start_session(self, conn):
        if self.sink_timer:
            from gi.repository import GLib
            GLib.source_remove(self.sink_timer)
            self.sink_timer = None
        log("the display connected from %s" % conn.peer_ip)
        if self.state == "connecting":
            self._set("negotiating")
        self.conn = conn
        self.bind_port = media.free_udp_port()
        small = self.battery_saver()
        if not small and self.remember_encoder and media.read_encoder_cache() == "x264":
            # No hardware encoder here: 1080p on the processor costs more
            # than a core (measured 1.4 to 2.3 cores on a Core i5-1145G7).
            log("encoding on the processor: 720p first")
            small = True
        s = self.session = rtsp.SourceSession(conn.write, conn.local_ip, battery_saver=small,
                                              log=log, server_port=self.bind_port)
        s.on_choice = self._choice
        s.on_play = self._play
        s.on_idr = lambda: log("the display asked for a key frame (one comes every second)")
        s.on_end = self._session_end
        conn.on_data = s.feed
        conn.on_closed = s.peer_closed
        s.start()

    def _choice(self, choice):
        self.choice = choice
        self.size = (choice.width, choice.height)

    def _play(self, transport):
        if self.state != "negotiating" or self.session is None or self.session.ended:
            log("PLAY ignored in state %s" % self.state)
            return
        self.transport = transport
        try:
            self._start_capture()
            self.awake.hold("Casting to %s" % self.target["name"])
        except RuntimeError as e:
            self._end(None, str(e))
        except Exception:                             # noqa: BLE001 - a fault must not end the socket watch
            self._fault("starting the picture")

    def _start_capture(self, continue_from=None):
        """Screens for the mode, then the capture. Raises RuntimeError."""
        output, src = self.screens.apply(self.mode, self.size, self.target["name"])
        if self.audio_device is None and self.choice.audio:
            self.audio_device = self.audio.start(self.target["name"]) or ""
        if self.encoders is None:
            cached = media.read_encoder_cache() if self.remember_encoder else None
            self.encoders = list(media.encoder_order(cached))
        self._capture_with(self.encoders[0], output, src, continue_from)

    def _capture_with(self, encoder, output, src, continue_from):
        self.encoder = encoder
        c = self.choice
        audio_device = self.audio_device or None

        def make(on_exit):
            return self.make_source(output, encoder, src, (c.width, c.height), c.fps, audio_device, on_exit)
        self.capture = media.Capture(make, self.conn.peer_ip, self.transport["rtp_port"], self.bind_port,
                                     bool(audio_device), lambda text, o=output, s=src, cf=continue_from:
                                     self._capture_failed(text, o, s, cf),
                                     self._capture_running, continue_from=continue_from, log=log)
        log("capturing %s with %s at %dx%d@%d" % (output, encoder, c.width, c.height, c.fps))
        self.capture.start()

    def _capture_running(self):
        if self.remember_encoder and self.encoder in media.ENCODERS:
            media.write_encoder_cache(self.encoder)
        if self.state == "negotiating":
            self._set("casting")

    def _capture_failed(self, text, output, src, continue_from):
        cap = self.capture
        self.capture = None
        if self.state not in ("negotiating", "casting"):
            return
        if cap is not None and not cap.running and self.encoder in self.encoders:
            # This encoder does not work here: the next one.
            i = self.encoders.index(self.encoder)
            if i + 1 < len(self.encoders):
                log("%s did not start (%s); trying %s" % (self.encoder, text, self.encoders[i + 1]))
                self.encoders = self.encoders[i + 1:]
                self._capture_with(self.encoders[0], output, src, continue_from)
                return
        self._end("capture")

    def set_mode(self, mode):
        if mode == self.mode:
            return
        self.mode = mode
        if self.state != "casting" or self.capture is None and self.session is None:
            if self.state != "idle":
                self.emit_state()
            return
        pos = None
        if self.capture is not None:
            # Stopped first, then asked: no packet leaves after the number is read.
            self.capture.stop()
            pos = self.capture.position()
            self.capture = None
        try:
            self._start_capture(continue_from=pos)
        except RuntimeError as e:
            self._end(None, str(e))
            return
        except Exception:                             # noqa: BLE001
            self._fault("changing the projection mode")
            return
        self.emit_state()

    def _session_end(self, reason):
        if reason == "stopped":
            self._teardown()
            self._set("idle")
            self._after_idle()
        else:
            self._end(reason)

    def disconnect(self):
        if self.state in ("idle", "disconnecting"):
            if self.state == "idle":
                self._after_idle()
            return
        self._set("disconnecting")
        if self.session is not None and not self.session.ended:
            # on_end("stopped") normally follows within 2 s; whatever the
            # display (or a fault here) does, the deadline ends it.
            from gi.repository import GLib
            self.stop_deadline = GLib.timeout_add(int(DISCONNECT_DEADLINE * 1000), self._stop_overdue)
            self.session.stop()
        else:
            self._teardown()
            self._set("idle")
            self._after_idle()

    def _stop_overdue(self):
        self.stop_deadline = None
        if self.state == "disconnecting":
            log("the display did not finish the disconnect in time: ending anyway")
            self._teardown()
            self._set("idle")
            self._after_idle()
        return False

    def _end(self, reason, text=None):
        """An end we did not ask for: everything back, idle with the error."""
        if self.state == "idle" and self.server is None:
            return
        error = text or ERRORS.get(reason, ERRORS["lost"])
        log("ended: %s" % (reason or text))
        self._teardown()
        self._set("idle", error)
        self._after_idle()

    def _teardown(self):
        """Stop everything and put the desktop back; every step on its own,
        so one failing never leaves the rest undone."""
        from gi.repository import GLib
        if self.sink_timer:
            GLib.source_remove(self.sink_timer)
            self.sink_timer = None
        if self.stop_deadline:
            GLib.source_remove(self.stop_deadline)
            self.stop_deadline = None
        for step in (self._stop_capture, self._stop_session, self.screens.end, self.audio.stop,
                     self.awake.release, self.p2p.disconnect, self._stop_server):
            try:
                step()
            except Exception as e:                    # noqa: BLE001
                log("while ending: %s" % e)
        for conn in self.held:
            conn.close()
        self.held = []
        self.audio_device = None
        self.transport = None
        self.link_ip = None
        self.link_net = None
        if self.file.is_empty():
            self.file.remove()
            self.file.reset()
        else:
            # Something could not be undone in place: one more go from the
            # file; what still cannot be undone stays listed in it.
            if self.file.ours():
                restore.restore(self.file.path, log=log, force=True)
            self.file.reload()

    def _stop_capture(self):
        if self.capture is not None:
            cap, self.capture = self.capture, None
            cap.stop()

    def _stop_session(self):
        s, self.session = self.session, None
        if s is not None and not s.ended:
            s.on_end = lambda reason: None
            s._end("stopped")
        if self.conn is not None:
            self.conn.close()
            self.conn = None

    def _stop_server(self):
        if self.server is not None:
            self.server.close()
            self.server = None

    def _after_idle(self):
        if self.queued:
            ident, mode = self.queued
            self.queued = None
            self.connect(ident, mode)
        elif self.quitting:
            self.on_quit()

    def quit(self):
        self.quitting = True
        if self.state == "idle":
            self.on_quit()
        else:
            self.disconnect()

    def shutdown_now(self):
        """A signal: no waiting for the display, just put everything back."""
        try:
            self._teardown()
        finally:
            try:
                self.p2p.close()
            except Exception:                         # noqa: BLE001
                pass


# ------------------------------------------------------------- process --
def default_source(output, encoder, src, dst, fps, audio_device, on_exit):
    def command(target):
        return media.recorder_command(output, encoder, src, dst, fps, target, audio_device=audio_device)
    return media.RecorderSource(command, on_exit, log=log)


def test_source(output, encoder, src, dst, fps, audio_device, on_exit):
    return media.TestSource(dst[0], dst[1], fps=fps, audio=True, on_exit=on_exit, log=log)


def main(argv):
    if "--restore" in argv[1:]:
        force = "--force" in argv[1:]
        lock = restore.take_lock(0)
        if lock is None and not force:
            log("a cast engine is running: its file is left to it")
            return 0
        steps = restore.restore(log=log, force=force)
        if steps:
            log("restored: %s" % ", ".join(steps))
        return 0
    if any(a in ("-h", "--help") for a in argv[1:]):
        print(__doc__.strip())
        return 0
    from gi.repository import GLib
    # One engine at a time: the Cast page may start a new one while the
    # old one is still putting the desktop back (Disconnect takes up to
    # DISCONNECT_DEADLINE): wait for it a little longer than that.
    try:
        wait = float(os.environ.get("KITE_CAST_LOCK_WAIT") or DISCONNECT_DEADLINE + 4)
    except ValueError:
        wait = DISCONNECT_DEADLINE + 4
    lock = restore.take_lock(wait)
    if lock is None:
        log("another kite-cast is still running")
        sys.stdout.write(json.dumps({"event": "ready", "supported": False, "reason": "busy"}) + "\n")
        sys.stdout.flush()
        return 1
    testing = os.environ.get("KITE_CAST_TEST") == "1"
    pretend_display = os.environ.get("KITE_CAST_TEST") in ("1", "p2p")
    # A file left by an engine that crashed: undo it before anything else.
    leftover = restore.restore(log=log)
    if leftover:
        log("undid what an earlier run left: %s" % ", ".join(leftover))
    loop = GLib.MainLoop()
    rfile = restore.RestoreFile()
    out = sys.stdout

    def write(text):
        try:
            out.write(text)
            out.flush()
        except (OSError, ValueError):
            pass
    run, ipc = restore.default_run, restore.default_ipc
    scr = (screens.TestScreens if testing else screens.Screens)(rfile, run, ipc, log)
    port = int(os.environ.get("KITE_CAST_RTSP_PORT") or rtsp.wfd.RTSP_PORT)
    snd = (audio.TestAudio if testing else audio.CastAudio)(rfile, run, log)
    engine = Engine(write, p2p.backend(log), scr, snd,
                    awake.Awake(log=log, logind=not pretend_display), rfile,
                    test_source if testing else default_source, rtsp_port=port,
                    on_quit=loop.quit, remember_encoder=not testing)

    buf = [b""]

    def on_stdin(fd, cond):
        data = b""
        if cond & GLib.IO_IN:
            try:
                data = os.read(fd, 65536)
            except OSError:
                data = b""
        if not data:
            log("stdin closed: ending")
            engine.quit()
            return False
        buf[0] += data
        while b"\n" in buf[0]:
            line, buf[0] = buf[0].split(b"\n", 1)
            if line.strip():
                try:
                    engine.command(line.decode("utf-8", "replace"))
                except Exception:                     # noqa: BLE001 - keep reading stdin whatever happens
                    log("fault:\n%s" % traceback.format_exc().rstrip())
        return True
    GLib.io_add_watch(0, GLib.PRIORITY_DEFAULT, GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, on_stdin)

    def on_signal():
        log("signal: ending now")
        engine.shutdown_now()
        loop.quit()
        return False
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        GLib.unix_signal_add(GLib.PRIORITY_HIGH, sig, on_signal)

    engine.start()
    try:
        loop.run()
    finally:
        engine.shutdown_now()
        # Whatever is still listed (a step that failed above): from the file.
        if rfile.ours():
            restore.restore(rfile.path, log=log, force=True)
        lock.close()
    return 0
