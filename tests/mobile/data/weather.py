#!/usr/bin/python3
"""Made-up weather, just fetched: `setup = python3 /repo/tests/mobile/data/weather.py [dry] [old] [none] [night]`"""
import os
import sys
import time

sys.path.insert(0, "/usr/lib/kite/mobile")
from kiteweather import data  # noqa: E402

PLACES = [{"name": "Bogor", "about": "West Java, Indonesia", "lat": -6.6, "lon": 106.8}, {"name": "Yogyakarta", "about": "Indonesia", "lat": -7.8, "lon": 110.4}]
now = int(time.time()) // 3600 * 3600
wet = () if "dry" in sys.argv else (3, 4, 27, 28)
hours = [now + 3600 * i for i in range(-10, 182)]
codes = [63 if i in wet else (0, 1, 2, 3)[i // 3 % 4] for i in range(-10, 182)]
said = {"utc_offset_seconds": time.localtime().tm_gmtoff, "current": {"temperature_2m": 28.4, "apparent_temperature": 33.3, "relative_humidity_2m": 79,
                                                                     "is_day": int("night" not in sys.argv), "weather_code": 2, "wind_speed_10m": 10.8},
        "hourly": {"time": hours, "temperature_2m": [27 + (i % 12) / 3 for i in range(192)], "precipitation": [2.0 if i in wet else 0 for i in range(-10, 182)],
                   "precipitation_probability": [85 if i in wet else 25 if i % 5 == 0 else 5 for i in range(-10, 182)], "weather_code": codes, "is_day": [1] * 192},
        "daily": {"time": [now - 36000 + 86400 * i for i in range(8)], "weather_code": [63, 95, 51, 3, 2, 1, 0, 80], "temperature_2m_max": [31.8, 30.2, 29.9, 32, 33, 33.4, 32.7, 30],
                  "temperature_2m_min": [24.2, 23.9, 24, 24.4, 24.1, 23.8, 24, 24], "precipitation_probability_max": [85, 98, 60, 15, 5, 5, 0, 40],
                  "precipitation_sum": [4, 20, 2, 0, 0, 0, 0, 1], "sunrise": [now - 18000] * 8, "sunset": [now + 25000] * 8, "uv_index_max": [8.9] * 8}}
if "none" not in sys.argv:
    data.save({"places": PLACES, "units": "C"})
    fetched = time.time() - (5 * 3600 if "old" in sys.argv else 60)
    for place in PLACES:
        data._write(os.path.join(data.cache_dir(), data.key_of(place) + ".json"), {"fetched": fetched, "said": said})
# a browser that only writes down what it was asked for
home = os.environ["HOME"]
for name, text in (("fake/bin/asked-browser", '#!/bin/sh\necho "browser $*" >> "%s/fake/asked.log"\n' % home),
                   (".local/share/applications/asked.desktop", "[Desktop Entry]\nType=Application\nName=Asked\nExec=%s/fake/bin/asked-browser %%u\n"
                    "MimeType=x-scheme-handler/https;\n" % home),
                   (".config/mimeapps.list", "[Default Applications]\nx-scheme-handler/https=asked.desktop\n")):
    os.makedirs(os.path.dirname(os.path.join(home, name)), exist_ok=True)
    with open(os.path.join(home, name), "w", encoding="utf-8") as f:
        f.write(text)
os.chmod(os.path.join(home, "fake/bin/asked-browser"), 0o755)
