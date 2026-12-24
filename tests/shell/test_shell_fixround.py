"""The shell's audit fix round (docs/audit/2-shell.md, 3-windows-fluid.md,
1-install-e2e-regressions.md): the taskbar's overflow,
the shell's restart after a crash, the compositor's colours and fonts, the
desktop's label plates, the notification list's clicks. No screen."""
import importlib.machinery
import importlib.util
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
SHELL = os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "shell")
BIN = os.path.join(ROOT, "packages", "kite-shell", "usr", "bin")
sys.path.insert(0, SHELL)

from kiteshell import clock, desktopdata, taskbar  # noqa: E402


def load_script(name, path):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


# ------------------------------------------------------- taskbar overflow --
def test_slots_for():
    assert taskbar.slots_for(None, 40, 2) is None                 # not laid out yet: no limit
    assert taskbar.slots_for(420, 40, 2) == 10                    # 10 x 40 + 9 x 2 = 418
    assert taskbar.slots_for(417, 40, 2) == 9
    assert taskbar.slots_for(0, 40, 2) == 1                       # never none at all


def test_split_overflow_fits():
    keys = ["a", "b", "c"]
    assert taskbar.split_overflow(keys, None) == (keys, [])
    assert taskbar.split_overflow(keys, 3) == (keys, [])


def test_split_overflow_tucks_the_rest_in_order():
    keys = list("abcdefg")
    bar, card = taskbar.split_overflow(keys, 4)                   # 3 buttons and "…"
    assert bar == ["a", "b", "c"] and card == ["d", "e", "f", "g"]


def test_split_overflow_keeps_the_focused_app_on_the_bar():
    keys = list("abcdefg")
    bar, card = taskbar.split_overflow(keys, 4, focused="f")
    assert bar == ["a", "b", "f"]
    assert card == ["c", "d", "e", "g"]                           # what it replaced goes first
    assert sorted(bar + card) == keys
    # already on the bar: nothing moves
    assert taskbar.split_overflow(keys, 4, focused="b") == (["a", "b", "c"], ["d", "e", "f", "g"])


def test_split_overflow_one_slot():
    bar, card = taskbar.split_overflow(list("abc"), 1, focused="c")
    assert bar == [] and card == ["a", "b", "c"]                  # only "…"


def test_app_room_keeps_the_right_end():
    pytest.importorskip("gi")
    from kiteshell import panel
    # 1366 px bar, a 330 px right end, Start + Task view 84 px, 8 px each side
    assert panel.app_room(1366, 330, 84) == 1366 - 330 - 84 - 16
    assert panel.app_room(300, 330, 84) == 0
    # 41 running apps at 1366 x 768 (A2-1): what fits leaves the right end on screen
    room = panel.app_room(1366, 330, 84)
    slots = taskbar.slots_for(room, 40, 2)
    assert 40 * slots + 2 * (slots - 1) <= room


def test_look_args():
    pytest.importorskip("gi")
    from kiteshell import panel

    class Colour:
        red, green, blue = 0x27 / 255.0, 0x60 / 255.0, 0xF2 / 255.0
    assert panel.look_args(Colour(), 1.25) == ("#2760f2", "1.25")
    assert panel.look_args(Colour(), "bad") == ("#2760f2", "1")
    assert panel.look_args(Colour(), 9) == ("#2760f2", "1")
    assert panel.look_args(None, 1.0) is None


# ------------------------------------------- the shell restarts (A2-3, A1-2) --
GUARD = os.path.join(SHELL, "kite-shell-guard")


def fake_shell(tmp_path, script):
    path = tmp_path / "fake-shell"
    path.write_text("#!/bin/sh\n" + script)
    path.chmod(0o755)
    return str(path)


def run_guard(tmp_path, shell, display=""):
    # No logind session, no real notification, no card: the guard's outside world is faked.
    env = dict(os.environ, KITE_SHELL_BIN=shell, XDG_CACHE_HOME=str(tmp_path / "cache"),
               XDG_RUNTIME_DIR=str(tmp_path), WAYLAND_DISPLAY=display, XDG_SESSION_ID="",
               KITE_GUARD_NOTIFY="true", KITE_SAFETY_BIN=str(tmp_path / "no-safety"))
    return subprocess.run(["sh", GUARD], env=env, capture_output=True, text=True, timeout=30)


