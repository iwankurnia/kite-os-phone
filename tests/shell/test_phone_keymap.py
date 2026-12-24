"""KiteOS Phone's mapped keys (kitephone.client.keymap, keyplan): the keymap
and its file (the Mac's JSON, with key names beside the evdev codes), the
video presets, the store, the planner (key -> timed touches) and the player.
Ported from kite-phone-mac's KeyMapperTests.swift. No phone or GTK needed."""
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
PHONE = os.path.join(ROOT, "packages", "kite-phone", "usr", "lib", "kite", "phone")
sys.path.insert(0, PHONE)

from kitephone.client import control, keymap, keyplan  # noqa: E402
from kitephone.client.android import MotionAction  # noqa: E402
from kitephone.client.control import Position  # noqa: E402
from kitephone.client.keymap import Binding, Keymap, KeyPoint, MacroStep  # noqa: E402
from kitephone.client.keyplan import KeyPlanner, TouchStep  # noqa: E402

W, A, S, D, T, H, M, E = 17, 30, 31, 32, 20, 35, 50, 18
UP, DOWN, LEFT, RIGHT, SPACE = keymap.KEY_UP, keymap.KEY_DOWN, keymap.KEY_LEFT, keymap.KEY_RIGHT, keymap.KEY_SPACE
PACKAGES = ["com.ss.android.ugc.trill", "com.zhiliaoapp.musically", "com.instagram.android",
            "com.google.android.youtube"]


def close(a, b):
    return abs(a - b) < 1e-9


def full_map():
    return Keymap(bindings=[
        Binding.tap(T, (0.5, 0.5)),                                                  # 0
        Binding.swipe(DOWN, (0.5, 0.7), (0.5, 0.3)),                                 # 1
        Binding.hold(H, (0.8, 0.8)),                                                 # 2
        Binding.joystick([W, A, S, D], (0.25, 0.75), 0.1),                           # 3
        Binding.macro(M, [MacroStep(0, "down", 0.1, 0.1), MacroStep(300, "up", 0.1, 0.1),
                          MacroStep(900, "down", 0.2, 0.2), MacroStep(950, "up", 0.2, 0.2)]),   # 4
        Binding.tap(LEFT, (0.25, 0.5), taps=2),                                      # 5
    ])


# ---------------------------------------------------------------- the model --
def test_json_round_trip():
    m = Keymap(enabled=False, preset=None, bindings=[
        Binding.tap(A, (0.1, 0.2), taps=2),
        Binding.swipe(S, (0.5, 0.7), (0.5, 0.3), ms=250),
        Binding.hold(D, (0.9, 0.9)),
        Binding.joystick([W, 33, 34, 35], (0.2, 0.8), 0.12),
        Binding.macro(46, [MacroStep(0, "down", 0.3, 0.3), MacroStep(50, "up", 0.3, 0.3)]),
    ])
    back = Keymap.from_json(m.to_json())
    assert back == m
    assert back.version == keymap.CURRENT_VERSION


def test_json_carries_key_names_in_the_macs_format():
    m = keymap.preset_for("com.ss.android.ugc.trill")
    m.bindings.append(Binding.joystick([W, A, S, D], (0.2, 0.75), 0.12))
    d = json.loads(m.to_json())
    assert d["version"] == 1 and d["enabled"] is True and d["preset"] == "TikTok"
    down = d["bindings"][0]
    assert down == {"kind": "swipe", "keys": [108], "key": "Down", "at": {"x": 0.5, "y": 0.7},
                    "to": {"x": 0.5, "y": 0.3}, "durationMs": 180}
    assert d["bindings"][2]["key"] == "Space" and d["bindings"][2]["taps"] == 1
    assert d["bindings"][5]["key"] == ["W", "A", "S", "D"] and d["bindings"][5]["radius"] == 0.12
    # a key with no name is written by its code alone
    assert "key" not in Binding.tap(240, (0.5, 0.5)).to_dict()


