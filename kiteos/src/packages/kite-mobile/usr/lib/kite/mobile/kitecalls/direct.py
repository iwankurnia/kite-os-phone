"""The modem's daemon itself (/run/kite-modem/events, docs/MODEM.md), for what ModemManager
does not do: say that a line was busy, and call for help when the SIM card is missing
or locked. ModemManager has no calls for such a modem and leaves its radio off.

Connected only while there is a call."""
import os
import socket
import sys

from gi.repository import GLib

EVENTS = os.environ.get("KITE_MODEM_EVENTS", "/run/kite-modem/events")
LINE = 4096


class Direct:
    def __init__(self, told):
        """TOLD(words): a line of the daemon, as a list; ["gone"] when it has ended."""
        self.told, self.socket, self.source, self.buffer = told, None, 0, b""

    @staticmethod
    def there():
        return os.path.exists(EVENTS)

    def want(self, on):
        """Connected or not. -> True when it is"""
        if on and self.socket is None:
            try:
                self.socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM | socket.SOCK_CLOEXEC)
                self.socket.settimeout(1)
                self.socket.connect(EVENTS)
                self.socket.setblocking(False)
            except OSError:
                self.close()
                return False
            self.source = GLib.io_add_watch(self.socket.fileno(), GLib.PRIORITY_DEFAULT, GLib.IOCondition.IN | GLib.IOCondition.HUP, self._read)
        elif not on:
            self.close()
        return self.socket is not None

    def say(self, line):
        """-> True when the daemon has it."""
        if not self.want(True):
            return False
        try:
            self.socket.sendall(line.encode("ascii") + b"\n")
        except OSError as e:
            print("kite-calls: the modem's daemon: %s" % e.strerror, file=sys.stderr, flush=True)
            self.close()
            return False
        return True

    def _read(self, *_):
        try:
            part = self.socket.recv(LINE)
        except BlockingIOError:
            return True
        except OSError:
            part = b""
        if not part:
            self.source = 0
            self.close()
            self.told(["gone"])
            return False
        lines = (self.buffer + part).split(b"\n")
        self.buffer = lines.pop()[:LINE]
        for line in lines:
            if self.socket is not None:                     # TOLD may have closed it
                self.told(line.decode("ascii", "replace").split())
        return self.socket is not None

    def close(self):
        if self.source:
            GLib.source_remove(self.source)
            self.source = 0
        if self.socket is not None:
            self.socket.close()
            self.socket = None
        self.buffer = b""
