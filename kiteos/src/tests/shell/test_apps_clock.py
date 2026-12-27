"""Clock (kite-clock): alarms as systemd user timers, the missed-alarm rule,
timers, the stopwatch, the world clock and the ring's decisions (no GTK, no
real systemd: unit files go to a temporary folder and systemctl is a fake)."""
import configparser
import datetime
import json
import os
import shutil
import subprocess
import sys
import wave
import zoneinfo

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
PKG = os.path.join(ROOT, "packages", "kite-shell")
APPS = os.path.join(PKG, "usr", "lib", "kite", "apps")
sys.path.insert(0, APPS)
from kiteapps import clockdata as cd  # noqa: E402
from kiteapps import clockring  # noqa: E402

LONDON = zoneinfo.ZoneInfo("Europe/London")
JAKARTA = zoneinfo.ZoneInfo("Asia/Jakarta")
NEW_YORK = zoneinfo.ZoneInfo("America/New_York")


def at(tz, *args):
    return datetime.datetime(*args, tzinfo=tz)


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    """Every test writes into its own folders, never the real ones."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.delenv("KITE_CLOCK_UNIT_DIR", raising=False)
    monkeypatch.delenv("KITE_CLOCK_STAMP_DIR", raising=False)
    return tmp_path


# ------------------------------------------------------------ OnCalendar --
@pytest.mark.parametrize("days,want", [
    ([], "*-*-* 07:05:00"),
    (list(range(7)), "*-*-* 07:05:00"),
    ([0, 1, 2, 3, 4], "Mon,Tue,Wed,Thu,Fri *-*-* 07:05:00"),
    ([5, 6], "Sat,Sun *-*-* 07:05:00"),
    ([6, 2], "Wed,Sun *-*-* 07:05:00"),
])
def test_on_calendar(days, want):
    assert cd.on_calendar(cd.new_alarm(7, 5, days=days)) == want


@pytest.mark.skipif(not shutil.which("systemd-analyze"), reason="systemd-analyze is not here")
@pytest.mark.parametrize("days", [[], [0, 2, 4], [5, 6]])
def test_systemd_reads_our_calendar(days):
    spec = cd.on_calendar(cd.new_alarm(23, 59, days=days))
    out = subprocess.run(["systemd-analyze", "calendar", spec], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert "Normalized form: %s" % spec in out.stdout


def test_no_time_zone_is_written_so_systemd_follows_a_change():
    a = cd.new_alarm(6, 30, days=[0])
    assert not any(z in cd.on_calendar(a) for z in ("UTC", "/", "WIB"))
    # the same wall-clock time in two zones is two different instants
    mon = at(JAKARTA, 2026, 12, 20, 12, 0)
    j = cd.next_ring(a, mon, JAKARTA)
    lo = cd.next_ring(a, mon.astimezone(LONDON), LONDON)
    assert (j.hour, j.minute) == (lo.hour, lo.minute) == (6, 30)
    assert j.timestamp() != lo.timestamp()


def test_next_ring_days():
    a = cd.new_alarm(7, 0, days=[0, 2])                   # Monday, Wednesday
    sun = at(JAKARTA, 2026, 12, 20, 22, 0)                # a Sunday
    assert cd.next_ring(a, sun, JAKARTA) == at(JAKARTA, 2026, 12, 21, 7, 0)
    mon_late = at(JAKARTA, 2026, 12, 21, 7, 0)            # exactly at its time: the next one
    assert cd.next_ring(a, mon_late, JAKARTA) == at(JAKARTA, 2026, 12, 23, 7, 0)
    once = cd.new_alarm(7, 0)
    assert cd.next_ring(once, mon_late, JAKARTA) == at(JAKARTA, 2026, 12, 22, 7, 0)


def test_dst_spring_forward_and_fall_back():
    a = cd.new_alarm(1, 30)
    # 29 March 2026: London's clocks go from 01:00 to 02:00; 01:30 does not exist
    eve = at(LONDON, 2026, 3, 28, 23, 0)
    nxt = cd.next_ring(a, eve, LONDON)
    assert nxt.date() == datetime.date(2026, 3, 29) and (nxt.hour, nxt.minute) == (2, 30)
    assert nxt.utcoffset() == datetime.timedelta(hours=1)
    # 25 October 2026: 01:30 comes twice; the first (summer time) is the one
    eve = at(LONDON, 2026, 10, 24, 23, 0)
    nxt = cd.next_ring(a, eve, LONDON)
    assert (nxt.hour, nxt.minute) == (1, 30) and nxt.utcoffset() == datetime.timedelta(hours=1)
    # a daily 07:00 stays 07:00 on both sides of the change
    seven = cd.new_alarm(7, 0)
    before = cd.next_ring(seven, at(LONDON, 2026, 3, 27, 8, 0), LONDON)
    after = cd.next_ring(seven, before, LONDON)
    assert (before.hour, after.hour) == (7, 7)
    assert after.timestamp() - before.timestamp() == 23 * 3600


def test_last_due():
    a = cd.new_alarm(7, 0, days=[0])                      # Mondays
    wed = at(JAKARTA, 2026, 12, 23, 9, 0)
    assert cd.last_due(a, wed, JAKARTA) == at(JAKARTA, 2026, 12, 21, 7, 0)
    assert cd.last_due(a, at(JAKARTA, 2026, 12, 21, 7, 0), JAKARTA) == at(JAKARTA, 2026, 12, 21, 7, 0)


# -------------------------------------------------------- the missed rule --
@pytest.mark.parametrize("late,want", [(0, "ring"), (0.8, "ring"), (59.9, "ring"), (60, "missed"),
                                       (3 * 3600, "missed"), (-2, "ring"), (-30, "early")])
def test_ring_or_missed(late, want):
    assert cd.ring_or_missed(1000.0, 1000.0 + late) == want
    assert cd.ring_or_missed(None, 1000.0) == "early"


def test_alarm_due_from_a_timer_or_a_snooze():
    a = cd.new_alarm(7, 0)
    seven = at(JAKARTA, 2026, 12, 21, 7, 0).timestamp()
    # systemd fires a moment after 07:00:00
    assert cd.alarm_due(a, seven + 0.4, JAKARTA) == seven
    # after a night asleep it fires at 09:12 on waking: due 07:00, so missed
    late = seven + 2 * 3600 + 12 * 60
    assert cd.ring_or_missed(cd.alarm_due(a, late, JAKARTA), late) == "missed"
    # a snooze that is over is what is due
    assert cd.alarm_due(a, seven + 600.2, JAKARTA, {"until": seven + 600}) == seven + 600


# ------------------------------------------------------------ unit files --
def test_unit_texts():
    a = cd.new_alarm(6, 45, "Wake up", days=[0, 1, 2, 3, 4])
    timer = configparser.ConfigParser(interpolation=None)
    timer.read_string(cd.timer_text(a))
    assert timer["Timer"]["OnCalendar"] == "Mon,Tue,Wed,Thu,Fri *-*-* 06:45:00"
    assert timer["Timer"]["AccuracySec"] == "1s"
    assert timer["Timer"]["Persistent"] == "true"
    assert "WakeSystem" not in timer["Timer"]                    # as Windows: a sleeping laptop is not woken
    assert timer["Timer"]["Unit"] == "kite-clock-alarm-%s.service" % a["id"]
    assert timer["Install"]["WantedBy"] == "timers.target"
    service = configparser.ConfigParser(interpolation=None)
    service.read_string(cd.service_text(a, env={}))
    assert service["Service"]["ExecStart"] == "%s --ring alarm %s" % (cd.PROGRAM, a["id"])
    assert cd.PROGRAM.endswith("/kite-clock") and os.path.isfile(cd.PROGRAM)
    # a name with a percent sign or a line break cannot break the unit file
    b = cd.new_alarm(7, 0, "50% off\n[Service]")
    assert "\n[Service]\nType" in cd.service_text(b, env={}) and "50%% off [Service]" in cd.timer_text(b)


class FakeRun:
    def __init__(self, rc=0):
        self.calls, self.rc = [], rc

    def __call__(self, argv, **_kw):
        self.calls.append(list(argv))
        return subprocess.CompletedProcess(argv, self.rc)


def test_sync_writes_enables_and_removes(sandbox):
    units = sandbox / "config" / "systemd" / "user"
    stamps = sandbox / "data" / "systemd" / "timers"
    a = cd.new_alarm(7, 0, "Morning", days=[0])
    b = cd.new_alarm(8, 0, "Off one", on=False)
    stamps.mkdir(parents=True)
    old_stamp = stamps / ("stamp-kite-clock-alarm-%s.timer" % a["id"])
    old_stamp.write_text("")
    run = EnablingRun(units)
    changed, removed, ok = cd.sync_units([a, b], run=run)
    name = "kite-clock-alarm-" + a["id"]
    assert ok and changed == [name] and removed == []
    assert (units / (name + ".timer")).is_file() and (units / (name + ".service")).is_file()
    assert not list(units.glob("*%s*" % b["id"]))
    assert not old_stamp.exists()                     # a new time is never counted as missed
    assert run.calls == [["systemctl", "--user", "daemon-reload"],
                         ["systemctl", "--user", "enable", name + ".timer"],
                         ["systemctl", "--user", "restart", name + ".timer"]]
    # nothing changed (enabled, and started: systemd made its stamp): nothing is run
    old_stamp.write_text("")
    run2 = FakeRun()
    assert cd.sync_units([a, b], run=run2) == ([], [], True) and run2.calls == []
    # a new time: written again and restarted
    a["hour"] = 6
    run3 = EnablingRun(units)
    assert cd.sync_units([a, b], run=run3)[0] == [name]
    assert "OnCalendar=Mon *-*-* 06:00:00" in (units / (name + ".timer")).read_text()
    # switched off: stopped, disabled, files and stamp and link gone
    (units / "timers.target.wants").mkdir(exist_ok=True)
    if not os.path.lexists(units / "timers.target.wants" / (name + ".timer")):
        (units / "timers.target.wants" / (name + ".timer")).symlink_to(units / (name + ".timer"))
    old_stamp.write_text("")
    a["on"] = False
    run4 = FakeRun()
    changed, removed, ok = cd.sync_units([a, b], run=run4)
    assert removed == [name] and changed == [] and ok
    assert run4.calls == [["systemctl", "--user", "disable", "--now", name + ".timer"],
                          ["systemctl", "--user", "daemon-reload"]]
    assert not list(units.glob("kite-clock-*")) and not old_stamp.exists()
    assert not os.path.lexists(units / "timers.target.wants" / (name + ".timer"))


def test_sync_leaves_other_units_alone(sandbox):
    units = sandbox / "config" / "systemd" / "user"
    units.mkdir(parents=True)
    (units / "my-own.timer").write_text("[Timer]\n")
    (units / "kite-mic.service").write_text("[Service]\n")
    cd.sync_units([], run=FakeRun())
    assert (units / "my-own.timer").exists() and (units / "kite-mic.service").exists()


def test_sync_with_a_fake_systemctl_on_path(sandbox, monkeypatch):
    """The real subprocess path: systemctl found on PATH (a script that logs)."""
    bin_dir = sandbox / "bin"
    bin_dir.mkdir()
    log = sandbox / "systemctl.log"
    fake = bin_dir / "systemctl"
    fake.write_text('#!/bin/sh\necho "$*" >> "%s"\n' % log)
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", "%s:%s" % (bin_dir, os.environ["PATH"]))
    a = cd.new_alarm(9, 15, "Stand-up", days=[0, 1, 2, 3, 4])
    assert cd.sync_units([a])[2]
    lines = log.read_text().splitlines()
    assert lines == ["--user daemon-reload", "--user enable kite-clock-alarm-%s.timer" % a["id"],
                     "--user restart kite-clock-alarm-%s.timer" % a["id"]]
    fake.write_text("#!/bin/sh\nexit 1\n")                       # no user manager
    a["minute"] = 20
    assert cd.sync_units([a])[2] is False


def test_service_carries_a_custom_settings_folder():
    a = cd.new_alarm(7, 0)
    assert "Environment=XDG_CONFIG_HOME=/tmp/x\n" in cd.service_text(a, env={"XDG_CONFIG_HOME": "/tmp/x"})
    assert "Environment=" not in cd.service_text(a, env={})


def test_transient_ring_command():
    argv = cd.run_at_command("kite-clock-timer-ab-123", 1797000000.4, "timer", "ab", "KiteOS Clock: timer Tea", env={})
    assert argv[:3] == ["systemd-run", "--user", "--quiet"]
    assert "--unit=kite-clock-timer-ab-123" in argv and "--collect" in argv
    assert "--on-calendar=2026-12-11 14:40:00 UTC" in argv           # wall clock: sleep counts
    assert "--timer-property=AccuracySec=1s" in argv and "--timer-property=RemainAfterElapse=no" in argv
    assert argv[-6:] == [cd.PROGRAM, "--ring", "timer", "ab", "--due", "1797000000"]


# ----------------------------------------------------------------- timers --
def test_timer_life():
    t = cd.new_timer(180, "Tea")
    assert cd.timer_state(t, 0) == "idle" and cd.timer_left(t, 0) == 180
    deadline = cd.timer_start(t, 1000.0)
    assert deadline == 1180.0 and t["unit"].startswith("kite-clock-timer-%s-" % t["id"])
    assert cd.timer_state(t, 1100) == "running" and cd.timer_left(t, 1100.5) == 79.5
    unit = cd.timer_pause(t, 1100.5)
    assert unit.startswith("kite-clock-timer-") and t["unit"] == "" and t["left"] == 79.5
    assert cd.timer_state(t, 5000) == "paused" and cd.timer_left(t, 5000) == 79.5
    assert cd.timer_start(t, 2000.0) == 2079.5                       # from where it was paused
    assert cd.timer_state(t, 2080) == "done" and cd.timer_left(t, 2080) == 0
    cd.timer_reset(t)
    assert cd.timer_state(t, 0) == "idle" and t["deadline"] is None


def test_timer_texts():
    assert cd.hms(179.2) == "00:03:00" and cd.hms(0) == "00:00:00" and cd.hms(3600) == "01:00:00"
    assert cd.timer_title(60) == "1 min" and cd.timer_title(5400) == "1 h 30 min" and cd.timer_title(45) == "45 sec"


def test_first_start_has_windows_timers(sandbox):
    data = cd.load()
    assert [t["total"] for t in data["timers"]] == [60, 180, 300, 600]
    data["timers"] = []
    cd.save(data)
    assert cd.load()["timers"] == []                   # deleted ones do not come back


# -------------------------------------------------------------- stopwatch --
def test_stopwatch_keeps_its_start_not_a_counter():
    sw = {"started": None, "elapsed": 0.0, "laps": []}
    cd.sw_start(sw, 100.0)
    assert cd.sw_elapsed(sw, 112.25) == 12.25            # the window may be closed in between
    cd.sw_lap(sw, 110.0)
    cd.sw_lap(sw, 125.0)
    cd.sw_lap(sw, 131.0)
    cd.sw_pause(sw, 140.0)
    assert sw["started"] is None and cd.sw_elapsed(sw, 9999) == 40.0
    laps = cd.sw_laps(sw)
    assert [n for n, *_ in laps] == [3, 2, 1]                        # newest first
    assert laps[0][1:] == (6.0, 31.0, "best") and laps[1][1:] == (15.0, 25.0, "worst") and laps[2][3] == ""
    cd.sw_reset(sw)
    assert sw == {"started": None, "elapsed": 0.0, "laps": []}


def test_stopwatch_marks_need_two_different_laps():
    assert cd.sw_laps({"laps": [5.0]})[0][3] == ""
    assert [m for *_x, m in cd.sw_laps({"laps": [5.0, 12.0]})] == ["worst", "best"]   # 7 s, then 5 s
    assert [m for *_x, m in cd.sw_laps({"laps": [5.0, 10.0, 15.0]})] == ["", "", ""]   # all equal


def test_stopwatch_text():
    assert cd.sw_text(0) == "00:00:00.00"
    assert cd.sw_text(65.427) == "00:01:05.42"
    assert cd.sw_text(3 * 3600 + 7.5) == "03:00:07.50"


# ------------------------------------------------------------ world clock --
def test_offsets():
    winter = at(datetime.timezone.utc, 2026, 12, 20, 12, 0).timestamp()
    summer = at(datetime.timezone.utc, 2026, 7, 1, 12, 0).timestamp()
    assert cd.offset_text("Europe/London", winter, JAKARTA) == "Today, 7 hours behind"
    assert cd.offset_text("Europe/London", summer, JAKARTA) == "Today, 6 hours behind"
    assert cd.offset_text("Asia/Kolkata", winter, JAKARTA) == "Today, 1.5 hours behind"
    assert cd.offset_text("Asia/Jakarta", winter, JAKARTA) == "Today, same time"
    assert cd.offset_text("Asia/Tokyo", winter, JAKARTA) == "Today, 2 hours ahead"
    late = at(JAKARTA, 2026, 12, 20, 23, 30).timestamp()
    assert cd.offset_text("Asia/Tokyo", late, JAKARTA) == "Tomorrow, 2 hours ahead"
    early = at(JAKARTA, 2026, 12, 20, 6, 0).timestamp()
    assert cd.offset_text("America/New_York", early, JAKARTA) == "Yesterday, 12 hours behind"
    assert cd.offset_text("Asia/Kathmandu", winter, LONDON) == "Today, 5.75 hours ahead"
    assert cd.zone_clock("Asia/Tokyo", winter) == (21, 0)
    assert cd.is_daytime(6) and cd.is_daytime(17) and not cd.is_daytime(18) and not cd.is_daytime(3)


def test_city_list_and_search():
    cities = cd.city_list()
    names = {(c["name"], c["zone"]) for c in cities}
    assert ("London", "Europe/London") in names and ("Beijing", "Asia/Shanghai") in names
    london = next(c for c in cities if c["name"] == "London")
    assert london["country"].startswith("Britain") or "United Kingdom" in london["country"]
    found = cd.search_cities(cities, "san")
    assert found and all("san" in cd.fold(c["name"] + " " + c["country"]) for c in found)
    assert cd.fold(found[0]["name"]).startswith("san")
    assert any(c["name"] == "Sao Paulo" for c in cd.search_cities(cities, "São P"))      # accents do not matter
    assert any(c["name"] == "Brasília" for c in cd.search_cities(cities, "brasilia"))
    assert any(c["name"] == "Jakarta" for c in cd.search_cities(cities, "indonesia"))
    assert cd.search_cities(cities, "  ") == []
    assert all(cd.valid_zone(z) for z in set(cd.EXTRA_CITIES.values()))


def test_settings_are_cleaned(sandbox):
    path = cd.settings_path()
    os.makedirs(os.path.dirname(path))
    with open(path, "w") as f:
        json.dump({"alarms": [{"id": "../x", "hour": 99, "minute": -3, "days": [9, 1, "x"], "sound": "boom",
                               "snooze": 7, "on": 1}],
                   "cities": [{"zone": "Mars/Base"}, {"zone": "Asia/Tokyo"}], "tab": "focus"}, f)
    data = cd.load()
    a = data["alarms"][0]
    assert a["id"] != "../x" and (a["hour"], a["minute"]) == (23, 0) and a["days"] == [1]
    assert a["sound"] == cd.DEFAULT_SOUND and a["snooze"] == cd.DEFAULT_SNOOZE and a["on"] is True
    assert data["cities"] == [{"zone": "Asia/Tokyo", "name": "Tokyo"}] and data["tab"] == "alarm"


def test_until_and_repeat_texts():
    assert cd.until_text(30) == "in less than a minute"
    assert cd.until_text(60) == "in 1 minute"
    assert cd.until_text(9 * 3600 + 11 * 60 + 5) == "in 9 hours, 12 minutes"
    assert cd.until_text(2 * 86400 + 3600) == "in 2 days, 1 hour"
    assert cd.repeat_text([]) == "Only once" and cd.repeat_text(range(7)) == "Every day"
    assert cd.repeat_text([0, 1, 2, 3, 4]) == "Weekdays" and cd.repeat_text([5, 6]) == "Weekends"
    assert cd.clock_text(0, 5, twelve=True) == "12:05 AM" and cd.clock_text(13, 0, twelve=True) == "1:00 PM"


# --------------------------------------------------------------- the ring --
def data_with(**kw):
    base = {"alarms": [], "timers": [], "stopwatch": {}, "cities": [], "snoozed": {}, "tab": "alarm"}
    base.update(kw)
    return base


def test_ring_on_time_and_once_alarms_switch_off():
    once = cd.new_alarm(7, 0, "Flight")
    weekly = cd.new_alarm(7, 0, "Gym", days=[0])
    seven = at(JAKARTA, 2026, 12, 21, 7, 0).timestamp()           # a Monday
    data = data_with(alarms=[once, weekly])
    plan = clockring.prepare("alarm", once["id"], None, seven + 1, JAKARTA, data)
    assert plan["verdict"] == "ring" and plan["summary"] == "Flight" and plan["sync"]
    assert plan["actions"] == ["snooze", "Snooze", "dismiss", "Dismiss"]
    assert plan["sound"].endswith("alarm-chimes.wav") and os.path.isfile(plan["sound"])
    assert once["on"] is False                                        # had its turn
    plan = clockring.prepare("alarm", weekly["id"], None, seven + 1, JAKARTA, data)
    assert plan["verdict"] == "ring" and weekly["on"] is True and not plan["sync"]


def test_ring_after_sleep_is_a_quiet_missed_alarm():
    a = cd.new_alarm(7, 0, "Wake up", days=[0])
    woke = at(JAKARTA, 2026, 12, 21, 9, 30).timestamp()
    plan = clockring.prepare("alarm", a["id"], None, woke, JAKARTA, data_with(alarms=[a]))
    assert plan["verdict"] == "missed" and plan["summary"] == "Missed alarm"
    assert plan["body"] == "07:00 · Wake up" and plan["sound"] is None and plan["actions"] == []


def test_ring_of_an_alarm_that_is_off_or_gone():
    a = cd.new_alarm(7, 0, on=False)
    seven = at(JAKARTA, 2026, 12, 21, 7, 0).timestamp()
    assert clockring.prepare("alarm", a["id"], None, seven, JAKARTA, data_with(alarms=[a])) is None
    assert clockring.prepare("alarm", "gone", None, seven, JAKARTA, data_with()) is None


def test_snooze_rings_even_after_a_once_alarm_went_off():
    a = cd.new_alarm(7, 0, on=False, snooze=10)
    until = at(JAKARTA, 2026, 12, 21, 7, 10).timestamp()
    data = data_with(alarms=[a], snoozed={a["id"]: {"until": until, "unit": "u"}})
    plan = clockring.prepare("alarm", a["id"], until, until + 0.5, JAKARTA, data)
    assert plan["verdict"] == "ring" and data["snoozed"] == {}


def test_snooze_schedules_a_transient_ring():
    a = cd.new_alarm(7, 0, "Up", snooze=10)
    data = data_with(alarms=[a])
    run = FakeRun()
    assert clockring.snooze(data, a["id"], 10, 1000.0, run=run)
    assert data["snoozed"][a["id"]]["until"] == 1600.0
    argv = run.calls[0]
    assert argv[0] == "systemd-run" and argv[-5:] == ["--ring", "alarm", a["id"], "--due", "1600"]


def test_timer_ring_resets_and_stale_units_do_nothing():
    t = cd.new_timer(60, "Eggs")
    deadline = cd.timer_start(t, 1000.0)
    data = data_with(timers=[t])
    assert clockring.prepare("timer", t["id"], deadline - 300, deadline, JAKARTA, data) is None   # an old start
    plan = clockring.prepare("timer", t["id"], deadline, deadline + 0.3, JAKARTA, data)
    assert plan["verdict"] == "ring" and plan["actions"] == ["restart", "Restart", "dismiss", "Dismiss"]
    assert cd.timer_state(t, deadline + 1) == "idle"
    t2 = cd.new_timer(60, "Rice")
    d2 = cd.timer_start(t2, 1000.0)
    plan = clockring.prepare("timer", t2["id"], d2, d2 + 3600, JAKARTA, data_with(timers=[t2]))
    assert plan["verdict"] == "missed" and plan["summary"] == "Timer done"


def test_parse_ring_arguments():
    assert clockring.parse_args(["alarm", "ab12", "--due", "123"]) == ("alarm", "ab12", 123.0)
    assert clockring.parse_args(["timer", "x"]) == ("timer", "x", None)
    with pytest.raises(ValueError):
        clockring.parse_args(["focus", "x"])


# -------------------------------------------------- the app's files --
def test_launcher_desktop_file_and_host():
    from kiteapps import apphost
    spec = apphost.APPS["clock"]
    assert spec["app_id"] == "org.kiteos.Clock" and spec["prgname"] == "kite-clock"
    launcher = open(os.path.join(PKG, "usr", "bin", "kite-clock"), encoding="utf-8").read()
    assert "exec /usr/lib/kite/apps/kite-app clock /usr/lib/kite/apps/kite-clock " in launcher
    assert "--ring) exec /usr/lib/kite/apps/kite-clock " in launcher           # a ring never goes to the host
    cp = configparser.ConfigParser(interpolation=None)
    cp.read(os.path.join(PKG, "usr", "share", "applications", "kite-clock.desktop"), encoding="utf-8")
    e = cp["Desktop Entry"]
    assert e["Name"] == "Clock" and e["Icon"] == "kite-clock" and e["StartupWMClass"] == "kite-clock"
    app = open(os.path.join(APPS, "kite-clock"), encoding="utf-8").read()
    assert 'APP_ID = "org.kiteos.Clock"' in app and os.access(os.path.join(APPS, "kite-clock"), os.X_OK)
    for icon in ("scalable/apps/kite-clock.svg", "symbolic/actions/kite-clock-timer-symbolic.svg",
                 "symbolic/actions/kite-clock-alarm-symbolic.svg", "symbolic/actions/kite-clock-stopwatch-symbolic.svg",
                 "symbolic/actions/kite-clock-lap-symbolic.svg"):
        assert os.path.isfile(os.path.join(PKG, "usr", "share", "icons", "KiteOS", icon)), icon
    assert os.path.isfile(os.path.join(PKG, "usr", "share", "kite", "apps", "clock.css"))


def test_alarm_sounds_are_made_here_and_loop_short():
    render = open(os.path.join(ROOT, "artwork", "render-sounds.py"), encoding="utf-8").read()
    for sid, _name in cd.SOUNDS:
        assert '"alarm-%s.wav"' % sid in render
        with wave.open(cd.sound_file(sid)) as w:
            seconds = w.getnframes() / w.getframerate()
            assert w.getnchannels() == 1 and 1.5 < seconds < 3.0
    assert cd.sound_file("nonsense").endswith("alarm-chimes.wav")


# ------------------------------------------------- review fixes (2026-12-20) --
def test_each_start_of_a_timer_gets_its_own_unit():
    """Paused and started again within a second: the old and new transient
    units must not share a name (the cancel of one stopped the other)."""
    t = cd.new_timer(60, "Tea")
    cd.timer_start(t, 1000.3)
    first = cd.timer_pause(t, 1000.5)
    cd.timer_start(t, 1000.8)
    assert t["unit"] != first and t["unit"].startswith(cd.TIMER_PREFIX + t["id"] + "-")


def test_systemd_calls_run_in_order_on_one_worker():
    """A cancel always runs before the schedule that follows it."""
    import threading
    import time as _time
    done = []
    order = []
    w = cd.SerialWorker(post=lambda fn, *a: fn(*a))

    def slow_cancel():
        _time.sleep(0.2)
        order.append("cancel")

    w.run(slow_cancel)
    w.run(lambda: order.append("schedule") or True, lambda ok: done.append(ok))
    w.wait(5)
    assert order == ["cancel", "schedule"] and done == [True]
    assert threading.active_count() >= 1


def test_a_failed_schedule_leaves_the_timer_paused():
    t = cd.new_timer(60, "Eggs")
    cd.timer_start(t, 1000.0)
    unit = t["unit"]
    assert cd.schedule_failed(t, unit, 1010.0)
    assert cd.timer_state(t, 1011.0) == "paused" and t["left"] == 50.0 and t["unit"] == ""
    # a later start already replaced it: that one is left alone
    cd.timer_start(t, 1020.0)
    assert not cd.schedule_failed(t, unit, 1021.0) and cd.timer_state(t, 1021.0) == "running"


class EnablingRun(FakeRun):
    """systemctl that works as the real one does for enable/disable links."""

    def __init__(self, folder, rc=0):
        super().__init__(rc)
        self.folder = folder

    def __call__(self, argv, **kw):
        if self.rc == 0 and argv[2:3] == ["enable"]:
            wants = self.folder / "timers.target.wants"
            wants.mkdir(parents=True, exist_ok=True)
            for name in argv[3:]:
                link = wants / name
                if not os.path.lexists(link):
                    link.symlink_to(self.folder / name)
        return super().__call__(argv, **kw)


def test_an_alarm_that_never_got_enabled_is_repaired(sandbox):
    units = sandbox / "config" / "systemd" / "user"
    stamps = sandbox / "data" / "systemd" / "timers"
    a = cd.new_alarm(7, 0, "Morning", days=[0])
    name = "kite-clock-alarm-" + a["id"]
    changed, _removed, ok = cd.sync_units([a], run=EnablingRun(units, rc=1))     # no user manager yet
    assert changed == [name] and ok is False
    run = EnablingRun(units)
    changed, _removed, ok = cd.sync_units([a], run=run)          # the files are there; the link is not
    assert changed == [name] and ok
    assert ["systemctl", "--user", "enable", name + ".timer"] in run.calls
    stamps.mkdir(parents=True, exist_ok=True)
    (stamps / ("stamp-%s.timer" % name)).write_text("")          # systemd starts it: its stamp
    assert cd.sync_units([a], run=EnablingRun(units))[0] == []
    (stamps / ("stamp-%s.timer" % name)).unlink()                # enabled, but never started
    assert cd.sync_units([a], run=EnablingRun(units))[0] == [name]


def test_unit_files_quote_odd_paths(monkeypatch):
    monkeypatch.setattr(cd, "PROGRAM", "/opt/my apps/50%/kite-clock")
    a = cd.new_alarm(7, 0)
    text = cd.service_text(a, env={"XDG_CONFIG_HOME": "/home/x/my config/100%"})
    assert 'Environment="XDG_CONFIG_HOME=/home/x/my config/100%%"\n' in text
    assert 'ExecStart="/opt/my apps/50%%/kite-clock" --ring alarm ' + a["id"] + "\n" in text
    plain = cd.service_text(a, env={})
    assert "ExecStart=\"/opt/my apps/50%%/kite-clock\"" in plain


@pytest.mark.skipif(not shutil.which("systemd-analyze"), reason="systemd-analyze is not here")
def test_systemd_reads_the_quoted_unit(tmp_path, monkeypatch):
    folder = tmp_path / "a b%"
    folder.mkdir()
    prog = folder / "kite-clock"
    prog.write_text("#!/bin/sh\n")
    prog.chmod(0o755)
    monkeypatch.setattr(cd, "PROGRAM", str(prog))
    a = cd.new_alarm(7, 0)
    unit = tmp_path / ("kite-clock-alarm-%s.service" % a["id"])
    unit.write_text(cd.service_text(a, env={"XDG_CONFIG_HOME": str(folder)}))
    res = subprocess.run(["systemd-analyze", "verify", "--man=no", str(unit)], capture_output=True, text=True)
    assert res.returncode == 0 and "Invalid" not in res.stderr, res.stderr


def test_a_broken_settings_file_does_not_stop_clock(sandbox):
    path = cd.settings_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump({"alarms": [{"id": "a1", "hour": "seven", "minute": 0, "on": True},
                              {"id": "a2", "hour": 6, "minute": "x"},
                              {"id": "a3", "hour": 6, "minute": 30, "days": "Mon", "on": True},
                              "nonsense", None],
                   "timers": [{"id": "t1", "total": "ten"}, {"id": "t2", "total": 60, "left": "lots"}],
                   "snoozed": ["a1"], "stopwatch": {"laps": "x", "started": "y"},
                   "cities": "London"}, f)
    data = cd.load()
    assert [a["id"] for a in data["alarms"]] == ["a3"] and data["alarms"][0]["days"] == []
    assert [t["id"] for t in data["timers"]] == ["t2"] and data["timers"][0]["left"] == 60
    assert data["snoozed"] == {} and data["stopwatch"]["laps"] == [] and data["cities"] == []
    # and a ring of the broken alarm is nothing, not a crash
    assert clockring.prepare("alarm", "a1", None, 0.0, JAKARTA, data) is None
    with open(path, "w") as f:
        json.dump({"snoozed": {"a3": "soon", "a4": {"until": "x"}}, "alarms": {"a": 1}}, f)
    data = cd.load()
    assert data["snoozed"] == {} and data["alarms"] == []


# ---- feedbackd (kiteshell/feedback.py), where a computer has it ----
class FakeFeedback:
    def __init__(self):
        self.asked, self.ended = [], []

    def trigger(self, event, done=None, **kw):
        self.asked.append((event, kw))
        if done is not None:
            done(42)
        return True

    def end(self, event_id):
        self.ended.append(event_id)


def test_a_ring_buzzes_quietly_and_importantly_while_it_rings():
    fb, state = FakeFeedback(), {"buzz": 0}
    assert clockring.buzz(fb, "alarm", 300, state) is True
    assert fb.asked == [("alarm-clock-elapsed", {"profile": "quiet", "important": True, "timeout": 300})]
    assert state["buzz"] == 42                                       # ended with the ring (EndFeedback)
    clockring.buzz(fb, "timer", 0, state)
    assert fb.asked[-1] == ("timeout-completed", {"profile": "quiet", "important": True, "timeout": 1})
    assert clockring.buzz(None, "alarm", 300, {}) is False           # without feedbackd: nothing


def test_the_clock_uses_the_shells_feedback_client(monkeypatch):
    shell = os.path.join(PKG, "usr", "lib", "kite", "shell")
    monkeypatch.setattr(clockring, "SHELL_DIR", shell)
    fb = clockring.feedback_for(None)
    assert fb is not None and fb.app_id == "org.kiteos.Clock"
    ring = open(os.path.join(APPS, "kiteapps", "clockring.py"), encoding="utf-8").read()
    assert 'fb.end(state["buzz"])' in ring and "buzz(fb, kind, seconds, state)" in ring


# ---- a ring when the computer is not well ----
def test_the_day_summer_time_begins_has_a_line_of_its_own(monkeypatch):
    eve = at(LONDON, 2026, 3, 27, 12, 0)
    assert cd.skipped(cd.new_alarm(1, 30), eve, LONDON, 30) == ["2026-03-29 02:30:00"]
    assert cd.skipped(cd.new_alarm(1, 30, days=[0]), eve, LONDON, 30) == []          # the 29th is a Sunday
    assert cd.skipped(cd.new_alarm(2, 30), eve, LONDON, 30) == []
    assert cd.skipped(cd.new_alarm(1, 30), eve, JAKARTA) == []
    monkeypatch.setenv("TZ", "Europe/London")
    text = cd.timer_text(cd.new_alarm(1, 30))
    assert text.count("OnCalendar=") >= 2 and "OnCalendar=*-*-* 01:30:00\n" in text


def full_disk(monkeypatch, folder):
    real = cd.common.save_json

    def save_json(path, data, sync=False):
        if path.startswith(str(folder)):
            raise OSError(28, "No space left on device")
        real(path, data)
    monkeypatch.setattr(cd.common, "save_json", save_json)
    return lambda: monkeypatch.setattr(cd.common, "save_json", real)


def test_without_room_the_settings_are_kept_in_memory(sandbox, monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(sandbox / "run"))
    data = cd.load()
    cd.save(data)
    room_again = full_disk(monkeypatch, sandbox / "config")
    data["alarms"] = [cd.new_alarm(6, 45, "Flight")]
    with pytest.raises(OSError):
        cd.save(data)
    assert [a["name"] for a in cd.load()["alarms"]] == ["Flight"]
    room_again()
    cd.save(data)
    assert not os.path.exists(cd.spare_path())
    assert [a["name"] for a in cd.load()["alarms"]] == ["Flight"]


def test_an_alarm_rings_with_a_full_disk(sandbox, monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(sandbox / "run"))
    now = datetime.datetime.now(cd.local_zone())
    alarm = cd.new_alarm(now.hour, now.minute, "Flight")
    cd.save(dict(cd.load(), alarms=[alarm]))
    full_disk(monkeypatch, sandbox / "config")
    rung = []
    monkeypatch.setattr(clockring, "ring", lambda kind, item_id, plan, answered: rung.append(plan["verdict"]) or 0)
    monkeypatch.setattr(cd, "sync_units", lambda *a, **k: pytest.fail("no room for units either"))
    assert clockring.main(["alarm", alarm["id"]]) == 0 and rung == ["ring"]


RING = """
import sys, time
sys.path[:0] = [%(apps)r, %(shell)r]
from gi.repository import Gio, GLib
from kiteapps import clockring
said = []

