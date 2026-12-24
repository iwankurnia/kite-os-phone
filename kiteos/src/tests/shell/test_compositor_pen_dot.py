"""kite-wayfire 0.5.38: kite-pen-dot, a dot for the pointer while a pen is in
use, everywhere (owner, 2026-12-19). The rules and the picture are checked by
compiling compositor/kite-wayfire/tests/pen-dot.cpp when a compiler is there;
the rest reads the sources. No screen, no compositor."""
import importlib.machinery
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
SRC = os.path.join(REPO, "compositor", "kite-wayfire")
CPP = os.path.join(SRC, "src", "kite-pen-dot.cpp")
KITE_SHELL = os.path.join(REPO, "packages", "kite-shell")


def read(*path):
    with open(os.path.join(*path), encoding="utf-8") as f:
        return f.read()


def shell_config():
    path = os.path.join(KITE_SHELL, "usr", "bin", "kite-shell-config")
    loader = importlib.machinery.SourceFileLoader("kite_shell_config_pen_dot", path)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    keep, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = keep
    return module


def plugins_with(files):
    """The plug-ins kite-shell-config lists when these .so files are installed,
    from the shell's own base list."""
    base = re.search(r"^plugins = (.*)$", read(KITE_SHELL, "usr", "share", "kite", "shell", "wayfire.ini"), re.M)
    old = os.environ.get("KITE_WAYFIRE_PLUGINS")
    with tempfile.TemporaryDirectory() as folder:
        for name in files:
            open(os.path.join(folder, "lib%s.so" % name), "w").close()
        os.environ["KITE_WAYFIRE_PLUGINS"] = folder
        try:
            config = shell_config().own_plugins({"core": {"plugins": base.group(1)}})
        finally:
            if old is None:
                del os.environ["KITE_WAYFIRE_PLUGINS"]
            else:
                os.environ["KITE_WAYFIRE_PLUGINS"] = old
    return config["core"]["plugins"].split()


def test_loaded_once_when_installed_and_only_then():
    assert plugins_with(["kite-pen-dot", "kite-touch"]).count("kite-pen-dot") == 1
    assert "kite-pen-dot" not in plugins_with(["kite-touch"])


def test_after_kite_touch_and_before_kite_hang():
    names = plugins_with(["kite-touch", "kite-edge", "kite-pen-dot", "kite-hang"])
    assert names.index("kite-touch") < names.index("kite-pen-dot") < names.index("kite-hang")
    assert names.index("kite-touch") + 1 == names.index("kite-edge")    # kite-edge keeps its place


def test_the_rules_and_the_picture():
    gxx = shutil.which("g++")
    if gxx:
        with tempfile.TemporaryDirectory() as folder:
            out = os.path.join(folder, "pen-dot")
            subprocess.run([gxx, "-std=c++17", "-o", out, os.path.join(SRC, "tests", "pen-dot.cpp")], check=True)
            assert subprocess.run([out]).returncode == 0
    rules = read(SRC, "src", "kite-pen-dot-state.hpp")
    assert "{2.0, 3.0, 1.0, 1.0, 1.0, 0.9}" in rules      # the pen: 6 px, a light ring
    assert "drawn_size(n, s) != n" in rules               # never resampled (sharp at 125 %)


def test_holds_the_cursor_and_draws_nothing_itself():
    code = re.sub(r"//.*", "", read(CPP))
    # a hiding reference keeps every other cursor picture out, given back once
    assert code.count("core.hide_cursor()") == 1 and code.count("core.unhide_cursor()") == 1
    # the dot is the cursor's own picture: no render instance, no damage, no timer
    assert "wlr_cursor_set_buffer(cursor, it->second.first" in code
    assert "wl_timer" not in code and "damage(" not in code and "render_instance_t" not in code
    # the C header without extern "C" (a mangled wlr_buffer_init does not load)
    assert re.search(r'extern "C"\s*\{\s*#include <wlr/interfaces/wlr_buffer.h>', code)
    # the shield: up before Wayfire gives the pointer back, down with a look on a mouse event
    assert "WLR_TABLET_TOOL_PROXIMITY_OUT" in code and "update_flag::INPUT_STATE" in code
    assert "touch::standing_aside()" in code
    # pictures freed in fini, after the dot is off the cursor
    fini = code[code.index("void fini()"):code.index("bool is_unloadable()")]
    assert fini.index("apply(state.reset())") < fini.index("wlr_buffer_drop")


def test_built_described_and_required():
    meson = read(SRC, "meson.build")
    assert "'kite-pen-dot'" in meson and "test('pen-dot'" in meson
    plugin = ET.parse(os.path.join(SRC, "metadata", "kite-pen-dot.xml")).getroot().find("plugin")
    assert plugin.get("name") == "kite-pen-dot"
    option = plugin.find("option")
    assert option.get("name") == "enabled" and option.find("default").text == "true"
    version = tuple(map(int, re.search(r"version: '([\d.]+)'", meson).group(1).split(".")))
    wants = re.search(r"kite-wayfire-plugins \(>= ([\d.]+)\)", read(KITE_SHELL, "DEBIAN", "control")).group(1)
    assert version >= tuple(map(int, wants.split("."))) >= (0, 5, 38)


def test_the_pen_works_in_task_view_as_a_finger_does():
    """kite-overview 0.5.41: Wayfire gives a pen to apps only, so Task view takes the tip itself. Finger and pen go
    through the same three functions while a tip is down on Task view. A pen near the screen points as the mouse does, or
    the X on a window and on a desktop's thumbnail would never show for it. Shut, a pen's event costs a comparison."""
    code = re.sub(r"//.*", "", read(SRC, "src", "kite-overview.cpp"))
    for step in ("taken_down(", "taken_motion(", "taken_up("):
        assert code.count(step) >= 3, step          # its definition, a finger's call, the pen's
    for signal in ("on_pen_tip", "on_pen_axis", "on_pen_proximity"):
        assert "core.connect(&%s)" % signal in code
        assert "(wf::signal::connection_base_t*)&%s" % signal in code      # let go again in fini
    assert "(phase != SHUT) && !touch_ids.count(PEN)" in code
    axis = code[code.index("on_pen_axis ="):code.index("on_pen_proximity =")]
    assert axis.index("(phase == SHUT)") < axis.index("in_layout(")
    assert axis.index("if (touch_ids.count(PEN))") < axis.index("taken_motion(PEN") < axis.index("pen_over(at);")
    assert "pointer_moved_to(*s" in axis[axis.index("void pen_over("):]
