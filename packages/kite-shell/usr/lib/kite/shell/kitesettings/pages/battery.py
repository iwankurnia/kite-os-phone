"""Settings > Battery: the power mode (what kite-power-settings did in the
X11 desktop), the charge limit where the laptop offers one, what sleep
costs; when the screen dims, switches off and locks and when the computer
goes to sleep, each on battery and plugged in (as xfce4-power-manager did);
and what the power button and the lid do; and how worn each battery is
(battery health: batteryhealth.py).

Where the choices go:
  ~/.config/kite/idle.conf     SLEEP_ON_BATTERY, SLEEP_PLUGGED_IN, DIM_ON_BATTERY,
                               LOCK_AFTER, SCREEN_OFF_ON_BATTERY,
                               SCREEN_OFF_PLUGGED_IN (kite-powerd follows a
                               change at once and gives the compositor the
                               screen-off time for the power source in
                               force: [idle] dpms_timeout)
  ~/.config/kite/buttons.conf  POWER_BUTTON, POWER_TWICE, POWER_HOLD, LID_CLOSE (the
                               shell, kiteshell/power.py); "When I press it
                               twice" and "When I hold it" are shown once the
                               shell has seen the button can do them
                               (POWER_TWICE_SEEN, POWER_HOLD_SEEN)
  ~/.config/kite/shell.ini     kite-shell battery_percentage (true: the charge beside
                               the battery's icon; the shell follows it at once)

Everything about power goes through kite-power (kite-system); see power.py.
While the page is on screen it watches /run/kite/power (a file monitor) and
UPower's battery (D-Bus signals). Rows that only make sense with a battery
are hidden on a computer without one, and so is Battery health. Battery
health is read when the page opens and again only when UPower adds or
removes a device or says one of the health values of a battery changed
(not on every change of its charge level); there is no timer.

"Keeping the computer awake" lists the apps that hold it awake now (video,
a download; kite-powerd's Holders property, followed by its
PropertiesChanged while the page is on screen), and is hidden when none does.
"""
import os

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402

from .. import batteryhealth, power, sysinfo, util, widgets  # noqa: E402
from ..page import BasePage  # noqa: E402

UPOWER = "org.freedesktop.UPower"
POWERD = "org.kiteos.Power1"
DISPLAY_DEVICE = "/org/freedesktop/UPower/devices/DisplayDevice"
STATES = {1: "charging", 2: "on battery", 4: "fully charged", 5: "waiting to charge", 6: "on battery"}


def duration(seconds):
    hours, minutes = int(seconds) // 3600, (int(seconds) % 3600) // 60
    if hours and minutes:
        return "%d h %d min" % (hours, minutes)
    return "%d h" % hours if hours else "%d min" % minutes


def battery_words(props):
    """UPower's DisplayDevice properties as a line: "87 %, charging, 40 min
    until full". "" when there is no battery."""
    if not props.get("IsPresent"):
        return ""
    parts = ["%d %%" % round(props.get("Percentage", 0))]
    state = props.get("State", 0)
    if state in STATES:
        parts.append(STATES[state])
    if state == 1 and props.get("TimeToFull"):
        parts.append("%s until full" % duration(props["TimeToFull"]))
    elif state in (2, 6) and props.get("TimeToEmpty"):
        parts.append("about %s left" % duration(props["TimeToEmpty"]))
    return ", ".join(parts)


def system_answers():
    """(on battery now, lid present, logind's CanHibernate), asked on the
    system bus; (False, False, None) without the services."""
    on_battery, lid, can_hibernate = False, False, None
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
    except GLib.Error:
        return on_battery, lid, can_hibernate
    for name, target in (("OnBattery", "battery"), ("LidIsPresent", "lid")):
        try:
            value = bus.call_sync(UPOWER, "/org/freedesktop/UPower", "org.freedesktop.DBus.Properties", "Get",
                                  GLib.Variant("(ss)", (UPOWER, name)), GLib.VariantType("(v)"),
                                  Gio.DBusCallFlags.NO_AUTO_START, 2000, None).unpack()[0]
        except GLib.Error:
            continue
        if target == "battery":
            on_battery = bool(value)
        else:
            lid = bool(value)
    try:
        can_hibernate = bus.call_sync("org.freedesktop.login1", "/org/freedesktop/login1",
                                      "org.freedesktop.login1.Manager", "CanHibernate", None,
                                      GLib.VariantType("(s)"), Gio.DBusCallFlags.NONE, 2000, None).unpack()[0]
    except GLib.Error:
        pass
    return on_battery, lid, can_hibernate


