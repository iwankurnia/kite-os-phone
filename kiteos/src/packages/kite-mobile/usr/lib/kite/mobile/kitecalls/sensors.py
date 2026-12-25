"""The proximity sensor and which way the phone lies, through iio-sensor-proxy
(net.hadess.SensorProxy). A sensor runs only while it is claimed: the first from
ringing to hanging up, the second while it rings."""
from gi.repository import Gio, GLib

NAME, PATH = "net.hadess.SensorProxy", "/net/hadess/SensorProxy"
PROPERTIES = "org.freedesktop.DBus.Properties"


class Sensors:
    """near(bool) and face_down() are called on the main loop."""

    def __init__(self, bus, near, face_down):
        self.bus, self.on_near, self.on_face_down = bus, near, face_down
        self.wanted = set()                 # "Proximity", "Accelerometer"
        self.near = False
        self.tilt = None
        self.link = self.watch = 0

    def want(self, proximity, lie):
        wanted = {n for n, on in (("Proximity", proximity), ("Accelerometer", lie)) if on}
        gone, new = self.wanted - wanted, wanted - self.wanted
        self.wanted = wanted
        if wanted and not self.watch:
            self.link = self.bus.signal_subscribe(NAME, PROPERTIES, "PropertiesChanged", PATH, None,
                                                  Gio.DBusSignalFlags.NONE, lambda *a: self._take(a[5].unpack()[1]))
            # also when the service starts anew in the middle of a call
            self.watch = Gio.bus_watch_name_on_connection(self.bus, NAME, Gio.BusNameWatcherFlags.AUTO_START,
                                                          lambda *_: self._claim(self.wanted), self._lost)
        else:
            self._claim(new)
        for sensor in gone:
            self._call(NAME, "Release" + sensor, None, None)
        if "Proximity" in gone:
            self._set_near(False)
        if "Accelerometer" in gone:
            self.tilt = None
        if not wanted and self.watch:
            self.bus.signal_unsubscribe(self.link)
            Gio.bus_unwatch_name(self.watch)
            self.link = self.watch = 0

    def _lost(self, *_):
        self._set_near(False)               # no sensor: the screen must not stay dark
        self.tilt = None

    def _call(self, interface, method, args, done):
        def finished(bus, result):
            try:
                value = bus.call_finish(result)
            except GLib.Error:
                return
            if done:
                done(value.unpack() if value is not None else ())
        self.bus.call(NAME, PATH, interface, method, args, None, Gio.DBusCallFlags.NONE, 3000, None, finished)

    def _claim(self, sensors):
        for sensor in sensors:
            self._call(NAME, "Claim" + sensor, None, lambda _a: self._call(
                PROPERTIES, "GetAll", GLib.Variant("(s)", (NAME,)), lambda answer: self._take(answer[0])))

    def _take(self, found):
        if "ProximityNear" in found and "Proximity" in self.wanted:
            self._set_near(bool(found["ProximityNear"]))
        if "AccelerometerTilt" in found and "Accelerometer" in self.wanted:
            before, self.tilt = self.tilt, found["AccelerometerTilt"]
            # turned over while it rang; one that lay on its face from the start rings on
            if self.tilt == "face-down" and before not in (None, "undefined", "face-down"):
                self.on_face_down()

    def _set_near(self, near):
        if near != self.near:
            self.near = near
            self.on_near(near)
