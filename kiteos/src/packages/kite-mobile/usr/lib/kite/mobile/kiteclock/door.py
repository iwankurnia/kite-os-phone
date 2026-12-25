"""An alarm can be stopped on the sign-in screen, before its owner has signed in.

It rings as the owner's service, and the sign-in screen is another account's, so
there is a small door between the two, and only while something rings:

    /run/kite-alarm/UID/PID      made by the ringer, gone when it stops ringing
    it says                      "alarm 06:30 snooze stop", or "timer 06:30 stop"
    it takes                     one of the words "snooze" and "stop"

No name, no list and no other word. The folder can be entered by its owner and the
sign-in's account alone (user@.service.d/kite-alarm-door.conf), and both sides look at
who is at the other end (SO_PEERCRED)."""
import os
import pwd
import re
import socket
import struct
import sys
import time

from gi.repository import Gio, GLib

ROOT = os.environ.get("KITE_ALARM_DOORS", "/run/kite-alarm")
SIGN_IN = "_greetd"
SAYS = re.compile(r"(alarm|timer) ([01]\d|2[0-3]):([0-5]\d)( snooze)? stop\n")
AT_ONCE = 4                     # who may stand at the door
READ = GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR


def who(peer):
    """The account at the other end."""
    return struct.unpack("3i", peer.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[1]


def may_ask():
    try:
        return {os.getuid(), pwd.getpwnam(SIGN_IN).pw_uid}
    except KeyError:
        return {os.getuid()}


class Door:
    """The ringer's side. ANSWER("snooze" or "stop") is called once."""

    def __init__(self, kind, snooze, answer):
        self.says = ("%s %s%s stop\n" % (kind, time.strftime("%H:%M"), " snooze" if snooze else "")).encode()
        self.takes = ("snooze", "stop") if snooze else ("stop",)
        self.answer, self.peers, self.watch, self.socket = answer, {}, 0, None
        self.path = os.path.join(ROOT, str(os.getuid()), str(os.getpid()))
        ear = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM | socket.SOCK_NONBLOCK | socket.SOCK_CLOEXEC)
        try:
            self.sweep()
            ear.bind(self.path + ".new")
            os.chmod(self.path + ".new", 0o660)
            ear.listen(AT_ONCE)
            os.rename(self.path + ".new", self.path)        # who sees it can come in
        except OSError:                                     # not a phone, or no such folder: it rings all the same
            ear.close()
            return
        self.socket = ear
        self.watch = GLib.io_add_watch(ear.fileno(), GLib.PRIORITY_DEFAULT, READ, self.comes)

    def sweep(self):
        """Doors of ringers that were killed."""
        folder = os.path.dirname(self.path)
        for name in os.listdir(folder):
            if not os.path.exists("/proc/" + name.split(".")[0]):
                os.unlink(os.path.join(folder, name))

    def comes(self, *_):
        try:
            peer = self.socket.accept()[0]
        except OSError:
            return True
        peer.setblocking(False)
        try:
            if len(self.peers) < AT_ONCE and who(peer) in may_ask():
                peer.send(self.says)
                self.peers[peer] = GLib.io_add_watch(peer.fileno(), GLib.PRIORITY_DEFAULT, READ, lambda *_a: self.hears(peer))
                return True
        except OSError:
            pass
        peer.close()
        return True

    def hears(self, peer):
        try:
            word = peer.recv(16).decode("ascii", "replace").strip()
        except BlockingIOError:
            return True
        except OSError:
            word = ""
        self.peers.pop(peer, None)
        peer.close()
        if word in self.takes and self.socket is not None:
            self.answer(word)
        return False

    def close(self):
        if self.socket is None:
            return
        GLib.source_remove(self.watch)
        self.socket.close()
        self.socket = None
        try:
            os.unlink(self.path)
        except OSError:
            pass
        for peer, watch in self.peers.items():
            GLib.source_remove(watch)
            peer.close()
        self.peers.clear()


class Visitor:
    """The sign-in screen's side: what AlarmView (kitecalls.callscreens) shows and asks. It waits for a
    door to appear (inotify); CHANGED() when .Alarm is another."""

    def __init__(self, changed):
        self.changed, self.watches, self.open = changed, {}, []
        self.look(ROOT)

    @property
    def Alarm(self):
        return self.open[0]["about"] if self.open else None

    @property
    def path(self):
        """Which one .Alarm is."""
        return self.open[0].get("path") if self.open else None

    def look(self, folder):
        """Now, and whenever something comes."""
        if folder not in self.watches:
            try:
                monitor = self.watches[folder] = Gio.File.new_for_path(folder).monitor_directory(Gio.FileMonitorFlags.NONE, None)
                monitor.connect("changed", self.moved)
            except GLib.Error as e:             # none left for this account: calls still show
                print("kite-clock: %s: %s" % (folder, e.message), file=sys.stderr, flush=True)
        try:
            for name in os.listdir(folder):
                self.found(os.path.join(folder, name))
        except OSError:
            pass

    def moved(self, _monitor, file, _other, event):
        if event == Gio.FileMonitorEvent.CREATED:
            self.found(file.get_path())

    def found(self, path):
        folder, name = os.path.split(path)
        if not name.isdigit():
            return
        if folder == ROOT:
            self.look(path)
        elif not any(d["path"] == path for d in self.open):
            self.knock(path, int(os.path.basename(folder)))

    def knock(self, path, owner):
        peer = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM | socket.SOCK_NONBLOCK | socket.SOCK_CLOEXEC)
        try:
            peer.connect(path)
            if who(peer) != owner:
                raise PermissionError
        except OSError:
            peer.close()
            return
        door = {"path": path, "peer": peer, "about": None}
        door["watch"] = GLib.io_add_watch(peer.fileno(), GLib.PRIORITY_DEFAULT, READ, lambda *_a: self.hears(door))

    def hears(self, door):
        try:
            text = door["peer"].recv(64).decode("ascii", "replace")
        except BlockingIOError:
            return True
        except OSError:
            text = ""
        said = SAYS.fullmatch(text) if door["about"] is None else None
        if said:
            door["about"] = {"id": len(self.open) + 1, "kind": said[1], "hour": int(said[2]), "minute": int(said[3]),
                             "snooze": -1 if said[4] else 0}        # for how long is not told
            self.open.append(door)
        else:                                                       # it stopped ringing
            door["peer"].close()
            if door in self.open:
                self.open.remove(door)
        self.changed()
        return bool(said)

    def do(self, method, _types, _number, answer):
        """AlarmView's way to say what was pressed."""
        if method == "AlarmAnswer" and self.open:
            try:
                self.open[0]["peer"].send({"dismiss": b"stop\n", "snooze": b"snooze\n"}[answer])
            except (KeyError, OSError):
                pass