def crash_lines(tmp_path):
    log = tmp_path / "cache" / "kite" / "shell-crash.log"
    return log.read_text().splitlines() if log.exists() else []


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell")
def test_guard_restarts_after_a_crash(tmp_path):
    counter = tmp_path / "runs"
    shell = fake_shell(tmp_path, 'n=$(cat "%s" 2>/dev/null || echo 0); n=$((n + 1)); echo $n > "%s"\n'
                       '[ $n -lt 3 ] && kill -SEGV $$\n'
                       'mkdir -p "%s/kite" && : > "%s/kite/shell-ending"\nexit 0\n'
                       % (counter, counter, tmp_path, tmp_path))
    result = run_guard(tmp_path, shell)
    assert result.returncode == 0
    assert counter.read_text().strip() == "3"                     # two crashes, then the end for the session
    lines = crash_lines(tmp_path)
    assert len(lines) == 2 and all("signal 11" in line for line in lines)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell")
def test_guard_stops_on_a_marked_end_and_without_the_compositor(tmp_path):
    # A clean exit alone is started again now (tests/shell/test_recovery.py);
    # signing out marks the end first.
    shell = fake_shell(tmp_path, 'mkdir -p "%s/kite" && : > "%s/kite/shell-ending"\nexit 0\n' % (tmp_path, tmp_path))
    assert run_guard(tmp_path, shell).returncode == 0
    assert crash_lines(tmp_path) == []
    # the compositor has gone (no socket): the session is over, no restart
    counter = tmp_path / "runs"
    shell = fake_shell(tmp_path, 'echo x >> "%s"\nexit 1\n' % counter)
    assert run_guard(tmp_path, shell, display="wayland-gone").returncode == 0
    assert counter.read_text().count("x") == 1


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell")
def test_guard_stops_its_shell_on_sigterm(tmp_path):
    import signal
    import time
    shell = fake_shell(tmp_path, "trap 'exit 0' TERM\nwhile :; do sleep 0.1; done\n")
    env = dict(os.environ, KITE_SHELL_BIN=shell, XDG_CACHE_HOME=str(tmp_path / "cache"),
               XDG_RUNTIME_DIR=str(tmp_path), WAYLAND_DISPLAY="", XDG_SESSION_ID="", KITE_GUARD_NOTIFY="true")
    guard = subprocess.Popen(["sh", GUARD], env=env)
    time.sleep(0.5)
    guard.send_signal(signal.SIGTERM)
    assert guard.wait(timeout=10) == 0
    assert crash_lines(tmp_path) == []


def test_autostart_runs_the_guard():
    autostart = load_script("kite_autostart_under_test", os.path.join(SHELL, "kite-autostart"))
    first = autostart.PARTS[0]
    assert first[0][1] == ["/bin/sh", autostart.GUARD]            # no executable bit needed
    assert first[1][1][0].endswith("/kite-shell")                 # without the guard: the shell itself


# ------------------------------------- the compositor's look (A3-11, A3-12) --
def test_look_layer(tmp_path, monkeypatch):
    config = load_script("kite_shell_config_under_test", os.path.join(BIN, "kite-shell-config"))
    layer = config.look_layer("#2760f2", "1.25")
    assert layer["kite-switcher"]["accent_color"] == "\\#2760F2FF"
    assert layer["move"]["preview_base_color"] == "\\#2760F240"
    assert layer["move"]["preview_base_border"] == "\\#2760F2AA"
    for section in config.FONT_SECTIONS:
        assert layer[section]["font"] == "Inter 12.5"
    assert config.look_layer("#2760f2", "1")["kite-decor"]["font"] == "Inter 10"
    assert config.look_layer("nonsense", "9") == {}
    assert config.parse_colour("\\#abcdef80") == "ABCDEF"
    assert config.parse_colour("#abc") == "AABBCC"


