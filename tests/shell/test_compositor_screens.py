"""kite-screens: the windows of a screen that goes. In place of Wayfire's
preserve-output, which kept them out of reach until the same monitor was back
(tests/screens-rules.cpp has the arithmetic; the rig's runs are in HANDOFF)."""
import importlib.machinery
import importlib.util
import os
import xml.etree.ElementTree as ET

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SRC = os.path.join(ROOT, "compositor", "kite-wayfire")
STOCK = "animate autostart decoration grid ipc ipc-rules move place preserve-output resize scale"


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()


@pytest.fixture
def plugins(tmp_path, monkeypatch):
    """own_plugins() on a computer with the plug-ins NAMES, for a list."""
    def make(names, chosen):
        for name in names:
            (tmp_path / ("lib%s.so" % name)).write_text("")
        monkeypatch.setenv("KITE_WAYFIRE_PLUGINS", str(tmp_path))
        loader = importlib.machinery.SourceFileLoader(
            "ksc_screens", os.path.join(ROOT, "packages", "kite-shell", "usr", "bin", "kite-shell-config"))
        config = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(config)
        return config.own_plugins({"core": {"plugins": chosen}})["core"]["plugins"].split()
    return make


def test_it_takes_the_place_of_preserve_output(plugins):
    names = plugins(["kite-screens", "kite-place"], STOCK)
    assert "preserve-output" not in names and names.count("kite-screens") == 1
    assert names.index("kite-place") < names.index("kite-screens") < names.index("resize")


def test_a_list_somebody_made_gets_it_too(plugins):
    assert plugins(["kite-screens"], "ipc move place").count("kite-screens") == 1     # took preserve-output out
    names = plugins(["kite-screens"], "ipc kite-screens preserve-output place")       # both: never
    assert names.count("kite-screens") == 1 and "preserve-output" not in names


def test_without_the_plug_in_the_stock_one_stays(plugins):
    assert "preserve-output" in plugins([], STOCK)


@pytest.mark.parametrize("running, was, want", [
    (True, "preserve-output", "preserve-output"), (True, "kite-screens", "kite-screens"),
    (False, "preserve-output", "kite-screens")])
def test_a_running_session_is_not_changed_under_its_windows(plugins, monkeypatch, tmp_path, running, was, want):
    """preserve-output may hold windows: taking it out then frees what they hang on."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.delenv("WAYFIRE_SOCKET", raising=False)
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-1") if running else monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    (tmp_path / "config" / "kite").mkdir(parents=True)
    (tmp_path / "config" / "kite" / "wayfire.ini").write_text("[core]\nplugins = move %s\n" % was)
    loader = importlib.machinery.SourceFileLoader(
        "ksc_session", os.path.join(ROOT, "packages", "kite-shell", "usr", "bin", "kite-shell-config"))
    config = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(config)
    found = config.until_sign_out({"core": {"plugins": "move kite-screens resize"}})
    assert found["core"]["plugins"].split() == ["move", want, "resize"]


def test_it_is_built_and_described():
    meson = read(SRC, "meson.build")
    assert "'kite-screens'" in meson and "test('screens-rules'" in meson
    plugin = ET.parse(os.path.join(SRC, "metadata", "kite-screens.xml")).getroot().find("plugin")
    assert plugin.get("name") == "kite-screens"
