"""Calendar: a month and its days, what comes, one event, files from others.

    kite-calendar [--new] [--day YYYY-MM-DD] [--tab month|next] [FILE.ics] | --remind | --plan

--remind and --plan show nothing: the timer starts the first (remind.py), the second sets it again."""
import datetime as dt
import os
import tempfile
import urllib.parse

import kitemobile as km

km.PhoneWindow
import kiteui  # noqa: E402
from gi.repository import Gio, GLib, Gtk  # noqa: E402
from kitecalls import conf  # noqa: E402

from . import ics, remind  # noqa: E402
from .run import App, start  # noqa: E402
from .month import Dot, Month  # noqa: E402
from .store import TOO_MANY, Store, days_of, read_file, save_settings, settings  # noqa: E402

NEXT_DAYS, NEXT_MOST = 120, 80
BEFORE = ((None, "None"), (0, "When it starts"), (5, "5 minutes before"), (10, "10 minutes before"), (15, "15 minutes before"),
          (30, "30 minutes before"), (60, "1 hour before"), (120, "2 hours before"), (1440, "1 day before"), (2880, "2 days before"))
BEFORE_DAY = ((None, "None"), (-480, "On the day at 8:00"), (360, "The evening before, at 18:00"), (1800, "The day before that, at 18:00"),
              (9600, "A week before, at 8:00"))
SHARED = "kite-share"


def clock(moment):
    return conf.clock(moment.timestamp())


def said_day(day, today=None, year=None):
    """Today, Tomorrow, Monday 4 January."""
    today = today or dt.date.today()
    away = (day - today).days
    name = "%s %d %s" % (day.strftime("%A"), day.day, day.strftime("%B" if day.year == (year or today.year) else "%B %Y"))
    return {0: "Today, ", 1: "Tomorrow, ", -1: "Yesterday, "}.get(away, "") + name


def short_day(day):
    return "%s %d %s" % (day.strftime("%a"), day.day, day.strftime("%b" if day.year == dt.date.today().year else "%b %Y"))


def hours(m, day=None):
    """When, in a row under DAY: 13:00 to 14:00, All day, until 10:00."""
    if not isinstance(m.start, dt.datetime):
        return "All day"
    first, last = days_of(m)
    if day is not None and day > first:
        return "All day" if day < last else "Until %s" % clock(m.end)
    if m.end == m.start:
        return clock(m.start)
    return "%s to %s" % (clock(m.start), clock(m.end)) if last == first else "From %s" % clock(m.start)


def span(m):
    """Its whole time, on its own page."""
    first, last = days_of(m)
    if not isinstance(m.start, dt.datetime):
        return said_day(first) if first == last else "%s to %s" % (short_day(first), short_day(last))
    if first == last:
        return "%s\n%s" % (said_day(first), hours(m))
    return "%s, %s\nto %s, %s" % (short_day(first), clock(m.start), short_day(m.end.date()), clock(m.end))


def kind_of(m):
    return getattr(m.event, "kind", "mine")


def before_words(minutes, all_day):
    known = dict((m, words) for m, words in (BEFORE_DAY if all_day else BEFORE))
    if minutes in known:
        return known[minutes]
    if minutes is not None and minutes < 0:
        return "%d minutes after" % -minutes
    days, rest = divmod(minutes, 1440)
    hour, minute = divmod(rest, 60)
    parts = [("%d day" % days, days), ("%d hour" % hour, hour), ("%d minute" % minute, minute)]
    return " ".join(p + ("s" if n != 1 else "") for p, n in parts if n) + " before"


