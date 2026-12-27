"""Reminders, and the line on Home. No GTK, no process that stays.

One systemd timer of the person's, kite-clock-calendar, stands at the next reminder there is; what it starts says it, sets
the timer to the one after and ends. It is named like Clock's, because kite-powerd looks for those: the clock chip wakes the
phone for it, and the phone stays up until it was said (docs/BACKGROUND.md). A reminder whose time went by with the phone off
is said at the next start, as long as the event is not over.

The line on Home is worked out for two weeks at once, with the time each holds, so nobody has to wake to change it."""
import datetime as dt
import json
import os
import sys
import time

from . import ics
from .store import Store, days_of, event_day, folder

UNIT = "kite-clock-calendar"
AHEAD = 400                     # days that are looked through for the next reminder
LINES = 14                      # days that the line on Home is known for
LATE = 3600                     # s after its start an event is still worth a word
PROGRAM = os.environ.get("KITE_CALENDAR_PROGRAM", "/usr/bin/kite-calendar")


def when_of(m, minutes):
    """The Unix time of a reminder MINUTES before M. For a whole day they count from its midnight, below nought after it."""
    return event_day(m.start).timestamp() - minutes * 60


def coming(store, after, days=AHEAD):
    """[(unix time, moment)] of all reminders after AFTER, in order."""
    begin = dt.datetime.fromtimestamp(after - LATE).astimezone()
    out = []
    for calendar in store.calendars.values():
        for event in calendar.events:
            most = [r for e in (event, *event.others.values()) for r in e.reminders()]
            if not most:
                continue
            for m in event.between(begin - dt.timedelta(days=1), begin + dt.timedelta(days=days + max(0, max(most)) // 1440 + 1)):
                out += [(when_of(m, r), m) for r in m.event.reminders() if when_of(m, r) > after]
    return sorted(out, key=lambda entry: entry[0])


# ----------------------------------------------------------- in words --
def clock(moment):
    from kitecalls import conf
    return conf.clock(moment.timestamp())


def words(m, now, clock=clock):
    """"Team sync at 13:00", "Tomorrow at 8:00: Dentist", "Independence Day"."""
    day, _last = days_of(m)
    today = now.date()
    if isinstance(m.start, dt.datetime):
        if day == today:
            return "%s at %s" % (m.event.title, clock(m.start))
        return "Tomorrow at %s: %s" % (clock(m.start), m.event.title) if day > today else "%s until %s" % (m.event.title, clock(m.end))
    return m.event.title if day <= today else "Tomorrow: %s" % m.event.title


def line_at(moments, now):
    """What Home says at NOW, or None: what runs or comes next today; in the evening also what tomorrow begins with; a holiday when
    there is nothing with an hour."""
    today, whole = now.date(), None
    for m in moments:
        first, last = days_of(m)
        if isinstance(m.start, dt.datetime):
            begun_long = now - m.start > dt.timedelta(hours=1) and last > first
            if m.end >= now and m.start.date() == today and not begun_long:
                return m
            if now.hour >= 18 and first == today + dt.timedelta(days=1) and m.start.hour < 12 and whole is None:
                return m
        elif first <= today <= last and whole is None:
            whole = m
    if whole is None and now.hour >= 18:
        whole = next((m for m in moments if not isinstance(m.start, dt.datetime) and days_of(m)[0] == today + dt.timedelta(days=1)), None)
    return whole


def lines(store, now, days=LINES, clock=clock):
    """[{"text", "from", "until"}], Unix times, for DAYS days."""
    moments = store.between(now.date(), now.date() + dt.timedelta(days=days))
    turns = {now}
    for n in range(days + 1):
        day = dt.datetime.combine(now.date() + dt.timedelta(days=n), dt.time())
        turns |= {day.astimezone(), day.replace(hour=18).astimezone()}
    for m in moments:
        if isinstance(m.start, dt.datetime):
            turns |= {m.start, m.end + dt.timedelta(seconds=1), m.start + dt.timedelta(seconds=3601)}
    turns = sorted(t for t in turns if now <= t <= now + dt.timedelta(days=days))
    # timed ones first: line_at takes the first that fits
    ordered = sorted(moments, key=lambda m: (not isinstance(m.start, dt.datetime), ics.order(m)))
    out = []
    for at, until in zip(turns, [*turns[1:], now + dt.timedelta(days=days)]):
        found = line_at(ordered, at)
        if found is None:
            continue
        text = words(found, at, clock)
        if out and out[-1]["text"] == text and out[-1]["until"] == int(at.timestamp()):
            out[-1]["until"] = int(until.timestamp())
        else:
            out.append({"text": text, "from": int(at.timestamp()), "until": int(until.timestamp())})
    return [entry for entry in out if entry["until"] > entry["from"]]


def write_lines(store, now=None):
    now = now or dt.datetime.now().astimezone()
    place = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "kite", "glance")
    path = os.path.join(place, "event.json")
    said = {"icon": "kite-calendar", "app": "kite-calendar", "lines": lines(store, now)}
    os.makedirs(place, exist_ok=True)
    try:
        with open(path, encoding="utf-8") as f:
            if json.load(f) == said:
                return
    except (OSError, ValueError):
        pass
    with open(path + ".new", "w", encoding="utf-8") as f:
        json.dump(said, f, ensure_ascii=False)
    os.replace(path + ".new", path)


# --------------------------------------------------------------- timer --
def set_timer(epoch, run=None, wakes=True):
    """The timer at EPOCH, or none (None); WAKES: the phone gets up for it. Returns False when systemd did not take it."""
    import subprocess
    from kiteapps import clockdata as cd
    run = run or subprocess.run
    base = os.path.join(cd.unit_dir(), UNIT)
    if epoch is None:
        if not os.path.exists(base + ".timer"):
            return True
        cd.systemctl(["disable", "--now", UNIT + ".timer"], run)
        for end in (".timer", ".service"):
            if os.path.exists(base + end):
                os.unlink(base + end)
        return cd.systemctl(["daemon-reload"], run)
    timer = ("# Written by KiteOS Calendar: the next reminder\n[Unit]\nDescription=KiteOS Calendar: the next reminder\n\n[Timer]\n"
             "OnCalendar=%s\nAccuracySec=1s\nPersistent=true\n%s\n[Install]\nWantedBy=timers.target\n" % (cd.utc_calendar(epoch), cd.WAKE if wakes else ""))
    service = ("# Written by KiteOS Calendar\n[Unit]\nDescription=KiteOS Calendar: a reminder\n\n[Service]\nType=oneshot\nExecStart=%s --remind\n%s\n" %
               (PROGRAM, "\n".join(cd.PHONE_PLACE)))
    try:
        with open(base + ".timer", encoding="utf-8") as f:
            old = f.read()
            same = old == timer or wakes and old == timer.replace(cd.WAKE, "")
    except OSError:
        same = False
    if same and cd.systemctl(["is-active", "--quiet", UNIT + ".timer"], run):
        return True
    os.makedirs(cd.unit_dir(), exist_ok=True)
    stamp = os.path.join(cd.stamp_dir(), "stamp-%s.timer" % UNIT)       # Persistent: the new time has not been missed
    if os.path.exists(stamp):
        os.unlink(stamp)
    for wake in (True, False) if wakes else (False,):                                          # not allowed to set the clock chip: kite-powerd does it for us
        for end, text in ((".timer", timer if wake else timer.replace(cd.WAKE, "")), (".service", service)):
            with open(base + end + ".new", "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(base + end + ".new", base + end)
        if cd.systemctl(["daemon-reload"], run) and cd.systemctl(["enable", UNIT + ".timer"], run) and \
                cd.systemctl(["restart", UNIT + ".timer"], run):
            return True
    return False


def _said_path():
    return os.path.join(folder(), ".said")


def said_until():
    try:
        with open(_said_path(), encoding="utf-8") as f:
            return float(f.read())
    except (OSError, ValueError):
        return None


def _say_until(epoch):
    os.makedirs(folder(), mode=0o700, exist_ok=True)
    with open(_said_path() + ".new", "w", encoding="utf-8") as f:
        f.write("%d" % epoch)
    os.replace(_said_path() + ".new", _said_path())


def plan(store=None, now=None, run=None):
    """After every change: the timer and the line. Returns False when nothing would remind."""
    store = store or Store()
    now = now or time.time()
    if said_until() is None:
        _say_until(now)
    write_lines(store, dt.datetime.fromtimestamp(now).astimezone())
    ahead = []
    for days in (3, 30, AHEAD):                         # a year of everything is only looked through when there is little
        ahead = coming(store, now, days)
        if ahead and ahead[0][0] <= now + days * 86400:
            break
    again = now + (LINES - 1) * 86400                   # nothing to remind of till then: the line is known for two weeks only
    if ahead and ahead[0][0] <= again:
        return set_timer(ahead[0][0], run)
    if not ahead and not store.calendars and not store.holidays and not store.born:
        return set_timer(None, run)
    return set_timer(again, run, wakes=False) or not ahead


def due(store, now):
    """The moments to say something about now: their reminder has passed since the last time, and they are not over."""
    since = said_until()
    since = now - 60 if since is None else max(since, now - 40 * 86400)
    out = {}
    for when, m in coming(store, since, days=41):
        if when > now + 1:
            break
        if event_day(m.end).timestamp() > now or now - event_day(m.start).timestamp() < LATE:
            out[(id(m.event), m.start)] = m                             # two reminders that both passed: one word
    return list(out.values())


def remind(store=None, now=None, tell=None, run=None):
    """What the timer starts."""
    store = store or Store()
    now = now or time.time()
    found = due(store, now)
    for m in found:
        (tell or notify)(m, dt.datetime.fromtimestamp(now).astimezone())
    _say_until(now)
    plan(store, now, run)
    return found


def text_of(m, now, clock=clock):
    """The second line of a reminder."""
    if isinstance(m.start, dt.datetime):
        day = {0: "", 1: "Tomorrow, "}.get((m.start.date() - now.date()).days, "%d %s, " % (m.start.day, m.start.strftime("%B")))
        hours = clock(m.start) + (" to %s" % clock(m.end) if m.end > m.start and m.end.date() == m.start.date() else "")
        out = day + hours
    else:
        out = {0: "Today", 1: "Tomorrow"}.get((m.start - now.date()).days, "%d %s" % (m.start.day, m.start.strftime("%B")))
    return out + (" · " + " ".join(m.event.place.split()) if m.event.place else "")


def notify(m, now):
    """A card, a sound and a buzz as for a text; silent mode and Do not disturb are kept by those who show and play it."""
    from gi.repository import Gio, GLib
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        bus.call_sync("org.freedesktop.Notifications", "/org/freedesktop/Notifications", "org.freedesktop.Notifications", "Notify",
                      GLib.Variant("(susssasa{sv}i)", ("Calendar", 0, "kite-calendar", m.event.title, text_of(m, now), [], {
                          "desktop-entry": GLib.Variant("s", "kite-calendar"), "category": GLib.Variant("s", "x-kite.calendar"),
                          "urgency": GLib.Variant("y", 1)}, 0)), GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE, 20000, None)
    except GLib.Error as e:
        print("kite-calendar: the reminder: %s" % e.message, file=sys.stderr, flush=True)
        return
    sound(bus)


def sound(bus):
    """As when a text comes (kitecalls.sound), and heard to its end."""
    from gi.repository import GLib

    from kitecalls import conf
    from kitecalls import sound as player
    if quiet():
        return
    loop = GLib.MainLoop()
    ringer = player.Ringer(bus, player.Worker())
    ringer.text(dict(conf.load(), ring_mode=conf.ring_mode()))
    GLib.timeout_add(2500, loop.quit)
    loop.run()


def quiet():
    """Do not disturb: the shell's switch, from its file."""
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    try:
        with open(os.path.join(base, "kite", "notifications.json"), encoding="utf-8") as f:
            return bool(json.load(f).get("do-not-disturb"))
    except (OSError, ValueError, AttributeError):
        return False
