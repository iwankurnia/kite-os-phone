"""Settings > Battery on a phone, with two pages under it: "While the screen is
off" (battery/sleep) and "Battery use" (battery/use).

Power modes, charge limit, health and the power button are the laptop's code
(kitesettings.power, batteryhealth, its Battery page); what sleeps, wakes and
uses the battery comes from org.kiteos.Life1 (../life.py)."""
import os
import time

import kitemobile as km
import kiteui
from gi.repository import GLib, Gtk

from .. import desktop, host, life
from .display import SCREEN_OFF, words_for

desk = desktop.module("pages.battery")
power = desktop.module("power")
util = desktop.module("util")
widgets = desktop.module("widgets")
LOCK = ((0, "At once"), (5, "5 seconds"), (30, "30 seconds"), (60, "1 minute"), (120, "2 minutes"), (300, "5 minutes"),
        (600, "10 minutes"))
BUTTON = {"lock": "Lock and switch the screen off", "ask": "Ask me", "sleep": "Sleep", "poweroff": "Shut down",
          "nothing": "Do nothing"}
# What each mode does on a phone. kite-power's limits for the processor and the graphics are for Intel's and
# AMD's chips and touch nothing here, so neither is promised; the screen's times follow the charger, not the mode.
SAVES = ("Wi-Fi and idle parts of the phone sleep when not in use.",
         "The blur behind the open apps is left out, and reading your files for the search pauses.",
         "Apps that wake now and then do so once an hour at most.")
BALANCED = ("Idle parts save power as in Battery saver. Blur stays, and apps check for messages as often as you chose. The phone "
            "goes back to it by itself.")
BEST = ("Wi-Fi and the idle parts of the phone stay awake, so that they answer at once; the battery empties sooner. The processor is as "
        "quick as in the other two.")
UNTIL = "Chosen: until you plug in or unplug the charger, or restart."
# kite-power's own mode for a phone is Balanced (kite-device-phone, power.conf); the first two are a device's without that file
MODE_WORDS = {"ac": "Plugged in. Battery saver comes on when you unplug.", "saving": "On battery. It goes when you plug in.",
              "balanced": "What this phone uses by itself, plugged in or not."}
PHONE_SHELL = "/usr/lib/kite/mobile/kite-mobile-shell"          # there a press locks; the menu is on a long press


def gather(read=desk.gather):
    """The laptop's facts; a phone shows the percentage unless it was told not to (phoneshell.device.percent_wanted)."""
    return dict(read(), percentage=util.wf_bool("kite-shell", "battery_percentage", True))


desk.gather = gather                                            # its page asks its module for them


def button_choices():
    """What the power button can be told, and what it does unasked."""
    if os.path.exists(PHONE_SHELL):
        return {key: words for key, words in BUTTON.items() if key != "ask"}, "lock"
    return BUTTON, "ask"


