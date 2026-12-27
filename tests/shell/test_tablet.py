"""Tablet mode, auto-rotate and the questions pairing asks (2026-12-04, the
Fujitsu ARROWS Tab Q7311): the logic of kiteshell/tablet.py on fake sysfs and
proc files and a fake IO, the Bluetooth agent text of kiteshell/quick.py, and
the keyboard rule of kiteshell/osk.py. No screen, no D-Bus."""
import os
import struct
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "shell"))

from kiteshell import osk, quick, tablet  # noqa: E402

PROC_TABLET = """I: Bus=0019 Vendor=0000 Product=0000 Version=0000
N: Name="Intel HID switches"
H: Handlers=event5
B: PROP=0
B: EV=21
B: SW=2

I: Bus=0003 Vendor=04f3 Product=307b Version=0111
N: Name="ITE Tech. Inc. ITE Device(8910) Keyboard"
H: Handlers=sysrq kbd leds event6
B: PROP=0
B: EV=120013

I: Bus=0003 Vendor=056a Product=5231 Version=0111
N: Name="Wacom HID 5231 Pen"
H: Handlers=mouse1 event9
B: PROP=2
B: EV=1b

I: Bus=0019 Vendor=0000 Product=0001 Version=0000
N: Name="Power Button"
H: Handlers=kbd event0
B: PROP=0
B: EV=3
"""


class FakeIO:
    def __init__(self):
        self.calls = []

    def claim(self):
        self.calls.append("claim")

    def release(self):
        self.calls.append("release")

    def rotate(self, t):
        self.calls.append("rotate " + t)

    def restore(self):
        self.calls.append("restore")

    def osk(self, on):
        self.calls.append("osk %s" % on)

    def save_unlocked(self, on):
        self.calls.append("save %s" % on)

    def changed(self):
        pass


def sysroot(tmp_path, chassis=None, switch=None, accel=None):
    if chassis is not None:
        d = tmp_path / "class" / "dmi" / "id"
        d.mkdir(parents=True)
        (d / "chassis_type").write_text("%s\n" % chassis)
    if switch is not None:
        d = tmp_path / "class" / "input" / "event5" / "device" / "capabilities"
        d.mkdir(parents=True)
        (d / "sw").write_text("%s\n" % switch)
        d2 = tmp_path / "class" / "input" / "event6" / "device" / "capabilities"
        d2.mkdir(parents=True)
        (d2 / "sw").write_text("0\n")
    if accel is not None:
        d = tmp_path / "bus" / "iio" / "devices" / "iio_device3"
        d.mkdir(parents=True)
        (d / "name").write_text("%s\n" % accel)
    return str(tmp_path)


def test_switch_found_by_its_capability_bit(tmp_path):
    root = sysroot(tmp_path, switch="2")
    assert tablet.switch_devices(root) == ["/dev/input/event5"]
    assert tablet.switch_devices(str(tmp_path / "nothing")) == []


def test_lid_only_switch_is_not_tablet_mode(tmp_path):
    assert tablet.switch_devices(sysroot(tmp_path, switch="1")) == []      # SW_LID is bit 0


@pytest.mark.parametrize("chassis,want", [("30", True), ("31", True), ("32", True), ("9", False),
                                          ("10", False), ("3", False)])
def test_chassis_fallback_only_for_tablets(tmp_path, chassis, want):
    assert tablet.chassis_is_tabletlike(sysroot(tmp_path, chassis=chassis)) is want


def test_chassis_missing_is_not_tablet(tmp_path):
    assert tablet.chassis_is_tabletlike(str(tmp_path)) is False


