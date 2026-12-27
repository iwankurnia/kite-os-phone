"""Calendar's files, repeats, reminders and the line on Home (kiteplan), without GTK."""
import datetime as dt
import json
import os
import sys
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "kiteos", "src", "packages", "kite-mobile", "usr", "lib", "kite", "mobile"))
from kiteplan import ics  # noqa: E402

JAKARTA = ics.zone("Asia/Jakarta")


def cal(*lines, head=""):
    return ics.Calendar.read("BEGIN:VCALENDAR\r\nVERSION:2.0\r\n%sBEGIN:VEVENT\r\nUID:a\r\n%s\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n" %
                             (head, "\r\n".join(lines)))


def days(calendar, first, last):
    begin = dt.datetime.combine(first, dt.time()).astimezone()
    end = dt.datetime.combine(last, dt.time()).astimezone()
    return [m.start if not isinstance(m.start, dt.datetime) else m.start.date() for e in calendar.events for m in e.between(begin, end)]


@pytest.fixture(autouse=True)
def in_jakarta(monkeypatch):
    monkeypatch.setenv("TZ", "Asia/Jakarta")
    time.tzset()


def d(text):
    return dt.date.fromisoformat(text)


# The answers are RFC 5545's own (page 123 on), or counted in a calendar
@pytest.mark.parametrize("start, rule, first, last, want", [
    ("20270102", "FREQ=DAILY;INTERVAL=10;COUNT=5", "2027-01-01", "2028-01-01", "0102 0112 0122 0201 0211"),
    ("20270105", "FREQ=WEEKLY;UNTIL=20270126", "2027-01-01", "2028-01-01", "0105 0112 0119 0126"),
    ("20270105", "FREQ=WEEKLY;INTERVAL=2;WKST=SU;BYDAY=TU,TH;COUNT=6", "2027-01-01", "2028-01-01", "0105 0107 0119 0121 0202 0204"),
    ("20270131", "FREQ=MONTHLY;COUNT=4", "2027-01-01", "2028-01-01", "0131 0331 0531 0731"),
    ("20270101", "FREQ=MONTHLY;BYMONTHDAY=-1;COUNT=3", "2027-01-01", "2028-01-01", "0131 0228 0331"),
    ("20270101", "FREQ=MONTHLY;BYDAY=1FR;COUNT=3", "2027-01-01", "2028-01-01", "0101 0205 0305"),
    ("20270125", "FREQ=MONTHLY;BYDAY=-1MO", "2027-05-01", "2027-07-01", "0531 0628"),
    ("20270113", "FREQ=MONTHLY;BYDAY=MO,TU,WE,TH,FR;BYSETPOS=-2;COUNT=3", "2027-01-01", "2028-01-01", "0128 0225 0330"),
    ("20270115", "FREQ=MONTHLY;INTERVAL=2;BYMONTHDAY=15", "2027-06-01", "2027-10-01", "0715 0915"),
    ("20240229", "FREQ=YEARLY", "2027-01-01", "2029-01-01", "0229"),
    ("20260817", "FREQ=YEARLY", "2045-01-01", "2046-01-01", "0817"),
    ("20270506", "FREQ=YEARLY;BYDAY=TH;BYMONTH=5;COUNT=3", "2027-01-01", "2028-01-01", "0506 0513 0520"),
    ("20270104", "FREQ=DAILY;BYDAY=MO,TU,WE,TH,FR", "2027-02-05", "2027-02-10", "0205 0208 0209"),
    ("20100101", "FREQ=DAILY", "2027-02-05", "2027-02-07", "0205 0206"),
])
def test_repeats(start, rule, first, last, want):
    found = days(cal("DTSTART;VALUE=DATE:" + start, "RRULE:" + rule), d(first), d(last))
    assert " ".join(x.strftime("%m%d") for x in found) == want


def test_a_repeat_keeps_its_hour_through_summer_time_there():
    calendar = cal("DTSTART;TZID=Europe/Berlin:20270324T090000", "DTEND;TZID=Europe/Berlin:20270324T100000", "RRULE:FREQ=WEEKLY;COUNT=2")
    found = calendar.events[0].between(dt.datetime(2027, 3, 1, tzinfo=JAKARTA), dt.datetime(2027, 4, 30, tzinfo=JAKARTA))
    assert [m.start.strftime("%d %H:%M") for m in found] == ["24 15:00", "31 14:00"]       # Berlin's clocks go on, Jakarta's do not