class Page(desk.Page):
    title = "Battery"
    rows = (("level", "Battery", "charge level percent time left"),
            ("use", "Battery use", "usage per app which app drains"),
            ("mode", "Power mode", "battery saver balanced best performance"),
            ("screen-off", "Screen off on battery", "timeout idle display"),
            ("sleep", "While the screen is off", "sleep standby check messages wake night"),
            ("percentage", "Show battery percentage", "percent number status bar icon"),
            ("charge-limit", "Stop charging at about 80 %", "battery health limit wear"),
            ("power-button", "When I press the power button", "key lock shut down"),
            ("health", "Battery health", "condition wear capacity cycles"))

    def build(self):
        self.life = None
        self.file_monitor = self.upower = self.upower_manager = self.powerd = None
        self.upower_handler = self.manager_handler = self.powerd_handler = 0
        self.switching, self.health_proxies = False, {}
        self.idle, self.on_battery = dict(power.idle_settings()), False

        self.level = self.row("level", "", icon="battery-symbolic")
        self.use = self.row("use", "Last 24 hours, app by app", on_activate=lambda: self.open_part("use"),
                            icon="chart-line-symbolic")
        self.battery_section = km.Card(self.level, self.use)

        self.mode_line = host.note("")
        self.modes = {}
        self.mode_section = km.Card()
        for stop, words in power.STOPS:
            mark = host.tick(False)
            row = km.Row(words, control=mark, on_activate=lambda s=stop: self.on_mode(s), chevron=False,
                         icon="power-profile-%s-symbolic" % {"saver": "power-saver", "full": "performance"}.get(stop, stop))
            self.modes[stop] = (row, mark)
            self.mode_section.add_row(row)
        self.anchor("mode", self.mode_section)

        self.screen_battery = self.row("screen-off", None, title="Screen off on battery",
                                       on_activate=lambda: self.pick_off("SCREEN_OFF_ON_BATTERY"))
        self.screen_plugged = km.Row("Screen off when plugged in", on_activate=lambda: self.pick_off("SCREEN_OFF_PLUGGED_IN"))
        self.lock_row = km.Row("Lock the screen after", "",
                               on_activate=self.pick_lock)
        self.anchor("lock-after", self.lock_row)
        self.sleep = self.row("sleep", "", on_activate=lambda: self.open_part("sleep"))
        self.awake_card = km.Card()
        self.awake_section = host.section("Keeping the phone awake", self.awake_card)
        host.show(self.awake_section, False)

        self.percentage_switch = widgets.switch(True, self.on_percentage)
        self.limit_switch = widgets.switch(False, self.on_limit)
        self.percentage_row = self.row("percentage", "Beside the battery at the top of the screen", self.percentage_switch)
        self.limit_row = self.row("charge-limit", "The battery wears out more slowly. Switch it off before a day away from "
                                  "the charger.", self.limit_switch)
        self.press = self.row("power-button", "", on_activate=lambda: self.pick_button("POWER_BUTTON"))
        self.health_box = self.anchor("health", host.body())
        self.health_section = host.section("Battery health", self.health_box)
        host.show(self.health_section, False)

        saver = [host.note("•  " + line) for line in SAVES]
        what = host.fold("What the power modes do", "The three, spelt out", km.Section("Battery saver"),
                         *saver, km.Section("Balanced"),
                         host.note(BALANCED), km.Section("Best performance"), host.note(BEST))
        return host.body(self.battery_section, km.Section("Power mode"), self.mode_section, self.mode_line,
                         km.Section("Screen and sleep"),
                         km.Card(self.screen_battery, self.screen_plugged, self.lock_row, self.sleep), self.awake_section,
                         km.Section("Status bar and charging"), km.Card(self.percentage_row, self.limit_row),
                         km.Section("Power button"), km.Card(self.press), self.health_section, what)

    def part(self, name):
        return {"sleep": Sleep, "use": Use}[name](self.window) if name in ("sleep", "use") else None

    def open_part(self, name):
        self.window.open(self.part(name))

    # -- on the screen
    def shown(self):
        super().shown()
        self.life = life.client(self.on_life)
        self.show_sleep()

    def hidden(self):
        if self.life is not None:
            self.life.close_client()
            self.life = None
        super().hidden()

    def on_life(self, what, _value):
        if what in ("there", "Settings"):
            self.show_sleep()

    def show_sleep(self):
        if self.life is not None:
            self.life.values(self.say_sleep)
        else:
            self.say_sleep(None)

    def say_sleep(self, found):
        if not self.on_screen:
            return
        settings = (found or {}).get("Settings")
        if not settings:
            self.sleep.set_subtitle("Sleeping is not set up on this phone yet: apps keep running")
            return
        checks = "Checks for messages: %s" % life.CHECK_WORDS.get(settings.get("checkins"), "Normally").lower()
        self.sleep.set_subtitle("%s. %s" % ("The phone does not sleep yet, apps pause" if found.get("SleepState") == "off" else
                                            "The phone sleeps 5 seconds after the screen goes off", checks))

    def show_mode(self):
        line = UNTIL if power.chosen() else MODE_WORDS.get(power.mode(), "")
        self.mode_line.set_text(line)
        self.mode_line.set_visible(bool(line))
        now = power.stop(power.mode())
        for stop, (row, mark) in self.modes.items():
            mark.set_opacity(1.0 if stop == now else 0.0)
            context = row.get_style_context()
            (context.add_class if stop == now else context.remove_class)("km-chosen")
            km.set_name(row, dict(power.STOPS)[stop] + (", chosen" if stop == now else ""))

    def fill(self, info):
        for part in (self.mode_section, self.mode_line):
            host.show(part, info["offered"])
        self.show_mode()
        self.show_health(info["health"])
        offered, on = info["limit"]
        host.show(self.limit_row, offered)
        self.limit_switch.set_quietly(on)
        self.percentage_switch.set_quietly(info["percentage"])
        self.on_battery = info["on_battery"]
        self.idle = dict(info["idle"])
        screen = info["screen"]
        for row, key in ((self.screen_battery, "SCREEN_OFF_ON_BATTERY"), (self.screen_plugged, "SCREEN_OFF_PLUGGED_IN")):
            value = self.idle[key]
            self.idle[key] = screen if value is None else (value or -1)
            self.say(row, words_for(SCREEN_OFF, self.idle[key]))
        self.lock_now = info["lock"]
        self.say(self.lock_row, words_for(LOCK, self.lock_now) if self.lock_now else "Never")
        choices, unasked = button_choices()
        said = info["buttons"]["POWER_BUTTON"]
        self.pressed = said if said in choices else unasked
        self.press.set_subtitle(choices[self.pressed])
        self.show_level()
        if self.upower is None:
            from ..values import battery
            level, charging = battery()
            self.level.set_subtitle("%d %%%s" % (level, ", charging" if charging else "") if level is not None else
                                    "The phone does not tell how full it is")

    @staticmethod
    def say(row, value):
        """A value on a row that was made without one goes under its title."""
        row.set_subtitle(value)

    # -- changes
    def on_mode(self, stop):
        if stop == power.stop(power.mode()):
            return
        self.modes[stop][1].set_opacity(0.5)

        def done(ok):
            self.show_mode()
            if not ok and self.on_screen:
                self.window.snack("The power mode could not be changed")
        kiteui.run_async(lambda: power.choose(stop), done, lambda _e: done(False))

    def pick_off(self, key):
        def pick(seconds):
            self.idle[key] = seconds
            row = self.screen_battery if key == "SCREEN_OFF_ON_BATTERY" else self.screen_plugged
            self.say(row, words_for(SCREEN_OFF, seconds))
            on, plugged, now = self.idle["SCREEN_OFF_ON_BATTERY"], self.idle["SCREEN_OFF_PLUGGED_IN"], self.on_battery
            kiteui.run_async(lambda: (power.set_screen_off_times(on, plugged, now), util.restart_idle()), None, self.failed)
        km.choose(self.window, "Screen off", SCREEN_OFF, power.nearest(SCREEN_OFF, self.idle.get(key) or 60), pick)

    def pick_lock(self):
        def pick(seconds):
            self.lock_now = seconds
            self.say(self.lock_row, words_for(LOCK, seconds) if seconds else "Never")
            self.on_lock_after(seconds)
        choices = [c for c in LOCK if c[0]]
        km.choose(self.window, "Lock the screen after", choices, getattr(self, "lock_now", 120), pick)

    def pick_button(self, key):
        def pick(value):
            self.pressed = value
            self.press.set_subtitle(BUTTON[value])
            self.on_button(key, value)
        km.choose(self.window, "When I press the power button", list(button_choices()[0].items()), self.pressed, pick)


