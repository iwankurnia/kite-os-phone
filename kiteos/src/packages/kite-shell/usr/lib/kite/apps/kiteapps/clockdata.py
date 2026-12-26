"""Clock's data, with no GTK (tested by tests/shell/test_apps_clock.py):
alarms and their systemd user timers, timers, the stopwatch, the world
clock's cities, the settings file and when a ring is on time or missed.

Alarms ring when Clock is closed, with no process of ours left running:
each alarm that is on is a systemd user timer with its service, two unit
files Clock writes in ~/.config/systemd/user (kite-clock-alarm-ID.timer and
.service), enabled under timers.target so that they come back after a
restart and a sign-out. A transient unit (systemd-run) would be lost at
both. The timer runs `kite-clock --ring alarm ID`, which shows the
notification and plays the sound (kiteapps/clockring.py).

    OnCalendar=Mon,Tue *-*-* 07:30:00     repeating on those days
    OnCalendar=*-*-* 07:30:00             every day, or "only once": the
                                          ring switches a once-alarm off

No time zone is written: systemd keeps a calendar timer in local time and
works it out again when the time zone changes, as Windows' alarms follow
the clock. AccuracySec=1s (systemd's own default would let an alarm come up
to a minute late). Persistent=true: an alarm that passed while the computer
was off comes up once at the next sign-in. Like Windows, an alarm does not
wake a sleeping laptop (no WakeSystem=). What comes late (after sleep, or
at that sign-in) never rings: ring_or_missed() rings only up to LATE_S
after the time, and later turns it into a quiet "Missed alarm"
notification. Before a timer is (re)started its persistent stamp is
removed, so a changed alarm never counts its new time as missed.

Countdown timers and snoozes are transient units (`systemd-run --user
--on-calendar=<when> UTC`, a wall-clock time, so the time asleep counts;
CLOCK_MONOTONIC would stop in sleep): they need not outlive a restart. The
time left is kept as a deadline in the settings, so Clock shows it again
whenever it is opened.

Settings: ~/.config/kite/clock.json (alarms, timers, stopwatch, cities).

On a phone (on_phone(); a laptop sees nothing of this): the timers have
WakeSystem=true, so that the clock chip wakes the phone for them, and are made
again without it should systemd not be allowed to; what comes up to ten
minutes late still rings; alarms may have "silent" (ring in silent mode too),
"vibrate" and kind "bedtime". The phone's screens and its ring are in
kite-mobile (kiteclock).
"""
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import queue
import threading
import time
import unicodedata
import uuid

from . import common

# The program the units run: kite-clock beside this package (/usr/lib/kite/apps)
PROGRAM = os.environ.get("KITE_CLOCK_PROGRAM") or os.path.normpath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "kite-clock"))
UNIT_PREFIX = "kite-clock-alarm-"
TIMER_PREFIX = "kite-clock-timer-"
SNOOZE_PREFIX = "kite-clock-snooze-"
LATE_S = 60             # rung up to this long after its time; later it is a "Missed alarm"
EARLY_S = 5             # a timer that fires this much early still rings
RING_S = 5 * 60         # an alarm rings this long, then it is missed
ZONEINFO = os.environ.get("KITE_ZONEINFO", "/usr/share/zoneinfo")

PHONE_LATE_S = 600      # ... on a phone: a restart, a slow start must not cost anybody the alarm
WAKE = "WakeSystem=true\n"
# where no app is paused or ended for memory (docs/BACKGROUND.md): the ring is one of the last things to go
PHONE_PLACE = ("Slice=session.slice", "OOMScoreAdjust=100")

DAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")         # systemd's, Monday = 0
DAY_LETTERS = ("M", "T", "W", "T", "F", "S", "S")
DAY_LONG = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
WEEKDAYS = (0, 1, 2, 3, 4)
WEEKEND = (5, 6)

# (id, name): made by artwork/render-sounds.py into /usr/share/kite/sounds/alarm-ID.wav
SOUNDS = (("chimes", "Chimes"), ("xylophone", "Xylophone"), ("ascending", "Ascending"))
DEFAULT_SOUND = "chimes"
SNOOZES = ((0, "Off"), (5, "5 minutes"), (10, "10 minutes"), (20, "20 minutes"), (30, "30 minutes"),
           (60, "1 hour"))
DEFAULT_SNOOZE = 10
DEFAULT_TIMERS = ((60, "1 min"), (180, "3 min"), (300, "5 min"), (600, "10 min"))


def on_phone():
    """kitemobile.active(), where the phone's package is installed."""
    folder = os.environ.get("KITE_MOBILE_DIR", "/usr/lib/kite/mobile")
    if not os.path.isdir(folder):
        return False
    if folder not in sys.path:
        sys.path.append(folder)
    try:
        import kitemobile
        return kitemobile.active()
    except ImportError:
        return False


# ---------------------------------------------------------------- places --
def settings_path():
    return os.path.join(common.config_dir(), "clock.json")


