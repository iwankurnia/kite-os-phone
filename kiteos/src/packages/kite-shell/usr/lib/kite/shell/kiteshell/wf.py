"""The compositor's IPC (Wayfire), for the shell's modules.

    wf.call("scale/toggle")                 one request, one answer
    wf.views()                              the open app windows, newest focus first
    watch = wf.Watch(callback, ["plugin-activation-state-changed"])
    peek = wf.Watch(callback, method="kite-peek/watch")     # another plug-in's events
    wf.methods()                            # what the compositor offers
    line = wf.Line()
    line.order("scale/toggle")              # done as soon as the compositor gets to it; nobody waits
    watch.close()

`Watch` keeps one connection open and calls `callback(event_dict)` from the
GLib main loop for each event: no thread, no timer. Everything here fails
soft: without a compositor socket `call` raises `wf.Error` and `Watch` simply
never calls back.
"""
import json
import os
import socket
import struct
import time


MOST = 1 << 25                  # bytes of one message
AGAIN_MS = (1000, 2000, 5000, 15000, 60000)      # tries for a new connection; then the compositor is gone


class Error(Exception):
    pass


class Busy(Error):
    """It is there, and had no time to answer."""


def socket_path():
    path = os.environ.get("WAYFIRE_SOCKET")
    if path:
        return path
    # For programs D-Bus or systemd started: kite-session's place for it, then
    # Wayfire's own (a session from before 2026.12.16), never another account's.
    guesses = []
    if os.environ.get("XDG_RUNTIME_DIR"):
        guesses.append(os.path.join(os.environ["XDG_RUNTIME_DIR"], "kite-wayfire.socket"))
    if os.environ.get("WAYLAND_DISPLAY"):
        guesses.append("/tmp/wayfire-%s.socket" % os.environ["WAYLAND_DISPLAY"])
    for guess in guesses:
        try:
            if os.lstat(guess).st_uid == os.getuid():
                return guess
        except OSError:
            continue
    return None


def _send(sock, method, data):
    payload = json.dumps({"method": method, "data": data or {}}).encode()
    sock.sendall(struct.pack("<I", len(payload)) + payload)


def _read(sock, n):
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(min(n - len(buf), 1 << 16))
        if not chunk:
            raise OSError("connection closed")
        buf += chunk
    return buf


def _receive(sock):
    (size,) = struct.unpack("<I", _read(sock, 4))
    if size > MOST:             # cut off in the middle of a message: this is not a length
        raise ValueError("not a message")
    return json.loads(_read(sock, size).decode())


def call(method, data=None, timeout=2.0):
    path = socket_path()
    if not path:
        raise Error("no compositor socket")
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            s.connect(path)
            _send(s, method, data)
            answer = _receive(s)
    except (TimeoutError, BlockingIOError) as e:            # (the second: so many wait already that nobody else may)
        raise Busy("compositor did not answer: %s" % e)
    except (OSError, ValueError) as e:
        raise Error("compositor did not answer: %s" % e)
    if isinstance(answer, dict) and "error" in answer:
        raise Error("%s: %s" % (method, answer["error"]))
    return answer


class Line:
    """One connection that stays, for orders. `call` hangs up when no answer has come in time, and
    then the compositor never reads what was asked: a phone that was busy for a second lost "Home"
    (seen in the emulator, 25 December 2026). Here an order waits its turn. Answers are read from the
    GLib main loop; LOG(text) hears of refusals."""
    FULL = 1.0                  # s to wait for room in the socket

    def __init__(self, log=lambda _text: None):
        self.log = log
        self.sock = self.source = None
        self.rest, self.waits = b"", []

    def _open(self):
        if self.sock is not None:
            return True
        path = socket_path()
        if not path:
            return False
        from gi.repository import GLib
        self.rest, self.waits = b"", []
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            self.sock.settimeout(self.FULL)
            for left in range(20, -1, -1):
                try:
                    self.sock.connect(path)
                    break
                except BlockingIOError:         # too many wait at its door
                    if not left:
                        raise
                    time.sleep(self.FULL / 20)
        except OSError:
            self.close()
            return False
        self.source = GLib.io_add_watch(self.sock.fileno(), GLib.PRIORITY_DEFAULT, GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR,
                                        lambda *_a: self._take())
        return True

    def order(self, method, data=None, then=None):
        """THEN(answer) when it is done. -> False when there is no compositor to tell."""
        for _again in range(2):                 # the compositor may be another one by now
            if not self._open():
                return False
            try:
                self.sock.settimeout(self.FULL)
                _send(self.sock, method, data)
            except OSError as e:
                self.log("%s: %s" % (method, e))
                self.close()                    # half a message may be in it
                continue
            self.waits.append((method, then))
            return True
        return False

    def ask(self, method, data=None, timeout=0.7):
        """The answer, or None when it takes longer; the order is done all the same."""
        import select
        found = []
        if not self.order(method, data, found.append):
            return None
        end = time.monotonic() + timeout
        while not found and self.sock is not None:
            left = end - time.monotonic()
            if left <= 0 or not select.select([self.sock], [], [], left)[0]:
                self.log("%s: no answer yet" % method)
                break
            self._take()
        return found[0] if found else None

    def _take(self):
        """What has come. For GLib: whether to go on listening."""
        if self.sock is None:
            return False
        try:
            self.sock.setblocking(False)
            part = self.sock.recv(1 << 16)
        except BlockingIOError:
            return True
        except OSError:
            part = b""
        if not part:
            self.close()
            return False
        self.rest += part
        while len(self.rest) >= 4:
            (size,) = struct.unpack("<I", self.rest[:4])
            if size > MOST:
                self.close()
                return False
            if len(self.rest) < 4 + size:
                break
            text, self.rest = self.rest[4:4 + size], self.rest[4 + size:]
            method, then = self.waits.pop(0) if self.waits else ("", None)
            try:
                answer = json.loads(text.decode())
            except ValueError:
                answer = None
            if isinstance(answer, dict) and "error" in answer:
                self.log("%s: %s" % (method, answer["error"]))
                answer = None
            if then is not None:
                then(answer)
        return True

    def close(self):
        if self.source is not None:
            from gi.repository import GLib
            source, self.source = self.source, None
            GLib.source_remove(source)
        if self.sock is not None:
            self.sock.close()
            self.sock = None


