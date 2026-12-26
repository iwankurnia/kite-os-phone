#!/bin/sh
# Alarms, timers and cities, made up: phone-clock.sh [snoozed]
mkdir -p "$HOME/.config/kite"
python3 - "$HOME/.config/kite/clock.json" "${1:-}" <<'P'
import json, sys, time
now = time.time()
snoozed = sys.argv[2] == "snoozed"          # the third one rang just now
json.dump({
    "alarms": [
        {"id": "a1", "hour": 6, "minute": 30, "name": "Work", "days": [0, 1, 2, 3, 4], "sound": "chimes", "snooze": 10, "on": True},
        {"id": "a2", "hour": 7, "minute": 0, "name": "Alarm", "days": [5, 6], "sound": "chimes", "snooze": 10, "on": False},
        {"id": "a3", "hour": 11, "minute": 45, "name": "Lunch with Rina", "days": [], "sound": "xylophone", "snooze": 5, "on": not snoozed},
        {"id": "a4", "hour": 15, "minute": 0, "name": "Water the plants", "days": [0, 1, 2, 3, 4, 5, 6], "sound": "chimes", "snooze": 0, "on": False},
        {"id": "a5", "hour": 22, "minute": 0, "name": "Bedtime", "days": [6, 0, 1, 2, 3], "sound": "chimes", "snooze": 0, "on": True, "kind": "bedtime", "quiet": True}],
    "timers": [{"id": "b1", "name": "Tea", "total": 240, "left": 240, "deadline": now + 151, "unit": "x"},
               {"id": "b2", "name": "Laundry", "total": 2700, "left": 1201, "deadline": None, "unit": ""},
               {"id": "b3", "name": "10 min", "total": 600, "left": 600, "deadline": None, "unit": ""}],
    "snoozed": {"a3": {"until": now + 290, "unit": "x"}} if snoozed else {},
    "stopwatch": {"started": None, "elapsed": 83.4, "laps": [21.2, 44.9, 63.0]},
    "cities": [{"zone": "Europe/London", "name": "London"}, {"zone": "Asia/Tokyo", "name": "Tokyo"}, {"zone": "America/New_York", "name": "New York"}]},
    open(sys.argv[1], "w"))
P
