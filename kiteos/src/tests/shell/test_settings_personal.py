"""Settings: Appearance, Accessibility, Mouse and touchpad, Night light (the
"nice" gaps of audit 6). Only what needs no screen: preset accents, fonts,
pointer themes, the shell's choices, night light's schedule and wlsunset
command, kite-shell-config's plug-in switch, kite-accent's chosen colour."""
import datetime
import json
import os
import subprocess
import sys
import time

import pytest

ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell")
SHELL = os.path.join(ROOT, "usr", "lib", "kite", "shell")
sys.path.insert(0, SHELL)
from kitesettings import looks, nightlight  # noqa: E402

SHELL_CONFIG = os.path.join(ROOT, "usr", "bin", "kite-shell-config")
ACCENT = os.path.join(ROOT, "usr", "lib", "kite", "desktop", "kite-accent")
NIGHTLIGHT = os.path.join(SHELL, "kite-nightlight")
ZONE_TAB = ("# tzdata\n"
            "ID\t-0610+10648\tAsia/Jakarta\tJava, Sumatra\n"
            "GB,GG,IM,JE\t+513030-0000731\tEurope/London\n"
            "NO,SJ\t+7800+01600\tArctic/Longyearbyen\n")


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    return tmp_path


@pytest.fixture
def zones(tmp_path, monkeypatch):
    folder = tmp_path / "zoneinfo"
    folder.mkdir()
    (folder / "zone1970.tab").write_text(ZONE_TAB)
    (folder / "Asia").mkdir()
    (folder / "Asia" / "Jakarta").write_text("")
    link = tmp_path / "etc" / "localtime"
    link.parent.mkdir()
    os.symlink(str(folder / "Asia" / "Jakarta"), str(link))
    monkeypatch.setenv("KITE_ZONEINFO", str(folder))
    monkeypatch.setenv("KITE_LOCALTIME", str(link))
    return folder


# ------------------------------------------------------------------ accent --
def test_preset_accents_read_with_white_text_and_are_unique():
    colours = [c for c, _ in looks.ACCENTS]
    assert 8 <= len(colours) <= 12 and len(set(colours)) == len(colours)
    for colour in colours:
        assert looks.parse_colour(colour) == colour
        assert looks.contrast_with_white(colour) >= 4.5, colour


def test_parse_and_chosen_accent():
    assert looks.parse_colour("0078d4") == "#0078D4" and looks.parse_colour("#abc") == "#AABBCC"
    assert looks.parse_colour("blue") is None and looks.parse_colour("") is None
    assert looks.chosen_accent({"accent": "#107c10"}) == "#107C10"
    assert looks.chosen_accent({}) is None and looks.chosen_accent({"accent": 3}) is None


def run_accent(home, *args):
    env = dict(os.environ, XDG_CONFIG_HOME=str(home / "config"), KITE_SESSION="wayland",
               XDG_DATA_HOME=str(home / "data"))
    return subprocess.run([sys.executable, "-I", ACCENT] + list(args), capture_output=True, text=True, env=env,
                          timeout=60)


def test_kite_accent_takes_the_chosen_colour(home):
    pytest.importorskip("gi")
    folder = home / "config" / "kite"
    folder.mkdir(parents=True)
    (folder / "desktop.json").write_text(json.dumps({"accent": "#2D7D9A"}))
    out = run_accent(home, "--print")
    assert out.returncode == 0 and out.stdout.split()[0] == "#2d7d9a"
    # a colour too light for white text is darkened, never refused
    (folder / "desktop.json").write_text(json.dumps({"accent": "#FFEE88"}))
    colour = run_accent(home, "--print").stdout.split()[0]
    assert colour != "#ffee88" and looks.contrast_with_white(colour.upper()) >= 4.5
    # no choice: from the wallpaper (none here: Fluent's blue)
    (folder / "desktop.json").write_text(json.dumps({}))
    assert run_accent(home, "--print").stdout.split()[0] == "#1a73e8"
    assert run_accent(home, "--wallpaper").stdout.split()[0] == "#1a73e8"


# -------------------------------------------------------- fonts, pointers --
def test_fonts_split_and_join():
    assert looks.split_font("Inter 10") == ("Inter", 10)
    assert looks.split_font("Noto Sans Semi-Bold 11.5") == ("Noto Sans Semi-Bold", 11.5)
    assert looks.split_font("Noto Sans") == ("Noto Sans", 10)
    assert looks.split_font("") == ("Inter", 10)
    assert looks.join_font("JetBrains Mono", 10) == "JetBrains Mono 10"
    assert looks.join_font("Inter", 10.5) == "Inter 10.5"


