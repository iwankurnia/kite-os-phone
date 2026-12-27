"""The weather, without GTK.

From Open-Meteo.com: no key, no account, free for uses that are not commercial, its data under CC BY 4.0 with their name
beside it (read on 27 December 2026: open-meteo.com/en/terms, /en/licence). They see the phone's internet address and the
place asked for, and keep both for 90 days. So the place is one that somebody chose by name, never where the phone is, and it
goes there rounded to a tenth of a degree, about 11 km; their own finest model for Indonesia is no finer.

    ~/.config/kite/weather.json         {"places": [{"name", "about", "lat", "lon"}], "units": "", "C" or "F"}
    ~/.cache/kite/weather/LAT,LON.json  the last answer, 2 kB on the way, 12 kB here
    ~/.cache/kite/glance/weather.json   the line on Home and on the lock (phoneshell/glance.py), for a day ahead

Fetched when the app is opened, pulled down, or somebody looks at Home and the last answer is three hours old
(`kite-weather --fetch`). No timer, no process of its own: nothing at all while the phone lies there."""
import gzip
import http.client
import json
import math
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib

FORECAST = "https://api.open-meteo.com/v1/forecast"
SEARCH = "https://geocoding-api.open-meteo.com/v1/search"
if os.environ.get("KITE_WEATHER_SERVER"):               # the tests: a server of their own, or none
    FORECAST = SEARCH = os.environ["KITE_WEATHER_SERVER"]
HOME = "https://open-meteo.com/"
CURRENT = "temperature_2m,apparent_temperature,relative_humidity_2m,is_day,weather_code,wind_speed_10m"
HOURLY = "temperature_2m,precipitation_probability,precipitation,weather_code,is_day"
DAILY = "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,precipitation_sum,sunrise,sunset,uv_index_max"
OLD, OLD_SAVING = 3 * 3600, 6 * 3600        # s: worth asking again; in Battery saver
FRESH = 20 * 60                             # opened again so soon: nothing is asked
LASTS = 24 * 3600                           # what was said a day ago is no forecast for now
LARGEST = 1 << 20
ANSWERS_IN = 45                             # s for all of an answer: one that drips would keep the phone up for hours
FAHRENHEIT = ("US", "BS", "BZ", "KY", "PW", "LR", "FM", "MH")


def _base(name, usual):
    return os.path.join(os.environ.get(name) or os.path.expanduser(usual), "kite")


def settings_path():
    return os.path.join(_base("XDG_CONFIG_HOME", "~/.config"), "weather.json")


def cache_dir():
    return os.path.join(_base("XDG_CACHE_HOME", "~/.cache"), "weather")


def _write(path, what):
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    new = "%s.%d.new" % (path, os.getpid())
    try:
        with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            json.dump(what, f, ensure_ascii=False)
        os.replace(new, path)
    except OSError:
        if os.path.exists(new):
            os.unlink(new)
        raise


def settings():
    out = {"places": [], "units": ""}
    try:
        with open(settings_path(), encoding="utf-8") as f:
            said = json.load(f)
        for p in said.get("places", []):
            place = make_place(p.get("name"), p.get("about"), p.get("lat"), p.get("lon"))
            if place:
                out["places"].append(place)
        out["units"] = said.get("units") if said.get("units") in ("C", "F") else ""
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    return out


def save(now):
    _write(settings_path(), now)


def make_place(name, about, lat, lon):
    """Rounded here and nowhere else: what is written down is already no better than what is sent."""
    if not isinstance(name, str) or not name.strip() or not all(isinstance(v, (int, float)) and -181 < v < 181 for v in (lat, lon)):
        return None
    if not -90 <= lat <= 90 or not -180 <= lon <= 180:
        return None
    return {"name": " ".join(name.split())[:60], "about": " ".join(str(about or "").split())[:80], "lat": round(lat, 1), "lon": round(lon, 1)}


def key_of(place):
    return "%.1f,%.1f" % (place["lat"], place["lon"])


def fahrenheit(units=None):
    units = settings()["units"] if units is None else units
    return units == "F" or not units and (os.environ.get("LC_MEASUREMENT") or os.environ.get("LANG") or "")[3:5] in FAHRENHEIT


# ---------------------------------------------------------------- asking --
class Trouble(Exception):
    """Its words are for the person."""