def test_events_decode_and_the_last_switch_wins():
    def ev(kind, code, value):
        return struct.pack(tablet.EVENT_FORMAT, 0, 0, kind, code, value)
    data = ev(5, 1, 1) + ev(0, 0, 0) + ev(5, 1, 0) + ev(5, 1, 1)
    events = tablet.decode_events(data + b"\0\0")       # a short read is ignored
    assert len(events) == 4
    assert tablet.tablet_state(events) is True
    assert tablet.tablet_state(tablet.decode_events(ev(5, 1, 1) + ev(5, 1, 0))) is False
    assert tablet.tablet_state(tablet.decode_events(ev(5, 0, 1)), None) is None      # the lid, not tablet mode
    assert tablet.tablet_state([], True) is True


def test_keyboard_from_the_input_list():
    devices = tablet.parse_input_devices(PROC_TABLET)
    assert tablet.has_keyboard(devices) is True
    detached = tablet.parse_input_devices(PROC_TABLET.replace("sysrq kbd leds event6", "event6"))
    assert tablet.has_keyboard(detached) is False          # the power button has no LEDs or key repeat


def test_accelerometer_by_sysfs(tmp_path):
    assert tablet.has_accelerometer(sysroot(tmp_path, accel="accel_3d")) is True
    other = tmp_path / "b"
    other.mkdir()
    assert tablet.has_accelerometer(sysroot(other, accel="gyro_3d")) is False
    assert tablet.has_accelerometer(str(tmp_path / "none")) is False


def test_orientation_to_transform():
    words = ("normal", "left-up", "bottom-up", "right-up", "undefined", "")
    assert [tablet.transform_for(w) for w in words] == ["normal", "90", "180", "270", None, None]


def test_policy_tablet_mode_turns_everything_on_and_back():
    io = FakeIO()
    p = tablet.Policy(io, True, True)
    p.set_tablet(True)
    assert io.calls == ["osk True", "claim"] and not p.locked_tile()
    p.orientation("left-up")
    p.orientation("left-up")                               # same again: nothing to do
    p.orientation("undefined")
    assert io.calls[-1] == "rotate 90" and io.calls.count("rotate 90") == 1
    p.set_tablet(False)
    assert io.calls[-3:] == ["osk False", "release", "restore"] and p.locked_tile()
    p.orientation("right-up")                              # not claimed: ignored
    assert "rotate 270" not in io.calls


def test_policy_lock_tile_in_tablet_mode_is_for_this_session_only():
    io = FakeIO()
    p = tablet.Policy(io, True, True)
    p.set_tablet(True)
    p.toggle_lock()
    assert p.locked_tile() and io.calls[-2:] == ["release", "restore"]
    assert not any(c.startswith("save") for c in io.calls)
    p.set_tablet(False)
    p.set_tablet(True)                                     # the next tablet mode starts unlocked again
    assert not p.locked_tile() and io.calls[-1] == "claim"


def test_policy_owner_unlocks_in_laptop_mode_and_it_is_saved():
    io = FakeIO()
    p = tablet.Policy(io, True, True)
    assert p.locked_tile()
    p.toggle_lock()
    assert io.calls == ["save True", "claim"] and not p.locked_tile()
    p.toggle_lock()
    assert io.calls[-3:] == ["save False", "release", "restore"]


def test_policy_without_accelerometer_does_nothing_but_the_keyboard():
    io = FakeIO()
    p = tablet.Policy(io, False, True)
    p.toggle_lock()
    p.set_unlocked(True)
    p.set_tablet(True)
    p.orientation("left-up")
    assert io.calls == ["osk True"] and p.locked_tile()


def test_policy_without_any_tablet_source_never_sets_tablet_mode():
    io = FakeIO()
    p = tablet.Policy(io, True, False)
    p.set_tablet(True)
    assert io.calls == [] and p.tablet is False


def test_own_value_reads_the_owners_transform():
    listing = "[kite-shell]\nosk = true\n\n[output:eDP-1]\ntransform = 90\nscale = 1.25\n"
    assert tablet.own_value(listing, "output:eDP-1", "transform") == "90"
    assert tablet.own_value(listing, "output:eDP-1", "mode") is None
    assert tablet.own_value("output:eDP-1 transform = 270\n", "output:eDP-1", "transform") == "270"


