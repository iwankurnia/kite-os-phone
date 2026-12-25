"""The phone's flash as a light: through logind, which lets the person at the
phone set the lights of the machine (Session.SetBrightness), so nothing needs
more rights. No light: `Torch.found()` is None and no button is shown."""
import glob
import os

from gi.repository import Gio, GLib

ROOT = os.environ.get("KITE_LEDS", "/sys/class/leds")
SESSION = ("org.freedesktop.login1", "/org/freedesktop/login1/session/auto", "org.freedesktop.login1.Session")


class Torch:
    def __init__(self, path, highest):
        self.path, self.highest, self.on = path, highest, False

    @classmethod
    def found(cls):
        for path in sorted(glob.glob(os.path.join(ROOT, "*"))):
            name = os.path.basename(path)
            if name.endswith((":flash", ":torch")) or name in ("flash", "torch"):
                try:
                    with open(os.path.join(path, "max_brightness"), encoding="ascii") as f:
                        highest = int(f.read())
                except (OSError, ValueError):
                    continue
                if highest > 0:
                    return cls(path, highest)
        return None

    def set(self, on, part=1.0):
        """PART of what the driver allows for a light that stays on."""
        if on == self.on:
            return
        self.on = on
        level = max(1, int(self.highest * part)) if on else 0
        try:
            bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
            bus.call(*SESSION, "SetBrightness", GLib.Variant("(ssu)", ("leds", os.path.basename(self.path), level)), None,
                     Gio.DBusCallFlags.NONE, 1000, None, self._set)
        except GLib.Error as e:
            print("kite-camera: the light: %s" % e.message, flush=True)

    @staticmethod
    def _set(bus, result):
        try:
            bus.call_finish(result)
        except GLib.Error as e:
            print("kite-camera: the light: %s" % e.message, flush=True)
