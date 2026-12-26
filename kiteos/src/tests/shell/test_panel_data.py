"""The shell panel's data code (work package A): pins and app matching,
clock and notification times, quick-settings texts, tray item parsing,
wallpaper fitting, pop-up placing, the taskbar's alignment. No screen."""
import datetime
import json
import os
import sys
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell")
sys.path.insert(0, os.path.abspath(SHELL))

from kiteshell import clock, quick, taskbar, tray, wallpaper  # noqa: E402


# ---------------------------------------------------------------- taskbar --
def test_pins_round_trip(tmp_path):
    path = str(tmp_path / "kite" / "taskbar.json")
    assert taskbar.load_pins(path) is None                 # never changed: KiteOS's own
    taskbar.save_pins(["thunar.desktop", "kite-settings.desktop"], path)
    assert taskbar.load_pins(path) == ["thunar.desktop", "kite-settings.desktop"]
    assert not [n for n in os.listdir(os.path.dirname(path)) if n.endswith(".tmp")]


def test_pins_bad_files(tmp_path):
    path = tmp_path / "taskbar.json"
    path.write_text("{not json")
    assert taskbar.load_pins(str(path)) is None
    path.write_text(json.dumps({"pins": "thunar.desktop"}))
    assert taskbar.load_pins(str(path)) is None
    path.write_text(json.dumps({"pins": ["a.desktop", 3, "", "a.desktop", "b.desktop"]}))
    assert taskbar.load_pins(str(path)) == ["a.desktop", "b.desktop"]


def test_default_pins_take_ours_then_the_xfce_ones():
    installed = ["Thunar.desktop", "xfce4-terminal.desktop", "kite-terminal.desktop",
                 "kite-settings.desktop", "brave-browser.desktop", "firefox.desktop"]
    assert taskbar.default_pins(installed) == [
        "brave-browser.desktop", "Thunar.desktop", "kite-terminal.desktop", "kite-settings.desktop"]
    assert taskbar.default_pins([]) == []


def test_toggle_pin():
    assert taskbar.toggle_pin(["a", "b"], "c") == ["a", "b", "c"]
    assert taskbar.toggle_pin(["a", "b", "c"], "b") == ["a", "c"]


def test_program_name():
    assert taskbar.program_name("env A=1 B=2 /usr/bin/Foo --x %U") == "foo"
    assert taskbar.program_name("mousepad %U") == "mousepad"
    assert taskbar.program_name("") == ""
    assert taskbar.program_name(None) == ""


INDEX = taskbar.build_index([
    ("thunar.desktop", "Thunar", "thunar %U"),
    ("org.xfce.mousepad.desktop", None, "mousepad %U"),
    ("brave-browser.desktop", "brave-browser", "/usr/bin/brave-browser-stable %U"),
    ("brave-abcdefghijklmnop-Default.desktop", "crx_abcdefghijklmnop", "brave --app-id=abc"),
    ("org.gnome.Calculator.desktop", None, "gnome-calculator"),
    ("kite-terminal.desktop", "kite-terminal", "kite-terminal"),
])


@pytest.mark.parametrize("ids, want", [
    (["thunar"], "thunar.desktop"),                                  # desktop id
    (["Thunar"], "thunar.desktop"),                                  # any case
    (["org.xfce.mousepad"], "org.xfce.mousepad.desktop"),            # Wayland app id = desktop id
    (["mousepad"], "org.xfce.mousepad.desktop"),                     # the tail of the id, then the program
    (["crx_abcdefghijklmnop"], "brave-abcdefghijklmnop-Default.desktop"),   # a Brave web app
    (["brave-browser"], "brave-browser.desktop"),
    (["calculator"], "org.gnome.Calculator.desktop"),
    (["gnome-calculator"], "org.gnome.Calculator.desktop"),          # by program
    (["something-else"], None),
    ([], None),
])
def test_match_app(ids, want):
    assert taskbar.match_app(ids, INDEX) == want


def test_group_key_without_a_launcher():
    assert taskbar.group_key(["Xeyes"], INDEX) == "window:xeyes"
    assert taskbar.group_key(["", ""], INDEX) == "window:"
    assert taskbar.group_key(["thunar"], INDEX) == "thunar.desktop"


def test_order_pins_then_running():
    assert taskbar.order(["a", "b"], ["c", "a", "d"]) == ["a", "b", "c", "d"]


def test_short_titles():
    assert taskbar.short("  two   words ") == "two words"
    long = "x" * 60
    assert len(taskbar.short(long)) == 48 and taskbar.short(long).endswith("…")
    assert taskbar.short(None) == ""


