"""The keyboard on the screen: kite-mobile-keyboard, started with the session
and kept running (docs/MOBILE-KIT.md). It opens by itself when a finger taps a
text field; this module only keeps it there, and says when the gesture bar
needs its keyboard button: over an app that cannot say when a field has the
focus (org.kiteos.Keyboard's Deaf), or when Settings > Keyboard says "Open it
by itself" is off.

Costs nothing while idle: one child to wait for, signals for the rest."""
import os
import sys
import time

from gi.repository import Gio, GLib

from . import log

NAME, PATH = "org.kiteos.Keyboard", "/org/kiteos/Keyboard"
PROGRAM = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "kite-mobile-keyboard")


def button_wanted(state, deaf, auto):
    """Whether the gesture bar shows the keyboard button: over an app only, while the keyboard is away."""
    return state["base"] == "app" and not state["keyboard"] and not state["panel"] and \
        (deaf or state["keyboard_button"] or not auto)


class Keys:
    """CHANGED() when the button may have to come or go."""
    def __init__(self, bus, changed):
        from kiteshell import osk, shellconf
        self.osk, self.shellconf = osk, shellconf
        self.changed = changed
        self.deaf = False
        self.child = None
        self.ended = False
        self.backoff = osk.Backoff()            # three starts a minute, not a spin
        self.proxy = Gio.DBusProxy.new_sync(bus, Gio.DBusProxyFlags.DO_NOT_AUTO_START, None, NAME, PATH, NAME, None) \
            if bus is not None else None
        if self.proxy is not None:
            self.proxy.connect("g-properties-changed", lambda *_a: self._heard())
            self.proxy.connect("notify::g-name-owner", lambda *_a: self._heard())
        shellconf.watch(lambda keys: osk.AUTO_KEY in keys and self.changed())
        self.start()

    def auto(self):
        return self.osk.auto_chosen(self.shellconf.values())

    def _heard(self):
        value = self.proxy.get_cached_property("Deaf") if self.proxy.get_name_owner() else None
        self.deaf = bool(value.unpack()) if value is not None else False
        self.changed()

    def start(self):
        if self.child is not None or self.ended:
            return False
        if not self.backoff.allow(time.monotonic()):
            log("the keyboard keeps ending; its button starts it again")
            return False
        try:
            self.child = Gio.Subprocess.new([sys.executable, PROGRAM], Gio.SubprocessFlags.NONE)
        except GLib.Error as e:
            log("no keyboard: %s" % e.message)
            return False
        self.child.wait_async(None, self._gone)
        return True

    def _gone(self, child, result):
        try:
            child.wait_finish(result)
        except GLib.Error:
            pass
        if child is self.child:
            self.child = None
            if not self.ended:
                GLib.timeout_add(400, lambda: self.start() and False)

    def toggle(self):
        """The button on the gesture bar."""
        if self.start():                        # it had given up; it opens by itself at the next tap
            return
        from kitemobile import oskclient
        oskclient.ask("Toggle")

    def stop(self):
        self.ended = True
        if self.child is not None:
            self.child.send_signal(15)
