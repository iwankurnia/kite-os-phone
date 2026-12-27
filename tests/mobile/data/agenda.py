#!/usr/bin/python3
"""A made-up calendar around today (not called calendar.py: Python would take it for its own): `setup = python3 /repo/tests/mobile/data/agenda.py [empty]`; invite.ics lies in the home."""
import datetime as dt
import os
import sys

sys.path.insert(0, "/usr/lib/kite/mobile")
sys.path.insert(1, "/usr/lib/kite/apps")
from kiteplan import ics, store  # noqa: E402

store.save_settings(holidays=True)
fake = os.path.join(os.environ["HOME"], "fake", "bin")          # a systemd that takes every timer
os.makedirs(fake, exist_ok=True)
with open(os.path.join(fake, "systemctl"), "w", encoding="utf-8") as f:
    f.write("#!/bin/sh\nexit 0\n")
os.chmod(os.path.join(fake, "systemctl"), 0o755)
today = dt.date.today()


def at(days, hour, minute=0):
    return dt.datetime.combine(today + dt.timedelta(days=days), dt.time(hour, minute)).astimezone()


def put(title, start, end, **more):
    calendar.add(ics.new_event(title, start, end, **more))


if "empty" not in sys.argv:
    s = store.Store()
    calendar = s.mine()
    put("Team sync", at(0, 13), at(0, 14), place="Room 2", rule="FREQ=WEEKLY", reminders=[10], note="Bring the numbers for the spring festival.")
    put("Dinner with Rina", at(0, 19), at(0, 21, 30), place="The café by the pier", reminders=[60])
    put("Dentist", at(1, 8, 30), at(1, 9, 15), place="Jalan Melati 5", reminders=[1440])
    put("Kite festival", today + dt.timedelta(days=5), today + dt.timedelta(days=8), place="Beach", reminders=[360])
    put("Rent", today + dt.timedelta(days=9), today + dt.timedelta(days=10), rule="FREQ=MONTHLY", reminders=[-480])
    put("Running", at(-3, 6), at(-3, 7), rule="FREQ=WEEKLY;BYDAY=MO,WE,FR")
    s.save(calendar)
invite = ics.Calendar()
invite.root.put("METHOD", "REQUEST")
event = ics.new_event("Planning for the new year", at(3, 10), at(3, 11, 30), place="Meeting room Merapi", rule="FREQ=WEEKLY;COUNT=4", reminders=[15])
event.part.put("ORGANIZER", "mailto:sari@example.org", {"CN": "Sari"})
invite.add(event)
with open(os.path.join(os.environ["HOME"], "invite.ics"), "w", encoding="utf-8") as f:
    f.write(invite.text())
