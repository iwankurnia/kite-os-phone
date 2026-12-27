"""Hurried hands, strangers' files and power cuts, by the thousand and at random: Calendar, its reminders, the keyboard's words, Weather.
SECONDS for each here; for an hour of it: a larger number. A failure says its seed."""
import datetime as dt
import itertools
import json
import os
import random
import re
import signal
import subprocess
import sys
import time
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
PACKAGES = os.path.join(HERE, "..", "..", "kiteos", "src", "packages")
LIB = os.path.join(PACKAGES, "kite-mobile", "usr", "lib", "kite", "mobile")
APPS = os.path.join(PACKAGES, "kite-shell", "usr", "lib", "kite", "apps")
for folder in (LIB, os.path.join(LIB, "kitemobile"), APPS, os.path.join(PACKAGES, "kite-shell", "usr", "lib", "kite", "ui")):
    sys.path.insert(0, folder)
from kiteplan import ics, remind  # noqa: E402
from kiteplan.store import Store  # noqa: E402
from kiteweather import data  # noqa: E402
import keymodel as K  # noqa: E402
import typist as T  # noqa: E402

SECONDS = 3
SEED = int(time.time())
NOW = int(dt.datetime(2027, 2, 1, 0, 0, tzinfo=dt.timezone.utc).timestamp())


@pytest.fixture
def home(tmp_path, monkeypatch):
    for name in ("XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME"):
        monkeypatch.setenv(name, str(tmp_path / name))
    monkeypatch.setenv("KITE_HOLIDAYS", str(tmp_path / "none"))
    return tmp_path


def seeds():
    end, n = time.monotonic() + SECONDS, 0
    while time.monotonic() < end:
        yield SEED * 1000 + n
        n += 1
    assert n > 4, "too slow to mean anything: %d" % n


def taken(argv, **_how):
    return types.SimpleNamespace(returncode=0)


def the_timer(home):
    with open(home / "XDG_CONFIG_HOME" / "systemd" / "user" / "kite-clock-calendar.timer", encoding="utf-8") as f:
        return re.search(r"OnCalendar=(\S+ \S+) UTC", f.read()).group(1)


# ------------------------------------------------------------ files of strangers --
WORDS = ["BEGIN:VEVENT", "END:VEVENT", "BEGIN:VALARM", "END:VALARM", "BEGIN:VTIMEZONE", "END:VTIMEZONE", "BEGIN:STANDARD", "END:STANDARD", "BEGIN:VCALENDAR", "END:VCALENDAR",
         "UID:a", "UID:b", "DTSTART:20270115T100000Z", "DTSTART;VALUE=DATE:20270115", "DTSTART;TZID=Odd:20270115T100000", "DTSTART;TZID=Europe/Berlin:20270328T023000",
         "DTEND:20270115T110000Z", "DTEND;VALUE=DATE:20270117", "DTEND:20260115T110000Z", "DURATION:PT1H", "DURATION:-P3W", "SUMMARY:Words", "LOCATION:Here", "TRIGGER:-PT15M", "TRIGGER:PT0S",
         "TRIGGER;RELATED=END:PT5M", "ACTION:DISPLAY", "RECURRENCE-ID:20270122T100000Z", "RECURRENCE-ID;VALUE=DATE:20270122", "EXDATE:20270116T100000Z,20270117T100000Z", "RDATE:20270401T100000Z",
         "RDATE;VALUE=DATE:20270402", "STATUS:CANCELLED", "METHOD:CANCEL", "METHOD:REQUEST", "TZID:Odd", "TZOFFSETTO:+0530", "TZOFFSETTO:-9999", "TZOFFSETFROM:+0000",
         "EXDATE;VALUE=DATE:20270122", "EXDATE;TZID=Europe/Berlin:20270122T000000", "RECURRENCE-ID;TZID=Europe/Berlin:20270122T100000", "RECURRENCE-ID:20270329T003000Z"]
RULE = {"FREQ": ["DAILY", "WEEKLY", "MONTHLY", "YEARLY", "HOURLY", ""], "INTERVAL": ["1", "2", "13", "0", "-4", "99999999999999999999"], "COUNT": ["1", "10", "0", "-1", "100000"],
        "UNTIL": ["20270301", "20270301T000000Z", "19990101", "99999999"], "BYDAY": ["MO", "-1FR,2TU", "53SU", "MO,TU,WE,TH,FR,SA,SU", "XX"], "BYMONTHDAY": ["31", "-1", "0", "1,15,-40"],
        "BYMONTH": ["2", "13", "1,6,12", "-1"], "BYSETPOS": ["1", "-1", "0", "400"], "WKST": ["SU", "MO", "??"]}


