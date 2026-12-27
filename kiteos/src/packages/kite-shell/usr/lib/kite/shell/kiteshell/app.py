"""The shell's application: org.kiteos.Shell, single instance.

It loads the style sheets, registers the actions other programs call
(`quick-settings`, `calendar`, `close-popups`, `tablet-layout`) and starts the modules one by
one. A module that is missing or fails is named in one log line and left
out; the rest of the shell runs on.

While idle this file costs nothing: no timer, only the application's name on
the session bus.
"""
import importlib
import locale
import os
import signal
import sys
import traceback

import gi
gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

Gtk.Widget.set_default_direction(Gtk.TextDirection.LTR)     # English words: see kiteui.py
locale.setlocale(locale.LC_MESSAGES, "C")

# Icon buttons get a name for a screen reader (kitespoken), before any part
# of the shell makes one: /usr/lib/kite/ui, or the tree's own beside shell/.
_UI = os.environ.get("KITE_UI_LIB") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "ui")
if _UI not in sys.path:
    sys.path.append(_UI)
try:
    import kitespoken  # noqa: E402,F401
except ImportError as e:            # the desktop starts without it
    print("kite-shell: %s" % e, file=sys.stderr)

APP_ID = "org.kiteos.Shell"
SHARE = os.environ.get("KITE_SHELL_SHARE", "/usr/share/kite/shell")
STYLES = ("shell.css", "notify.css", "start.css")
# In this order: the wallpaper and the bar are on screen before the rest.
MODULES = ("wallpaper", "panel", "desktop", "notify", "osd", "start", "gestures", "drives", "refresh", "taskview",
           "power", "battery", "lid", "secrets", "flight", "thememode", "polkitagent", "stickykeys", "hang", "osk",
           "tablet", "autobright", "updates", "btconnect", "unplug",
           "backup")
MODULES += ("cliphist", "emoji", "screenreader")     # Super+V, Super+., the screen reader (2026-12-19)
MODULES += ("indexer",)     # Start's file search: the indexer with the session, paused in Battery saver (2026-12-20)
MODULES += ("portal",)      # the exact accent for Flathub apps, through the settings portal (2026-12-21)
MODULES += ("crashnotice",)  # after a kernel crash: one notification at sign-in, Report a problem (2026-12-21)
MODULES += ("storagenotes",)  # App Centre kept both copies of a moved folder: told once (2026-12-27)
MODULES += ("castui",)     # Cast to a wireless display: the `cast` action (Super+K); nothing runs until it is used
MODULES += ("netsignin",)  # a hotel's Wi-Fi: "wants you to sign in", and its page (2026-12-27); waits for NetworkManager
MODULES += ("farewell",)   # switching off: the desktop fades into the start screen's picture (2026-12-27)
MODULES += ("webapps",)    # web apps' checks for messages in the background (2026-12-27); nothing runs without one
MODULES += ("project",)    # Super+P: how a second screen is used (2026-12-23); nothing runs until it is pressed
FIRST = ("wallpaper", "panel")
SEEN = ("wallpaper", "panel", "desktop", "notify")   # what the desktop looks like; the sign-in picture waits for them
DEBUG = bool(os.environ.get("KITE_SHELL_DEBUG"))
# How the process ends, for kite-shell-guard: any end is followed by a new
# start while the session goes on, except a second copy (ALREADY) and a
# deliberate end for the session (mark_ending() first). A signal ends it
# with 128 + the signal's number.
ALREADY = 3
ENDING_MARK = "shell-ending"


def log(text):
    print("kite-shell: %s" % text, flush=True)


def ending_path():
    runtime = os.environ.get("XDG_RUNTIME_DIR") or "/run/user/%d" % os.getuid()
    return os.path.join(runtime, "kite", ENDING_MARK)


def unmark_ending():
    """It does not end after all (a shutdown that was called off)."""
    try:
        os.unlink(ending_path())
    except OSError:
        pass


def mark_ending():
    """Say to kite-shell-guard that the shell is about to end for the rest
    of the session (signing out), so it is not started again. The guard
    ignores a mark older than two minutes."""
    path = ending_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write("%d\n" % os.getpid())
        return True
    except OSError as e:
        log("ending mark: %s" % e)
        return False