def order_views(views):
    """App windows only, the most recently focused first."""
    apps = [v for v in views if v.get("role") == "toplevel" and v.get("mapped", True)]
    return sorted(apps, key=lambda v: v.get("last-focus-timestamp", 0), reverse=True)


def views():
    return order_views(call("window-rules/list-views"))


def methods():
    """The IPC methods this compositor offers (a set; empty when it cannot
    tell), to see whether an optional plug-in such as kite-peek is there."""
    try:
        answer = call("list-methods")
    except Error:
        return set()
    return set(answer.get("methods", [])) if isinstance(answer, dict) else set()


def knows(method, timeout=2.0):
    """Does this compositor offer METHOD? None: it is there and has not answered in time. That is no "no": who took it for one
    went without the plug-in until the next sign-in (the phone's gestures, its power key, "Not responding")."""
    try:
        answer = call("list-methods", timeout=timeout)
    except Busy:
        return None
    except Error:
        return False
    return isinstance(answer, dict) and method in answer.get("methods", [])


def when_known(method, then, tries=30, patience=20.0):
    """THEN(does it offer METHOD?) on the main loop as soon as a busy compositor says so; asked beside it, nothing waits here."""
    import threading
    from gi.repository import GLib

    def ask():
        for again in range(tries):
            if again:
                time.sleep(min(again, 5))
            answer = knows(method, patience)
            if answer is not None:
                GLib.idle_add(lambda: then(answer) and False)
                return
    threading.Thread(target=ask, daemon=True).start()


class Watch:
    """Events from the compositor, delivered in the GLib main loop. It waits for
    no reader: when this program stood still for seconds, the connection may
    be cut, or go on in the middle of a message. Then a new one is opened and
    AGAIN() called, so that its owner looks at the state anew. With ON_CLOSE that
    is called instead, and nothing is opened: the owner sees to it."""

    def __init__(self, callback, events=None, method="window-rules/events/watch", on_close=None, again=None):
        self.callback = callback
        self.on_close, self.again = on_close, again
        self.method, self.data = method, {"events": events} if events else {}
        self.sock = None
        self.source = None
        self.tries = 0
        self.due = 0                                 # the timer of the next try
        self.open()

    def open(self):
        """True once connected."""
        path = socket_path()
        if not path:
            return False
        try:
            from gi.repository import GLib
            self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.sock.settimeout(2.0)
            self.sock.connect(path)
            _send(self.sock, self.method, self.data)
            _receive(self.sock)                      # the "ok" answer
            self.source = GLib.io_add_watch(self.sock.fileno(), GLib.PRIORITY_DEFAULT,
                                            GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, self._ready)
            return True
        except (OSError, ValueError, ImportError):
            self.close()
            return False

    def _cut(self):
        """The connection ended, and not by close()."""
        from gi.repository import GLib
        self.source = None
        self.close()
        if self.on_close is not None:
            self.on_close()
            return
        self.tries = 0
        self.due = GLib.timeout_add(AGAIN_MS[0], self._retry)

    def _retry(self):
        from gi.repository import GLib
        self.due = 0
        if self.open():
            if self.again is not None:
                try:
                    self.again()
                except Exception as e:
                    print("kiteshell.wf: %s" % e)
            return False
        self.tries += 1
        if self.tries < len(AGAIN_MS):
            self.due = GLib.timeout_add(AGAIN_MS[self.tries], self._retry)
        return False

    def _ready(self, _fd, condition):
        from gi.repository import GLib
        event = None
        if not condition & (GLib.IO_HUP | GLib.IO_ERR):
            try:
                event = _receive(self.sock)
            except (OSError, ValueError):
                pass
        if event is None:
            self._cut()
            return False
        try:
            self.callback(event)
        except Exception as e:                       # a listener must not end the watch
            print("kiteshell.wf: %s" % e)
        return True

    def close(self):
        if self.due:
            from gi.repository import GLib
            GLib.source_remove(self.due)
            self.due = 0
        if self.source is not None:
            from gi.repository import GLib
            GLib.source_remove(self.source)
            self.source = None
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None
