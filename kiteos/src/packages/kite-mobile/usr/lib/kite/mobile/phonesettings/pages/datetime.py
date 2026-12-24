"""Settings > Date and time on a phone: the laptop's page; the date and the time by
hand are asked for on a page."""
import time

from gi.repository import GLib

from .. import desktop, forms

desk = desktop.module("pages.datetime")


def check(values):
    try:
        day = time.strptime(values["date"].strip(), "%Y-%m-%d")
        clock = time.strptime(values["time"].strip(), "%H:%M")
    except ValueError:
        return "Write the date as 2026-12-31 and the time as 18:30."
    values["seconds"] = time.mktime((day.tm_year, day.tm_mon, day.tm_mday, clock.tm_hour, clock.tm_min, 0, 0, 0, -1))
    return ""


class Page(desk.Page):
    def on_manual(self, _button):
        form = forms.Form(self.window, "Set the date and time", ok="Set")
        form.entry("date", "Date", time.strftime("%Y-%m-%d"), hint="Year, month, day")
        form.entry("time", "Time", time.strftime("%H:%M"), hint="From 00:00 to 23:59")
        form.check = check
        values = form.ask()
        if values:
            check(values)
            self.call("SetTime", GLib.Variant("(xbb)", (int(values["seconds"] * 1000000), False, True)), "The time")
