"""Which calendars there are, and what stands in them. No GTK.

    ~/.local/share/kite/calendar/*.ics      one file, one calendar; "mine.ics" is this phone's own. A sync, or a person, may put
                                            others beside it: they are shown and changed like it
    ~/.config/kite/calendar.json            what is shown beside them (holidays, joint leave, birthdays), the usual reminder
    /usr/share/kite/mobile/holidays/ID.json Indonesia's holidays, for the years a decree has named; a new KiteOS brings the next

A file is written whole, beside the old one, and put in its place when it is on the disk. One that is damaged is never
written over: it is put aside under another name first, and the app says so. One that cannot be opened just now stays where it
is, and nothing is saved over it."""
import datetime as dt
import json
import os
import time

from . import ics

MINE = "mine.ics"
USUAL = {"holidays": None, "leave": True, "birthdays": True, "reminder": 15}
TOO_LARGE = 20 * 1024 * 1024
TOO_MANY = 20000                                    # events of a stranger's file


def read_file(path):
    """ics.Calendar of the file at PATH. ValueError: it is none; OSError: it cannot be read now."""
    if os.path.getsize(path) > TOO_LARGE:
        raise ValueError("too large")
    with open(path, "rb") as f:
        return ics.Calendar.read(ics.decode(f.read(TOO_LARGE + 1)))


def folder():
    return os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "kite", "calendar")


def settings_path():
    return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "kite", "calendar.json")


def holidays_dir():
    return os.environ.get("KITE_HOLIDAYS") or "/usr/share/kite/mobile/holidays"


def in_indonesia():
    return (os.environ.get("LC_TIME") or os.environ.get("LANG") or "")[3:5] == "ID" or \
        ics.local_name() in ("Asia/Jakarta", "Asia/Pontianak", "Asia/Makassar", "Asia/Jayapura")


def settings():
    out = dict(USUAL)
    try:
        with open(settings_path(), encoding="utf-8") as f:
            said = json.load(f)
        out.update({k: said[k] for k in USUAL if k in said and isinstance(said[k], (bool, int, type(None)))})
    except (OSError, ValueError, TypeError):
        pass
    if out["holidays"] is None:
        out["holidays"] = in_indonesia()
    return out


def _write(path, text):
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    new = "%s.%d.new" % (path, os.getpid())
    try:
        with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8", newline="") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(new, path)
    except OSError:
        try:
            os.unlink(new)
        except OSError:
            pass
        raise


def save_settings(**changes):
    now = settings()
    now.update(changes)
    _write(settings_path(), json.dumps(now))


class Given:
    """A day that stands in no file: a holiday, joint leave, somebody's birthday. Looks like an ics.Event to the screens."""
    all_day, repeats, odd, rule = True, False, False, None

    def __init__(self, kind, title, note="", uid=""):
        self.kind, self.title, self.note, self.place, self.uid = kind, title, note, "", uid

    def reminders(self):
        return []


