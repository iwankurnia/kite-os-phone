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


def test_kitedate_is_found_as_on_the_phone():
    """A program of the phone knows its own folder alone; kitemobile puts kitedate's on the path. In the tests both are there."""
    import os
    import subprocess
    import sys
    mobile = ROOT / "kite-mobile/usr/lib/kite/mobile"
    for path in sorted(mobile.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        if not any(line.startswith(("import", "from")) and "kitedate" in line for line in text.splitlines()) or path.parts[-2] == "kitemobile":
            continue
        name = ".".join(path.relative_to(mobile).with_suffix("").parts)
        done = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, %r); import importlib; importlib.import_module(%r)" % (str(mobile), name)],
                              env={k: v for k, v in os.environ.items() if k != "PYTHONPATH"}, capture_output=True, text=True)
        assert "No module named 'kitedate'" not in done.stderr, name + done.stderr[-400:]


@pytest.mark.parametrize("mark, sum_", [(",", "1125"), (".", "1.125")])
def test_the_calculators_key_is_the_regions(monkeypatch, mark, sum_):
    """1.125 is over a thousand where people write 1,5: the key says and types what the sums are read by."""
    from kitemedia import calc
    monkeypatch.setattr(calc.calcparse, "decimal_mark", lambda: mark)
    assert calc.typed(".") == mark and calc.typed("√") == "√(" and calc.typed("7") == "7"
    assert str(calc.calcparse.evaluate("1%s5*2" % calc.typed("."))) in ("3", "3.0")
    assert str(calc.calcparse.evaluate("1.125")) == sum_