# ---------------------------------------------------------------- clock --
def test_clock_texts():
    t = datetime.datetime(2026, 12, 1, 14, 5)
    assert clock.clock_text(t) == ("14:05", "01/12/2026")
    assert clock.time_text(t, twenty_four=False) == "2:05 pm"
    assert clock.time_text(datetime.datetime(2026, 1, 1, 0, 7), False) == "12:07 am"
    assert clock.time_text(datetime.datetime(2026, 1, 1, 12, 0), False) == "12:00 pm"
    assert clock.day_text(t) == "Tuesday"
    assert clock.long_date_text(t) == "1 December 2026"


def test_wake_on_the_minute():
    assert clock.ms_to_next_minute(120.0) == 60020                  # on the minute: a whole one
    assert clock.ms_to_next_minute(179.5) == 520
    assert 0 < clock.ms_to_next_minute(time.time()) <= 60020


def test_clock_format():
    assert clock.is_24h("24h") and clock.is_24h("") and not clock.is_24h("12h")


def test_ago_text():
    now = time.mktime((2026, 12, 1, 14, 30, 0, 0, 0, -1))
    assert clock.ago_text(now - 20, now) == "Now"
    assert clock.ago_text(now - 12 * 60, now) == "12 min ago"
    assert clock.ago_text(now - 3 * 3600, now) == "11:30"
    assert clock.ago_text(now - 3 * 3600, now, twenty_four=False) == "11:30 am"
    assert clock.ago_text(now - 24 * 3600, now) == "Yesterday"
    assert clock.ago_text(now - 3 * 24 * 3600, now) == "28 Nov"


def test_app_label():
    assert clock.app_label({"app": " Thunar "}) == "Thunar"
    assert clock.app_label({"app": ""}) == "Notification"
    assert clock.app_label({}) == "Notification"


# ---------------------------------------------------------------- quick settings --
def test_wifi_icon():
    assert quick.wifi_icon(None) == "network-wireless-signal-none-symbolic"
    assert quick.wifi_icon(80) == "network-wireless-signal-excellent-symbolic"
    assert quick.wifi_icon(60) == "network-wireless-signal-good-symbolic"
    assert quick.wifi_icon(30) == "network-wireless-signal-ok-symbolic"
    assert quick.wifi_icon(5) == "network-wireless-signal-weak-symbolic"
    assert quick.wifi_icon(0) == "network-wireless-signal-none-symbolic"


def test_network_state():
    wifi = quick.network_state(True, True, "802-11-wireless", "Home", "HomeNet", 80)
    assert wifi["icon"].endswith("excellent-symbolic") and wifi["detail"] == "HomeNet"
    wired = quick.network_state(True, True, "802-3-ethernet", "Wired 1")
    assert wired["icon"] == "network-wired-symbolic" and wired["tooltip"] == "Wired network"
    off = quick.network_state(True, False)
    assert off["icon"] == "network-wireless-disabled-symbolic" and not off["wifi_on"]
    none = quick.network_state(False, False)
    assert none["icon"] == "network-offline-symbolic" and not none["wifi"]
    busy = quick.network_state(True, True, connecting=True)
    assert busy["detail"] == "Connecting"


def test_volume_and_battery_icons():
    assert quick.volume_icon(50, True) == "audio-volume-muted-symbolic"
    assert quick.volume_icon(0, False) == "audio-volume-muted-symbolic"
    assert quick.volume_icon(20, False) == "audio-volume-low-symbolic"
    assert quick.volume_icon(50, False) == "audio-volume-medium-symbolic"
    assert quick.volume_icon(90, False) == "audio-volume-high-symbolic"
    assert quick.battery_icon(67) == "battery-level-70-symbolic"
    assert quick.battery_icon(43, charging=True) == "battery-level-40-charging-symbolic"
    assert quick.battery_icon(100, full=True) == "battery-level-100-charged-symbolic"
    assert quick.battery_icon(-5) == "battery-level-0-symbolic"


def test_battery_text():
    assert quick.duration_text(0) == ""
    assert quick.duration_text(45 * 60) == "45 min"
    assert quick.duration_text(3 * 3600) == "3 h"
    assert quick.duration_text(3 * 3600 + 20 * 60) == "3 h 20 min"
    assert quick.battery_text(67, "discharging", 9000) == "67 % · 2 h 30 min left"
    assert quick.battery_text(67, "discharging") == "67 %"
    assert quick.battery_text(40, "charging", 1800) == "40 % · 30 min until full"
    assert quick.battery_text(100, "full") == "100 % · Fully charged"
    assert quick.battery_text(80, "plugged") == "80 % · Plugged in"


