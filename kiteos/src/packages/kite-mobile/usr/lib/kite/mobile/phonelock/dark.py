"""The sign-in screen goes dark by itself. A session has its idle times; before the
first sign-in nobody has one, and after a restart in the night the screen would be
bright until the morning.

Dark is black over the whole screen: on such a display that is off. A touch, a key, the power
button, a call or an alarm brings the page back. The button on a lit page puts the
phone to sleep. (On a phone logind leaves it to us, 70-kite-phone.conf; elsewhere it is
taken from logind while it is dark, and logind sleeps otherwise.)"""
import os
import time

from gi.repository import Gdk, Gio, GLib, Gtk

AFTER = float(os.environ.get("KITE_SIGN_IN_DARK_S") or 60)
LOGIN = ("org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager")


class Dark:
    """Over SCREEN (a Gtk.Overlay). BUSY(): something is on it that must be seen."""

    def __init__(self, screen, busy):
        self.screen, self.busy = screen, busy
        self.last, self.button, self.bus = time.monotonic(), None, None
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
        screen.connect("destroy", self._gone)
        try:
            self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
            self.bus.signal_subscribe(LOGIN[0], LOGIN[2], "PrepareForSleep", LOGIN[1], None, Gio.DBusSignalFlags.NONE,
                                      lambda *_a: self.light())
        except GLib.Error:
            pass

    @staticmethod
    def _black(_widget, cr):
        cr.set_source_rgb(0, 0, 0)
        cr.paint()
        return True

    def _window(self, *_a):
        window = self.screen.get_toplevel()
        if isinstance(window, Gtk.Window) and not hasattr(window, "kite_dark"):
            window.kite_dark = True
            window.connect("key-press-event", self._key)

    def _used(self, gesture, *_a):
        self.last = time.monotonic()
        gesture.set_state(Gtk.EventSequenceState.DENIED)

    def _key(self, _window, event):
        """Any key; the one that ends the dark is for nothing else."""
        was = self.cloth.get_visible()
        self.light()
        if not was and event.keyval == Gdk.KEY_PowerOff and self.bus is not None:
            if not self.busy():                 # while it rings the button is not for sleep
                self.bus.call(*LOGIN, "Suspend", GLib.Variant("(b)", (False,)), None, Gio.DBusCallFlags.NONE, 5000, None, None)
            return True
        return was

    def _look(self):
        """One timer, set anew for what is left: not one for each touch."""
        left = AFTER if self.busy() else AFTER - (time.monotonic() - self.last)
        if left <= 0:
            self.timer = 0
            self._dark()
        else:
            self.timer = GLib.timeout_add(int(left * 1000) + 50, self._look)
        return False

    def _dark(self):
        self.screen.reorder_overlay(self.cloth, -1)     # over the keyboard and the emergency pad too
        self.cloth.show()
        if self.bus is None:
            return

        def got(bus, result):
            try:
                _answer, fds = bus.call_with_unix_fd_list_finish(result)
                self._let_go()
                self.button = fds.get(0)
            except GLib.Error:                  # then it puts the phone to sleep, and the next press wakes it
                return
            if not self.cloth.get_visible():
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
            self.light()
        return True

    def light(self):
        self.last = time.monotonic()
        self.cloth.hide()
        self._let_go()
        if not self.timer:
            self.timer = GLib.timeout_add(int(AFTER * 1000), self._look)

    def _gone(self, *_a):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        self._let_go()