def test_reads_the_name_before_the_code():
    # a file from the Mac: Mac key codes, names beside them (arrows as the Mac's marker labels read too)
    text = json.dumps({"version": 1, "enabled": True, "preset": "TikTok", "bindings": [
        {"kind": "tap", "keys": [49], "key": "Space", "at": {"x": 0.5, "y": 0.5}, "taps": 1},
        {"kind": "swipe", "keys": [125], "key": "↓", "at": {"x": 0.5, "y": 0.7}, "to": {"x": 0.5, "y": 0.3},
         "durationMs": 180},
        {"kind": "joystick", "keys": [13, 0, 1, 2], "key": ["w", "a", "s", "d"], "at": {"x": 0.2, "y": 0.75},
         "radius": 0.12},
        {"kind": "hold", "keys": [3], "key": "Pad 1", "at": {"x": 0.8, "y": 0.8}},
        {"kind": "tap", "keys": [10], "key": "§", "at": {"x": 0.5, "y": 0.5}},       # no such key here
        {"kind": "tap", "keys": [46], "at": {"x": 0.1, "y": 0.1}},                   # no name: the code
    ]})
    m = Keymap.from_json(text)
    assert [b.keys for b in m.bindings] == [[SPACE], [DOWN], [W, A, S, D], [79], [46]]


def test_lenient_reading():
    text = """{"version": 7, "enabled": true, "bindings": [
      {"kind": "tap", "keys": [30], "at": {"x": 1.5, "y": -2}},
      {"kind": "teleport", "keys": [31], "at": {"x": 0.5, "y": 0.5}},
      {"kind": "swipe", "keys": [32], "at": {"x": 0.5, "y": 0.5}},
      {"kind": "joystick", "keys": [31, 31, 32, 33], "at": {"x": 0.5, "y": 0.5}, "radius": 0.1},
      {"kind": "hold", "keys": ["x"], "at": {"x": 0.5, "y": 0.5}},
      {"kind": "tap", "keys": [30]},
      "junk"
    ]}"""
    m = Keymap.from_json(text)
    # the unknown kind, the swipe without an end, the joystick with a repeated key and the broken ones are left out
    assert len(m.bindings) == 1
    assert m.bindings[0].at == KeyPoint(1, 0)
    assert m.bindings[0].tap_count == 1
    assert m.version == 7
    assert Keymap.from_json("not json") is None
    assert Keymap.from_json("[1, 2]") is None
    odd = Keymap.from_json('{"enabled": "yes", "preset": 3, "bindings": {}}')
    assert odd.enabled is True and odd.preset is None and odd.bindings == []


def test_sanitised_ranges():
    sw = Binding.swipe(S, (0.5, 0.5), (0.5, 0.1), ms=5).sanitised()
    assert sw.duration_ms == 20
    assert Binding.swipe(S, (0.5, 0.5), (0.5, 0.1), ms=99999).sanitised().duration_ms == 5000
    assert Binding.joystick([W, A, S, D], (0.5, 0.5), 7).sanitised().radius == 1.0
    assert Binding.joystick([W, A, S, D], (0.5, 0.5), 0).sanitised().radius == 0.01
    assert Binding.tap(T, (float("nan"), 2)).sanitised().at == KeyPoint(0.5, 1)
    mac = Binding.macro(M, [MacroStep(500, "down", 0.2, 0.2), MacroStep(-5, "move", 0.1, 0.1),
                            MacroStep(999999, "move", 0.3, 0.3)]).sanitised()
    assert [s.t for s in mac.steps] == [0, 500, 120000, 120000]
    assert mac.steps[-1].phase == "up"
    assert Binding("macro", [M], KeyPoint(0.5, 0.5), steps=[]).sanitised() is None