class CalendarApp(km.PhoneWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Calendar")
        self.store = Store()
        self.pages = {}
        self.set_tabs([("month", "Month"), ("next", "Coming up")], {"month": lambda: self._page("month", MonthPage), "next": lambda: self._page("next", NextPage)})
        self.set_fab("list-add-symbolic", "Add an event", self.add_event)
        self.connect("notify::is-active", lambda *_: self.is_active() and self.again())
        if self.store.broken:
            GLib.idle_add(lambda: self.snack("A calendar file could not be read: %s" % self.store.broken[0]) and False)
        self.plan(quiet=True)

    def _page(self, name, make):
        self.pages[name] = make(self)
        return self.pages[name]

    def again(self):
        """Another program, or another day, since somebody last looked."""
        if self.store.reread() or any(p.today != dt.date.today() for p in self.pages.values()):
            self.look()

    def look(self):
        for page in self.pages.values():
            page.look()

    def day(self):
        page = self.pages.get("month")
        return page.month.day if page else dt.date.today()

    def add_event(self, title="", day=None):
        self.push(EditPage(self, title=title, day=day))

    def open_moment(self, m):
        if kind_of(m) == "birthday":
            start(["kite-contacts", "kite-contact:" + m.event.uid])
        else:
            self.push(EventPage(self, m))

    # -- changes
    def changed(self, words=None, undo=None):
        """Something is written: shown, planned, said."""
        self.look()
        self.plan()
        if words:
            self.snack(words, undo=undo)

    def plan(self, quiet=False):
        def done(fine):
            if fine is False and not quiet:
                self.snack("Reminders cannot ring just now: the phone did not take their time")
        kiteui.run_async(remind.plan, done)

    def write(self, change, words=None):
        """CHANGE() changes calendars; saved at once, and everything as before when the disk does not take it. The way back is
        the text as it was."""
        self.store.reread()                                 # what somebody else wrote meanwhile stays
        before = {name: c.text() for name, c in self.store.calendars.items()}
        touched = []

        def back():
            self.store.reread()
            for name in {n for n, c in self.store.calendars.items() if c in touched or n in before}:
                old = before.get(name)
                if old is None:
                    self.store.calendars[name] = ics.Calendar()
                elif old != self.store.calendars[name].text():
                    self.store.calendars[name] = ics.Calendar.read(old)
                else:
                    continue
                self.store.save(self.store.calendars[name])
            self.changed()
        result = change()
        try:
            for name, calendar in self.store.calendars.items():
                if calendar.text() != before.get(name):
                    touched.append(calendar)
                    self.store.save(calendar)
        except OSError as e:
            for name, old in before.items():
                self.store.calendars[name] = ics.Calendar.read(old)
            for name in set(self.store.calendars) - set(before):
                del self.store.calendars[name]
            self.store.stamps.clear()                       # of two files one may be on the disk: it is what stands there that counts
            self.store.reread()
            self.look()
            km.message(self, "Not saved", "The phone's storage may be full (%s). Free some space, then try again." % (e.strerror or e), error=True)
            return False
        self.changed(words, back if words else None)
        return True if result is None else result

    # -- started with something
    def arrive(self, arguments):
        def option(name):
            return arguments[arguments.index(name) + 1] if name in arguments[:-1] else None
        if option("--tab") in ("month", "next"):
            self.show_tab(option("--tab"))
        if option("--day"):
            try:
                self.show_tab("month")
                self.pages["month"].month.go(dt.date.fromisoformat(option("--day")))
            except ValueError:
                pass
        if "--new" in arguments:
            self.add_event()
        for word in arguments:
            path = urllib.parse.unquote(word[7:]) if word.startswith("file://") else word
            if path.lower().endswith((".ics", ".ical", ".ifb", ".icalendar")) or os.path.isfile(path):
                GLib.idle_add(lambda p=path: self.take(p) and False)

    def take(self, path):
        try:
            found = read_file(path)
        except (OSError, ValueError):
            km.message(self, "This is no calendar", "“%s” could not be read as one." % os.path.basename(path), error=True)
            return
        if not found.events:
            km.message(self, "Nothing in it", "“%s” is a calendar without events." % os.path.basename(path))
            return
        if len(found.events) > TOO_MANY:
            km.message(self, "Too many events", "“%s” has %d. Calendar takes %d of one file." % (os.path.basename(path), len(found.events), TOO_MANY), error=True)
            return
        self.push(TakePage(self, found, os.path.basename(path)))

    def open_file(self):
        chooser = km.FileChooser(title="Open a calendar file", parent=self, action=Gtk.FileChooserAction.OPEN)
        only = Gtk.FileFilter()
        only.set_name("Calendar files")
        only.add_pattern("*.ics")
        chooser.add_filter(only)
        if chooser.run() == Gtk.ResponseType.ACCEPT:
            GLib.idle_add(lambda p=chooser.get_filename(): self.take(p) and False)
        chooser.destroy()

    def share(self, text, name):
        """TEXT as a file for the share sheet."""
        folder = tempfile.mkdtemp(prefix="kite-calendar-", dir=os.environ.get("XDG_RUNTIME_DIR") or None)
        path = os.path.join(folder, "".join(c if c.isalnum() or c in " -_" else "_" for c in name)[:60].strip() + ".ics")
        try:
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(text)
            Gio.Subprocess.new([SHARED, path], Gio.SubprocessFlags.NONE)
        except (OSError, GLib.Error) as e:
            self.snack("That did not work: %s" % e)


def row_of(window, m, day=None):
    kind = kind_of(m)
    place = " ".join(m.event.place.split())
    text = " · ".join(t for t in ((hours(m, day) if kind == "mine" else None), place, m.event.note if kind != "mine" else None) if t)
    return km.Row(m.event.title, text or None, icon=Dot(kind), chevron=False, on_activate=lambda: window.open_moment(m))


class MonthPage(km.Page):
    def __init__(self, window):
        self.of, self.today = window, dt.date.today()
        super().__init__("Calendar", actions=[km.IconButton("edit-find-symbolic", "Search", lambda: window.push(SearchPage(window))),
                                              km.IconButton("view-more-symbolic", "More", self.more)])
        self.month = Month(self.today, self.marks, self.chosen, self.named)
        self.under = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=km.SMALL)
        self.add(self.month, self.under)
        self.named(self.month.shown)
        self.chosen(self.today)

    def named(self, first):
        self.set_title(first.strftime("%B" if first.year == self.today.year else "%B %Y"))

    def marks(self, first, last):
        return {day: [kind_of(m) for m in found] for day, found in self.of.store.days(first, last).items()}

    def look(self):
        if self.month.day == self.today != dt.date.today():
            self.month.day = dt.date.today()
        self.today = dt.date.today()
        self.month.go(self.month.day, tell=False)
        self.named(self.month.shown)
        self.chosen(self.month.day)

    def chosen(self, day):
        for child in self.under.get_children():
            child.destroy()
        name = km.Section(said_day(day, self.today))
        if day != self.today:
            line = Gtk.Box()
            back = km.TextButton("Today", lambda: self.month.go(dt.date.today()))
            km.set_name(back, "Go to today")
            line.pack_start(name, True, True, 0)
            line.pack_end(back, False, False, 0)
            name = line
        self.under.pack_start(name, False, False, 0)
        found = self.of.store.days(day, day).get(day, [])
        card = km.Card(*(row_of(self.of, m, day) for m in found)) if found else \
            km.Card(km.Row("Nothing planned", chevron=False))
        self.under.pack_start(card, False, False, 0)
        self.under.show_all()

    def more(self):
        km.ActionSheet(self.of, "Calendar", [
            ("emblem-system-symbolic", "Holidays, birthdays, reminders", lambda: self.of.push(ChoicePage(self.of))),
            ("document-open-symbolic", "Open a calendar file", self.of.open_file),
            ("emblem-shared-symbolic", "Share all my events", self.share)]).open()

    def share(self):
        mine = self.of.store.calendars.get("mine.ics")
        if mine is None or not mine.events:
            self.of.snack("There are no events yet")
        else:
            self.of.share(mine.text(), "My calendar")


