"""The Wi-Fi Display session, source side: we are the RTSP server on TCP
7236, the display (the sink) connects once the Wi-Fi Direct group is up.

    session = SourceSession(write, local_ip="192.168.49.1")
    session.on_play = lambda transport: ...     # start sending RTP
    session.on_end = lambda reason: ...         # "teardown", "closed", ...
    session.start()                             # M1
    session.feed(bytes_from_socket)
    session.stop()                              # our own end: M5 TEARDOWN trigger

Order: M1 OPTIONS (us) and M2 OPTIONS (the sink) in any order, then M3
GET_PARAMETER, M4 SET_PARAMETER (the mode), M5 trigger SETUP, M6 SETUP and
M7 PLAY from the sink. While playing, M16 keep-alive every 25 s. Every
sink request is answered with its own CSeq.

`Server` accepts the connection in the GLib main loop and joins a socket to
a session; the session itself does no I/O, so tests drive it directly.

Costs: nothing until a display connects; then one socket watch and, while
casting, one timer every 25 s.
"""
import random
import socket

from . import wfd

REQUEST_TIMEOUT = 15        # seconds a sink may take to answer M1, M3, M4, M5
SETUP_TIMEOUT = 30          # from the first message to PLAY
TEARDOWN_WAIT = 2           # our own stop: how long the sink may take to send TEARDOWN

# Why a session ended (on_end's argument).
ENDS = ("teardown", "closed", "timeout", "refused", "format", "protocol", "lost", "stopped")


class GLibTimers:
    """Timers on the GLib main loop (the default)."""

    def add(self, seconds, fn):
        from gi.repository import GLib

        def fire():
            fn()
            return False
        return GLib.timeout_add(int(seconds * 1000), fire)

    def cancel(self, handle):
        if handle:
            from gi.repository import GLib
            GLib.source_remove(handle)