class Store:
    def __init__(self):
        self.calendars = {}                         # file name -> ics.Calendar
        self.broken = []                            # names of files that could not be read
        self.closed = {}                            # those that could not be opened just now: name -> OSError
        self.stamps = {}
        self.settings = settings()
        self.holidays, self.born = {}, []
        self._again = None
        self.reread()

    # -- files
    def reread(self):
        """True when something is new: another program may have written, too."""
        new = False
        names = set()
        try:
            names = {n for n in os.listdir(folder()) if n.lower().endswith(".ics") and not n.startswith(".")}
        except OSError:
            pass
        for name in set(self.stamps) - names:
            new = self.calendars.pop(name, None) is not None or new
            self.stamps.pop(name, None)
        self.closed = {n: e for n, e in self.closed.items() if n in names}
        self.broken = [n for n in self.broken if n in names]
        for name in sorted(names):
            path = os.path.join(folder(), name)
            try:
                about = os.stat(path)
                stamp = about.st_mtime_ns, about.st_size
                if self.stamps.get(name) == stamp:
                    continue
                self.calendars[name] = read_file(path)
                self.stamps[name] = stamp
                self.broken = [n for n in self.broken if n != name]
                self.closed.pop(name, None)
            except OSError as e:                    # not today: tried again the next time, and what is known of it stays
                print("kite-calendar: %s: %s" % (name, e), flush=True)
                self.closed[name] = e
                continue
            except ValueError as e:
                self.stamps[name] = stamp
                self.closed.pop(name, None)
                print("kite-calendar: %s: %s" % (name, e), flush=True)
                self.calendars.pop(name, None)
                if name not in self.broken:
                    self.broken.append(name)
            new = True
        return self._given() or new

    def save(self, calendar):
        name = next((n for n, c in self.calendars.items() if c is calendar), MINE)
        path = os.path.join(folder(), name)
        if name in self.closed:
            raise self.closed[name]
        _write(path, calendar.text())
        about = os.stat(path)
        self.stamps[name] = about.st_mtime_ns, about.st_size

    def mine(self):
        if MINE not in self.calendars and MINE not in self.closed:
            path = os.path.join(folder(), MINE)
            if os.path.exists(path):                # it is there and cannot be read: it is kept
                os.replace(path, "%s.damaged-%s" % (path[:-4], time.strftime("%Y%m%d-%H%M%S")))
                self.broken = [n for n in self.broken if n != MINE]
            self.calendars[MINE] = ics.Calendar()
        return self.calendars.setdefault(MINE, ics.Calendar())

    def current(self, event):
        """EVENT as it stands now: while somebody looked at it its file may have been read anew, by an Undo, a sync or an
        invitation. None when it has gone."""
        whole = event.calendar
        if whole is not None and any(c is whole for c in self.calendars.values()) and any(e is event for e in whole.events):
            return event
        if event.uid:
            day = event.part.get("RECURRENCE-ID")
            return next((e for c in self.calendars.values() for e in c.events if e.uid == event.uid and
                         (e.part.get("RECURRENCE-ID") or day) == day), None)
        return next((e for c in self.calendars.values() for e in c.events if e.title == event.title and e.start == event.start), None)

    def take(self, found):
        """The events of FOUND, a file somebody sent, become ours, or go when they were called off. News of one day of a row
        leave the row alone."""
        gone = found.method == "CANCEL"
        ours = {e.uid: e for c in reversed(self.calendars.values()) for e in reversed(c.events) if e.uid}
        left = {}
        for event in found.events:
            old = ours.get(event.uid)
            if event.part.get("RECURRENCE-ID") and old is not None and not old.part.get("RECURRENCE-ID"):
                try:
                    key = event.replaces(old)
                except (ValueError, OverflowError):
                    continue
                before = old.others.pop(key, None)
                if before is not None:
                    left.setdefault(id(old.calendar), (old.calendar, []))[1].append(before.part)
                if gone:
                    old.leave_out(key)
                else:
                    old.others[key] = event
                    old.calendar.bring(event)
                continue
            if old is not None:
                parts = left.setdefault(id(old.calendar), (old.calendar, []))[1]
                parts += [old.part, *(o.part for o in old.others.values())]
            if not gone:
                (old.calendar if old is not None else self.mine()).add(event)
                if event.uid:
                    ours[event.uid] = event
            elif old is not None:
                del ours[event.uid]
        for calendar, parts in left.values():
            calendar.without(parts)

    # -- days that stand in no file
    def _given(self):
        before = self.holidays, self.born
        self.holidays = self._read_holidays() if self.settings["holidays"] else {}
        self.born = self._birthdays() if self.settings["birthdays"] else []
        return before != (self.holidays, self.born)

    def _read_holidays(self):
        if self._again is None:
            try:
                with open(os.path.join(holidays_dir(), "ID.json"), encoding="utf-8") as f:
                    self._again = json.load(f)
            except (OSError, ValueError):
                self._again = {}
        said = self._again
        out = {}
        for kind, days in (("leave", said.get("leave", ()) if self.settings["leave"] else ()), ("holiday", said.get("days", ()))):
            for day, name, local in days:
                out.setdefault(dt.date.fromisoformat(day), []).append((kind, name, local))
        return {"named": out, "every": said.get("every_year", ()), "until": said.get("until", 0)}

    @staticmethod
    def _birthdays():
        """[(month, day, year or None, name, uid)] from Contacts."""
        path = os.environ.get("KITE_CONTACTS_DB") or os.path.join(os.path.dirname(folder()), "calls", "contacts.db")
        if not os.path.exists(path):
            return []
        import re
        import sqlite3
        out = []
        try:
            book = sqlite3.connect("file:%s?mode=ro" % path, uri=True, timeout=0.5)
            try:
                for uid, name, card in book.execute("SELECT uid, name, card FROM people WHERE deleted IS NULL AND card LIKE '%BDAY%'"):
                    m = re.search(r"^BDAY[^:\r\n]*:(\d{4}|-)-?(\d\d)-?(\d\d)", card, re.M)
                    if m:
                        out.append((int(m.group(2)), int(m.group(3)), int(m.group(1)) if m.group(1) != "-" else None, name, uid))
            finally:
                book.close()
        except sqlite3.Error as e:
            print("kite-calendar: birthdays: %s" % e, flush=True)
        return sorted(out)

    def given(self, first, last):
        """[ics.Moment] of the days FIRST to LAST (dates, LAST with it)."""
        out = []
        day = first
        while day <= last:
            named = list(self.holidays.get("named", {}).get(day, ())) if self.holidays else []
            if self.holidays:
                named += [("holiday", name, local) for when, name, local in self.holidays["every"] if when == day.strftime("%m-%d")]
            for kind, name, local in sorted(named):
                out.append(ics.Moment(day, day + dt.timedelta(days=1), Given(kind, name, local)))
            for month, date, year, name, uid in self.born:
                on = (month, date) == (day.month, day.day) or (month, date) == (2, 29) and (day.month, day.day) == (2, 28) and \
                    (day + dt.timedelta(days=1)).day == 1
                if on:
                    age = day.year - year if year else 0
                    out.append(ics.Moment(day, day + dt.timedelta(days=1),
                                          Given("birthday", "%s's birthday" % name, "Turns %d" % age if 0 < age < 130 else "", uid)))
            day += dt.timedelta(days=1)
        return out

    # -- asking
    def between(self, first, last):
        """[ics.Moment] that touch the days FIRST to LAST (LAST with it), in order: whole days first."""
        begin = dt.datetime.combine(first, dt.time()).astimezone()
        end = dt.datetime.combine(last + dt.timedelta(days=1), dt.time()).astimezone()
        out = [m for c in self.calendars.values() for e in c.events for m in moments(e, begin, end)]
        return sorted(out + self.given(first, last), key=ics.order)

    def days(self, first, last):
        """{date: [ics.Moment]}, each on every day it touches."""
        out = {}
        for m in self.between(first, last):
            day, end = days_of(m)
            day = max(day, first)
            while day <= min(end, last):
                out.setdefault(day, []).append(m)
                day += dt.timedelta(days=1)
        return out

    def search(self, words, count=60):
        """Events with WORDS in them: those to come first, the nearest first, then those that were."""
        words = words.casefold().split()
        now = dt.datetime.now().astimezone()
        out = []
        for calendar in self.calendars.values():
            for event in calendar.events:
                text = " ".join((event.title, event.place, event.note)).casefold()
                if not all(w in text for w in words):
                    continue
                ahead = moments(event, now, now + dt.timedelta(days=800))
                if ahead:
                    out.append((0, (ics.order(ahead[0])), ahead[0]))
                else:
                    last = moments(event, event_day(event.start) - dt.timedelta(days=1), now)
                    if last:
                        out.append((1, (-ics.order(last[-1])[0].toordinal(),), last[-1]))
        out.sort(key=lambda entry: entry[:2])
        return [m for _late, _order, m in out[:count]]

    def find(self, uid):
        for calendar in self.calendars.values():
            event = calendar.by_uid(uid)
            if event is not None:
                return event
        return None


def moments(event, begin, end):
    """Event.between, but one event that breaks it does not take the calendar with it: no reminder would come any more, and the
    app would not open."""
    try:
        return event.between(begin, end)
    except (ValueError, OverflowError, ArithmeticError, TypeError) as e:
        print("kite-calendar: an event that cannot be worked out: %s" % e, flush=True)
        return []


def event_day(value):
    return value if isinstance(value, dt.datetime) else dt.datetime.combine(value, dt.time()).astimezone()


def days_of(m):
    """The first and the last day M touches."""
    if not isinstance(m.start, dt.datetime):
        return m.start, m.end - dt.timedelta(days=1)
    end = m.end.date()
    if m.end > m.start and m.end.time() == dt.time():       # until midnight is not the next day
        end -= dt.timedelta(days=1)
    return m.start.date(), end
