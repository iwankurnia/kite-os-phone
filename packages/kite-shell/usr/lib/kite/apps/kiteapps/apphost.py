"""The parts of kite-apphost that need no GTK (tested by
tests/shell/test_apps_host.py): which apps the host serves, how long it stays
after its last window, and the answers it gives its clients.

kite-apphost is one Python + GTK process that serves the KiteOS apps listed
in APPS: GTK and the toolkit are imported once, an app's own code on its
first launch. Each app keeps its own Gtk.Application (application id, single
instance, actions), its own Wayland app id (the taskbar, pins and Alt+Tab
find it by that) and its own windows. The launchers in /usr/bin are small
clients (kite-app) that hand the command line to the host over D-Bus.
See docs/DESKTOP2.md, "The shared app host"."""
import os

BUS_NAME = "org.kiteos.Apps"
OBJECT_PATH = "/org/kiteos/Apps"
INTERFACE = "org.kiteos.Apps"
APPS_DIR = os.environ.get("KITE_APPS_DIR", "/usr/lib/kite/apps")
SHELL_DIR = os.environ.get("KITE_SHELL_DIR", "/usr/lib/kite/shell")
POWER_FILE = os.environ.get("KITE_POWER_FILE", "/run/kite/power")

# Exit statuses a client acts on (besides the app's own).
OK = 0
UNKNOWN = 64            # no such app here (a client and host of different versions)
FAILED = 70             # the app raised while handling the command line
STANDALONE = 75         # the host cannot serve it now: run the app on its own

# How long the host stays after its last window closed (seconds). Opening an
# app again within this time is near-instant; after it the host exits and
# gives its memory back. Battery saver keeps it shorter.
IDLE_SECONDS = 600
IDLE_SECONDS_SAVING = 120

XML = """<node>
  <interface name="%s">
    <method name="Launch">
      <arg type="s" name="app" direction="in"/>
      <arg type="as" name="argv" direction="in"/>
      <arg type="s" name="cwd" direction="in"/>
      <arg type="a{ss}" name="env" direction="in"/>
      <arg type="i" name="status" direction="out"/>
      <arg type="s" name="message" direction="out"/>
    </method>
    <method name="Status">
      <arg type="a{sv}" name="status" direction="out"/>
    </method>
  </interface>
</node>""" % INTERFACE


def _app(name, app_id, prgname, source, factory, standalone):
    return {"name": name, "app_id": app_id, "prgname": prgname, "source": source,
            "factory": factory, "standalone": standalone}


# name -> how to load it. source: a script beside this package (imported from
# its file, it has no .py name) or ("module", folder, package.module).
# factory: what in it makes the (unregistered) Gtk.Application.
#
# Not here, on purpose (docs/DESKTOP2.md): Terminal (VTE and its shells: a
# crash elsewhere would end every running shell), Task Manager (it must stay
# usable when the host hangs, and runs as administrator), App Centre (long
# installs through pkexec, another package).
APPS = {
    "files": _app("files", "org.kiteos.Files", "kite-files",
                  ("module", APPS_DIR, "kitefiles.app"), "FilesApp", APPS_DIR + "/kite-files"),
    "text": _app("text", "org.kiteos.TextEditor", "kite-text",
                 ("script", APPS_DIR + "/kite-text"), "make_app", APPS_DIR + "/kite-text"),
    "calc": _app("calc", "org.kiteos.Calculator", "kite-calc",
                 ("script", APPS_DIR + "/kite-calc"), "make_app", APPS_DIR + "/kite-calc"),
    "paint": _app("paint", "org.kiteos.Paint", "kite-paint",
                  ("script", APPS_DIR + "/kite-paint"), "make_app", APPS_DIR + "/kite-paint"),
    "screenshot": _app("screenshot", "org.kiteos.Screenshot", "kite-screenshot",
                       ("script", APPS_DIR + "/kite-screenshot-app"), "make_app",
                       APPS_DIR + "/kite-screenshot-app"),
    "launcher": _app("launcher", "org.kiteos.LauncherEditor", "kite-launcher-editor",
                     ("script", APPS_DIR + "/kite-launcher-editor"), "make_app", APPS_DIR + "/kite-launcher-editor"),
    "fonts": _app("fonts", "org.kiteos.Fonts", "kite-fonts",
                  ("script", APPS_DIR + "/kite-fonts"), "make_app", APPS_DIR + "/kite-fonts"),
    "clock": _app("clock", "org.kiteos.Clock", "kite-clock",
                  ("script", APPS_DIR + "/kite-clock"), "make_app", APPS_DIR + "/kite-clock"),
    "recorder": _app("recorder", "org.kiteos.SoundRecorder", "kite-recorder",
                     ("script", APPS_DIR + "/kite-recorder"), "make_app", APPS_DIR + "/kite-recorder"),
    "webapps": _app("webapps", "org.kiteos.WebApps", "kite-webapps",
                    ("script", APPS_DIR + "/kite-webapps"), "make_app", APPS_DIR + "/kite-webapps"),
    "settings": _app("settings", "org.kiteos.Settings", "kite-settings",
                     ("module", SHELL_DIR, "kitesettings.app"), "Settings", SHELL_DIR + "/kite-settings"),
}


def power_mode(path=None):
    try:
        with open(path or POWER_FILE, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def idle_seconds(mode=None, environ=None):
    """Seconds the host waits, with no window open, before it exits:
    KITE_APPHOST_IDLE when set (tests, or a person who wants it so), else
    shorter in Battery saver. Read when the last window closes; nothing
    is watched or polled."""
    env = os.environ if environ is None else environ
    value = env.get("KITE_APPHOST_IDLE", "")
    if value.strip().isdigit():
        return int(value)
    if mode is None:
        mode = power_mode()
    return IDLE_SECONDS_SAVING if mode == "saving" else IDLE_SECONDS


class Lifetime:
    """Counts the host's windows and decides when it may exit. The timer
    itself is the caller's (GLib in the host, a fake in the tests):
    start(seconds) arms the one idle timer, stop() disarms it, quit() ends
    the host. Nothing runs while windows are open."""

    def __init__(self, start, stop, quit, seconds=idle_seconds):
        self._start, self._stop, self._quit, self._seconds = start, stop, quit, seconds
        self.windows = 0
        self.armed = False
        self.retiring = False         # the name is given up: exit at the next zero

    def opened(self):
        self.windows += 1
        self._disarm()

    def closed(self):
        self.windows = max(0, self.windows - 1)
        if self.windows == 0:
            if self.retiring:
                self._quit()
            else:
                self.arm()

    def busy(self):
        """A launch came in: no exit while it is handled (it may open no
        window, as `kite-files --properties` of a missing file; then the
        timer starts again)."""
        self._disarm()

    def idle(self):
        """The launch is done; with no window the countdown starts again."""
        if self.windows == 0:
            self.arm()

    def arm(self):
        self._disarm()
        self._start(self._seconds())
        self.armed = True

    def _disarm(self):
        if self.armed:
            self._stop()
            self.armed = False

    def expired(self):
        """The idle timer fired. True when the host should give up its name
        and exit now; a window that opened in the meantime keeps it."""
        self.armed = False
        if self.windows:
            return False
        return True


def command_status(status, message=""):
    """The (status, message) a Launch call answers."""
    try:
        status = int(status)
    except (TypeError, ValueError):
        status = FAILED
    return status, message or ""

