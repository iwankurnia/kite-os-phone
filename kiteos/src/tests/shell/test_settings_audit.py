"""Settings: what the audit of December 2026 mended, as far as it can be
tested without a screen (the rest is in test_settings_pages.py)."""
import json
import os
import subprocess
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr")
sys.path.insert(0, os.path.join(ROOT, "lib", "kite", "shell"))
sys.path.insert(0, os.path.join(ROOT, "lib", "kite", "ui"))

from kitesettings import util  # noqa: E402

CONFIG = os.path.join(ROOT, "bin", "kite-shell-config")


def config_program(tmp_path, monkeypatch):
    env = {"XDG_CONFIG_HOME": str(tmp_path / "config"), "KITE_SHELL_DATA": os.path.join(ROOT, "share", "kite", "shell")}
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    wrapper = tmp_path / "kite-shell-config"
    wrapper.write_text('#!/bin/sh\necho "$1" >> "%s/calls"\nexec %s "%s" "$@"\n' % (tmp_path, sys.executable, CONFIG))
    wrapper.chmod(0o755)
    monkeypatch.setenv("KITE_SHELL_CONFIG", str(wrapper))
    return lambda: (tmp_path / "calls").read_text().split()


def test_several_settings_in_one_question(tmp_path, monkeypatch):
    calls = config_program(tmp_path, monkeypatch)
    assert util.wf_set("kite-shell", "date_order", "a \"b\" %d é")
    found = util.wf_read(("kite-shell", "date_order"), ("input", "tap_to_click"), ("input", "no_such_setting"))
    assert found["kite-shell", "date_order"] == "a \"b\" %d é"
    assert found["input", "tap_to_click"] == util.wf_get("input", "tap_to_click")
    assert found["input", "no_such_setting"] is None
    assert calls() == ["set", "get", "get"]                 # one program for the three
    assert util.wf_read(("kite-shell", "date_order"))["kite-shell", "date_order"].startswith("a ")


def test_get_answers_one_setting_as_before(tmp_path, monkeypatch):
    config_program(tmp_path, monkeypatch)
    util.wf_set("input", "xkb_layout", "us,ru")
    run = subprocess.run([os.environ["KITE_SHELL_CONFIG"], "get", "input", "xkb_layout"], capture_output=True, text=True)
    assert run.stdout == "us,ru\n"
    several = subprocess.run([os.environ["KITE_SHELL_CONFIG"], "get", "input", "xkb_layout", "input", "x"],
                             capture_output=True, text=True)
    assert json.loads(several.stdout) == ["us,ru", None]
    assert subprocess.run([os.environ["KITE_SHELL_CONFIG"], "get", "input", "a", "b"], capture_output=True).returncode == 2


def test_settings_without_the_program(monkeypatch):
    monkeypatch.setenv("KITE_SHELL_CONFIG", "/nonexistent/kite-shell-config")
    assert util.wf_read(("a", "b"), ("c", "d")) == {("a", "b"): None, ("c", "d"): None}
    assert util.truthy(None, True) and not util.truthy(None) and util.truthy(" True ") and not util.truthy("0", True)


def test_bus_error_without_the_prefix():
    assert util.bus_error("GDBus.Error:org.freedesktop.DBus.Error.AccessDenied: Not: allowed.") == "Not: allowed"
    assert util.bus_error(ValueError("plain words")) == "plain words"


def test_the_choice_in_use_is_near_the_top():
    from kitesettings import widgets
    items = [(str(i), "Item %d" % i) for i in range(4000)]
    assert widgets.choices_first(items, "20") == items           # in its place
    assert widgets.choices_first(items, None) == items
    far = widgets.choices_first(items, "3000")
    assert far[0] == ("3000", "Item 3000") and far[1:3000] == items[:2999] and len(far) == 4000


def test_firmware_error_in_words():
    from kitesettings import firmware
    text = '{\n "Error" : {\n "Domain" : "g-dbus-error-quark", "Code" : 2, "Message" : "Failed to connect to daemon: ' \
           'GDBus.Error:org.freedesktop.DBus.Error.ServiceUnknown: The name is not there"\n }\n}'
    assert firmware.said(text) == "Failed to connect to daemon: The name is not there"
    assert firmware.said("plain words") == "plain words" and firmware.said('{"Error": 3}') == '{"Error": 3}'
