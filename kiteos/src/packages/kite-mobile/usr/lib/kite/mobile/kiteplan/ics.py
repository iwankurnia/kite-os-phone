"""Calendar files (.ics, RFC 5545), read and written without losing what we do not know.

    cal = Calendar.read(text)       Component tree; cal.events: [Event]
    cal.text()                      as it was, but for what was changed
    event.between(a, b)             [Moment(start, end)] in local time, repeats worked out
    new_event(title, start, end)    a new one

A day-long event has dates, all others times with a zone. Times in a zone nobody knows here count as local ones.
What a rule says that is not worked out (every hour, BYHOUR, BYWEEKNO, BYYEARDAY): the event stands once, and
`event.odd` is True, so that the screen can say so. No GTK, nothing beside Python's own modules.
"""
import calendar as months
import collections
import datetime as dt
import os
import re
import uuid
import zoneinfo

UTC = dt.timezone.utc
DAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
MOST = 4000                     # repeats looked at for one event
Moment = collections.namedtuple("Moment", "start end event")

# What Outlook and Exchange call the zones people here meet; all others by their IANA name
WINDOWS = {"SE Asia Standard Time": "Asia/Jakarta", "Singapore Standard Time": "Asia/Singapore", "Tokyo Standard Time": "Asia/Tokyo",
           "Taipei Standard Time": "Asia/Taipei", "China Standard Time": "Asia/Shanghai", "Korea Standard Time": "Asia/Seoul",
           "India Standard Time": "Asia/Kolkata", "Arabian Standard Time": "Asia/Dubai", "Arab Standard Time": "Asia/Riyadh",
           "GMT Standard Time": "Europe/London", "W. Europe Standard Time": "Europe/Berlin", "Romance Standard Time": "Europe/Paris",
           "Central European Standard Time": "Europe/Warsaw", "E. Europe Standard Time": "Europe/Chisinau", "UTC": "UTC",
           "Eastern Standard Time": "America/New_York", "Central Standard Time": "America/Chicago",
           "Mountain Standard Time": "America/Denver", "Pacific Standard Time": "America/Los_Angeles",
           "AUS Eastern Standard Time": "Australia/Sydney", "W. Australia Standard Time": "Australia/Perth"}


def local_name():
    """This phone's zone by its IANA name, or None."""
    name = os.environ.get("TZ", "").lstrip(":")
    if not name:
        try:
            name = os.path.realpath("/etc/localtime").split("zoneinfo/", 1)[1]
        except IndexError:
            return None
    return name if zone(name) else None


def zone(name):
    try:
        return zoneinfo.ZoneInfo(WINDOWS.get(name, name).lstrip("/"))
    except (zoneinfo.ZoneInfoNotFoundError, ValueError, OSError):
        return None


def here(moment):
    """A time as this phone's clock shows it."""
    return moment.astimezone() if isinstance(moment, dt.datetime) else moment


# --------------------------------------------------------------- lines --
Line = collections.namedtuple("Line", "name params value")


def _unfold(text):
    return re.sub(r"\r?\n[ \t]", "", text.replace("\ufeff", "")).splitlines()


def _line(raw):
    """NAME;PARAM="a:b";OTHER=c:value"""
    quoted = False
    for i, c in enumerate(raw):
        if c == '"':
            quoted = not quoted
        elif c == ":" and not quoted:
            head, value = raw[:i], raw[i + 1:]
            break
    else:
        return None
    parts = re.findall(r'(?:[^;"]|"[^"]*")+', head)
    if not parts:
        return None
    params = {}
    for part in parts[1:]:
        key, sign, what = part.partition("=")
        if sign:
            params[key.upper()] = what
    return Line(parts[0].upper(), params, value)


def _fold(line):
    raw, out = line.encode("utf-8"), []
    while len(raw) > 74:
        cut = 74
        while raw[cut] & 0xC0 == 0x80:          # not in the middle of a letter
            cut -= 1
        out.append(raw[:cut])
        raw = b" " + raw[cut:]
    return b"\r\n".join([*out, raw]).decode("utf-8")


