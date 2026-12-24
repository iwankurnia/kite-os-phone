"""The screen turns with an animation (owner, 2026-12-10: "smooth animation",
turn and fade): the shell asks the compositor plug-in kite-rotate to copy the
picture just before it turns the screen."""
import os
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
SHELL = os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "shell")
SRC = os.path.join(ROOT, "compositor", "kite-wayfire")
sys.path.insert(0, SHELL)
from kiteshell import shellconf, tablet, wf  # noqa: E402


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()


def test_prepare_asks_the_plugin_unless_motion_is_reduced(monkeypatch):
    asked = []
    monkeypatch.setattr(shellconf, "get_bool", lambda key, default=False: False)
    monkeypatch.setattr(wf, "call", lambda method, data=None, timeout=2.0: asked.append((method, data))
                        or {"result": "ok"})
    assert tablet.Screen.prepare_turn("eDP-1") is True
    assert asked == [("kite-rotate/prepare", {"output": "eDP-1"})]
    monkeypatch.setattr(shellconf, "get_bool", lambda key, default=False: key == "reduce_motion")
    assert tablet.Screen.prepare_turn("eDP-1") is False and len(asked) == 1   # Reduce motion: no call


def test_no_plugin_turns_at_once(monkeypatch):
    monkeypatch.setattr(shellconf, "get_bool", lambda key, default=False: False)

    def refuse(method, data=None, timeout=2.0):
        raise wf.Error("kite-rotate/prepare: No such method")
    monkeypatch.setattr(wf, "call", refuse)
    assert tablet.Screen.prepare_turn("eDP-1") is False


def test_rotate_waits_for_the_copy_only_when_the_plugin_took_it(monkeypatch, tmp_path):
    screen = tablet.Screen()
    turned, timers = [], []
    monkeypatch.setattr(screen, "builtin", lambda: "eDP-1")
    monkeypatch.setattr(tablet, "read_state", lambda path=None: {"name": "eDP-1", "had": None, "mapped": []})
    monkeypatch.setattr(screen, "set_transform", lambda name, t: turned.append((name, t)))
    import gi.repository
    from gi.repository import GLib
    monkeypatch.setattr(GLib, "timeout_add", lambda ms, fn, *a: timers.append((ms, fn)) or 1)
    monkeypatch.setattr(tablet.Screen, "prepare_turn", staticmethod(lambda name: True))
    screen.rotate("90")
    assert turned == [] and timers and timers[0][0] == tablet.TURN_WAIT_MS
    timers[0][1]()
    assert turned == [("eDP-1", "90")]
    monkeypatch.setattr(tablet.Screen, "prepare_turn", staticmethod(lambda name: False))
    screen.rotate("normal")
    assert turned[-1] == ("eDP-1", "normal") and len(timers) == 1           # at once


def test_the_plugin_is_built_described_and_loaded_beside_ipc():
    meson = read(SRC, "meson.build")
    assert "'kite-edge', 'kite-rotate'," in meson                          # the IPC group (nlohmann)
    assert "test('turn', turn)" in meson
    plugin = ET.parse(os.path.join(SRC, "metadata", "kite-rotate.xml")).getroot().find("plugin")
    assert plugin.get("name") == "kite-rotate"
    options = {o.get("name"): o.find("default").text for o in plugin.findall("option")}
    assert options == {"duration": "350", "direction": "1", "invert_y": "false"}
    config = read(ROOT, "packages", "kite-shell", "usr", "bin", "kite-shell-config")
    assert '("kite-rotate", "ipc")' in config


def test_the_plugin_copies_first_and_turns_only_on_a_transform_change():
    code = read(SRC, "src", "kite-rotate.cpp")
    assert 'ipc->register_method("kite-rotate/prepare", prepare);' in code
    assert "wf::OUTPUT_TRANSFORM_CHANGE" in code and "turn::degrees(from, ev->state.transform)" in code
    assert "FORGET_MS" in code                                             # a prepare with no turn is dropped
    assert "set_redraw_always(true); // only while it turns" in code       # battery: frames only during the turn
    hook = code[code.index("wf::post_hook_t render_hook"):]
    assert hook.index("if (capture)") < hook.index("turn::at(")


def test_options_are_read_safely():
    """A plug-in added to a running session knows none of its options (Wayfire
    reads metadata at start); an option_wrapper_t then throws and took the
    session down (2026-12-10). Options are read with a default instead."""
    code = read(SRC, "src", "kite-rotate.cpp")
    assert "wf::option_wrapper_t<" not in code
    assert 'option<int>("kite-rotate/duration", 350)' in code