class SourceSession:
    def __init__(self, write, local_ip, battery_saver=False, timers=None, log=None, server_port=19000,
                 session_id=None):
        self.write = write
        self.local_ip = local_ip
        self.battery_saver = battery_saver
        self.timers = timers or GLibTimers()
        self.log = log or (lambda text: None)
        self.server_port = server_port
        self.session_id = session_id or "%08d" % random.randint(10000000, 99999999)
        self.parser = wfd.RtspParser()
        self.cseq = 0
        self.pending = {}            # our CSeq -> (what, timer)
        self.state = "new"
        self.m1_done = self.m2_seen = False
        self.sink = None
        self.choice = None
        self.transport = None
        self.guard = None
        self.keepalive = None
        self.stop_timer = None
        self.ended = None
        # Set by the owner.
        self.on_choice = lambda choice: None
        self.on_play = lambda transport: None
        self.on_idr = lambda: None
        self.on_end = lambda reason: None

    # ------------------------------------------------------------ out
    def _send_request(self, what, method, uri, headers=(), body=""):
        self.cseq += 1
        timer = self.timers.add(REQUEST_TIMEOUT, lambda c=self.cseq: self._timed_out(c))
        self.pending[self.cseq] = (what, timer)
        self.log("> %s %s (CSeq %d)" % (method, what, self.cseq))
        self._write(wfd.request(method, uri, self.cseq, headers, body))

    def _write(self, data):
        try:
            self.write(data)
        except OSError as e:
            self.log("write failed: %s" % e)
            self._end("closed")

    def _answer(self, req, status=200, headers=(), body=""):
        cseq = req.cseq if req.cseq is not None else 0
        self._write(wfd.response(status, cseq, headers, body))

    # ------------------------------------------------------------ in
    def start(self):
        self.state = "options"
        self.guard = self.timers.add(SETUP_TIMEOUT, lambda: self._end("timeout") if self.state != "playing" else None)
        self._send_request("M1", "OPTIONS", "*", [("Require", "org.wfa.wfd1.0")])

    def feed(self, data):
        if self.ended:
            return
        try:
            messages = self.parser.feed(data)
        except wfd.ProtocolError as e:
            self.log("cannot read the display's message: %s" % e)
            self._end("protocol")
            return
        for msg in messages:
            if self.ended:
                return
            if msg.is_request:
                self._request(msg)
            else:
                self._response(msg)

    def peer_closed(self):
        self._end("closed")

    def _response(self, msg):
        entry = self.pending.pop(msg.cseq, None)
        if entry is None:
            # Some sinks answer with a CSeq of their own: take it as the
            # answer to the oldest request still waiting.
            if not self.pending:
                return
            oldest = min(self.pending)
            entry = self.pending.pop(oldest)
        what, timer = entry
        self.timers.cancel(timer)
        self.log("< %d for %s" % (msg.status, what))
        if what == "M16":
            return                   # alive; any status will do
        if what == "TEARDOWN":
            return
        if msg.status != 200:
            self._end("refused")
            return
        if what == "M1":
            self.m1_done = True
            self._maybe_m3()
        elif what == "M3":
            try:
                self.sink = wfd.SinkCaps.from_parameters(wfd.parse_parameters(msg.body))
                self.choice = wfd.choose(self.sink, self.battery_saver)
            except wfd.ProtocolError as e:
                self.log("no picture format in common: %s" % e)
                self._end("format")
                return
            self.log("chose %dx%d@%d profile %02X level %02X audio %s" % (
                self.choice.width, self.choice.height, self.choice.fps, self.choice.profile,
                self.choice.level, "AAC" if self.choice.audio else "none"))
            self.on_choice(self.choice)
            if self.ended:
                return
            self.state = "m4"
            self._send_request("M4", "SET_PARAMETER", wfd.URL_WFD,
                               body=wfd.m4_body(self.choice, self.local_ip, self.sink.rtp_ports))
        elif what == "M4":
            self.state = "m5"
            self._send_request("M5", "SET_PARAMETER", wfd.URL_WFD, body=wfd.trigger_body("SETUP"))
        elif what == "M5":
            self.state = "setup"

    def _maybe_m3(self):
        if self.m1_done and self.m2_seen and self.state == "options":
            self.state = "m3"
            self._send_request("M3", "GET_PARAMETER", wfd.URL_WFD, body=wfd.m3_body())

    def _session_header(self):
        return ("Session", "%s;timeout=%d" % (self.session_id, wfd.SESSION_TIMEOUT))

    def _request(self, req):
        self.log("< %s %s (CSeq %s)" % (req.method, req.uri, req.cseq))
        method = req.method
        if method == "OPTIONS":
            self._answer(req, 200, [("Public", wfd.PUBLIC)])
            if self.ended:
                return
            self.m2_seen = True
            self._maybe_m3()
        elif method == "SETUP":
            ports = wfd.parse_transport(req.get("Transport"))
            if ports is None:
                if self.sink is not None and self.sink.rtp_ports:
                    ports = (self.sink.rtp_ports[0], None)
                else:
                    self._answer(req, 461)
                    self._end("protocol")
                    return
            first, last = ports
            if self.choice is None:              # SETUP before M3/M4: answer, but we cannot play yet
                self._answer(req, 455)
                return
            client = "%d-%d" % (first, last) if last else "%d" % first
            server = "%d-%d" % (self.server_port, self.server_port + 1)
            if self.state in ("stopping", "ended"):
                self._answer(req, 455)
                return
            self.transport = {"rtp_port": first, "rtcp_port": last}
            self.state = "play"
            self._answer(req, 200, [self._session_header(),
                                    ("Transport", "RTP/AVP/UDP;unicast;client_port=%s;server_port=%s" % (client, server))])
        elif method == "PLAY":
            if self.transport is None or self.state in ("stopping", "ended"):
                self._answer(req, 455)
                return
            self._answer(req, 200, [self._session_header(), ("Range", "npt=now-")])
            if self.ended:                       # the answer could not be sent
                return
            if self.state != "playing":
                self.state = "playing"
                self.timers.cancel(self.guard)
                self.guard = None
                self._schedule_keepalive()
                self.on_play(dict(self.transport, choice=self.choice))
        elif method == "PAUSE":
            self._answer(req, 200, [self._session_header()])
        elif method == "TEARDOWN":
            self._answer(req, 200, [self._session_header()])
            self._end("stopped" if self.state == "stopping" else "teardown")
        elif method == "GET_PARAMETER":
            self._answer(req, 200)                   # the sink's keep-alive
        elif method == "SET_PARAMETER":
            params = wfd.parse_parameters(req.body)
            self._answer(req, 200)
            if self.ended:
                return
            if "wfd_idr_request" in params:
                self.on_idr()
        else:
            self._answer(req, 501)

    def _schedule_keepalive(self):
        self.keepalive = self.timers.add(wfd.KEEPALIVE, self._send_keepalive)

    def _send_keepalive(self):
        self.keepalive = None
        if self.state != "playing" or self.ended:
            return
        if any(what == "M16" for what, _t in self.pending.values()):
            self._end("lost")
            return
        self._send_request("M16", "GET_PARAMETER", wfd.URL_STREAM, [("Session", self.session_id)])
        self._schedule_keepalive()

    def _timed_out(self, cseq):
        entry = self.pending.pop(cseq, None)
        if entry is None or self.ended:
            return
        what = entry[0]
        self.log("no answer to %s" % what)
        if what == "TEARDOWN":
            self._end("stopped")
        else:
            self._end("lost" if what == "M16" else "timeout")

    def stop(self):
        """Our own end: ask the sink to tear down, give it TEARDOWN_WAIT to
        do so, then end (on_end("stopped")) either way."""
        if self.ended:
            return
        if self.state in ("new", "options", "m3"):
            self._end("stopped")
            return
        self.state = "stopping"
        self.timers.cancel(self.keepalive)
        self.keepalive = None
        # Its own timer, outside `pending`: no answer (the sink's 200, a late
        # keep-alive answer taken by CSeq fallback) can cancel it. Only the
        # sink's TEARDOWN or the socket closing ends the session sooner.
        self.stop_timer = self.timers.add(TEARDOWN_WAIT, lambda: self._end("stopped"))
        self.cseq += 1
        self.pending[self.cseq] = ("TEARDOWN", None)
        self._write(wfd.request("SET_PARAMETER", wfd.URL_WFD, self.cseq, [("Session", self.session_id)],
                                wfd.trigger_body("TEARDOWN")))

    def _end(self, reason):
        if self.ended:
            return
        self.ended = reason
        self.state = "ended"
        for _what, timer in self.pending.values():
            self.timers.cancel(timer)
        self.pending.clear()
        for t in (self.guard, self.keepalive, self.stop_timer):
            self.timers.cancel(t)
        self.guard = self.keepalive = self.stop_timer = None
        self.log("session ended: %s" % reason)
        self.on_end(reason)