def test_power_mode(tmp_path):
    path = tmp_path / "power"
    assert quick.power_mode(str(path)) is None                 # no kite-power on this computer
    for written, stop in (("saving", quick.SAVER), ("balanced", quick.BALANCED),
                          ("ac", quick.PERFORMANCE), ("full", quick.PERFORMANCE)):
        path.write_text(written + "\n")
        assert quick.mode_stop(quick.power_mode(str(path))) == stop
    path.write_text("nonsense")
    assert quick.power_mode(str(path)) == "ac"
    assert quick.mode_name("saving") == "Battery saver"
    assert quick.mode_name("ac") == "Best performance"


def test_power_tile_toggles_like_the_colour_mode_tile():
    """A click: Battery saver on, or off again to the last other choice."""
    S, B, P = quick.SAVER, quick.BALANCED, quick.PERFORMANCE
    assert quick.toggle_stop(P) == S and quick.toggle_stop(B) == S
    assert quick.toggle_stop(S) == P                          # nothing else chosen yet
    assert quick.toggle_stop(S, B) == B and quick.toggle_stop(S, P) == P
    assert quick.toggle_stop(S, S) == P                       # never "back" to Battery saver
    assert quick.stop_name(B) == "Balanced"
    assert quick.WANT[quick.toggle_stop(P)] == "saver"
    assert quick.STOPS == (S, B, P)
    assert all(quick.stop_icon(s).endswith("-symbolic") for s in quick.STOPS)
    assert all(quick.stop_explain(s) for s in quick.STOPS)


def test_power_choice_runs_one_at_a_time_and_loses_no_click():
    """The stuck tile (owner, 2026-12-03): clicks made while kite-power ran
    (about 10 s going to Best performance) were dropped. Now the latest is
    kept and run when the first ends."""
    S, B, P = quick.SAVER, quick.BALANCED, quick.PERFORMANCE
    c = quick.PowerChoice()
    assert c.choose(S, P) == S                     # runs at once
    assert c.shown(P) == S                         # shown before it is in force
    assert c.choose(B, P) is None and c.shown(P) == B          # kept, not lost
    assert c.choose(P, P) is None and c.shown(P) == P          # the latest wins
    assert c.finished(S) == P                      # run when the first ends
    assert c.shown(S) == P
    assert c.finished(P) is None and c.shown(P) == P
    # the same choice again, or the one running, starts nothing more
    assert c.choose(P, P) is None
    assert c.choose(S, P) == S and c.choose(S, P) is None
    assert c.finished(S) is None and c.running is None
    # a choice made meanwhile that is in force by the end is not run again
    assert c.choose(B, S) == B and c.choose(S, S) is None
    assert c.finished(S) is None


def test_power_choice_toggle_remembers_the_last_other_choice():
    S, B, P = quick.SAVER, quick.BALANCED, quick.PERFORMANCE
    c = quick.PowerChoice()
    c.seen(B)                                      # Balanced chosen in Settings
    assert c.toggle(B) == S and c.finished(S) is None
    assert c.toggle(S) == B and c.finished(B) is None          # back to Balanced
    assert c.toggle(B) == S
    assert c.toggle(B) is None and c.shown(B) == B             # clicked again while it runs
    assert c.finished(S) == B and c.finished(B) is None
    c.seen(P)                                      # the charger or Settings: Best performance
    assert c.toggle(P) == S and c.finished(S) is None and c.toggle(S) == P
    c.finished(P)
    c.seen(S)                                      # on battery: Battery saver does not count
    assert c.last == P
    # kite-power refused (pkexec cancelled): the tile goes back to what is in force
    assert c.choose(B, P) == B and c.finished(P) is None and c.shown(P) == P


def test_power_tile_is_split_with_a_chooser_page():
    with open(quick.__file__, encoding="utf-8") as f:
        text = f.read()
    assert 'Tile("Power mode", self.toggle_power, lambda: self.show_page("power")' in text
    assert "class PowerPage(Page)" in text and '"power"' in text
    assert "timeout_add" not in text.split("class PowerChoice")[1].split("def bluetooth_state")[0]
    assert "MODE_SETTLE_MS" not in text and "self.switching" not in text


def test_bluetooth_state():
    objects = {
        "/org/bluez/hci0": {"org.bluez.Adapter1": {"Powered": True}},
        "/org/bluez/hci0/dev_1": {"org.bluez.Device1": {"Connected": True, "Alias": "Headphones"}},
        "/org/bluez/hci0/dev_2": {"org.bluez.Device1": {"Connected": False, "Alias": "Mouse"}},
    }
    state = quick.bluetooth_state(objects)
    assert state == {"adapters": ["/org/bluez/hci0"], "powered": True, "connected": ["Headphones"]}
    assert quick.bluetooth_detail(state) == "Headphones"
    assert quick.bluetooth_state({})["adapters"] == []
    off = dict(state, powered=False)
    assert quick.bluetooth_detail(off) == "Off"
    assert quick.bluetooth_detail(dict(state, connected=["a", "b"])) == "2 devices"
    assert quick.bluetooth_detail(dict(state, connected=[])) == "On"


