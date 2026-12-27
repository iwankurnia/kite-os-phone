"""Dates in words are written as the region writes them (kitedate), everywhere on the phone."""
import datetime
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2] / "kiteos/src/packages"


def test_no_date_is_put_together_by_hand():
    """"%d %s" of a day and a month is English; other regions turn it round, or have words between."""
    found = []
    for folder in ("kite-mobile/usr/lib/kite", "kite-browser/usr/lib/kite"):
        for path in (ROOT / folder).rglob("*.py"):
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if re.search(r"%-?[de] %[bB]|%[bB] %Y|\.day, \w+\.strftime|tm_mday, time\.strftime", line):
                    found.append("%s:%d" % (path.name, number))
    assert not found


@pytest.mark.parametrize("region, order, day, weekday", [("en", "mdy", "December 7", "Monday, December 7"), ("de", "dmy", "7. December", "Monday, 7. December"),
                                                        ("en", "dmy", "7 December", "Monday 7 December")])
def test_as_the_region_says_it(monkeypatch, region, order, day, weekday):
    """(the names of days and months are the C library's: a test's container has English alone)"""
    import kitedate
    from kitecalls import ui
    from phoneshell import glance
    monkeypatch.setattr(kitedate, "_region", lambda: region)
    monkeypatch.setattr(kitedate, "region_order", lambda: order)
    when = datetime.datetime(2026, 12, 7, 9, 0)
    assert glance.date_text(when) == weekday
    assert ui.day(when.timestamp() * 1000, datetime.date(2026, 12, 24)) == day