class NextPage(km.Page):
    def __init__(self, window):
        self.of, self.today = window, dt.date.today()
        super().__init__("Coming up")
        self.look()

    def look(self):
        self.today = dt.date.today()
        self.clear()
        days = self.of.store.days(self.today, self.today + dt.timedelta(days=NEXT_DAYS))
        count, own = 0, any(kind_of(m) == "mine" for found in days.values() for m in found)
        if not days:
            self.set_state("empty", "Nothing coming up", "What you add stands here, with holidays and birthdays.", icon="kite-calendar",
                           button=("Add an event", self.of.add_event))
            return
        self.set_state("ready")
        for day in sorted(days):
            # what lasts longer stands on its first day, or on today
            found = [m for m in days[day] if days_of(m)[0] == day or day == self.today]
            if not found:
                continue
            self.add(km.Section(said_day(day, self.today)), km.Card(*(row_of(self.of, m, day) for m in found)))
            count += len(found)
            if count >= NEXT_MOST:
                break
        if not own:
            self.add(km.Label("You have planned nothing for the next months.", use="hint", lines=2))


class SearchPage(km.Page):
    def __init__(self, window):
        self.of, self.today = window, dt.date.today()
        self.field = km.SearchField("Search events", self.show)
        super().__init__("Search", top=self.field)
        self.typing = True
        self.on_shown = self.field.grab_focus
        self.show("")

    def show(self, words):
        self.clear()
        self.set_state("ready")
        if not words.strip():
            return self.set_state("empty", "What are you looking for?", "A word from its name, its place or its note.", icon="edit-find-symbolic")
        found = self.of.store.search(words)
        if not found:
            return self.set_state("empty", "Nothing found", "No event has “%s” in it." % words.strip(), icon="edit-find-symbolic")
        self.add(km.Card(*(km.Row(m.event.title, "%s · %s" % (short_day(days_of(m)[0]), hours(m)), chevron=False,
                                  on_activate=lambda m=m: self.of.open_moment(m)) for m in found)))


