"""The on-screen keyboard of the lock screen and the login screen (owner,
2026-12-10: "put a toggle in lockscreen and login screen, so I can type my
password in full keyboard mode. on login please detect current device mode").

While the screen is locked, and at the login screen (cage), the desktop's
keyboard (kite-osk: a layer-shell window typing through the input method)
can neither show nor type. So the same board (kiteshell.oskview.Board) is
drawn inside the screen at its bottom edge, the corner buttons moved up just
above it (owner, 2026-12-10), and types straight into the sign-in box
(EntrySend): letters, Backspace, Enter. A key typed on a physical keyboard
hides it again (the screen's own key handler, hide_on_typing()).

Automatic: it shows by itself where the desktop's keyboard would be on
(wanted()): a touch screen, and tablet mode (the SW_TABLET_MODE switch, read
as the desktop reads it; udev's 71-kite-input.rules lets the person at the
screen read switches, the login screen's _greetd included) or no physical
keyboard. On the lock screen the person's own choices count too: the
Keyboard tile on (osk in shell.ini) shows it, Automatic off (osk_auto)
leaves it to the button. It follows the switch while the screen is up
(Mode: the main loop's watch on the switch, no polling). The Keyboard
button in the bottom-right corner opens and closes it whatever the mode.

A limit: some detachables (the Fujitsu's intel-hid) create their switch
only at the first detach after boot; until then the mode is "laptop" unless
no keyboard is attached, and the button is the way in.

Costs: nothing while the board is hidden but the switch's fd watch (no
wake-ups); the board draws only when touched.
"""
import os

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

KEYBOARD_ICON = "input-keyboard-symbolic"
STYLES = ("/usr/share/kite/shell/shell.css", "/usr/share/kite/shell/osk.css")


def wanted(devices, tablet_on, values=None):
    """Whether the keyboard shows by itself. DEVICES: kiteshell.tablet's
    parsed /proc/bus/input/devices; TABLET_ON: the switch (None: no switch);
    VALUES: the person's shell.ini section (lock screen), None at the login
    screen (no person yet: the device alone decides)."""
    from kiteshell import osk, tablet
    if values is not None:
        if osk.chosen(values):
            return True
        if not osk.auto_chosen(values):
            return False
    if not tablet.touch_screens(devices):
        return False
    return bool(tablet_on) or not tablet.has_keyboard(devices)


class Mode:
    """The device's mode now and as it changes: START(ON_CHANGE) returns
    whether the keyboard should show, then calls ON_CHANGE(bool) when that
    changes (the tablet-mode switch moved)."""

    def __init__(self, values=None):
        self.values = values
        self.watcher = None
        self.tablet_on = None
        self.on_change = None
        self.now = False

    def decide(self):
        from kiteshell import tablet
        return wanted(tablet.devices_now(), self.tablet_on, self.values)

    def start(self, on_change=None):
        from kiteshell import tablet
        self.on_change = on_change
        paths = tablet.switch_devices()
        if paths:
            self.watcher = tablet.SwitchWatcher(paths, self.switched)
            self.tablet_on = self.watcher.start()
        self.now = self.decide()
        return self.now

    def switched(self, on):
        self.tablet_on = on
        now = self.decide()
        if now != self.now:
            self.now = now
            if self.on_change is not None:
                self.on_change(now)

    def stop(self):
        if self.watcher is not None:
            self.watcher.stop()
            self.watcher = None


class EntrySend:
    """Where the board's keys go: the sign-in box (a Gtk.Entry). Stands in
    for oskwl.ImeClient (commit_text, tap, press, release)."""

    MOVES = {"Left": -1, "Right": 1}

    def __init__(self, entry):
        self.entry = entry

    def commit_text(self, text):
        if not self.entry.get_sensitive():
            return False
        for part in text.split("\n"):
            if part:
                self.entry.emit("insert-at-cursor", part)
        if "\n" in text:
            self.entry.activate()
        return True

    def tap(self, name):
        if not self.entry.get_sensitive():
            return False
        if name == "BackSpace":
            self.entry.emit("backspace")
        elif name == "Delete":
            self.entry.emit("delete-from-cursor", Gtk.DeleteType.CHARS, 1)
        elif name == "Enter":
            self.entry.activate()
        elif name in self.MOVES:
            self.entry.emit("move-cursor", Gtk.MovementStep.VISUAL_POSITIONS, self.MOVES[name], False)
        elif name in ("Home", "End"):
            self.entry.emit("move-cursor", Gtk.MovementStep.BUFFER_ENDS, -1 if name == "Home" else 1, False)
        else:
            return False
        return True

    def press(self, name):
        return True

    def release(self, name):
        return self.tap(name)


_styled = False


def load_styles():
    """The board's colours (shell.css names, osk.css), under lock.css. Every rule
    in them is scoped to KiteOS's own classes, so nothing else on the screen changes."""
    global _styled
    if _styled:
        return
    _styled = True
    from gi.repository import Gdk
    screen = Gdk.Screen.get_default()
    for path in STYLES:
        if not os.path.exists(path):
            continue
        provider = Gtk.CssProvider()
        try:
            provider.load_from_path(path)
        except Exception as e:      # a broken style sheet must not stop a lock screen
            print("kitelock: %s: %s" % (path, e))
            continue
        Gtk.StyleContext.add_provider_for_screen(screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION - 1)


class Panel(Gtk.Revealer):
    """The board in a revealer at the bottom of a screen, typing into ENTRY."""

    def __init__(self, entry, person=True):
        """PERSON: the screen belongs to someone (the lock screen), whose key
        sound choice counts; the login screen has no one yet."""
        super().__init__(halign=Gtk.Align.FILL, valign=Gtk.Align.END)
        from kiteshell import oskclick, oskview
        load_styles()
        self.set_transition_type(Gtk.RevealerTransitionType.SLIDE_UP)
        self.set_transition_duration(200)
        self.board = oskview.Board(EntrySend(entry), oskclick.Click(values_known=person))
        self.add(self.board)
        self.board.show()
        self.width = self.height = 0

    def fit(self, width, height):
        """Size the board for a screen of WIDTH x HEIGHT px (the desktop's rule)."""
        from kiteshell import oskmodel
        if (width, height) == (self.width, self.height) or width <= 0 or height <= 0:
            return
        self.width, self.height = width, height
        self.board.set_sizes(oskmodel.board_size(width, height))
        # No clear strip above the keys here: it would lie over the corner buttons
        # and take their clicks; the magnified preview it is for shows only on
        # phone-sized keys.
        self.board.headroom = 0
        self.board.set_size_request(-1, self.board.sizes[3])

    def keys_height(self):
        """The keys' own height, without the clear strip above them that the
        board keeps for a pressed key's preview."""
        return self.board.sizes[3]