def test_state_file_round_trip(tmp_path):
    path = str(tmp_path / "state" / "rotate.json")
    assert tablet.read_state(path) is None
    tablet.write_state({"name": "eDP-1", "had": None, "mapped": ["Wacom HID 5231 Pen"]}, path)
    assert tablet.read_state(path)["mapped"] == ["Wacom HID 5231 Pen"]
    tablet.write_state(None, path)
    assert tablet.read_state(path) is None


def test_osk_tablet_mode_works_without_the_tile_and_the_tile_still_works():
    osk._conditions.clear()
    off, on = {"osk": "false"}, {"osk": "true"}
    assert osk.wanted(off, {}) is False and osk.wanted(on, {}) is True       # laptop mode: the tile
    assert osk.wanted(off, {"tablet": True}) is True                          # tablet mode: by itself
    assert osk.wanted(on, {"tablet": True}, dismissed=True) is False          # tile clicked off in tablet mode
    osk._override = False
    osk.set_condition("tablet", True)
    assert osk._override is None                                              # a new tablet mode starts afresh
    assert osk.tablet() is True
    osk.set_condition("tablet", False)
    assert osk.tablet() is False
    osk._conditions.clear()


# ----------------------------------------------------------- the pairing agent

def test_agent_questions_are_the_same_as_settings():
    p = quick.agent_prompt("RequestConfirmation", ("/dev", 42), "JBL")
    assert p["kind"] == "confirm" and p["code"] == "000042" and "JBL" in p["title"]
    assert quick.agent_prompt("RequestAuthorization", ("/dev",), "JBL")["kind"] == "confirm"
    assert quick.agent_prompt("RequestPinCode", ("/dev",), "Mouse")["kind"] == "pin"
    assert quick.agent_prompt("RequestPasskey", ("/dev",), "Keys")["kind"] == "passkey"
    assert quick.agent_prompt("DisplayPasskey", ("/dev", 123456, 0), "Keys")["kind"] == "display"
    assert quick.agent_prompt("AuthorizeService", ("/dev", "uuid"), "JBL") is None
    assert quick.agent_prompt("Cancel", (), "JBL") is None


def test_a_device_that_gives_up_takes_its_question_along():
    shown, replies = [], []

    class Asked:
        def return_dbus_error(self, name, _words):
            replies.append(name)

        def return_value(self, value):
            replies.append(value)

    class Params:
        def __init__(self, *args):
            self.args = args

        def unpack(self):
            return self.args

    bt = quick.Bluetooth(lambda: None)
    bt.on_prompt = shown.append
    bt.on_agent_call(None, None, None, None, "RequestConfirmation", Params("/dev", 42), Asked())
    assert shown[0]["kind"] == "confirm" and not replies
    bt.on_agent_call(None, None, None, None, "Cancel", Params(), Asked())
    assert shown[1:] == [None] and replies == ["org.bluez.Error.Rejected", None] and bt.prompt is None


def test_a_code_that_is_none_can_be_typed_again():
    replies = []

    class Asked:
        def return_dbus_error(self, name, _words):
            replies.append(name)

        def return_value(self, value):
            replies.append(value.unpack())

    class Params:
        def unpack(self):
            return ("/dev",)

    pytest.importorskip("gi")
    bt = quick.Bluetooth(lambda: None)
    bt.on_prompt = lambda _req: None
    bt.on_agent_call(None, None, None, None, "RequestPasskey", Params(), Asked())
    assert bt.answer(True, "12a4") is False and not replies and bt.prompt is not None
    assert bt.answer(True, "1234") is True and replies == [(1234,)] and bt.prompt is None
    assert bt.answer(True, "1234") is True and len(replies) == 1


