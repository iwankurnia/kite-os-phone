"""The gap build's shell leftovers: the main screen, the keyboard layout on
the taskbar, notifications per app, the VPN tile, forms that never grow, and
the compositor's kite-keyboard plug-in. No screen."""
import importlib.machinery
import importlib.util
import os
import sys
import xml.etree.ElementTree as ET

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
SHELL = os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "shell")
BIN = os.path.join(ROOT, "packages", "kite-shell", "usr", "bin")
DATA = os.path.join(ROOT, "packages", "kite-shell", "usr", "share", "kite", "shell")
PLUGINS = os.path.join(ROOT, "compositor", "kite-wayfire")
sys.path.insert(0, SHELL)
sys.path.insert(0, os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "ui"))

from kiteshell import notifyprefs, quick, screens  # noqa: E402


def load_script(name, path):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


# ------------------------------------------------------------ main screen --
def test_chosen_main_screen_is_read_from_shell_ini(tmp_path):
    path = tmp_path / "shell.ini"
    assert screens.chosen_name(str(path)) is None
    path.write_text("[input]\nxkb_layout = us,de\n\n[kite-shell]\nmain_output = HDMI-A-1\n")
    assert screens.chosen_name(str(path)) == "HDMI-A-1"
    path.write_text("[output:HDMI-A-1]\nmain_output = nope\n")
    assert screens.chosen_name(str(path)) is None


def test_main_position_and_pick():
    outputs = [{"name": "eDP-1", "geometry": {"x": 0, "y": 0, "width": 1366, "height": 768}},
               {"name": "HDMI-A-1", "geometry": {"x": 1366, "y": 0, "width": 1920, "height": 1080}}]
    assert screens.main_position(outputs, "HDMI-A-1") == (1366, 0)
    assert screens.main_position(outputs, None) == (0, 0)
    assert screens.main_position(outputs, "DP-9") == (0, 0)          # gone or off: the first
    assert screens.main_position([], "eDP-1") is None
    gdk = [(1366, 0), (0, 0)]                                        # GDK's own order
    assert screens.pick_index(gdk, (0, 0)) == 1
    assert screens.pick_index(gdk, (1366, 0)) == 0
    assert screens.pick_index(gdk, (5, 5)) == 0
    assert screens.pick_index(gdk, None) == 0
    assert screens.pick_index([], (0, 0)) == -1