def strange(rnd):
    out = ["BEGIN:VCALENDAR"]
    for _ in range(rnd.randrange(1, 5)):
        out += ["BEGIN:VEVENT", rnd.choice(WORDS[12:16])]
        for _ in range(rnd.randrange(12)):
            out.append(rnd.choice(WORDS) if rnd.random() < .7 else "RRULE:" + ";".join("%s=%s" % (k, rnd.choice(RULE[k])) for k in rnd.sample(list(RULE), rnd.randrange(1, 6))))
        out.append("END:VEVENT")
    out.append("END:VCALENDAR")
    text = "\r\n".join(out)
    for _ in range(rnd.randrange(4) if rnd.random() < .4 else 0):               # and some of it broken
        at = rnd.randrange(len(text))
        text = text[:at] + rnd.choice(["", "9" * 30, ":", ";", "\"", "\r\n ", "\x00", "\u2028", "Z", "-"]) + text[at + rnd.randrange(3):]
    return text


# files the attack has found, for good
FOUND = ["""BEGIN:VCALENDAR
BEGIN:VEVENT
DTSTART;VALUE=DATE:20270115
RRULE:BYMONTHDAY=-1;UNTIL=19990101;INTERVAL=1;FREQ=WEEKLY
UID:a
END:VEVENT
BEGIN:VEVENT
DTSTART;TZID=Odd:20270115T100000
UID:a
RECURRENCE-ID;VALUE=DATE:20270122
DTEND:20270115T110000Z
END:VEVENT
END:VCALENDAR"""]


def test_strangers_calendars(home):
    remind.plan(Store(), NOW, taken)                                            # what is loaded once is not counted
    for seed in itertools.chain(range(len(FOUND)), seeds()):
        text = FOUND[seed] if seed < len(FOUND) else strange(random.Random(seed))
        began = time.monotonic()
        try:
            found = ics.Calendar.read(text)
        except ValueError:
            continue
        store = Store()
        try:
            store.take(found)
            store.take(ics.Calendar.read(text))                                 # the same once more: news of itself
            store.save(store.mine())
            again = Store()
            assert not again.broken and again.mine().text() == store.mine().text()
            assert len(again.mine().events) == len(store.mine().events)
            first, last = dt.date(2027, 1, 1), dt.date(2027, 4, 1)
            days = lambda s: sorted((str(m.start), str(m.end), m.event.title) for m in s.between(first, last))        # noqa: E731
            assert days(again) == days(store), "it means something else once it is written"
            remind.plan(again, NOW, taken)
            remind.due(again, NOW + 86400)
            again.search("words")
            for event in list(again.mine().events):                             # and it can be changed and deleted
                m = next(iter(event.between(dt.datetime(2027, 1, 1, tzinfo=ics.UTC), dt.datetime(2027, 4, 1, tzinfo=ics.UTC))), None)
                if m is not None and event.repeats:
                    day = event.stands_for(m)
                    event.leave_out(day)
                    left = event.between(dt.datetime(2027, 1, 1, tzinfo=ics.UTC), dt.datetime(2027, 4, 1, tzinfo=ics.UTC))
                    assert day not in [event.stands_for(x) for x in left], "a day that was left out is still there"
                    if left:                                                    # "this one and all after it"
                        day = event.stands_for(left[-1])
                        event.end_before(day)
                        event.calendar.tidy(event)
                        after = event.between(dt.datetime(2027, 1, 1, tzinfo=ics.UTC), dt.datetime(2027, 4, 1, tzinfo=ics.UTC))
                        assert not event.rule or all(event.stands_for(x) < day for x in after), "there is more after the end"
                event.set(title="Other", reminders=[5])
                event.calendar.remove(event)
            again.save(again.mine())
        except Exception as e:
            raise AssertionError("seed %d: %s: %s\n%s" % (seed, type(e).__name__, e, text)) from e
        assert time.monotonic() - began < 1.5, "seed %d took %.1f s\n%s" % (seed, time.monotonic() - began, text)
        os.unlink(home / "XDG_DATA_HOME" / "kite" / "calendar" / "mine.ics")