class EventPage(km.Page):
    def __init__(self, window, m):
        self.of, self.m = window, m
        event, mine = m.event, kind_of(m) == "mine"
        actions = [km.IconButton("emblem-shared-symbolic", "Share", self.share), km.IconButton("edit-delete-symbolic", "Delete", self.delete)] if mine else []
        super().__init__("Event" if mine else "Holiday" if kind_of(m) == "holiday" else "Joint leave", actions=actions,
                         foot=km.BigButton("Edit", self.edit, kind="plain") if mine else None)
        head = km.Label(event.title, use="head", lines=4)
        self.add(head, km.Label(span(m), use="body", lines=4))
        rows = []
        if event.repeats or event.odd:
            rows.append(km.Row("Repeats", self.repeat_words(), icon="media-playlist-repeat-symbolic", lines=3))
        elif self.row() is not event:
            rows.append(km.Row("One of a row", "It was changed for this day only", icon="media-playlist-repeat-symbolic"))
        if mine:
            before = event.reminders()
            rows.append(km.Row("Reminder", "\n".join(before_words(n, event.all_day) for n in before) or "None", icon="notifications-symbolic", lines=4))
        if event.place:
            rows.append(km.Row(event.place, "Place", icon="mark-location-symbolic", lines=3))
        if event.note:
            rows.append(km.Row(event.note, "Note" if mine else None, icon="text-x-generic-symbolic", lines=12))
        for row in rows:
            row.title.set_selectable(False)
        if rows:
            self.add(km.Card(*rows))
        if kind_of(m) == "leave":
            self.add(km.Label("Many offices close; whether yours does is its own decision.", use="hint", lines=3))

    def row(self):
        """The whole row that this day belongs to."""
        event = self.m.event
        if getattr(event, "part", None) is not None and event.part.get("RECURRENCE-ID") and not any(e is event for e in event.calendar.events):
            return self.of.store.find(event.uid) or event
        return event

    def repeat_words(self):
        event = self.m.event
        if event.rule is None:
            return "On some more days" if event.more else "In its own way: only the first day stands here"
        return event.rule.said_plainly(event.start.date() if isinstance(event.start, dt.datetime) else event.start)

    def share(self):
        self.of.share(ics.alone(self.row()), self.m.event.title)

    def edit(self):
        self.of.push(EditPage(self.of, self.m))

    def delete(self):
        whole = self.row()
        if whole.repeats:
            which(self.of, "Delete", lambda how: self.really(how, whole), whole is not self.m.event)
        else:
            self.really("all", whole)

    def really(self, how, whole):
        if how == "after" and self.m.start == ics.here(whole.start):    # from the first day on: that is all of it
            how = "all"

        def change():
            now = self.of.store.current(whole)
            if now is None:
                return                                      # somebody else has deleted it
            if how == "all":
                now.calendar.remove(now)
            else:
                leave(now, self.m, how)
        if self.of.write(change, "Deleted"):
            self.of.pop()