# --------------------------------------------- while the screen is off --
class Sleep(host.PhonePage):
    id, title = "battery/sleep", "While the screen is off"

    def build(self):
        self.life = None
        self.quiet = False
        self.head = km.Row("Sleep", "Five seconds after the screen goes off the phone sleeps, unless something below keeps it "
                           "awake. Apps pause anyway. Calls, texts and alarms always wake it.",
                           icon="weather-clear-night-symbolic", lines=6)
        self.checks, card = {}, km.Card()
        for name, words, text in life.CHECKS:
            mark = host.tick(False)
            row = km.Row(words, text, control=mark, on_activate=lambda n=name: self.set("checkins", n), chevron=False)
            self.checks[name] = (row, mark)
            card.add_row(row)
        self.apps = km.Row("Apps that wake now and then", "", on_activate=lambda: self.window.show_page("apps"))
        card.add_row(self.apps)
        self.charging = km.SwitchRow("Stay awake while charging", "Apps still pause when you leave them",
                                     on_change=lambda on: self.quiet or self.set("charging", on))
        self.night = km.Card()
        self.now = km.Card()
        self.saver = host.note("Battery saver is on: until you plug in or choose Balanced, they check once an hour at most.")
        host.show(self.saver, False)
        self.night_box = host.section("Last night", self.night)
        host.show(self.night_box, False)
        return host.body(km.Card(self.head), km.Section("Check for new messages"),
                         host.note("For apps set to “Wakes now and then”. They check together, so one wake serves all."),
                         self.saver, card, km.Card(self.charging), self.night_box,
                         km.Section("Keeps the phone awake now"), self.now)

    def shown(self):
        self.life = life.client(self.changed)
        if self.life is not None:
            self.life.values(self.fill)
        else:
            self.fill(None)

    def fill(self, found):
        if not self.on_screen:
            return
        settings = (found or {}).get("Settings")
        host.show(self.saver, power.mode() == "saving" and (settings or {}).get("checkins") in ("often", "normal"))
        if not settings:
            self.host.set_state("empty", "Not set up yet", "The part of KiteOS that pauses apps and lets the phone sleep does "
                                "not run on this phone.", icon="weather-clear-night-symbolic")
            return
        self.host.set_state("ready")
        self.show_settings(settings)
        if found.get("SleepState") == "off":
            self.head.set_subtitle("This phone does not sleep yet: its drivers are not ready for it. Apps pause all the same, "
                                   "and calls, texts and alarms come through.")
        self.life.get("KeptAwake", self.show_awake)
        self.life.get("LastNight", self.show_night)
        self.life.get("ListApps", self.show_apps)

    def hidden(self):
        if self.life is not None:
            self.life.close_client()
            self.life = None

    def changed(self, what, value):
        if what == "Settings":
            self.show_settings(value)
        elif what == "Awake":
            self.show_awake(value)
        elif what == "there" and self.on_screen and self.life is not None:
            self.life.values(self.fill)             # it came, or went: the page says which

    def set(self, name, value):
        if self.life is not None:
            self.life.do("SetSetting", "sv", name, GLib.Variant("b" if isinstance(value, bool) else "s", value))
            if name == "checkins":
                self.show_settings({"checkins": value})
                host.show(self.saver, power.mode() == "saving" and value in ("often", "normal"))

    def show_settings(self, settings):
        now = settings.get("checkins")
        for name, (row, mark) in self.checks.items():
            mark.set_opacity(1.0 if name == now else 0.0)
            km.set_name(row, "%s, %s%s" % (life.CHECK_WORDS[name], row.subtitle.get_text(), ", chosen" if name == now else ""))
        if "charging" in settings:
            self.quiet = True
            self.charging.switch.set_active(bool(settings["charging"]))
            self.quiet = False

    def show_apps(self, apps):
        names = sorted({life.name(a["id"]) for a in apps or () if a.get("policy") == "checkin"})
        self.apps.set_subtitle(", ".join(names) or "None: every app pauses when you leave it")

    def show_awake(self, holds):
        self.now.clear()
        for _kind, app, words in holds or ():
            row = km.Row(life.name(app) if app else words, words if app else None,
                         icon=life.icon(app) if app else "dialog-information-symbolic")
            if app:
                stop = km.TextButton("Stop", lambda a=app: self.stop(a))
                km.set_name(stop, "Stop %s" % life.name(app))
                stop.set_margin_end(km.HAIR)
                row.line.pack_end(stop, False, False, 0)
            self.now.add_row(row)
        if not holds:
            self.now.add_row(km.Row("Nothing", "The phone will sleep after the screen goes off",
                                    icon="object-select-symbolic"))
        self.now.show_all()

    def stop(self, app):
        if self.life is None:
            return
        self.life.do("Stop", "s", app)
        self.snack("%s stopped" % life.name(app))

    def show_night(self, night):
        self.night.clear()
        found = bool(night and night.get("to"))
        host.show(self.night_box, found)
        if not found:
            return
        clock = host.clock
        woke = life.woke_words(night.get("woke"))
        self.night.add_row(km.Row("Asleep %s" % life.lasted(night.get("asleep")),
                                  "%s to %s, used %s" % (clock(night["from"]), clock(night["to"]),
                                                         life.percent(night.get("used", 0))),
                                  icon="weather-clear-night-symbolic"))
        band = Band(night)
        km.set_name(band, "Asleep from %s to %s, woke for %s" % (clock(night["from"]), clock(night["to"]),
                                                               ", ".join(woke) or "nothing"))
        row = Gtk.ListBoxRow()
        row.set_activatable(False)
        row.set_can_focus(False)
        row.add(band)
        self.night.add_row(row)
        self.night.add_row(km.Row("Woke for", ", ".join(woke) or "Nothing", lines=4))
        self.night.show_all()


