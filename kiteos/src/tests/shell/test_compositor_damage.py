"""kite-wayfire 0.5.36: kite-damage, only the part of a window that changed is
copied to the graphics chip (2026-12-17: DBeaver's rows, tabs and buttons went
blank under the pointer). The rule is checked by compiling
compositor/kite-wayfire/tests/damage-rule.cpp when a compiler is there; the
rest reads the sources. No screen, no compositor."""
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
CPP = os.path.join(SRC, "src", "kite-damage.cpp")
KITE_SHELL = os.path.join(REPO, "packages", "kite-shell")


def read(*path):
    with open(os.path.join(*path), encoding="utf-8") as f:
        return f.read()


def shell_config():
    path = os.path.join(KITE_SHELL, "usr", "bin", "kite-shell-config")
    loader = importlib.machinery.SourceFileLoader("kite_shell_config_damage", path)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    keep, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = keep
    return module


def plugins_with(files):
    """The plug-ins kite-shell-config lists when these .so files are installed."""
    old = os.environ.get("KITE_WAYFIRE_PLUGINS")
    with tempfile.TemporaryDirectory() as folder:
        for name in files:
            open(os.path.join(folder, "lib%s.so" % name), "w").close()
        os.environ["KITE_WAYFIRE_PLUGINS"] = folder
        try:
            config = shell_config().own_plugins({"core": {"plugins": "animate ipc ipc-rules move"}})
        finally:
            if old is None:
                del os.environ["KITE_WAYFIRE_PLUGINS"]
            else:
                os.environ["KITE_WAYFIRE_PLUGINS"] = old
    return config["core"]["plugins"].split()


def test_loaded_once_when_installed_and_only_then():
    assert plugins_with(["kite-damage"]).count("kite-damage") == 1
    assert "kite-damage" not in plugins_with([])


def test_the_rule():
    gxx = shutil.which("g++")
    if gxx:
        with tempfile.TemporaryDirectory() as folder:
            out = os.path.join(folder, "rule")
            subprocess.run([gxx, "-std=c++17", "-o", out, os.path.join(SRC, "tests", "damage-rule.cpp")], check=True)
            assert subprocess.run([out]).returncode == 0
    rule = read(SRC, "src", "kite-damage-rule.hpp")
    assert "return n_locks == 2 ? 1 : 0;" in rule


def test_set_before_the_commit_is_applied_for_views_and_the_lock_screen():
    code = re.sub(r"//.*", "", read(CPP))
    # client_commit comes before wlroots applies the commit; commit after it, too late
    assert "connect(&surface->events.client_commit)" in code
    assert "events.commit)" not in code
    assert "ignored_locks(surface->buffer->base.n_locks)" in code
    assert "get_wlr_surface()" in code and "new_subsurface" in code
    assert "flush_now(++commits)" in code and "glFlush()" in code        # nothing waits for a frame that never comes
    assert "layer::LOCK" in code and "watch_lock_screen();" in code     # no view of Wayfire's, a whole screen of pixels
    assert "wl_timer" not in code                                 # battery: nothing of its own runs


def test_built_described_and_required():
    meson = read(SRC, "meson.build")
    assert "'kite-damage'" in meson and "test('damage-rule'" in meson
    plugin = ET.parse(os.path.join(SRC, "metadata", "kite-damage.xml")).getroot().find("plugin")
    assert plugin.get("name") == "kite-damage"
    version = tuple(map(int, re.search(r"version: '([\d.]+)'", meson).group(1).split(".")))
    wants = re.search(r"kite-wayfire-plugins \(>= ([\d.]+)\)", read(KITE_SHELL, "DEBIAN", "control")).group(1)
    assert version >= tuple(map(int, wants.split("."))) >= (0, 5, 36)
