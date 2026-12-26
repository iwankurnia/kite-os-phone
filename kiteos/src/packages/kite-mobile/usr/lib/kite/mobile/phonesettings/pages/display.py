"""Settings > Display on a phone: brightness, warmth at night, the size of text and
when the screen goes off. The one screen has one resolution; nothing to choose."""
import kitemobile as km
import kiteui
from gi.repository import GLib

from .. import desktop, gamma, host

util = desktop.module("util")
looks = desktop.module("looks")
power = desktop.module("power")
nightpanel = desktop.module("nightpanel")
SIZES = tuple(s for s in looks.TEXT_SIZES if s[0] != 1.5) + ((1.4, "Very large"), (1.6, "Largest"))
SCREEN_OFF = ((15, "15 seconds"), (30, "30 seconds"), (60, "1 minute"), (120, "2 minutes"), (300, "5 minutes"),
              (600, "10 minutes"), (-1, "Never"))


def words_for(choices, value):
    value = power.nearest(choices, value)
    return next(label for v, label in choices if v == value)


class Page(host.PhonePage):
    rows = (("brightness", "Brightness", "dark bright screen"),
            ("auto", "Adjust brightness by itself", "auto automatic light sensor"),
            ("text", "Text size", "font bigger larger smaller"),
            ("off", "Screen off after", "timeout sleep idle")) + (nightpanel.ROWS if gamma.there() else ())

    def build(self):
        self.level, self.handler = None, 0
        self.slider = self.keep("brightness", km.SliderRow("Brightness", 50, 1, 100, 1, self.on_brightness,
                                                           icon="display-brightness-symbolic"))
        self.auto = self.keep("auto", km.SwitchRow("Adjust it by itself", "Follows the light around you, and learns from "
                                                   "the brightness you choose", on_change=self.on_auto))
        self.bright = km.Card(self.slider, self.auto)
        self.text = self.keep("text", km.Row("Text size", value="", on_activate=self.on_text,
                                             icon="kite-text-size-symbolic"))
        self.night = nightpanel.NightPanel(self) if gamma.there() else None     # else a switch that changes nothing
        self.off = self.keep("off", km.Row("Screen off after", value="", on_activate=self.on_off,
                                           icon="kite-clock-timer-symbolic"))
        self.quiet = False
        return host.body(self.bright, km.Card(self.text, self.off), *([self.night.widget] if self.night else []),
                         host.note("Dark mode is in Appearance, turning the screen in Rotation and sensors."))

    def shown(self):
        from kiteshell import media
        self.level = media.brightness()
        self.handler = self.level.connect("changed", lambda *_: self.show_level())
        self.show_level()
        self.later(self.read, self.fill)
        if self.night is not None:
            self.night.refresh()

    def hidden(self):
        if self.level is not None and self.handler:
            self.level.disconnect(self.handler)
        self.level, self.handler = None, 0

    @staticmethod
    def read():
        from kiteshell import autobright
        idle = power.idle_settings()
        off = idle["SCREEN_OFF_ON_BATTERY"]
        return {"sensor": autobright.has_sensor(), "auto": util.wf_bool("kite-shell", "auto_brightness", True),
                "off": power.screen_off() if off is None else (off or -1)}

    def fill(self, found):
        self.quiet = True
        self.auto.switch.set_active(found["sensor"] and found["auto"])
        self.quiet = False
        host.show(self.auto, found["sensor"])
        self.off.set_value(words_for(SCREEN_OFF, found["off"]))
        self.off_now = found["off"]
        self.text.set_value(next((w for v, w in SIZES if abs(v - self.scale()) < 0.03), "%d %%" % (self.scale() * 100)))

    @staticmethod
    def scale():
        settings = host.gsettings("org.gnome.desktop.interface")
        return settings.get_double("text-scaling-factor") if settings is not None else 1.0

    def show_level(self):
        if self.level is None:
            return
        host.show(self.slider, self.level.available)
        host.show(self.bright, self.level.available)
        if self.level.available and abs(self.slider.slider.get_value() - self.level.percent) >= 1:
            self.quiet = True
            self.slider.slider.set_value(self.level.percent)
            self.quiet = False

    def on_brightness(self, value):
        if not self.quiet and self.level is not None:
            self.level.set_percent(int(value))

    def on_auto(self, on):
        if not self.quiet:
            host.store(self, "auto_brightness", "true" if on else "false")

    def on_text(self):
        self.push(TextSize(self))

    def on_off(self):
        def pick(seconds):
            self.off.set_value(words_for(SCREEN_OFF, seconds))
            self.off_now = seconds
            kiteui.run_async(lambda: keep_screen_off(seconds))
        km.choose(self.window, "Screen off after", SCREEN_OFF, power.nearest(SCREEN_OFF, getattr(self, "off_now", 60)), pick)

    def remeasure(self):
        """nightpanel asks for it after its rows changed."""
        self.window.refit()


def keep_screen_off(seconds, plugged=None):
    """The time on battery (and, given PLUGGED, on the charger)."""
    battery = desktop.module("pages.battery")
    on_battery = battery.system_answers()[0]
    if plugged is None:
        now = power.idle_settings()["SCREEN_OFF_PLUGGED_IN"]
        plugged = seconds if now is None else (now or -1)
    power.set_screen_off_times(seconds, plugged, on_battery)
    util.restart_idle()


class TextSize(host.PhonePage):
    """A size, seen before it is chosen: the words here change with the slider."""
    id, title = "display/text", "Text size"

    def __init__(self, parent):
        super().__init__(parent.window)
        self.settings = host.gsettings("org.gnome.desktop.interface")
        self.timer = 0

    def build(self):
        steps = [v for v, _w in SIZES]
        now = min(range(len(steps)), key=lambda i: abs(steps[i] - Page.scale()))
        slider = self.slider = km.SliderRow(SIZES[now][1], now, 0, len(steps) - 1, 1, self.on_size)
        slider.slider.set_digits(0)
        km.set_name(slider.slider, "Text size")
        sample = km.Card(km.Row("Ayu Lestari", "Sent the photos from Saturday", icon=km.Avatar("Ayu Lestari", 40),
                                value="09:47"),
                         km.Row("Take the train at 08:15", "Tomorrow, platform 3", icon="x-office-calendar-symbolic"))
        return host.body(sample, km.Card(slider), host.note("For KiteOS and for every app that follows the system's text size."))

    def on_size(self, value):
        scale, words = SIZES[int(round(value))]
        self.slider.title.set_text(words)
        if self.timer:
            GLib.source_remove(self.timer)

        def apply():
            self.timer = 0
            if self.settings is not None:
                self.settings.set_double("text-scaling-factor", scale)
            return False
        self.timer = GLib.timeout_add(250, apply)       # when the finger rests: every window draws anew