def test_presets():
    for pkg in PACKAGES:
        p = keymap.preset_for(pkg)
        assert p is not None and p.enabled and len(p.bindings) == 5
    assert keymap.preset_for("com.example.game") is None
    assert keymap.preset_for("com.ss.android.ugc.trill").preset == "TikTok"
    assert keymap.preset_for("com.zhiliaoapp.musically").preset == "TikTok"
    assert keymap.preset_for("com.instagram.android").preset == "Instagram"
    yt = keymap.preset_for("com.google.android.youtube")
    assert yt.preset == "YouTube"
    down = yt.bindings[yt.index_of(DOWN)]
    assert down.kind == "swipe" and down.at == KeyPoint(0.5, 0.7) and down.to == KeyPoint(0.5, 0.3)
    assert down.swipe_ms == 180
    up = yt.bindings[yt.index_of(UP)]
    assert up.at == KeyPoint(0.5, 0.3) and up.to == KeyPoint(0.5, 0.7)
    space = yt.bindings[yt.index_of(SPACE)]
    assert space.kind == "tap" and space.at == KeyPoint(0.5, 0.5) and space.tap_count == 1
    left = yt.bindings[yt.index_of(LEFT)]
    assert left.kind == "tap" and left.tap_count == 2 and left.at == KeyPoint(0.25, 0.5)
    right = yt.bindings[yt.index_of(RIGHT)]
    assert right.tap_count == 2 and right.at == KeyPoint(0.75, 0.5)
    # a fresh copy each time: editing one leaves the next alone
    yt.bindings.clear()
    assert len(keymap.preset_for("com.google.android.youtube").bindings) == 5


def test_store_copies_preset_then_keeps_edits(tmp_path):
    pkg = "com.instagram.android"
    path = keymap.keymap_file(pkg, tmp_path)
    assert path == os.path.join(str(tmp_path), pkg + ".json")
    m = keymap.load(pkg, tmp_path)
    assert m.preset == "Instagram"
    assert os.path.exists(path)                                 # copied on first use, as the Mac does
    m.bindings.clear()
    m.enabled = False
    keymap.save(m, pkg, tmp_path)
    again = keymap.load(pkg, tmp_path)
    assert again.bindings == [] and not again.enabled          # the edit, not the preset again
    # Reset to Preset: the keys back, the switch kept
    assert again.reset_to_preset(pkg)
    assert len(again.bindings) == 5 and not again.enabled and again.preset == "Instagram"
    again.clear()
    assert again.bindings == [] and again.preset == "Instagram"
    assert not Keymap().reset_to_preset("com.example.game")