def test_sign_out_commands():
    assert quick.session_end_commands("c2") == [["loginctl", "terminate-session", "c2"]]
    assert quick.session_end_commands(None) == []
    # the GTK portal goes before the screen does (else it ends "failed")
    assert quick.before_session_end_command() == ["systemctl", "--user", "stop", "xdg-desktop-portal-gtk.service",
                                                "xdg-desktop-portal-wlr.service", "xdg-desktop-portal.service"]


# ---------------------------------------------------------------- tray --
def test_item_address():
    assert tray.item_address(":1.42") == (":1.42", "/StatusNotifierItem")
    assert tray.item_address("/org/ayatana/NotificationItem/x", ":1.7") == (":1.7", "/org/ayatana/NotificationItem/x")
    assert tray.item_address(":1.42/StatusNotifierItem") == (":1.42", "/StatusNotifierItem")
    assert tray.item_address("org.kde.StatusNotifierItem-12-1") == ("org.kde.StatusNotifierItem-12-1",
                                                                     "/StatusNotifierItem")


def test_tooltip_text():
    assert tray.tooltip_text({"ToolTip": ("", [], "Network", "<b>Wi-Fi</b> &amp; more")}) == "Network\nWi-Fi & more"
    assert tray.tooltip_text({"ToolTip": ("", [], "Same", "Same")}) == "Same"
    assert tray.tooltip_text({"ToolTip": None, "Title": "Title"}) == "Title"
    assert tray.tooltip_text({"Id": "id-only"}) == "id-only"
    assert tray.tooltip_text({}) == ""


def test_icon_choice():
    assert tray.icon_choice({"IconName": "nm-signal-75"}) == ("name", "nm-signal-75")
    pix = [(16, 16, b"\0" * 1024)]
    assert tray.icon_choice({"IconName": "", "IconPixmap": pix}) == ("pixmap", pix)
    attention = {"Status": "NeedsAttention", "IconName": "a", "AttentionIconName": "b"}
    assert tray.icon_choice(attention) == ("name", "b")
    assert tray.icon_choice({}) == ("none", None)


def test_pick_pixmap():
    small, mid, big = (16, 16, b"\0" * 1024), (24, 24, b"\0" * 2304), (64, 64, b"\0" * 16384)
    assert tray.pick_pixmap([big, small, mid], 20) == mid
    assert tray.pick_pixmap([small], 32) == small
    assert tray.pick_pixmap([(16, 16, b"short")], 16) is None


def test_argb_to_rgba():
    assert tray.argb_to_rgba(bytes([0xFF, 0x10, 0x20, 0x30, 0x80, 1, 2, 3])) == bytes(
        [0x10, 0x20, 0x30, 0xFF, 1, 2, 3, 0x80])


def test_test_pixmap_is_a_circle():
    width, height, data = tray.test_pixmap(8)
    assert (width, height, len(data)) == (8, 8, 256)
    assert data[0] == 0                                    # corner: see-through
    assert data[(4 * 8 + 4) * 4] == 0xFF                   # middle: solid


def test_read_properties_from_a_variant():
    from gi.repository import GLib
    props = GLib.Variant("a{sv}", {
        "Id": GLib.Variant("s", "nm-applet"),
        "IconPixmap": GLib.Variant("a(iiay)", [(1, 1, b"\xff\x01\x02\x03")]),
        "ToolTip": GLib.Variant("(sa(iiay)ss)", ("", [], "Title", "Body")),
    })
    out = tray.read_properties(props)
    assert out["Id"] == "nm-applet"
    assert out["IconPixmap"] == [(1, 1, b"\xff\x01\x02\x03")]
    assert out["ToolTip"] == ("", [], "Title", "Body")


def test_a_destroyed_menu_hears_nothing_more_from_its_client():
    """A program that ends on its own "Exit" leaves the menu's client alive a
    moment longer than the menu: its "root-changed" reached freed memory and
    crashed the shell (2026-12-17)."""
    from gi.repository import GObject

    class Client(GObject.Object):
        __gsignals__ = {"root-changed": (GObject.SignalFlags.RUN_LAST, None, ()),
                        "layout-updated": (GObject.SignalFlags.RUN_LAST, None, ())}

    class Menu:
        def __init__(self, client):
            self.client, self.heard, self.destroyed = client, [], False
            if client is not None:
                client.connect("root-changed", lambda *_a: self.heard.append("root"))
                client.connect("layout-updated", lambda *_a: self.heard.append("layout"))

        def get_client(self):
            return self.client

        def destroy(self):
            self.destroyed = True
            if self.client is not None:
                self.client.emit("root-changed")        # the hold is cut before, not after

    client = Client()
    menu = Menu(client)
    client.emit("root-changed")
    assert menu.heard == ["root"]                       # connected, as libdbusmenu does
    tray.destroy_menu(menu)
    client.emit("root-changed")
    assert menu.destroyed and menu.heard == ["root"]
    client.emit("layout-updated")
    assert menu.heard == ["root", "layout"]             # other listeners are left alone
    bare = Menu(None)
    tray.destroy_menu(bare)
    assert bare.destroyed


