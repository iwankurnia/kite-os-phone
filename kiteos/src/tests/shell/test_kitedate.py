"""Dates in each region's own form (kitedate.py): calendar, lock and login
screens, lists. The names are the C library's, English in a test without the
language; the forms are what is checked, and once with a real language."""
import datetime
import os
import subprocess
import sys

import pytest

UI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "ui")
sys.path[:0] = [UI, os.path.join(UI, "..", "shell")]
import kitedate  # noqa: E402
import kitetime  # noqa: E402

DAY = datetime.date(2026, 12, 27)
CASES = {
    "de": ("27. December 2026", "December 2026", "Sunday, 27. December", "27. Dec 2026"),
    "ja": ("2026年12月27日", "2026年12月", "12月27日 Sunday", "2026年12月27日"),
    "zh": ("2026年12月27日", "2026年12月", "12月27日 Sunday", "2026年12月27日"),
    "ko": ("2026년 12월 27일", "2026년 12월", "12월 27일 Sunday", "2026년 12월 27일"),
    "es": ("27 de December de 2026", "December de 2026", "Sunday, 27 de December", "27 de Dec de 2026"),
    "hu": ("2026. December 27.", "2026. December", "December 27., Sunday", "2026. Dec 27."),
    "fr": ("27 December 2026", "December 2026", "Sunday 27 December", "27 Dec 2026"),
    "ru": ("27 December 2026 г.", "December 2026 г.", "Sunday, 27 December", "27 Dec 2026 г.")}


@pytest.mark.parametrize("region", sorted(CASES))
def test_each_region_in_its_own_form(region, monkeypatch):
    monkeypatch.setattr(kitedate, "_region", lambda: region)
    for order in ("dmy", "ymd") if region != "fr" else ("dmy",):        # the order of the figures changes no form of a region's own
        assert (kitedate.date(DAY, order), kitedate.month(2026, 12, order), kitedate.with_weekday(DAY, order),
                kitedate.date(DAY, order, short=True)) == CASES[region]


def test_english_by_the_order_chosen(monkeypatch):
    monkeypatch.setattr(kitedate, "_region", lambda: "")
    assert kitedate.date(DAY) == "27 December 2026" and kitedate.with_weekday(DAY) == "Sunday 27 December"
    assert kitedate.date(DAY, "mdy") == "December 27, 2026" and kitedate.with_weekday(DAY, "mdy") == "Sunday, December 27"
    assert kitedate.date(DAY, "ymd") == "2026 December 27" and kitedate.month(2026, 12, "ymd") == "2026 December"
    stamp = datetime.datetime(2026, 12, 27, 14, 5).timestamp()
    assert kitedate.date(stamp) == kitedate.date(datetime.datetime.fromtimestamp(stamp)) == "27 December 2026"
    assert kitetime.at("%-d %b %Y, ", stamp).startswith("27 Dec 2026, ")


def test_year_first_in_figures_is_not_so_in_words(monkeypatch):
    """Canada's English (2026-12-07) says December 7, 2026; Persian begins with the day."""
    monkeypatch.setattr(kitedate, "region_order", lambda: "ymd")
    monkeypatch.setattr(kitedate, "_region", lambda: "en")
    assert kitedate.date(DAY, "ymd") == kitedate.date(DAY) == "December 27, 2026" and kitedate.month(2026, 12) == "December 2026"
    monkeypatch.setattr(kitedate, "_region", lambda: "fa")
    assert kitedate.date(DAY) == "27 December 2026"
    assert kitedate.date(DAY, "mdy") == "December 27, 2026"         # chosen in Settings: as chosen


def test_what_a_region_writes_in_figures():
    assert [kitedate.order_of(f) for f in ("%d/%m/%y", "%m/%d/%Y", "%Y年%m月%d日", "%Oy/%Om/%Od", "%d %b, %Y", "%F", "%x", "")] == \
        ["dmy", "mdy", "ymd", "ymd", "dmy", "ymd", "dmy", "dmy"]
    assert [kitedate.twelve_in(f) for f in ("%r", "%T", "%Z %I:%M:%S %p", "%H時%M分", "%l:%M", None)] == [True, False, True, False, True, False]


def test_the_lock_and_login_screens_and_the_calendar_say_the_same():
    """With the languages this computer has: whatever they are, both ask the same place."""
    code = ("import locale, sys, time; sys.path[:0] = %r; locale.setlocale(locale.LC_ALL, '')\n"
            "import kitedate; from kitelock import clock as lock; from kiteshell import clock\n"
            "t = time.struct_time((2026, 12, 27, 9, 5, 0, 6, 361, 0)); at = time.mktime(t)\n"
            "print(lock.date_text(at)); print(clock.long_date_text(__import__('datetime').datetime(2026, 12, 27)));"
            "print(kitedate.region_order(), kitedate.region_twelve())" % ([UI, os.path.join(UI, "..", "shell")],))
    ready = subprocess.run(["locale", "-a"], stdout=subprocess.PIPE).stdout.decode().split()
    want = {"C.UTF-8": ["Sunday 27 December", "27 December 2026", "dmy False"],
            "en_US.utf8": ["Sunday, December 27", "December 27, 2026", "mdy True"],
            "de_DE.utf8": ["Sonntag, 27. Dezember", "27. Dezember 2026", "dmy False"],
            "ja_JP.utf8": ["12月27日 日曜日", "2026年12月27日", "ymd False"]}
    for name, lines in want.items():
        if name == "C.UTF-8" or name in ready:
            r = subprocess.run([sys.executable, "-c", code], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               env=dict(os.environ, LC_ALL=name, XDG_CONFIG_HOME="/nonexistent"))
            assert r.stdout.decode().splitlines() == lines, name
