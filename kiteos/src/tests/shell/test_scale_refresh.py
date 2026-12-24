"""Screen scale (kite-scale) and the refresh rate in Battery saver
(kitesettings/refreshrate.py) on the Wayland desktop. No screen needed."""
import importlib.machinery
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.abspath(os.path.join(HERE, "..", "..", "packages", "kite-shell"))
sys.path.insert(0, os.path.join(PKG, "usr", "lib", "kite", "shell"))

from kitesettings import refreshrate  # noqa: E402


def edid(w, h, mm_w, mm_h):
    data = bytearray(128)
    data[:8] = b"\x00\xff\xff\xff\xff\xff\xff\x00"
    d = bytearray(18)
    d[0], d[1] = 0x01, 0x1d
    d[2], d[4] = w & 0xFF, (w >> 8) << 4
    d[5], d[7] = h & 0xFF, (h >> 8) << 4
    d[12], d[13], d[14] = mm_w & 0xFF, mm_h & 0xFF, ((mm_w >> 8) << 4) | (mm_h >> 8)
    data[54:72] = d
    return bytes(data)


def fake_sys(tmp_path, screens):
    for name, blob in screens.items():
        d = tmp_path / "sys" / "class" / "drm" / ("card0-" + name)
        d.mkdir(parents=True)
        (d / "status").write_text("connected\n")
        (d / "edid").write_bytes(blob)
    return str(tmp_path / "sys")


def load_scale(tmp_path, monkeypatch, screens):
    monkeypatch.setenv("KITE_SYS", fake_sys(tmp_path, screens))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    log = tmp_path / "calls"
    stub = tmp_path / "kite-shell-config"
    stub.write_text("#!/bin/sh\necho \"$@\" >> %s\n" % log)
    stub.chmod(0o755)
    monkeypatch.setenv("KITE_SHELL_CONFIG", str(stub))
    path = os.path.join(PKG, "usr", "bin", "kite-scale")
    loader = importlib.machinery.SourceFileLoader("kite_scale_under_test", path)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module, log


def test_scale_suits_screens(tmp_path, monkeypatch):
    scale, _log = load_scale(tmp_path, monkeypatch, {
        "eDP-1": edid(1920, 1200, 302, 189),           # 14-inch laptop: 161 dpi
        "HDMI-A-1": edid(1920, 1080, 527, 296)})       # 24-inch monitor: 92 dpi
    found = scale.screens()
    assert [s[0] for s in found] == ["eDP-1", "HDMI-A-1"]
    assert scale.suits(found[0]) == 1.25
    assert scale.suits(found[1]) == 1.0
    chromebook = ("eDP-1", True, (1366, 768, 256, 144))
    assert scale.suits(chromebook) == 1.0                  # the plain screen KiteOS is laid out for


def test_first_login_writes_only_what_is_not_plain_and_only_once(tmp_path, monkeypatch):
    scale, log = load_scale(tmp_path, monkeypatch, {"eDP-1": edid(2880, 1800, 302, 189),
                                                    "HDMI-A-1": edid(1920, 1080, 527, 296)})
    assert scale.first_login() == 0
    assert log.read_text().split("\n")[:-1] == ["set output:eDP-1 scale 2"]
    assert scale.first_login() == 0
    assert len(log.read_text().split("\n")[:-1]) == 1


def test_first_login_keeps_a_scale_chosen_on_x11(tmp_path, monkeypatch):
    scale, log = load_scale(tmp_path, monkeypatch, {"eDP-1": edid(1920, 1200, 302, 189)})
    scale.save(1.5, "chosen")
    scale.first_login()
    assert log.read_text().strip() == "set output:eDP-1 scale 1.5"


def test_greeter_plan(tmp_path, monkeypatch):
    scale, _log = load_scale(tmp_path, monkeypatch, {"eDP-1": edid(1920, 1200, 302, 189)})
    found = scale.screens()
    assert scale.greeter_plan(found, ["eDP-1"]) == {"eDP-1": 1.25}
    assert scale.greeter_plan(found, ["WL-1"]) == {"WL-1": 1.25}    # one screen, another name (nested)
    assert scale.greeter_plan(found, ["WL-1", "WL-2"]) == {}
    assert scale.greeter_plan([("eDP-1", True, (1366, 768, 256, 144))], ["eDP-1"]) == {}


# ---------------------------------------------------------------- refresh --
def out(name, modes, enabled=True):
    return {"name": name, "enabled": enabled, "scale": 1.0, "transform": "normal", "position": (0, 0),
            "modes": [{"width": w, "height": h, "refresh": r, "preferred": False, "current": c}
                      for w, h, r, c in modes]}


FAST = out("eDP-1", [(2880, 1800, 120.0, True), (2880, 1800, 60.0, False), (1920, 1200, 120.0, False)])
PLAIN = out("eDP-1", [(1366, 768, 60.0, True)])
MONITOR = out("DP-1", [(2560, 1440, 144.0, True), (2560, 1440, 60.0, False)])


def test_fast_screens_are_built_in_only():
    assert refreshrate.fast_screens([FAST, PLAIN, MONITOR]) == {"eDP-1": (2880, 1800, 120.0, 60.0)}
    assert refreshrate.has_fast_screen([FAST])
    assert not refreshrate.has_fast_screen([PLAIN, MONITOR])
    assert refreshrate.slow_rate([120.0, 59.94, 48.0]) == 59.94


def test_saver_then_normal_puts_back_exactly(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("KITE_DISPLAY_CONF", str(tmp_path / "none"))
    settings = {}

    def get(section, key):
        return settings.get(section)

    def put(section, key, value):
        settings[section] = value

    def unset(section, key):
        settings.pop(section, None)

    done = refreshrate.apply(True, read=lambda: [FAST, MONITOR], get=get, put=put, unset=unset)
    assert settings == {"output:eDP-1": "2880x1800@60000"} and done
    refreshrate.apply(True, read=lambda: [FAST], get=get, put=put, unset=unset)     # again: no change
    assert refreshrate.remembered() == {"eDP-1": ("", "2880x1800@60000")}
    refreshrate.apply(False, read=lambda: [FAST], get=get, put=put, unset=unset)
    assert settings == {}                                   # no setting before: none after
    assert refreshrate.remembered() == {}


def test_normal_leaves_a_mode_chosen_meanwhile():
    before = {"eDP-1": ("2880x1800@120000", "2880x1800@60000")}
    assert refreshrate.plan_normal(before, {"eDP-1": "2880x1800@60000"}) == {"eDP-1": "2880x1800@120000"}
    assert refreshrate.plan_normal(before, {"eDP-1": "1920x1200@120000"}) == {}


def test_switch_per_account_over_computer(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    system = tmp_path / "display.conf"
    system.write_text("REFRESH_RATE_SAVER=0\n")
    monkeypatch.setenv("KITE_DISPLAY_CONF", str(system))
    assert refreshrate.enabled() is False
    refreshrate.set_enabled(True)
    assert refreshrate.enabled() is True
    system.write_text("# nothing\n")
    refreshrate.set_enabled(False)
    assert refreshrate.enabled() is False
