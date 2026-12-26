"""The compositor's IPC (Wayfire), for the shell's modules.

    wf.call("window-rules/list-outputs")    a question: one request, one answer, 2 s at most
    wf.order("scale/toggle")                an order: done as soon as the compositor gets to it; nobody waits
    wf.ask("kite-overview/add")             an order whose answer is wanted now; it is done even when that takes too long
    wf.views()                              the open app windows, newest focus first
    watch = wf.Watch(callback, ["plugin-activation-state-changed"])
    peek = wf.Watch(callback, method="kite-peek/watch")     # another plug-in's events
    wf.methods()                            # what the compositor offers
    watch = wf.Watch(callback, events, again=look)          # look() after a connection that was cut
    keys = wf.Watch(callback, method="command/register-binding", data={"binding": "KEY_ESC"})      # a key, until close()
    watch.close()

`Watch` keeps one connection open and calls `callback(event_dict)` from the
GLib main loop for each event: no thread, no timer. Everything here fails
soft: without a compositor socket `call` and `ask` raise `wf.Error`, `order`
says False and `Watch` simply never calls back.

`call` hangs up when no answer came in time, and Wayfire never reads what
somebody asked who has hung up: on a computer that was busy for two seconds a
click in the taskbar did nothing. What changes something therefore goes through
`order` or `ask`, which share one connection that stays (`Line`).

Wayfire waits for no reader: when a program stands still for seconds (swapping,
a sleep) its socket fills up and what follows is thrown away, now and then in
the middle of a message. `Watch` then opens a new connection and calls `again`,
so that its owner looks at the state anew instead of hearing nothing until the
next sign-in.
"""
import json
import os
import socket
import struct
import time


MOST = 32 << 20                 # bytes of one message: more is text read as a length, after a cut
AGAIN_MS = (1000, 2000, 5000, 15000, 60000)      # tries for a new connection; then the compositor is gone


class Error(Exception):
    pass


class Busy(Error):
    """The compositor is there and had no time to answer: no "no"."""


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
        chunk = sock.recv(min(n - len(buf), 1 << 16))       # (it takes room for all it is asked to)
        if not chunk:
            raise OSError("connection closed")
        buf += chunk
    return buf


def _receive(sock):
    (size,) = struct.unpack("<I", _read(sock, 4))
    if size > MOST:
        raise OSError("a message was cut")
    return json.loads(_read(sock, size).decode())


def knock(sock, path, seconds):
    """Connect. One that stands still has no room for more callers after a while and refuses the next at once:
    asked again for as long as SECONDS (then BlockingIOError)."""
    end = time.monotonic() + seconds
    while True:
        try:
            return sock.connect(path)
        except BlockingIOError:
            if time.monotonic() >= end:
                raise
            time.sleep(0.05)


def call(method, data=None, timeout=2.0):
    path = socket_path()
    if not path:
        raise Error("no compositor socket")
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            knock(s, path, timeout)
            _send(s, method, data)
            answer = _receive(s)
    except (TimeoutError, BlockingIOError) as e:
        raise Busy("compositor did not answer: %s" % e)
    except (OSError, ValueError) as e:
        raise Error("compositor did not answer: %s" % e)
    if isinstance(answer, dict) and "error" in answer:
        raise Error("%s: %s" % (method, answer["error"]))
    return answer


