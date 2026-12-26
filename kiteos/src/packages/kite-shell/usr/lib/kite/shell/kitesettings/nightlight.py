"""Night light: warmer colours in the evening (Settings > Display), done by
wlsunset through the compositor's gamma control. No GTK here.

The choices are ~/.config/kite/nightlight.conf (KEY=VALUE lines):

    ENABLED=1            0 or 1
    SCHEDULE=sun         sun (sunset to sunrise where the time zone is),
                         hours (FROM to TO) or always
    FROM=21:00           with SCHEDULE=hours
    TO=07:00
    WARMTH=50            0 (barely) to 100 (very warm)

/usr/lib/kite/shell/kite-nightlight starts wlsunset from them at login and
again after a change in Settings; while night light is off nothing runs.
wlsunset sleeps between the evening and morning changes (it wakes a few
times a minute only while the colour fades, about half an hour twice a day).
"""
import datetime
import math
import os
import time

from . import util

SCHEDULES = (("sun", "Sunset to sunrise"), ("hours", "Set hours"), ("always", "All the time"))
DEFAULTS = {"ENABLED": "0", "SCHEDULE": "sun", "FROM": "21:00", "TO": "07:00", "WARMTH": "50"}
DAY_TEMP = 6500                 # wlsunset's daytime colour (no change)
FADE = 1800                     # seconds the colour takes to change with set hours


def conf_path():
    return os.path.join(util.config_dir(), "nightlight.conf")


def valid_time(text):
    """"HH:MM" (24-hour) as "HH:MM", or None."""
    try:
        h, m = (int(p) for p in (text or "").strip().split(":"))
    except ValueError:
        return None
    return "%02d:%02d" % (h, m) if 0 <= h < 24 and 0 <= m < 60 else None


def read(path=None):
    """The choices, each one checked, defaults for what is missing or wrong."""
    raw = util.read_conf(path or conf_path())
    out = dict(DEFAULTS)
    if raw.get("ENABLED") in ("0", "1"):
        out["ENABLED"] = raw["ENABLED"]
    if raw.get("SCHEDULE") in dict(SCHEDULES):
        out["SCHEDULE"] = raw["SCHEDULE"]
    for key in ("FROM", "TO"):
        if valid_time(raw.get(key)):
            out[key] = valid_time(raw[key])
    try:
        out["WARMTH"] = str(min(100, max(0, int(raw.get("WARMTH", DEFAULTS["WARMTH"])))))
    except ValueError:
        pass
    return out


def write(path=None, **changes):
    util.write_conf(path or conf_path(), **{k: v for k, v in changes.items()})


def temperature(warmth):
    """WARMTH 0..100 as the evening colour in kelvin: 6000 K (barely warmer
    than day) to 2500 K (candle light); 50 is 4250 K."""
    warmth = min(100, max(0, int(warmth)))
    return int(round(6000 - 35 * warmth))


def clock(hhmm):
    """"21:00" of the choices as the taskbar's clock shows it: 21:00 or 9:00 pm."""
    try:
        return util.kitetime.clock(time.strptime(hhmm, "%H:%M"))
    except (TypeError, ValueError):
        return hhmm


def half_hours():
    """[(value, label)] every half hour of the day, for the From and To lists."""
    return [("%02d:%02d" % (h, m), clock("%02d:%02d" % (h, m))) for h in range(24) for m in (0, 30)]


# ---------------------------------------------------------- where we are --
def zoneinfo_dir():
    return os.environ.get("KITE_ZONEINFO", "/usr/share/zoneinfo")


def time_zone(localtime=None):
    """The system's time zone ("Asia/Jakarta"), from /etc/localtime's link
    (timedated keeps it so), else /etc/timezone; None when unknown."""
    link = localtime or os.environ.get("KITE_LOCALTIME", "/etc/localtime")
    try:
        target = os.readlink(link)
        if "zoneinfo/" in target:
            return target.split("zoneinfo/", 1)[1]
    except OSError:
        pass
    name = util.read_text(os.path.join(os.path.dirname(link), "timezone")).strip()
    return name or None


def _degrees(text, digits):
    """"+0610" (DDMM) or "+061015" (DDMMSS) with DIGITS degree digits."""
    sign = -1 if text[0] == "-" else 1
    body = text[1:]
    deg = int(body[:digits])
    rest = body[digits:]
    minutes = int(rest[:2]) if len(rest) >= 2 else 0
    seconds = int(rest[2:4]) if len(rest) >= 4 else 0
    return sign * (deg + minutes / 60 + seconds / 3600)