# ---------------------------------------------------------------- wallpaper --
def test_cover():
    assert wallpaper.cover(1920, 1080, 1366, 768) == (1366, 768, 0, 0)
    w, h, x, y = wallpaper.cover(1000, 1000, 1366, 768)     # square: cut top and bottom
    assert (w, h, x) == (1366, 1366, 0) and y == (1366 - 768) // 2
    w, h, x, y = wallpaper.cover(1000, 2000, 1366, 768)
    assert w == 1366 and h >= 768 and x == 0
    assert wallpaper.cover(0, 0, 100, 50) == (100, 50, 0, 0)


def test_wallpaper_path(tmp_path):
    path = tmp_path / "desktop.json"
    assert wallpaper.wallpaper_path(str(path), "/d.jpg") == "/d.jpg"
    path.write_text(json.dumps({"wallpaper": " /pics/a.jpg "}))
    assert wallpaper.wallpaper_path(str(path), "/d.jpg") == "/pics/a.jpg"
    path.write_text(json.dumps({"wallpaper": ""}))
    assert wallpaper.wallpaper_path(str(path), "/d.jpg") == "/d.jpg"
    path.write_text("[]")
    assert wallpaper.wallpaper_path(str(path), "/d.jpg") == "/d.jpg"


# ---------------------------------------------------------------- pop-ups and the bar --
def test_popup_place():
    popup = pytest.importorskip("kiteshell.popup")
    assert popup.place(1318, 364, 1366) == 1366 - 364 - 8         # by the clock: kept on screen
    assert popup.place(683, 300, 1366) == 533                     # centred on its button
    assert popup.place(10, 300, 1366) == 8                        # kept off the left edge
    assert popup.place(None, 300, 1366) == 1366 - 300 - 8         # no button: flush right
    assert popup.ease_out(0) == 0 and popup.ease_out(1) == 1 and popup.ease_out(2) == 1
    assert 0.5 < popup.ease_out(0.5) < 1


def test_taskbar_align(tmp_path):
    panel = pytest.importorskip("kiteshell.panel")
    path = tmp_path / "desktop.json"
    assert panel.taskbar_align(str(path)) == "center"
    for value, want in (("left", "left"), ("LEFT", "left"), ("centre", "center"), ("right", "center"),
                        (3, "center")):
        path.write_text(json.dumps({"taskbar_align": value}))
        assert panel.taskbar_align(str(path)) == want


def test_battery_percentage_is_a_choice():
    """Owner, 2026-12-16: "add setting to show battery percentage"."""
    panel = pytest.importorskip("kiteshell.panel")
    battery = {"icon": "battery-level-90-symbolic", "percent": 87, "text": "87 %, 3 h left"}
    assert panel.battery_label(battery, True) == "87 %"
    assert panel.battery_label(battery, False) == ""                # the default: the icon alone
    assert panel.battery_label(None, True) == ""                    # a computer without a battery
    assert panel.battery_label(dict(battery, percent=0), True) == "0 %"


def test_status_icons_always_network_and_volume():
    panel = pytest.importorskip("kiteshell.panel")
    assert panel.status_icons(None, None, None) == ["network-offline-symbolic", "audio-volume-muted-symbolic"]
    icons = panel.status_icons({"icon": "network-wired-symbolic"}, {"icon": "audio-volume-low-symbolic"},
                               {"icon": "battery-level-70-symbolic"})
    assert icons == ["network-wired-symbolic", "audio-volume-low-symbolic", "battery-level-70-symbolic"]


def test_pick_icon_falls_back_in_order():
    panel = pytest.importorskip("kiteshell.panel")

    class Theme:
        def __init__(self, names):
            self.names = names

        def has_icon(self, name):
            return name in self.names

    # Start: three dots and a magnifier, as Android 17's desktop taskbar, in KiteOS colours (owner, 2026-12-15)
    assert panel.pick_icon(Theme({"kite-launcher", "kite-start", "kiteos"}), panel.START_ICONS) == "kite-launcher"
    assert panel.pick_icon(Theme({"kite-start", "kiteos"}), panel.START_ICONS) == "kite-start"
    assert panel.pick_icon(Theme({"kiteos"}), panel.START_ICONS) == "kiteos"
    assert panel.pick_icon(Theme(set()), panel.TASKVIEW_ICONS) == panel.TASKVIEW_ICONS[-1]
    with open(os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "share", "icons", "KiteOS",
                           "scalable", "apps", "kite-launcher.svg")) as f:
        icon = f.read()
    assert "linearGradient" in icon and icon.count("A9 9") >= 6             # three dots (two arcs each) and the magnifier
    assert icon.count("A8 8") >= 2