def test_one_day_is_left_out_and_one_is_moved():
    calendar = ics.Calendar.read("\n".join((
        "BEGIN:VCALENDAR", "BEGIN:VEVENT", "UID:x", "SUMMARY:Team", "DTSTART;TZID=Asia/Jakarta:20270104T100000", "DURATION:PT30M",
        "RRULE:FREQ=WEEKLY;COUNT=4", "EXDATE;TZID=Asia/Jakarta:20270111T100000", "END:VEVENT",
        "BEGIN:VEVENT", "UID:x", "SUMMARY:Team, later", "RECURRENCE-ID;TZID=Asia/Jakarta:20270118T100000", "DTSTART;TZID=Asia/Jakarta:20270119T140000",
        "DTEND;TZID=Asia/Jakarta:20270119T150000", "END:VEVENT", "END:VCALENDAR")))
    assert len(calendar.events) == 1
    found = calendar.events[0].between(dt.datetime(2027, 1, 1, tzinfo=JAKARTA), dt.datetime(2027, 3, 1, tzinfo=JAKARTA))
    assert [(m.start.strftime("%d %H:%M"), m.event.title) for m in found] == [("04 10:00", "Team"), ("19 14:00", "Team, later"), ("25 10:00", "Team")]


def test_what_others_write():
    """Outlook's zone names, folded lines, quoted colons, times without a zone, an alarm, a mailbox."""
    calendar = cal('DTSTART;TZID="SE Asia Standard Time":20270210T133000', 'DTEND;TZID="SE Asia Standard Time":20270210T143000',
                   "SUMMARY:Rapat\\, bulanan dengan orang ban", " yak\\; ruang 2", "ORGANIZER;CN=\"Sari: Kantor\":mailto:sari@example.org",
                   "BEGIN:VALARM", "TRIGGER:-PT15M", "ACTION:DISPLAY", "END:VALARM", head="METHOD:REQUEST\r\n")
    event = calendar.events[0]
    assert event.title == "Rapat, bulanan dengan orang banyak; ruang 2" and calendar.method == "REQUEST" and event.reminders() == [15]
    assert ics.here(event.start).strftime("%H:%M") == "13:30" and event.part.get("ORGANIZER").params["CN"] == '"Sari: Kantor"'
    floating = cal("DTSTART:20270210T080000").events[0]
    assert floating.start.strftime("%H:%M %z") == "08:00 +0700" and floating.end == floating.start


@pytest.mark.parametrize("text", ["", "hello", "BEGIN:VCARD\nEND:VCARD", "BEGIN:VEVENT\nEND:VEVENT", "\x00\xff" * 50, "BEGIN:VCALENDAR\n" * 20])
def test_what_is_no_calendar_is_said_to_be_none(text):
    with pytest.raises(ValueError):
        ics.Calendar.read(text)


def test_what_is_broken_does_not_take_the_rest_with_it():
    calendar = ics.Calendar.read("\n".join(("BEGIN:VCALENDAR", "BEGIN:VEVENT", "UID:1", "END:VEVENT", "BEGIN:VEVENT", "UID:2", "DTSTART:20271399",
                                            "END:VEVENT", "BEGIN:VEVENT", "UID:3", "DTSTART;VALUE=DATE:20270101", "RRULE:FREQ=SECONDLY", "END:VEVENT",
                                            "BEGIN:VEVENT", "UID:4", "DTSTART;VALUE=DATE:20270102", "RRULE:FREQ=MONTHLY;BYMONTHDAY=31;BYMONTH=2", "END:VEVENT",
                                            "END:VCALENDAR")))
    assert calendar.skipped == 2 and [e.uid for e in calendar.events] == ["3", "4"] and calendar.events[0].odd
    began = time.monotonic()
    assert days(calendar, d("2027-01-01"), d("2028-01-01")) == [d("2027-01-01")]            # the 31st of February never comes, and is not looked for for ever
    assert time.monotonic() - began < 1.0


def test_what_is_written_can_be_read_and_nothing_is_lost():
    text = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nX-WR-CALNAME:Work\r\nBEGIN:VEVENT\r\nUID:a\r\nDTSTART:20270101T010000Z\r\nDTEND:20270101T020000Z\r\n"
            "SUMMARY:Old\r\nX-ODD;P=1:kept\r\nATTENDEE;CN=Rina:mailto:r@example.org\r\nEND:VEVENT\r\nBEGIN:VTODO\r\nUID:t\r\nEND:VTODO\r\nEND:VCALENDAR\r\n")
    calendar = ics.Calendar.read(text)
    assert calendar.text() == text
    calendar.events[0].set(title="Nasi goreng; " + "ü" * 60, reminders=[10])
    again = ics.Calendar.read(calendar.text())
    assert again.events[0].title == "Nasi goreng; " + "ü" * 60 and again.events[0].reminders() == [10]
    assert "X-ODD;P=1:kept" in calendar.text() and "BEGIN:VTODO" in calendar.text() and "ATTENDEE;CN=Rina" in calendar.text()
    assert all(len(line.encode()) <= 75 for line in calendar.text().split("\r\n"))


