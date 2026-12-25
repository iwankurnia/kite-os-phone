"""What used the battery and the time: the numbers behind Battery use, While
the screen is off and Last night.

Nothing is sampled on a timer. Whenever something changes anyway (another app
in front, the screen, a sleep, the charger, an app paused, somebody looking at
the page) the stretch since the last change is booked: how long the screen was
on, which app was open, which ran in the background, and how much processor
time each used, from the kernel's own counters.

The battery only says how full it is. Its fall is shared out by an estimate of
what each part drew (WATTS below: round numbers for a phone with this
processor and an OLED screen, not measured on the owner's; the shares depend on
their ratios, the total never does)."""
import time

HOUR = 3600
KEEP_HOURS = 48
KEEP_NIGHTS = 60                # stretches with the screen off that are remembered
WATTS = {"screen": 0.9, "awake": 0.25, "asleep": 0.02, "cpu": 0.6}
SYSTEM = "system"
OPEN, BACK, CPU_OPEN, CPU_BACK, PERCENT, SAVED = range(6)
TOTALS = ("screen", "dark", "asleep", "charging", "drop")
FULL_JOULES = 3.0 * 3.85 * 3600         # 3000 mAh, until the battery says otherwise


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == value and abs(value) < 1e15


class Ledger:
    def __init__(self):
        self.hours = {}         # hour number -> {"totals": {...}, "apps": {app: [...]}}
        self.levels = []        # (unix time, percent)
        self.dark = []          # stretches with the screen off, the last one still open
        self.pending = {}       # app -> joules estimated since the battery last fell
        self.saved_pending = {}
        self.last = None
        self.dark_clock = None
        self.full = FULL_JOULES

    # ---------------------------------------------------------- booking --
    def book(self, wall, clock, level, charging, screen, asleep, open_apps, background, used, all_used, resting=None):
        """Something changed: the stretch since the last call had the state
        given THEN; from now on the one given here holds.

        WALL unix time, CLOCK seconds that count sleep too (CLOCK_BOOTTIME);
        LEVEL percent or None; OPEN_APPS and BACKGROUND app ids; USED {app:
        processor seconds since the last call}, ALL_USED those of everything;
        RESTING {app: processor share it had when it was paused}."""
        before, self.last = self.last, {
            "clock": clock, "level": level, "charging": charging, "screen": screen, "asleep": asleep,
            "open": list(open_apps), "back": list(background), "resting": dict(resting or {})}
        if level is not None and (not self.levels or abs(self.levels[-1][1] - level) >= 1
                                  or wall - self.levels[-1][0] >= HOUR or (before and before["charging"] != charging)):
            self.levels.append([round(wall), round(level, 1)])
            self.levels = self.levels[-400:]
        if before is None:
            return
        seconds = max(0.0, min(clock - before["clock"], 31 * 86400))
        self._split(wall, seconds, before, used, all_used)
        self._share(wall, before, level)
        for hour in [h for h in self.hours if h < wall // HOUR - KEEP_HOURS]:
            del self.hours[hour]
        while len(self.hours) > 4 * KEEP_HOURS:         # from days when the clock was wrong
            del self.hours[max(self.hours, key=lambda h: abs(h - wall // HOUR))]

    def _hour(self, hour):
        return self.hours.setdefault(int(hour), {"totals": dict.fromkeys(TOTALS, 0.0), "apps": {}})

    def _app(self, hour, app):
        return self._hour(hour)["apps"].setdefault(app, [0.0] * 6)

    def _split(self, wall, seconds, before, used, all_used):
        """Book SECONDS that end at WALL, hour by hour."""
        start, end = wall - seconds, wall
        while True:
            hour = start // HOUR
            stop = min(end, (hour + 1) * HOUR)
            part = (stop - start) / seconds if seconds > 0 else 1.0
            length = stop - start
            totals = self._hour(hour)["totals"]
            totals["screen" if before["screen"] else "asleep" if before["asleep"] else "dark"] += length
            if before["charging"]:
                totals["charging"] += length
            for app in before["open"]:
                self._app(hour, app)[OPEN] += length
            for app in before["back"]:
                if app not in before["open"]:
                    self._app(hour, app)[BACK] += length
            for app, value in used.items():
                if value > 0:
                    self._app(hour, app)[CPU_OPEN if app in before["open"] else CPU_BACK] += value * part
            start = stop
            if start >= end:
                break
        joules = {app: value * WATTS["cpu"] for app, value in used.items()}
        others = max(0.0, all_used - sum(used.values()))
        state = "screen" if before["screen"] else "asleep" if before["asleep"] else None
        joules[SYSTEM] = others * WATTS["cpu"] + seconds * ((WATTS[state] if state else 0.0)
                                                            + (0.0 if before["asleep"] else WATTS["awake"]))
        if not before["charging"]:
            for app, value in joules.items():
                self.pending[app] = self.pending.get(app, 0.0) + value
            for app, share in before["resting"].items():
                self.saved_pending[app] = self.saved_pending.get(app, 0.0) + (
                    0.0 if before["asleep"] else share * seconds * WATTS["cpu"])

    def _share(self, wall, before, level):
        """The battery fell: give each app its part of it."""
        if level is None:
            self.last["level"] = before["level"]
        if level is None or before["level"] is None:
            return
        if before["charging"]:
            self.pending, self.saved_pending = {}, {}
            return
        drop = before["level"] - level
        if drop <= 0:                   # nothing yet (many report whole percents only)
            self.last["level"] = before["level"]
            return
        hour, total = wall // HOUR, sum(self.pending.values())
        self._hour(hour)["totals"]["drop"] += drop
        if total > 0:
            for app, value in self.pending.items():
                if value > 0:
                    self._app(hour, app)[PERCENT] += drop * value / total
        for app, value in self.saved_pending.items():
            if value > 0:
                self._app(hour, app)[SAVED] += 100 * value / self.full
        self.pending, self.saved_pending = {}, {}

    # ------------------------------------------------- with the screen off --
    def screen_off(self, wall, level, clock=None):
        self.dark_clock = clock
        self.dark.append({"from": round(wall), "to": None, "level": level, "end": None, "parts": []})
        self.dark = self.dark[-KEEP_NIGHTS:]

    def slept(self, start, end, why, app=""):
        """Asleep from START to END; WHY it woke."""
        # The screen may be on again before the sleep is reported (the power key).
        if self.dark and (self.dark[-1]["to"] is None or start < self.dark[-1]["to"]):
            self.dark[-1]["parts"].append([round(start), round(end), why, app])
            del self.dark[-1]["parts"][:-500]

    def screen_on(self, wall, level, clock=None):
        """CLOCK counts sleep too and cannot be set: what the other says besides
        is somebody setting it, not a night of fifty years."""
        if self.dark and self.dark[-1]["to"] is None:
            last = self.dark[-1]
            last.update({"to": round(wall), "end": level})
            if clock is not None and self.dark_clock is not None:
                late = round(wall - last["from"] - (clock - self.dark_clock))
                if abs(late) > 60:
                    last["from"] += late
                    last["parts"] = [p for p in last["parts"] if last["from"] <= p[0] <= p[1] <= last["to"]]

    # ---------------------------------------------------------- answers --
    def report(self, wall, hours=24):
        first = wall // HOUR - max(1, min(hours, KEEP_HOURS)) + 1
        totals, apps = dict.fromkeys(TOTALS, 0.0), {}
        for hour, data in self.hours.items():
            if not first <= hour <= wall // HOUR:
                continue
            for name in TOTALS:
                totals[name] += data["totals"].get(name, 0.0)
            for app, row in data["apps"].items():
                sums = apps.setdefault(app, [0.0] * 6)
                for i, value in enumerate(row):
                    sums[i] += value
        return {"totals": totals, "apps": apps, "levels": [p for p in self.levels if first * HOUR <= p[0] <= wall],
                "saved": sum(row[SAVED] for row in apps.values())}

    def last_night(self, wall):
        """The longest stretch with the screen off that ended in the last day
        and a half and touched the hours from 22 to 8, else the longest."""
        done = [d for d in self.dark if d["to"] and d["to"] > wall - 36 * HOUR]
        if not done:
            return None

        def night(d):
            return any(time.localtime(t).tm_hour >= 22 or time.localtime(t).tm_hour < 8
                       for t in range(d["from"], d["to"] + 1, HOUR // 2))
        return max([d for d in done if night(d)] or done, key=lambda d: d["to"] - d["from"])

    # ------------------------------------------------------ on the disk --
    def saved(self):
        return {"version": 1, "hours": {str(h): d for h, d in self.hours.items()}, "levels": self.levels,
                "dark": self.dark}

    def load(self, data, wall):
        """Takes back what saved() gave; anything that does not look like it is
        left out, so a damaged file costs numbers, never the service."""
        if not isinstance(data, dict) or data.get("version") != 1:
            return
        hours = data.get("hours")
        for key, value in (hours.items() if isinstance(hours, dict) else ()):
            if not (str(key).isdigit() and isinstance(value, dict) and wall // HOUR - KEEP_HOURS <= int(key)
                    <= wall // HOUR and isinstance(value.get("totals"), dict) and isinstance(value.get("apps"), dict)):
                continue
            hour = self._hour(int(key))
            hour["totals"].update({n: v for n, v in value["totals"].items() if n in TOTALS and _number(v)})
            hour["apps"].update({str(a): list(r) for a, r in value["apps"].items()
                                 if isinstance(r, list) and len(r) == 6 and all(map(_number, r))})
        for point in data.get("levels") if isinstance(data.get("levels"), list) else ():
            if isinstance(point, list) and len(point) == 2 and all(map(_number, point)) and point[0] <= wall:
                self.levels.append(point)
        for d in data.get("dark") if isinstance(data.get("dark"), list) else ():
            if (isinstance(d, dict) and _number(d.get("from")) and _number(d.get("to")) and d["from"] <= d["to"] <= wall
                    and isinstance(d.get("parts"), list)
                    and all(isinstance(p, list) and len(p) == 4 and _number(p[0]) and _number(p[1])
                            and isinstance(p[2], str) and isinstance(p[3], str) for p in d["parts"])):
                self.dark.append({k: d.get(k) for k in ("from", "to", "level", "end", "parts")})