class Slow:                             # GStreamer's first start: it holds everything up
    def __init__(self, _path):
        said.append("sound")
        time.sleep(.5)
    def stop(self):
        pass
clockring.Sound = Slow
if %(server)r:
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    node = Gio.DBusNodeInfo.new_for_xml("<node><interface name='org.freedesktop.Notifications'><method name='Notify'>"
        "<arg type='s' direction='in'/><arg type='u' direction='in'/><arg type='s' direction='in'/><arg type='s' direction='in'/><arg type='s' direction='in'/>"
        "<arg type='as' direction='in'/><arg type='a{sv}' direction='in'/><arg type='i' direction='in'/><arg type='u' direction='out'/></method></interface></node>")
    def called(_c, _s, _p, _i, _m, _args, call):
        said.append("card")
        call.return_value(GLib.Variant("(u)", (7,)))
    bus.register_object(clockring.NOTIFY_PATH, node.interfaces[0], called, None, None)
    Gio.bus_own_name_on_connection(bus, clockring.NOTIFY, Gio.BusNameOwnerFlags.NONE, None, None)
clockring.ring("alarm", "a1", {"summary": "s", "body": "b", "actions": [], "sound": "x"}, said.append, seconds=1)
print(" ".join(said))
"""


@pytest.mark.skipif(not shutil.which("dbus-run-session"), reason="no private bus")
@pytest.mark.parametrize("server,want", [(True, ["card", "sound", "missed"]), (False, ["sound", "missed"])])
def test_the_card_comes_before_the_sound_and_the_sound_without_a_shell(server, want):
    code = RING % {"apps": APPS, "shell": os.path.join(APPS, "..", "shell"), "server": server}
    out = subprocess.run(["dbus-run-session", "--", sys.executable, "-c", code], capture_output=True, text=True, timeout=30)
    assert out.stdout.split()[:len(want)] == want, out.stdout + out.stderr


def test_an_alarm_may_wake_the_computer():
    a = cd.new_alarm(7, 0, "Early")
    assert a["wake"] is False and "WakeSystem" not in cd.timer_text(a)
    text = cd.timer_text(dict(a, wake=True))
    assert "\nWakeSystem=true\nUnit=" in text and text.count("[Timer]") == 1