def unit_dir(env=None):
    """Where the user's own systemd units live (systemd --user reads
    $XDG_CONFIG_HOME/systemd/user). KITE_CLOCK_UNIT_DIR for the tests."""
    env = os.environ if env is None else env
    if env.get("KITE_CLOCK_UNIT_DIR"):
        return env["KITE_CLOCK_UNIT_DIR"]
    base = env.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "systemd", "user")


def stamp_dir(env=None):
    """Where systemd keeps a Persistent= timer's last run."""
    env = os.environ if env is None else env
    if env.get("KITE_CLOCK_STAMP_DIR"):
        return env["KITE_CLOCK_STAMP_DIR"]
    base = env.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, "systemd", "timers")


def sounds_dir():
    """/usr/share/kite/sounds beside this program (the package's, or a
    checkout's packages/kite-shell/usr/share/kite/sounds)."""
    if os.environ.get("KITE_SOUNDS_DIR"):
        return os.environ["KITE_SOUNDS_DIR"]
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.normpath(os.path.join(here, "..", "..", "..", "..", "share", "kite", "sounds"))


def own_sound(sound_id):
    """On a phone an alarm may have a sound of its own: the path of a copy (kitecalls/tones.py)."""
    return isinstance(sound_id, str) and sound_id.startswith("/") and on_phone()


def sound_file(sound_id):
    known = dict(SOUNDS)
    if own_sound(sound_id) and os.path.isfile(sound_id):
        return sound_id
    return os.path.join(sounds_dir(), "alarm-%s.wav" % (sound_id if sound_id in known else DEFAULT_SOUND))


# -------------------------------------------------------------- settings --
def new_id():
    return uuid.uuid4().hex[:10]


def new_alarm(hour=7, minute=0, name="Alarm", days=(), sound=DEFAULT_SOUND, snooze=DEFAULT_SNOOZE, on=True):
    return {"id": new_id(), "hour": int(hour), "minute": int(minute), "name": name, "days": sorted(set(days)),
            "sound": sound, "snooze": int(snooze), "on": bool(on)}


def new_timer(seconds, name=""):
    seconds = max(1, int(seconds))
    return {"id": new_id(), "name": name or timer_title(seconds), "total": seconds, "left": seconds,
            "deadline": None, "unit": ""}


def spare_path():
    """Where a phone keeps the settings while its storage is full: in memory, until it is
    switched off. An alarm and a timer must go on without room."""
    folder = os.environ.get("XDG_RUNTIME_DIR")
    return os.path.join(folder, "kite", "clock.json") if folder and on_phone() else None


def readable(path=None):
    """False when there is a file and it cannot be made out: its alarms are not gone."""
    try:
        with open(path or settings_path(), encoding="utf-8") as f:
            return isinstance(json.load(f), dict)
    except FileNotFoundError:
        return True
    except (OSError, ValueError):
        return False


def load(path=None):
    """The settings, with every part there and well formed."""
    spare = spare_path() if path is None or path == settings_path() else None
    if spare is not None and os.path.exists(spare):
        path = spare
    data = common.load_json(path or settings_path(), {})
    if not isinstance(data, dict):
        data = {}
    # A file edited by hand or half written: a bad entry is left out, never
    # a crash (Clock would not open and no alarm would ring).
    alarms = _cleaned(data.get("alarms"), clean_alarm)
    if "timers" in data:
        timers = _cleaned(data.get("timers"), clean_timer)
    else:                                       # the first start: Windows' four timers
        timers = [new_timer(s, n) for s, n in DEFAULT_TIMERS]
    sw = data.get("stopwatch") if isinstance(data.get("stopwatch"), dict) else {}
    laps = sw.get("laps") if isinstance(sw.get("laps"), list) else []
    stopwatch = {"started": _num(sw.get("started")), "elapsed": max(0.0, _num(sw.get("elapsed")) or 0.0),
                 "laps": [float(x) for x in laps if _num(x) is not None]}
    cities = [{"zone": c["zone"], "name": str(c.get("name") or city_of_zone(c["zone"]))}
              for c in _list(data.get("cities")) if isinstance(c, dict) and valid_zone(c.get("zone"))]
    raw = data.get("snoozed") if isinstance(data.get("snoozed"), dict) else {}
    snoozed = {str(k): v for k, v in raw.items() if isinstance(v, dict) and _num(v.get("until"))}
    tab = data.get("tab") if data.get("tab") in ("timer", "alarm", "stopwatch", "world") else "alarm"
    data = {"alarms": alarms, "timers": timers, "stopwatch": _keep_held(sw, stopwatch), "cities": cities,
            "snoozed": snoozed, "tab": tab}
    return follow_clock(data) if on_phone() else data


def save(data, path=None):
    spare = spare_path() if path is None or path == settings_path() else None
    try:
        common.save_json(path or settings_path(), data)
    except OSError:
        if spare is not None:
            common.save_json(spare, data)
        raise
    if spare is not None:
        _remove(spare)
        for name in (settings_path(), os.path.dirname(settings_path())):    # the battery may be empty the next moment
            fd = os.open(name, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)


def _list(value):
    return value if isinstance(value, list) else []