def load_styles(names=STYLES, folder=None):
    """Load the style sheets that are there, at application priority."""
    screen = Gdk.Screen.get_default()
    loaded = []
    if screen is None:
        return loaded
    for name in names:
        path = os.path.join(folder or SHARE, name)
        if not os.path.isfile(path):
            continue
        provider = Gtk.CssProvider()
        try:
            provider.load_from_path(path)
        except GLib.Error as e:
            log("%s: %s" % (name, e.message))
            continue
        Gtk.StyleContext.add_provider_for_screen(screen, provider,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        loaded.append(name)
    return loaded


def follow_theme():
    """Light, dark or mixed mode (kite-shell theme_mode / theme_shell): the
    shared kitetheme.py (/usr/lib/kite/ui) puts the shell's dark style
    sheets on the screen while theme_shell is dark, through the shell's one
    watch on shell.ini. Without it the shell stays light."""
    lib = os.environ.get("KITE_UI_LIB", "/usr/lib/kite/ui")
    try:
        if os.path.isdir(lib) and lib not in sys.path:
            sys.path.append(lib)
        import kitetheme
        from . import shellconf
        return kitetheme.follow("shell", watch=shellconf.watch, getter=shellconf.values)
    except Exception as e:                    # the shell runs on, light
        log("theme mode: %s: %s" % (type(e).__name__, e))
        return None


def start_module(app, name):
    """Import kiteshell.NAME and call its start(app). True when it runs."""
    try:
        module = importlib.import_module("kiteshell." + name)
        app.parts[name] = module.start(app)
        return True
    except ModuleNotFoundError as e:
        if e.name == "kiteshell." + name:
            log("%s: not installed, left out" % name)
        else:
            log("%s: left out (%s)" % (name, e))
    except Exception as e:                    # a broken part must not end the shell
        log("%s: left out (%s: %s)" % (name, type(e).__name__, e))
        if DEBUG:
            traceback.print_exc()
    return False


class Shell(Gtk.Application):
    def __init__(self, modules=MODULES):
        flags = getattr(Gio.ApplicationFlags, "DEFAULT_FLAGS", None)
        if flags is None:
            flags = Gio.ApplicationFlags.FLAGS_NONE
        super().__init__(application_id=APP_ID, flags=flags)
        self.modules = tuple(modules)
        self.parts = {}                        # module name -> what its start() returned
        self.pending = []
        self.shown = False                     # show_desktop() was called
        self.settling = None
        self.restart_wanted = False            # the `restart` action: run again after quitting
        self.exit_status = 0                   # 128 + N after signal N

    def do_startup(self):
        Gtk.Application.do_startup(self)
        self.hold()                            # no window of ours keeps it alive
        load_styles()
        follow_theme()
        for name, handler in (("quick-settings", self.on_quick_settings),
                              ("calendar", self.on_calendar),
                              ("close-popups", self.on_close_popups),
                              ("tablet-layout", self.on_tablet_layout),
                              ("restart", self.on_restart)):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", handler)
            self.add_action(action)
        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            GLib.unix_signal_add(GLib.PRIORITY_HIGH, sig, self.on_signal, int(sig))
        for name in self.modules:
            if name in FIRST:
                start_module(self, name)
            else:
                self.pending.append(name)
        self.go_on()

    def go_on(self):
        GLib.idle_add(self.start_next, priority=GLib.PRIORITY_DEFAULT_IDLE)

    def start_next(self):
        """One module per turn of the main loop, so the bar is drawn first."""
        if not self.shown and not any(name in SEEN for name in self.pending):
            self.shown = True
            if self.show_desktop():
                return False                   # go_on() once the desktop is seen
        if self.pending:
            start_module(self, self.pending.pop(0))
        return bool(self.pending) or not self.shown

    def show_desktop(self):
        """What can be seen is started: the sign-in picture over the screen goes once it is drawn
        (kiteshell/cover.py). True while that takes: the rest starts after it, so that nothing holds it up."""
        try:
            from . import cover
            self.settling = cover.ready(self.go_on)
        except Exception as e:
            log("cover: %s: %s" % (type(e).__name__, e))
            self.settling = None
        return self.settling is not None

    def do_activate(self):
        pass                                   # a second kite-shell: nothing to do

    def do_shutdown(self):
        for name, module in list(sys.modules.items()):
            if name.startswith("kiteshell.") and name[10:] in self.parts:
                stop = getattr(module, "stop", None)
                if callable(stop):
                    try:
                        stop(self)
                    except Exception as e:
                        log("%s: %s" % (name[10:], e))
        Gtk.Application.do_shutdown(self)

    def on_signal(self, sig=signal.SIGTERM):
        """Quit cleanly (the parts' stop() run) and end with 128 + SIG, so
        kite-shell-guard starts the shell again unless the session is ending
        (a `kill` of a stuck shell must not leave the session without one)."""
        self.exit_status = 128 + int(sig)
        self.quit()
        return GLib.SOURCE_REMOVE

    def on_restart(self, _action, _param):
        """`kite-shell-action restart` (kite-shell-config reset-desktop):
        quit cleanly, then main() starts the shell again in the same
        process (kite-shell-guard keeps waiting on it)."""
        self.restart_wanted = True
        GLib.idle_add(lambda: self.quit() and False)

    # The panel's pop-ups. They work without the panel too (opened in the
    # bottom right corner).
    def on_quick_settings(self, _action, _param):
        try:
            from . import quick
            quick.toggle(self)
        except Exception as e:
            log("quick-settings: %s: %s" % (type(e).__name__, e))
            if DEBUG:
                traceback.print_exc()

    def on_calendar(self, _action, _param):
        try:
            from . import clock
            clock.toggle(self)
        except Exception as e:
            log("calendar: %s: %s" % (type(e).__name__, e))
            if DEBUG:
                traceback.print_exc()

    def on_tablet_layout(self, _action, _param):
        """`kite-shell-action tablet-layout`: as the Quick settings tile."""
        try:
            from . import tabletlayout
            tabletlayout.toggle()
        except Exception as e:
            log("tablet-layout: %s: %s" % (type(e).__name__, e))

    def on_close_popups(self, _action, _param):
        try:
            from . import popup
            popup.close_all()
        except Exception as e:
            log("close-popups: %s: %s" % (type(e).__name__, e))


def main(argv):
    GLib.set_application_name("KiteOS")         # who a notification of the shell's own is from
    app = Shell()
    try:
        app.register(None)
    except GLib.Error as e:
        log("cannot start: %s" % e.message)
        return 1
    remote = app.get_is_remote()
    if remote:
        log("already running")          # run() only wakes the first copy and returns
    status = app.run(argv[:1])
    if app.restart_wanted:
        log("starting again")
        sys.stdout.flush()
        sys.stderr.flush()
        os.execv(sys.executable, [sys.executable] + sys.argv)
    if remote:
        return ALREADY                   # kite-shell-guard leaves the first copy be
    return status or app.exit_status


def run_alone(module_name, argv=None):
    """`python3 -m kiteshell.NAME`: that one module in a shell of its own
    (another application id, so it can run beside the real one)."""
    app = Shell(modules=(module_name,))
    app.set_application_id("%s.Test.%s" % (APP_ID, module_name.capitalize()))
    return app.run((argv or sys.argv)[:1])
