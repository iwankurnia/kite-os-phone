"""Settings: the parts that need neither GTK nor a screen (parsers, lists,
start-up entries, desktop.json, the search index)."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell",
                                "usr", "lib", "kite", "shell"))
from kitesettings import (autostart, looks, net, power, randr, search, sound, sysinfo, util,  # noqa: E402
                          xkb)
from kitesettings import PAGES  # noqa: E402


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    return tmp_path


# ------------------------------------------------------------ desktop.json --
def test_write_desktop_merges_and_removes(home):
    assert util.read_desktop() == {}
    util.write_desktop(wallpaper="/a.jpg")
    util.write_desktop(taskbar_align="left", automount=False)
    data = json.loads(open(util.desktop_path()).read())
    assert data == {"wallpaper": "/a.jpg", "taskbar_align": "left", "automount": False}
    util.write_desktop(automount=None)
    assert "automount" not in util.read_desktop()
    # no temporary file is left beside it
    assert os.listdir(os.path.dirname(util.desktop_path())) == ["desktop.json"]


def test_read_desktop_survives_garbage(home):
    os.makedirs(os.path.dirname(util.desktop_path()))
    open(util.desktop_path(), "w").write("{not json")
    assert util.read_desktop() == {}
    open(util.desktop_path(), "w").write("[1, 2]")
    assert util.read_desktop() == {}


def test_conf_files_keep_comments(tmp_path):
    path = str(tmp_path / "idle.conf")
    open(path, "w").write("# idle\nLOCK_AFTER=300\nOTHER='x y'\n")
    assert util.read_conf(path) == {"LOCK_AFTER": "300", "OTHER": "x y"}
    util.write_conf(path, LOCK_AFTER=600, NEW=1)
    text = open(path).read()
    assert "# idle" in text and "LOCK_AFTER=600" in text and "NEW=1" in text and "OTHER='x y'" in text


def test_lock_after_default_and_bad_value(home):
    assert util.lock_after() == 300
    util.set_lock_after(120)
    assert util.lock_after() == 120
    util.write_conf(util.idle_path(), LOCK_AFTER="soon")
    assert util.lock_after() == 300


# ------------------------------------------------------------------ search --
class FakePage:
    def __init__(self, id, title, keywords=(), rows=()):
        self.id, self.title, self.keywords, self.rows = id, title, keywords, rows


PAGES_FOR_SEARCH = [FakePage("network", "Network", ("wifi", "wi-fi"), (("wifi", "Wi-Fi", "wireless"),)),
                    FakePage("bluetooth", "Bluetooth", ("headphones",)),
                    FakePage("touchpad", "Mouse and touchpad", ("tap", "scroll"),
                             (("tap", "Tap to click"),))]


def test_search_empty_lists_pages_in_order():
    hits = search.search(search.build_index(PAGES_FOR_SEARCH), "")
    assert [h.page for h in hits] == ["network", "bluetooth", "touchpad"]
    assert all(h.row is None for h in hits)


def test_search_finds_rows_and_pages():
    index = search.build_index(PAGES_FOR_SEARCH)
    hits = search.search(index, "wifi")
    assert (hits[0].page, hits[0].row) == ("network", None) or hits[0].page == "network"
    assert ("network", "wifi") in [(h.page, h.row) for h in hits]
    hits = search.search(index, "tap click")
    assert [(h.page, h.row) for h in hits] == [("touchpad", "tap")]
    assert search.search(index, "zzzz") == []


def test_search_ignores_case_accents_and_punctuation():
    index = search.build_index(PAGES_FOR_SEARCH)
    assert search.search(index, "WI-FI")[0].page == "network"
    assert search.search(index, "  bluetoöth ")[0].page == "bluetooth"     # accents do not matter
    assert search.search(index, "Bluetooth")[0].page == "bluetooth"


def test_search_title_match_ranks_first():
    index = search.build_index(PAGES_FOR_SEARCH)
    assert search.search(index, "mouse")[0].page == "touchpad"
    assert search.pages_of(search.search(index, "wifi")) == ["network"]


def test_page_contract_ids():
    assert PAGES == ("network", "vpn", "bluetooth", "printers", "display", "graphics", "sound", "notifications",
                     "appearance", "accessibility", "battery", "storage", "keyboard", "touchpad", "datetime", "region", "users", "signin",
                     "apps", "search", "backup",
                     "drivers", "firmware", "troubleshoot",
                     "about")


# ------------------------------------------------------------------ randr --
TEXT_RANDR = """HEADLESS-1 "Headless output 1"
  Make: (null)
  Model: (null)
  Enabled: yes
  Modes:
    1366x768 px, 60.000000 Hz (preferred, current)
    1024x768 px, 60.000000 Hz
    1024x768 px, 50.000000 Hz
  Position: 0,0
  Transform: normal
  Scale: 1.000000