def test_cursor_themes(tmp_path):
    for name, cursors in (("Adwaita", True), ("Papirus", False), ("DMZ-White", True), ("default", True)):
        (tmp_path / name).mkdir()
        if cursors:
            (tmp_path / name / "cursors").mkdir()
    (tmp_path / "DMZ-White" / "index.theme").write_text("[Icon Theme]\nName=DMZ (White)\n")
    assert looks.cursor_themes([str(tmp_path)]) == [("Adwaita", "Adwaita"), ("DMZ-White", "DMZ (White)")]


def test_shell_choices(home):
    path = home / "config" / "kite" / "shell.ini"
    path.parent.mkdir(parents=True)
    path.write_text("[input]\ncursor_size = 32\n\n[kite-shell]\nwallpaper_HDMI-A-1 = /p.jpg\n"
                    "taskbar_autohide = true\nslideshow_minutes = 30\n")
    got = looks.shell_choices()
    assert got == {"wallpaper_HDMI-A-1": "/p.jpg", "taskbar_autohide": "true", "slideshow_minutes": "30"}
    assert looks.truthy(got["taskbar_autohide"]) and not looks.truthy("false")
    # Hide the taskbar: four choices, old values read the shell's way
    assert [i for i, _l in looks.AUTOHIDE] == ["false", "true", "overlap", "maximized"]
    assert [looks.autohide_choice(v) for v in ("true", "on", "", "false", "overlap", "dodge", "maximised",
                                                "maximized")] == ["true", "true", "false", "false", "overlap",
                                                                  "overlap", "maximized", "maximized"]
    assert max(len(label) for _i, label in looks.AUTOHIDE) <= 26          # fits the drop-down (DROP_CHARS)
    assert looks.wallpaper_key("HDMI-A-1") == "wallpaper_HDMI-A-1"
    assert dict(looks.FITS)["fill"] == "Fill" and 30 in dict(looks.SLIDESHOW_MINUTES)


# ------------------------------------------------------------- night light --
def test_night_light_choices(home):
    assert nightlight.read() == nightlight.DEFAULTS
    nightlight.write(ENABLED="1", SCHEDULE="hours", FROM="20:30", TO="06:30", WARMTH="80")
    assert nightlight.read() == {"ENABLED": "1", "SCHEDULE": "hours", "FROM": "20:30", "TO": "06:30",
                                 "WARMTH": "80"}
    nightlight.write(SCHEDULE="moon", FROM="25:00", WARMTH="900")
    got = nightlight.read()
    assert got["SCHEDULE"] == "sun" and got["FROM"] == "21:00" and got["WARMTH"] == "100"
    assert nightlight.temperature(0) == 6000 and nightlight.temperature(100) == 2500
    assert nightlight.temperature(50) == 4250
    assert len(nightlight.half_hours()) == 48 and nightlight.half_hours()[1] == ("00:30", "00:30")


def test_time_zone_and_coordinates(zones):
    assert nightlight.time_zone() == "Asia/Jakarta"
    assert nightlight.coordinates("Asia/Jakarta") == (-6.1667, 106.8)
    lat, lon = nightlight.coordinates("Europe/London")
    assert abs(lat - 51.5083) < 0.001 and abs(lon + 0.1253) < 0.001
    assert nightlight.coordinates("UTC") is None and nightlight.coordinates(None) is None
    assert nightlight.parse_coordinates("nonsense") is None


def test_sun_times():
    rise, sets = nightlight.sun_times(-6.1667, 106.8, datetime.date(2026, 12, 2), utc_offset=7)
    assert "05:15" <= rise <= "05:45" and "17:50" <= sets <= "18:20"
    rise, sets = nightlight.sun_times(51.5, -0.12, datetime.date(2026, 6, 21), utc_offset=1)
    assert "04:30" <= rise <= "05:00" and "21:00" <= sets <= "21:40"
    assert nightlight.sun_times(78, 16, datetime.date(2026, 12, 21), utc_offset=1) is None   # polar night