# ---------------------------------------------------------------- the choosers --
def test_ap_secured():
    assert not quick.ap_secured(0, 0, 0)
    assert quick.ap_secured(1, 0, 0)                       # WEP: privacy flag only
    assert quick.ap_secured(1, 0, 0x100)                   # WPA2-PSK
    assert quick.ap_secured(0, 0x100, 0)


def test_key_management():
    assert quick.key_management(0, 0, 0) == ""
    assert quick.key_management(1, 0, 0) == "none"                   # WEP
    assert quick.key_management(1, 0, 0x188) == "wpa-psk"
    assert quick.key_management(1, 0, 0x588) == "wpa-psk"            # WPA2 and WPA3
    assert quick.key_management(1, 0, 0x488) == "sae"
    assert quick.key_management(1, 0, 0x288) == "802.1x"             # work and school: Settings asks
    assert quick.key_management(1, 0, 0x888) == "owe"                # encrypted, but no password to ask for
    assert quick.key_management(0, 0, 0x1000) == "" and not quick.ap_secured(0, 0, 0x1000)


def test_fewer_rows_of_tiles_on_a_small_screen():
    assert quick.tile_rows(3, 77, -40) == 3 and quick.tile_rows(3, 77, 0) == 3
    assert quick.tile_rows(3, 77, 1) == 2 and quick.tile_rows(3, 77, 100) == 1 and quick.tile_rows(3, 77, 900) == 1
    assert quick.tile_rows(2, 77, -76) == 2 and quick.tile_rows(2, 77, -77) == 3        # room again: only when a whole row fits


def test_a_list_pointed_at_keeps_its_order():
    nets = [{"ssid": s} for s in ("new", "b", "a")]
    assert [n["ssid"] for n in quick.keep_order(["a", "gone", "b"], nets, lambda n: n["ssid"])] == ["a", "b", "new"]


def test_merge_networks_key():
    nets = quick.merge_networks([{"ssid": "x", "strength": 10, "secured": True, "path": "/1", "key": "wpa-psk"},
                                 {"ssid": "x", "strength": 90, "secured": False, "path": "/2", "key": ""}])
    assert nets[0]["path"] == "/2" and nets[0]["key"] == "wpa-psk"


def test_merge_networks_one_per_name_strongest_wins():
    aps = [
        {"ssid": "Home", "strength": 40, "secured": True, "path": "/ap/1"},
        {"ssid": "Home", "strength": 80, "secured": True, "path": "/ap/2"},      # the 5 GHz twin
        {"ssid": "Corner Cafe", "strength": 55, "secured": False, "path": "/ap/3"},
        {"ssid": "Neighbour-5G", "strength": 30, "secured": True, "path": "/ap/4"},
        {"ssid": "", "strength": 99, "secured": True, "path": "/ap/5"},           # hidden: left out
        {"ssid": "Mixed", "strength": 20, "secured": False, "path": "/ap/6"},
        {"ssid": "Mixed", "strength": 10, "secured": True, "path": "/ap/7"},
    ]
    nets = quick.merge_networks(aps, "Neighbour-5G")
    assert [n["ssid"] for n in nets] == ["Neighbour-5G", "Home", "Corner Cafe", "Mixed"]
    home = nets[1]
    assert home["strength"] == 80 and home["path"] == "/ap/2" and not home["active"]
    assert nets[0]["active"] and nets[0]["icon"].endswith("-symbolic")
    assert nets[3]["secured"]                              # any secured access point makes it secured


def test_merge_networks_ties_by_name():
    nets = quick.merge_networks([{"ssid": "b", "strength": 50}, {"ssid": "A", "strength": 50}])
    assert [n["ssid"] for n in nets] == ["A", "b"]
    assert quick.merge_networks([]) == []


def test_network_subtitle_and_password():
    assert quick.password_ok("abcde", True, "none") and not quick.password_ok("abcd", True, "none")
    assert quick.password_ok("x", True, "sae") and not quick.password_ok("", True, "sae")
    assert quick.network_subtitle({"active": True, "secured": True}) == "Connected, secured"
    assert quick.network_subtitle({"active": True}) == "Connected"
    assert quick.network_subtitle({"secured": True}, connecting=True) == "Connecting…"
    assert quick.network_subtitle({"secured": False}) == "Open"
    assert quick.password_ok("", False)
    assert not quick.password_ok("short", True)
    assert quick.password_ok("eightchr", True)
    assert quick.password_ok("a" * 64, True) and not quick.password_ok("g" * 64, True)