def test_agent_replies():
    assert quick.agent_reply("confirm", True) == ("", ())
    assert quick.agent_reply("confirm", False) is None
    assert quick.agent_reply("pin", True, " 0000 ") == ("(s)", ("0000",))
    assert quick.agent_reply("pin", True, "  ") is None
    assert quick.agent_reply("passkey", True, "123456") == ("(u)", (123456,))
    assert quick.agent_reply("passkey", True, "12a") is None
    assert quick.agent_reply("passkey", True, "1234567") is None
    assert quick.agent_reply("passkey", False, "123456") is None


def test_udev_rules_cover_every_backlight_type_and_switches():
    rules = os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "udev", "rules.d")
    light = open(os.path.join(rules, "70-kite-backlight.rules"), encoding="utf-8").read()
    # every backlight (no type or name in the match), on add and change, group video, group-writable
    rule = [line for line in light.splitlines() if line.startswith("SUBSYSTEM")][0]
    assert 'SUBSYSTEM=="backlight"' in rule and 'ACTION=="add|change"' in rule
    assert "ATTR{type}" not in rule and "KERNEL" not in rule
    assert "chgrp video" in rule and "chmod g+w" in rule and "/sys%p/brightness" in rule
    inp = open(os.path.join(rules, "71-kite-input.rules"), encoding="utf-8").read()
    assert 'ENV{ID_INPUT_SWITCH}=="1"' in inp and 'TAG+="uaccess"' in inp


# ------------------------------------------------- touch screen, no keyboard --
PROC_TOUCH_LAPTOP = """I: Bus=0003 Vendor=04f3 Product=0000 Version=0000
N: Name="ELAN Touchscreen"
H: Handlers=mouse2 event7
B: PROP=2
B: EV=b
B: KEY=400 0 0 0 0 0
B: ABS=260800000000003

I: Bus=0003 Vendor=056a Product=5231 Version=0111
N: Name="Wacom Pen"
H: Handlers=mouse1 event9
B: PROP=2
B: EV=1b
B: KEY=1c03 0 0 0 0 0
B: ABS=3000003

I: Bus=0011 Vendor=0001 Product=0001 Version=ab41
N: Name="AT Translated Set 2 keyboard"
H: Handlers=sysrq kbd leds event3
B: PROP=0
B: EV=120013

I: Bus=0011 Vendor=0002 Product=0007 Version=01b1
N: Name="SynPS/2 Synaptics TouchPad"
H: Handlers=mouse0 event4
B: PROP=5
B: EV=b
B: KEY=e520 10000 0 0 0 0
B: ABS=260800000000003
"""


def test_bitmask_reads_words_lowest_last():
    assert tablet.bitmask("1 0") == 1 << 64
    assert tablet.bitmask("400 0 0 0 0 0") == 0x400 << 320
    assert tablet.bitmask("zz") == 0


def test_touch_screen_is_found_and_pen_or_touchpad_do_not_count():
    devices = tablet.parse_input_devices(PROC_TOUCH_LAPTOP)
    assert tablet.touch_screens(devices) == ["ELAN Touchscreen"]      # not the pen, not the touchpad (no DIRECT)
    assert tablet.has_keyboard(devices) is True
    assert tablet.touch_screens(tablet.parse_input_devices(PROC_TABLET)) == []     # a pen alone is not touch
    assert tablet.touch_screens([]) == []


def test_single_touch_panel_counts_but_a_pen_does_not():
    text = """N: Name="Old panel"
H: Handlers=mouse1 event2
B: PROP=2
B: EV=b
B: KEY=400 0 0 0 0 0
B: ABS=3
"""
    # BTN_TOUCH is 0x14a (bit 10 of the word that starts at 0x140); BTN_TOOL_PEN is 0x140 (bit 0)
    assert tablet.touch_screens(tablet.parse_input_devices(text)) == ["Old panel"]
    pen = text.replace("KEY=400 0 0 0 0 0", "KEY=401 0 0 0 0 0")
    assert tablet.touch_screens(tablet.parse_input_devices(pen)) == []


