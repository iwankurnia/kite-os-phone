"""The shell's power button and lid choices and the screen-off time per
power source (kiteshell/power.py), and the one default account picture
(kiteui.avatar_file). Logic only: no screen, no D-Bus."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.abspath(os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite"))
sys.path.insert(0, os.path.join(LIB, "shell"))
sys.path.insert(0, os.path.join(LIB, "ui"))

from kiteshell import power  # noqa: E402


@pytest.mark.parametrize("locked,open_,choice,want", [
    (False, False, "ask", "menu"), (True, False, "ask", "sleep"),
    (False, False, "sleep", "sleep"), (True, False, "hibernate", "hibernate"),
    (False, False, "poweroff", "poweroff"), (False, False, "nothing", "nothing"),
    (False, True, "poweroff", "nothing"), (False, False, "junk", "menu"),
    (False, False, "lock", "lock"), (True, False, "lock", "nothing")])
def test_press_follows_the_choice_without_the_plugin(locked, open_, choice, want):
    assert power.press_action(locked, open_, choice) == want


@pytest.mark.parametrize("locked,screen_off,choice,want", [
    (True, True, "ask", "wake"), (True, True, "lock", "wake"), (True, True, "poweroff", "wake"),
    (True, True, "nothing", "wake"),                                   # locked and off: only on again
    (True, False, "ask", "screen-off"), (True, False, "lock", "screen-off"),   # a phone's button
    (True, False, "sleep", "sleep"), (True, False, "nothing", "nothing"),
    (False, False, "lock", "lock"), (False, False, "ask", "menu"),
    (False, True, "ask", "wake"), (False, True, "lock", "wake")])     # dark: only on again, locked or not
def test_press_with_the_plugin(locked, screen_off, choice, want):
    assert power.press_action(locked, False, choice, screen_off, True) == want


def test_one_press():
    p = power.Presses()
    assert p.press() == "none"
    assert p.release() == "single"
    assert p.wait_ran_out() == "none"


def test_one_press_waits_when_twice_does_something():
    p = power.Presses()
    assert p.press() == "none"
    assert p.release(twice_on=True) == "start-wait"
    assert p.wait_ran_out() == "single"


def test_two_presses():
    p = power.Presses()
    p.press()
    assert p.release(twice_on=True) == "start-wait"
    assert p.press() == "twice"
    assert p.release(twice_on=True) == "none"          # the second press's release does nothing more
    assert p.wait_ran_out() == "none"                   # and no single press follows
    assert p.press() == "none"                          # a third press starts afresh
    assert p.release(twice_on=True) == "start-wait"


def test_a_hold():
    p = power.Presses()
    assert p.press(hold_on=True) == "start-hold"
    assert p.hold_ran_out() == "hold"
    assert p.release(twice_on=True) == "none"           # let go after the hold: nothing more
    assert p.hold_ran_out() == "none"


def test_let_go_before_the_hold():
    p = power.Presses()
    assert p.press(hold_on=True) == "start-hold"
    assert p.release() == "single"
    assert p.hold_ran_out() == "none"                   # a stale timer does nothing


def test_a_press_that_only_wakes_the_screen():
    p = power.Presses()
    assert p.press(wake_only=True, hold_on=True) == "wake"
    assert p.hold_ran_out() == "none"
    assert p.release(twice_on=True) == "none"
    assert p.press() == "none"                           # the next press is a first press


def test_a_wake_ends_a_wait():
    p = power.Presses()
    p.press()
    assert p.release(twice_on=True) == "start-wait"
    assert p.press(wake_only=True) == "wake"
    assert p.wait_ran_out() == "none"


def test_the_key_binding_gives_press_and_release_at_once():
    assert power.key_event({"event": "command-binding", "binding-id": 7}, 7) == [("press", False), ("release", -1)]
    assert power.key_event({"event": "command-binding", "binding-id": 8}, 7) == []
    assert power.key_event({"event": "kite-power-key/press", "screen_was_off": True}) == [("press", True)]
    assert power.key_event({"event": "kite-power-key/release", "held_ms": 0}) == [("release", 0)]
    assert power.key_event({"event": "kite-power-key/release"}) == [("release", -1)]
    assert power.key_event("junk") == [] and power.key_event({"event": "other"}) == []


def test_which_presses_show_the_button_passes_on_two_in_a_row():
    assert power.quick_second(0) and power.quick_second(power.TWICE_MS - 1)
    assert not power.quick_second(power.TWICE_MS)
    assert not power.quick_second(1820)                 # the Fujitsu: one press every 1.8 s or so
    assert not power.quick_second(None)                 # no press before
    assert not power.quick_second(-5)                   # a clock that went back


def test_which_presses_show_the_button_reports_holds():
    assert not power.reports_holds(0)                   # down and up together (intel-hid, ACPI)
    assert not power.reports_holds(-1) and not power.reports_holds(None)
    assert power.reports_holds(power.HOLD_SEEN_MS) and power.reports_holds(90)
    assert power.HOLD_MS < 4000                         # before firmware cut-offs


def test_lid_choices():
    assert power.lid_action("hibernate", True, False) == "hibernate"
    assert power.lid_action("hibernate", True, True) is None          # docked: lid.py's
    assert power.lid_action("sleep", True, False) is None              # logind's own
    assert power.lid_action("nothing", True, False) == "nothing"
    assert power.lid_action("poweroff", False, False) is None          # opened
    assert power.wants_lid("nothing") and not power.wants_lid("sleep") and not power.wants_lid("junk")


def test_commands():
    assert power.command("hibernate", "yes") == ["systemctl", "hibernate"]
    assert power.command("hibernate", "no") == ["systemctl", "suspend"]      # where it does not work
    assert power.command("sleep") == ["systemctl", "suspend"]
    assert power.command("poweroff") == ["systemctl", "poweroff"] and power.command("nothing") is None


def test_screen_off_for_the_source():
    times = {"SCREEN_OFF_ON_BATTERY": 300, "SCREEN_OFF_PLUGGED_IN": 0}
    assert power.screen_off_for(True, times) == 300
    assert power.screen_off_for(False, times) == -1
    assert power.screen_off_for(True, {"SCREEN_OFF_ON_BATTERY": None, "SCREEN_OFF_PLUGGED_IN": None}) is None
    assert power.screen_off_for(False, {}) is None


def test_choices_read_from_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert power.choices_now() == {"POWER_BUTTON": "ask", "POWER_TWICE": "nothing", "POWER_HOLD": "nothing",
                                   "LID_CLOSE": "sleep", "POWER_TWICE_SEEN": False, "POWER_HOLD_SEEN": False}
    (tmp_path / "kite").mkdir()
    (tmp_path / "kite" / "buttons.conf").write_text("POWER_BUTTON=poweroff\nLID_CLOSE=hibernate\n"
                                                    "POWER_TWICE=lock\nPOWER_HOLD_SEEN=yes\n")
    assert power.choices_now() == {"POWER_BUTTON": "poweroff", "POWER_TWICE": "lock", "POWER_HOLD": "nothing",
                                   "LID_CLOSE": "hibernate", "POWER_TWICE_SEEN": False, "POWER_HOLD_SEEN": True}


def test_one_default_picture(tmp_path, monkeypatch):
    kiteui = pytest.importorskip("kiteui")
    home = tmp_path / "home"
    home.mkdir()
    icons = tmp_path / "icons"
    icons.mkdir()
    monkeypatch.setenv("KITE_ACCOUNT_ICONS", str(icons))
    assert kiteui.avatar_file(str(home), "kite") is None
    (icons / "kite").write_bytes(b"png")
    assert kiteui.avatar_file(str(home), "kite") == str(icons / "kite")
    (home / ".face").write_bytes(b"png")
    assert kiteui.avatar_file(str(home), "kite") == str(home / ".face")
    (home / ".face").write_bytes(b"")                                  # an empty file is no picture
    assert kiteui.avatar_file(str(home), "kite") == str(icons / "kite")


def test_the_plugin_is_built_described_and_loaded_beside_ipc():
    import xml.etree.ElementTree as ET
    root = os.path.abspath(os.path.join(HERE, "..", ".."))
    src = os.path.join(root, "compositor", "kite-wayfire")
    meson = open(os.path.join(src, "meson.build")).read()
    assert "'kite-power-key'" in meson and "test('power-key-state', power_key_state)" in meson
    plugin = ET.parse(os.path.join(src, "metadata", "kite-power-key.xml")).getroot().find("plugin")
    assert plugin.get("name") == "kite-power-key"
    config = open(os.path.join(root, "packages", "kite-shell", "usr", "bin", "kite-shell-config")).read()
    assert '("kite-power-key", "ipc")' in config
    code = open(os.path.join(src, "src", "kite-power-key.cpp")).read()
    for method in ("watch", "screen-off", "state"):
        assert 'ipc->register_method("kite-power-key/%s"' % method in code
    # What the shell reads is what the plug-in sends.
    assert '"kite-power-key/press"' in code and 'event["screen_was_off"]' in code
    assert '"kite-power-key/release"' in code and 'event["held_ms"]' in code
    # The key reaches the apps and Wayfire's bindings when nobody watches.
    assert "if (!watchers.empty())" in code
