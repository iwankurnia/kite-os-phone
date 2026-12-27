"""The login screen goes dark by itself.

A session has its idle times; before the first sign-in nobody has one, and a
computer that restarted in the night was bright until the morning. After AFTER
seconds without a key, a touch or the mouse the page is black and a laptop's
backlight goes off with it (logind's SetBrightness on the login screen's own
session). A key, a touch, the mouse or the power button brings it back; what
brought it back does nothing else: that key is not typed into the password.
While it is dark the power button is taken from logind, which would put the
computer to sleep; on a lit page it does that, as before.

The brightness it had is kept in a file too, so that a login screen that ended
in the dark does not leave the next one without light (mend()).

On battery the laptop sleeps after SLEEP seconds: signed out and left with its
lid open it ran until the battery was empty. logind is asked as anybody would
ask it, so it says no while something must not be cut off (an update), and
while somebody else is signed in too.

Costs one timer, set anew for what is left of the time: not one for each key.
Nothing wakes while it is dark but the clock's minute, and the question about
sleep every few minutes, which ends in sleep on battery.
"""
import json
import os
import time

from gi.repository import Gdk, Gio, GLib, Gtk

AFTER = float(os.environ.get("KITE_SIGN_IN_DARK_S") or 60)
SLEEP = float(os.environ.get("KITE_SIGN_IN_SLEEP_S") or 300)
KEPT = os.path.join(os.environ.get("KITE_COVER_DIR") or "/var/cache/kite-cover", "backlight")
LOGIN = ("org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager")
SESSION = ("org.freedesktop.login1", "/org/freedesktop/login1/session/auto", "org.freedesktop.login1.Session")
MOVED = 3                       # px: what a resting mouse may tremble


def on_battery():
    from kiteshell import idlepolicy
    root = os.path.join(os.environ.get("KITE_SYS", "/sys"), "class", "power_supply")

    def read(name, key):
        try:
            with open(os.path.join(root, name, key), encoding="utf-8") as f:
                return f.read().strip()
        except (OSError, UnicodeDecodeError):
            return ""
    try:
        names = os.listdir(root)
    except OSError:
        return False
    return idlepolicy.power_source(None, [(read(n, "type"), read(n, "online") == "1") for n in names if read(n, "scope") != "Device"])


class Backlight:
    """The built-in screen's light: off() and on() again. A computer without one, or that refuses: nothing."""

    def __init__(self, bus):
        self.bus, self.before = bus, None

    @staticmethod
    def find():
        from kiteshell import media
        folder, _top = media.find_backlight()
        return (folder, media.read_number(os.path.join(folder, "brightness"))) if folder else (None, None)

    def put(self, name, value, wait=False):
        if self.bus is None:
            return
        call = SESSION + ("SetBrightness", GLib.Variant("(ssu)", ("backlight", name, int(value))), None,
                          Gio.DBusCallFlags.NONE)
        try:
            if wait:
                self.bus.call_sync(*call, 1000, None)
            else:
                self.bus.call(*call, 2000, None, None)
        except GLib.Error as e:
            print("kite-greeter: backlight: %s" % e.message)

    def off(self):
        folder, value = self.find() if self.bus is not None else (None, None)
        if not value or self.before is not None:
            return                          # none, or somebody has it off already
        self.before = (os.path.basename(folder), value)
        try:
            with open(KEPT, "w", encoding="utf-8") as f:
                json.dump(self.before, f)
        except OSError:
            self.before = None              # nobody could mend it: then black alone has to do
            return
        self.put(self.before[0], 0)

    def on(self, wait=False):
        if self.before is None:
            return
        self.put(*self.before, wait=wait)
        self.before = None
        try:
            os.unlink(KEPT)
        except OSError:
            pass

    def mend(self):
        """At the start: the light of a login screen that ended in the dark."""
        try:
            with open(KEPT, encoding="utf-8") as f:
                name, value = json.load(f)
            os.unlink(KEPT)
            folder, now = self.find()
            if folder and os.path.basename(folder) == name and not now:
                self.put(name, max(1, int(value)))
        except (OSError, ValueError, TypeError):
            pass


def close_menus(widget):
    if isinstance(widget, Gtk.MenuButton) and widget.get_active():
        widget.set_active(False)
    elif isinstance(widget, Gtk.Container):
        widget.foreach(close_menus)


