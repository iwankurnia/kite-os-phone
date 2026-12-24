"""Settings > Rotation and sensors: whether the screen turns with the phone, what the
light sensor does, and which sensors answer.

iio-sensor-proxy (net.hadess.SensorProxy) says which sensors there are. A sensor
measures only while somebody has claimed it: here the light and the nearby sensor
are claimed for the test, while it is open, and at no other time."""
import kitemobile as km
from gi.repository import GLib

from .. import bus, desktop, host

util = desktop.module("util")
PROXY, PATH = "net.hadess.SensorProxy", "/net/hadess/SensorProxy"
KINDS = (("HasAccelerometer", "Motion", "Turns the screen, and stops a ringing phone that is turned over",
          "rotation-allowed-symbolic"),
         ("HasAmbientLight", "Light", "Sets the brightness", "display-brightness-symbolic"),
         ("HasProximity", "Nearby", "Switches the screen off at your ear", "phone-symbolic"),
         ("HasCompass", "Compass", "Which way the phone points, for maps", "compass-symbolic"))


class Page(host.PhonePage):
    rows = (("rotate", "Turn the screen with the phone", "rotation lock landscape portrait auto-rotate"),
            ("light", "Adjust brightness by itself", "auto brightness light sensor"),
            ("sensors", "Sensors", "motion light nearby compass accelerometer proximity test"))

    def build(self):
        self.proxy = bus.Service(PROXY, PATH, start=True)
        self.quiet, self.chosen = False, (False, False)
        self.rotate = self.keep("rotate", km.SwitchRow("Turn the screen with the phone", "Off: it stays as it is",
                                                       icon="rotation-allowed-symbolic", on_change=self.on_rotate))
        self.light = self.keep("light", km.SwitchRow("Adjust brightness by itself", "Follows the light around you",
                                                     icon="display-brightness-symbolic", on_change=self.on_light))
        self.rows_of, self.list = {}, km.Card()
        for key, title, text, icon in KINDS:
            self.rows_of[key] = self.list.add_row(km.Row(title, text, icon=icon))
        self.anchor("sensors", self.list)
        self.test = km.BigButton("Test the sensors", self.on_test, kind="plain")
        return host.body(km.Card(self.rotate, self.light), km.Section("Sensors"), self.list, self.test,
                         host.note("A sensor measures only while something uses it. Nothing of it is stored."))

    def shown(self):
        self.proxy.there(self.on_there)
        self.later(lambda: (util.wf_bool("kite-shell", "rotation_unlocked"), util.wf_bool("kite-shell", "auto_brightness", True)),
                   self.fill)

    def hidden(self):
        self.proxy.quiet()

    def fill(self, values):
        self.chosen = values
        self.show_choices()

    def show_choices(self):
        """A switch without its sensor is off: that is what the phone does."""
        rotate, light = self.chosen
        self.quiet = True
        self.rotate.switch.set_active(rotate and self.rotate.get_sensitive())
        self.light.switch.set_active(light and self.light.get_sensitive())
        self.quiet = False

    def on_there(self, _there):
        self.proxy.get_all(PROXY, self.show)            # starts it when it sleeps
        self.proxy.get_all(PROXY + ".Compass", self.show_compass, PATH + "/Compass")

    def show(self, found):
        found = found or {}
        for key, _title, text, _icon in KINDS[:3]:
            here = bool(found.get(key))
            self.rows_of[key].set_subtitle(text if here else "Not found")
            self.rows_of[key].set_sensitive(here)
        self.rotate.set_sensitive(bool(found.get("HasAccelerometer")))
        self.light.set_sensitive(bool(found.get("HasAmbientLight")))
        self.rotate.set_subtitle("Off: it stays as it is" if found.get("HasAccelerometer") else
                                 "The motion sensor does not answer")
        self.light.set_subtitle("Follows the light around you" if found.get("HasAmbientLight") else
                                "The light sensor does not answer")
        host.show(self.test, any(found.get(k) for k, *_r in KINDS[:3]))
        self.show_choices()

    def show_compass(self, found):
        here = bool((found or {}).get("HasCompass"))
        self.rows_of["HasCompass"].set_subtitle(KINDS[3][2] if here else "Not found")
        self.rows_of["HasCompass"].set_sensitive(here)

    def on_rotate(self, on):
        if not self.quiet:
            self.chosen = (on, self.chosen[1])
            host.store(self, "rotation_unlocked", "true" if on else "false")

    def on_light(self, on):
        if not self.quiet:
            self.chosen = (self.chosen[0], on)
            host.store(self, "auto_brightness", "true" if on else "false")

    def on_test(self):
        self.push(Test(self.window))


class Test(host.PhonePage):
    """What the sensors say, live, for as long as this page is open."""
    id, title = "sensors/test", "Test the sensors"
    TURNS = {"normal": "Upright", "bottom-up": "Upside down", "left-up": "On its left side", "right-up": "On its right side"}

    def build(self):
        self.proxy = bus.Service(PROXY, PATH, start=True)
        self.here = {}
        self.turn = km.Row("Motion", "Turn the phone", value="", icon="rotation-allowed-symbolic")
        self.light = km.Row("Light", "Cover the top of the screen with a hand", value="", icon="display-brightness-symbolic")
        self.near = km.Row("Nearby", "Hold a hand over the top", value="", icon="phone-symbolic")
        return host.body(km.Card(self.turn, self.light, self.near),
                         host.note("Each value changes as you try it. One that never does belongs to a sensor that does "
                                   "not work."))

    def shown(self):
        self.proxy.listen(self.changed, bus.PROPERTIES, "PropertiesChanged", PATH)
        for what in ("Accelerometer", "Light", "Proximity"):
            self.proxy.call("Claim" + what, None, lambda _a, _e: None)
        GLib.timeout_add(300, lambda: self.on_screen and self.proxy.get_all(PROXY, self.show) and False)

    def hidden(self):
        for what in ("Accelerometer", "Light", "Proximity"):
            self.proxy.call("Release" + what)
        self.proxy.quiet()

    def changed(self, _path, _signal, args):
        self.show(args[1])

    def show(self, values):
        self.here.update(values or {})
        now = self.here
        self.turn.set_value(self.TURNS.get(now.get("AccelerometerOrientation"), "Not known"))
        level = now.get("LightLevel")
        unit = " lux" if now.get("LightLevelUnit") == "lux" else " %"
        self.light.set_value("Not known" if level is None else "%d%s" % (round(level), unit))
        near = now.get("ProximityNear")
        self.near.set_value("Not known" if near is None else "Something is near" if near else "Nothing near")
