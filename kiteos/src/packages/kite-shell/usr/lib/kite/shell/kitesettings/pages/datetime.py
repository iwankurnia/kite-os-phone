"""Settings > Date and time: time zone, automatic time and the 24-hour clock.

timedated (systemd) does the system side over D-Bus; asking it to change
something with `interactive` set lets polkit ask for the password if it
needs one. The 24-hour choice is the GSettings key `clock-format`, which the
shell's clock follows. While the page is on screen it listens to timedated's
property changes and redraws the clock once a minute; hidden, it does neither.

timedated is started on demand (D-Bus activation) and leaves again after
about 30 s of quiet, so the page lets the bus start it (A1-1): it is never
"not running" on an installed system, only "not there" when activation
fails. What it last said is kept while it is away.
"""
import time

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

import kitedate  # noqa: E402
import kiteui  # noqa: E402

from .. import sysinfo, util, widgets  # noqa: E402
from ..page import BasePage  # noqa: E402

BUS = "org.freedesktop.timedate1"
PATH = "/org/freedesktop/timedate1"
SCHEMA = "org.gnome.desktop.interface"


def interface_settings():
    source = Gio.SettingsSchemaSource.get_default()
    if source is None or source.lookup(SCHEMA, True) is None:
        return None
    return Gio.Settings.new(SCHEMA)


def two_digits(spin):
    """9:05, not 9:5."""
    text = "%02d" % spin.get_value_as_int()
    if spin.get_text() != text:
        spin.set_text(text)
    return True