def test_a_new_event_and_its_changes():
    start = dt.datetime(2027, 1, 4, 9, 0, tzinfo=JAKARTA)
    event = ics.new_event("Yoga", start, start + dt.timedelta(hours=1), rule="FREQ=WEEKLY", reminders=[30])
    calendar = ics.Calendar()
    calendar.add(event)
    assert event.part.get("DTSTART").params == {"TZID": "Asia/Jakarta"} and event.start == start
    event.leave_out(dt.datetime(2027, 1, 11, 9, 0, tzinfo=JAKARTA))
    event = ics.Calendar.read(calendar.text()).events[0]
    assert days(event.calendar, d("2027-01-01"), d("2027-01-31")) == [d("2027-01-04"), d("2027-01-18"), d("2027-01-25")]
    event.end_before(dt.datetime(2027, 1, 25, 9, 0, tzinfo=JAKARTA))
    assert days(event.calendar, d("2027-01-01"), d("2027-03-31")) == [d("2027-01-04"), d("2027-01-18")]
    whole = ics.new_event("Off", d("2027-01-04"), d("2027-01-06"))
    assert whole.all_day and "DTSTART;VALUE=DATE:20270104" in ics.alone(whole)
    event.calendar.remove(event)
    assert "VEVENT" not in event.calendar.text()


@pytest.mark.parametrize("rule, start, want", [
    ("FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR", "2027-01-04", "Every weekday"), ("FREQ=WEEKLY", "2027-01-04", "Every week"),
    ("FREQ=WEEKLY;INTERVAL=2;BYDAY=MO,WE", "2027-01-04", "Every 2 weeks on Mon, Wed"),
    ("FREQ=MONTHLY;BYDAY=-1FR;COUNT=3", "2027-01-29", "Every month on the last Friday, 3 times"),
    ("FREQ=YEARLY;UNTIL=20300101", "2027-01-01", "Every year, until 1 January 2030"),
])
def test_a_rule_in_words(rule, start, want):
    assert ics.Rule(rule).said_plainly(d(start)) == want


# ------------------------------------------------- the store, reminders --
@pytest.fixture
def place(tmp_path, monkeypatch):
    for name in ("XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME"):
        monkeypatch.setenv(name, str(tmp_path / name))
    monkeypatch.setenv("KITE_HOLIDAYS", os.path.join(HERE, "..", "..", "kiteos", "src", "packages", "kite-mobile", "usr", "share", "kite", "mobile", "holidays"))
    monkeypatch.delenv("KITE_CONTACTS_DB", raising=False)
    return tmp_path


def at(text):
    return dt.datetime.fromisoformat(text).replace(tzinfo=JAKARTA)


def put(store, title, start, end=None, **more):
    start = at(start) if "T" in start else d(start)
    end = (at(end) if "T" in end else d(end)) if end else start + (dt.timedelta(hours=1) if isinstance(start, dt.datetime) else dt.timedelta(days=1))
    event = ics.new_event(title, start, end, **more)
    store.mine().add(event)
    store.save(store.mine())
    return event


def test_the_store_keeps_and_finds(place):
    from kiteplan.store import Store
    store = Store()
    put(store, "Dentist", "2027-02-03T09:00", place="Jl. Merdeka 5")
    again = Store()
    assert [m.event.title for m in again.between(d("2027-02-03"), d("2027-02-03"))] == ["Dentist"]
    assert os.stat(os.path.join(str(place), "XDG_DATA_HOME", "kite", "calendar", "mine.ics")).st_mode & 0o777 == 0o600
    assert not store.reread() and [m.event.title for m in again.search("merdeka dent")] == ["Dentist"]


def test_a_damaged_file_is_kept_and_never_written_over(place):
    from kiteplan.store import Store
    folder = place / "XDG_DATA_HOME" / "kite" / "calendar"
    folder.mkdir(parents=True)
    (folder / "mine.ics").write_text("BEGIN:VCAL")
    store = Store()
    assert store.broken == ["mine.ics"]
    put(store, "New", "2027-02-03T09:00")
    assert [p.read_text() for p in folder.glob("*.damaged-*")] == ["BEGIN:VCAL"] and Store().broken == []