def _cleaned(items, clean):
    out = []
    for item in _list(items):
        if not isinstance(item, dict):
            continue
        try:
            out.append(clean(item))
        except (TypeError, ValueError):
            continue
    return out


def _num(value):
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def clean_alarm(a):
    sound = a.get("sound") if a.get("sound") in dict(SOUNDS) or own_sound(a.get("sound")) else DEFAULT_SOUND
    snooze = a.get("snooze") if a.get("snooze") in dict(SNOOZES) else DEFAULT_SNOOZE
    days = sorted({int(d) for d in _list(a.get("days")) if isinstance(d, int) and 0 <= d <= 6})
    ident = str(a.get("id") or new_id())
    if not re.fullmatch(r"[0-9a-f]{1,32}", ident):
        ident = new_id()
    out = {"id": ident, "hour": min(23, max(0, int(a.get("hour") or 0))),            # ValueError: left out
           "minute": min(59, max(0, int(a.get("minute") or 0))), "name": str(a.get("name") or "Alarm"),
           "days": days, "sound": sound, "snooze": snooze, "on": bool(a.get("on"))}
    out.update({k: a[k] for k in ("silent", "vibrate", "quiet") if isinstance(a.get(k), bool)})        # a phone's
    if a.get("kind") == "bedtime":
        out["kind"] = "bedtime"
    return out


def clean_timer(t):
    total = max(1, int(t.get("total") or 60))
    left = _num(t.get("left"))
    return _keep_held(t, {"id": str(t.get("id") or new_id()), "name": str(t.get("name") or timer_title(total)),
                          "total": total, "left": total if left is None else min(float(total), max(0.0, left)),
                          "deadline": _num(t.get("deadline")), "unit": str(t.get("unit") or "")})


# ------------------------------------------------ a clock that is set, on a phone --
# systemd rings a countdown by the clock on the wall. Its other timers (OnActiveSec= with WakeSystem=true, the kernel's
# CLOCK_BOOTTIME_ALARM) would count on through a sleep and through a clock that is set, but systemd 257 works out their end
# anew at each wake-up and each daemon-reload, from a moment it keeps in CLOCK_MONOTONIC and moves by the sleep that has been
# since (src/core/timer.c, timer_enter_waiting): four minutes with two of sleep in them ring two late. So a countdown
# notes when it ends by the time since the start of the phone, and what the wall says then is worked out from that:
# load() puts "deadline" and "until" right, and kite-powerd has systemd's timers made anew (kite-clock --clock-set).
SET_S = 1.5             # by less than this the clock was not set, it was corrected


def boot_id():
    try:
        with open("/proc/sys/kernel/random/boot_id", encoding="ascii") as f:
            return f.read().strip()
    except OSError:
        return ""


def boot_clock():
    """Seconds since the start, those asleep too; nobody sets it."""
    return time.clock_gettime(time.CLOCK_BOOTTIME)


def hold(item, end, left=0.0):
    """ITEM is over in LEFT seconds (or began now), whatever is done to the clock; its unit was told END."""
    if on_phone():
        item["held"] = {"boot": boot_id(), "at": round(boot_clock() + left, 3), "told": end}


def _held(item):
    held = item.get("held")
    return held if isinstance(held, dict) and held.get("boot") == boot_id() and _num(held.get("at")) is not None else None


def _keep_held(item, out):
    held = item.get("held")
    if isinstance(held, dict) and isinstance(held.get("boot"), str) and _num(held.get("at")) is not None and _num(held.get("told")) is not None:
        out["held"] = {k: held[k] for k in ("boot", "at", "told")}
    return out


def countdowns(data):
    """[(item, the name of its end)] of what counts down."""
    return [(t, "deadline") for t in data["timers"] if t.get("deadline")] + [(s, "until") for s in data["snoozed"].values()]


def follow_clock(data, now=None):
    """The ends of what counts down by the clock as it is NOW. One from before a restart has only the wall's time."""
    now = time.time() if now is None else now
    for item, key in countdowns(data):
        held = _held(item)
        if held is not None:
            right = now + held["at"] - boot_clock()
            if abs(right - item[key]) > SET_S:
                item[key] = right
    return data


def told(item, key):
    """The end that the unit of a countdown was given."""
    held = _held(item)
    return held["told"] if held is not None else item[key]


def find(items, item_id):
    return next((x for x in items if x.get("id") == item_id), None)


# ------------------------------------------------------------- the zone --
def local_zone():
    """The computer's time zone, with its summer time rules: $TZ, else
    /etc/localtime (a link into the zone database), else UTC."""
    import zoneinfo
    key = os.environ.get("TZ", "").lstrip(":")
    if key:
        try:
            return zoneinfo.ZoneInfo(key)
        except (ValueError, zoneinfo.ZoneInfoNotFoundError):
            pass
    try:
        target = os.path.realpath("/etc/localtime")
        if "/zoneinfo/" in target:
            return zoneinfo.ZoneInfo(target.split("/zoneinfo/", 1)[1])
        with open("/etc/localtime", "rb") as f:
            return zoneinfo.ZoneInfo.from_file(f)
    except (OSError, ValueError, zoneinfo.ZoneInfoNotFoundError):
        return datetime.timezone.utc