eDP-1 "Some panel"
  Make: Acme
  Model: Panel 1
  Enabled: yes
  Modes:
    1920x1080 px, 59.940000 Hz (current)
    1920x1080 px, 60.000000 Hz (preferred)
  Position: 1366,0
  Transform: 90
  Scale: 1.250000
"""


def test_randr_text():
    outputs = randr.parse(TEXT_RANDR)
    assert [o["name"] for o in outputs] == ["HEADLESS-1", "eDP-1"]
    first, second = outputs
    assert randr.current_mode(first)["width"] == 1366
    assert randr.resolutions(first) == [(1366, 768), (1024, 768)]
    assert randr.refresh_rates(first, 1024, 768) == [60.0, 50.0]
    assert second["position"] == (1366, 0) and second["transform"] == "90" and second["scale"] == 1.25
    assert randr.title(second) == "Acme Panel 1"
    assert randr.title(first) == "Headless output 1"
    assert randr.logical_size(second) == (int(1080 / 1.25), int(1920 / 1.25))


def test_randr_json_and_garbage():
    text = json.dumps([{"name": "DP-1", "enabled": True, "scale": 2.0, "transform": "normal",
                        "position": {"x": 10, "y": 20},
                        "modes": [{"width": 3840, "height": 2160, "refresh": 60.0, "preferred": True,
                                   "current": True}]}])
    out = randr.parse(text)[0]
    assert (out["name"], out["scale"], out["position"]) == ("DP-1", 2.0, (10, 20))
    assert randr.parse("[broken") == []
    assert randr.parse("") == []


def test_randr_mode_values():
    assert randr.mode_value(1920, 1080, 59.94) == "1920x1080@59940"
    assert randr.mode_value(1366, 768) == "1366x768"
    assert randr.parse_mode_value("1920x1080@59940") == (1920, 1080, 59.94)
    assert randr.parse_mode_value("auto") is None
    assert randr.parse_mode_value("mirror eDP-1") is None
    assert randr.rate_label(59.94) == "59.94 Hz" and randr.rate_label(60.0) == "60 Hz"


def test_randr_scales_and_arrangement():
    assert randr.scale_choices(1366) == [1.0, 1.25, 1.5]
    assert randr.scale_choices(640) == [1.0]
    first, second = randr.parse(TEXT_RANDR)
    first["position"], second["position"] = (0, 0), (1366, 0)
    assert randr.arrangement(first, second) == "right"
    second["position"] = (-1000, 0)
    assert randr.arrangement(first, second) == "left"
    assert randr.arrangement(first, second, "mirror HEADLESS-1") == "mirror"
    assert randr.arrange(first, second, "mirror") == {"eDP-1": {"mode": "mirror HEADLESS-1"}}
    right = randr.arrange(first, second, "right")
    assert right["HEADLESS-1"] == {"position": "0,0"} and right["eDP-1"] == {"position": "1366,0"}
    left = randr.arrange(first, second, "left")
    assert left["eDP-1"] == {"position": "0,0"} and left["HEADLESS-1"]["position"].endswith(",0")


# ------------------------------------------------------------------- sound --
PACTL_SINKS = json.dumps([
    {"name": "alsa_out", "description": "Speakers", "mute": False,
     "volume": {"front-left": {"value_percent": "40%"}, "front-right": {"value_percent": "60%"}}},
    {"name": "hdmi", "properties": {"device.description": "HDMI"}, "mute": True,
     "volume": {"mono": {"value": 32768}}}])
PACTL_SOURCES = json.dumps([
    {"name": "alsa_out.monitor", "description": "Monitor of Speakers", "volume": {}},
    {"name": "mic", "description": "Microphone", "mute": False,
     "volume": {"mono": {"value_percent": "100%"}}}])


def test_sound_devices():
    sinks = sound.parse_devices(PACTL_SINKS)
    assert [(s["name"], s["percent"], s["muted"]) for s in sinks] == [("alsa_out", 50, False), ("hdmi", 50, True)]
    assert sinks[1]["description"] == "HDMI"
    sources = sound.parse_devices(PACTL_SOURCES, inputs=True)
    assert [s["name"] for s in sources] == ["mic"]                  # the monitor is not a microphone
    assert sound.parse_devices("nonsense") == [] and sound.parse_devices("{}") == []


def test_sound_info_and_choice():
    assert sound.parse_info(json.dumps({"default_sink_name": "hdmi", "default_source_name": "mic"})) == ("hdmi", "mic")
    assert sound.parse_info("x") == ("", "")
    sinks = sound.parse_devices(PACTL_SINKS)
    assert sound.chosen(sinks, "hdmi")["name"] == "hdmi"
    assert sound.chosen(sinks, "gone")["name"] == "alsa_out"
    assert sound.chosen([], "x") is None


def test_sound_icons():
    assert sound.volume_icon(0, False) == "audio-volume-muted-symbolic"
    assert sound.volume_icon(80, True) == "audio-volume-muted-symbolic"
    assert sound.volume_icon(20, False).endswith("low-symbolic")
    assert sound.volume_icon(50, False).endswith("medium-symbolic")
    assert sound.volume_icon(90, False).endswith("high-symbolic")
    assert sound.volume_icon(50, False, inputs=True) == "audio-input-microphone-symbolic"


def test_sound_without_server(monkeypatch):
    monkeypatch.setattr(util, "run", lambda *a, **k: (127, ""))
    assert sound.read_state()["available"] is False


# --------------------------------------------------------------------- xkb --
EVDEV = """! model
  pc105           Generic 105-key PC