def gather():
    """The slow parts, read off the main loop."""
    battery = sysinfo.has_battery()
    offered = power.offered()
    limit = power.charge_limit() if offered and battery else (False, False)
    on_battery, lid, can_hibernate = system_answers()
    return {"battery": battery, "offered": offered, "limit": limit,
            "sleep": power.sleep_cost() if offered and battery else "",
            "wake": power.wake_devices() if offered else [],
            "lock": util.lock_after(), "screen": power.screen_off(), "idle": power.idle_settings(),
            "buttons": power.buttons(), "on_battery": on_battery, "lid": lid,
            "percentage": util.wf_bool("kite-shell", "battery_percentage") if battery else False,
            "can_hibernate": can_hibernate, "health": batteryhealth.read() if battery else []}


# (the lid and the power button always may, so they have no switch)
WAKE_WORDS = {"keyboard": "Any key", "mouse": "A click or a movement", "network": "Another computer on the network may wake this one",
              "bluetooth": "Bluetooth keyboards and mice"}


def desktop_name(app_id):
    """The name in APP_ID's .desktop entry, or None."""
    try:
        info = Gio.DesktopAppInfo.new(app_id if app_id.endswith(".desktop") else app_id + ".desktop")
    except (TypeError, GLib.Error):
        return None
    return info.get_name() if info is not None else None