class Band(Gtk.DrawingArea):
    """The night as a line: asleep in the accent, each wake a notch."""

    def __init__(self, night):
        super().__init__()
        self.night = night
        self.set_size_request(-1, 56)
        self.connect("draw", self._draw)

    def _draw(self, _w, cr):
        from gi.repository import Pango, PangoCairo
        context = self.get_style_context()
        width, start = self.get_allocated_width() - 32, self.night["from"]
        full = max(1, self.night["to"] - start)
        accent, ink = colour(context, "kite_accent"), context.get_color(context.get_state())
        rounded(cr, 16, 10, width, 14, 7)
        cr.set_source_rgba(ink.red, ink.green, ink.blue, 0.12)
        cr.fill()
        rounded(cr, 16, 10, width, 14, 7)
        cr.save()
        cr.clip()
        for part in self.night.get("parts") or ():
            x, wide = 16 + width * (part["from"] - start) / full, width * (part["to"] - part["from"]) / full
            cr.set_source_rgba(accent.red, accent.green, accent.blue, 1)
            cr.rectangle(x, 10, max(1.0, wide - 1.5), 14)          # each time it woke is a notch
            cr.fill()
        cr.restore()
        layout = self.create_pango_layout("")
        layout.set_font_description(Pango.FontDescription("Inter 9"))
        cr.set_source_rgba(ink.red, ink.green, ink.blue, 0.72)
        for moment, end in ((start, False), (self.night["to"], True)):
            layout.set_text(host.clock(moment), -1)
            cr.move_to(16 + width - layout.get_pixel_size()[0] if end else 16, 32)
            PangoCairo.show_layout(cr, layout)
        return False