class _SameWay(urllib.request.HTTPRedirectHandler):
    """The place somebody asked for goes nowhere without encryption, whoever sends us there."""

    def redirect_request(self, request, fp, code, message, headers, there):
        if request.type == "https" and not there.lower().startswith("https:"):
            raise urllib.error.URLError("sent on to %s" % there[:60])
        return super().redirect_request(request, fp, code, message, headers, there)


def _read(answer):
    until, out = time.monotonic() + ANSWERS_IN, b""
    while len(out) <= LARGEST:
        part = answer.read1(65536)
        if not part:
            return out
        out += part
        if time.monotonic() > until:
            raise OSError("too slow")
    return out


def ask(url, **what):
    request = urllib.request.Request("%s?%s" % (url, urllib.parse.urlencode(what)), headers={"User-Agent": "KiteOS-Weather", "Accept-Encoding": "gzip"})
    try:
        with urllib.request.build_opener(_SameWay).open(request, timeout=15) as answer:
            data = _read(answer)
            if answer.headers.get("Content-Encoding") == "gzip" and len(data) <= LARGEST:
                import io
                data = gzip.GzipFile(fileobj=io.BytesIO(data)).read(LARGEST + 1)
        if len(data) > LARGEST:
            raise Trouble("Open-Meteo sent something else than the weather.")
        said = json.loads(data)
        if not isinstance(said, dict):
            raise Trouble("Open-Meteo sent something else than the weather.")
        return said
    except urllib.error.HTTPError as e:
        raise Trouble("Open-Meteo is too busy. Try again later." if e.code in (429, 502, 503, 504) else
                      "Open-Meteo did not answer as it should (%d)." % e.code) from e
    except (OSError, EOFError, http.client.HTTPException) as e:                    # no network, no name, a sign-in page of a hotel (its certificate)
        raise Trouble("Open-Meteo could not be reached.") from e
    except (ValueError, RecursionError, zlib.error) as e:
        raise Trouble("Open-Meteo sent something else than the weather.") from e


def search(words, language="en"):
    """[place] for a name."""
    found = ask(SEARCH, name=words, count=12, language=language, format="json")
    out = []
    found = found.get("results")
    for r in found[:50] if isinstance(found, list) else []:
        try:
            place = make_place(r.get("name"), ", ".join(dict.fromkeys(t for t in (r.get("admin2"), r.get("admin1"), r.get("country")) if isinstance(t, str) and t and t != r.get("name"))),
                               r.get("latitude"), r.get("longitude"))
        except AttributeError:
            continue
        if place and place not in out:
            out.append(place)
    return out


def fetch(place, now=None):
    """Asks and keeps -> Weather."""
    said = ask(FORECAST, latitude=place["lat"], longitude=place["lon"], current=CURRENT, hourly=HOURLY, daily=DAILY, timezone="auto",
               timeformat="unixtime", forecast_days=8)
    weather = Weather(place, now or time.time(), said)          # Trouble when it is no weather
    try:
        _write(os.path.join(cache_dir(), key_of(place) + ".json"), {"fetched": weather.fetched, "said": said})
    except OSError as e:
        print("kite-weather: not kept: %s" % e, flush=True)
    return weather


def kept(place):
    """The last answer, or None."""
    try:
        with open(os.path.join(cache_dir(), key_of(place) + ".json"), encoding="utf-8") as f:
            found = json.load(f)
        return Weather(place, float(found["fetched"]), found["said"])
    except (OSError, ValueError, KeyError, TypeError, Trouble):
        return None


# --------------------------------------------------------- what it means --
# WMO's codes, as Open-Meteo uses them: (from, words, symbol by day, symbol by night)
CODES = ((0, "Clear", "weather-clear", "weather-clear-night"), (1, "Mostly clear", "weather-few-clouds", "weather-few-clouds-night"),
         (2, "Partly cloudy", "weather-few-clouds", "weather-few-clouds-night"), (3, "Cloudy", "weather-overcast", None), (45, "Fog", "weather-fog", None),
         (51, "Drizzle", "weather-showers-scattered", None), (56, "Freezing drizzle", "weather-showers-scattered", None),
         (61, "Light rain", "weather-showers-scattered", None), (63, "Rain", "weather-showers", None), (65, "Heavy rain", "weather-showers", None),
         (66, "Freezing rain", "weather-showers", None), (71, "Light snow", "weather-snow", None), (73, "Snow", "weather-snow", None),
         (75, "Heavy snow", "weather-snow", None), (77, "Snow grains", "weather-snow", None), (80, "Light showers", "weather-showers-scattered", None),
         (81, "Showers", "weather-showers", None), (82, "Heavy showers", "weather-showers", None), (85, "Snow showers", "weather-snow", None),
         (95, "Thunderstorm", "weather-storm", None), (96, "Thunderstorm with hail", "weather-storm", None))


