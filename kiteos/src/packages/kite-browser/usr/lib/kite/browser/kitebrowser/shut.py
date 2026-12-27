"""What the process of a page is kept from, beyond WebKit's own sandbox: the microphone and what other apps play, the
cameras, the sound chips. WebKitGTK gives all of them to every page and has no switch for it. A page that has not taken
over its process never came near them without a question; one that has now does not either.

    Sound    pages get a socket of ours in place of the sound server's. kite-browser-sound (../../../../browser/sound)
             listens there, hands on what is played, and refuses to record but to a process named here: the one of a page
             somebody has said yes to, for as long as it listens.
    Cameras  the part inside each page's process shuts away every video device but the film decoder (kite-web.c, Landlock).
             A camera comes through the portal, which remembers one answer for each app. The browser itself needs it to look
             for cameras, before it can ask anybody; so its pages go by another name there (PAGES), and that one's answer is
             given here for as long as a page films, after our own question, and taken back.
"""
import contextlib
import fcntl
import functools
import os
import socket
import struct
import sys

from gi.repository import Gio, GLib

from . import LIB

TOOL = os.path.join(LIB, "kite-browser-sound")
PAGES = "org.kiteos.Browser.Pages"               # what the process of a page is called by the portals and the sandbox
VIDIOC_QUERYCAP = 0x80685600
M2M = 0x8000 | 0x4000                           # V4L2_CAP_VIDEO_M2M, ..._M2M_MPLANE: pictures in, pictures out: a codec, no camera


def decoders(folder="/dev"):
    """The video devices that are codecs."""
    return list(_codecs(folder, tuple(sorted(name for name in os.listdir(folder) if name.startswith("video")))))


@functools.lru_cache
def _codecs(folder, names):
    """Each of NAMES is asked once what it is, and again only when there are others: to open a camera can wake it."""
    found = []
    for name in names:
        try:
            fd = os.open(os.path.join(folder, name), os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)
        except OSError:
            continue
        try:
            answer = fcntl.ioctl(fd, VIDIOC_QUERYCAP, bytes(104))
            if struct.unpack_from("<I", answer, 88)[0] & M2M:      # device_caps
                found.append(name)
        except OSError:
            pass
        finally:
            os.close(fd)
    return tuple(found)


class Sound:
    """The socket pages get, and who may record. No timer, and nothing runs while no page plays or listens."""

    def __init__(self):
        self.child = self.listener = None
        self.waiting = {}                       # line that was sent: what to do when it counts
        self.may = set()
        run = GLib.get_user_runtime_dir()
        self.folder = os.path.join(run, "kite-browser")
        self.path = os.path.join(self.folder, "sound")
        told = (os.environ.get("PULSE_SERVER") or "").removeprefix("unix:")
        # (ours, when the browser has started itself anew)
        self.server = told if told.startswith("/") and not told.startswith(self.folder + "/") else os.path.join(run, "pulse", "native")

    def start(self):
        """Before the first page: WebKit puts into its sandbox what is there then."""
        if self.listener is not None or not os.access(TOOL, os.X_OK):
            if self.listener is None:
                print("kite-browser: %s is missing: pages have no sound" % TOOL, file=sys.stderr, flush=True)
                os.environ["PULSE_SERVER"] = "unix:" + os.path.join(self.folder, "none")
            return
        os.makedirs(self.folder, mode=0o700, exist_ok=True)
        try:
            os.unlink(self.path)
        except FileNotFoundError:
            pass
        self.listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM | socket.SOCK_CLOEXEC)
        self.listener.bind(self.path)
        os.chmod(self.path, 0o600)
        self.listener.listen(32)
        os.environ["PULSE_SERVER"] = "unix:" + self.path
        self._run()

    def _run(self):
        """Its descriptor 3 is the listener, which stays open here: were it ever to end, it is started again and nobody
        who asks meanwhile is turned away."""
        launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDIN_PIPE | Gio.SubprocessFlags.STDOUT_PIPE)
        launcher.take_fd(os.dup(self.listener.fileno()), 3)
        launcher.unsetenv("PULSE_SERVER")
        try:
            self.child = child = launcher.spawnv([TOOL, self.server])
        except GLib.Error as why:
            print("kite-browser: no sound:", why.message, file=sys.stderr, flush=True)
            return
        self.lines = Gio.DataInputStream.new(child.get_stdout_pipe())
        self._listen(child)
        for pid in self.may:
            self._say("+%d" % pid)

    def _listen(self, child):
        def heard(lines, result):
            try:
                line, _length = lines.read_line_finish_utf8(result)
            except GLib.Error:
                line = None
            if line is None:
                waiting, self.waiting = self.waiting, {}
                for then in waiting.values():
                    then()                      # (without it nobody records: the page hears that by itself)
                if self.child is child and self.listener is not None:
                    self.child = None
                    GLib.timeout_add_seconds(1, lambda: self.listener is not None and self._run() and False)
                return
            then = self.waiting.pop(line, None)
            if then:
                then()
            self._listen(child)
        self.lines.read_line_async(GLib.PRIORITY_DEFAULT, None, heard)

    def _say(self, line):
        try:
            self.child.get_stdin_pipe().write_all((line + "\n").encode(), None)
            return True
        except (GLib.Error, AttributeError):
            return False

    def allow(self, pid, then):
        """THEN() once process PID may record."""
        self.may.add(pid)
        line = "+%d" % pid
        if line in self.waiting:
            before = self.waiting[line]
            self.waiting[line] = lambda: (before(), then())
        elif self._say(line):
            self.waiting[line] = then
        else:
            then()

    def refuse(self, pid):
        """No more; what it records just now ends."""
        if pid in self.may:
            self.may.discard(pid)
            self._say("-%d" % pid)

    def close(self):
        listener, self.listener = self.listener, None
        if listener is not None:
            listener.close()
            try:
                os.unlink(self.path)
            except OSError:
                pass
        if self.child is not None:
            try:
                self.child.get_stdin_pipe().close(None)
            except GLib.Error:
                pass


@contextlib.contextmanager
def named_for_pages():
    """WebKit asks for the program's name once, when the first process for pages begins, and gives it to all of them
    (wtf/glib/Application.cpp). While this lasts the program goes by PAGES."""
    app, named = Gio.Application.get_default(), Gio.Application.new(PAGES, Gio.ApplicationFlags.NON_UNIQUE)
    named.set_default()                     # (GIO keeps no hold of it: gone with NAMED)
    try:
        yield
    finally:
        if app is not None:
            app.set_default()


def camera(yes, done=None):
    """The portal's own memory of who may film: "yes" for pages while one does so with somebody's consent, "no" at all other
    times. Its question would be the second for the same thing, and its "yes" would count for every page, for good.
    (Where there is no portal there is no camera for pages either.)"""
    def answered(bus, result):
        try:
            bus.call_finish(result)
        except GLib.Error:
            pass
        if done:
            done()
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        bus.call("org.freedesktop.impl.portal.PermissionStore", "/org/freedesktop/impl/portal/PermissionStore",
                 "org.freedesktop.impl.portal.PermissionStore", "SetPermission",
                 GLib.Variant("(sbssas)", ("devices", True, "camera", PAGES, ["yes" if yes else "no"])), None,
                 Gio.DBusCallFlags.NONE, 3000, None, answered)
    except GLib.Error:
        if done:
            done()


__all__ = ["Sound", "camera", "decoders"]