def test_keyboard_watcher_tells_every_listener_once_and_stops_with_the_last():
    w = tablet.KeyboardWatcher()
    seen = []

    def a(state):
        seen.append(("a", state))

    def b(state):
        seen.append(("b", state))
    w.add(a)
    w.add(b)
    w.add(a)
    assert len(w.listeners) == 2
    w.last = False
    w.present = lambda: False                    # the keyboard went
    try:
        w.rescan()
    except ImportError:
        return                                   # no GLib here: the pure parts above are what this checks
    assert seen == [("a", True), ("b", True)]
    w.rescan()
    assert len(seen) == 2                        # no change, no call
    assert w.remove(a) is False and w.remove(b) is True and w.monitor is None


def test_osk_follows_a_touch_screen_without_a_keyboard():
    osk._conditions.clear()
    osk._override = None
    off, auto_off = {"osk": "false"}, {"osk": "false", "osk_auto": "false"}
    assert osk.wanted(off, {"detached": False}) is False        # a keyboard is attached
    assert osk.wanted(off, {"detached": True}) is True          # touch screen, nothing attached
    assert osk.wanted({"osk": "true"}, {"detached": False}) is True     # the saved tile still works (touch laptop)
    assert osk.wanted(auto_off, {"detached": True}) is False    # Automatic off: the tile alone
    assert osk.wanted({"osk": "true", "osk_auto": "false"}, {}) is True
    assert osk.wanted(off, {"detached": True, "other": False}) is False
    assert osk.wanted(off, {}, override=True) is True
    assert osk.wanted({"osk": "true"}, {"tablet": True}, override=False) is False
    assert osk.wanted(auto_off, {"tablet": True}) is False      # Automatic off: tablet mode no longer forces it
    assert osk.auto_chosen({}) is True and osk.auto_chosen({"osk_auto": "false"}) is False
    assert osk.auto_chosen({"osk_auto": "off"}) is False and osk.auto_chosen({"osk_auto": "true"}) is True


def test_tile_override_lasts_until_the_next_attach_or_detach():
    from kiteshell import shellconf
    osk._conditions.clear()
    osk._watching, osk._override = True, None
    values = {"osk": "false"}
    saved = shellconf.values
    shellconf.values = lambda: values
    try:
        osk.set_condition("detached", True)
        assert osk.is_on() is True and osk.automatic() is True
        osk.switch("toggle")                                    # the tile: off for now
        assert osk.is_on() is False and osk._override is False
        osk.set_condition("detached", True)                     # no change: the choice stays
        assert osk.is_on() is False
        osk.set_condition("detached", False)                    # a keyboard was attached: Automatic again
        assert osk._override is None and osk.is_on() is False
        osk.switch("toggle")                                    # forced on with a keyboard attached
        assert osk.is_on() is True
        osk.set_condition("tablet", True)                       # tablet mode comes: Automatic again
        assert osk._override is None and osk.is_on() is True
        values["osk_auto"] = "false"
        assert osk.automatic() is False                         # then the tile writes the saved choice instead
    finally:
        shellconf.values = saved
        osk._conditions.clear()
        osk._watching, osk._override = False, None


def test_the_mapping_an_older_version_wrote_is_taken_away(tmp_path, monkeypatch):
    """Rotation unlocked: the session ends turned, and restore() never ran."""
    path, ran = str(tmp_path / "rotate.json"), []
    monkeypatch.setattr(tablet, "run", lambda cmd, timeout=5: ran.append(cmd) or (0, ""))
    tablet.write_state({"name": "eDP-1", "had": "90", "mapped": ["Wacom HID 5231 Pen", "Touch monitor"]}, path)
    tablet.forget_mapping(path)
    assert ran == [["kite-shell-config", "unset", "input-device:" + n, "output"]
                   for n in ("Wacom HID 5231 Pen", "Touch monitor")]
    assert tablet.read_state(path) == {"name": "eDP-1", "had": "90"}
    tablet.forget_mapping(path)
    tablet.forget_mapping(str(tmp_path / "none.json"))
    assert len(ran) == 2
