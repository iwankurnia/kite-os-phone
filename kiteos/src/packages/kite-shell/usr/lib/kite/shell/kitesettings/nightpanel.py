"""Settings > Display > Night light: the card (nightlight.py has the logic,
/usr/lib/kite/shell/kite-nightlight runs wlsunset).

    panel = NightPanel(page)      # page: the Display page (for rows and later())
    panel.widget                  # the section to pack
    panel.refresh()               # read the file again (when the page is shown)
"""
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

import kiteui  # noqa: E402

from . import nightlight, widgets  # noqa: E402

ROWS = (("night-light", "Night light", "night light warm colours blue light evening eyes wlsunset"),
        ("night-schedule", "Schedule", "night light sunset sunrise hours time"),
        ("night-warmth", "Warmth", "night light strength colour temperature"))


class NightPanel:
    def __init__(self, page):
        self.page = page
        self.choices = nightlight.read()
        self.coords = None
        self.times = None
        self.switch = widgets.switch(False, self.on_switch)
        self.schedule = widgets.dropdown(nightlight.SCHEDULES, "sun", self.on_schedule)
        hours = nightlight.half_hours()
        self.start = widgets.dropdown(hours, "21:00", lambda v: self.change(FROM=v))
        self.end = widgets.dropdown(hours, "07:00", lambda v: self.change(TO=v))
        self.warmth = widgets.slider(0, 100, 5, 50, lambda v: self.change(WARMTH=int(round(v))), settle_ms=300,
                                     width=200)

        card = kiteui.Card()
        self.main_row = card.add_row(page.row("night-light", None, self.switch,
                                              icon="night-light-symbolic"))
        self.schedule_row = card.add_row(page.row("night-schedule", "When the colours are warmer",
                                                  self.schedule))
        self.start_row = card.add_row(kiteui.Row("Turn on at", None, control=self.start))
        self.end_row = card.add_row(kiteui.Row("Turn off at", None, control=self.end))
        widgets.speak(self.warmth, "Warmth")
        self.warmth_row = card.add_row(page.row("night-warmth", "Warmer is easier on the eyes at night",
                                                widgets.buttons(kiteui.label("Less", "kite-muted", "kite-small"),
                                                                self.warmth,
                                                                kiteui.label("More", "kite-muted", "kite-small"))))
        self.missing = widgets.note("Night light needs the wlsunset package, which is not installed.")
        self.widget = widgets.section("Night light", card, self.missing)
        self.card = card

    # ---------------------------------------------------------------- reading --
    def refresh(self):
        def work():
            zone = nightlight.time_zone()
            coords = nightlight.coordinates(zone)
            times = nightlight.sun_times(*coords) if coords else None
            return nightlight.read(), coords, times, nightlight.available()

        self.page.later(work, self.fill, extra=True)

    def fill(self, state):
        self.choices, self.coords, self.times, have = state
        self.card.set_sensitive(have)
        widgets.show(self.missing, not have)
        self.switch.set_quietly(have and self.choices["ENABLED"] == "1")
        self.schedule.set_quietly(self.choices["SCHEDULE"])
        self.start.set_quietly(self.choices["FROM"])
        self.end.set_quietly(self.choices["TO"])
        widgets.set_quietly(self.warmth, lambda: self.warmth.set_value(int(self.choices["WARMTH"])))
        self.show_rows()

    def show_rows(self):
        on = self.choices["ENABLED"] == "1"
        hours = self.choices["SCHEDULE"] == "hours" or (self.choices["SCHEDULE"] == "sun" and not self.coords)
        self.main_row.set_subtitle(nightlight.describe(self.choices, self.coords, self.times))
        for row, visible in ((self.schedule_row, on), (self.start_row, on and hours), (self.end_row, on and hours),
                             (self.warmth_row, on)):
            widgets.show(row, visible)
        getattr(self.page, "remeasure", lambda: None)()

    # ---------------------------------------------------------------- changes --
    def change(self, **changes):
        changes = {k: str(v) for k, v in changes.items()}
        self.choices.update(changes)
        self.show_rows()
        # (restart() says whether its helper ran: without one there is nothing to start)
        self.page.save(lambda: (nightlight.write(**changes), nightlight.restart()) and True)

    def on_switch(self, on):
        self.change(ENABLED="1" if on else "0")

    def on_schedule(self, value):
        self.change(SCHEDULE=value)