def test_bluetooth_devices():
    objects = {
        "/org/bluez/hci0": {"org.bluez.Adapter1": {"Powered": True}},
        "/d/1": {"org.bluez.Device1": {"Alias": "Mouse", "Name": "Mouse", "Icon": "input-mouse", "Paired": True}},
        "/d/2": {"org.bluez.Device1": {"Alias": "Headphones", "Name": "Headphones", "Icon": "audio-headphones",
                                       "Paired": True, "Connected": True}},
        "/d/3": {"org.bluez.Device1": {"Alias": "AA:BB:CC:DD:EE:FF", "Address": "AA:BB:CC:DD:EE:FF"}},
        "/d/4": {"org.bluez.Device1": {"Alias": "Speaker", "Name": "Speaker"}},
        # BlueZ calls a device with no name by its address with dashes
        "/d/5": {"org.bluez.Device1": {"Alias": "FE-67-E3-6D-CE-EC", "Address": "FE:67:E3:6D:CE:EC"}},
        # a paired device stays, name or not
        "/d/6": {"org.bluez.Device1": {"Alias": "11-22-33-44-55-66", "Address": "11:22:33:44:55:66",
                                       "Paired": True}},
    }
    devices = quick.bluetooth_devices(objects)
    # devices nearby with only an address are left out (owner, 2026-12-12)
    assert [d["name"] for d in devices] == ["Headphones", "Mouse", "11-22-33-44-55-66", "Speaker"]
    assert devices[0]["icon"] == "audio-headphones-symbolic"
    assert devices[3]["icon"] == "bluetooth-symbolic"
    assert [quick.device_action(d) for d in devices] == ["Disconnect", "Connect", "Connect", "Pair"]
    assert [quick.device_state_text(d) for d in devices] == ["Connected", "Paired", "Paired", "Not paired"]
    assert quick.device_state_text(devices[1], "Connecting…") == "Connecting…"


def test_bluetooth_groups_and_hint():
    """Quick settings > Bluetooth: "Your devices" (paired) apart from
    "Devices nearby"; a search runs only on Refresh (owner, 2026-12-12)."""
    devices = [{"name": "Buds", "paired": True, "connected": True},
               {"name": "Mouse", "paired": True, "connected": False},
               {"name": "Speaker", "paired": False, "connected": False}]
    mine, nearby = quick.bluetooth_groups(devices)
    assert [d["name"] for d in mine] == ["Buds", "Mouse"]
    assert [d["name"] for d in nearby] == ["Speaker"]
    assert quick.bluetooth_groups([]) == ([], [])
    assert quick.bluetooth_hint(nearby, searching=False) == ""
    assert quick.bluetooth_hint([], searching=True) == "Looking for devices…"
    assert quick.bluetooth_hint([], searching=False) == "Press Refresh to look for new devices."


def test_parse_sinks():
    # the plain `LC_ALL=C pactl list sinks` (kitesettings/pactl.py), which
    # keeps non-ASCII names; JSON turned them into "(null)" (A2-29)
    listing = (
        "Sink #1\n\tName: speakers\n\tDescription: Lautsprecher (Kopfhörer)\n\tMute: no\n"
        "\tVolume: front-left: 65536 / 100% / 0.00 dB\n\tProperties:\n\t\tdevice.bus = \"pci\"\n"
        "Sink #2\n\tName: hdmi\n\tDescription: Monitor (HDMI)\n\tProperties:\n\t\tdevice.bus = \"pci\"\n"
        "Sink #3\n\tName: bt\n\tDescription: (null)\n\tProperties:\n"
        "\t\tdevice.form_factor = \"headphone\"\n\t\tdevice.description = \"Iwan’s AirPods\"\n"
        "Sink #4\n\tDescription: no name: left out\n"
    )
    sinks = quick.parse_sinks(listing, "hdmi\n")
    assert [s["name"] for s in sinks] == ["hdmi", "bt", "speakers"]
    assert sinks[0]["active"] and sinks[0]["icon"] == "video-display-symbolic"
    assert sinks[1]["icon"] == "audio-headphones-symbolic" and sinks[1]["label"] == "Iwan’s AirPods"
    assert sinks[2]["label"] == "Lautsprecher (Kopfhörer)"
    assert quick.parse_sinks("not a listing") == [] and quick.parse_sinks("") == []
    assert quick.parse_sinks(listing.encode("utf-8"))[0]["name"] == "bt"