class Server:
    """TCP listener for the display's control connection. The engine decides
    which connection may talk (see Engine._connection)."""

    def __init__(self, on_connection, host="0.0.0.0", port=wfd.RTSP_PORT, log=None):
        self.on_connection = on_connection
        self.log = log or (lambda text: None)
        self.busy = None
        self.source = None
        self.sock = None
        self._listen(host, port)
        self.port = self.sock.getsockname()[1]

    def _listen(self, host, port, iface=None):
        from gi.repository import GLib
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            if iface:
                # Only packets that came in on the group's interface (allowed
                # without privileges on Linux 5.7 and later; skipped otherwise).
                try:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, iface.encode())
                except OSError as e:
                    self.log("cannot tie the listener to %s: %s" % (iface, e))
            sock.bind((host, port))
            sock.listen(4)
        except OSError:
            sock.close()
            raise
        sock.setblocking(False)
        self.sock = sock
        self.source = GLib.io_add_watch(sock.fileno(), GLib.PRIORITY_DEFAULT, GLib.IO_IN, self._accept)

    def restrict(self, host, iface):
        """Listen on HOST (our group address) on IFACE only from now on.
        False (and still listening as before) when that cannot be done."""
        old_host = self.sock.getsockname()[0]
        self._close_listener()
        try:
            self._listen(host, self.port, iface)
            return True
        except OSError as e:
            self.log("cannot listen on %s:%d only (%s)" % (host, self.port, e))
            self._listen(old_host, self.port)
            return False

    def _accept(self, _fd, _cond):
        try:
            conn, addr = self.sock.accept()
        except OSError:
            return True
        self.on_connection(Connection(conn, addr))
        return True

    def _close_listener(self):
        from gi.repository import GLib
        if self.source:
            GLib.source_remove(self.source)
            self.source = None
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None

    def close(self):
        self._close_listener()


class Connection:
    """One display's control socket in the main loop: on_data(bytes) and
    on_closed() are set by the owner."""

    def __init__(self, sock, addr):
        from gi.repository import GLib
        self.sock = sock
        self.peer_ip = addr[0]
        self.local_ip = sock.getsockname()[0]
        self.closed = False
        self.on_data = lambda data: None
        self.on_closed = lambda: None
        sock.setblocking(True)
        sock.settimeout(5)
        self.source = GLib.io_add_watch(sock.fileno(), GLib.PRIORITY_DEFAULT,
                                        GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, self._ready)

    def _ready(self, _fd, cond):
        from gi.repository import GLib
        data = b""
        if cond & GLib.IO_IN:
            try:
                data = self.sock.recv(65536)
            except OSError:
                data = b""
        if not data:
            self.source = None
            self.close()
            self.on_closed()
            return False
        self.on_data(data)
        return True

    def write(self, data):
        if self.closed:
            raise OSError("closed")
        self.sock.sendall(data)

    def close(self):
        if self.closed:
            return
        self.closed = True
        if self.source:
            from gi.repository import GLib
            GLib.source_remove(self.source)
            self.source = None
        try:
            self.sock.close()
        except OSError:
            pass