def unescape(value):
    return re.sub(r"\\(.)", lambda m: "\n" if m.group(1) in "nN" else m.group(1), value)


def escape(text):
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r\n", "\n").replace("\n", "\\n")


class Component:
    def __init__(self, name):
        self.name, self.lines, self.parts = name, [], []

    def get(self, name):
        return next((line for line in self.lines if line.name == name), None)

    def all(self, name):
        return [line for line in self.lines if line.name == name]

    def words(self, name):
        line = self.get(name)
        return unescape(line.value).strip() if line else ""

    def put(self, name, value, params=None):
        """Sets it (None: takes it out), in its old place."""
        at = next((i for i, line in enumerate(self.lines) if line.name == name), len(self.lines))
        self.lines = [line for line in self.lines if line.name != name]
        if value is not None:
            self.lines.insert(at, Line(name, params or {}, value))

    def write(self, out):
        out.append("BEGIN:" + self.name)
        for name, params, value in self.lines:
            out.append(_fold(name + "".join(";%s=%s" % p for p in params.items()) + ":" + value))
        for part in self.parts:
            part.write(out)
        out.append("END:" + self.name)


# --------------------------------------------------------------- times --
def _naive(value):
    m = re.fullmatch(r"(\d{4})(\d\d)(\d\d)(?:T(\d\d)(\d\d)(\d\d)?(Z)?)?", value.strip())
    if not m:
        raise ValueError("no time: %s" % value[:40])
    y, mo, d, h, mi, s, z = m.groups()
    if h is None:
        return dt.date(int(y), int(mo), int(d)), False
    return dt.datetime(int(y), int(mo), int(d), int(h), int(mi), min(59, int(s or 0))), bool(z)


def moment(line):
    """A date, or a time with its zone."""
    value, utc = _naive(line.value)
    if not isinstance(value, dt.datetime):
        return value
    if utc:
        return value.replace(tzinfo=UTC)
    name = line.params.get("TZID", "").strip('"')
    known = zone(name) if name else None
    return value.replace(tzinfo=known) if known else value.astimezone()


def duration(value):
    m = re.fullmatch(r"([+-]?)P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", value.strip())
    if not m or not any(m.groups()[1:]):
        raise ValueError("no duration: %s" % value[:40])
    w, d, h, mi, s = (int(x or 0) for x in m.groups()[1:])
    out = dt.timedelta(weeks=w, days=d, hours=h, minutes=mi, seconds=s)
    return -out if m.group(1) == "-" else out


def written(value, repeats=False):
    """(params, text) for DTSTART and the like. A time that comes again keeps its zone, or it would move with summer time."""
    if not isinstance(value, dt.datetime):
        return {"VALUE": "DATE"}, value.strftime("%Y%m%d")
    name = getattr(value.tzinfo, "key", None)
    if repeats and not name and zone(local_name() or ""):
        name = local_name()
        value = value.astimezone(zone(name))
    if repeats and name and name != "UTC":
        return {"TZID": name}, value.strftime("%Y%m%dT%H%M%S")
    return {}, value.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


