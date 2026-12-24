"""The sums of scrolling, dragging and the tab pill (kitemobile/curves.py)."""
import random

import pytest

pytest.importorskip("gi")
from kitemobile import _chassis, active, curves  # noqa: E402


def test_a_fling_starts_with_the_fingers_speed_and_really_stops():
    for v in (-6000, -900, 120, 1000, 3000):
        fling = curves.Fling(v)
        assert (fling.position(0.004) - fling.position(0)) / 0.004 == pytest.approx(v, rel=0.03)
        assert abs(fling.velocity(fling.duration - 1e-6)) < 1
        assert fling.position(fling.duration) == pytest.approx(fling.distance)
        assert fling.position(99) == fling.position(fling.duration)
        places = [abs(fling.position(t / 60.0)) for t in range(int(fling.duration * 60) + 2)]
        assert places == sorted(places)


def test_a_fling_goes_as_far_as_people_expect():
    assert 300 < curves.Fling(1000).distance < 450          # GTK 3 stops at 250
    assert 1500 < curves.Fling(4000).distance < 2200
    assert curves.Fling(4000).duration < 2.0                # and does not creep
    # the last stretch slower than a unit a frame is short: no visible stepping
    fling = curves.Fling(4000)
    slow = next(t / 1000.0 for t in range(3000) if fling.velocity(t / 1000.0) < 60)
    assert fling.duration - slow < 0.22


def test_a_page_past_its_end_gives_half_and_comes_back():
    assert curves.rubber(0, 600) == 0
    assert curves.rubber(10, 600) == pytest.approx(5, abs=0.2)
    assert curves.rubber(-10, 600) == -curves.rubber(10, 600)
    assert curves.rubber(1e6, 600) < 300
    for shown in (3, 40, -120):
        assert curves.rubber(curves.unrubber(shown, 600), 600) == pytest.approx(shown, abs=0.01)
    spring = curves.Spring(-80)
    places = [spring.position(t / 60.0) for t in range(40)]
    assert places == sorted(places) and max(places) <= 0    # no overshoot
    assert spring.settled(0.45) and not spring.settled(0.02)
    assert curves.Spring(-80, 0, end=-56).position(2) == pytest.approx(-56)


def test_speed_ignores_a_late_event_and_a_finger_that_rested():
    speed = curves.Speed()
    for i in range(20):
        speed.add(i * 0.008, i * 8.0)                       # 1000 px/s
    assert speed.value(0.155) == pytest.approx(1000, rel=0.02)
    assert speed.value(0.155 + 0.08) == 0.0                 # held still before the lift
    speed.add(0.1605, 19 * 8.0 + 8.5)
    assert speed.value(0.161) == pytest.approx(1000, rel=0.15)
    assert curves.Speed().value(1.0) == 0.0


def test_the_tab_pill_shares_its_room():
    assert curves.share_widths([70, 90, 80], 328) == [70, 90, 80]
    widths = curves.share_widths([90, 160, 90, 130], 328, first=1)
    assert sum(widths) == 328 and widths[1] == 160          # the chosen one is whole
    assert min(widths) >= 48
    rng = random.Random(3)
    for _ in range(300):
        naturals = [rng.randint(48, 240) for _ in range(rng.randint(2, 5))]
        first = rng.choice([None, *range(len(naturals))])
        widths = curves.share_widths(naturals, 328, first)
        assert sum(widths) <= 328 and all(48 <= w <= n for w, n in zip(widths, naturals))


def test_a_phone_is_told_by_its_device_package(tmp_path, monkeypatch):
    info = tmp_path / "machine-info"
    info.write_text('PRETTY_HOSTNAME="A8"\nCHASSIS="handset"\n')
    assert _chassis([str(info)]) == "handset"
    word = tmp_path / "chassis"
    word.write_text("# the kind of computer\nhandset\n")
    assert _chassis([str(tmp_path / "none"), str(word)]) == "handset"
    info.write_text("CHASSIS=laptop\n")
    assert _chassis([str(info), str(word)]) == "laptop"
    assert _chassis([str(tmp_path / "none")]) == ""
    import kitemobile
    for told, expected in (("1", True), ("0", False)):
        monkeypatch.setattr(kitemobile, "_active", None)
        monkeypatch.setenv("KITE_MOBILE", told)
        assert active() is expected
    monkeypatch.setattr(kitemobile, "_active", None)