def which(window, what, then, changed=False):
    """A repeated event: which of its days?"""
    names = {"Delete": ("Only this day", "This one and all after it", "All of them")}.get(what, ("Only this day", "This one and all after it", "All of them"))
    items = [("one", names[0]), ("after", names[1]), ("all", names[2])]
    km.choose(window, "%s which?" % what, items if not changed else [items[0], items[2]], None, then)


def leave(event, m, how):
    """EVENT without M ("one") or without M and all after it."""
    key = m.event.replaces() if m.event.part.get("RECURRENCE-ID") else None
    start = m.start if key is None else key
    if isinstance(start, dt.datetime) and event.start.tzinfo is not None:
        start = start.astimezone(event.start.tzinfo)
    if how == "one":
        event.leave_out(start)
    else:
        event.end_before(start)
    event.calendar.tidy(event)


class EditPage(km.Page):
    """M: a day of an event that is changed; without it a new one."""

    def __init__(self, window, m=None, title="", day=None):
        self.of, self.m = window, m
        self.now = settings()
        event = m.event if m else None
        self.whole = EventPage.row(self) if m else None
        if m:
            self.all_day = event.all_day
            self.start, self.end = m.start, m.end
            self.before = event.reminders()
            self.rule = event.part.words("RRULE") or None
        else:
            now = dt.datetime.now().astimezone()
            day = day or window.day()
            # the next full hour, or the one after when its reminder would have passed by now
            ahead = now + dt.timedelta(minutes=min(60, max(0, self.now["reminder"] or 0)))
            hour = (24 if ahead.date() != day else ahead.hour + 1) if day == now.date() else 9
            if hour > 23:
                day, hour = day + dt.timedelta(days=1), 9
            self.all_day = False
            self.start = dt.datetime.combine(day, dt.time(hour)).astimezone()
            self.end = self.start + dt.timedelta(hours=1)
            self.before = [self.now["reminder"]] if self.now["reminder"] is not None else []
            self.rule = None
        self.first = self._now()
        super().__init__("Edit event" if m else "New event", foot=km.BigButton("Save", self.save))
        self.name = km.Field("Name", event.title if event and event.part.words("SUMMARY") else title, placeholder="What is it?", on_change=lambda _t: self.name.set_problem(None))
        self.place = km.Field("Place", event.place if event else "", placeholder="Optional")
        self.note = km.Field("Note", " ".join(event.note.split("\n")) if event else "", placeholder="Optional")
        self.rest = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.add(self.name, self.rest, self.place, self.note)
        self.build()
        if not m:
            self.typing = True
            self.on_shown = self.name.entry.grab_focus
        else:                                                           # GTK marks all of the first field as a page arrives
            self.name.entry.connect("map", lambda e: GLib.idle_add(lambda: e.select_region(-1, -1) and False))

    def _now(self):
        return self.all_day, self.start, self.end, list(self.before), self.rule

    def days(self):
        """The first and the last day, as they are shown."""
        if self.all_day:
            return self.start, self.end - dt.timedelta(days=1)
        return self.start.date(), self.end.date()

    def build(self):
        for child in self.rest.get_children():
            child.destroy()
        first, last = self.days()
        rows = [km.SwitchRow("All day", active=self.all_day, on_change=self.whole_day)]
        if self.all_day:
            rows += [km.Row("First day", value=short_day(first), on_activate=lambda: self.pick_day("First day", first, self.first_day)),
                     km.Row("Last day", value=short_day(last), on_activate=lambda: self.pick_day("Last day", last, self.last_day))]
        else:
            later = (last - first).days
            rows += [km.Row("Day", value=short_day(first), on_activate=lambda: self.pick_day("Day", first, self.first_day)),
                     km.Row("From", value=clock(self.start), on_activate=lambda: self.pick_hour("From", self.start, self.from_hour)),
                     km.Row("Until", "The next day" if later == 1 else short_day(last) if later else None, value=clock(self.end),
                            on_activate=lambda: self.pick_hour("Until", self.end, self.until_hour))]
        self.rest.pack_start(km.Card(*rows), False, False, 0)
        more = km.Card(
            km.Row("Repeat", value=self.repeat_words(), icon="media-playlist-repeat-symbolic", on_activate=self.repeat),
            km.Row("Reminder", value=", ".join(before_words(n, self.all_day) for n in self.before) or "None", icon="notifications-symbolic",
                   on_activate=self.remind))
        more.set_margin_top(km.GAP)
        self.rest.pack_start(more, False, False, 0)
        self.rest.show_all()

    # -- days and hours
    def whole_day(self, on):
        if on == self.all_day:
            return
        first, last = self.days()
        self.all_day = on
        if on:
            self.start, self.end = first, max(first, last) + dt.timedelta(days=1)
            self.before = [-480] if self.before else []
        else:
            self.start = dt.datetime.combine(first, dt.time(9)).astimezone()
            self.end = dt.datetime.combine(last, dt.time(10)).astimezone()
            self.before = [self.now["reminder"] or 15] if self.before else []
        GLib.idle_add(lambda: self.build() and False)

    def pick_day(self, title, day, chosen):
        sheet = km.Sheet(self.of, title)
        named = km.Label(day.strftime("%B %Y"), use="body", xalign=0.5)
        month = Month(day, on_month=lambda first: named.set_text(first.strftime("%B %Y")), on_tap=lambda new: (sheet.close(), chosen(new)))
        sheet.add(named, month)
        sheet.open()

    def pick_hour(self, title, moment, chosen):
        sheet = km.Sheet(self.of, title)
        twelve = clock(moment).lower().endswith("m")
        half = None
        if twelve:
            hour = km.Wheel("Hour", 12, moment.hour % 12, lambda value: str(value or 12))
            half = km.Wheel("Before or after noon", 2, moment.hour // 12, ("AM", "PM").__getitem__, part=0.6)
        else:
            hour = km.Wheel("Hour", 24, moment.hour)
        minute = km.Wheel("Minute", 60, moment.minute)
        sheet.add(km.wheels(hour, ":", minute, *([half] if half else [])))
        sheet.set_foot(km.BigButton("Done", lambda: (sheet.close(), chosen(hour.value() + (12 * half.value() if half else 0), minute.value()))))
        sheet.open()

    def first_day(self, day):
        by = day - self.days()[0]
        self.start, self.end = (self.start + by, self.end + by) if self.all_day else (self._moved(self.start, by), self._moved(self.end, by))
        self.build()

    def last_day(self, day):
        if day < self.start:
            self.start = day
        self.end = day + dt.timedelta(days=1)
        self.build()

    @staticmethod
    def _moved(moment, by):
        """The same hour on another day, also when the clocks change between them."""
        return (moment.replace(tzinfo=None) + by).astimezone()

    def from_hour(self, hour, minute):
        lasts = self.end - self.start
        self.start = self.start.replace(tzinfo=None, hour=hour, minute=minute).astimezone()
        self.end = self.start + lasts
        self.build()

    def until_hour(self, hour, minute):
        end = self.end.replace(tzinfo=None, hour=hour, minute=minute)
        begin = self.start.replace(tzinfo=None)
        if (end.date() - begin.date()).days <= 1:                       # earlier than its start: the next day; and back again
            end = end.replace(year=begin.year, month=begin.month, day=begin.day)
            end += dt.timedelta(days=1) if end < begin else dt.timedelta(0)
        self.end = end.astimezone()
        self.build()

    # -- repeats, reminders
    def rules(self):
        day = self.days()[0]
        number = (day.day - 1) // 7 + 1
        name = ics.DAYS[day.weekday()]
        nth = -1 if number == 5 else number
        out = [(None, "Never"), ("FREQ=DAILY", "Every day"), ("FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR", "Every weekday"),
               ("FREQ=WEEKLY", "Every week, %s" % day.strftime("%A")), ("FREQ=WEEKLY;INTERVAL=2", "Every 2 weeks"),
               ("FREQ=MONTHLY", "Every month, day %d" % day.day),
               ("FREQ=MONTHLY;BYDAY=%d%s" % (nth, name), "Every month, %s %s" % (
                   {1: "1st", 2: "2nd", 3: "3rd", 4: "4th", -1: "last"}[nth], day.strftime("%A"))), ("FREQ=YEARLY", "Every year")]
        if self.rule and self.rule not in dict(out):
            out.insert(1, (self.rule, ics.Rule(self.rule).said_plainly(day)))
        return out

    def repeat_words(self):
        return dict(self.rules())[self.rule] if self.rule else "Never"

    def repeat(self):
        def chosen(rule):
            self.rule = rule
            self.build()
        km.choose(self.of, "Repeat", self.rules(), self.rule, chosen)

    def remind(self):
        items = list(BEFORE_DAY if self.all_day else BEFORE)
        if len(self.before) == 1 and self.before[0] not in dict(items):
            items.append((self.before[0], before_words(self.before[0], self.all_day)))
        km.choose(self.of, "Reminder", items, self.before[0] if len(self.before) == 1 else None if not self.before else "several",
                  lambda n: (setattr(self, "before", [] if n is None else [n]), self.build()))

    # -- done
    def save(self):
        title = self.name.get_text().strip()
        if not title:
            self.name.set_problem("A name, please: it is what reminds you")
            self.name.entry.grab_focus()
            return
        if self.m is None:
            def change():
                self.of.store.mine().add(ics.new_event(title, self.start, self.end, place=self.place.get_text().strip(),
                                                       note=self.note.get_text().strip(), rule=self.rule or False, reminders=self.before))
            self.done(change, "Added on %s" % short_day(self.days()[0]))
        elif self.whole.repeats and self.rule == self.first[4]:
            which(self.of, "Change", lambda how: self.changed(title, how), self.whole is not self.m.event)
        else:
            self.changed(title, "all")

    def changed(self, title, how):
        whole, m = self.whole, self.m
        note = self.note.get_text().strip()
        note = None if note == " ".join(m.event.note.split("\n")).strip() else note      # its lines stay when nobody touched them
        about = {"title": title, "place": self.place.get_text().strip(), "note": note, "reminders": self.before}
        if how == "after" and m.start == ics.here(whole.start):
            how = "all"

        def change():
            now = self.of.store.current(whole)
            if now is None:                                                             # deleted meanwhile: what was written here is not lost
                self.of.store.mine().add(ics.new_event(start=self.start, end=self.end, rule=self.rule or False, **dict(about, note=self.note.get_text().strip())))
                return
            if how == "all":
                target = now
                if self._now()[:3] == self.first[:3] and self.rule == self.first[4]:    # its times stay as they are written, in their own zone
                    target.set(**about)
                    return
                if target.all_day == self.all_day and target.repeats:
                    by = (self.start - m.start) if self.all_day else self.start.replace(tzinfo=None) - m.start.replace(tzinfo=None)
                    start = target.start + by if self.all_day else self._moved(ics.here(target.start), by)
                else:
                    start = self.start
                target.set(start=start, end=start + (self.end - self.start), rule=self.rule if self.rule != self.first[4] else False, **about)
                target.calendar.tidy(target)
                return
            rule = False
            if how == "after":
                rule = self.rule
                left = now.rule.count if now.rule else None
                if left:                                                # the rest of those that were counted
                    begin = dt.datetime(1, 1, 2, tzinfo=dt.timezone.utc)
                    gone = sum(1 for x in now.between(begin, ics.event_start(m)) if ics.order(x) < ics.order(m))
                    rule = ";".join(p for p in self.rule.split(";") if not p.upper().startswith("COUNT")) + ";COUNT=%d" % max(1, left - gone)
            about["note"] = m.event.note if note is None else note
            new = ics.new_event(start=self.start, end=self.end, rule=rule, **about)
            leave(now, m, how)
            now.calendar.add(new)
        self.done(change, "Saved", pages=2)

    def done(self, change, words, pages=1):
        if self.of.write(change, words):
            self.quiet_back = False
            for _ in range(pages):
                self.of.pop()


class TakePage(km.Page):
    """What a file has in it, before any of it is ours."""

    def __init__(self, window, found, name):
        self.of, self.found = window, found
        events = found.events
        gone = found.method == "CANCEL"
        ours = {e.uid for c in window.store.calendars.values() for e in c.events if e.uid}
        known = [e for e in events if e.uid in ours]
        count = len(events)
        many = "%d events" % count if count > 1 else "It"
        words = ("Remove %s" % ("them" if count > 1 else "it") if gone else "Update" if len(known) == count else
                 "Add %s" % ("%d events" % count if count > 1 else "to my calendar"))
        super().__init__("Calendar file", foot=km.BigButton(words, self.take, kind="danger" if gone else "main"))
        said = "%s was called off." % many if gone else \
            "%s here already and will be brought up to date." % ("%d of them are" % len(known) if count > 1 else "It is") if known else None
        by = events[0].part.get("ORGANIZER") if count == 1 else None
        if by is not None and found.method == "REQUEST":
            who = by.params.get("CN", "").strip('"') or by.value.lower().replace("mailto:", "")
            self.add(km.Label("%s invites you. They hear your answer when you answer the mail it came with." % who, use="body", lines=4))
        if said:
            self.add(km.Label(said, use="body", lines=3))
        now = dt.datetime.now().astimezone()
        rows = []
        for event in events[:40]:
            ahead = event.between(now, now + dt.timedelta(days=400)) or event.between(ics.event_start(event) - dt.timedelta(days=1), now)
            m = ahead[0] if ahead else ics.Moment(ics.here(event.start), ics.here(event.end), event)
            when = "%s · %s" % (short_day(days_of(m)[0]), hours(m))
            rows.append(km.Row(event.title, "\n".join(t for t in (when, event.place, "Repeats" if event.repeats else None) if t), icon=Dot("mine"), lines=4))
        self.add(km.Section(found.name or name), km.Card(*rows))
        if count > 40 or found.skipped:
            self.add(km.Label(" ".join(t for t in ("And %d more." % (count - 40) if count > 40 else "", "%d could not be read." % found.skipped if
                                                   found.skipped else "") if t), use="hint", lines=2))

    def take(self):
        gone = self.found.method == "CANCEL"
        count = len(self.found.events)

        def change():
            self.of.store.take(self.found)
        first = self.found.events[0].start
        if self.of.write(change, "Removed" if gone else "%d events are in your calendar" % count if count > 1 else "It is in your calendar"):
            self.of.pop()
            page = self.of.pages.get("month")
            if page and not gone:
                page.month.go(ics.here(first).date() if isinstance(first, dt.datetime) else first)


class ChoicePage(km.Page):
    """Holidays, birthdays, the usual reminder."""

    def __init__(self, window):
        self.of = window
        super().__init__("Calendar settings")
        self.build()

    def build(self):
        self.clear()
        now = settings()
        store = self.of.store
        self.add(km.Section("Beside my events"), km.Card(
            km.SwitchRow("Indonesia's holidays", "Red, as on the wall", now["holidays"], lambda on: self.change(holidays=on)),
            km.SwitchRow("Joint leave", "Cuti bersama", now["leave"], lambda on: self.change(leave=on)),
            km.SwitchRow("Birthdays", "From Contacts", now["birthdays"], lambda on: self.change(birthdays=on))))
        until = store.holidays.get("until") if store.holidays else None
        if until:
            self.add(km.Label("The government names them for one year at a time: here until the end of %d, then with an update. Eid is confirmed shortly "
                              "before it." % until, use="hint", lines=5))
        self.add(km.Section("New events"), km.Card(km.Row("Remind me", value=before_words(now["reminder"], False) if now["reminder"] is not None else "Not at all",
                                                          on_activate=self.remind)))
        self.add(km.Label("Your events are files on this phone, in Calendar's folder, and go into its backup. Nothing is sent anywhere.", use="hint", lines=3))

    def remind(self):
        km.choose(self.of, "Remind me", BEFORE, settings()["reminder"], lambda n: self.change(reminder=n) or self.build())

    def change(self, **what):
        try:
            save_settings(**what)
        except OSError as e:
            self.of.snack("Not saved: %s" % (e.strerror or e))
            return
        self.of.store.settings = settings()
        self.of.store.reread()
        self.of.changed()


def main(argv):
    if "--help" in argv or "-h" in argv:
        print(__doc__.split("\n\n")[1].strip())
        return 0
    return App("org.kiteos.Calendar", CalendarApp, "kite-calendar").run(argv)