# -------------------------------------------------------------- repeats --
class Rule:
    def __init__(self, text):
        said = dict(part.upper().split("=", 1) for part in text.strip().split(";") if "=" in part)
        self.text, self.said = text, said
        self.every = said.get("FREQ", "")
        self.step = max(1, int(said.get("INTERVAL") or 1))
        self.count = int(said["COUNT"]) if "COUNT" in said else None
        self.until = _naive(said["UNTIL"]) if "UNTIL" in said else None
        self.days = [(int(n or 0), DAYS.index(d)) for n, d in re.findall(r"([+-]?\d+)?(MO|TU|WE|TH|FR|SA|SU)", said.get("BYDAY", ""))]
        self.month_days = [int(x) for x in said.get("BYMONTHDAY", "").split(",") if x]
        self.in_months = [int(x) for x in said.get("BYMONTH", "").split(",") if x]
        self.places = [int(x) for x in said.get("BYSETPOS", "").split(",") if x]
        self.week = DAYS.index(said["WKST"]) if said.get("WKST") in DAYS else 0
        self.odd = self.every not in ("DAILY", "WEEKLY", "MONTHLY", "YEARLY") or \
            any(k in said for k in ("BYHOUR", "BYMINUTE", "BYSECOND", "BYWEEKNO", "BYYEARDAY", "RSCALE"))

    def _in_month(self, year, month, first):
        size = months.monthrange(year, month)[1]
        out = set()
        if self.month_days:
            out = {d if d > 0 else size + 1 + d for d in self.month_days}
            out = {dt.date(year, month, d) for d in out if 1 <= d <= size}
            if self.days:
                out = {d for d in out if any(d.weekday() == w for _n, w in self.days)}
        elif self.days:
            for n, w in self.days:
                all_ = [dt.date(year, month, d) for d in range(1, size + 1) if dt.date(year, month, d).weekday() == w]
                if n == 0:
                    out.update(all_)
                elif -len(all_) <= n <= len(all_):
                    out.add(all_[n - 1 if n > 0 else n])
        elif first.day <= size:
            out = {dt.date(year, month, first.day)}
        return sorted(out)

    def _period(self, k, first):
        """The days of the K-th day, week, month or year after FIRST."""
        k *= self.step
        if self.every == "DAILY":
            day = first + dt.timedelta(days=k)
            fits = (not self.in_months or day.month in self.in_months) and (not self.days or any(day.weekday() == w for _n, w in self.days)) \
                and (not self.month_days or day.day in self.month_days or day.day - months.monthrange(day.year, day.month)[1] - 1 in self.month_days)
            return [day] if fits else []
        if self.every == "WEEKLY":
            begin = first - dt.timedelta(days=(first.weekday() - self.week) % 7) + dt.timedelta(weeks=k)
            wanted = {w for _n, w in self.days} or {first.weekday()}
            out = [begin + dt.timedelta(days=i) for i in range(7) if (self.week + i) % 7 in wanted]
            out = [d for d in out if not self.in_months or d.month in self.in_months]
        elif self.every == "MONTHLY":
            year, month = divmod(first.year * 12 + first.month - 1 + k, 12)
            if year > 9998 or self.in_months and month + 1 not in self.in_months:
                return []
            out = self._in_month(year, month + 1, first)
        else:
            year = first.year + k
            if year > 9998:
                return []
            if self.in_months or not self.days or self.month_days:
                out = sorted(d for m in (self.in_months or (range(1, 13) if self.month_days else [first.month]))
                             for d in self._in_month(year, m, first))
            else:                                       # the N-th weekday of the year
                out = []
                for n, w in self.days:
                    all_ = [d for d in (dt.date(year, 1, 1) + dt.timedelta(days=i) for i in range(366)) if d.year == year and d.weekday() == w]
                    out += all_ if n == 0 else [all_[n - 1 if n > 0 else n]] if -len(all_) <= n <= len(all_) else []
                out.sort()
        if self.places:
            out = sorted({out[p - 1 if p > 0 else p] for p in self.places if -len(out) <= p <= len(out) and p})
        return out

    def days_from(self, first, after):
        """The days it falls on, from FIRST on; those well before AFTER may be left out when nobody counts them."""
        k = 0
        if self.count is None and after > first:
            gap = (after - first).days
            k = max(0, gap // ({"DAILY": 1, "WEEKLY": 7, "MONTHLY": 31, "YEARLY": 366}[self.every] * self.step) - 1)
        for _ in range(MOST):
            try:
                found = self._period(k, first)
            except OverflowError:
                return
            for day in found:
                if day >= first:
                    yield day
            k += 1

    def said_plainly(self, start):
        """In words, for the screen."""
        names = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
        unit = {"DAILY": "day", "WEEKLY": "week", "MONTHLY": "month", "YEARLY": "year"}.get(self.every)
        if self.odd or not unit:
            return "Repeats in its own way"
        out = "Every %s" % unit if self.step == 1 else "Every %d %ss" % (self.step, unit)
        days = sorted({w for _n, w in self.days})
        if self.every == "WEEKLY" and days and days != [start.weekday()]:
            out = ("Every weekday" if days == [0, 1, 2, 3, 4] else "%s on %s" % (out, ", ".join(names[d][:3] for d in days))) \
                if self.step == 1 or days != [0, 1, 2, 3, 4] else out + " on weekdays"
        elif self.every == "MONTHLY" and len(self.days) == 1 and self.days[0][0]:
            n, w = self.days[0]
            out += " on the %s %s" % ({1: "first", 2: "second", 3: "third", 4: "fourth", 5: "fifth", -1: "last"}.get(n, "%d." % n), names[w])
        if self.count:
            out += ", %d times" % self.count
        elif self.until:
            out += ", until %d %s" % (self.until[0].day, self.until[0].strftime("%B %Y"))
        return out


# --------------------------------------------------------------- events --
class Event:
    """One VEVENT; the changed single days of a repeated one are in `others`: {day it replaces: Event}."""

    def __init__(self, part, calendar=None):
        self.part, self.calendar = part, calendar
        self.others = {}
        self.read()

    def read(self):
        part = self.part
        self.uid = part.words("UID")
        self.title = part.words("SUMMARY") or "No title"
        self.place, self.note = part.words("LOCATION"), part.words("DESCRIPTION")
        self.start = moment(part.get("DTSTART"))
        self.all_day = not isinstance(self.start, dt.datetime)
        end, lasts = part.get("DTEND"), part.get("DURATION")
        try:
            self.end = moment(end) if end else self.start + duration(lasts.value) if lasts else None
        except (ValueError, OverflowError):
            self.end = None
        if self.end is None or isinstance(self.end, dt.datetime) == self.all_day or self.end < self.start:
            self.end = self.start
        if self.all_day and self.end <= self.start:
            self.end = self.start + dt.timedelta(days=1)
        self.rule, self.odd = None, False
        rule = part.get("RRULE")
        if rule:
            try:
                self.rule = Rule(rule.value)
                self.odd = self.rule.odd
            except (ValueError, KeyError, IndexError):
                self.odd = True
            if self.odd:
                self.rule = None
        self.without = set()
        for line in part.all("EXDATE"):
            for value in line.value.split(","):
                try:
                    self.without.add(self._key(moment(line._replace(value=value))))
                except ValueError:
                    pass
        self.more = []
        for line in part.all("RDATE"):
            if line.params.get("VALUE") != "PERIOD":
                for value in line.value.split(","):
                    try:
                        self.more.append(moment(line._replace(value=value)))
                    except ValueError:
                        pass
        self.cancelled = part.words("STATUS").upper() == "CANCELLED"

    @staticmethod
    def _key(value):
        return value.astimezone(UTC) if isinstance(value, dt.datetime) else value

    @property
    def repeats(self):
        return self.rule is not None or bool(self.more)

    def reminders(self):
        """Minutes before the start, [int]; what is told after it, by mail or at a fixed time is left out."""
        out = set()
        for alarm in self.part.parts:
            trigger = alarm.get("TRIGGER") if alarm.name == "VALARM" else None
            if trigger is None or trigger.params.get("RELATED") == "END" or alarm.words("ACTION").upper() == "EMAIL":
                continue
            try:
                before = -duration(trigger.value)
            except ValueError:
                continue
            if before >= dt.timedelta(0) or self.all_day:       # on the morning of a whole day: "after" its midnight
                out.add(int(before.total_seconds() // 60))
        return sorted(out)

    def between(self, begin, end):
        """[Moment] that touch BEGIN to END (times with a zone), the first one first."""
        lasts = self.end - self.start
        out = []

        def take(start, event=self, length=lasts):
            stop = start + length
            a, b = (start, stop) if not event.all_day else \
                (dt.datetime.combine(start, dt.time()).astimezone(), dt.datetime.combine(stop, dt.time()).astimezone())
            if a < end and (b > begin or a >= begin):
                out.append(Moment(here(start), here(stop), event))
        if self.cancelled:
            return []
        starts = {}
        if self.rule is None:
            starts[self._key(self.start)] = self.start
        else:
            first = self.start.date() if not self.all_day else self.start
            last = (end + dt.timedelta(days=2)).date()
            until = self.rule.until
            number = 0
            for day in self.rule.days_from(first, (begin - lasts - dt.timedelta(days=2)).date()):
                start = day if self.all_day else self._at(day)
                if until and self._after(start, until):
                    break
                number += 1
                if day > last or self.rule.count and number > self.rule.count:
                    break
                starts[self._key(start)] = start
        for start in self.more:
            starts.setdefault(self._key(start), start)
        for key, start in starts.items():
            if key in self.without or key in self.others:
                continue
            take(start)
        for other in self.others.values():
            if not other.cancelled:
                take(other.start, other, other.end - other.start)
        return sorted(out, key=lambda m: order(m))

    def _at(self, day):
        """That day at the hour of the start, as the clock on its wall shows it."""
        return dt.datetime.combine(day, self.start.time()).replace(tzinfo=self.start.tzinfo) if getattr(self.start.tzinfo, "key", None) or \
            self.start.tzinfo is UTC else dt.datetime.combine(day, self.start.time()).astimezone()

    @staticmethod
    def _after(start, until):
        value, utc = until
        if not isinstance(start, dt.datetime):
            return start > (value.date() if isinstance(value, dt.datetime) else value)
        if not isinstance(value, dt.datetime):
            return start.date() > value
        return start > value.replace(tzinfo=UTC) if utc else start.replace(tzinfo=None) > value

    # -- changing
    def set(self, title=None, start=None, end=None, place=None, note=None, rule=False, reminders=None):
        """What is None (for RULE: False) stays."""
        part = self.part
        if title is not None:
            part.put("SUMMARY", escape(title))
        for name, value in (("LOCATION", place), ("DESCRIPTION", note)):
            if value is not None and value != part.words(name):
                part.put(name, escape(value) or None)
        if rule is not False:
            part.put("RRULE", rule or None)
        if start is not None:
            repeats = part.get("RRULE") is not None or part.get("RDATE") is not None
            params, text = written(start, repeats)
            part.put("DTSTART", text, params)
            params, text = written(end, repeats)
            part.put("DTEND", text, params)
            part.put("DURATION", None)
            if self.start != start or rule is not False:        # its single exceptions belonged to the old times
                if self._key(self.start) != self._key(start):
                    part.put("EXDATE", None)
                    self.others = {}
        if reminders is not None and reminders != self.reminders():
            part.parts = [p for p in part.parts if p.name != "VALARM"]
            for minutes in reminders:
                alarm = Component("VALARM")
                alarm.put("ACTION", "DISPLAY")
                alarm.put("DESCRIPTION", escape(self.title if title is None else title))
                alarm.put("TRIGGER", "%sPT%dM" % ("-" if minutes >= 0 else "", abs(minutes)))
                part.parts.append(alarm)
        self.touched()
        self.read()

    def touched(self):
        now = dt.datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        self.part.put("DTSTAMP", now)
        self.part.put("LAST-MODIFIED", now)
        self.part.put("SEQUENCE", str(int(self.part.words("SEQUENCE") or 0) + 1) if self.part.words("SEQUENCE").isdigit() else "0")

    def leave_out(self, start):
        """That one time does not happen."""
        key = self._key(start)
        if key in self.others:
            del self.others[key]
        params, text = written(start, True) if self.start.tzinfo is not UTC else written(start)
        if not self.all_day and "TZID" in params and getattr(self.start.tzinfo, "key", None):
            text = start.astimezone(self.start.tzinfo).strftime("%Y%m%dT%H%M%S")
            params = {"TZID": self.start.tzinfo.key}
        self.part.lines.append(Line("EXDATE", params, text))
        self.touched()
        self.read()

    def end_before(self, start):
        """Nothing from START on: the rule gets an end."""
        said = {k: v for k, v in self.rule.said.items() if k not in ("COUNT", "UNTIL")}
        said["UNTIL"] = (start - dt.timedelta(days=1)).strftime("%Y%m%d") if self.all_day else \
            (start - dt.timedelta(seconds=1)).astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
        self.others = {k: v for k, v in self.others.items() if k < self._key(start)}
        self.part.put("RRULE", ";".join("%s=%s" % item for item in said.items()))
        self.touched()
        self.read()


def order(m):
    """Whole days before the hours of their day."""
    if isinstance(m.start, dt.datetime):
        return m.start.date(), 1, m.start.astimezone(UTC).replace(tzinfo=None), m.event.title
    return m.start, 0, dt.datetime.min, m.event.title


def event_start(what):
    """The start of an event or a moment as a time, a whole day's at its midnight."""
    return what.start if isinstance(what.start, dt.datetime) else dt.datetime.combine(what.start, dt.time()).astimezone()


class Calendar:
    def __init__(self):
        self.root = Component("VCALENDAR")
        self.root.put("VERSION", "2.0")
        self.root.put("PRODID", "-//KiteOS//Calendar//EN")
        self.events = []
        self.skipped = 0

    @classmethod
    def read(cls, text):
        """Raises ValueError when it is no calendar. Several in one file become one."""
        self, stack, roots = cls(), [], []
        for raw in _unfold(text):
            line = _line(raw) if raw.strip() else None
            if line is None:
                continue
            if line.name == "BEGIN":
                part = Component(line.value.strip().upper())
                (stack[-1].parts if stack else roots).append(part)
                stack.append(part)
                if len(stack) > 8:
                    raise ValueError("not a calendar")
            elif line.name == "END":
                if stack and stack[-1].name == line.value.strip().upper():
                    stack.pop()
            elif stack:
                stack[-1].lines.append(line)
        roots = [r for r in roots if r.name == "VCALENDAR"]
        if not roots:
            raise ValueError("not a calendar")
        self.root = roots[0]
        for other in roots[1:]:
            self.root.parts += other.parts
        changed = []
        for part in self.root.parts:
            if part.name != "VEVENT":
                continue
            try:
                event = Event(part, self)
            except (ValueError, AttributeError, OverflowError):
                self.skipped += 1               # no start, or no time that exists: it stays in the file
                continue
            (changed if part.get("RECURRENCE-ID") else self.events).append(event)
        by = {e.uid: e for e in self.events if e.uid}
        for event in changed:
            whole = by.get(event.uid)
            if whole is None:                   # one day out of a row we do not have
                self.events.append(event)
                continue
            try:
                whole.others[Event._key(moment(event.part.get("RECURRENCE-ID")))] = event
            except ValueError:
                self.skipped += 1
        return self

    @property
    def method(self):
        return self.root.words("METHOD").upper()

    @property
    def name(self):
        return self.root.words("X-WR-CALNAME")

    def text(self):
        out = []
        self.root.write(out)
        return "\r\n".join(out) + "\r\n"

    def add(self, event):
        event.calendar = self
        self.events.append(event)
        self.root.parts += [event.part, *(o.part for o in event.others.values())]

    def remove(self, event):
        gone = {id(event.part), *(id(o.part) for o in event.others.values())}
        self.root.parts = [p for p in self.root.parts if id(p) not in gone]
        self.events.remove(event)

    def tidy(self, event):
        """After an event lost changed days of its own."""
        kept = {id(o.part) for o in event.others.values()}
        self.root.parts = [p for p in self.root.parts if not (p.name == "VEVENT" and p.words("UID") == event.uid and
                                                              p.get("RECURRENCE-ID") and id(p) not in kept)]

    def by_uid(self, uid):
        return next((e for e in self.events if e.uid == uid), None) if uid else None


def new_event(title, start, end, **more):
    part = Component("VEVENT")
    part.put("UID", "%s@kiteos" % uuid.uuid4())
    params, text = written(start)
    part.put("DTSTART", text, params)
    event = Event(part)
    event.set(title=title, start=start, end=end, **more)
    return event


def alone(event):
    """One event as a file of its own, to send."""
    out = Calendar()
    out.root.parts = [event.part, *(o.part for o in event.others.values())]
    return out.text()
