"""Sticky keys in the shell: their sounds and the Shift-five-times question.
Part of kite-shell.

The compositor's kite-a11y-keys plug-in does sticky keys itself
(compositor/kite-wayfire/README.md); this module watches it
(`kite-a11y-keys/watch`) for two things:

* `kite-a11y-keys/sound` {"sound": latch|lock|unlock|on|off}, sent while the
  plug-in's `sound` option is on: a short tick from /usr/share/kite/sounds
  (sticky-latch, sticky-lock, sticky-unlock; "on" sounds like a lock, "off"
  like an unlock), played with pw-play (paplay or aplay where PipeWire's tool
  is missing). It goes to the default output like any other sound, so the
  system's mute silences it; Do not disturb does not, as in Windows.
* `kite-a11y-keys/shortcut` {"ask": "sticky"}: Shift was pressed five times
  while sticky keys are off. A card asks "Turn on sticky keys?" (the shell's
  system dialog, kiteshell/sysdialog.py): Yes turns them on
  (`kite-shell-config set kite-a11y-keys sticky true`); No, Escape or a click
  beside the card leaves them off; the link opens Settings > Accessibility,
  where the shortcut can be turned off. Shift five times with sticky keys on
  turns them off without asking (the plug-in does that), as Windows does.

The plug-in is loaded only while one of its switches is on (Settings >
Accessibility): when the plug-in list changes (`[kite-shell] extra_plugins`)
the watch is made again.

    python3 -m kiteshell.stickykeys        this module on its own

Costs while idle: one open socket to the compositor, silent until a key is
latched or the shortcut pressed, and shellconf's shared file monitor; a timer
only for two seconds after the plug-in list changed. A sound is one short
pw-play process. Nothing at all while the plug-in is not loaded.
"""
import os
import shutil
import sys

PLUGIN = "kite-a11y-keys"
WATCH = PLUGIN + "/watch"
STATE = PLUGIN + "/state"
SOUND_EVENT = PLUGIN + "/sound"
SHORTCUT_EVENT = PLUGIN + "/shortcut"
STATE_EVENT = PLUGIN + "/state"
SOUND_FILES = {"latch": "sticky-latch.wav", "lock": "sticky-lock.wav", "unlock": "sticky-unlock.wav",
               "on": "sticky-lock.wav", "off": "sticky-unlock.wav"}
# The first one there plays it; pw-play is PipeWire's own (pipewire-bin).
PLAYERS = (("pw-play", ["--media-role=Notification"]), ("paplay", []), ("aplay", ["-q"]))
SETTINGS = ["kite-settings", "accessibility"]
RETRY_MS, RETRIES = 400, 5           # after the plug-in list changed: Wayfire loads it

TITLE = "Turn on sticky keys?"
TEXT = ("You pressed Shift five times, the shortcut for sticky keys. They let you press Shift, Ctrl, Alt or "
        "the Windows key one at a time instead of holding them down together.")
LINK = "Turn off this keyboard shortcut in Accessibility settings"


# The link reads as one (accent colour), its text in line with the words above.
CSS = b"""
.kite-sticky-dialog button.kite-dialog-link { margin-left: -10px; }
.kite-sticky-dialog button.kite-dialog-link label { color: @theme_selected_bg_color; }
"""
_styled = False


def load_style():
    global _styled
    if _styled:
        return
    _styled = True
    from gi.repository import Gdk, Gtk
    screen = Gdk.Screen.get_default()
    if screen is None:
        return
    provider = Gtk.CssProvider()
    provider.load_from_data(CSS)
    Gtk.StyleContext.add_provider_for_screen(screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)


def log(text):
    print("kiteshell.stickykeys: %s" % text, flush=True)


def shell_config():
    return os.environ.get("KITE_SHELL_CONFIG_BIN", "kite-shell-config")


def sounds_folder():
    return os.environ.get("KITE_SOUNDS", "/usr/share/kite/sounds")


def sound_path(name, folder=None):
    """The file for sound NAME, or None (an unknown name, or not installed)."""
    file = SOUND_FILES.get(name)
    if not file:
        return None
    path = os.path.join(folder or sounds_folder(), file)
    return path if os.path.isfile(path) else None


def player(path, which=None):
    """The command that plays PATH, or None when there is no player."""
    if not path:
        return None
    which = which or shutil.which
    for program, args in PLAYERS:
        if which(program):
            return [program] + args + [path]
    return None


def turn_on_argv():
    return [shell_config(), "set", PLUGIN, "sticky", "true"]


def action_for(event):
    """What an event from the plug-in asks of the shell: ("sound", NAME),
    ("ask", "sticky"), ("state", EVENT) or None."""
    if not isinstance(event, dict):
        return None
    kind = event.get("event")
    if kind == SOUND_EVENT and event.get("sound") in SOUND_FILES:
        return ("sound", event["sound"])
    if kind == SHORTCUT_EVENT and event.get("ask") == "sticky":
        return ("ask", "sticky")
    if kind == STATE_EVENT:
        return ("state", event)
    return None