def parse_coordinates(text):
    """ISO 6709 "+DDMM+DDDMM" or "+DDMMSS+DDDMMSS" as (latitude, longitude)."""
    text = text.strip()
    split = max(text.rfind("+"), text.rfind("-"))
    if split <= 0:
        return None
    lat, lon = text[:split], text[split:]
    if len(lat) not in (5, 7) or len(lon) not in (6, 8):
        return None
    try:
        return round(_degrees(lat, 2), 4), round(_degrees(lon, 3), 4)
    except ValueError:
        return None


def coordinates(zone, folder=None):
    """(latitude, longitude) of the time zone's main city, from tzdata's
    zone1970.tab (else zone.tab); None for a zone without a place (UTC)."""
    if not zone:
        return None
    folder = folder or zoneinfo_dir()
    for name in ("zone1970.tab", "zone.tab"):
        for line in util.read_text(os.path.join(folder, name)).splitlines():
            if line.startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) >= 3 and parts[2].strip() == zone:
                return parse_coordinates(parts[1])
    return None


def sun_times(lat, lon, day=None, utc_offset=None):
    """(sunrise, sunset) as "HH:MM" local time on DAY (NOAA's formula, a
    minute or two off at most); None where the sun does not rise or set that
    day. UTC_OFFSET in hours, the system's when not given."""
    day = day or datetime.date.today()
    if utc_offset is None:
        utc_offset = time.localtime().tm_gmtoff / 3600
    g = 2 * math.pi / 365 * (day.timetuple().tm_yday - 1)
    eqtime = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                       - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
            + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    phi = math.radians(lat)
    cos_ha = math.cos(math.radians(90.833)) / (math.cos(phi) * math.cos(decl)) - math.tan(phi) * math.tan(decl)
    if not -1 <= cos_ha <= 1:
        return None
    ha = math.degrees(math.acos(cos_ha))

    def clock(minutes_utc):
        m = int(round(minutes_utc + utc_offset * 60)) % (24 * 60)
        return "%02d:%02d" % (m // 60, m % 60)

    return clock(720 - 4 * (lon + ha) - eqtime), clock(720 - 4 * (lon - ha) - eqtime)


# ----------------------------------------------------------------- wlsunset --
def command(choices, coords=None, program="wlsunset"):
    """wlsunset's argv for CHOICES (as read() gives them), or None when night
    light is off. Without a place for the time zone, sunset to sunrise falls
    back to the set hours."""
    if choices.get("ENABLED") != "1":
        return None
    night = temperature(choices.get("WARMTH", 50))
    schedule = choices.get("SCHEDULE", "sun")
    start, end = choices.get("FROM", "21:00"), choices.get("TO", "07:00")
    if schedule == "hours" and start == end:
        schedule = "always"
    if schedule == "always":
        # A day colour one kelvin above the night's: warm all the time.
        return [program, "-t", str(night), "-T", str(night + 1), "-S", "06:00", "-s", "18:00"]
    if schedule == "sun" and coords:
        return [program, "-t", str(night), "-T", str(DAY_TEMP), "-l", "%.4f" % coords[0], "-L", "%.4f" % coords[1]]
    return [program, "-t", str(night), "-T", str(DAY_TEMP), "-S", end, "-s", start, "-d", str(FADE)]


def describe(choices, coords=None, times=None):
    """The row's subtitle: what night light does now."""
    if choices.get("ENABLED") != "1":
        return "Warmer colours in the evening, easier on the eyes at night"
    schedule = choices.get("SCHEDULE")
    if schedule == "always" or (schedule == "hours" and choices.get("FROM") == choices.get("TO")):
        return "On all the time"
    if schedule == "sun" and coords:
        if times:
            return "On from sunset (%s) to sunrise (%s)" % (clock(times[1]), clock(times[0]))
        return "On from sunset to sunrise"
    if schedule == "sun":
        return "Your time zone has no place to take sunset from: on from %s to %s" % (
            clock(choices.get("FROM")), clock(choices.get("TO")))
    return "On from %s to %s" % (clock(choices.get("FROM")), clock(choices.get("TO")))


def helper():
    return os.environ.get("KITE_NIGHTLIGHT", "/usr/lib/kite/shell/kite-nightlight")


def available():
    return bool(util.which("wlsunset"))


def restart():
    """Stop this account's night light and start it again from the file (or
    not, when it is off). Returns True when the helper ran."""
    path = helper()
    if not os.access(path, os.X_OK):
        return False
    return util.run([path, "--restart"], timeout=10)[0] == 0