def colour(context, name):
    found, value = context.lookup_color(name)
    return value if found else context.get_color(context.get_state())


def rounded(cr, x, y, width, height, radius):
    cr.new_sub_path()
    cr.arc(x + width - radius, y + radius, radius, -1.5708, 0)
    cr.arc(x + width - radius, y + height - radius, radius, 0, 1.5708)
    cr.arc(x + radius, y + height - radius, radius, 1.5708, 3.1416)
    cr.arc(x + radius, y + radius, radius, 3.1416, 4.7124)
    cr.close_path()


# ------------------------------------------------------------ battery use --
class Use(host.PhonePage):
    id, title = "battery/use", "Battery use"
    MOST = 6
    life = None

    def build(self):
        self.whole = False
        self.chart = Chart()
        self.head = km.Row("", "", icon="battery-symbolic")
        frame = Gtk.ListBoxRow()
        frame.set_activatable(False)
        frame.set_can_focus(False)
        frame.add(self.chart)
        self.top = km.Card(self.head, frame)
        self.times = km.Card()
        self.saved = host.note("")
        self.list = km.Card()
        return host.body(km.Section("Last 24 hours"), self.top, self.times, self.saved, km.Section("By app"), self.list,
                         host.note("“In the background” is time an app ran while it was not on the screen: sound, a call, a "
                                   "check-in or “Always runs”. A paused app uses nothing. The share of each app is an "
                                   "estimate; the total is the battery's own."))

    def shown(self):
        made = self.life or life.client()
        if made is None:
            self.fill(None)
            return
        self.life = made
        if not self.times.get_children():
            self.host.set_state("loading")
        made.get("Usage", self.fill, "u", 24)

    def fill(self, usage):
        if not self.on_screen:
            return
        totals = (usage or {}).get("totals") or {}
        if not usage or not usage.get("levels"):
            self.host.set_state("empty", "Nothing measured yet", "Come back when the phone has been on battery for an hour or "
                                "two.", icon="battery-symbolic")
            return
        self.host.set_state("ready")
        self.usage = usage
        levels = in_order([(p["time"], p["percent"]) for p in usage["levels"]])
        self.chart.show_levels(levels)
        self.head.title.set_text("%s used" % life.percent(totals.get("drop", 0)))
        self.head.set_subtitle("%d %% now" % levels[-1][1])
        self.times.clear()
        for key, words in (("screen", "Screen on"), ("dark", "Awake, screen off"), ("asleep", "Asleep"),
                           ("charging", "Charging")):
            if totals.get(key) or key != "charging":
                self.times.add_row(km.Row(words, value=life.lasted(totals.get(key, 0))))
        self.times.show_all()
        saved = usage.get("saved") or 0
        self.saved.set_text("Pausing apps saved about %s (an estimate)." % life.percent(saved) if saved >= 0.5 else "")
        host.show(self.saved, saved >= 0.5)
        self.fill_apps()

    def fill_apps(self):
        apps = sorted(self.usage.get("apps") or (), key=lambda a: (a["app"] != "system", -a.get("percent", 0)))
        shown = apps if self.whole else apps[:self.MOST]
        self.list.clear()
        for app in shown:
            if app["app"] == "system":
                self.list.add_row(km.Row("Screen and system", "The screen's light, KiteOS itself",
                                         icon="smartphone-symbolic", value=life.percent(app.get("percent", 0))))
                continue
            title = life.name(app["app"])
            self.list.add_row(km.Row(title, life.use_words(app), icon=life.icon(app["app"]),
                                     value=life.percent(app.get("percent", 0)),
                                     on_activate=lambda a=app["app"]: self.window.show_page("apps/" + a)))
        rest = apps[len(shown):]
        if rest:
            self.list.add_row(km.Row("%d other apps" % len(rest), icon="view-more-symbolic", chevron=False,
                                     value=life.percent(sum(a.get("percent", 0) for a in rest)), on_activate=self.show_all))
        self.list.show_all()

    def show_all(self):
        self.whole = True
        self.fill_apps()


