"""The Keyboard tile's setting and the shell side of the on-screen keyboard
(kiteshell/osk.py, kite-shell-config's plug-in rule). No display."""
import importlib.machinery
import importlib.util
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell")
BIN = os.path.join(ROOT, "usr", "bin")
FOLDER = os.path.join(ROOT, "usr", "lib", "kite", "shell", "kiteshell")
sys.path.insert(0, os.path.join(ROOT, "usr", "lib", "kite", "shell"))
from kiteshell import app, osk, shellconf  # noqa: E402


def load_config(monkeypatch, tmp_path, osk_installed=True, plugin_installed=True):
    plugins = tmp_path / "usr" / "lib" / "x86_64-linux-gnu" / "wayfire"
    plugins.mkdir(parents=True)
    if plugin_installed:
        (plugins / "libinput-method-v1.so").write_bytes(b"")
    monkeypatch.setenv("KITE_WAYFIRE_PLUGINS", str(plugins))
    program = tmp_path / "kite-osk"
    if osk_installed:
        program.write_text("#!/bin/sh\n")
        program.chmod(0o755)
    monkeypatch.setenv("KITE_OSK_BIN", str(program))
    loader = importlib.machinery.SourceFileLoader("kite_shell_config_osk", os.path.join(BIN, "kite-shell-config"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def test_registered_as_a_shell_module_after_the_first_two():
    assert "osk" in app.MODULES and "osk" not in app.FIRST


def test_setting_is_off_by_default_and_reads_true_values():
    assert osk.chosen({}) is False
    assert osk.chosen({"osk": "false"}) is False
    for value in ("true", "True", "1", "yes", "on"):
        assert osk.chosen({"osk": value}) is True
    assert osk.chosen(shellconf.parse("[kite-shell]\nosk = true\n")) is True
    assert osk.chosen(shellconf.parse("[other]\nosk = true\n")) is False


def test_commands_give_the_value_to_write():
    assert osk.next_value("toggle", False) == "true"
    assert osk.next_value("toggle", True) == "false"
    assert osk.next_value("on", True) == "true"
    assert osk.next_value("off", False) == "false"
    assert osk.next_value("sideways", False) is None


def test_wanted_follows_the_tile_alone_until_a_condition_is_set():
    on, off = {"osk": "true"}, {"osk": "false"}
    assert osk.wanted(on, {}) is True and osk.wanted(off, {}) is False
    # tablet mode (2026-12-04): the keyboard is on whatever the tile says,
    # until it is clicked off in tablet mode; laptop mode is the tile alone
    assert osk.wanted(on, {"tablet": True}) is True
    assert osk.wanted(off, {"tablet": True}) is True
    assert osk.wanted(on, {"tablet": True}, dismissed=True) is False
    assert osk.wanted(on, {"tablet": False}) is True
    assert osk.wanted(off, {"tablet": False}) is False
    # any other named condition is still an extra "and"
    assert osk.wanted(on, {"other": False}) is False
    assert osk.wanted(off, {"tablet": True, "other": False}) is False
    osk._conditions.clear()


def test_a_keyboard_that_keeps_dying_is_given_up_on():
    b = osk.Backoff(limit=3, window=60)
    assert [b.allow(t) for t in (0, 1, 2)] == [True, True, True]
    assert b.allow(3) is False
    assert b.allow(61.5) is True                        # the window has moved on


def test_the_tile_is_in_quick_settings_and_switches_the_setting():
    code = open(os.path.join(FOLDER, "quick.py"), encoding="utf-8").read()
    assert "Tile(osk.TITLE, self.toggle_osk)" in code
    assert "self.osk.set(osk.ICON, osk.TITLE, osk.is_on())" in code
    assert '"osk" in keys' in code
    assert osk.TITLE == "Keyboard" and osk.TOOLTIP == "On-screen keyboard"


def test_input_method_plugin_is_loaded_when_kite_osk_is_installed(monkeypatch, tmp_path):
    config = load_config(monkeypatch, tmp_path)
    out = config.osk_plugin({"core": {"plugins": "ipc move"}}, {})
    assert out["core"]["plugins"].split() == ["ipc", "move", "input-method-v1"]
    again = config.osk_plugin(out, {})
    assert again["core"]["plugins"].split().count("input-method-v1") == 1


def test_input_method_plugin_is_left_out_without_kite_osk_or_the_plugin(monkeypatch, tmp_path):
    config = load_config(monkeypatch, tmp_path, osk_installed=False)
    out = config.osk_plugin({"core": {"plugins": "ipc input-method-v1"}}, {})
    assert "input-method-v1" not in out["core"]["plugins"].split()
    other = tmp_path / "second"
    other.mkdir()
    config = load_config(monkeypatch, other, plugin_installed=False)
    assert "input-method-v1" not in config.osk_plugin({"core": {"plugins": "ipc"}}, {})["core"]["plugins"].split()


def test_nothing_in_the_keyboard_polls():
    for name in ("osk.py", "oskview.py", "oskwl.py", "oskmodel.py"):
        code = open(os.path.join(FOLDER, name), encoding="utf-8").read()
        assert "timeout_add_seconds" not in code, name
        # two one-shot idles, never repeating: osk.py first_look (a shell that
        # restarts while the keyboard is up) and oskview.py later() (runs a
        # compositor event once, `call() and False`); nothing else uses idle_add
        assert code.count("idle_add") == (1 if name in ("osk.py", "oskview.py") else 0), name
    view = open(os.path.join(FOLDER, "oskview.py"), encoding="utf-8").read()
    # the only timers: held-key repeat (delay + tick, only while a key is held), the
    # warm-up end, the flush, the start-up grace and the pause before the closing
    # slide (all one-shot); the field-to-field hide debounce went with the
    # automatic hiding (owner, 2026-12-10)
    assert view.count("GLib.timeout_add(") == 6


def test_nothing_runs_without_a_touch_screen_and_the_watch_follows_automatic():
    code = open(os.path.join(FOLDER, "tablet.py"), encoding="utf-8").read()
    # one early return before any watch when there is no touch screen, tablet or sensor
    assert "if not (accel or switches or fallback or self.touch):" in code
    assert "want = self.touch and osk.auto_chosen(" in code


def test_grab_is_wired_in_the_client_and_forwards_both_kinds_of_event():
    from kiteshell import oskwl
    ctx = oskwl.INTERFACES["zwp_input_method_context_v1"][1]
    assert ctx[oskwl.CTX_GRAB_KEYBOARD][:2] == ("grab_keyboard", "n")
    assert ctx[oskwl.CTX_KEY][:2] == ("key", "uuuu") and ctx[oskwl.CTX_MODIFIERS][:2] == ("modifiers", "uuuuu")
    code = open(os.path.join(FOLDER, "oskview.py"), encoding="utf-8").read()
    assert "client.on_physical_key = keyboard.hide_key" in code


def test_an_open_card_is_told_when_the_keyboard_takes_its_room(monkeypatch):
    from kiteshell import autohide
    told = []
    monkeypatch.setattr(autohide, "taken_changed", [lambda: told.append(autohide.taken())])
    monkeypatch.setattr(autohide, "KEYBOARD", 0)
    autohide.set_keyboard(225)
    autohide.set_keyboard(225)
    autohide.set_keyboard(0)
    assert told == [autohide.HEIGHT + 225, autohide.HEIGHT]