def test_wlsunset_command():
    off = dict(nightlight.DEFAULTS)
    assert nightlight.command(off) is None
    on = dict(off, ENABLED="1")
    assert nightlight.command(on, (-6.1667, 106.8)) == ["wlsunset", "-t", "4250", "-T", "6500", "-l", "-6.1667",
                                                        "-L", "106.8000"]
    # no place for the time zone: the set hours instead
    assert nightlight.command(on, None)[-6:] == ["-S", "07:00", "-s", "21:00", "-d", "1800"]
    hours = dict(on, SCHEDULE="hours", FROM="22:00", TO="06:30", WARMTH="100")
    assert nightlight.command(hours) == ["wlsunset", "-t", "2500", "-T", "6500", "-S", "06:30", "-s", "22:00",
                                         "-d", "1800"]
    always = nightlight.command(dict(on, SCHEDULE="always"))
    assert always[1:5] == ["-t", "4250", "-T", "4251"]
    assert nightlight.command(dict(hours, FROM="06:30"))[1:5] == ["-t", "2500", "-T", "2501"]


def test_night_light_wording():
    on = dict(nightlight.DEFAULTS, ENABLED="1")
    assert "evening" in nightlight.describe(nightlight.DEFAULTS)
    assert nightlight.describe(on, (1, 2), ("05:40", "17:55")) == "On from sunset (17:55) to sunrise (05:40)"
    assert "no place" in nightlight.describe(on, None)
    assert nightlight.describe(dict(on, SCHEDULE="always")) == "On all the time"
    assert nightlight.describe(dict(on, SCHEDULE="hours")) == "On from 21:00 to 07:00"


def test_kite_nightlight_helper(home, zones, tmp_path):
    env = dict(os.environ, XDG_CONFIG_HOME=str(home / "config"), PATH=str(tmp_path / "bin") + ":/usr/bin:/bin")
    env.pop("WAYLAND_DISPLAY", None)
    (tmp_path / "bin").mkdir()
    fake = tmp_path / "bin" / "wlsunset"
    fake.write_text("#!/bin/sh\nexit 0\n")
    fake.chmod(0o755)

    def helper(*args):
        return subprocess.run([sys.executable, NIGHTLIGHT] + list(args), capture_output=True, text=True, env=env,
                              timeout=30)

    assert helper("--print").stdout.strip() == "night light is off"
    nightlight.write(ENABLED="1")
    out = helper("--print").stdout.split()
    assert out[0] == str(fake) and out[-4:] == ["-l", "-6.1667", "-L", "106.8000"]
    # outside a Wayland session nothing is started and it ends cleanly
    assert helper().returncode == 0 and helper("--restart").returncode == 0
    # with one it is a part of the desktop, not of the program that asked: Settings pauses out of sight on a phone
    shell = tmp_path / "shell"
    shell.mkdir()
    (shell / "kite-nightlight").write_text(open(NIGHTLIGHT, encoding="utf-8").read())
    (shell / "kitesettings").symlink_to(os.path.join(SHELL, "kitesettings"))
    (shell / "kite-run-app").write_text('#!/bin/sh\nprintf "%s\\n" "$*" > "$XDG_CONFIG_HOME/asked"\n')
    for name in ("kite-nightlight", "kite-run-app"):
        (shell / name).chmod(0o755)
    subprocess.run([sys.executable, str(shell / "kite-nightlight"), "--restart"], env=dict(env, WAYLAND_DISPLAY="none"), timeout=30, check=True)
    for _i in range(100):
        if (home / "config" / "asked").exists() and (home / "config" / "asked").read_text().endswith("\n"):
            break
        time.sleep(0.05)
    assert (home / "config" / "asked").read_text().split() == ["--desktop", "--id", "kite-nightlight", "--", str(shell / "kite-nightlight")]
    assert helper("--bogus").returncode == 2 and "kite-nightlight" in helper("--help").stdout


# ------------------------------------------------- kite-shell-config plugin --
def config_cmd(home, plugins, *args):
    env = dict(os.environ, XDG_CONFIG_HOME=str(home / "config"), KITE_WAYFIRE_PLUGINS=str(plugins),
               KITE_SHELL_DATA=os.path.join(ROOT, "usr", "share", "kite", "shell"),
               KITE_KEYBOARD_FILE="/nonexistent", KITE_DMI_DIR="/nonexistent")
    return subprocess.run([sys.executable, SHELL_CONFIG] + list(args), capture_output=True, text=True, env=env,
                          timeout=30)