# ------------------------------------------------------------------- power cuts --
CUT = """
import datetime as dt, os, signal, sys, types
sys.path[:0] = [%r, %r, %r]
from kiteplan import ics, remind
from kiteplan.store import Store
what, steps, now = sys.argv[1], int(sys.argv[2]), float(sys.argv[3])
def counted(real):
    def call(*args, **named):
        global steps
        steps -= 1
        if steps < 0:
            os.kill(os.getpid(), signal.SIGKILL)
        return real(*args, **named)
    return call
store = Store()
for name in ("open", "replace", "unlink", "fsync", "makedirs"):
    setattr(os, name, counted(getattr(os, name)))
import builtins
builtins.open = counted(open)
run = counted(lambda argv, **_k: types.SimpleNamespace(returncode=0))
if what == "add":
    start = dt.datetime.fromtimestamp(now + 7200, ics.UTC)
    store.mine().add(ics.new_event("Second", start, start + dt.timedelta(hours=1), reminders=[30]))
    store.save(store.mine())
    remind.plan(None, now, run)
else:
    def tell(m, _now, **_k):
        with open(sys.argv[4], "a") as f:
            f.write(m.event.title + "\\n")
    remind.remind(store, now, tell, run)
""" % (LIB, APPS, os.path.join(PACKAGES, "kite-shell", "usr", "lib", "kite", "ui"))


def cut_everywhere(what, now, said, after):
    for steps in range(200):
        done = subprocess.run([sys.executable, "-B", "-c", CUT, what, str(steps), str(now), str(said)], env=dict(os.environ), capture_output=True, text=True)
        after(steps)
        if done.returncode != -signal.SIGKILL:
            assert done.returncode == 0, done.stderr
            assert steps > 8
            return
    raise AssertionError("it never came to its end")


def first_event(title="First", at=3600):
    store = Store()
    start = dt.datetime.fromtimestamp(NOW + at, ics.UTC)
    store.mine().add(ics.new_event(title, start, start + dt.timedelta(hours=1), reminders=[10]))
    store.save(store.mine())


def test_the_power_goes_at_every_step_of_a_new_event(home):
    first_event()

    def after(steps):
        titles = [e.title for e in Store().mine().events]
        assert titles in (["First"], ["First", "Second"]), (steps, titles)
        remind.plan(None, NOW, taken)                                           # the next start
        assert the_timer(home) == "2027-02-01 00:50:00", steps
        os.unlink(home / "XDG_DATA_HOME" / "kite" / "calendar" / "mine.ics")
        first_event()
    cut_everywhere("add", NOW, home / "said", after)


def test_the_power_goes_at_every_step_of_a_reminder(home):
    first_event()
    first_event("Later", 2 * 86400)
    said = home / "said"

    def after(steps):
        remind.remind(Store(), NOW + 3050, lambda m, _now, **_k: said.open("a").write(m.event.title + "\n"), taken)       # the next start
        told = said.read_text().split()
        assert told in (["First"], ["First", "First"]), (steps, told)            # twice rather than never
        assert the_timer(home) == "2027-02-02 23:50:00", steps
        said.unlink()
        remind._say_until(NOW)
    remind.plan(None, NOW, taken)
    cut_everywhere("remind", NOW + 3001, said, after)


def test_ten_at_once(home):
    """The app after each change, the timer, a set clock: whoever is last, the timer stands at the first reminder."""
    first_event()
    work = [subprocess.Popen([sys.executable, "-B", "-c", CUT, "add" if n == 0 else "remind", "9999", str(NOW), str(home / "said")], env=dict(os.environ)) for n in range(10)]
    assert [w.wait(60) for w in work] == [0] * 10
    assert the_timer(home) == "2027-02-01 00:50:00" and sorted(e.title for e in Store().mine().events) == ["First", "Second"]


def test_a_full_disk(home):
    """Nothing fits any more: what there was stays, whole."""
    first_event()
    memory = T.Memory()
    memory.heard("qwrtx", 2)
    memory.save()
    before = {p: p.read_bytes() for p in home.rglob("*") if p.is_file() and p.name not in (".said", ".lock")}
    code = """
import resource, sys
sys.path[:0] = [%r, %r, %r]
resource.setrlimit(resource.RLIMIT_FSIZE, (20, 20))
sys.argv = ["", "add", "9999", %r, ""]
from kiteplan.store import Store
from kiteplan import ics, remind
import datetime as dt
from kitemobile import typist
store, bad = Store(), 0
day = dt.date(2027, 1, 1)
store.mine().add(ics.new_event("Second", day, day + dt.timedelta(days=1)))
try:
    store.save(store.mine())
except OSError:
    bad += 1
memory = typist.Memory()
memory.heard("other", 2)
memory.save()
print(bad)
""" % (LIB, APPS, os.path.join(PACKAGES, "kite-shell", "usr", "lib", "kite", "ui"), str(NOW))
    out = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True, env=dict(os.environ))
    assert out.stdout.split()[-1:] == ["1"], out.stderr
    after = {p: p.read_bytes() for p in home.rglob("*") if p.is_file() and p.name not in (".said", ".lock")}
    assert {p: after.get(p) for p in before} == before
    assert set(after) == set(before), "half a file is left behind"