def test_store_default_folder(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    assert keymap.keys_dir() == os.path.join(str(tmp_path), "kite", "phone", "keys")
    monkeypatch.delenv("XDG_STATE_HOME")
    monkeypatch.setenv("HOME", "/home/someone")
    assert keymap.keys_dir() == "/home/someone/.local/state/kite/phone/keys"


def test_store_other_apps_and_bad_names(tmp_path):
    fresh = keymap.load("com.example.none", tmp_path)
    assert fresh.bindings == [] and fresh.enabled and fresh.preset is None
    assert not os.path.exists(keymap.keymap_file("com.example.none", tmp_path))   # nothing to copy
    assert keymap.keymap_file("../etc/passwd", tmp_path) is None
    assert keymap.keymap_file("a/b", tmp_path) is None
    assert keymap.keymap_file("", tmp_path) is None
    assert keymap.keymap_file(".hidden", tmp_path) is None
    assert keymap.keymap_file(keymap.SCREEN_KEY, tmp_path) is not None
    try:
        keymap.save(Keymap(), "no/slashes", tmp_path)
        assert False, "saved under a bad name"
    except ValueError:
        pass
    # a broken file: the preset again (and written over it, as the Mac does)
    pkg = "com.google.android.youtube"
    with open(keymap.keymap_file(pkg, tmp_path), "w") as f:
        f.write("{broken")
    assert keymap.load(pkg, tmp_path).preset == "YouTube"


def test_switch_is_remembered_per_app(tmp_path):
    pkg = "com.ss.android.ugc.trill"
    m = keymap.set_enabled(pkg, False, tmp_path)
    assert not m.enabled and len(m.bindings) == 5
    assert not keymap.load(pkg, tmp_path).enabled
    assert keymap.load("com.zhiliaoapp.musically", tmp_path).enabled      # the other app's own
    assert keymap.set_enabled(pkg, True, tmp_path).enabled


def test_put_replaces_keys():
    m = Keymap(bindings=[Binding.tap(A, (0.1, 0.1)), Binding.joystick([W, 33, 34, 35], (0.5, 0.5), 0.1)])
    removed = m.put(Binding.swipe(A, (0, 0), (1, 1)))
    assert len(removed) == 1 and removed[0].kind == "tap"
    assert len(m.bindings) == 2 and m.bindings[1].kind == "swipe"
    # a joystick that loses a key goes as a whole
    gone = m.put(Binding.hold(33, (0.2, 0.2)))
    assert gone[0].kind == "joystick"
    assert [b.kind for b in m.bindings] == ["swipe", "hold"]
    # changing a binding's own key keeps its place
    b = Binding.swipe(47, (0, 0), (1, 1))
    assert m.put(b, replacing=0) == []
    assert m.bindings[0].keys == [47] and len(m.bindings) == 2


def test_key_names():
    assert keymap.label(SPACE) == "Space"
    assert keymap.label(W) == "W"
    assert keymap.label(DOWN) == "↓"
    assert keymap.key_name(DOWN) == "Down"
    assert keymap.label(59) == "F1" and keymap.label(88) == "F12"
    assert keymap.label(240) == "#240"
    assert keymap.is_mappable(2)                                # 1
    assert keymap.is_mappable(72)                               # Pad 8
    assert not keymap.is_mappable(keymap.KEY_ESC)
    assert not keymap.is_mappable(28)                           # Return
    assert not keymap.is_mappable(29)                           # Left Ctrl
    for code, name in keymap.NAMES.items():
        assert keymap.evdev_from_name(name) == code
    assert keymap.evdev_from_name("space") == SPACE
    assert keymap.evdev_from_name("Nope") is None


def test_evdev_from_gtk_hardware_keycode():
    assert keymap.evdev_from_gtk_hardware_keycode(65) == SPACE
    assert keymap.evdev_from_gtk_hardware_keycode(25) == W
    assert keymap.evdev_from_gtk_hardware_keycode(116) == DOWN
    assert keymap.evdev_from_gtk_hardware_keycode(111) == UP
    assert keymap.evdev_from_gtk_hardware_keycode(3) is None


# ------------------------------------------------------------- the planner --
def test_tap():
    p = KeyPlanner(full_map())
    taken, steps = p.key_down(T)
    assert taken
    assert steps == [TouchStep(0, "down", 0x1000, 0.5, 0.5), TouchStep(40, "up", 0x1000, 0.5, 0.5)]
    assert p.key_down(T, repeat=True) == (True, [])             # repeats do nothing
    assert p.key_down(T) == (True, [])                          # nor an unflagged one (auto-repeat)
    assert p.key_up(T) == (True, [])
    assert p.key_up(T) == (False, [])                           # not ours any more


def test_double_tap():
    p = KeyPlanner(full_map())
    _, steps = p.key_down(LEFT)
    assert [s.delay_ms for s in steps] == [0, 40, 120, 160]
    assert [s.action for s in steps] == ["down", "up", "down", "up"]
    assert {s.pointer_id for s in steps} == {0x1005}


def test_swipe():
    p = KeyPlanner(full_map())
    _, steps = p.key_down(DOWN)
    assert steps[0] == TouchStep(0, "down", 0x1001, 0.5, 0.7)
    assert steps[-1] == TouchStep(180, "up", 0x1001, 0.5, 0.3)
    moves = [s for s in steps if s.action == "move"]
    assert len(moves) == 180 // 16
    assert close(moves[-1].y, 0.3) and moves[-1].delay_ms == 180
    for a, b in zip(moves, moves[1:]):                          # about 16 ms apart, one way
        assert 15 <= b.delay_ms - a.delay_ms <= 17
        assert b.y < a.y


def test_hold():
    p = KeyPlanner(full_map())
    assert p.key_down(H)[1] == [TouchStep(0, "down", 0x1002, 0.8, 0.8)]
    assert p.key_down(H, repeat=True)[1] == []
    assert p.key_down(H)[1] == []                               # auto-repeat: no second down
    assert p.key_up(H)[1] == [TouchStep(0, "up", 0x1002, 0.8, 0.8)]


def test_joystick_and_diagonals():
    p = KeyPlanner(full_map())
    ptr = 0x1003
    # W: down at the centre, then up by the radius (portrait 1:2 picture: y fraction is half the x one)
    _, up = p.key_down(W, aspect=0.5)
    assert len(up) == 2
    assert up[0] == TouchStep(0, "down", ptr, 0.25, 0.75)
    assert up[1].action == "move" and up[1].delay_ms == 16
    assert close(up[1].x, 0.25) and close(up[1].y, 0.75 - 0.05)
    # W+D: a diagonal on the circle, same finger, no new down
    _, diag = p.key_down(D, aspect=0.5)
    assert len(diag) == 1 and diag[0].action == "move" and diag[0].pointer_id == ptr
    k = 1 / 2 ** 0.5
    assert close(diag[0].x, 0.25 + 0.1 * k) and close(diag[0].y, 0.75 - 0.05 * k)
    # let go of W: straight right
    _, right = p.key_up(W, aspect=0.5)
    assert close(right[0].x, 0.35) and close(right[0].y, 0.75)
    # A as well: left and right cancel out, the finger back at the centre but still down
    assert p.key_down(A, aspect=0.5)[1] == [TouchStep(0, "move", ptr, 0.25, 0.75)]
    p.key_up(A, aspect=0.5)
    # all let go: back to the centre and up
    assert p.key_up(D, aspect=0.5)[1] == [TouchStep(0, "move", ptr, 0.25, 0.75),
                                          TouchStep(16, "up", ptr, 0.25, 0.75)]


def test_stick_point_landscape():
    # landscape 2:1: the radius is a fraction of the height; x moves half as far as a fraction
    x, y = keyplan.stick_point(0.5, 0.5, 0.2, {3}, 2)
    assert close(x, 0.6) and close(y, 0.5)
    _, y = keyplan.stick_point(0.5, 0.5, 0.2, {2}, 2)
    assert close(y, 0.7)
    assert keyplan.stick_point(0.5, 0.5, 0.2, {2}, float("nan")) == (0.5, 0.7)    # unknown shape: square


def test_macro_timing_and_no_restart_while_playing():
    p = KeyPlanner(full_map())
    _, steps = p.key_down(M)
    assert p.macro_index(M) == 4 and p.macro_index(T) is None
    assert [s.delay_ms for s in steps] == [0, 300, 900, 950]
    assert all(s.pointer_id == 0x1004 for s in steps)
    p.key_up(M)
    assert p.key_down(M) == (True, [])                          # pressed again while it plays: ignored, taken
    p.key_up(M)
    p.macro_finished(4)
    assert len(p.key_down(M)[1]) == 4


def test_fall_through_when_off_unmapped_or_with_modifiers():
    off = full_map()
    off.enabled = False
    p = KeyPlanner(off)
    assert not p.active
    assert p.key_down(T) == (False, [])
    assert p.key_up(T) == (False, [])

    q = KeyPlanner(full_map())
    assert q.key_down(E) == (False, [])                         # E: not mapped
    assert q.key_down(T, keyplan.CONTROL) == (False, [])        # Ctrl: the app's, or the compositor's
    assert q.key_down(DOWN, keyplan.CONTROL) == (False, [])     # Ctrl+Down: KiteOS's wheel step
    assert q.key_down(T, keyplan.ALT) == (False, [])
    assert q.key_down(T, keyplan.MOD5) == (False, [])           # AltGr
    assert q.key_down(T, keyplan.SUPER | keyplan.MOD4) == (False, [])
    assert q.key_down(T, keyplan.MOD4) == (False, [])
    assert KeyPlanner(Keymap()).key_down(T) == (False, [])      # nothing mapped

    # a repeat of a key held from before mapping came on: taken, nothing played, its up not ours
    assert q.key_down(H, repeat=True) == (True, [])
    assert q.key_up(H) == (False, [])


def test_shift_and_locks_are_ignored():
    p = KeyPlanner(full_map())
    lock, numlock = 1 << 1, 1 << 4
    taken, steps = p.key_down(W, keyplan.SHIFT | lock | numlock)
    assert taken and steps[0].action == "down"
    # Ctrl pressed while W is held: W's own repeats and its up are still ours
    assert p.key_down(W, keyplan.CONTROL) == (True, [])
    assert p.key_up(W)[0]


def test_release_all_forgets_held_keys():
    p = KeyPlanner(full_map())
    p.key_down(H)
    p.key_down(W)
    p.key_down(M)
    p.key_down(T)
    ups = p.release_all()
    # the fingers the planner keeps down: the hold's and the joystick's (at its centre)
    assert ups == [TouchStep(0, "up", 0x1002, 0.8, 0.8), TouchStep(0, "up", 0x1003, 0.25, 0.75)]
    assert not p.down and not p.playing
    assert p.key_up(H) == (False, [])
    assert p.release_all() == []
    # the joystick starts afresh with a down
    assert p.key_down(W)[1][0].action == "down"
    # a new keymap lets go too
    assert p.set_keymap(Keymap()) == [TouchStep(0, "up", 0x1003, 0.25, 0.75)]
    assert not p.active


# -------------------------------------------------------------- the player --
class Rig:
    def __init__(self):
        self.sent = []
        self.pending = []
        self.size = (1000, 2000)
        self.finished = []
        self.player = keyplan.TouchPlayer(self.sent.append, lambda: self.size,
                                          lambda ms, work: self.pending.append((ms, work)))
        self.player.on_macro_finished = self.finished.append

    def run_pending(self):
        work = sorted(self.pending, key=lambda w: w[0])
        self.pending = []
        for _, w in work:
            w()


def touch(msg):
    """(action, pointer, x, y, pressure) of an INJECT_TOUCH_EVENT."""
    t, action, pointer, x, y, w, h, pressure = struct.unpack(">BBQiiHHH", msg[:24])
    assert t == control.TYPE_INJECT_TOUCH_EVENT
    return action, pointer, x, y, pressure


def test_tap_is_sent_on_time():
    r = Rig()
    p = KeyPlanner(full_map())
    r.player.run(p.key_down(T)[1])
    assert len(r.sent) == 1                                     # the down now
    assert [ms for ms, _ in r.pending] == [40]                  # the up in 40 ms
    r.run_pending()
    t = [touch(m) for m in r.sent]
    assert [a for a, *_ in t] == [MotionAction.DOWN, MotionAction.UP]
    assert t[0][1:4] == (0x1000, 500, 1000)
    assert r.sent[0] == control.inject_touch(MotionAction.DOWN, 0x1000, Position(500, 1000, 1000, 2000), 1.0)
    assert t[1][4] == 0                                         # no pressure on the up


def test_fractions_map_to_the_current_frame_size():
    r = Rig()
    r.player.run([TouchStep(0, "down", 0x1002, 0.5, 0.5)])
    r.size = (2000, 1000)                                       # turned round while held
    r.player.run([TouchStep(0, "up", 0x1002, 0.5, 0.5)])
    assert r.sent[1] == control.inject_touch(MotionAction.UP, 0x1002, Position(1000, 500, 2000, 1000), 0.0)
    # the far edge stays inside the frame
    assert keyplan.frame_position(1, 1, 1080, 2400) == Position(1079, 2399, 1080, 2400)
    assert keyplan.frame_position(0.5, 0.5, 0, 0) is None
    # before the first frame nothing is sent, but the finger is still counted
    r2 = Rig()
    r2.size = (0, 0)
    r2.player.run([TouchStep(0, "down", 0x1000, 0.5, 0.5)])
    assert r2.sent == [] and 0x1000 in r2.player.fingers


def test_release_all_lets_go_and_cancels_the_rest():
    r = Rig()
    r.player.run([TouchStep(0, "down", 0x1002, 0.8, 0.8)])
    r.player.run(keyplan._swipe(0x1001, KeyPoint(0.5, 0.7), KeyPoint(0.5, 0.3), 180))
    assert set(r.player.fingers) == {0x1001, 0x1002}
    r.sent.clear()
    ups = r.player.release_all()
    assert {u.pointer_id for u in ups} == {0x1001, 0x1002} and all(u.action == "up" for u in ups)
    sent = [touch(m) for m in r.sent]
    assert len(sent) == 2 and all(a == MotionAction.UP for a, *_ in sent)
    assert r.player.fingers == {}
    r.sent.clear()
    r.run_pending()                                             # the swipe's rest is dropped
    assert r.sent == []


def test_a_new_down_on_a_held_finger_lets_go_first():
    r = Rig()
    r.player.run([TouchStep(0, "down", 0x1000, 0.1, 0.1)])
    r.player.run([TouchStep(0, "down", 0x1000, 0.2, 0.2)])
    assert [touch(m)[0] for m in r.sent] == [MotionAction.DOWN, MotionAction.UP, MotionAction.DOWN]
    # separate fingers do not disturb each other, nor the mouse
    r.player.run([TouchStep(0, "down", 0x1003, 0.3, 0.3)])
    assert [touch(m)[1] for m in r.sent] == [0x1000, 0x1000, 0x1000, 0x1003]
    assert control.POINTER_ID_MOUSE not in [touch(m)[1] for m in r.sent]


def test_macro_reports_its_end():
    r = Rig()
    p = KeyPlanner(full_map())
    _, steps = p.key_down(M)
    r.player.run(steps, macro=p.macro_index(M))
    assert [ms for ms, _ in r.pending] == [300, 900, 950]
    assert r.finished == []
    r.run_pending()
    assert r.finished == [4]
    assert [touch(m)[0] for m in r.sent] == [MotionAction.DOWN, MotionAction.UP, MotionAction.DOWN, MotionAction.UP]


def test_key_mapper_for_the_window():
    sent, pending = [], []
    size = [1000, 2000]
    km = keyplan.KeyMapper(sent.append, lambda: tuple(size), lambda ms, work: pending.append((ms, work)),
                           keymap.preset_for("com.ss.android.ugc.trill"))
    assert km.active
    assert not km.key_down(E)                                   # unmapped: the app's
    assert not km.key_down(DOWN, keyplan.CONTROL)
    assert km.key_down(DOWN)                                    # next video: a swipe
    assert len(sent) == 1 and touch(sent[0])[:4] == (MotionAction.DOWN, 0x1000, 500, 1400)
    assert km.key_down(DOWN) and len(sent) == 1                 # auto-repeat: nothing more
    assert km.key_up(DOWN)
    assert not km.key_up(DOWN)
    # focus lost mid-swipe: the finger goes up, the rest is dropped
    km.release_all()
    assert touch(sent[-1])[:2] == (MotionAction.UP, 0x1000)
    n = len(sent)
    for _, w in pending:
        w()
    assert len(sent) == n and km.player.fingers == {}
    # a macro's end reaches the planner
    m = full_map()
    km.set_keymap(m)
    pending.clear()
    assert km.key_down(M)
    assert km.planner.playing == {4}
    for _, w in sorted(pending, key=lambda x: x[0]):
        w()
    assert km.planner.playing == set()
    # a joystick in a landscape picture: the aspect comes from the frame
    size[:] = [2000, 1000]
    pending.clear()
    km.key_down(D)
    for _, w in pending:
        w()
    _, ptr, x, y, _ = touch(sent[-1])
    assert ptr == 0x1003 and x == int((0.25 + 0.1 / 2) * 2000) and y == 750
    # switched off: nothing taken, fingers let go
    off = Keymap(enabled=False, bindings=m.bindings)
    km.set_keymap(off)
    assert touch(sent[-1])[:2] == (MotionAction.UP, 0x1003)
    assert not km.active and not km.key_down(T)