def spawn(argv):
    from gi.repository import GLib
    try:
        GLib.spawn_async(argv, flags=GLib.SpawnFlags.SEARCH_PATH | GLib.SpawnFlags.STDOUT_TO_DEV_NULL |
                         GLib.SpawnFlags.STDERR_TO_DEV_NULL)
        return True
    except GLib.Error as e:
        log("%s: %s" % (argv[0], e.message))
        return False


class StickyKeys:
    def __init__(self, app, run=spawn):
        self.app = app
        self.run = run
        self.watch = None
        self.state = {}
        self.dialog = None
        self.retry_source = 0
        self.tries = 0

    def start(self):
        from . import shellconf
        shellconf.watch(self.on_choices)
        self.connect()
        return self

    def stop(self):
        from . import shellconf
        shellconf.unwatch(self.on_choices)
        self.stop_retry()
        self.disconnect()
        if self.dialog is not None:
            self.dialog.close()
            self.dialog = None

    # ---- the watch ----
    def connect(self):
        """Watch the plug-in when it is loaded. True when watching."""
        from . import wf
        self.disconnect()
        known = wf.knows(WATCH)
        if known is None:                       # busy just now: as soon as it says so
            wf.when_known(WATCH, lambda yes: yes and self.watch is None and self.connect())
        if not known:
            return False
        try:
            self.state = wf.call(STATE)
        except wf.Error:
            self.state = {}
        self.watch = wf.Watch(self.on_event, method=WATCH, again=self.connect)
        if self.watch.sock is None:
            self.watch = None
            wf.when_known(WATCH, lambda yes: yes and self.watch is None and self.connect())
        return self.watch is not None

    def disconnect(self):
        if self.watch is not None:
            self.watch.close()
            self.watch = None

    def on_choices(self, keys):
        """Settings loaded or unloaded the plug-in: watch it again (the old
        connection hears nothing from a plug-in loaded anew)."""
        if "extra_plugins" not in keys:
            return
        from gi.repository import GLib
        self.disconnect()
        self.tries = RETRIES
        if not self.retry_source:
            self.retry_source = GLib.timeout_add(RETRY_MS, self.on_retry)

    def on_retry(self):
        self.tries -= 1
        if self.connect() or self.tries <= 0:
            self.retry_source = 0
            return False
        return True

    def stop_retry(self):
        if self.retry_source:
            from gi.repository import GLib
            GLib.source_remove(self.retry_source)
            self.retry_source = 0

    def on_event(self, event):
        action = action_for(event)
        if action is None:
            return
        kind, value = action
        if kind == "sound":
            self.play(value)
        elif kind == "ask":
            self.ask()
        else:
            self.state = value

    # ---- sounds ----
    def play(self, name):
        argv = player(sound_path(name))
        if argv is None:
            log("cannot play %s (no sound file or player)" % name)
            return False
        return self.run(argv)

    # ---- the question ----
    def ask(self):
        if self.dialog is not None and self.dialog.is_open():
            return
        from gi.repository import Gtk
        from . import sysdialog
        load_style()
        self.dialog = sysdialog.Dialog(self.app, "kite-sticky-dialog")
        self.dialog.on_cancel = self.on_no
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        box.set_size_request(400, -1)
        box.pack_start(sysdialog.heading(TITLE, TEXT), False, False, 0)
        link = sysdialog.button(LINK)
        link.get_style_context().add_class("kite-dialog-link")
        link.set_halign(Gtk.Align.START)
        link.connect("clicked", lambda *_a: self.on_settings())
        box.pack_start(link, False, False, 0)
        foot = Gtk.Box(spacing=8)
        no = sysdialog.button("No")
        no.set_size_request(96, -1)
        no.connect("clicked", lambda *_a: self.on_no())
        foot.pack_end(no, False, False, 0)
        yes = sysdialog.button("Yes", accent=True)
        yes.set_size_request(96, -1)
        yes.connect("clicked", lambda *_a: self.on_yes())
        foot.pack_end(yes, False, False, 0)
        box.pack_start(foot, False, False, 0)
        self.dialog.set_content(box)
        self.dialog.present(focus=yes)

    def close_dialog(self):
        if self.dialog is not None:
            self.dialog.on_cancel = None
            self.dialog.close()
            self.dialog = None

    def on_yes(self):
        self.close_dialog()
        self.run(turn_on_argv())
        if self.state.get("sound", True):
            self.play("on")

    def on_no(self):
        self.close_dialog()

    def on_settings(self):
        self.close_dialog()
        self.run(list(SETTINGS))


_part = None


def start(app):
    global _part
    _part = StickyKeys(app).start()
    return _part


def stop(_app):
    if _part is not None:
        _part.stop()


if __name__ == "__main__":
    from . import app as shell_app
    sys.exit(shell_app.run_alone("stickykeys"))
