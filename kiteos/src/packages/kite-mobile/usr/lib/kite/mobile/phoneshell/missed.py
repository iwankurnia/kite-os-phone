"""The light in the phone's upper edge: it blinks when something came while the screen was dark, until somebody looks. The chip
blinks by itself, asleep too (the kernel's LED "...:missed", chips/s2mu004/leds-s2mu004-rgb.c): switched on once and off
once, nothing runs meanwhile. A phone without such a light has none of this. No GTK."""
import glob
import os

from . import log

KEY = "missed_light"            # shell.ini: Settings > Notifications


def light(root=None):
    found = sorted(glob.glob(os.path.join(root or os.environ.get("KITE_LEDS", "/sys/class/leds"), "*:missed")))
    return found[0] if found else None


class Missed:
    """PUT(name of the LED, 0 or 1) sets it."""

    def __init__(self, path, put, wanted):
        self.path, self.put, self.wanted = path, put, wanted
        self.dark, self.waiting, self.on = False, set(), False

    def came(self, note, quiet, low):
        """A notification: QUIET with Do not disturb, LOW when it is not worth a sound. What rings is there to be heard."""
        if self.dark and not quiet and not low and not note.ringing and self.wanted():
            self.waiting.add(note.id)
            self.set(True)

    def there(self, ids):
        """What is in the list now: seen on another device, or taken back."""
        self.waiting &= set(ids)
        if not self.waiting:
            self.set(False)

    def screen(self, on):
        self.dark = not on
        if on:
            self.waiting.clear()
            self.set(False)

    def set(self, on):
        if on != self.on:
            self.on = on
            self.put(os.path.basename(self.path), int(on))


def start(shell):
    """For the shell; None without a light."""
    path = light()
    if path is None:
        return None
    from gi.repository import Gio, GLib
    from kiteshell import shellconf, wf

    def put(name, value):
        def done(bus, result):
            try:
                bus.call_finish(result)
            except GLib.Error as e:
                log("the light: %s" % e.message)
        try:                                    # logind lets the person at the phone set its lights, as with the torch
            Gio.bus_get_sync(Gio.BusType.SYSTEM, None).call(
                "org.freedesktop.login1", "/org/freedesktop/login1/session/auto", "org.freedesktop.login1.Session", "SetBrightness",
                GLib.Variant("(ssu)", ("leds", name, value)), None, Gio.DBusCallFlags.NONE, 2000, None, done)
        except GLib.Error as e:
            log("the light: %s" % e.message)

    missed = Missed(path, put, lambda: shellconf.get_bool(KEY, True))
    put(os.path.basename(path), 0)              # one that a former shell left on

    def event(e):
        if isinstance(e, dict) and e.get("event") == "kite-rest/screen":
            missed.screen(bool(e.get("on")))

    def listen(offered):
        if offered:
            missed.watch = wf.Watch(event, method="kite-rest/watch")
    wf.when_known("kite-rest/watch", listen)    # asked beside us: a compositor that is busy holds nothing up
    return missed