def test_plugin_on_and_off(home, tmp_path):
    plugins = tmp_path / "wayfire"
    plugins.mkdir()
    (plugins / "libzoom.so").write_text("")
    assert config_cmd(home, plugins, "plugin", "on", "zoom").returncode == 0
    assert config_cmd(home, plugins, "plugin", "list").stdout.split() == ["zoom"]
    built = (home / "config" / "kite" / "wayfire.ini").read_text()
    core = [line for line in built.splitlines() if line.startswith("plugins = ")][0]
    assert core.split()[-1] == "zoom"
    assert "extra_plugins" not in built                          # the shell's section stays out
    # a plug-in that is not installed is remembered but left out of the file
    assert config_cmd(home, plugins, "plugin", "on", "follow-focus").returncode == 1
    built = (home / "config" / "kite" / "wayfire.ini").read_text()
    assert "follow-focus" not in built
    assert config_cmd(home, plugins, "plugin", "off", "zoom").returncode == 0
    assert config_cmd(home, plugins, "plugin", "off", "follow-focus").returncode == 0
    assert config_cmd(home, plugins, "plugin", "list").stdout.split() == []
    built = (home / "config" / "kite" / "wayfire.ini").read_text()
    core = [line for line in built.splitlines() if line.startswith("plugins = ")][0]
    assert "zoom" not in core.split()
    assert config_cmd(home, plugins, "plugin", "on", "../evil").returncode == 2


def test_sticky_keys_plugin_is_on_by_default_until_switched_off(home, tmp_path):
    """Shift five times works from the first start (as in Windows): the
    kite-a11y-keys plug-in is in the default list when it is installed, and
    a user who switches it off keeps it off."""
    plugins = tmp_path / "wayfire"
    plugins.mkdir()
    (plugins / "libzoom.so").write_text("")

    def core():
        built = (home / "config" / "kite" / "wayfire.ini").read_text()
        return [line for line in built.splitlines() if line.startswith("plugins = ")][0].split()

    # not installed: not a default
    assert config_cmd(home, plugins, "build").returncode == 0
    assert config_cmd(home, plugins, "plugin", "list").stdout.split() == []
    assert "kite-a11y-keys" not in core()
    # installed: on with no choice made
    (plugins / "libkite-a11y-keys.so").write_text("")
    assert config_cmd(home, plugins, "build").returncode == 0
    assert config_cmd(home, plugins, "plugin", "list").stdout.split() == ["kite-a11y-keys"]
    assert "kite-a11y-keys" in core()
    # another choice keeps it
    assert config_cmd(home, plugins, "plugin", "on", "zoom").returncode == 0
    assert config_cmd(home, plugins, "plugin", "list").stdout.split() == ["kite-a11y-keys", "zoom"]
    # switched off it stays off, also with nothing else chosen
    assert config_cmd(home, plugins, "plugin", "off", "kite-a11y-keys").returncode == 0
    assert config_cmd(home, plugins, "plugin", "off", "zoom").returncode == 0
    assert config_cmd(home, plugins, "plugin", "list").stdout.split() == []
    assert config_cmd(home, plugins, "build").returncode == 0
    assert "kite-a11y-keys" not in core() and "zoom" not in core()
    ini = (home / "config" / "kite" / "shell.ini").read_text()
    assert "extra_plugins =" in ini                                # an empty choice, not "the defaults"
    # and on again
    assert config_cmd(home, plugins, "plugin", "on", "kite-a11y-keys").returncode == 0
    assert "kite-a11y-keys" in core()


def test_touchpad_scrolling_speed(monkeypatch):
    # Settings > Mouse and touchpad: Scrolling speed is Wayfire's
    # touchpad_scroll_speed, shown as a share of the usual (owner: 0.6)
    sys.path.insert(0, os.path.join(ROOT, "usr", "lib", "kite", "ui"))     # kiteui
    from kitesettings import sysinfo, util
    from kitesettings.pages import touchpad
    assert touchpad.scroll_words(0.6) == "60 %" and touchpad.scroll_words(1.0) == "100 %"
    saved = {"touchpad_scroll_speed": "0.6"}
    monkeypatch.setattr(util, "wf_read", lambda *pairs: {pair: saved.get(pair[1]) for pair in pairs})
    monkeypatch.setattr(sysinfo, "pointing_devices", lambda: {"touchpad": True, "mouse": False})
    monkeypatch.setattr(touchpad, "plugin_installed", lambda name: False)
    assert touchpad.gather()["touchpad_scroll_speed"] == 0.6
    assert touchpad.gather()["tap_to_click"] is True              # not chosen: KiteOS's own
    saved.clear()
    assert touchpad.gather()["touchpad_scroll_speed"] == 1.0      # not chosen: libinput's own