def test_holidays_and_birthdays(place, monkeypatch):
    import sqlite3
    from kiteplan import store as s
    path = place / "contacts.db"
    book = sqlite3.connect(path)
    book.execute("CREATE TABLE people (uid TEXT, name TEXT, card TEXT, deleted TEXT)")
    book.executemany("INSERT INTO people VALUES (?, ?, ?, ?)", [("1", "Rina", "FN:Rina\r\nBDAY:1990-08-17\r\n", None), ("2", "Leap", "BDAY:--02-29\r\n", None)])
    book.commit()
    monkeypatch.setenv("KITE_CONTACTS_DB", str(path))
    store = s.Store()                                   # in Jakarta the holidays are there by themselves
    named = [(m.event.kind, m.event.title, m.event.note) for m in store.between(d("2027-08-17"), d("2027-08-17"))]
    assert named == [("holiday", "Independence Day", "Proklamasi Kemerdekaan"), ("birthday", "Rina's birthday", "Turns 37")]
    assert [m.event.title for m in store.between(d("2027-02-28"), d("2027-02-28"))] == ["Leap's birthday"]
    said = json.load(open(os.path.join(s.holidays_dir(), "ID.json"), encoding="utf-8"))
    assert len(said["days"]) + len(said["every_year"]) == 18 and len(said["leave"]) == 8        # the decree's own count
    s.save_settings(leave=False)
    assert s.Store().between(d("2027-03-09"), d("2027-03-09")) == []
    s.save_settings(holidays=False)
    assert s.Store().between(d("2027-08-17"), d("2027-08-17"))[0].event.kind == "birthday"
    monkeypatch.setenv("TZ", "Europe/Berlin")
    monkeypatch.setenv("LANG", "de_DE.UTF-8")
    os.unlink(s.settings_path())
    assert not s.settings()["holidays"]


class Systemctl:
    def __init__(self, refuses=()):
        self.said, self.refuses = [], refuses

    def __call__(self, argv, **_how):
        import types
        self.said.append(" ".join(argv[2:]))
        return types.SimpleNamespace(returncode=1 if any(r in self.said[-1] for r in self.refuses) else 0)


@pytest.fixture
def clock(monkeypatch):
    sys.path.insert(0, os.path.join(HERE, "..", "..", "kiteos", "src", "packages", "kite-shell", "usr", "lib", "kite", "apps"))
    sys.path.insert(0, os.path.join(HERE, "..", "..", "kiteos", "src", "packages", "kite-shell", "usr", "lib", "kite", "ui"))


def test_the_timer_stands_at_the_next_reminder(place, clock):
    from kiteplan import remind
    from kiteplan.store import Store
    store, run = Store(), Systemctl()
    now = at("2027-02-01T08:00").timestamp()
    put(store, "Standup", "2027-02-01T09:00", rule="FREQ=DAILY", reminders=[10])
    put(store, "Trip", "2027-02-02", reminders=[360])                   # at six the evening before
    assert remind.plan(store, now, run)
    unit = place / "XDG_CONFIG_HOME" / "systemd" / "user" / "kite-clock-calendar.timer"
    assert "OnCalendar=2027-02-01 01:50:00 UTC" in unit.read_text() and "WakeSystem=true" in unit.read_text()
    assert run.said[-1] == "restart kite-clock-calendar.timer"
    said = []
    remind.remind(store, at("2027-02-01T08:50").timestamp(), lambda m, _now: said.append(m.event.title), run)
    assert said == ["Standup"] and "2027-02-01 11:00:00 UTC" in unit.read_text()
    # off for the night: one word for what is not over, none for what is
    remind.remind(store, at("2027-02-02T09:30").timestamp(), lambda m, _now: said.append(m.event.title), run)
    assert said == ["Standup", "Trip", "Standup"] and "2027-02-03 01:50:00 UTC" in unit.read_text()
    store.mine().remove(store.mine().events[0])
    remind.plan(store, at("2027-02-04T09:30").timestamp(), run)          # nothing left: the line on Home is known for two weeks, and no longer
    assert "2027-02-17" in unit.read_text() and "WakeSystem" not in unit.read_text()
    store.calendars, store.holidays = {}, {}
    remind.plan(store, at("2027-02-04T09:30").timestamp(), run)
    assert not unit.exists() and any(s.startswith("disable --now") for s in run.said)


