"""kite-wayfire 0.5.10: kite-drag-raise, a drag held over a window in the back
brings it to the front (as a drag over a taskbar button does,
test_taskbar_dragraise.py). The timing is checked by compiling
compositor/kite-wayfire/tests/drag-hover.cpp; the rest reads the sources.
No screen, no compositor."""
import importlib.machinery
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
SRC = os.path.join(REPO, "compositor", "kite-wayfire")
CPP = os.path.join(SRC, "src", "kite-drag-raise.cpp")
HPP = os.path.join(SRC, "src", "kite-drag-hover.hpp")
XML = os.path.join(SRC, "metadata", "kite-drag-raise.xml")
SHELL = os.path.join(REPO, "packages", "kite-shell", "usr", "lib", "kite", "shell")
BIN = os.path.join(REPO, "packages", "kite-shell", "usr", "bin")
sys.path.insert(0, SHELL)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def options():
    plugin = ET.parse(XML).getroot().find("plugin")
    return plugin, {o.get("name"): o for o in plugin.iter("option")}


def test_metadata_declares_what_the_code_reads():
    plugin, opts = options()
    assert plugin.get("name") == "kite-drag-raise"
    for name, option in opts.items():
        assert option.find("default") is not None, name
    read_by_code = set(re.findall(r'"kite-drag-raise/([a-z_]+)"', read(CPP)))
    assert read_by_code == set(opts), sorted(read_by_code ^ set(opts))
    assert "DECLARE_WAYFIRE_PLUGIN" in read(CPP)


def test_delay_matches_the_taskbar():
    from kiteshell import taskbar
    _, opts = options()
    assert int(opts["delay"].find("default").text) == taskbar.DRAG_RAISE_MS == 700
    assert int(opts["delay"].find("min").text) >= 1        # a 0 ms wl_timer would never fire


def test_meson_builds_and_tests_it():
    meson = read(os.path.join(SRC, "meson.build"))
    assert "'kite-drag-raise'" in meson
    assert "test('drag-hover'" in meson
    m = re.search(r"version: '(\d+)\.(\d+)\.(\d+)'", meson)
    assert m and tuple(int(x) for x in m.groups()) >= (0, 5, 10)
    build = read(os.path.join(REPO, "scripts", "build-compositor.sh"))
    assert "'drag-hover'" in build, "the test program must not be shipped"


def test_battery_events_only():
    """Nothing while nothing is dragged: one listener on the seat's
    start_drag; during a drag the drag's focus changes (not every motion) and
    one one-shot timer."""
    code = read(CPP)
    assert "events.start_drag" in code and "events.focus" in code and "events.destroy" in code
    assert "wl_timer<false>" in code
    assert "wl_timer<true>" not in code
    assert "post_input_event_signal" not in code, "must not run on every pointer motion"
    assert "set_redraw_always" not in code


def test_installing_into_a_running_session_does_not_abort():
    """Wayfire reads plug-in XML only at its start: kite-update installs the
    plug-in and kite-shell-config adds it to a running session's list, and an
    option_wrapper_t for an option Wayfire never read aborts the compositor
    (seen in the VM, 2026-12-03). The option is looked up and may be missing."""
    code = read(CPP)
    assert "option_wrapper_t<" not in code
    assert 'config.get_option<int>("kite-drag-raise/delay")' in code
    _, opts = options()
    default = opts["delay"].find("default").text
    assert "option->get_value()) : %s;" % default in code, "the fallback must be the XML's default"


def test_raises_without_taking_the_keyboard():
    code = read(CPP)
    assert "view_bring_to_front" in code
    for focusing in ("focus_raise_view", "seat->focus_view", "set_activated"):
        assert focusing not in code, focusing


def test_only_ordinary_windows_come_up():
    code = read(CPP)
    assert "toplevel_cast" in code and "find_topmost_parent" in code
    assert "scene::layer::WORKSPACE" in code               # not panels, the desktop, kept-above windows
    assert "minimized" in code and "is_mapped" in code


def test_timing_rules(tmp_path):
    cxx = shutil.which("g++") or shutil.which("c++")
    if not cxx:
        pytest.skip("no C++ compiler")
    exe = tmp_path / "drag-hover"
    subprocess.run([cxx, "-std=c++17", "-Wall", "-Wextra", "-Werror", "-I", os.path.join(SRC, "src"),
                    os.path.join(SRC, "tests", "drag-hover.cpp"), "-o", str(exe)], check=True)
    r = subprocess.run([str(exe)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       universal_newlines=True)
    assert r.returncode == 0, r.stdout


def test_hover_header_has_no_wayfire():
    """The timing stays testable without a compositor."""
    assert "#include <wayfire" not in read(HPP)


def test_shell_config_adds_it_when_installed(tmp_path, monkeypatch):
    plugins = tmp_path / "wayfire"
    plugins.mkdir()
    (plugins / "libkite-drag-raise.so").write_bytes(b"")
    monkeypatch.setenv("KITE_WAYFIRE_PLUGINS", str(plugins))
    loader = importlib.machinery.SourceFileLoader("kite_shell_config_dragraise",
                                                  os.path.join(BIN, "kite-shell-config"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    config = importlib.util.module_from_spec(spec)
    loader.exec_module(config)
    names = config.own_plugins({"core": {"plugins": "ipc move resize"}})["core"]["plugins"].split()
    assert names[names.index("move") + 1] == "kite-drag-raise"
    (plugins / "libkite-drag-raise.so").unlink()
    out = config.own_plugins({"core": {"plugins": "ipc move kite-drag-raise"}})
    assert "kite-drag-raise" not in out["core"]["plugins"].split()
