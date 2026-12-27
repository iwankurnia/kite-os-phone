"""Two monitors of one make and model without serial numbers: each has its own side."""
import json
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell")
sys.path.insert(0, ROOT)

from kitesettings import arrange, randr, util  # noqa: E402


def outputs(*serials):
    return randr.parse(json.dumps([
        {"name": "DP-%d" % n, "make": "Dell", "model": "U2419H", "serial": serial, "enabled": True, "position": {"x": 1920 * n, "y": 0},
         "modes": [{"width": 1920, "height": 1080, "refresh": 60, "current": True}]} for n, serial in enumerate(serials)]))


def test_twins_are_told_apart_by_their_connector():
    a, b = outputs(None, "Unknown")
    assert randr.screen_id(a) == "Dell|U2419H||DP-0" and randr.screen_id(b) == "Dell|U2419H||DP-1"
    a, b = outputs("1", "2")
    assert randr.screen_id(a) == "Dell|U2419H|1"                    # whatever it is plugged into, as before
    assert randr.screen_id(outputs("")[0]) == "Dell|U2419H|"        # alone: as before


def test_each_twin_keeps_its_own_side(tmp_path, monkeypatch):
    monkeypatch.setattr(util, "places_path", lambda: str(tmp_path / "places.json"))
    monkeypatch.setattr(util, "wf_get", lambda *_a: None)
    monkeypatch.setattr(util, "read_display_off", lambda: {})
    monkeypatch.setattr(arrange, "lid_note", lambda: None)
    a, b = outputs("", "")
    changes, _follow = arrange.plan(a, b, "left", {})
    util.write_places(changes[arrange.PLACES])
    assert arrange.side(b) == "left" and arrange.side(a) == "right"     # (the usual one: it has none of its own)
    changes, _follow = arrange.plan(b, a, "above", {})                  # the other way round: of the two, A has the side now
    util.write_places(changes[arrange.PLACES])
    assert arrange.side(a) == "above"
