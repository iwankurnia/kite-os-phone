"""Screen sharing in browser calls: the portal's config (ScreenCast and
Screenshot from xdg-desktop-portal-wlr), xdpw's KiteOS config, the screen
picker kite-share-picker (which screen, without a screen), kite-share-sign
and the tray's "Your screen is being shared" sign (kiteshell/screenshare.py).
No screen: the picker's card itself is not drawn here."""
import configparser
import importlib.machinery
import importlib.util
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
PKG = os.path.join(ROOT, "packages", "kite-shell")
SHELL = os.path.join(PKG, "usr", "lib", "kite", "shell")
PICKER = os.path.join(SHELL, "kite-share-picker")
SIGN = os.path.join(SHELL, "kite-share-sign")
PORTALS = os.path.join(PKG, "usr", "share", "xdg-desktop-portal", "kiteos-portals.conf")
XDPW = os.path.join(PKG, "etc", "xdg", "xdg-desktop-portal-wlr", "KiteOS")
sys.path.insert(0, SHELL)

from kiteshell import screenshare  # noqa: E402


def load_picker():
    loader = importlib.machinery.SourceFileLoader("kite_share_picker", PICKER)
    spec = importlib.util.spec_from_loader("kite_share_picker", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


@pytest.fixture
def picker():
    return load_picker()


def sandbox_env(tmp_path):
    env = dict(os.environ)
    env.pop("WAYLAND_DISPLAY", None)
    env.pop("DISPLAY", None)
    env.update(HOME=str(tmp_path / "home"), XDG_CONFIG_HOME=str(tmp_path / "home" / ".config"),
               XDG_RUNTIME_DIR=str(tmp_path / "run"), XDG_CACHE_HOME=str(tmp_path / "home" / ".cache"))
    os.makedirs(env["XDG_RUNTIME_DIR"], exist_ok=True)
    return env


def output(name, make="", model="", w=1920, h=1080, scale=1.0, transform="normal"):
    return {"name": name, "description": "", "make": make, "model": model, "enabled": True,
            "modes": [{"width": w, "height": h, "refresh": 60.0, "preferred": True, "current": True}],
            "position": (0, 0), "transform": transform, "scale": scale, "physical": (0, 0)}


# ------------------------------------------------------------ the picker --
def test_names_are_read_one_a_line(picker):
    assert picker.read_names("eDP-1\nHDMI-A-1\n") == ["eDP-1", "HDMI-A-1"]
    assert picker.read_names("  DP-2 \n\n") == ["DP-2"]
    assert picker.read_names("") == []


def test_one_screen_is_answered_without_asking(picker):
    assert picker.answer_without_asking(["eDP-1"]) == (True, "eDP-1")


def test_no_screen_declines(picker):
    assert picker.answer_without_asking([]) == (True, None)


def test_two_screens_are_asked(picker):
    assert picker.answer_without_asking(["eDP-1", "HDMI-A-1"]) == (False, None)


def run_picker(tmp_path, stdin):
    return subprocess.run([sys.executable, PICKER], input=stdin, capture_output=True, text=True,
                          timeout=60, env=sandbox_env(tmp_path), check=False)


def test_one_screen_prints_it_and_nothing_else(tmp_path):
    got = run_picker(tmp_path, "eDP-1\n")
    assert got.returncode == 0
    assert got.stdout == "eDP-1\n"


def test_no_screen_prints_nothing(tmp_path):
    got = run_picker(tmp_path, "")
    assert got.returncode == 0 and got.stdout == ""


def test_several_screens_without_a_display_decline(tmp_path):
    """No card can be shown: declined (nothing printed), never a screen
    shared without asking, and no hang (xdpw waits for the picker)."""
    got = run_picker(tmp_path, "eDP-1\nHDMI-A-1\n")
    assert got.returncode == 0
    assert got.stdout == ""


def test_screen_names_for_people(picker):
    outs = [output("eDP-1", "Sharp Corporation", "LQ133M1JW52", 1920, 1080, 1.25),
            output("HDMI-A-1", "Dell Inc.", "DELL U2720Q", 3840, 2160, 1.5),
            output("DP-3", "", "")]
    rows = picker.screens(["eDP-1", "HDMI-A-1", "DP-3", "DP-9"], outs)
    assert [r[0] for r in rows] == ["eDP-1", "HDMI-A-1", "DP-3", "DP-9"]           # xdpw's order
    assert rows[0][1] == "Built-in screen"
    assert rows[1][1] == "Dell Inc. DELL U2720Q"
    assert rows[2][1] == "DP-3"                                                   # nothing better known
    assert rows[3][1] == "DP-9" and rows[3][3] is None                           # not in wlr-randr's list
    assert rows[0][2] == "eDP-1 · 1920 × 1080"
    assert rows[1][2] == "HDMI-A-1 · 3840 × 2160"
    assert rows[3][2] == "DP-9"


def test_the_main_screen_is_chosen_first(picker):
    assert picker.first_choice(["eDP-1", "HDMI-A-1"], "HDMI-A-1") == 1
    assert picker.first_choice(["eDP-1", "HDMI-A-1"], "DP-1") == 0
    assert picker.first_choice(["eDP-1", "HDMI-A-1"], None) == 0


def test_main_screen_is_read_from_shell_ini(picker, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    (tmp_path / "kite").mkdir()
    (tmp_path / "kite" / "shell.ini").write_text("[kite-shell]\nmain_output = HDMI-A-1\n")
    assert picker.main_screen() == "HDMI-A-1"


def test_pictures_follow_the_screens_shape(picker):
    assert picker.thumb_size(output("eDP-1", w=1920, h=1080, scale=1.25)) == (192, 108)
    assert picker.thumb_size(output("DP-1", w=2560, h=1600)) == (192, 120)
    assert picker.thumb_size(output("DP-2", w=1080, h=1920, transform="90")) == (192, 108)
    assert picker.thumb_size(output("DP-3", w=1080, h=1920)) == (192, 144)       # tall: capped
    assert picker.thumb_size(None) == (192, 108)


def test_pictures_are_grabbed_small(picker):
    argv = picker.thumb_command("eDP-1", output("eDP-1", w=1920, h=1080, scale=1.25))
    assert argv[:3] == ["grim", "-o", "eDP-1"]
    assert argv[argv.index("-s") + 1] == "0.1250"                                  # 192 of 1536 layout px
    assert argv[-3:] == ["-t", "ppm", "-"]
    assert picker.thumb_command("DP-9", None) is None


# ---------------------------------------------------------- the sign file --
def sign(tmp_path, word):
    return subprocess.run(["sh", SIGN, word], env=sandbox_env(tmp_path), capture_output=True, text=True,
                          timeout=10, check=False)


def test_sign_script_on_and_off(tmp_path):
    path = tmp_path / "run" / "kite" / "screen-share"
    assert sign(tmp_path, "on").returncode == 0
    assert path.exists()
    assert not (tmp_path / "run" / "kite" / "screen-share.new").exists()
    assert sign(tmp_path, "off").returncode == 0
    assert not path.exists()
    assert sign(tmp_path, "off").returncode == 0                                   # twice is fine
    assert sign(tmp_path, "maybe").returncode == 2


def test_sign_script_is_executable_and_lints():
    assert os.access(SIGN, os.X_OK) and os.access(PICKER, os.X_OK)
    if subprocess.run(["sh", "-c", "command -v shellcheck"], capture_output=True).returncode == 0:
        assert subprocess.run(["shellcheck", SIGN], capture_output=True).returncode == 0


class FakeXdpw:
    """xdg-desktop-portal-wlr 0.7.1's own rule (src/screencast/screencast.c):
    exec_before when the first share starts (the instance list is empty),
    exec_after when the last one ends (a list of one)."""

    def __init__(self, tmp_path):
        self.tmp_path = tmp_path
        self.instances = []

    def start(self, cast):
        if not self.instances:
            sign(self.tmp_path, "on")
        self.instances.append(cast)

    def stop(self, cast):
        if len(self.instances) == 1:
            sign(self.tmp_path, "off")
        self.instances.remove(cast)


class FakeBus:
    def __init__(self, owned=True):
        self.owned = owned
        self.watches = {}
        self.next_id = 1

    def watch(self, appeared, vanished):
        wid = self.next_id
        self.next_id += 1
        self.watches[wid] = (appeared, vanished)
        return wid

    def unwatch(self, wid):
        del self.watches[wid]

    def answer(self):
        """What GDBus does on the next main-loop turn after a watch starts."""
        for appeared, vanished in list(self.watches.values()):
            if self.owned:
                appeared(None, screenshare.XDPW_NAME, ":1.9")
            else:
                vanished(None, screenshare.XDPW_NAME)

    def crash(self):
        self.owned = False
        for _appeared, vanished in list(self.watches.values()):
            vanished(None, screenshare.XDPW_NAME)


def make_watch(tmp_path, bus):
    path = str(tmp_path / "run" / "kite" / "screen-share")
    changes = []
    watch = screenshare.Watch(path, bus.watch, bus.unwatch, changes.append)
    return watch, changes


def test_overlapping_shares_keep_the_sign_until_the_last_ends(tmp_path):
    bus = FakeBus()
    xdpw = FakeXdpw(tmp_path)
    watch, changes = make_watch(tmp_path, bus)
    watch.update()
    assert not watch.on
    xdpw.start("meet")
    watch.update()                                  # the file monitor's event
    bus.answer()
    assert watch.on and changes == [True]
    xdpw.start("teams")                             # a second share: no exec_before
    watch.update()
    xdpw.stop("meet")                               # not the last: no exec_after
    watch.update()
    assert watch.on
    xdpw.stop("teams")
    watch.update()
    assert not watch.on and changes == [True, False]
    assert bus.watches == {}                        # the bus watch only while sharing


def test_a_crashed_portal_clears_the_sign(tmp_path):
    bus = FakeBus()
    xdpw = FakeXdpw(tmp_path)
    watch, changes = make_watch(tmp_path, bus)
    xdpw.start("meet")
    watch.update()
    bus.answer()
    assert watch.on
    bus.crash()                                     # no exec_after
    assert not watch.on and changes == [True, False]
    assert not os.path.exists(watch.path)
    assert bus.watches == {}


def test_a_sign_left_from_before_is_cleared_at_start(tmp_path):
    """The shell starts and finds the file, but xdpw is not running (it
    crashed while the shell was not there)."""
    sign(tmp_path, "on")
    bus = FakeBus(owned=False)
    watch, changes = make_watch(tmp_path, bus)
    watch.update()
    assert watch.on                                 # until the bus has answered
    bus.answer()
    assert not watch.on
    assert not os.path.exists(watch.path)


def test_shown_rule():
    assert screenshare.shown(True, None) is True
    assert screenshare.shown(True, True) is True
    assert screenshare.shown(True, False) is False
    assert screenshare.shown(False, True) is False


def test_state_path_is_in_the_runtime_folder(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    assert screenshare.state_path() == str(tmp_path / "kite" / "screen-share")
    assert not screenshare.sharing()
    assert screenshare.clear() is False


# ------------------------------------------------------------ the configs --
def read_ini(path):
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.optionxform = str
    cfg.read(path, encoding="utf-8")
    return cfg


def test_portal_config_takes_screen_sharing_from_wlr():
    cfg = read_ini(PORTALS)
    pref = cfg["preferred"]
    assert pref["default"] == "gtk"                                             # everything else as before
    assert pref["org.freedesktop.impl.portal.ScreenCast"] == "wlr"
    assert pref["org.freedesktop.impl.portal.Screenshot"] == "wlr"


def test_xdpw_config_for_the_kiteos_session():
    cfg = read_ini(XDPW)
    cast = cfg["screencast"]
    assert cast["chooser_type"] == "dmenu"
    assert cast["chooser_cmd"] == "/usr/lib/kite/shell/kite-share-picker"
    assert int(cast["max_fps"]) == 30
    assert cast["exec_before"] == "/usr/lib/kite/shell/kite-share-sign on"
    assert cast["exec_after"] == "/usr/lib/kite/shell/kite-share-sign off"
    for key in ("chooser_cmd", "exec_before", "exec_after"):
        packaged = os.path.join(PKG, cast[key].split()[0].lstrip("/"))
        assert os.access(packaged, os.X_OK), key


def test_the_portal_is_a_dependency_and_on_the_iso():
    control = open(os.path.join(PKG, "DEBIAN", "control"), encoding="utf-8").read()
    depends = control.split("\nDepends:", 1)[1].split("\nRecommends:", 1)[0]
    assert "xdg-desktop-portal-wlr" in [d.strip() for d in depends.replace("\n", " ").split(",")]
    lists = os.path.join(ROOT, "live", "config", "package-lists", "kite-desktop.list.chroot")
    assert "xdg-desktop-portal-wlr" in open(lists, encoding="utf-8").read().split("\n")


def test_the_sign_has_its_icon():
    assert os.path.isfile(os.path.join(PKG, "usr", "share", "icons", "KiteOS", "symbolic", "status",
                                       screenshare.ICON + ".svg"))