def test_shell_sections_stay_out_of_wayfire_ini(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("KITE_SHELL_DATA", DATA)
    monkeypatch.setenv("KITE_KEYBOARD_FILE", str(tmp_path / "none"))
    monkeypatch.setenv("KITE_WAYFIRE_PLUGINS", str(tmp_path / "no-plugins"))
    config = load_script("kite_shell_config_main", os.path.join(BIN, "kite-shell-config"))
    assert config.main(["set", "kite-shell", "main_output", "HDMI-A-1"]) == 0
    assert config.build()["kite-shell"]["main_output"] == "HDMI-A-1"          # `get` answers it
    built = read(tmp_path / "config" / "kite" / "wayfire.ini")
    assert "[kite-shell]" not in built and "main_output" not in built
    assert "main_output = HDMI-A-1" in read(tmp_path / "config" / "kite" / "shell.ini")


def test_kite_keyboard_is_added_when_installed(tmp_path, monkeypatch):
    plugins = tmp_path / "wayfire"
    plugins.mkdir()
    (plugins / "libkite-keyboard.so").write_bytes(b"")
    monkeypatch.setenv("KITE_WAYFIRE_PLUGINS", str(plugins))
    config = load_script("kite_shell_config_keyboard", os.path.join(BIN, "kite-shell-config"))
    names = config.own_plugins({"core": {"plugins": "ipc ipc-rules move"}})["core"]["plugins"].split()
    assert names[names.index("ipc-rules") + 1] == "kite-keyboard"
    (plugins / "libkite-keyboard.so").unlink()
    out = config.own_plugins({"core": {"plugins": "ipc ipc-rules kite-keyboard"}})
    assert "kite-keyboard" not in out["core"]["plugins"].split()


def test_display_page_main_screen_matches_the_shell():
    pytest.importorskip("gi")
    try:
        from kitesettings.pages import display
    except (ImportError, ValueError) as e:
        pytest.skip(str(e))
    outs = [{"name": "HEADLESS-2", "enabled": True}, {"name": "HEADLESS-1", "enabled": True},
            {"name": "HDMI-A-1", "enabled": False}]
    assert display.main_output(outs, "HEADLESS-2", ["HEADLESS-1", "HEADLESS-2"]) == "HEADLESS-2"
    # none chosen: the compositor's first, as kiteshell.screens does
    assert display.main_output(outs, None, ["HEADLESS-1", "HEADLESS-2"]) == "HEADLESS-1"
    assert display.main_output(outs, "HDMI-A-1", []) == "HEADLESS-2"         # chosen but off
    assert display.main_output([], None) is None
    assert display.MAIN_SETTING == (screens.SECTION, screens.KEY)


# ------------------------------------------------------- keyboard layouts --
@pytest.fixture
def panel():
    pytest.importorskip("gi")
    try:
        from kiteshell import panel as module
    except (ImportError, ValueError) as e:
        pytest.skip(str(e))
    return module


def test_layout_view_without_the_plugin(panel):
    view = panel.layout_view("us,de")
    assert view == {"visible": True, "label": "ENG", "next": None,
                    "tip": "Keyboard layout"}
    assert not panel.layout_view("us")["visible"]


def test_layout_view_follows_the_layout_in_use(panel):
    state = {"index": 1, "layouts": ["English (US)", "German"]}
    view = panel.layout_view("us,de", state)
    assert view["label"] == "DEU" and view["next"] == "ENG" and view["visible"]
    assert view["tip"] == "German"           # the layout's name, no sentence (the label is "DEU")
    assert panel.layout_view("us,de", {"index": 0, "layouts": ["English (US)", "German"]})["label"] == "ENG"
    # no keyboard yet (index -1): as without the plug-in
    assert panel.layout_view("us,de", {"index": -1, "layouts": []})["next"] is None
    # a keyboard with a keymap of its own: its names count
    own = panel.layout_view("us", {"index": 2, "layouts": ["English (US)", "German", "French"]})
    assert own["label"] == "FRE" and own["next"] == "ENG" and own["visible"]


def test_keyboard_plugin_is_built_and_described():
    meson = read(os.path.join(PLUGINS, "meson.build"))
    assert "'kite-keyboard'" in meson
    plugin = ET.parse(os.path.join(PLUGINS, "metadata", "kite-keyboard.xml")).getroot().find("plugin")
    assert plugin.get("name") == "kite-keyboard"
    cpp = read(os.path.join(PLUGINS, "src", "kite-keyboard.cpp"))
    for method in ("state", "set", "next", "watch"):
        assert '"kite-keyboard/%s"' % method in cpp or '"%s"' % method in cpp
    assert '"kite-keyboard/changed"' in cpp
    assert "DECLARE_WAYFIRE_PLUGIN" in cpp
    # events only: nothing repeats. One look 90 ms after a tap, and only while a
    # phone's keyboard has asked for taps (kite-keyboard/taps)
    assert cpp.count("wl_timer") == cpp.count("wl_timer<false>") == 1 and cpp.count("set_timeout") == 1
    assert "set_timeout" in cpp[cpp.index("> on_up ="):cpp.index("void tell_taps")]
    assert "kite-keyboard/watch" in read(os.path.join(SHELL, "kiteshell", "panel.py"))


# ---------------------------------------------------- notifications per app --
def test_notifyprefs_round_trip(tmp_path):
    path = str(tmp_path / "notifications.conf")
    assert notifyprefs.read(path) == []
    apps, changed = notifyprefs.remember([], "Chat", "mail-unread")
    assert changed and apps == [{"name": "Chat", "on": True, "icon": "mail-unread"}]
    apps, changed = notifyprefs.remember(apps, "Chat", "other")
    assert not changed
    apps, changed = notifyprefs.remember(apps, "Updates\tbad", "/path/to/icon.png")
    assert changed and apps[-1] == {"name": "Updates bad", "on": True, "icon": ""}   # names only, no tabs
    apps = notifyprefs.set_on(apps, "Chat", False)
    notifyprefs.write(apps, path)
    again = notifyprefs.read(path)
    assert again == apps
    assert notifyprefs.switched_off(again) == {"Chat"}
    text = read(path)
    assert text.startswith("#") and "off\tChat\tmail-unread\n" in text


def test_notifyprefs_parse_is_forgiving():
    text = "# comment\n\nmaybe\tX\non\tA\toff-icon\noff\tA\ton\noff\tB\n\ton\n"
    assert notifyprefs.parse(text) == [{"name": "A", "on": True, "icon": "off-icon"},
                                       {"name": "B", "on": False, "icon": ""}]
    assert notifyprefs.app_key("  ", "firefox") == "firefox"
    assert notifyprefs.app_key("Firefox", "firefox") == "Firefox"
    assert notifyprefs.forget([{"name": "A", "on": True, "icon": ""}], "A") == []


def test_notify_server_drops_apps_that_are_off():
    source = read(os.path.join(SHELL, "kiteshell", "notify.py"))
    assert "if key in self.off and not note.ringing:" in source and "notifyprefs.read()" in source
    # it is looked at before the store (no card, no history)
    assert source.index("if key in self.off:") < source.index("what = self.store.add(")


# ------------------------------------------------------------------ VPN tile --
CONNS = [{"uuid": "w", "name": "Home", "type": "802-11-wireless", "timestamp": 9, "state": quick.VPN_OFF},
         {"uuid": "a", "name": "Office VPN", "type": "vpn", "timestamp": 200, "state": quick.VPN_OFF},
         {"uuid": "b", "name": "Home server", "type": "wireguard", "timestamp": 300, "state": quick.VPN_OFF},
         {"uuid": "c", "name": "Never used", "type": "vpn", "timestamp": 0, "state": quick.VPN_OFF}]


def test_vpn_list_keeps_vpns_last_used_first():
    assert [v["uuid"] for v in quick.vpn_list(CONNS)] == ["b", "a", "c"]
    assert quick.vpn_list([CONNS[0]]) == []


def test_vpn_tile_only_with_a_vpn_and_acts_on_the_last_used():
    assert quick.vpn_state([]) is None
    off = quick.vpn_state(quick.vpn_list(CONNS))
    assert off["on"] is False and off["action"] == "connect" and off["target"] == "b"
    assert off["detail"] == "VPN"
    on = [dict(c, state=quick.VPN_ON) if c["uuid"] == "a" else c for c in CONNS]
    state = quick.vpn_state(quick.vpn_list(on))
    assert state["on"] and state["action"] == "disconnect" and state["target"] == "a"
    assert state["detail"] == "Office VPN"
    busy = [dict(c, state=quick.VPN_BUSY) if c["uuid"] == "c" else c for c in CONNS]
    state = quick.vpn_state(quick.vpn_list(busy))
    assert state["busy"] and state["detail"] == "Connecting" and state["target"] == "c"
    assert quick.vpn_subtitle({"state": quick.VPN_OFF}) == "Not connected"
    assert quick.vpn_subtitle({"state": quick.VPN_ON}, "Disconnecting…") == "Disconnecting…"


# ------------------------------------------------------- forms never grow --
def test_tallest_form_tries_every_choice():
    pytest.importorskip("gi")
    try:
        from kitesettings import formdialog
    except (ImportError, ValueError) as e:
        pytest.skip(str(e))
    fields = [("kind", [20, 30]), ("a", [20, 30]), ("b1", [20, 30]), ("b2", [20, 30]), ("tick", [24]),
              ("warn", [50])]
    rules = {"a": lambda v: v["kind"] == "a", "b1": lambda v: v["kind"] == "b",
             "b2": lambda v: v["kind"] == "b", "warn": lambda v: v["tick"]}

    def visible(key, values):
        return rules[key](values) if key in rules else True

    choices = {"kind": ["a", "b"], "tick": [False, True]}
    need = formdialog.tallest_form(fields, choices, {"kind": "a", "tick": False}, visible, spacing=2)
    # kind b (two fields) with the tick on (its warning): 50 + 50 + 50 + 24 + 50, 7 gaps
    assert need == 224 + 7 * 2
    # too many combinations: everything counts
    assert formdialog.tallest_form(fields, choices, {"kind": "a", "tick": False}, visible,
                                   spacing=2, limit=2) == 274 + 9 * 2