def local_instant(day, hour, minute, tz):
    """DAY at HOUR:MINUTE on the wall clock of TZ, as a real instant. A time
    that does not exist (summer time's skipped hour) comes out an hour
    later, as systemd's mktime() makes it; a time that comes twice is the
    first one."""
    naive = datetime.datetime(day.year, day.month, day.day, hour, minute, tzinfo=tz)
    return datetime.datetime.fromtimestamp(naive.timestamp(), tz)


# ----------------------------------------------------------------- alarms --
def on_calendar(alarm):
    """systemd's OnCalendar= for ALARM (local time, no zone written)."""
    clock = "%02d:%02d:00" % (alarm["hour"], alarm["minute"])
    days = sorted(set(alarm.get("days") or []))
    if not days or len(days) == 7:
        return "*-*-* " + clock
    return "%s *-*-* %s" % (",".join(DAY_NAMES[d] for d in days), clock)


def skipped(alarm, now, tz, days=400):
    """The dates on which ALARM's time does not exist, because summer time begins, as
    OnCalendar= values an hour later: systemd leaves such a day out altogether."""
    out, wanted = [], set(alarm.get("days") or [])
    noon = now.astimezone(tz).replace(hour=12, minute=0, second=0, microsecond=0)
    before = None
    for ahead in range(-1, days):
        day = noon.date() + datetime.timedelta(days=ahead)
        offset = datetime.datetime(day.year, day.month, day.day, 12, tzinfo=tz).utcoffset()
        if before is not None and offset > before and (not wanted or day.weekday() in wanted):
            when = local_instant(day, alarm["hour"], alarm["minute"], tz)
            if (when.hour, when.minute) != (alarm["hour"], alarm["minute"]):
                out.append("%04d-%02d-%02d %02d:%02d:00" % (when.year, when.month, when.day, when.hour, when.minute))
        before = offset
    return out


def next_ring(alarm, now, tz):
    """When ALARM rings next after NOW (an aware datetime), in TZ."""
    now = now.astimezone(tz)
    days = set(alarm.get("days") or [])
    for ahead in range(0, 9):
        day = now.date() + datetime.timedelta(days=ahead)
        if days and day.weekday() not in days:
            continue
        when = local_instant(day, alarm["hour"], alarm["minute"], tz)
        if when > now:
            return when
    return None


def last_due(alarm, now, tz):
    """The latest time ALARM was due at or before NOW (None if never in the
    last week)."""
    now = now.astimezone(tz)
    days = set(alarm.get("days") or [])
    for back in range(0, 9):
        day = now.date() - datetime.timedelta(days=back)
        if days and day.weekday() not in days:
            continue
        when = local_instant(day, alarm["hour"], alarm["minute"], tz)
        if when <= now:
            return when
    return None


def ring_or_missed(due, now):
    """'ring' when a timer fired on time (DUE and NOW in seconds), 'missed'
    when it came LATE_S or more after its time (the laptop slept or was off
    through it), 'early' when it is not due yet (an old timer of an alarm
    that has since moved): then nothing happens."""
    if due is None:
        return "early"
    late = now - due
    if late < -EARLY_S:
        return "early"
    return "ring" if late < (PHONE_LATE_S if on_phone() else LATE_S) else "missed"


def alarm_due(alarm, now, tz, snoozed=None):
    """The time (seconds) a ring of ALARM at NOW is for: a snooze that is
    over, else the alarm's own latest time (with EARLY_S of slack)."""
    if snoozed and snoozed.get("until") and snoozed["until"] <= now + EARLY_S:
        return snoozed["until"]
    when = last_due(alarm, datetime.datetime.fromtimestamp(now + EARLY_S, tz), tz)
    return when.timestamp() if when else None


def repeat_text(days):
    """'Only once', 'Every day', 'Weekdays', 'Weekends' or 'Mon, Wed'."""
    days = sorted(set(days or []))
    if not days:
        return "Only once"
    if len(days) == 7:
        return "Every day"
    if tuple(days) == WEEKDAYS:
        return "Weekdays"
    if tuple(days) == WEEKEND:
        return "Weekends"
    return ", ".join(DAY_NAMES[d] for d in days)