def means(code, day=True):
    """(words, symbol)"""
    found = CODES[0] if code is not None else (0, "Unknown", "weather-overcast", None)
    for entry in CODES if code is not None else ():
        if entry[0] <= code:
            found = entry
    return found[1], (found[2] if day or not found[3] else found[3]) + "-symbolic"


def _number(value):
    """No weather has larger ones, and the clock and the screen fall over them."""
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and -1e5 < value < 1e5 else None


def _moment(value):
    return float(value) if isinstance(value, (int, float)) and 0 < value < 1e11 else None


class Weather:
    """now: {temp, feels, humid, wind, code, day}; hours: [{at, temp, chance, wet, code, day}]; days: [{at, code, low, high, chance, wet,
    rise, set, uv}]. A number they do not know is None."""

    def __init__(self, place, fetched, said):
        self.place, self.fetched = place, fetched
        try:
            c = said["current"]
            self.now = {"temp": _number(c["temperature_2m"]), "feels": _number(c.get("apparent_temperature")), "humid": _number(c.get("relative_humidity_2m")),
                        "wind": _number(c.get("wind_speed_10m")), "code": _number(c.get("weather_code")), "day": c.get("is_day") != 0}
            self.hours = self._table(said["hourly"], {"temp": "temperature_2m", "chance": "precipitation_probability", "wet": "precipitation",
                                                     "code": "weather_code", "day": "is_day"})
            self.days = self._table(said["daily"], {"code": "weather_code", "low": "temperature_2m_min", "high": "temperature_2m_max",
                                                    "chance": "precipitation_probability_max", "wet": "precipitation_sum", "rise": "sunrise",
                                                    "set": "sunset", "uv": "uv_index_max"})
            self.shift = int(_number(said.get("utc_offset_seconds")) or 0)
        except (KeyError, TypeError, AttributeError, ValueError) as e:
            raise Trouble("Open-Meteo sent something else than the weather.") from e
        if self.now["temp"] is None or not self.hours or not self.days:
            raise Trouble("Open-Meteo has no weather for this place.")

    @staticmethod
    def _table(said, names):
        out = []
        for i, at in enumerate(said["time"][:400]):
            if not isinstance(at, (int, float)) or not 0 < at < 1e11 or out and at <= out[-1]["at"]:
                continue
            row = {"at": float(at)}
            for name, theirs in names.items():
                column = said.get(theirs) or []
                row[name] = (_moment if name in ("rise", "set") else _number)(column[i]) if i < len(column) else None
            out.append(row)
        return out

    def old(self, now, saving=False):
        return now - self.fetched > (OLD_SAVING if saving else OLD) or now < self.fetched - 600

    def there(self, at):
        """The clock on the wall there: a struct_time."""
        return time.gmtime(at + self.shift)

    def current(self, now):
        """What to call "now": what they said while it is fresh, then the hour's forecast."""
        if now - self.fetched < 3600:
            return self.now
        hour = next((h for h in self.hours if h["at"] <= now < h["at"] + 3600), None)
        if hour is None or hour["temp"] is None:
            return self.now
        return dict(self.now, temp=hour["temp"], code=hour["code"], day=hour["day"] != 0, feels=None)

    def coming(self, now, count=24):
        return [h for h in self.hours if h["at"] + 3600 > now][:count]

    @staticmethod
    def wets(hour):
        """Whether one would take an umbrella for that hour."""
        return (hour["chance"] or 0) >= 50 and (hour["wet"] or 0) >= 0.2

    def rain(self, now, ahead=12):
        """(begins, ends) of the next rain within AHEAD hours, Unix times; begins is None when it rains now; None: it stays dry."""
        hours = self.coming(now, 48)
        for i, hour in enumerate(hours):
            if hour["at"] > now + ahead * 3600:
                return None
            if self.wets(hour):
                end = next((h["at"] for h in hours[i + 1:] if not self.wets(h)), hours[-1]["at"] + 3600)
                return (hour["at"] if hour["at"] > now else None), end
        return None