# ---------------------------------------------------------------- keyboard layout on the bar --
def test_layout_labels(tmp_path):
    panel = pytest.importorskip("kiteshell.panel")
    assert panel.layout_labels("us") == ["ENG"]
    assert panel.layout_labels("us, de,xx") == ["ENG", "DEU", "XX"]
    assert panel.layout_labels("") == []
    ini = tmp_path / "wayfire.ini"
    assert panel.wayfire_layouts(str(ini)) == "us"
    ini.write_text("[input]\nxkb_layout = gb,id\nxkb_options = grp:alt_shift_toggle\n")
    assert panel.wayfire_layouts(str(ini)) == "gb,id"
    assert panel.layout_labels(panel.wayfire_layouts(str(ini))) == ["ENG", "IND"]


# ---------------------------------------------------------------- kite-peek: windows to views --
def test_match_views():
    views = [
        {"id": 14, "app-id": "thunar", "title": "etc - Thunar", "pid": 50},
        {"id": 10, "app-id": "thunar", "title": "kite - Thunar", "pid": 50},
        {"id": 12, "app-id": "thunar", "title": "tmp - Thunar", "pid": 50},
        {"id": 7, "app-id": "mousepad", "title": "Untitled 1 - Mousepad", "pid": 60},
    ]
    windows = [(["Thunar", "thunar"], "kite - Thunar", 50), (["thunar"], "tmp - Thunar", 50),
               (["thunar"], "etc - Thunar", 0)]
    assert taskbar.match_views(windows, views) == [10, 12, 14]
    # a title that changed since: any free view of the same app
    assert taskbar.match_views([(["thunar"], "renamed", 50), (["thunar"], "kite - Thunar", 50)], views) == [14, 10]
    # another pid, another app, nothing at all
    assert taskbar.match_views([(["thunar"], "kite - Thunar", 99)], views) == []
    assert taskbar.match_views([(["xeyes"], "xeyes", 0)], views) == []
    assert taskbar.match_views([], views) == [] and taskbar.match_views(windows, []) == []
    # each view once
    assert taskbar.match_views([(["mousepad"], "a", 0), (["mousepad"], "b", 0)], views) == [7]


# ---------------------------------------------------------------- the bell --
def test_bell_unread_and_badge():
    panel = pytest.importorskip("kiteshell.panel")
    history = [{"time": 100.0}, {"time": 200.0}, {"time": 300.0}]
    assert panel.unread_count(history, 0) == 3
    assert panel.unread_count(history, 200.0) == 1
    assert panel.unread_count(history, 300.0) == 0
    assert panel.unread_count([], 0) == 0
    assert panel.badge_text(0) == "" and panel.badge_text(1) == "1"
    assert panel.badge_text(9) == "9" and panel.badge_text(10) == "9+"


# ---------------------------------------------------------------- now playing --
def test_mpris_metadata_and_pick():
    from kiteshell import mpris
    md = {"xesam:title": " Song ", "xesam:artist": ["A", "B"], "mpris:artUrl": "file:///tmp/a.png"}
    assert mpris.read_metadata(md) == {"title": "Song", "artist": "A, B", "album": "", "art": "file:///tmp/a.png"}
    assert mpris.read_metadata(None)["title"] == ""
    assert mpris.app_name("org.mpris.MediaPlayer2.brave.instance42") == "brave"
    assert mpris.app_name("org.mpris.MediaPlayer2.kitevideo") == "kitevideo"
    p = mpris.apply(mpris.new_player("org.mpris.MediaPlayer2.x"),
                    {"PlaybackStatus": "Playing", "Metadata": md, "CanGoNext": 1, "Identity": "X"})
    assert p["status"] == "Playing" and p["can_next"] is True and p["identity"] == "X"

    def player(status, title="t", stamp=0):
        return dict(mpris.new_player("n%d" % stamp), status=status, title=title, stamp=stamp)
    assert mpris.pick([]) is None
    assert mpris.pick([player("Stopped", stamp=1)]) is None
    assert mpris.pick([player("Playing", title="", stamp=1)]) is None
    paused, playing = player("Paused", stamp=5), player("Playing", stamp=2)
    assert mpris.pick([paused, playing]) is playing          # playing wins over paused
    older, newer = player("Paused", stamp=1), player("Paused", stamp=3)
    assert mpris.pick([older, newer]) is newer               # else the latest paused


def test_the_speaker_is_no_larger_than_its_neighbours():
    """Its drawing fills the square, Wi-Fi's and the battery's do not."""
    panel = pytest.importorskip("kiteshell.panel")
    for level, muted in ((0, False), (20, False), (50, False), (90, False), (50, True)):
        assert panel.status_size(quick.volume_icon(level, muted), 20) == 16
    assert [panel.status_size("audio-volume-high-symbolic", px) for px in (16, 24, 32)] == [16, 20, 24]
    for name in ("network-wireless-signal-good-symbolic", "battery-level-80-symbolic", panel.PLANE, panel.PHONE_ICON):
        assert panel.status_size(name, 20) == 20
