"""kiteshell.chargehint: the charge limit is offered once, to a battery that has aged, where it is off."""
import os
import sys

import pytest

SHELL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell")
sys.path.insert(0, os.path.normpath(SHELL))
pytest.importorskip("gi")
from gi.repository import GLib  # noqa: E402

from kiteshell import chargehint  # noqa: E402


def battery(tmp_path, monkeypatch, cycles, full=50000000, design=50000000):
    folder = tmp_path / "sys" / "class" / "power_supply" / "BAT0"
    folder.mkdir(parents=True)
    for name, value in (("type", "Battery"), ("present", 1), ("cycle_count", cycles), ("energy_full", full),
                        ("energy_full_design", design)):
        (folder / name).write_text("%s\n" % value)
    monkeypatch.setenv("KITE_SYS", str(tmp_path / "sys"))


def told(tmp_path, monkeypatch, says, status=0):
    """What HINT.show() is given after look(), with a kite-power that says SAYS."""
    tool = tmp_path / "kite-power"
    tool.write_text("#!/bin/sh\necho '%s'\nexit %d\n" % (says, status))
    tool.chmod(0o755)
    monkeypatch.setattr(chargehint, "KITE_POWER", str(tool))
    shown = []
    hint = chargehint.Hint(None, state=str(tmp_path / "state" / "offered"))
    hint.show = lambda words: (shown.append(words), loop.quit())
    loop = GLib.MainLoop()
    hint.look()
    if hint.busy:
        GLib.timeout_add(1500, loop.quit)
        loop.run()
    return shown


def test_a_battery_with_many_cycles(tmp_path, monkeypatch):
    battery(tmp_path, monkeypatch, 214)
    assert told(tmp_path, monkeypatch, "Charge limit: off; this laptop can") == ["It has been charged about 214 times"]


def test_a_worn_battery_that_counts_nothing(tmp_path, monkeypatch):
    battery(tmp_path, monkeypatch, 0, full=40000000)
    assert told(tmp_path, monkeypatch, "Charge limit: off; this laptop can") == ["It holds 80 % of the charge it held when new"]


@pytest.mark.parametrize("cycles,says,status", [
    (12, "Charge limit: off", 0), (214, "Charge limit: on, charging stops at 80 %", 0),
    (214, "Charge limit: not offered by this laptop", 3)])
def test_nothing_to_offer(tmp_path, monkeypatch, cycles, says, status):
    battery(tmp_path, monkeypatch, cycles)
    assert told(tmp_path, monkeypatch, says, status) == []


def test_told_once(tmp_path, monkeypatch):
    battery(tmp_path, monkeypatch, 214)
    (tmp_path / "state").mkdir()
    (tmp_path / "state" / "offered").write_text("")
    assert told(tmp_path, monkeypatch, "Charge limit: off") == []


def test_asked_when_the_charger_is_plugged_in():
    from kiteshell import battery as part
    looks, now = [], [None, False]
    b = part.Battery(None)
    b.hint.look = lambda: looks.append(1)
    b.warner.update = lambda *_a: None
    b.reading = lambda: (now[0], now[1], 0, 0)
    for reading, want in ((None, 0), ([50, False], 1), ([51, False], 1), ([51, True], 1), ([51, False], 2)):
        now[:] = reading or [None, False]
        b.check()
        assert len(looks) == want
