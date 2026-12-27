#!/usr/bin/env python3
"""A profile for the pictures, made once: lists compiled, a history, bookmarks, tabs. prepare.py HOME"""
import os
import sys
import time

sys.path.insert(0, "/usr/lib/kite/browser")
home = sys.argv[1]
import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
from gi.repository import GLib  # noqa: E402
from kitebrowser import filters, store, webapps  # noqa: E402

s = store.Store(home + "/.local/share/kite-browser")
now = time.time()
for ago, url, title, times in (
        (300, "https://kitefestival.test/", "Kite Festival 2027", 9), (2000, "https://harbour.test/", "How a town learnt to fly", 6),
        (5000, "https://weather.test/", "Weather for the coast", 12), (90000, "https://recipes.test/soup", "Soup after the beach", 3),
        (95000, "https://maps.test/", "The harbour, map", 4), (400000, "https://forms.test/", "Questions", 2)):
    for _ in range(times):
        s.visited(url, title, now - ago)
s.bookmark("https://kitefestival.test/", "Kite Festival 2027")
s.bookmark("https://weather.test/", "Weather for the coast")
s.bookmark("https://recipes.test/soup", "Soup after the beach", "Cooking")
s.count_blocked(1284)
s.save_tabs([(1, "https://weather.test/", "Weather for the coast", None, None, now - 900, False, None),
             (2, "https://harbour.test/", "How a town learnt to fly", None, None, now - 600, False, None),
             (3, "https://recipes.test/soup", "Soup after the beach", None, None, now - 300, False, None)])
s.close()
webapps.install("Weather", "https://weather.test/", ident="weather0a1b", background="times")
webapps.records.note("weather0a1b", when=time.time() - 1500, took=24.0, usual=24.0, result="ok", proved=True, messages=1)
webapps.install("Festival", "https://kitefestival.test/", ident="festival0a1b", background="always")
webapps.install("Club", "https://news.test/redirect", ident="club0a1b")      # leads to another site at once
f = filters.Filters(home + "/.cache/kite-browser/filters")
loop = GLib.MainLoop()
f.start(loop.quit)
GLib.timeout_add_seconds(240, loop.quit)
loop.run()
print("prepared:", f.counts, f.problem, "in %.0f s" % (time.time() - now), os.listdir(home + "/.cache/kite-browser/filters"))
sys.stdout.flush()
os._exit(0 if f.main else 1)