def in_order(levels):
    """[(time, per cent)] without what a clock that was set back has left: moments after the newest one."""
    end = levels[-1][0]
    return [p for p in levels if p[0] <= end]


class Chart(Gtk.DrawingArea):
    """The charge over the last day: an area in the accent under its line."""

    def __init__(self):
        super().__init__()
        self.levels = []
        self.set_size_request(-1, 148)
        self.connect("draw", self._draw)

    def show_levels(self, levels):
        self.levels = levels
        km.set_name(self, "Charge over the last 24 hours, from %d to %d per cent" % (self.levels[0][1], self.levels[-1][1]))
        self.queue_draw()

    def _draw(self, _w, cr):
        from gi.repository import Pango, PangoCairo
        if not self.levels:
            return False
        context = self.get_style_context()
        ink, accent = context.get_color(context.get_state()), colour(context, "kite_accent")
        layout = self.create_pango_layout("100 %")
        layout.set_font_description(Pango.FontDescription("Inter 9"))
        side, line = layout.get_pixel_size()
        left, top = 16, 12
        width, height = self.get_allocated_width() - 32 - side - 6, self.get_allocated_height() - top - line - 12
        end = self.levels[-1][0]
        begin = min(end - 86400, self.levels[0][0])

        def spot(moment, percent):
            return left + width * (moment - begin) / (end - begin), top + height * (1 - percent / 100.0)
        for level in (0, 50, 100):
            _x, y = spot(begin, level)
            cr.set_source_rgba(ink.red, ink.green, ink.blue, 0.12)
            cr.rectangle(left, round(y), width, 1)
            cr.fill()
            cr.set_source_rgba(ink.red, ink.green, ink.blue, 0.72)
            layout.set_text("%d %%" % level, -1)
            cr.move_to(left + width + 6, y - line / 2)
            PangoCairo.show_layout(cr, layout)
        points = [spot(*p) for p in self.levels]
        cr.move_to(points[0][0], top + height)
        for x, y in points:
            cr.line_to(x, y)
        cr.line_to(points[-1][0], top + height)
        cr.close_path()
        cr.set_source_rgba(accent.red, accent.green, accent.blue, 0.16)
        cr.fill()
        cr.set_line_width(2)
        cr.set_line_join(1)
        cr.set_source_rgba(accent.red, accent.green, accent.blue, 1)
        for i, (x, y) in enumerate(points):
            (cr.line_to if i else cr.move_to)(x, y)
        cr.stroke()
        cr.set_source_rgba(ink.red, ink.green, ink.blue, 0.72)
        hour = 6 * 3600
        zone = time.localtime(end).tm_gmtoff
        moment, free = ((int(begin) + zone) // hour + 1) * hour - zone, left
        while moment < end:
            layout.set_text(host.clock(moment), -1)
            x = spot(moment, 0)[0] - layout.get_pixel_size()[0] / 2
            if free <= x and x + layout.get_pixel_size()[0] <= left + width:
                cr.move_to(x, top + height + 6)
                PangoCairo.show_layout(cr, layout)
                free = x + layout.get_pixel_size()[0] + 8           # large words: every second one
            moment += hour
        return False