def until_text(seconds):
    """'in 9 hours, 12 minutes', 'in 1 minute', 'in less than a minute'."""
    minutes = int(seconds // 60) + (1 if seconds % 60 else 0)
    if seconds < 60:
        return "in less than a minute"
    days, rest = divmod(minutes, 24 * 60)
    hours, mins = divmod(rest, 60)
    parts = []
    if days:
        parts.append("%d day%s" % (days, "" if days == 1 else "s"))
    if hours:
        parts.append("%d hour%s" % (hours, "" if hours == 1 else "s"))
    if mins and not days:
        parts.append("%d minute%s" % (mins, "" if mins == 1 else "s"))
    return "in " + ", ".join(parts)


def clock_text(hour, minute, twelve=False):
    if not twelve:
        return "%02d:%02d" % (hour, minute)
    return "%d:%02d %s" % ((hour % 12) or 12, minute, "AM" if hour < 12 else "PM")


# ------------------------------------------------------------- unit files --
def unit_base(alarm_id):
    return UNIT_PREFIX + alarm_id


def _unit_name(alarm):
    """What systemd's log calls an alarm. On a phone the home is encrypted and the log is not:
    there no name, which may say what somebody takes or whom they meet."""
    return alarm["id"] if on_phone() else _quote(alarm["name"])


def _quote(text):
    """A word for a unit file's Description= (no line breaks, no %)."""
    return " ".join(str(text).split()).replace("%", "%%")


def timer_text(alarm):
    return ("# Written by KiteOS Clock: change it in Clock, not here.\n"
            "[Unit]\nDescription=KiteOS Clock: alarm %s at %s\n\n"
            "[Timer]\nOnCalendar=%s\n%sAccuracySec=1s\nPersistent=true\n%sUnit=%s.service\n\n"
            "[Install]\nWantedBy=timers.target\n"
            % (_unit_name(alarm), clock_text(alarm["hour"], alarm["minute"]), on_calendar(alarm),
               "".join("OnCalendar=%s\n" % d for d in skipped(alarm, datetime.datetime.now(datetime.timezone.utc), local_zone()))
               if on_phone() else "", WAKE if on_phone() else "", unit_base(alarm["id"])))


def unit_word(text):
    """TEXT as one word of a unit file's ExecStart= or Environment=: % and $
    doubled (systemd's specifiers and variables), in double quotes when it
    has a space, a quote or a backslash."""
    text = str(text).replace("%", "%%").replace("$", "$$")
    if any(c in text for c in " \t\"'\\"):
        text = '"%s"' % text.replace("\\", "\\\\").replace('"', '\\"')
    return text


def service_text(alarm, env=None):
    env = os.environ if env is None else env
    extra = ""
    # a checkout, or a different settings folder (a test): the ring must read the same settings
    if env.get("XDG_CONFIG_HOME"):
        extra += "Environment=%s\n" % unit_word("XDG_CONFIG_HOME=" + env["XDG_CONFIG_HOME"])
    if on_phone():
        extra += "".join(line + "\n" for line in PHONE_PLACE)
    return ("# Written by KiteOS Clock: change it in Clock, not here.\n"
            "[Unit]\nDescription=KiteOS Clock: ring the alarm %s\n\n"
            "[Service]\nType=exec\n%sExecStart=%s --ring alarm %s\n"
            % (_unit_name(alarm), extra, unit_word(PROGRAM), alarm["id"]))


def wanted_units(alarms, env=None):
    """{unit base name: (timer file text, service file text)} for every
    alarm that is on."""
    return {unit_base(a["id"]): (timer_text(a), service_text(a, env)) for a in alarms if a.get("on")}


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def _write(path, text):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def _remove(path):
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass


def systemctl(args, run=subprocess.run):
    """`systemctl --user ARGS`: True when it worked."""
    try:
        return run(["systemctl", "--user"] + list(args), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   timeout=20).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def sync_units(alarms, run=subprocess.run, env=None):
    """Make the unit files say what ALARMS say: new and changed alarms that
    are on get their two files (the timer's stamp removed first, so that a
    new time is never counted as missed), are enabled and (re)started;
    alarms that are off or gone are stopped, disabled and their files,
    stamps and links removed. One daemon-reload when anything changed.
    Returns (changed, removed, ok): unit base names, and False when
    systemctl failed (no user manager: the alarms cannot ring)."""
    folder = unit_dir(env)
    stamps = stamp_dir(env)
    want = wanted_units(alarms, env)
    have = set()
    if os.path.isdir(folder):
        for name in os.listdir(folder):
            if name.startswith(UNIT_PREFIX) and name.endswith((".timer", ".service")):
                have.add(name.rsplit(".", 1)[0])
    # Changed: its files say something else, or it never got going (an
    # enable or a start that failed: no user manager yet, a timeout, the app
    # closed half-way, a home folder restored without the links): no link
    # in timers.target.wants, or no stamp (systemd makes a Persistent=
    # timer's stamp when it starts it). Checked on disk, no systemctl.
    changed = sorted(n for n, (t, s) in want.items()
                     if _read(os.path.join(folder, n + ".timer")) not in (t, t.replace(WAKE, ""))
                     or _read(os.path.join(folder, n + ".service")) != s
                     or not os.path.lexists(os.path.join(folder, "timers.target.wants", n + ".timer"))
                     or not os.path.exists(os.path.join(stamps, "stamp-%s.timer" % n)))
    removed = sorted(have - set(want))
    ok = True
    if removed:
        ok = systemctl(["disable", "--now"] + [n + ".timer" for n in removed], run) and ok
        for n in removed:
            for path in (os.path.join(folder, n + ".timer"), os.path.join(folder, n + ".service"),
                         os.path.join(folder, "timers.target.wants", n + ".timer"),
                         os.path.join(stamps, "stamp-%s.timer" % n)):
                _remove(path)
    if changed:
        os.makedirs(folder, exist_ok=True)
        for n in changed:
            _remove(os.path.join(stamps, "stamp-%s.timer" % n))
            timer, service = want[n]
            _write(os.path.join(folder, n + ".service"), service)
            _write(os.path.join(folder, n + ".timer"), timer)
    if changed or removed:
        ok = systemctl(["daemon-reload"], run) and ok
    if changed:
        names = [n + ".timer" for n in changed]
        ok = systemctl(["enable"] + names, run) and ok
        started = systemctl(["restart"] + names, run)
        if not started and any(WAKE in want[n][0] for n in changed):
            # not allowed to set the clock chip: kite-powerd wakes the phone for these, and awake they ring anyway
            for n in changed:
                _write(os.path.join(folder, n + ".timer"), want[n][0].replace(WAKE, ""))
            started = systemctl(["daemon-reload"], run) and systemctl(["restart"] + names, run)
        ok = started and ok
    return changed, removed, ok


# ----------------------------------------------------- transient timers --
def utc_calendar(epoch):
    """An absolute wall-clock time for --on-calendar, in UTC."""
    return time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(int(round(epoch))))