class Line:
    """One connection that stays, for orders: each waits its turn. Answers are read from the GLib main
    loop; LOG(text) hears of refusals."""
    FULL = 1.0                  # s to wait for room in the socket

    def __init__(self, log=lambda _text: None):
        self.log = log
        self.sock = self.source = None
        self.rest, self.waits = b"", []
        self.asking = False                          # ask() is reading: the others' THEN waits for the main loop

    def _open(self):
        if self.sock is not None:
            return True
        path = socket_path()
        if not path:
            return False
        from gi.repository import GLib
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            self.sock.settimeout(self.FULL)
            knock(self.sock, path, self.FULL)
        except OSError:
            self.close()
            return False
        self.source = GLib.io_add_watch(self.sock.fileno(), GLib.PRIORITY_DEFAULT, GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR,
                                        lambda *_a: self._take())
        return True

    def order(self, method, data=None, then=None):
        """THEN(answer) when it is done, THEN(None) when it was refused or the compositor went away.
        -> False when there is no compositor to tell (THEN is not called)."""
        for _again in range(2):                      # the compositor may be another one by now
            if not self._open():
                return False
            try:
                self.sock.settimeout(self.FULL)
                _send(self.sock, method, data)
            except OSError as e:
                self.log("%s: %s" % (method, e))
                self.close()                         # half a message may be in it
                continue
            self.waits.append((method, then))
            return True
        return False

    def ask(self, method, data=None, timeout=2.0):
        """The answer. Error when it was refused or takes longer; in the second case it is done all the same."""
        import select
        found = []
        if not self.order(method, data, found.append):
            raise Error("no compositor")
        end = time.monotonic() + timeout
        before, self.asking = self.asking, found.append
        try:
            while not found and self.sock is not None:
                left = end - time.monotonic()
                if left <= 0 or not select.select([self.sock], [], [], left)[0]:
                    raise Error("%s: no answer yet" % method)
                self._take()
        finally:
            self.asking = before
        if not found or found[0] is None:
            raise Error("%s: refused" % method)
        return found[0]

    def _done(self, then, answer):
        if then is None:
            return
        if self.asking and then != self.asking:
            from gi.repository import GLib
            GLib.idle_add(lambda: then(answer) and False)
            return
        try:
            then(answer)
        except Exception as e:                       # one listener must not cost the others their answer
            print("kiteshell.wf: %s" % e)

    def _take(self):
        """What has come. For GLib: whether to go on listening."""
        sock = self.sock
        if sock is None:
            return False
        try:
            sock.setblocking(False)
            part = sock.recv(1 << 16)
        except BlockingIOError:
            return True
        except OSError:
            part = b""
        if not part:
            self.close()
            return False
        self.rest += part
        while self.sock is sock and len(self.rest) >= 4:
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
            self._done(then, answer)
        return self.sock is sock

    def close(self):
        if self.source is not None:
            from gi.repository import GLib
            source, self.source = self.source, None
            GLib.source_remove(source)
        if self.sock is not None:
            self.sock.close()
            self.sock = None
        waits, self.waits, self.rest = self.waits, [], b""
        for _method, then in waits:
            self._done(then, None)


_line = Line(lambda text: print("kiteshell.wf: %s" % text))


def order(method, data=None, then=None):
    """Have the compositor do METHOD, now or as soon as it can: see Line.order."""
    return _line.order(method, data, then)


def ask(method, data=None, timeout=2.0):
    """As call, for what must be done even when the answer comes too late."""
    return _line.ask(method, data, timeout)


def order_views(views):
    """App windows only, the most recently focused first."""
    apps = [v for v in views if v.get("role") == "toplevel" and v.get("mapped", True)]
    return sorted(apps, key=lambda v: v.get("last-focus-timestamp", 0), reverse=True)


def views():
    return order_views(call("window-rules/list-views"))


_patience = 15.0                # s in this program's life that methods() waits beyond the usual two


def methods():
    """The IPC methods this compositor offers (a set; empty when it cannot
    tell), to see whether an optional plug-in such as kite-peek is there.
    Most ask once, as the shell starts, and a compositor that was busy just
    then was taken for one without the plug-ins until the next sign-in: no
    Task view, no edge swipes, no "Not responding". So it gets its time; there
    is nothing to show without it anyway."""
    global _patience
    began = time.monotonic()
    try:
        answer = call("list-methods", timeout=2.0 + _patience)
    except Error:
        return set()
    finally:
        _patience = max(0.0, _patience - max(0.0, time.monotonic() - began - 2.0))
    return set(answer.get("methods", [])) if isinstance(answer, dict) else set()


def knows(method, timeout=2.0):
    """Does this compositor offer METHOD? None: it is there and has not answered in time. That is no "no": who took it for one
    went without the plug-in until the next sign-in (the phone's gestures, its power key, "Not responding"). Beside methods(),
    which waits for it: a phone's shell shows Home meanwhile."""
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
    """Events from the compositor, delivered in the GLib main loop. With
    ON_CLOSE that is called when the connection was cut and nothing is
    opened: the owner sees to it (kitelife)."""

    def __init__(self, callback, events=None, method="window-rules/events/watch", again=None, data=None, on_close=None):
        self.callback, self.on_close = callback, on_close
        self.method, self.again = method, again
        self.data = data or ({"events": events} if events else {})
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
            knock(self.sock, path, 2.0)
            _send(self.sock, self.method, self.data)
            _receive(self.sock)                      # the "ok" answer
            self.source = GLib.io_add_watch(self.sock.fileno(), GLib.PRIORITY_DEFAULT,
                                            GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, self._ready)
            return True
        except (OSError, ValueError, ImportError):
            self.close()
            return False

    def _cut(self):
        """The connection ended, and not by close(): a new one soon."""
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
        if condition & (GLib.IO_HUP | GLib.IO_ERR):
            self._cut()
            return False
        try:
            event = _receive(self.sock)
        except (OSError, ValueError):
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
