"""The sign-in screen goes dark by itself, and says so. A session has its idle times; before the
first sign-in nobody has one, and after a restart in the night the screen would be
bright until the morning.

Dark is black over the whole screen: on such a display that is off. A touch, a key, the power
button, a call or an alarm brings the page back; the button on a lit page darkens it.
What wakes the phone for a moment, a text or the charger, lights nothing.

Sleep is not decided here but by the owner's kite-powerd, with the rules of a session: it
knows when the alarm is due and who keeps the phone awake (kitelife/front.py). It takes
"dark" from what the page needs then anyway, the power button, taken from logind so that a
press lights the screen. So whatever goes wrong here leaves the phone awake."""
import os
import sys
import time

from gi.repository import Gdk, Gio, GLib, Gtk

from kitelife import device
from phoneshell.minutes import Minutes

AFTER = float(os.environ.get("KITE_SIGN_IN_DARK_S") or 60)      # since the last touch
GLANCE = min(15.0, AFTER)       # lit by the button, a call or an alarm, and nobody has touched it since
READING = 5 * AFTER             # an open page: the recovery key is read from paper; and a PIN that is checked
SAME_PRESS = 2                  # s: the press that woke the phone may arrive after we lit the screen for it
LOGIN = ("org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager")


def log(text):
    print("kite-login: %s" % text, file=sys.stderr, flush=True)


class Dark:
    """Over SCREEN (a Gtk.Overlay). BUSY(): something is on it that must be seen; READING(): something that
    takes longer than a PIN. LIT(): it can be seen again, and at the start of each minute."""

    def __init__(self, screen, busy, reading=lambda: False, lit=lambda: None, darkened=lambda: None):
        self.darkened = darkened
        self.screen, self.busy, self.reading, self.lit = screen, busy, reading, lit
        self.last, self.button, self.bus = time.monotonic(), None, None
        self.touched = True                     # by somebody since it was lit; the first page gets the whole time
        self.pressed, self.sources, self.slept = -SAME_PRESS, {}, 0.0
        self.minutes = Minutes(lit)
        self.cloth = Gtk.EventBox()
        self.cloth.set_no_show_all(True)
        self.cloth.set_visible_window(True)
        self.cloth.set_above_child(True)
        self.cloth.set_app_paintable(True)
        self.cloth.connect("draw", self._black)
        self.cloth.add_events(Gdk.EventMask.ALL_EVENTS_MASK)
        self.cloth.get_accessible().set_name("The screen is dark. Touch it")
        for signal in ("button-press-event", "button-release-event", "touch-event", "motion-notify-event"):
            self.cloth.connect(signal, self._touched)
        screen.add_overlay(self.cloth)
        self.finger = Gtk.GestureMultiPress.new(screen)
        self.finger.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self.finger.connect("pressed", self._used)
        screen.connect("hierarchy-changed", self._window)
        self.timer = GLib.timeout_add(int(AFTER * 1000), self._look)
        self.minutes.start()
        screen.connect("destroy", self._gone)
        try:
            self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
            self.bus.signal_subscribe(LOGIN[0], LOGIN[2], "PrepareForSleep", LOGIN[1], None, Gio.DBusSignalFlags.NONE,
                                      lambda *a: self._sleeps(a[5].unpack()[0]))
        except GLib.Error as e:
            log("no system bus, so the phone stays awake here: %s" % e.message)

    @staticmethod
    def _black(_widget, cr):
        cr.set_source_rgb(0, 0, 0)
        cr.paint()
        return True

    @property
    def dark(self):
        return self.cloth.get_visible()

    def _window(self, *_a):
        window = self.screen.get_toplevel()
        if isinstance(window, Gtk.Window) and not hasattr(window, "kite_dark"):
            window.kite_dark = True
            window.connect("key-press-event", self._key)

    def _used(self, gesture, *_a):
        self.last, self.touched = time.monotonic(), True
        gesture.set_state(Gtk.EventSequenceState.DENIED)

    def _key(self, _window, event):
        """Any key; the one that ends the dark is for nothing else."""
        button = event.keyval == Gdk.KEY_PowerOff
        if self.dark:
            self.light(person=not button)
            return True
        if not button:
            self.last, self.touched = time.monotonic(), True
            return False
        if time.monotonic() - self.pressed < SAME_PRESS:        # it woke the phone, and the screen is lit for it
            self.pressed = -SAME_PRESS
        elif not self.busy():                   # while it rings the button is not for the dark
            self._dark()
        return True

    def _sleeps(self, going):
        """Falling asleep, or awake again. The button lights the screen even if its press was lost on the way."""
        if going:
            if device.asleep_so_far() - self.slept < .1:        # else we hear of it only now that the phone is awake again
                self._note()
            return
        now = device.sources()
        if self.dark and device.wake_reason(self.sources, now)[0] == "power key":
            self.pressed = time.monotonic()
            self.light()
        self._note()

    def _note(self):
        """How often each source has woken the phone so far."""
        self.sources, self.slept = device.sources(), device.asleep_so_far()

    def _left(self):
        after = READING if self.reading() else AFTER if self.touched else GLANCE
        return after if self.busy() else after - (time.monotonic() - self.last)

    def _look(self):
        """One timer, set anew for what is left: not one for each touch."""
        left = self._left()
        if left <= 0:
            self.timer = 0
            self._dark()
        else:
            self.timer = GLib.timeout_add(int(min(left, AFTER) * 1000) + 50, self._look)
        return False

    def _dark(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        self.minutes.stop()
        self._note()
        self.screen.reorder_overlay(self.cloth, -1)     # over the keyboard and the emergency pad too
        self.cloth.show()
        self.darkened()
        if self.bus is None:
            return

        def got(bus, result):
            try:
                _answer, fds = bus.call_with_unix_fd_list_finish(result)
                self._let_go()
                self.button = fds.get(0)
            except GLib.Error as e:
                log("the phone stays awake while the screen is dark: %s" % e.message)
                return
            if not self.dark:
                self._let_go()
        self.bus.call_with_unix_fd_list(*LOGIN, "Inhibit", GLib.Variant("(ssss)", (
            "handle-power-key", "Sign-in", "The button lights the screen", "block")), GLib.VariantType.new("(h)"),
            Gio.DBusCallFlags.NONE, 3000, None, None, got)

    def _let_go(self):
        if self.button is not None:
            os.close(self.button)
            self.button = None

    def _touched(self, _widget, event):
        """The page comes back when the finger goes: nothing under it is pressed."""
        if event.type in (Gdk.EventType.BUTTON_RELEASE, Gdk.EventType.TOUCH_END, Gdk.EventType.TOUCH_CANCEL):
            self.light(person=True)
        return True

    def light(self, person=False):
        """PERSON: somebody touched it, and not only the button, which a pocket presses as well."""
        self.last, self.touched = time.monotonic(), person
        self._let_go()
        if self.timer:
            GLib.source_remove(self.timer)
        self.timer = GLib.timeout_add(int((AFTER if person else GLANCE) * 1000) + 50, self._look)
        if self.dark:
            self.cloth.hide()
            self.minutes.start()
            self.lit()

    def _gone(self, *_a):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        self.minutes.stop()
        self._let_go()