def test_no_leave_to_set_the_clock_chip_is_no_reason_to_miss_it(place, clock):
    from kiteplan import remind
    from kiteplan.store import Store
    store = Store()
    put(store, "Standup", "2027-02-01T09:00", reminders=[10])
    calls = []

    def run(argv, **_how):
        import types
        calls.append(argv[2])
        return types.SimpleNamespace(returncode=1 if argv[2] == "restart" and calls.count("restart") == 1 else 0)
    assert remind.plan(store, at("2027-02-01T08:00").timestamp(), run)
    assert "WakeSystem" not in (place / "XDG_CONFIG_HOME" / "systemd" / "user" / "kite-clock-calendar.timer").read_text()


def test_the_line_on_home(place):
    from kiteplan import remind
    from kiteplan.store import Store
    sys.path.insert(0, os.path.join(HERE, "..", "..", "kiteos", "src", "packages", "kite-mobile", "usr", "lib", "kite", "mobile"))
    from phoneshell import glance
    store = Store()
    put(store, "Rapat tim", "2027-08-17T13:00")
    put(store, "Dentist", "2027-08-18T08:00")
    hhmm = lambda m: m.strftime("%H:%M")                                # noqa: E731
    now = at("2027-08-16T12:00")
    said = {}
    for entry in remind.lines(store, now, clock=hhmm):
        said[dt.datetime.fromtimestamp(entry["from"]).strftime("%d %H:%M")] = entry["text"]
    assert said["16 18:00"] == "Tomorrow: Independence Day" and said["17 00:00"] == "Rapat tim at 13:00"
    assert said["17 14:00"] == "Independence Day" and said["17 18:00"] == "Tomorrow at 08:00: Dentist" and said["18 00:00"] == "Dentist at 08:00"
    remind.write_lines(store, now)
    assert glance.read("event", at("2027-08-17T10:00").timestamp())["text"].startswith("Rapat tim at 1")
    assert glance.read("event", at("2027-08-18T10:00").timestamp()) is None and glance.read("event", at("2027-08-18T07:00").timestamp())["app"] == "kite-calendar"


def test_the_words_of_a_reminder(place):
    from kiteplan import remind
    from kiteplan.store import Store
    store = Store()
    event = put(store, "Dentist", "2027-02-03T09:00", place="Jl. Merdeka 5\nlantai 2")
    m = event.between(at("2027-02-01T00:00"), at("2027-03-01T00:00"))[0]
    hhmm = lambda x: x.strftime("%H:%M")                                # noqa: E731
    assert remind.text_of(m, at("2027-02-03T08:00"), hhmm) == "09:00 to 10:00 · Jl. Merdeka 5 lantai 2"
    assert remind.text_of(m, at("2027-02-02T18:00"), hhmm).startswith("Tomorrow, 09:00")


def test_the_weather_is_fetched_when_somebody_looks_and_it_is_old(tmp_path):
    from phoneshell import glance
    (tmp_path / "weather.json").write_text(json.dumps({"app": "kite-weather", "icon": "x", "old": 100, "lines": [
        {"text": "31°, rain at 4 pm", "from": 0, "until": 50}, {"text": "29°", "from": 50, "until": 150, "icon": "y"}]}))
    assert glance.read("weather", 20, str(tmp_path)) == {"text": "31°, rain at 4 pm", "icon": "x", "app": "kite-weather"}
    assert glance.read("weather", 60, str(tmp_path))["icon"] == "y" and glance.read("weather", 200, str(tmp_path)) is None
    assert glance.old(99, str(tmp_path)) is None and glance.old(101, str(tmp_path)) == ["kite-weather", "--fetch"]


def test_only_the_name_changes_and_the_zone_stays():
    calendar = cal("DTSTART;TZID=Europe/Berlin:20270324T090000", "DTEND;TZID=Europe/Berlin:20270324T100000", "RRULE:FREQ=WEEKLY", "SUMMARY:Call")
    calendar.events[0].set(title="Call Berlin", place="", note="", reminders=[10])
    assert "DTSTART;TZID=Europe/Berlin:20270324T090000" in calendar.text() and "SUMMARY:Call Berlin" in calendar.text()


def test_a_morning_that_comes_again_stays_on_its_day():
    """Six in Jakarta is the day before in UTC, where single events are written."""
    start = dt.datetime(2027, 1, 4, 6, 0, tzinfo=JAKARTA)               # a Monday
    event = ics.new_event("Run", start, start + dt.timedelta(hours=1))
    assert "DTSTART:20270103T230000Z" in ics.alone(event)
    event.set(start=start, end=start + dt.timedelta(hours=1), rule="FREQ=WEEKLY;BYDAY=MO,WE")
    calendar = ics.Calendar()
    calendar.add(event)
    assert days(calendar, d("2027-01-01"), d("2027-01-13")) == [d("2027-01-04"), d("2027-01-06"), d("2027-01-11")]