def run_at_command(unit, epoch, kind, item_id, description, env=None, wake=False):
    """systemd-run's argv for a one-off ring at EPOCH (seconds): a
    transient timer and service named UNIT that run `kite-clock --ring KIND
    ID --due EPOCH`, gone once it has run (RemainAfterElapse=no, --collect)."""
    env = os.environ if env is None else env
    argv = ["systemd-run", "--user", "--quiet", "--collect", "--unit=" + unit,
            "--description=" + ("KiteOS Clock: %s" % kind if on_phone() else _quote(description)),      # see _unit_name
            "--on-calendar=" + utc_calendar(epoch),
            "--timer-property=AccuracySec=1s", "--timer-property=RemainAfterElapse=no",
            "--property=Type=exec"] + (["--timer-property=" + WAKE.strip()] if wake else [])
    if on_phone():
        argv += ["--property=" + line for line in PHONE_PLACE]
    if env.get("XDG_CONFIG_HOME"):
        argv.append("--setenv=XDG_CONFIG_HOME=" + env["XDG_CONFIG_HOME"])
    return argv + [PROGRAM, "--ring", kind, item_id, "--due", str(int(round(epoch)))]


def schedule(unit, epoch, kind, item_id, description, run=subprocess.run, env=None):
    for wake in ((True, False) if on_phone() else (False,)):
        try:
            if run(run_at_command(unit, epoch, kind, item_id, description, env, wake),
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20).returncode == 0:
                return True
            if wake:
                systemctl(["reset-failed", unit + ".timer"], run)
        except (OSError, subprocess.SubprocessError):
            pass
    return False


def cancel(unit, run=subprocess.run):
    if unit:
        systemctl(["stop", unit + ".timer"], run)


class SerialWorker:
    """One thread for every systemctl and systemd-run call of an app, in the
    order they were asked for: a timer's cancel always runs before the next
    start's schedule (two threads could run them the other way round).
    run(work, done) runs WORK() there and DONE(result) through POST (the
    app's GLib.idle_add); the thread starts on the first job and waits on
    its queue (no polling)."""

    def __init__(self, post):
        self.post = post
        self.jobs = queue.Queue()
        self.thread = None

    def run(self, work, done=None):
        self.jobs.put((work, done))
        if self.thread is None:
            self.thread = threading.Thread(target=self._loop, daemon=True)
            self.thread.start()

    def _loop(self):
        while True:
            work, done = self.jobs.get()
            try:
                result = work()
            except Exception as e:              # noqa: BLE001 - one job never stops the others
                print("kite-clock: %s" % e)
                result = None
            if done is not None:
                self.post(done, result)
            self.jobs.task_done()

    def wait(self, seconds=None):
        """For tests: until every job so far has run."""
        end = time.time() + (seconds or 0)
        while self.jobs.unfinished_tasks and (seconds is None or time.time() < end):
            time.sleep(0.01)


def have_systemd():
    return bool(shutil.which("systemctl") and shutil.which("systemd-run"))


# ---------------------------------------------------------------- timers --
def timer_title(seconds):
    """'1 min', '90 sec', '1 h 30 min'."""
    seconds = int(seconds)
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    parts = []
    if h:
        parts.append("%d h" % h)
    if m:
        parts.append("%d min" % m)
    if s or not parts:
        parts.append("%d sec" % s)
    return " ".join(parts)


def timer_left(timer, now):
    """Seconds left on TIMER at NOW."""
    if timer.get("deadline"):
        return max(0.0, timer["deadline"] - now)
    return float(timer.get("left", timer["total"]))


def timer_state(timer, now):
    if timer.get("deadline"):
        return "running" if timer["deadline"] > now else "done"
    return "idle" if timer_left(timer, now) >= timer["total"] else "paused"


def timer_start(timer, now):
    """Run TIMER from where it is (from the start when it was done); returns
    its deadline."""
    left = timer_left(timer, now)
    if left <= 0:
        left = timer["total"]
    timer["deadline"] = now + left
    hold(timer, timer["deadline"], left)
    # a name of its own for each start: a pause and a start within the same
    # second must not stop and start one unit name in a race
    timer["unit"] = "%s%s-%s" % (TIMER_PREFIX, timer["id"], new_id())
    return timer["deadline"]