! layout
  us              English (US)
  de              German
  custom          A user-defined custom Layout

! variant
  dvorak          us: English (Dvorak)
  nodeadkeys      de: German (no dead keys)
  intl            us: English (intl., with AltGr dead keys)

! option
  grp             Switching to another layout
"""


def test_xkb_parse_rules(tmp_path, monkeypatch):
    layouts, variants = xkb.parse_rules(EVDEV)
    assert layouts == {"us": "English (US)", "de": "German", "custom": "A user-defined custom Layout"}
    assert variants["us"] == [("dvorak", "English (Dvorak)"), ("intl", "English (intl., with AltGr dead keys)")]
    path = tmp_path / "evdev.lst"
    path.write_text(EVDEV)
    monkeypatch.setenv("KITE_XKB_RULES", str(path))
    assert [c for c, _n in xkb.layouts()] == ["us", "de"] or [c for c, _n in xkb.layouts()] == ["de", "us"]
    assert "custom" not in dict(xkb.layouts())
    assert xkb.variants("de") == [("", "Default"), ("nodeadkeys", "German (no dead keys)")]
    assert xkb.variants("xx") == [("", "Default")]
    assert xkb.layout_name("us", "dvorak") == "English (Dvorak)"
    assert xkb.layout_name("de") == "German"
    assert xkb.layout_name("zz") == "zz"


WAYFIRE_INI = """[core]
close_top_view = <alt> KEY_F4
[switcher]
next_view = <alt> KEY_TAB
[grid]
slot_l = <super> KEY_LEFT
[command]
binding_start = <super>
binding_settings = <super> KEY_I
binding_lock = <super> KEY_L | <ctrl> <alt> KEY_L
repeatable_binding_volume_up = KEY_VOLUMEUP
binding_custom = <ctrl> KEY_F9
command_custom = my-tool --now
binding_unknown = <ctrl> KEY_F10
binding_off = none
"""


def test_xkb_key_words():
    assert xkb.key_words("<super> KEY_SPACE") == "Super + Space"
    assert xkb.key_words("<ctrl> <alt> KEY_T") == "Ctrl + Alt + T"
    assert xkb.key_words("<super> KEY_L | <ctrl> <alt> KEY_L") == "Super + L or Ctrl + Alt + L"
    assert xkb.key_words("none") == "" and xkb.key_words("") == ""
    assert xkb.key_words("KEY_VOLUMEUP") == "Volume up key"
    assert xkb.key_words("<alt> BTN_LEFT") == "Alt + left mouse button"


def test_xkb_shortcuts_grouped_and_in_plain_words():
    found = xkb.shortcuts(WAYFIRE_INI)
    words = {w: (g, k) for g, w, k in found}
    assert words["Close the window"] == (xkb.WINDOWS, "Alt + F4")
    assert words["Switch to the next window"][1] == "Alt + Tab"
    assert words["Open Settings"] == (xkb.DESKTOP, "Super + I")
    assert words["Lock the screen"][1] == "Super + L or Ctrl + Alt + L"
    assert words["Volume up"] == (xkb.MEDIA, "Volume up key")
    assert words["Run “my-tool --now”"][1] == "Ctrl + F9"
    assert not any("F10" in k for _g, _w, k in found)            # no command text, no line
    groups = [g for g, _w, _k in found]
    assert groups == sorted(groups, key=xkb.GROUPS.index)         # grouped, in the group order


def test_xkb_parse_ini_continuations():
    assert xkb.parse_ini("[a]\nk = 1 \\\n 2\n# c\n[b]\nz=3") == {"a": {"k": "1 2"}, "b": {"z": "3"}}


# --------------------------------------------------------------- autostart --
def desktop_file(path, **keys):
    keys.setdefault("Type", "Application")
    keys.setdefault("Exec", "true")
    body = "[Desktop Entry]\n" + "".join("%s=%s\n" % kv for kv in keys.items())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body)


@pytest.fixture
def autostart_env(tmp_path, monkeypatch):
    system, config = tmp_path / "etc-xdg", tmp_path / "config"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config))
    monkeypatch.setenv("XDG_CONFIG_DIRS", str(system))
    skip = tmp_path / "skip"
    skip.write_text("# comment\nxfce-helper.desktop\n")
    monkeypatch.setenv("KITE_AUTOSTART_SKIP", str(skip))
    return system / "autostart", config / "autostart"


def test_autostart_lists_what_the_session_starts(autostart_env):
    system, user = autostart_env
    desktop_file(system / "b-app.desktop", Name="Bravo", Comment="second")
    desktop_file(system / "a-app.desktop", Name="Alpha")
    desktop_file(system / "xfce-helper.desktop", Name="Skipped")
    desktop_file(system / "kde.desktop", Name="Only KDE", OnlyShowIn="KDE;")
    desktop_file(system / "notkite.desktop", Name="Not here", NotShowIn="KiteOS;")
    desktop_file(system / "ok.desktop", Name="Kite only", OnlyShowIn="KiteOS;")
    desktop_file(system / "gone.desktop", Name="No binary", TryExec="/nonexistent/binary")
    desktop_file(system / "noexec.desktop", Name="No exec", Exec="")
    entries = autostart.entries()
    assert [e["name"] for e in entries] == ["Alpha", "Bravo", "Kite only"]
    assert all(e["enabled"] for e in entries)
    assert entries[1]["comment"] == "second"


def test_autostart_switch_off_and_on_keeps_the_system_file(autostart_env):
    system, user = autostart_env
    desktop_file(system / "app.desktop", Name="App", Hidden="false")
    before = (system / "app.desktop").read_text()
    autostart.set_enabled("app.desktop", False)
    assert (system / "app.desktop").read_text() == before                # the system's file is never touched
    assert "Hidden=true" in (user / "app.desktop").read_text()
    assert autostart.entries()[0]["enabled"] is False
    assert autostart.entries()[0]["name"] == "App"                        # the user's copy keeps the entry
    autostart.set_enabled("app.desktop", True)
    assert autostart.entries()[0]["enabled"] is True


def test_autostart_replaces_old_enabled_key(autostart_env):
    system, user = autostart_env
    desktop_file(system / "gnome.desktop", Name="Gn", **{"X-GNOME-Autostart-enabled": "true"})
    autostart.set_enabled("gnome.desktop", False)
    text = (user / "gnome.desktop").read_text()
    assert "X-GNOME-Autostart-enabled" not in text and text.count("Hidden=") == 1
    assert autostart.entries()[0]["enabled"] is False


def test_autostart_user_only_entry_and_missing_dirs(autostart_env):
    system, user = autostart_env
    assert autostart.entries() == []
    desktop_file(user / "mine.desktop", Name="Mine")
    assert [e["name"] for e in autostart.entries()] == ["Mine"]


# ------------------------------------------------------------------- looks --
def test_wallpapers_skip_login_pictures(tmp_path):
    for name in ("sea-side.jpg", "login-frosted.jpg", "a.png", "notes.txt", "B.JPG"):
        (tmp_path / name).write_text("x")
    found = looks.wallpapers(str(tmp_path))
    assert [n for _p, n in found] == ["A", "B", "Sea side"]
    assert looks.wallpapers(str(tmp_path / "missing")) == []


def test_icon_themes(tmp_path):
    def theme(name, text):
        (tmp_path / name).mkdir()
        (tmp_path / name / "index.theme").write_text(text)
    theme("Papirus-Light", "[Icon Theme]\nName=Papirus Light\nDirectories=48x48/apps\n")
    theme("KiteOS", "[Icon Theme]\nName=KiteOS\nDirectories=scalable/apps\n")
    theme("Zebra", "[Icon Theme]\nName=Zebra\nDirectories=16x16\n")
    theme("Cursors", "[Icon Theme]\nName=Cursors\n")                   # a mouse pointer theme: no icons
    theme("Hidden", "[Icon Theme]\nName=Hidden\nDirectories=x\nHidden=true\n")
    theme("hicolor", "[Icon Theme]\nName=Hicolor\nDirectories=x\n")
    assert [t for t, _n in looks.icon_themes([str(tmp_path)])] == ["KiteOS", "Papirus-Light", "Zebra"]


def test_nearest_choices():
    assert looks.nearest(looks.TEXT_SIZES, 1.12) == 1.1
    assert looks.nearest(looks.CURSOR_SIZES, 40) in (32, 48)
    assert looks.nearest(looks.CURSOR_SIZES, 0) == 24
    assert power.nearest(power.LOCK_CHOICES, 400) == 300
    assert power.nearest(power.LOCK_CHOICES, 0) == 0
    assert power.nearest(power.SCREEN_OFF_CHOICES, -1) == -1
    assert power.nearest(power.SCREEN_OFF_CHOICES, None) == -1


def test_default_app_kinds_are_complete():
    keys = [k for k, _t, _kind, _kinds in looks.DEFAULT_APPS]
    assert keys == ["browser", "mail", "files", "text", "images", "video", "music"]
    for _k, _t, kind, kinds in looks.DEFAULT_APPS:
        assert kind in kinds


# ----------------------------------------------------------------- sysinfo --
def test_model_prefers_lenovos_product_version(tmp_path):
    dmi = tmp_path
    for name, value in (("sys_vendor", "LENOVO"), ("product_name", "83CV"),
                        ("product_version", "Yoga Slim 7 14IMH9")):
        (dmi / name).write_text(value + "\n")
    assert sysinfo.model(str(dmi)) == "LENOVO Yoga Slim 7 14IMH9 (83CV)"


def test_model_ignores_firmware_placeholders(tmp_path):
    for name, value in (("sys_vendor", "To Be Filled By O.E.M."), ("product_name", "Default string"),
                        ("board_vendor", "Acme"), ("board_name", "B450")):
        (tmp_path / name).write_text(value + "\n")
    assert sysinfo.model(str(tmp_path)) == "Acme B450"
    assert sysinfo.model(str(tmp_path / "none")) == ""


def test_model_does_not_repeat_the_maker(tmp_path):
    (tmp_path / "sys_vendor").write_text("HP\n")
    (tmp_path / "product_name").write_text("HP Chromebook 11 G8 EE\n")
    assert sysinfo.model(str(tmp_path)) == "HP Chromebook 11 G8 EE"


def test_processor_and_memory():
    cpuinfo = "processor : 0\nmodel name : Intel(R) Celeron(R) N4020 CPU @ 1.10GHz\n\nprocessor : 1\n" \
              "model name : Intel(R) Celeron(R) N4020 CPU @ 1.10GHz\n"
    assert sysinfo.processor(cpuinfo) == "Intel Celeron N4020 CPU @ 1.10GHz (2 threads)"
    assert sysinfo.processor("") == ""
    assert sysinfo.memory_bytes("MemTotal:        3868000 kB\n") == 3868000 * 1024
    assert sysinfo.memory_label(3868000 * 1024) == "4 GB"
    assert sysinfo.memory_label(7.6 * (1 << 30)) == "8 GB"
    assert sysinfo.memory_label(0) == ""


def test_parse_packages():
    text = "kite-shell\t1.6\tii \nkite-old\t1.0\trc \nkite-system\t1.5.16\tii \nkite-x\t\tii \n"
    assert sysinfo.parse_packages(text) == [("kite-shell", "1.6"), ("kite-system", "1.5.16")]


KITE_DRIVERS = """Firmware for this computer (list from the KiteOS USB stick):
  Intel Wi-Fi and Bluetooth                  firmware-iwlwifi           needed, installed
  Realtek Wi-Fi, Bluetooth and network       firmware-realtek           NEEDED, MISSING
  Intel graphics                             firmware-intel-graphics    installed, not used here
  AMD graphics                               firmware-amd-graphics      not installed
  the kernel looked for foo.bin: no package on the list has it
