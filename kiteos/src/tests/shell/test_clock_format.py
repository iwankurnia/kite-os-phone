"""Every app shows the time of day as the taskbar does: 14:05, or 2:05 pm for who chose 12 hours
(ui/kitetime.py; org.gnome.desktop.interface clock-format). The settings are GLib's own in-memory ones."""
import os
import re
import subprocess
import sys
import time

import pytest

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
LIB = os.path.join(REPO, "packages/kite-shell/usr/lib/kite")
MACHINES = os.path.join(REPO, "packages/kite-machines/usr/lib/kite/machines")

START = """
import datetime, os, sys, time
sys.path[:0] = [%r, %r, %r, %r]
from gi.repository import Gio, GLib
source = Gio.SettingsSchemaSource.get_default()
if source is None or source.lookup("org.gnome.desktop.interface", True) is None:
    print("no schema"); sys.exit(77)
settings = Gio.Settings.new("org.gnome.desktop.interface")
settings.set_string("clock-format", "12h")
def turn():
    while GLib.MainContext.default().iteration(False):
        pass
now = time.mktime((2026, 12, 26, 15, 0, 0, 0, 0, -1))
at = time.mktime((2026, 12, 26, 14, 5, 9, 0, 0, -1))
night = time.mktime((2026, 11, 3, 0, 7, 0, 0, 0, -1))
""" % (os.path.join(LIB, "apps"), os.path.join(LIB, "shell"), os.path.join(LIB, "ui"), MACHINES)


def run(code):
    r = subprocess.run([sys.executable, "-c", START + code], capture_output=True, text=True, timeout=60,
                       env=dict(os.environ, GSETTINGS_BACKEND="memory", LC_ALL="C.UTF-8"))
    if r.returncode == 77:
        pytest.skip("no settings schemas here")
    assert r.returncode == 0, r.stdout + r.stderr


def test_the_clock_and_its_change():
    run("""
import kitetime
assert kitetime.clock(at) == "2:05 pm" and kitetime.clock(at, seconds=True) == "2:05:09 pm"
assert kitetime.clock(night) == "12:07 am" and kitetime.clock(time.localtime(at)) == "2:05 pm"
assert kitetime.clock(datetime.datetime(2026, 12, 26, 12, 0)) == "12:00 pm"
assert kitetime.at("%-d %b %Y, ", at) == "26 Dec 2026, 2:05 pm"
told = []
def tell(): told.append(kitetime.clock(at))
kitetime.follow(tell)
settings.set_string("clock-format", "24h"); turn()
assert told == ["14:05"] and kitetime.clock(at, seconds=True) == "14:05:09", told
kitetime.forget(tell)
settings.set_string("clock-format", "12h"); turn()
assert told == ["14:05"] and kitetime.clock(at) == "2:05 pm"
""")


def test_every_app_has_the_words():
    run("""
from kitefiles import names
assert names.format_date(at, now) == "Today, 2:05 pm"
assert names.format_date(at - 86400, now) == "Yesterday, 2:05 pm"
assert names.format_date(night, now) == "3 Nov, 12:07 am"
assert names.format_date_long(at) == "26 Dec 2026, 2:05 pm"
from kiteapps import imglist, preview, recorderdata
assert imglist.describe_date(at) == "26 December 2026, 2:05 pm"
assert preview.describe_time(at) == "26 December 2026, 2:05 pm"
assert recorderdata.date_text(at, now) == "Today, 2:05 pm"
from kiteshell import backupengine
assert backupengine.when_words(at, datetime.datetime.fromtimestamp(now)) == "today at 2:05 pm"
from kitesettings import journal, nightlight
assert journal.time_label(at, datetime.datetime.fromtimestamp(now)) == "2:05:09 pm"
assert ("21:30", "9:30 pm") in nightlight.half_hours() and ("00:00", "12:00 am") in nightlight.half_hours()
words = nightlight.describe({"ENABLED": "1", "SCHEDULE": "hours", "FROM": "21:00", "TO": "07:00"})
assert words == "On from 9:00 pm to 7:00 am", words
from kitemachines import containers
assert containers.when_words(at, now) == "2:05 pm" and containers.when_words(at - 86400, now) == "yesterday 2:05 pm"
""")


def test_the_dates_in_an_open_folder_follow(tmp_path):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from test_print import in_a_window
    (tmp_path / "folder").mkdir()
    (tmp_path / "folder" / "a.txt").write_text("a")
    when = time.mktime(time.localtime()[:3] + (0, 1, 0, 0, 0, -1))              # today, a minute past midnight
    os.utime(tmp_path / "folder" / "a.txt", (when, when))
    assert in_a_window("dates", tmp_path, folder=tmp_path / "folder") == ["Today, 00:01", "Today, 12:01 am"]


def test_backup_finds_the_clock_by_itself():
    """kite-backup has only the shell's folder on its path."""
    run("""
sys.path.remove(%r)
from kiteshell import backupengine
assert backupengine.when_words(at, datetime.datetime.fromtimestamp(now)) == "today at 2:05 pm"
""" % os.path.join(LIB, "ui"))


# Lines of logs, names of files and what is written for programs: always 24 hours.
OWN = {"kite-machines/usr/lib/kite/machines/kitemachines/snapshots.py", "kite-machines/usr/lib/kite/machines/kitemachines/ui_vms.py",
       "kite-machines/usr/lib/kite/machines/kitemachines/console.py", "kite-shell/usr/lib/kite/shell/kite-powerd",
       "kite-shell/usr/lib/kite/shell/kiteshell/privacy.py", "kite-shell/usr/lib/kite/shell/kiteshell/powerd.py",
       "kite-shell/usr/lib/kite/shell/kitesettings/report.py", "kite-shell/usr/lib/kite/shell/kitesettings/pages/datetime.py",
       "kite-shell/usr/lib/kite/apps/kiteapps/clockdata.py", "kite-shell/usr/lib/kite/shell/kitesettings/nightlight.py",
       # a phone's: three ask for 12 hours themselves, one speaks with a program, one is typed in like that
       "kite-mobile/usr/lib/kite/mobile/phoneshell/app.py",
       "kite-mobile/usr/lib/kite/mobile/kiteclock/ring.py", "kite-mobile/usr/lib/kite/mobile/phoneshell/statusbar.py",
       "kite-mobile/usr/lib/kite/mobile/kiteclock/door.py", "kite-mobile/usr/lib/kite/mobile/phonesettings/pages/datetime.py"}


def test_nobody_writes_the_time_by_hand():
    """A new "%H:%M" in an app is 24 hours for everybody: kitetime.clock() instead."""
    found = []
    top = os.path.join(REPO, "packages")
    for folder, _dirs, files in os.walk(top):
        for name in files:
            path = os.path.join(folder, name)
            rel = os.path.relpath(path, top)
            if rel in OWN or os.path.islink(path) or not (name.endswith(".py") or "." not in name):
                continue
            with open(path, encoding="utf-8", errors="ignore") as f:
                head = f.readline()
                if not (name.endswith(".py") or "python" in head):
                    continue
                for n, line in enumerate(f, 2):
                    if re.search(r"strftime\(.*%H:%M", line) and not re.search(r"%Y-%m-%d[ T]%H:%M", line):
                        found.append("%s:%d" % (rel, n))
    assert not found, found