# ---------------------------------------------------------------- the keyboard --
class Slow:
    """An app that does what it is told later, and says what stands there later still; fingers that tap elsewhere meanwhile."""

    def __init__(self, rnd, typist):
        self.rnd, self.typist, self.todo, self.news = rnd, typist, [], []
        self.text, self.at = "the quick besok makan ", 22
        typist.said(self.text)

    def later(self, *what):
        self.todo.append(what)

    def work(self):
        """Some of what waits is done, in its order."""
        for _ in range(self.rnd.randrange(3)):
            if self.todo:
                kind, *more = self.todo.pop(0)
                if kind == "type":
                    count, gone, text = more
                    assert self.text[:self.at].endswith(gone) and len(gone) == count, "it takes %r away and there stands %r" % (gone, self.text[:self.at])
                    self.text = self.text[:self.at - count] + text + self.text[self.at:]
                    self.at += len(text) - count
                else:
                    self.at = min(more[0], len(self.text))
                self.news.append((self.text[:self.at], self.text[self.at:]))
        for _ in range(self.rnd.randrange(3)):
            if self.news:
                self.typist.said(*self.news.pop(0))


def test_a_slow_app_and_quick_fingers():
    words = "besok besol teh the hte makan mkan jl. dont i monday rapat xqzt saya syaa akan pergi".split()
    shared = T.Typist(os.path.join(PACKAGES, "kite-mobile", "usr", "share", "kite", "mobile", "words"), types.SimpleNamespace(
        words={}, pairs={}, unsaved=0, heard=lambda *_a: None, followed=lambda *_a: None, knows=lambda _w: False, save=lambda: None),
        {"suggest": True, "correct": True, "learn": True, "languages": ["id", "en"]})
    changed = 0
    for seed in seeds():
        rnd = random.Random(seed)
        shared.field(fresh=True)
        app = Slow(rnd, shared)
        try:
            for _ in range(60):
                what = rnd.random()
                if what < .06:                                                  # the cursor is put elsewhere; the news of the tap comes at once
                    app.later("move", rnd.randrange(len(app.text) + 1))
                    shared.tapped(T.time.monotonic() + 1)
                elif what < .12:
                    offers = shared.offers()
                    if offers:
                        answer = shared.choose(rnd.choice(offers)[0])
                        if answer:
                            app.later("type", answer[0], shared.gone if answer[0] else "", answer[1])
                elif what < .2:
                    answer = shared.backspace()
                    if answer is not None:
                        app.later("type", answer[0], shared.gone, answer[1])
                    else:
                        app.todo and app.work()
                        while app.todo:
                            app.work()
                        if app.at:
                            app.text, app.at = app.text[:app.at - 1] + app.text[app.at:], app.at - 1
                            app.news.append((app.text[:app.at], app.text[app.at:]))
                else:
                    for letter in rnd.choice(words) + rnd.choice([" ", " ", ". ", ", ", "@", "\n"]):
                        answer = shared.typed(letter)
                        app.later("type", *((answer[0], shared.gone, answer[1]) if answer else (0, "", letter)))
                        changed += answer is not None
                        app.work()
                app.work()
            while app.todo:
                app.work()
        except AssertionError as e:
            raise AssertionError("seed %d: %s" % (seed, e)) from e
    assert changed > 10, "nothing was put right: this shows nothing"


# ------------------------------------------------------------------- the weather --
def spoil(rnd, what, depth=0):
    if rnd.random() < .06:
        return rnd.choice([None, "x", -1, 1e300, 10 ** 400, [], {}, True, float("nan"), "9" * 5000, [None] * 3])
    if isinstance(what, dict):
        return {k: spoil(rnd, v, depth + 1) for k, v in what.items() if rnd.random() > .03}
    if isinstance(what, list):
        return [spoil(rnd, v, depth + 1) for v in what[:rnd.choice([len(what), len(what), 3])]]
    return what


def test_broken_weather(home):
    from test_weather import answer, hhmm
    place = {"name": "Bogor", "about": "", "lat": -6.6, "lon": 106.8}
    good = 0
    for seed in seeds():
        said = spoil(random.Random(seed), answer())
        try:
            w = data.Weather(place, NOW, said)
        except data.Trouble:
            continue
        good += 1
        try:
            data.write_line(w, hhmm)
            json.loads((home / "XDG_CACHE_HOME" / "kite" / "glance" / "weather.json").read_text())
            for now in (NOW, NOW + 7200, NOW + 9 * 86400, 0):
                w.current(now), w.rain(now), w.coming(now), data.rain_words(w, now, hhmm)
            for h in w.hours + w.days:
                w.there(h["at"]), data.means(h["code"])
        except Exception as e:
            raise AssertionError("seed %d: %s: %s" % (seed, type(e).__name__, e)) from e
    assert good
