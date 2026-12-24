"""Hears when somebody calls a paused app over D-Bus.

A frozen program leaves its messages lying in the socket: whoever called it
waits 25 seconds and gets an error. So before an app is frozen, one connection
of this kind asks the bus for a copy of every method call and every signal
sent to that app by name (org.freedesktop.DBus.Monitoring, which the session
bus grants to its owner); the first one thaws the app, and the call, which is
still lying there, is answered a moment late. Broadcast signals do not count,
or every volume step would wake everything. Nothing wakes up while nobody
calls.

A connection can become a monitor once and for one set of rules, so a change
of the set makes a new one before the old one goes. Written on the socket
itself (about four message kinds are needed): GDBus hands messages to a thread
of its own, and Python's binding of its filters loses messages."""
import os
import socket
import struct

MAX_WAITING = 1 << 24


def pad(data, to):
    return data + b"\0" * (-len(data) % to)


def text(value):
    raw = value.encode()
    return struct.pack("<I", len(raw)) + raw + b"\0"


def call(serial, member, signature="", body=b"", interface="org.freedesktop.DBus"):
    """A method call to the bus itself, marshalled."""
    fields = b""
    for code, kind, value in ((1, "o", "/org/freedesktop/DBus"), (6, "s", "org.freedesktop.DBus"),
                              (2, "s", interface), (3, "s", member)):
        fields = pad(fields, 8) + bytes((code, 1)) + kind.encode() + b"\0" + text(value)
    if signature:
        fields = pad(fields, 8) + bytes((8, 1)) + b"g\0" + bytes((len(signature),)) + signature.encode() + b"\0"
    head = struct.pack("<cBBBII", b"l", 1, 0, 1, len(body), serial)
    return pad(head + struct.pack("<I", len(fields)) + fields, 8) + body


def become_monitor(serial, rules):
    items = b""
    for rule in rules:
        items = pad(items, 4) + text(rule)
    return call(serial, "BecomeMonitor", "asu", pad(struct.pack("<I", len(items)) + items, 4) + struct.pack("<I", 0),
                "org.freedesktop.DBus.Monitoring")


def split(data):
    """(message, rest) when DATA holds a whole one, else (None, DATA). A
    message is (type, {field code: text or number}). Raises ValueError for
    what is no D-Bus message."""
    if len(data) < 16:
        return None, data
    order = {b"l": "<", b"B": ">"}.get(data[:1])
    if order is None:
        raise ValueError("not a message")
    size, _serial, fields = struct.unpack_from(order + "III", data, 4)
    end = (16 + fields + 7) // 8 * 8 + size
    if end > MAX_WAITING:
        raise ValueError("too large")
    if len(data) < end:
        return None, data
    out, at = {}, 16
    while at < 16 + fields:
        at = (at + 7) // 8 * 8
        code, length = data[at], data[at + 1]
        kind = data[at + 2:at + 2 + length]
        at += 3 + length
        if kind in (b"s", b"o"):
            at = (at + 3) // 4 * 4
            n = struct.unpack_from(order + "I", data, at)[0]
            out[code] = data[at + 4:at + 4 + n].decode("utf-8", "replace")
            at += 5 + n
        elif kind == b"u":
            at = (at + 3) // 4 * 4
            out[code] = struct.unpack_from(order + "I", data, at)[0]
            at += 4
        elif kind == b"g":
            at += 2 + data[at]
        else:
            raise ValueError("unknown field")
    return (data[1], out), data[end:]


def address_path(address):
    """The socket of a unix: bus address (its first usable part), as connect()
    wants it."""
    for part in (address or "").split(";"):
        if part.startswith("unix:"):
            values = dict(item.split("=", 1) for item in part[5:].split(",") if "=" in item)
            if "path" in values:
                return values["path"]
            if "abstract" in values:
                return "\0" + values["abstract"]
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    return os.path.join(runtime, "bus") if runtime else None


class Monitor:
    """A connection to the bus that hears calls to NAMES (unique names)."""

    def __init__(self, names, address=None, timeout=2.0):
        self.names = frozenset(names)
        self.data = b""
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM | socket.SOCK_CLOEXEC)
        try:
            self.sock.settimeout(timeout)
            self.sock.connect(address_path(address or os.environ.get("DBUS_SESSION_BUS_ADDRESS")))
            self.sock.sendall(b"\0AUTH EXTERNAL " + str(os.getuid()).encode().hex().encode() + b"\r\n")
            answer = b""
            while not answer.endswith(b"\r\n"):
                piece = self.sock.recv(256)
                if not piece:
                    raise OSError("the bus closed the connection")
                answer += piece
            if not answer.startswith(b"OK "):
                raise OSError("the bus refused: %r" % answer)
            rules = ["type='%s',destination='%s'" % (kind, name) for name in sorted(self.names)
                     for kind in ("method_call", "signal")]
            self.sock.sendall(b"BEGIN\r\n" + call(1, "Hello") + become_monitor(2, rules))
            while True:                                 # until the answer to the second
                message = self.next(wait=True)
                if message[1].get(5) == 2:
                    if message[0] != 2:
                        raise OSError("no monitor: %s" % message[1].get(4))
                    break
            self.sock.setblocking(False)
        except (OSError, TypeError, ValueError) as e:
            self.sock.close()
            raise OSError(str(e)) from e

    def next(self, wait=False):
        while True:
            message, self.data = split(self.data)
            if message is not None:
                return message
            try:
                piece = self.sock.recv(65536)
            except BlockingIOError:
                if wait:
                    raise OSError("the bus did not answer") from None
                return None
            if not piece:
                raise OSError("the bus has gone")
            self.data += piece

    def fileno(self):
        return self.sock.fileno()

    def called(self):
        """[(destination as the caller wrote it, sender)] of what has come in.
        Raises OSError when the bus has gone."""
        out = []
        try:
            while True:
                message = self.next()
                if message is None:
                    return out
                # not what the bus itself says, to this connection for one (NameLost)
                if message[0] in (1, 4) and message[1].get(6) and message[1].get(7) != "org.freedesktop.DBus":
                    out.append((message[1][6], message[1].get(7, "")))
        except ValueError as e:
            raise OSError(str(e)) from e

    def close(self):
        self.sock.close()