class Dark:
    """Over SCREEN (a Gtk.Overlay in WINDOW). BUSY(): something goes on that must be seen. DARKENED(): called
    as it goes dark. The window's key handler asks key() first."""

    def __init__(self, window, screen, busy, bus=None, after=AFTER, darkened=None):
        self.window, self.screen, self.busy, self.bus, self.after = window, screen, busy, bus, after
        self.darkened = darkened or (lambda: None)
        self.last, self.spot, self.button, self.asked = time.monotonic(), None, None, False
        self.sleeper = 0
        self.backlight = Backlight(bus)
        self.backlight.mend()
        self.cloth = Gtk.EventBox(above_child=True, app_paintable=True)
        self.cloth.set_no_show_all(True)
        self.cloth.connect("draw", self.on_draw)
        self.cloth.connect("realize", self.on_realize)
        self.cloth.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK | Gdk.EventMask.TOUCH_MASK
                              | Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.SCROLL_MASK)
        self.cloth.get_accessible().set_name("The screen is dark. Press a key or touch it")
        for signal in ("button-press-event", "button-release-event", "touch-event", "motion-notify-event", "scroll-event"):
            self.cloth.connect(signal, self.on_cloth)
        screen.add_overlay(self.cloth)
        self.finger = Gtk.GestureMultiPress.new(screen)
        self.finger.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self.finger.set_button(0)
        self.finger.connect("pressed", self.on_pressed)
        self.timer = GLib.timeout_add(int(after * 1000), self.look)
        self.watches = []
        if bus is not None:
            for signal in ("PrepareForSleep", "PrepareForShutdown"):
                self.watches.append(bus.signal_subscribe(LOGIN[0], LOGIN[2], signal, LOGIN[1], None,
                                                         Gio.DBusSignalFlags.NONE, lambda *_a: self.light()))

    @property
    def dark(self):
        return self.cloth.get_visible()

    # ---- somebody is there ----
    def on_pressed(self, gesture, *_a):
        self.last = time.monotonic()
        gesture.set_state(Gtk.EventSequenceState.DENIED)

    def key(self, _event):
        """Whether this key only lit the screen."""
        was = self.dark
        self.light()
        return was

    def on_cloth(self, _widget, event):
        """The page comes back when the finger or the button goes: nothing under it is pressed."""
        kind = event.type
        if kind == Gdk.EventType.MOTION_NOTIFY:
            spot = self.pointer()
            if self.spot is None or spot is None or max(abs(a - b) for a, b in zip(spot, self.spot)) >= MOVED:
                self.light()
        elif kind in (Gdk.EventType.BUTTON_RELEASE, Gdk.EventType.TOUCH_END, Gdk.EventType.TOUCH_CANCEL, Gdk.EventType.SCROLL):
            self.light()
        return True

    def pointer(self):
        """Where the mouse is over the window, or None."""
        gdk = self.window.get_window()
        seat = self.window.get_display().get_default_seat()
        mouse = seat.get_pointer() if seat is not None else None
        if gdk is None or mouse is None:
            return None
        _window, x, y, _mask = gdk.get_device_position(mouse)
        return x, y

    # ---- dark and light ----
    def look(self):
        spot = self.pointer()
        if self.spot is not None and spot != self.spot:         # the mouse was used since the last look
            self.last = max(self.last, time.monotonic() - self.after / 2)
        self.spot = spot
        left = self.after if self.busy() else self.after - (time.monotonic() - self.last)
        if left <= 0:
            self.timer = 0
            self.darken()
        else:
            self.timer = GLib.timeout_add(int(left * 1000) + 50, self.look)
        return False

    def darken(self):
        close_menus(self.screen)                            # they would stand on the black
        self.screen.reorder_overlay(self.cloth, -1)         # over the on-screen keyboard too
        self.cloth.show()
        self.darkened()
        self.backlight.off()
        if self.bus is not None and not self.sleeper:
            self.sleeper = GLib.timeout_add(int(max(1, SLEEP - self.after) * 1000), self.sleep)
        if self.bus is not None and not self.asked and self.button is None:
            self.asked = True
            self.bus.call_with_unix_fd_list(*LOGIN, "Inhibit", GLib.Variant("(ssss)", (
                "handle-power-key", "Sign-in", "The power button lights the screen", "block")), GLib.VariantType.new("(h)"),
                Gio.DBusCallFlags.NONE, 3000, None, None, self.on_inhibited)

    def sleep(self):
        """Nobody came. Not plugged in: then it is asked again later (somebody may pull the cable)."""
        if on_battery():
            self.bus.call(*LOGIN, "Suspend", GLib.Variant("(b)", (False,)), None, Gio.DBusCallFlags.NONE, 10000, None, None)
        return True

    def stay_awake(self):
        if self.sleeper:
            GLib.source_remove(self.sleeper)
            self.sleeper = 0

    def on_inhibited(self, bus, result):
        self.asked = False
        try:
            _answer, fds = bus.call_with_unix_fd_list_finish(result)
            self.button = fds.get(0)
        except GLib.Error:                          # then the button puts the computer to sleep
            return
        if not self.dark:
            self.let_go()

    def let_go(self):
        if self.button is not None:
            os.close(self.button)
            self.button = None

    def light(self, wait=False):
        self.last = time.monotonic()
        self.stay_awake()
        if self.dark:
            self.backlight.on(wait)
            self.cloth.hide()
            # The button that lit it is still going down: logind may have it again when that is over.
            GLib.timeout_add(500, lambda: (self.dark or self.let_go(), False)[1])
        if not self.timer:
            self.timer = GLib.timeout_add(int(self.after * 1000), self.look)

    def close(self):
        """The login screen ends."""
        self.light(wait=True)
        self.let_go()
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        for watch in self.watches:
            self.bus.signal_unsubscribe(watch)
        self.watches = []

    # ---- black, without the mouse's arrow ----
    @staticmethod
    def on_draw(_widget, cr):
        cr.set_source_rgb(0, 0, 0)
        cr.paint()
        return True

    @staticmethod
    def on_realize(cloth):
        cloth.get_window().set_cursor(Gdk.Cursor.new_for_display(cloth.get_display(), Gdk.CursorType.BLANK_CURSOR))