def degrees(celsius, f=False):
    """"27°": as people say it, no "-0°"."""
    if celsius is None:
        return "–"
    value = celsius * 9 / 5 + 32 if f else celsius
    return "%d°" % (math.floor(value + 0.5) or 0)


def speed(kmh, f=False):
    return "–" if kmh is None else "%d mph" % round(kmh / 1.609) if f else "%d km/h" % round(kmh)


def rain_words(weather, now, clock):
    """"Rain from 16:00 to 18:00", "Rain until 18:00", or None. CLOCK(Unix time) as on the wall there."""
    found = weather.rain(now)
    if found is None:
        return None
    begins, ends = found
    long = ends - now > 18 * 3600
    if begins is None:
        return "Rain all day" if long else "Rain until %s" % clock(ends)
    return "Rain from %s" % clock(begins) + ("" if long else " to %s" % clock(ends))


# ------------------------------------------------------- the line on Home --
def lines(weather, clock, f=False, now=None):
    """[{"text", "icon", "from", "until"}] for the hours to come: "27° · rain at 16:00"."""
    out = []
    now = weather.fetched if now is None else now
    for hour in weather.coming(now, 48):
        begin, end = max(hour["at"], now), hour["at"] + 3600
        if begin > weather.fetched + LASTS or hour["temp"] is None:
            break
        temp = weather.now["temp"] if begin == now and now - weather.fetched < 1800 else hour["temp"]
        found = weather.rain(begin + 1, 9)
        if found is None:
            words = means(hour["code"], hour["day"] != 0)[0].lower()
        elif found[0] is None:
            words = "rain" if found[1] - begin > 12 * 3600 else "rain until %s" % clock(found[1])
        else:
            words = "rain at %s" % clock(found[0])
        out.append({"text": "%s · %s" % (degrees(temp, f), words), "icon": means(hour["code"], hour["day"] != 0)[1], "from": int(begin), "until": int(end)})
    return out


def wall(weather, clock=None):
    """clock(Unix time) for a place: its own time, in the way this phone writes hours."""
    if clock is None:
        from kitecalls import conf
        clock = conf.clock
    # conf.clock knows the phone's zone only: moved by the difference
    here = time.localtime(weather.fetched).tm_gmtoff
    return lambda at: clock(at + weather.shift - here)


def write_line(weather, clock=None, saving=None):
    path = os.path.join(_base("XDG_CACHE_HOME", "~/.cache"), "glance", "weather.json")
    if weather is None:
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
        return
    saving = power_saving() if saving is None else saving
    _write(path, {"app": "kite-weather", "icon": "kite-weather", "old": int(weather.fetched + (OLD_SAVING if saving else OLD)),
                  "lines": lines(weather, wall(weather, clock), fahrenheit())})


def power_saving():
    try:
        with open(os.environ.get("KITE_POWER_STATE", "/run/kite/power"), encoding="utf-8") as f:
            return f.read().strip() == "saving"
    except OSError:
        return False


def refresh(now=None):
    """`kite-weather --fetch`: the first place, when its weather is old. One at a time."""
    import fcntl
    now = now or time.time()
    places = settings()["places"]
    if not places:
        write_line(None)
        return False
    os.makedirs(cache_dir(), mode=0o700, exist_ok=True)
    with open(os.path.join(cache_dir(), ".lock"), "w", encoding="ascii") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return False
        weather = kept(places[0])
        if weather is None or weather.old(now, power_saving()):
            try:
                weather = fetch(places[0], now)
            except Trouble as e:
                print("kite-weather: %s" % e, flush=True)
                return False
        write_line(weather)
    return True


def tidy(places):
    """Answers for places nobody has any more."""
    wanted = {key_of(p) + ".json" for p in places}
    try:
        for name in os.listdir(cache_dir()):
            if re.fullmatch(r"-?[\d.]+,-?[\d.]+\.json", name) and name not in wanted:
                os.unlink(os.path.join(cache_dir(), name))
    except OSError:
        pass