class Page(BasePage):
    id = "datetime"
    title = "Date and time"
    icon = "preferences-system-time-symbolic"
    keywords = ("clock", "time zone", "timezone", "24 hour", "12 hour", "ntp", "automatic", "internet time",
                "date", "region")
    rows = (("now", "Current time"),
            ("auto", "Set the time automatically", "ntp internet network"),
            ("zone", "Time zone", "region city country"),
            ("manual", "Set the date and time", "clock change manually"),
            ("24h", "24-hour clock", "12 hour am pm format"))

    def build(self):
        self.proxy = None
        self.handler = 0
        self.timer = 0
        self.zones = []
        self.settings = interface_settings()

        self.now = widgets.value_label("")
        self.now.set_halign(Gtk.Align.END)
        self.auto_switch = widgets.switch(True, self.on_auto)
        self.zone_button = widgets.shrinkable(kiteui.pill_button("…"))
        self.zone_button.connect("clicked", self.on_zone)
        self.manual_button = kiteui.pill_button("Change…")
        self.manual_button.connect("clicked", self.on_manual)
        self.hours = widgets.switch(False, self.on_24h)

        card = kiteui.Card()
        card.add_row(self.row("now", "", self.now, icon="preferences-system-time-symbolic"))
        self.auto_row = self.row("auto", "Uses the internet to keep the clock right", self.auto_switch)
        card.add_row(self.auto_row)
        card.add_row(self.row("zone", "", self.zone_button))
        self.manual_row = self.row("manual", "Possible when the time is not set automatically",
                                   self.manual_button)
        card.add_row(self.manual_row)
        card.add_row(self.row("24h", "Show 13:00 instead of 1:00 pm", self.hours))
        self.message = widgets.note("")
        self.message.set_no_show_all(True)
        return widgets.column(self.message, card)

    # ------------------------------------------------------------ life cycle --
    def shown(self):
        # the 24-hour switch first, so the first time drawn is in the right form (A1-13, A4-14)
        if self.settings is not None:
            self.hours.set_quietly(self.settings.get_string("clock-format") == "24h")
        else:
            self.hours.set_sensitive(False)
        self.tick()
        self.timer = GLib.timeout_add_seconds(60 - int(time.time()) % 60, self.on_minute)
        self.later(sysinfo.timezones, self.on_zones, extra=True)
        self.known = getattr(self, "known", {})
        # No DO_NOT_AUTO_START: the bus starts timedated for us (A1-1).
        Gio.DBusProxy.new_for_bus(Gio.BusType.SYSTEM, Gio.DBusProxyFlags.NONE, None, BUS, PATH,
                                  BUS, None, self.on_proxy)

    def hidden(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        if self.proxy is not None and self.handler:
            self.proxy.disconnect(self.handler)
        self.proxy, self.handler = None, 0

    def on_minute(self):
        """Wakes on the minute, so the time shown is never stale."""
        self.tick()
        self.timer = GLib.timeout_add_seconds(60, self.on_minute)
        return False

    def tick(self):
        fmt = "%H:%M" if self.hours.get_active() else "%-I:%M %p"
        now = time.localtime()
        self.now.set_text("%s, %s, %s" % (kitedate.weekday(now), kitedate.date(now), time.strftime(fmt, now)))

    def on_zones(self, zones):
        self.zones = zones
        self.show_state()

    def on_proxy(self, _source, result):
        try:
            proxy = Gio.DBusProxy.new_for_bus_finish(result)
        except GLib.Error:
            proxy = None
        if not self.on_screen or self.proxy is not None:
            return
        if proxy is None or (not proxy.get_name_owner() and not proxy.get_cached_property_names()):
            self.say("This computer has no time service (systemd-timedated), so the time zone and the "
                     "automatic time cannot be changed here.")
            for control in (self.auto_switch, self.zone_button, self.manual_button):
                control.set_sensitive(False)
            self.auto_switch.set_quietly(False)         # nobody can say that it is on
            widgets.button_words(self.zone_button, sysinfo.zone_label(sysinfo.local_timezone()) or "Not known")
            return
        self.say("")
        self.proxy = proxy
        self.handler = proxy.connect("g-properties-changed", lambda *_: self.show_state())
        self.show_state()

    # ----------------------------------------------------------------- showing --
    def prop(self, name, default=None):
        """A timedated property; the last value it gave while it is away
        (it exits when idle and the bus starts it again on the next call)."""
        if self.proxy is None:
            return default
        value = self.proxy.get_cached_property(name)
        if value is not None:
            self.known[name] = value.unpack()
        return self.known.get(name, default)

    def show_state(self):
        if self.proxy is None:
            return
        zone = self.prop("Timezone", "") or sysinfo.local_timezone()
        can_ntp = bool(self.prop("CanNTP", True))
        ntp = bool(self.prop("NTP", False))
        widgets.button_words(self.zone_button, sysinfo.zone_label(zone) if zone else "Choose…")
        self.auto_switch.set_quietly(ntp)
        self.auto_switch.set_sensitive(can_ntp)
        self.auto_row.set_subtitle("Uses the internet to keep the clock right" if can_ntp else
                                   "No time service is installed on this computer")
        self.manual_button.set_sensitive(not ntp)
        self.tick()

    def say(self, text):
        self.message.set_text(text)
        self.message.set_visible(bool(text))

    # ----------------------------------------------------------------- changes --
    def call(self, method, args, what):
        if self.proxy is None:
            return

        def done(proxy, result):
            try:
                proxy.call_finish(result)
            except GLib.Error as e:
                if self.on_screen:
                    self.say("%s could not be changed: %s." % (what, util.bus_error(e)))
            self.show_state()

        self.proxy.call(method, args, Gio.DBusCallFlags.ALLOW_INTERACTIVE_AUTHORIZATION, 60000, None, done)

    def on_auto(self, on):
        self.call("SetNTP", GLib.Variant("(bb)", (bool(on), True)), "Automatic time")

    def on_zone(self, _button):
        if not self.zones:
            return
        current = self.prop("Timezone", "") or sysinfo.local_timezone()
        choices = [(z, "%s  ·  %s" % (sysinfo.zone_label(z), z)) for z in self.zones]
        picked = widgets.choose_from_list(self.window, "Time zone", choices, current,
                                          placeholder="Search for a city or country")
        if picked and picked != current:
            self.call("SetTimezone", GLib.Variant("(sb)", (picked, True)), "The time zone")

    def on_manual(self, _button):
        dialog = Gtk.Dialog(title="Set the date and time", transient_for=self.window, modal=True, use_header_bar=True)
        kiteui.add_class(dialog, "kite-window")
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        kiteui.add_class(dialog.add_button("Set", Gtk.ResponseType.OK), "suggested-action")
        box = dialog.get_content_area()
        box.set_spacing(12)
        box.set_border_width(16)
        calendar = Gtk.Calendar()
        box.pack_start(calendar, False, False, 0)
        row = Gtk.Box(spacing=6)
        now = time.localtime()
        hour = Gtk.SpinButton.new_with_range(0, 23, 1)
        minute = Gtk.SpinButton.new_with_range(0, 59, 1)
        for spin, value, name in ((hour, now.tm_hour, "Hour"), (minute, now.tm_min, "Minute")):
            spin.connect("output", two_digits)
            spin.set_value(value)
            spin.set_wrap(True)
            spin.set_numeric(True)
            widgets.speak(spin, name)
            kiteui.add_class(spin, "kite-field")
        row.pack_start(kiteui.label("Time"), False, False, 0)
        row.pack_start(hour, False, False, 0)
        row.pack_start(kiteui.label(":"), False, False, 0)
        row.pack_start(minute, False, False, 0)
        box.pack_start(row, False, False, 0)
        dialog.show_all()
        answer = dialog.run()
        year, month, day = calendar.get_date()
        wanted = (year, month + 1, day, int(hour.get_value()), int(minute.get_value()))
        dialog.destroy()
        if answer == Gtk.ResponseType.OK:
            seconds = time.mktime(wanted + (0, 0, 0, -1))
            self.call("SetTime", GLib.Variant("(xbb)", (int(seconds * 1_000_000), False, True)), "The time")

    def on_24h(self, on):
        if self.settings is not None:
            self.settings.set_string("clock-format", "24h" if on else "12h")
        self.tick()