class Page(BasePage):
    id = "battery"
    title = "Battery"
    icon = "battery-symbolic"
    keywords = ("power", "battery saver", "performance", "balanced", "charge", "charging", "sleep", "suspend",
                "screen off", "screensaver", "lock", "idle", "energy", "mode", "health", "battery health", "cycle", "capacity")
    rows = (("mode", "Power mode", "battery saver balanced best performance"),
            ("level", "Battery", "charge level percent time left"),
            ("percentage", "Show battery percentage", "battery percent per cent number charge taskbar status bar icon"),
            ("charge-limit", "Stop charging at about 80 %", "battery health limit wear"),
            ("sleep-cost", "Asleep with the lid closed", "sleep suspend cost drain"),
            ("health", "Battery health", "condition wear worn capacity design full charge cycle cycles count "
             "model maker technology"),
            ("screen-off", "Switch the screen off after", "idle blank display monitor"),
            ("sleep-after", "Put the computer to sleep after", "idle suspend hibernate sleep when idle"),
            ("dim", "Dim the screen on battery", "idle dim brightness darker"),
            ("lock-after", "Lock the screen after", "idle lock password"),
            ("power-button", "When I press the power button", "power key button shut down sleep ask lock"),
            ("power-twice", "When I press it twice", "power key button double press twice lock"),
            ("power-hold", "When I hold it", "power key button long press hold lock"),
            ("lid", "When I close the lid", "lid close laptop sleep hibernate"),
            ("wake", "What may wake the computer", "wake up sleep keyboard mouse usb network bluetooth receiver"),
            ("what", "What the power modes do", "explain battery saver balanced"))

    def __init__(self, window=None):
        super().__init__(window)
        # A computer without a battery calls this page Power, as Windows
        # does (A4-39); its id stays "battery" (the contract).
        try:
            if not sysinfo.has_battery():
                self.title = "Power"
                self.icon = "system-shutdown-symbolic"
        except Exception:
            pass

    def build(self):
        self.file_monitor = None
        self.upower = None
        self.upower_handler = 0
        self.switching = False

        # power mode
        self.mode_title = kiteui.label("", "kite-mode-title", wrap=True)
        self.mode_line = kiteui.label("", "kite-muted", wrap=True)
        self.mode_line.set_no_show_all(True)        # no empty line under a mode that needs no words
        self.mode_pill = kiteui.pill_group(power.STOPS, self.on_mode, active=power.stop(power.mode()))
        self.mode_pill.set_halign(Gtk.Align.START)
        # a drop-down of the same modes in a narrow window
        self.mode_pill = kiteui.choice_or_list(self.mode_pill, power.STOPS)
        self.mode_pill.set_margin_top(8)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.pack_start(self.mode_title, False, False, 0)
        box.pack_start(self.mode_line, False, False, 0)
        box.pack_start(self.mode_pill, False, False, 0)
        self.mode_card = self.anchor("mode", kiteui.card_box(box, padding=16))
        self.mode_section = widgets.section("Power mode", self.mode_card)

        # battery
        self.level = self.row("level", "", icon="battery-symbolic")
        self.percentage_switch = widgets.switch(False, self.on_percentage)
        self.percentage_row = self.row("percentage", "Beside the battery icon at the end of the taskbar",
                                       self.percentage_switch)
        self.limit_switch = widgets.switch(False, self.on_limit)
        self.limit_row = self.row("charge-limit", "The battery wears out more slowly. Switch it off before "
                                  "a day away from the charger.", self.limit_switch)
        self.sleep_row = self.row("sleep-cost", "")
        self.battery_card = kiteui.Card()
        for row in (self.level, self.percentage_row, self.limit_row, self.sleep_row):
            self.battery_card.add_row(row)
        self.battery_section = widgets.section("Battery", self.battery_card)
        widgets.show(self.battery_section, False)

        # battery health: a card for each battery, made when it has been read
        self.health_proxies = {}            # UPower device path -> (proxy, handler), or None while made
        self.upower_manager = None
        self.manager_handler = 0
        self.health_box = self.anchor("health", Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12))
        self.health_section = widgets.section("Battery health", self.health_box)
        widgets.show(self.health_section, False)

        # idle times: on battery and plugged in, as Windows 11's "Screen and sleep"
        self.idle = dict(power.idle_settings())
        self.on_battery = False
        screen_items = [(str(v), label) for v, label in power.SCREEN_OFF_CHOICES]
        sleep_items = [(str(v), label) for v, label in power.SLEEP_CHOICES]
        self.screen_battery = widgets.dropdown(screen_items, None, lambda v: self.on_screen_off("battery", v))
        self.screen_plugged = widgets.dropdown(screen_items, None, lambda v: self.on_screen_off("plugged", v))
        self.screen_only = widgets.dropdown(screen_items, None, lambda v: self.on_screen_off("both", v))
        self.sleep_battery = widgets.dropdown(sleep_items, None,
                                              lambda v: self.on_idle_value("SLEEP_ON_BATTERY", v))
        self.sleep_plugged = widgets.dropdown(sleep_items, None,
                                              lambda v: self.on_idle_value("SLEEP_PLUGGED_IN", v))
        self.dim_switch = widgets.switch(False, self.on_dim)
        self.lock_after = widgets.dropdown([(str(v), label) for v, label in power.LOCK_CHOICES], None,
                                           self.on_lock_after)
        idle = kiteui.Card()
        self.screen_battery_row = idle.add_row(self.row(
            "screen-off", "When nothing is typed or moved", self.screen_battery,
            icon="battery-good-symbolic", title="Screen off on battery"))
        self.screen_plugged_row = idle.add_row(kiteui.Row(
            "Screen off when plugged in", None, icon="battery-full-charging-symbolic",
            control=self.screen_plugged))
        self.screen_only_row = idle.add_row(kiteui.Row(
            "Switch the screen off after", "When nothing is typed or moved", icon="video-display-symbolic",
            control=self.screen_only))
        self.sleep_battery_row = idle.add_row(self.row(
            "sleep-after", "Hibernates where that is set up; playing media keeps it awake", self.sleep_battery,
            icon="battery-good-symbolic", title="Sleep on battery"))
        self.sleep_plugged_row = idle.add_row(kiteui.Row(
            "Sleep when plugged in", None, icon="battery-full-charging-symbolic",
            control=self.sleep_plugged))
        self.sleep_only_row = idle.add_row(kiteui.Row(
            "Put the computer to sleep after", "Playing video or music keeps it awake",
            icon="weather-clear-night-symbolic", control=self.sleep_plugged_only()))
        self.dim_row = idle.add_row(self.row(
            "dim", "Two minutes without input lowers the brightness to 30 %; a touch brings it back",
            self.dim_switch, icon="display-brightness-symbolic"))
        idle.add_row(self.row("lock-after", "Your password is asked for to come back", self.lock_after,
                              icon="system-lock-screen-symbolic"))
        idle_section = widgets.section("Screen and sleep", idle)
        for row in (self.screen_only_row, self.sleep_only_row):
            widgets.show(row, False)

        # what keeps it awake now (kite-powerd's holders): read-only, hidden when empty
        self.powerd = None
        self.powerd_handler = 0
        self.awake_card = kiteui.Card()
        self.awake_section = widgets.section("Keeping the computer awake", self.awake_card)
        widgets.show(self.awake_section, False)

        # the power button and the lid
        self.button_drop = widgets.dropdown(list(power.POWER_BUTTON_CHOICES), "ask",
                                            lambda v: self.on_button("POWER_BUTTON", v))
        self.lid_drop = widgets.dropdown(list(power.LID_CHOICES), "sleep",
                                         lambda v: self.on_button("LID_CLOSE", v))
        self.twice_drop = widgets.dropdown(list(power.POWER_BUTTON_CHOICES), "nothing",
                                           lambda v: self.on_button("POWER_TWICE", v))
        self.hold_drop = widgets.dropdown(list(power.POWER_BUTTON_CHOICES), "nothing",
                                          lambda v: self.on_button("POWER_HOLD", v))
        self.buttons_card = kiteui.Card()
        self.buttons_card.add_row(self.row("power-button", "“Ask me” shows Sleep, Shut down and Restart",
                                           self.button_drop, icon="system-shutdown-symbolic"))
        self.twice_row = self.buttons_card.add_row(self.row(
            "power-twice", "Two presses within half a second; one press then waits that long",
            self.twice_drop, icon="system-shutdown-symbolic"))
        widgets.show(self.twice_row, False)
        self.hold_row = self.buttons_card.add_row(self.row(
            "power-hold", "Held for 1.5 seconds", self.hold_drop, icon="system-shutdown-symbolic"))
        widgets.show(self.hold_row, False)
        self.lid_row = self.buttons_card.add_row(self.row(
            "lid", "With a second screen in use, only the built-in screen turns off",
            self.lid_drop, icon="computer-symbolic"))
        widgets.show(self.lid_row, False)
        buttons_section = widgets.section("Power button and lid", self.buttons_card)

        # what may wake it, besides the lid and the power button
        self.wake_card = kiteui.Card()
        self.wake_section = self.anchor("wake", widgets.section(
            "What may wake the computer", self.wake_card,
            widgets.note("Opening the lid and pressing the power button always wake it.")))
        widgets.show(self.wake_section, False)

        # what the modes do, folded away
        self.what = Gtk.Revealer()
        self.what.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
        self.what.set_transition_duration(150)
        lines = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        lines.pack_start(kiteui.label("Battery saver", "kite-row-title"), False, False, 0)
        for line in power.saving_lines():
            lines.pack_start(kiteui.label("•  " + line, wrap=True), False, False, 0)
        head = kiteui.label("Balanced", "kite-row-title")
        head.set_margin_top(6)
        lines.pack_start(head, False, False, 0)
        lines.pack_start(kiteui.label(power.BALANCED_DOES, wrap=True), False, False, 0)
        holder = kiteui.card_box(lines, padding=16)
        holder.set_margin_top(8)
        self.what.add(holder)
        self.what_arrow = kiteui.icon_image("pan-down-symbolic")
        what_card = kiteui.Card()
        what_card.add_row(self.row("what", "Battery saver and Balanced, spelt out", self.what_arrow,
                                   on_activate=self.toggle_what))
        self.what_section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.what_section.pack_start(what_card, False, False, 0)
        self.what_section.pack_start(self.what, False, False, 0)
        return widgets.column(self.mode_section, self.battery_section, self.health_section, idle_section,
                              self.awake_section, buttons_section, self.wake_section,
                              self.what_section)

    def sleep_plugged_only(self):
        """The single sleep row of a computer without a battery acts on the
        plugged-in time (a desktop is always plugged in)."""
        self.sleep_only = widgets.dropdown([(str(v), label) for v, label in power.SLEEP_CHOICES], None,
                                           lambda v: self.on_idle_value("SLEEP_PLUGGED_IN", v))
        return self.sleep_only

    # ------------------------------------------------------------ life cycle --
    def shown(self):
        self.show_mode()
        self.later(gather, self.fill)
        folder = os.path.dirname(power.state_file())
        if os.path.isdir(folder):
            try:
                self.file_monitor = Gio.File.new_for_path(folder).monitor_directory(Gio.FileMonitorFlags.NONE, None)
                self.file_monitor.connect("changed", lambda *_: self.show_mode())
            except GLib.Error:
                self.file_monitor = None
        Gio.DBusProxy.new_for_bus(Gio.BusType.SYSTEM, Gio.DBusProxyFlags.DO_NOT_AUTO_START, None, UPOWER,
                                  DISPLAY_DEVICE, "org.freedesktop.UPower.Device", None, self.on_upower)
        Gio.DBusProxy.new_for_bus(Gio.BusType.SYSTEM, Gio.DBusProxyFlags.DO_NOT_AUTO_START, None, UPOWER,
                                  batteryhealth.UPOWER_PATH, batteryhealth.UPOWER, None, self.on_upower_manager)
        Gio.DBusProxy.new_for_bus(Gio.BusType.SESSION, Gio.DBusProxyFlags.DO_NOT_AUTO_START, None, POWERD,
                                  "/org/kiteos/Power1", POWERD, None, self.on_powerd)

    def reread(self):
        self.later(gather, self.fill)

    def hidden(self):
        if self.file_monitor is not None:
            self.file_monitor.cancel()
            self.file_monitor = None
        if self.upower is not None and self.upower_handler:
            self.upower.disconnect(self.upower_handler)
        self.upower = None
        self.upower_handler = 0
        if self.upower_manager is not None and self.manager_handler:
            self.upower_manager.disconnect(self.manager_handler)
        self.upower_manager = None
        self.manager_handler = 0
        for path in list(self.health_proxies):
            self.unwatch_battery(path)
        if self.powerd is not None and self.powerd_handler:
            self.powerd.disconnect(self.powerd_handler)
            self.powerd.disconnect(self.powerd_owner)
        self.powerd = None
        self.powerd_handler = 0

    def on_powerd(self, _source, result):
        try:
            proxy = Gio.DBusProxy.new_for_bus_finish(result)
        except GLib.Error:
            return
        if not self.on_screen or self.powerd is not None:       # (asked twice: left and come back)
            return
        self.powerd = proxy
        self.powerd_handler = proxy.connect("g-properties-changed", lambda *_: self.show_holders())
        self.powerd_owner = proxy.connect("notify::g-name-owner", lambda *_: self.show_holders())
        self.show_holders()

    def show_holders(self):
        """The apps keeping the computer awake now, or the card hidden."""
        value = self.powerd.get_cached_property("Holders") if self.powerd and self.powerd.get_name_owner() else None
        rows = power.awake_rows(value.unpack() if value is not None else [], desktop_name)
        widgets.sync_rows(self.awake_card, [
            ((place, title), subtitle, lambda t=title, s=subtitle: kiteui.Row(t, s, icon="display-brightness-symbolic"))
            for place, (title, subtitle) in enumerate(rows)])
        widgets.show(self.awake_section, bool(rows))

    def on_upower(self, _source, result):
        try:
            proxy = Gio.DBusProxy.new_for_bus_finish(result)
        except GLib.Error:
            return
        if not self.on_screen or not proxy.get_name_owner() or self.upower is not None:
            return
        self.upower = proxy
        self.upower_handler = proxy.connect("g-properties-changed", lambda *_: self.show_level())
        self.show_level()

    def on_upower_manager(self, _source, result):
        """UPower itself: a battery put in or taken out (a second bay)."""
        try:
            proxy = Gio.DBusProxy.new_for_bus_finish(result)
        except GLib.Error:
            return
        if not self.on_screen or not proxy.get_name_owner() or self.upower_manager is not None:
            return
        self.upower_manager = proxy
        self.manager_handler = proxy.connect("g-signal", self.on_upower_signal)

    def on_upower_signal(self, _proxy, _sender, signal, _params):
        if signal in ("DeviceAdded", "DeviceRemoved"):
            self.read_health()

    def read_health(self):
        self.later(lambda: batteryhealth.read() if sysinfo.has_battery() else [], self.show_health, extra=True)

    def watch_batteries(self, batteries):
        """Listen to each battery's own UPower device while the page is on
        screen, and to no other."""
        paths = {b["path"] for b in batteries if b.get("path")}
        for path in list(self.health_proxies):
            if path not in paths:
                self.unwatch_battery(path)
        for path in sorted(paths):
            if path not in self.health_proxies:
                self.health_proxies[path] = None
                Gio.DBusProxy.new_for_bus(Gio.BusType.SYSTEM, Gio.DBusProxyFlags.DO_NOT_AUTO_START, None, UPOWER,
                                          path, batteryhealth.DEVICE, None, self.on_battery_proxy, path)

    def on_battery_proxy(self, _source, result, path):
        try:
            proxy = Gio.DBusProxy.new_for_bus_finish(result)
        except GLib.Error:
            self.health_proxies.pop(path, None)
            return
        if not self.on_screen or path not in self.health_proxies or self.health_proxies[path] is not None:
            return
        self.health_proxies[path] = (proxy, proxy.connect("g-properties-changed", self.on_battery_changed))

    def unwatch_battery(self, path):
        held = self.health_proxies.pop(path, None)
        if held is not None:
            held[0].disconnect(held[1])

    def on_battery_changed(self, _proxy, changed, invalidated):
        # The charge level changes every half minute: only a change in what
        # health is made of reads it again.
        keys = set(changed.unpack()) | set(invalidated or ())
        if keys & batteryhealth.HEALTH_KEYS:
            self.read_health()

    # ----------------------------------------------------------------- showing --
    def show_mode(self):
        title, line = power.describe()
        self.mode_title.set_text(title)
        self.mode_line.set_text(line)
        self.mode_line.set_visible(bool(line))
        if not self.switching:
            self.mode_pill.set_active_id(power.stop(power.mode()))

    def show_level(self):
        if self.upower is None:
            return
        props = {}
        for name in ("IsPresent", "Percentage", "State", "TimeToFull", "TimeToEmpty", "IconName"):
            value = self.upower.get_cached_property(name)
            if value is not None:
                props[name] = value.unpack()
        words = battery_words(props)
        if words:
            self.level.set_subtitle(words[0].upper() + words[1:])
            widgets.show(self.level)

    def show_health(self, batteries):
        """A card for each battery: its health, its full charge against new,
        its charge cycles and what it is. Hidden without a battery."""
        for child in self.health_box.get_children():
            self.health_box.remove(child)
        self.watch_batteries(batteries)
        many = len(batteries) > 1
        for number, battery in enumerate(batteries, 1):
            words = batteryhealth.describe(battery)
            card = kiteui.Card()
            title = "Battery %d health" % number if many else "Health"
            if words["health"]:
                card.add_row(kiteui.Row(title, words["health"][1], control=self.health_value(words["percent"])))
            else:
                card.add_row(kiteui.Row(title, "This battery does not say how much charge it held when new",
                                        control=widgets.value_label("Not known")))
            if words["capacity"]:
                card.add_row(kiteui.Row("Full charge", words["capacity"][1],
                                        control=widgets.value_label(words["capacity"][0])))
            if words["cycles"]:
                card.add_row(kiteui.Row("Charge cycles",
                                        "A full battery’s worth of charge used, in one go or in parts",
                                        control=widgets.value_label(words["cycles"])))
            if words["maker"]:
                row_title, value, subtitle = words["maker"]
                card.add_row(kiteui.Row(row_title, subtitle or None, control=widgets.value_label(value)))
            self.health_box.pack_start(card, False, False, 0)
        widgets.show(self.health_section, bool(batteries))

    @staticmethod
    def health_value(percent):
        """"87 %" with its verdict as a tag: Good in the accent colour, Worn
        in the warning colour."""
        box = Gtk.Box(spacing=8)
        box.set_valign(Gtk.Align.CENTER)
        box.pack_start(widgets.value_label("%d %%" % percent), False, False, 0)
        word = batteryhealth.verdict(percent)
        tag = kiteui.label(word, "kite-chip", {"Good": "accent", "Worn": "warning"}.get(word))
        tag.set_valign(Gtk.Align.CENTER)
        box.pack_start(tag, False, False, 0)
        return box

    def fill(self, info):
        widgets.show(self.mode_section, info["offered"])
        self.show_health(info["health"])
        offered, on = info["limit"]
        widgets.show(self.battery_section, info["battery"])
        if info["battery"]:
            if self.upower is None:
                widgets.show(self.level, False)
            widgets.show(self.limit_row, offered)
            self.limit_switch.set_quietly(on)
            self.percentage_switch.set_quietly(info["percentage"])
            widgets.show(self.sleep_row, bool(info["sleep"]))
            self.sleep_row.set_subtitle(info["sleep"])
            self.show_level()
            if not (offered or info["sleep"] or self.upower is not None):
                widgets.show(self.battery_section, False)
        self.fill_idle(info)
        self.show_wake(info["wake"])
        self.lock_after.set_quietly(str(power.nearest(power.LOCK_CHOICES, info["lock"])))
        self.fill_buttons(info)

    def fill_idle(self, info):
        self.idle = dict(info["idle"])
        self.on_battery = info["on_battery"]
        battery = info["battery"]
        screen = info["screen"]
        # Without own times both follow the compositor's one time (KiteOS's
        # default, or a choice made before there were two).
        on_battery = self.idle["SCREEN_OFF_ON_BATTERY"]
        plugged = self.idle["SCREEN_OFF_PLUGGED_IN"]
        on_battery = screen if on_battery is None else (on_battery or -1)
        plugged = screen if plugged is None else (plugged or -1)
        self.screen_battery.set_quietly(str(power.nearest(power.SCREEN_OFF_CHOICES, on_battery)))
        self.screen_plugged.set_quietly(str(power.nearest(power.SCREEN_OFF_CHOICES, plugged)))
        self.screen_only.set_quietly(str(power.nearest(power.SCREEN_OFF_CHOICES, screen)))
        for drop, key in ((self.sleep_battery, "SLEEP_ON_BATTERY"), (self.sleep_plugged, "SLEEP_PLUGGED_IN"),
                          (self.sleep_only, "SLEEP_PLUGGED_IN")):
            drop.set_quietly(str(power.nearest(power.SLEEP_CHOICES, self.idle[key])))
        self.dim_switch.set_quietly(bool(self.idle["DIM_ON_BATTERY"]))
        for row in (self.screen_battery_row, self.screen_plugged_row, self.sleep_battery_row,
                    self.sleep_plugged_row, self.dim_row):
            widgets.show(row, battery)
        for row in (self.screen_only_row, self.sleep_only_row):
            widgets.show(row, not battery)

    def fill_buttons(self, info):
        chosen = info["buttons"]
        can = info["can_hibernate"]
        for drop, key in ((self.button_drop, "POWER_BUTTON"), (self.twice_drop, "POWER_TWICE"),
                          (self.hold_drop, "POWER_HOLD")):
            drop.set_items(power.choices_offered(power.POWER_BUTTON_CHOICES, can), chosen[key])
            if drop.get_active_id() is None:                    # hibernate chosen, no longer offered
                drop.set_quietly(power.BUTTON_DEFAULTS[key])
        self.lid_drop.set_items(power.choices_offered(power.LID_CHOICES, can), chosen["LID_CLOSE"])
        if self.lid_drop.get_active_id() is None:
            self.lid_drop.set_quietly("sleep")
        widgets.show(self.lid_row, info["lid"])
        widgets.show(self.twice_row, chosen["POWER_TWICE_SEEN"])
        widgets.show(self.hold_row, chosen["POWER_HOLD_SEEN"])

    def toggle_what(self):
        opening = not self.what.get_reveal_child()
        self.what.set_reveal_child(opening)
        self.what_arrow.set_from_icon_name("pan-up-symbolic" if opening else "pan-down-symbolic",
                                           Gtk.IconSize.BUTTON)

    # ----------------------------------------------------------------- changes --
    def on_mode(self, stop_name):
        if stop_name == power.stop(power.mode()):
            return
        self.switching = True

        def done(_ok):
            self.switching = False
            self.show_mode()                    # the control goes where the mode really is

        kiteui.run_async(lambda: power.choose(stop_name), done, lambda e: done(False))

    def on_limit(self, on):
        self.limit_switch.set_sensitive(False)

        def done(now):
            self.limit_switch.set_sensitive(True)
            self.limit_switch.set_quietly(bool(now))

        kiteui.run_async(lambda: power.set_charge_limit(on), done, lambda e: done(not on))

    def show_wake(self, devices):
        """A switch for each device that can wake the computer; the lid and the power button always may."""
        icons = {"keyboard": "input-keyboard-symbolic", "mouse": "input-mouse-symbolic",
                 "network": "network-wired-symbolic", "bluetooth": "bluetooth-active-symbolic"}

        def make(d):
            control = widgets.switch(d["on"], lambda on: self.on_wake(control, d["key"], on))
            control.get_accessible().set_name("%s may wake the computer" % d["name"])
            return kiteui.Row(d["name"], WAKE_WORDS.get(d["kind"]), icon=icons.get(d["kind"], "usb-symbolic"),
                              control=control)

        widgets.sync_rows(self.wake_card, [(d["key"], (d["name"], d["on"]), lambda d=d: make(d)) for d in devices])
        widgets.show(self.wake_section, bool(devices))

    def on_wake(self, control, key, on):
        control.set_sensitive(False)

        def done(devices):
            if self.on_screen:
                control.set_sensitive(True)
                control.set_quietly(next((d["on"] for d in devices if d["key"] == key), not on))
                self.show_wake(devices)

        def failed(error):
            control.set_sensitive(True)
            control.set_quietly(not on)
            if self.on_screen:
                self.reread()
                kiteui.message(self.window, "The choice could not be saved", str(error), error=True)

        kiteui.run_async(lambda: power.set_wake(key, on), done, failed)

    def on_screen_off(self, which, value):
        """A screen-off time: kept per power source; the compositor gets the
        one for the source in force now."""
        seconds = int(value)
        if which == "both":
            self.save(lambda: power.set_screen_off_times(seconds, seconds, self.on_battery))
            return
        battery_time = seconds if which == "battery" else int(self.screen_battery.get_active_id() or -1)
        plugged_time = seconds if which == "plugged" else int(self.screen_plugged.get_active_id() or -1)
        on_battery = self.on_battery
        self.save(lambda: power.set_screen_off_times(battery_time, plugged_time, on_battery))

    def on_idle_value(self, key, value):
        self.idle[key] = int(value)
        self.save(lambda: power.set_idle(**{key: int(value)}))

    def on_percentage(self, on):
        self.save(lambda: util.wf_set("kite-shell", "battery_percentage", "true" if on else "false"))

    def on_dim(self, on):
        seconds = power.DIM_AFTER if on else 0
        self.idle["DIM_ON_BATTERY"] = seconds
        self.save(lambda: power.set_idle(DIM_ON_BATTERY=seconds))

    def on_button(self, key, value):
        self.save(lambda: power.set_button(key, value))

    def on_lock_after(self, value):
        def work():
            util.set_lock_after(int(value))
            util.restart_idle()
        self.save(work)