def test_look_command_builds_and_user_choices_win(tmp_path, monkeypatch):
    home = tmp_path / "config"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home))
    monkeypatch.setenv("KITE_SHELL_DATA", os.path.join(ROOT, "packages", "kite-shell", "usr", "share",
                                                       "kite", "shell"))
    monkeypatch.setenv("KITE_KEYBOARD_FILE", str(tmp_path / "none"))
    monkeypatch.setenv("KITE_WAYFIRE_PLUGINS", str(tmp_path / "no-plugins"))
    config = load_script("kite_shell_config_look", os.path.join(BIN, "kite-shell-config"))
    assert config.main(["look", "#2760f2", "1.25"]) == 0
    built = config.build()
    assert built["kite-switcher"]["accent_color"] == "\\#2760F2FF"
    assert built["kite-overview"]["font"] == "Inter 12.5"
    assert config.main(["set", "kite-switcher", "accent_color", "\\#FF0000FF"]) == 0
    assert config.build()["kite-switcher"]["accent_color"] == "\\#FF0000FF"
    assert config.main(["look", "nope"]) == 2


# ------------------------------------------------------- keys (A2-5, A1-10) --
def test_windows_keys_bound():
    data = os.path.join(ROOT, "packages", "kite-shell", "usr", "share", "kite", "shell")
    config = load_script("kite_shell_config_keys", os.path.join(BIN, "kite-shell-config"))
    base = config.read(os.path.join(data, "wayfire.ini"))
    command = base["command"]
    pairs = {command[k]: command["command_" + k[len("binding_"):]] for k in command if k.startswith("binding_")}
    assert pairs["<super>"] == "kite-start"
    assert pairs["<super> KEY_A"] == "kite-shell-action quick-settings"
    assert pairs["<super> KEY_N"] == "kite-shell-action calendar"
    assert pairs["<super> KEY_T"] == "kite-shell-action taskbar"
    assert base["core"]["xwayland"] == "lazy"
    chromebook = config.read(os.path.join(data, "wayfire-chromebook.ini"))
    assert "<ctrl> <shift> KEY_W" in chromebook["core"]["close_top_view"]


# ---------------------------------------------------- desktop labels (A2-10) --
def pixels(rgb, width=8, height=4):
    r, g, b = rgb
    return bytes([b, g, r, 0] * width * height), width * 4


def test_a_names_plate_is_as_dark_as_it_takes():
    def light(rgb):
        r, g, b = (v / 3294.6 if v <= 10 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in rgb)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    for rgb in ((244, 247, 255), (255, 255, 255), (150, 150, 150), (255, 190, 90), (120, 200, 255)):
        data, stride = pixels(rgb)
        plate = desktopdata.plate(data, stride, 8, 4)
        assert 0 < plate < 0.6
        assert 1.05 / (light([v * (1 - plate) for v in rgb]) + 0.05) >= 4.4     # white on it, without its shadow
    for rgb in ((30, 40, 60), (110, 110, 110)):                   # white reads there by itself
        data, stride = pixels(rgb)
        assert desktopdata.plate(data, stride, 8, 4) == 0
    assert desktopdata.plate(b"", 32, 8, 4) == 0


# ------------------------------------------------ the notification list (A2-7) --
def test_note_clickable():
    assert clock.note_clickable({"actions": [("default", "")]})
    assert clock.note_clickable({"actions": [], "desktop_entry": "kite-files"})
    assert not clock.note_clickable({"actions": [("reply", "Reply")]})
    assert not clock.note_clickable({})


def test_text_xalign():
    from kiteshell import notify
    assert notify.text_xalign("Hello") == 0.0
    assert notify.text_xalign("مرحبا بك") == 1.0                  # Arabic
    assert notify.text_xalign("שלום") == 1.0                       # Hebrew
    assert notify.text_xalign("123 مرحبا") == 1.0                 # digits have no direction
    assert notify.text_xalign("") == 0.0