Missing: firmware-realtek. Run: sudo kite-drivers install
(Run with sudo to also read the kernel's log of firmware it could not find.)
"""


def test_parse_drivers():
    data = sysinfo.parse_drivers(KITE_DRIVERS)
    assert [(r["package"], r["state"], r["kind"]) for r in data["rows"]] == [
        ("firmware-iwlwifi", "In use", "ok"), ("firmware-realtek", "Missing", "missing"),
        ("firmware-intel-graphics", "Installed, not used here", "idle"),
        ("firmware-amd-graphics", "Not installed", "absent")]
    assert data["rows"][0]["name"] == "Intel Wi-Fi and Bluetooth"
    assert data["missing"] is True and data["no_list"] is False
    assert any("foo.bin" in n for n in data["notes"])
    assert not any(n.startswith("Firmware for this") or n.startswith("(Run with") for n in data["notes"])
    none = sysinfo.parse_drivers("No firmware list found. Plug in the KiteOS USB stick and run this again.\n")
    assert none["no_list"] is True and none["rows"] == []


def test_parse_input_devices():
    text = 'N: Name="Power Button"\nH: Handlers=kbd event0\n\n' \
           'N: Name="SYNA2393:00 06CB:7A13 Touchpad"\nH: Handlers=mouse0 event5\n\n' \
           'N: Name="Logitech USB Receiver Mouse"\nH: Handlers=mouse1 event6\n'
    assert sysinfo.parse_input_devices(text) == {"touchpad": True, "mouse": True}
    assert sysinfo.parse_input_devices('N: Name="AT Keyboard"\nH: Handlers=kbd event3\n') == \
        {"touchpad": False, "mouse": False}
    assert sysinfo.parse_input_devices("") == {"touchpad": False, "mouse": False}


def test_has_battery_ignores_device_batteries(tmp_path, monkeypatch):
    monkeypatch.setenv("KITE_SYS", str(tmp_path))
    base = tmp_path / "class" / "power_supply"
    assert sysinfo.has_battery() is False
    (base / "AC").mkdir(parents=True)
    (base / "AC" / "type").write_text("Mains\n")
    assert sysinfo.has_battery() is False
    (base / "hidpp").mkdir()
    (base / "hidpp" / "type").write_text("Battery\n")
    (base / "hidpp" / "scope").write_text("Device\n")                    # a mouse's battery
    assert sysinfo.has_battery() is False
    (base / "BAT0").mkdir()
    (base / "BAT0" / "type").write_text("Battery\n")
    assert sysinfo.has_battery() is True


def test_timezones_and_labels(tmp_path, monkeypatch):
    (tmp_path / "zone1970.tab").write_text("# header\nID\t-0610+10652\tAsia/Jakarta\tJava\n"
                                           "GB\t+513030-0000731\tEurope/London\n"
                                           "AR\t-3436-05827\tAmerica/Argentina/Buenos_Aires\n")
    monkeypatch.setenv("KITE_ZONEINFO", str(tmp_path))
    assert sysinfo.timezones() == ["America/Argentina/Buenos_Aires", "Asia/Jakarta", "Europe/London", "UTC"]
    assert sysinfo.zone_label("Asia/Jakarta") == "Jakarta (Asia)"
    assert sysinfo.zone_label("America/Argentina/Buenos_Aires") == "Argentina, Buenos Aires (America)"
    assert sysinfo.zone_label("UTC") == "UTC"


def test_local_timezone_from_file(tmp_path, monkeypatch):
    path = tmp_path / "timezone"
    path.write_text("Asia/Jakarta\n")
    monkeypatch.setenv("KITE_TIMEZONE_FILE", str(path))
    assert sysinfo.local_timezone() == "Asia/Jakarta"


def test_terminal_command_prefers_kites_own(monkeypatch):
    monkeypatch.setattr(util, "which", lambda name: "/usr/bin/" + name if name in ("kite-terminal", "foot") else None)
    assert sysinfo.terminal_command("sudo kite-update")[:2] == ["kite-terminal", "-e"]
    monkeypatch.setattr(util, "which", lambda name: None)
    assert sysinfo.terminal_command("x") is None


# ------------------------------------------------------------- power, net --
def test_power_modes(tmp_path, monkeypatch):
    state = tmp_path / "power"
    monkeypatch.setenv("KITE_POWER_STATE", str(state))
    assert power.mode() == "ac" and power.stop("ac") == "full"
    state.write_text("saving\n")
    assert power.mode() == "saving" and power.stop("saving") == "saver"
    state.write_text("junk\n")
    assert power.mode() == "ac"
    assert power.chosen() is False
    (tmp_path / "power-balanced").write_text("")
    assert power.chosen() is True
    assert [s for s, _l in power.STOPS] == ["saver", "balanced", "full"]
    assert len(power.saving_lines()) == len(power.SAVING) and None not in power.saving_lines()


def test_screen_off_setting(monkeypatch):
    calls = []
    monkeypatch.setattr(util, "run", lambda argv, timeout=15: (calls.append(argv) or (0, "300\n")))
    assert power.screen_off() == 300
    power.set_screen_off(120)
    assert calls[-1][1:] == ["set", "idle", "dpms_timeout", "120"]
    monkeypatch.setattr(util, "run", lambda argv, timeout=15: (1, ""))
    assert power.screen_off() == -1


def test_network_helpers():
    assert net.strength_icon(90).endswith("excellent-symbolic") and net.strength_icon(5).endswith("weak-symbolic")
    assert net.strength_words(60) == "Good signal"
    assert net.prefix_to_netmask(24) == "255.255.255.0" and net.prefix_to_netmask(0) == "0.0.0.0"
    merged = net.merge_networks([
        {"ssid": "Home", "strength": 40, "secure": True, "active": False, "saved": False},
        {"ssid": "Home", "strength": 80, "secure": False, "active": False, "saved": True},
        {"ssid": "Cafe", "strength": 90, "secure": False, "active": False, "saved": False},
        {"ssid": "Zed", "strength": 10, "secure": False, "active": True, "saved": True},
        {"ssid": "", "strength": 99}])
    assert [m["ssid"] for m in merged] == ["Zed", "Home", "Cafe"]       # connected, saved, then the rest
    home = merged[1]
    assert home["strength"] == 80 and home["secure"] is True and home["saved"] is True


def test_bluetooth_helpers():
    devices = [("/a", {"Alias": "Zed", "Name": "Zed", "Paired": True}),
               ("/b", {"Alias": "11-22-33-44-55-66", "Address": "11:22:33:44:55:66"}),
               ("/c", {"Alias": "Mouse", "Name": "Mouse", "Connected": True}),
               ("/d", {"Alias": "Apple", "Name": "Apple"})]
    assert [p for p, _ in net.sort_bluetooth(devices)] == ["/c", "/a", "/d", "/b"]
    assert net.bluetooth_name({"Address": "AA"}) == "AA" and net.bluetooth_name({}) == "Unknown device"
    assert net.bluetooth_state({"Connected": True, "BatteryPercentage": 80}) == "Connected, battery 80 %"
    assert net.bluetooth_state({"Paired": True}) == "Paired, not connected"
    assert net.bluetooth_state({}) == "Not paired"
    assert net.bluetooth_state({}, busy="Pairing…") == "Pairing…"
    assert net.bluetooth_icon("input-mouse") == "input-mouse-symbolic" and net.bluetooth_icon("zz") == "bluetooth-symbolic"


def test_tidy_error_shortens_traces():
    trace = "Could not disconnect: Traceback (most recent call last):\n  File \"x.py\", line 1\n" \
            "dbus.exceptions.DBusException: org.freedesktop.DBus.Error.UnknownMethod: no such method"
    out = net.tidy_error(trace)
    assert out.startswith("Could not disconnect: ") and "Traceback" not in out and "\n" not in out
    assert net.tidy_error("Short and plain") == "Short and plain"
    assert net.tidy_error("") == "" and net.tidy_error(None) == ""
    assert len(net.tidy_error("x" * 500)) <= 200


def test_about_shows_the_release_installed(tmp_path):
    # owner, 2026-12-08: 2.1.6 changed only kite-phone, and About still said
    # 2.1.5 (kite-shell's version); kite-update now notes the release.
    pytest = __import__("pytest")
    about = pytest.importorskip("kitesettings.pages.about")
    packages = [("kite-shell", "2.1.5"), ("kite-system", "1.5.2")]
    note = tmp_path / "release"
    note.write_text("v2.1.6\n")
    assert about.kite_version(packages, str(note)) == "2.1.6"
    assert about.kite_version(packages, str(tmp_path / "none")) == "2.1.5"      # no note: kite-shell's
    note.write_text("rubbish\n")
    assert about.kite_version(packages, str(note)) == "2.1.5"