def schedule_failed(timer, unit, now):
    """The transient unit UNIT of TIMER could not be made: the timer is
    paused where it is (shown so, never as running with nothing to ring it),
    unless another start has replaced it since. True when it was paused."""
    if timer.get("unit") != unit or not timer.get("deadline"):
        return False
    timer_pause(timer, now)
    return True


def timer_pause(timer, now):
    timer["left"] = timer_left(timer, now)
    timer["deadline"] = None
    timer.pop("held", None)
    unit, timer["unit"] = timer.get("unit", ""), ""
    return unit


def timer_reset(timer):
    timer["left"] = float(timer["total"])
    timer["deadline"] = None
    timer.pop("held", None)
    unit, timer["unit"] = timer.get("unit", ""), ""
    return unit


def hms(seconds, always_hours=True):
    """'00:03:00' (rounded up, as a count-down shows it)."""
    whole = int(-(-seconds // 1)) if seconds > 0 else 0
    h, rest = divmod(whole, 3600)
    m, s = divmod(rest, 60)
    if h or always_hours:
        return "%02d:%02d:%02d" % (h, m, s)
    return "%02d:%02d" % (m, s)


# ------------------------------------------------------------- stopwatch --
def sw_elapsed(sw, now):
    held = _held(sw) if sw.get("started") else None
    return sw["elapsed"] + (max(0.0, boot_clock() - held["at"] if held else now - sw["started"]) if sw.get("started") else 0.0)


def sw_start(sw, now):
    if not sw.get("started"):
        sw["started"] = now
        hold(sw, now)


def sw_pause(sw, now):
    if sw.get("started"):
        sw["elapsed"] = sw_elapsed(sw, now)
        sw["started"] = None
        sw.pop("held", None)


def sw_reset(sw):
    sw.update(started=None, elapsed=0.0, laps=[])
    sw.pop("held", None)


def sw_lap(sw, now):
    sw["laps"].append(sw_elapsed(sw, now))


def sw_laps(sw):
    """[(number, lap time, total, mark)], newest first; mark is 'best' and
    'worst' (the shortest and longest lap, from two laps on) or ''."""
    totals = sw.get("laps") or []
    times = [t - (totals[i - 1] if i else 0.0) for i, t in enumerate(totals)]
    best = worst = None
    if len(times) >= 2 and min(times) != max(times):
        best, worst = times.index(min(times)), times.index(max(times))
    out = []
    for i in range(len(times) - 1, -1, -1):
        mark = "best" if i == best else "worst" if i == worst else ""
        out.append((i + 1, times[i], totals[i], mark))
    return out


def sw_text(seconds):
    """'00:01:05.42': hours, minutes, seconds and hundredths."""
    hundredths = int(seconds * 100 + 1e-6)
    h, rest = divmod(hundredths, 360000)
    m, rest = divmod(rest, 6000)
    s, c = divmod(rest, 100)
    return "%02d:%02d:%02d.%02d" % (h, m, s, c)


# ------------------------------------------------------------ world clock --
# Cities that are not the name of their zone, with the zone they keep
# (zone.tab names one city per zone: Shanghai, not Beijing).
EXTRA_CITIES = {
    "Abu Dhabi": "Asia/Dubai", "Amsterdam": "Europe/Amsterdam", "Bali": "Asia/Makassar",
    "Bandung": "Asia/Jakarta", "Bangalore": "Asia/Kolkata", "Barcelona": "Europe/Madrid",
    "Beijing": "Asia/Shanghai", "Bengaluru": "Asia/Kolkata", "Boston": "America/New_York",
    "Canberra": "Australia/Sydney", "Chennai": "Asia/Kolkata", "Delhi": "Asia/Kolkata",
    "Denpasar": "Asia/Makassar", "Frankfurt": "Europe/Berlin", "Geneva": "Europe/Zurich",
    "Guangzhou": "Asia/Shanghai", "Hanoi": "Asia/Bangkok", "Ho Chi Minh City": "Asia/Ho_Chi_Minh",
    "Houston": "America/Chicago", "Hyderabad": "Asia/Kolkata", "Las Vegas": "America/Los_Angeles",
    "Medan": "Asia/Jakarta", "Melbourne": "Australia/Melbourne", "Miami": "America/New_York",
    "Milan": "Europe/Rome", "Montreal": "America/Toronto", "Mumbai": "Asia/Kolkata",
    "Munich": "Europe/Berlin", "New Delhi": "Asia/Kolkata", "Osaka": "Asia/Tokyo",
    "Ottawa": "America/Toronto", "Philadelphia": "America/New_York", "Rio de Janeiro": "America/Sao_Paulo",
    "San Diego": "America/Los_Angeles", "San Francisco": "America/Los_Angeles", "Seattle": "America/Los_Angeles",
    "Shenzhen": "Asia/Shanghai", "Surabaya": "Asia/Jakarta", "Washington": "America/New_York",
    "Yogyakarta": "Asia/Jakarta", "Kyoto": "Asia/Tokyo", "Abuja": "Africa/Lagos",
    "Islamabad": "Asia/Karachi", "Dallas": "America/Chicago", "Atlanta": "America/New_York",
    "Edinburgh": "Europe/London", "Manchester": "Europe/London", "Kuala Lumpur": "Asia/Kuala_Lumpur",
    "Penang": "Asia/Kuala_Lumpur", "Makassar": "Asia/Makassar", "Jayapura": "Asia/Jayapura",
    "Mecca": "Asia/Riyadh", "Brasília": "America/Sao_Paulo", "Hong Kong": "Asia/Hong_Kong",
    "Tel Aviv": "Asia/Jerusalem", "Wellington": "Pacific/Auckland", "Zurich": "Europe/Zurich",
}


def city_of_zone(zone):
    """'America/Argentina/Buenos_Aires' -> 'Buenos Aires'."""
    return str(zone or "").rsplit("/", 1)[-1].replace("_", " ")


def valid_zone(zone):
    if not isinstance(zone, str) or not re.fullmatch(r"[A-Za-z0-9_+\-]+(/[A-Za-z0-9_+\-]+)*", zone or ""):
        return False
    try:
        import zoneinfo
        zoneinfo.ZoneInfo(zone)
        return True
    except (ValueError, zoneinfo.ZoneInfoNotFoundError):
        return False


def _tab(path):
    rows = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                if line.strip() and not line.startswith("#"):
                    rows.append(line.rstrip("\n").split("\t"))
    except OSError:
        pass
    return rows


def city_list(zoneinfo_dir=None):
    """[{"name", "country", "zone"}] from the zone database's zone.tab and
    iso3166.tab (no network), with EXTRA_CITIES, sorted by name."""
    folder = zoneinfo_dir or ZONEINFO
    countries = {r[0]: r[1] for r in _tab(os.path.join(folder, "iso3166.tab")) if len(r) >= 2}
    out, seen = [], set()
    zone_country = {}
    for r in _tab(os.path.join(folder, "zone.tab")):
        if len(r) >= 3:
            zone_country[r[2]] = countries.get(r[0], r[0])
            key = (city_of_zone(r[2]), r[2])
            if key not in seen:
                seen.add(key)
                out.append({"name": key[0], "country": zone_country[r[2]], "zone": r[2]})
    for name, zone in EXTRA_CITIES.items():
        if (name, zone) not in seen and (zone in zone_country or not zone_country):
            seen.add((name, zone))
            out.append({"name": name, "country": zone_country.get(zone, ""), "zone": zone})
    out.sort(key=lambda c: (fold(c["name"]), c["country"]))
    return out


def fold(text):
    """Lower case without accents: 'São Paulo' -> 'sao paulo'."""
    text = unicodedata.normalize("NFKD", str(text))
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


def search_cities(cities, query, limit=50):
    """Cities whose name (or country) has a word starting with QUERY; names
    that start with it first."""
    q = fold(query).strip()
    if not q:
        return []
    first, rest = [], []
    for c in cities:
        name = fold(c["name"])
        if name.startswith(q):
            first.append(c)
        elif any(w.startswith(q) for w in name.split()) or fold(c["country"]).startswith(q):
            rest.append(c)
    return (first + rest)[:limit]


def zone_offset_hours(zone, now, here):
    """ZONE's clock minus the local one (HERE, a tzinfo), in hours, at NOW
    (seconds)."""
    import zoneinfo
    tz = zoneinfo.ZoneInfo(zone)
    moment = datetime.datetime.fromtimestamp(now, datetime.timezone.utc)
    return (moment.astimezone(tz).utcoffset() - moment.astimezone(here).utcoffset()).total_seconds() / 3600


def offset_text(zone, now, here):
    """'Today, same time', 'Tomorrow, 5 hours ahead', 'Today, 2.5 hours
    behind' (the day as it is there, seen from here)."""
    import zoneinfo
    hours = zone_offset_hours(zone, now, here)
    moment = datetime.datetime.fromtimestamp(now, datetime.timezone.utc)
    there = moment.astimezone(zoneinfo.ZoneInfo(zone)).date()
    mine = moment.astimezone(here).date()
    day = {0: "Today", 1: "Tomorrow", -1: "Yesterday"}.get((there - mine).days, "Today")
    if abs(hours) < 1e-9:
        return "%s, same time" % day
    amount = ("%g" % abs(hours)).rstrip(".")
    unit = "hour" if abs(hours) == 1 else "hours"
    return "%s, %s %s %s" % (day, amount, unit, "ahead" if hours > 0 else "behind")


def zone_clock(zone, now):
    """(hour, minute) on ZONE's clock at NOW (seconds)."""
    import zoneinfo
    t = datetime.datetime.fromtimestamp(now, zoneinfo.ZoneInfo(zone))
    return t.hour, t.minute


def is_daytime(hour):
    """A day/night hint, by the hour (06:00 to 17:59 is day)."""
    return 6 <= hour < 18
