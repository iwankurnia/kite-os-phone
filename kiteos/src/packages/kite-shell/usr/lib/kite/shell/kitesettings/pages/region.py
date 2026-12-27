"""Settings > Region and language: your language, the formats of dates,
numbers and money, the clock's and the calendar's ways, and the language of
the whole computer (the login screen, new accounts).

Your language and formats are written to ~/.config/kite/locale.conf and
take effect the next time you sign in (locales.py says who reads what); the
page has the button for it. Every language Debian knows is offered. One this
computer does not have ready is made ready first by kite-language, as root
(an administrator's password); so are the letters and the translations it
lacks, from the internet.

The clock's 12 or 24 hours (GSettings clock-format), the order of its short
date and the calendar's first day (kite-shell-config kite-shell date_order,
week_start) change the taskbar at once, and follow a region that is chosen.
Nothing here runs while the page is hidden, but a language being made ready
is finished.
"""
import datetime
import os

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402

from .. import locales, util, widgets  # noqa: E402
from ..page import BasePage  # noqa: E402

SCHEMA = "org.gnome.desktop.interface"
ACCOUNTS = "org.freedesktop.Accounts"
READY = "The new language is ready. Sign out to use it."        # (a phone has its own: phonesettings)


def interface_settings():
    source = Gio.SettingsSchemaSource.get_default()
    if source is None or source.lookup(SCHEMA, True) is None:
        return None
    return Gio.Settings.new(SCHEMA)


def take(language=None, formats=None, region=None):
    """Write what was chosen; not on the main loop. REGION: a region whose own
    ways the clock and the calendar take, as in Windows (each can be changed on
    the page). Returns the clock's "12h" or "24h" of it, for GSettings."""
    locales.write_choice(language=language, formats=formats)
    if not region:
        return None
    examples = locales.format_examples(region)
    locales.set_date_order(examples["order"])
    locales.set_week_start("")
    return examples["clock"]


def tell_accounts(language):
    """The account service hears it too: Flathub's apps take the languages
    they fetch from there. Nothing depends on it, so nothing is said."""
    def found(bus, result):
        try:
            path = bus.call_finish(result).unpack()[0]
        except GLib.Error:
            return
        bus.call(ACCOUNTS, path, ACCOUNTS + ".User", "SetLanguage", GLib.Variant("(s)", (language,)), None,
                 Gio.DBusCallFlags.NONE, 5000, None, None)
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
    except GLib.Error:
        return
    bus.call(ACCOUNTS, "/org/freedesktop/Accounts", ACCOUNTS, "FindUserById",
             GLib.Variant("(x)", (os.getuid(),)), None, Gio.DBusCallFlags.NONE, 5000, None, found)


def ended(words):
    """WORDS as a sentence that ends."""
    return words if not words or words[-1] in ".!?" else words + "."


class Job:
    """One run of kite-language, whatever becomes of the page and its window: a
    page that comes on screen shows the one that runs (Job.running), and the
    choice is written when it has gone well. WATCH is called with each change;
    with nobody watching at the end, a notification says how it went."""

    running = None

    def __init__(self, app, title, work, choice=None, well=""):
        self.app, self.title, self.work = app, title, work
        self.choice, self.well = choice, well
        self.watch = None
        self.step, self.words = "", "An administrator's password is asked for"
        self.stopping = False
        self.outcome = None             # (words, kind) for the page, once it has ended

    def start(self):
        Job.running = self
        if self.app is not None:
            self.app.hold()             # closing the window ends neither the work nor what follows it
        kiteui.run_async(lambda: self.work.run(lambda *a: GLib.idle_add(self.told, *a)), self.done,
                         lambda error: self.done((False, str(error))))

    def cancel(self):
        self.stopping = True
        self.words = "Stopping, and putting back what was"
        self.changed()
        kiteui.run_async(self.work.stop)

    def told(self, kind, words):
        if not self.stopping:
            if kind == "step":
                self.step = words
            self.words = words if kind == "step" else "%s: %s %%" % (self.step or "Working", words)
            self.changed()
        return False

    def changed(self):
        if self.watch is not None:
            self.watch()

    def done(self, result):
        went_well, words = result
        if not went_well:
            self.end("Nothing was changed. %s" % ended(words) if words else "Nothing was changed.", "error" if words else None)
            return
        if words:
            words = "%s. The language itself is ready; try again when the internet is there." % words
        if self.choice is None:
            self.end(words or self.well, "warning" if words else None)
            return

        def written(clock):
            if clock and interface_settings() is not None:
                interface_settings().set_string("clock-format", clock)
            if self.choice.get("language"):
                tell_accounts(self.choice["language"])
            self.end(words or self.well, "warning" if words else None)
        kiteui.run_async(lambda: take(**self.choice), written, lambda error: self.end(
            "The language is ready, but the choice could not be saved: %s" % ended(str(error)), "error"))

    def end(self, words, kind):
        Job.running = None
        self.outcome = (words, kind)
        if self.watch is not None:
            self.watch()
        elif self.app is not None and (words or self.choice):
            note = Gio.Notification.new("Region and language")
            note.set_body(GLib.markup_escape_text(words or READY))
            note.set_icon(Gio.ThemedIcon.new("globe-symbolic"))
            self.app.send_notification("language", note)
        if self.app is not None:
            self.app.release()


class Page(BasePage):
    id = "region"
    title = "Region and language"
    icon = "globe-symbolic"
    keywords = ("language", "region", "locale", "country", "formats", "date format", "number format",
                "currency", "money", "decimal", "24 hour", "12 hour", "clock", "translation", "translate",
                "first day of the week")
    rows = (("language", "Language", "display language translation add a language letters fonts"),
            ("formats", "Regional format", "region country dates numbers money currency decimal measurement metric"),
            ("time-format", "Time format", "24 hour 12 hour am pm clock"),
            ("date-order", "Short date", "date order day month year clock taskbar format"),
            ("week-start", "First day of the week", "calendar monday sunday saturday"),
            ("login", "Login screen and new accounts", "system language whole computer"))

    def build(self):
        self.known = {}             # locale -> (its own words, English words)
        self.ready = set()          # the ones this computer can use now
        self.choice = {}
        self.lacks = []             # letters and translations to fetch
        self.busy = False           # a language is made ready, or looked at whether it can be
        self.settings = interface_settings()
        self.message = Gtk.Box()
        widgets.show(self.message, False)

        self.language_button = widgets.shrinkable(kiteui.pill_button("…", compact=True), 18)
        self.language_button.connect("clicked", self.on_language)
        self.formats_button = widgets.shrinkable(kiteui.pill_button("…", compact=True), 18)
        self.formats_button.connect("clicked", self.on_formats)
        card = kiteui.Card()
        card.add_row(self.row("language", "Brave, OnlyOffice and other apps use it where they are translated. "
                              "KiteOS itself is in English only.", self.language_button, icon="globe-symbolic"))
        self.formats_row = self.row("formats", "Dates, numbers and money", self.formats_button,
                                    icon="accessories-calculator-symbolic")
        card.add_row(self.formats_row)
        self.lacks_button = kiteui.pill_button("Get", compact=True)
        self.lacks_button.connect("clicked", self.on_lacks)
        self.lacks_row = kiteui.Row("Something is missing for this language", "", icon="dialog-warning-symbolic",
                                    control=self.lacks_button)
        card.add_row(self.lacks_row)
        self.spinner = Gtk.Spinner()
        self.spinner.set_size_request(20, 20)               # as the icons of the rows beside it
        self.stop_button = kiteui.pill_button("Cancel", compact=True)
        self.stop_button.connect("clicked", lambda *_: Job.running is not None and Job.running.cancel())
        self.work_row = kiteui.Row("Making the language ready", "", icon=self.spinner, control=self.stop_button)
        card.add_row(self.work_row)
        self.out_button = kiteui.pill_button("Sign out", compact=True)
        self.out_button.connect("clicked", self.on_sign_out)
        self.out_row = kiteui.Row("Sign out to use it", "Apps start with the new language and formats the next "
                                  "time you sign in.", icon="system-log-out-symbolic", control=self.out_button)
        card.add_row(self.out_row)
        for row in (self.lacks_row, self.work_row, self.out_row):
            widgets.show(row, False)
        self.language_section = widgets.section("Language and region", card, widgets.note(
            "To type in another language, add its keyboard layout on the Keyboard page."))

        today = datetime.date.today()
        self.time_drop = widgets.dropdown((("24h", "24-hour (13:00)"), ("12h", "12-hour (1:00 pm)")), None,
                                          self.on_time_format)
        self.date_drop = widgets.dropdown(
            [(order, "%s (%s)" % (locales.short_date(order, today.year, today.month, today.day), words))
             for order, words in (("dmy", "day first"), ("mdy", "month first"), ("ymd", "year first"))],
            None, self.on_date_order)
        self.week_drop = widgets.dropdown((("", "As the region has it"), ("monday", "Monday"), ("sunday", "Sunday"),
                                           ("saturday", "Saturday")), None, self.on_week_start)
        clock = kiteui.Card()
        clock.add_row(self.row("time-format", "On the taskbar and the lock screen", self.time_drop,
                               icon="preferences-system-time-symbolic"))
        clock.add_row(self.row("date-order", "Under the time on the taskbar", self.date_drop,
                               icon="office-calendar-symbolic"))
        clock.add_row(self.row("week-start", "In the taskbar's calendar", self.week_drop,
                               icon="view-list-symbolic"))
        self.clock_section = widgets.section("Clock and calendar", clock)

        self.login_value = kiteui.label("", "kite-muted", ellipsize=True)
        self.login_value.set_max_width_chars(26)
        self.login_button = kiteui.pill_button("Use mine", compact=True)
        self.login_button.connect("clicked", self.on_login)
        login = kiteui.Card()
        login.add_row(self.row("login", "New accounts start with it, and the login screen writes the date its "
                               "way. Changing it asks for an administrator's password.", widgets.buttons(self.login_value, self.login_button),
                               icon="computer-symbolic", title="Language of this computer"))
        self.login_section = widgets.section("Whole computer", login)
        return widgets.column(self.message, self.language_section, self.clock_section, self.login_section)

    # ------------------------------------------------------------ life cycle --
    def shown(self):
        self.busy = False
        if Job.running is not None:         # begun before: the page was left, or the window closed
            self.follow(Job.running)
        else:
            self.show_work(None)
        self.reread()

    def hidden(self):
        if Job.running is not None:
            Job.running.watch = None

    def reread(self):
        self.show_clock()
        self.later(self.gather, self.fill)

    def gather(self):
        choice = locales.read_choice()
        formats = choice.get("LC_TIME") or choice.get("LANG")
        ready = set(locales.installed())
        return {"known": self.known or locales.known(), "ready": ready, "choice": choice,
                "examples": locales.format_examples(formats) if formats in ready else None,
                "system": locales.system_language(), "order": locales.date_order(), "week": locales.week_start(),
                "pending": locales.pending()}

    def fill(self, info):
        self.known, self.ready, self.choice = info["known"], info["ready"], info["choice"]
        language, formats = self.choice.get("LANG", ""), self.choice.get("LC_TIME", "")
        widgets.button_words(self.language_button, self.words(language))
        widgets.button_words(self.formats_button, self.words(formats))
        examples = info["examples"]
        self.formats_row.set_subtitle("%s · %s · %s · weeks begin on %s" % (
            locales.apart(examples["date"]), examples["number"], locales.apart(examples["money"]),
            examples["week"].capitalize())
            if examples else "Dates, numbers and money")
        self.login_value.set_text(self.words(locales.normalise(info["system"]) or ""))
        self.date_drop.set_quietly(info["order"])
        self.week_drop.set_quietly(info["week"])
        widgets.show(self.out_row, info["pending"] and not self.busy)
        self.allow()
        if language and language in self.ready and not self.busy:
            self.later(lambda: locales.missing(language, formats), self.show_lacks, extra=True)
        else:
            self.show_lacks([])

    def allow(self):
        """The buttons rest while a language is made ready."""
        language = self.choice.get("LANG", "")
        for button in (self.language_button, self.formats_button):
            button.set_sensitive(bool(self.known) and not self.busy)
        self.login_button.set_sensitive(language in self.ready and not self.busy
                                        and language != locales.normalise(locales.system_language()))

    def show_lacks(self, items):
        self.lacks = items
        words = locales.missing_words(items) if items else ""
        if items:
            self.lacks_row.set_subtitle("%s can be fetched from the internet." % (words[0].upper() + words[1:]))
        widgets.show(self.lacks_row, bool(items) and not self.busy)

    def words(self, name):
        if not name:
            return "English (computer default)"      # C.UTF-8: untranslated, ISO-like formats
        own, _english = self.known.get(name) or (None, None)
        return own if own and self.can_draw(own) else self.english(name)

    def english(self, name):
        return self.known[name][1] if name in self.known else locales.fallback_words(name)

    def can_draw(self, text):
        """The fonts here have these letters (else a row of boxes)."""
        if text.isascii():
            return True
        layout = self.language_button.create_pango_layout(text)
        return layout.get_unknown_glyphs_count() == 0

    def say(self, text, kind=None):
        for child in self.message.get_children():
            self.message.remove(child)
        if text:
            self.message.pack_start(kiteui.banner(text, kind), True, True, 0)
        widgets.show(self.message, bool(text))

    # ----------------------------------------------------------------- choices --
    def choose(self, title, current):
        """One of all languages. What people look for is there in many ways: its
        own name, the English one, the code, what people call it."""
        items = []
        for name, (own, english) in self.known.items():
            language, code = english.split(" (")[0].lower(), name.split(".")[0].split("_")
            main = len(code) > 1 and code[0].upper() == code[1]         # German of Germany before that of Austria
            items.append(((name not in self.ready, language, not main, english.lower()),
                          (name, locales.label_for((own if self.can_draw(own) else english, english)),
                           "%s %s" % (own, locales.everyday(name)),
                           "Ready on this computer" if name in self.ready else "More languages")))
        return widgets.choose_from_list(self.window, title, [item for _place, item in sorted(items)], current,
                                        placeholder="Search for a language or country", width=520)

    def on_language(self, _button):
        picked = self.choose("Language", self.choice.get("LANG"))
        if not picked or picked == self.choice.get("LANG"):
            return
        # The formats stay what they were (Windows keeps the two apart as
        # well); where none were ever set they go with the language.
        formats = self.choice.get("LC_TIME")
        formats = formats if formats in self.ready else None
        self.with_ready(picked, formats or picked, "language",
                        {"language": picked, "formats": formats or picked, "region": None if formats else picked})

    def on_formats(self, _button):
        picked = self.choose("Regional format", self.choice.get("LC_TIME"))
        if picked and picked != self.choice.get("LC_TIME"):
            self.with_ready(picked, picked, "format", {"formats": picked, "region": picked})

    def refill(self):
        if self.on_screen:
            self.show_clock()
            self.later(self.gather, self.fill)

    def with_ready(self, name, formats, what, choice):
        """Write CHOICE (take()) once NAME can be used here: at once, or when the
        person has said yes and kite-language has made it ready."""
        self.say(None)
        if name in self.ready:
            def written(clock):
                if clock and self.settings is not None:
                    self.settings.set_string("clock-format", clock)
                if choice.get("language"):
                    tell_accounts(choice["language"])
                self.refill()

            def failed(error):
                kiteui.message(self.window, "The choice could not be saved", str(error), error=True)
            kiteui.run_async(lambda: take(**choice), written, failed)
            return

        def ask(items):
            self.show_work(None)
            text = "“%s” is not ready on this computer yet. KiteOS makes it ready first, which can take a minute " \
                   "and asks for an administrator's password." % self.words(name)
            if items:
                words = locales.missing_words(items)
                text += "\n\n%s%s come%s from the internet." % (
                    words[0].upper(), words[1:], "" if len(items) > 1 or items[0]["kind"] == "letters" else "s")
            if kiteui.confirm(self.window, "Add this %s?" % what, text, ok="Add"):
                self.begin("Making the language ready", locales.Work("add", name, formats), choice)
        self.show_work("Looking at what it needs", "This takes a moment")
        self.later(lambda: locales.missing(name, formats), ask)

    # ---- the work, whoever began it (Job) ----
    def begin(self, title, work, choice=None, well=""):
        self.say(None)
        job = Job(self.window.get_application() if self.window is not None else None, title, work, choice, well)
        self.follow(job)
        job.start()

    def follow(self, job):
        """Show how JOB goes, and in the end what came of it."""
        def changed():
            if job.outcome is None:
                self.show_work(job.title, job.words, can_stop=not job.stopping)
                return
            self.show_work(None)
            self.say(*job.outcome)
            self.refill()
        job.watch = changed
        changed()

    def show_work(self, title, words="", can_stop=False):
        """The row with the turning circle; None: gone, and the buttons work again."""
        self.busy = title is not None
        widgets.show(self.work_row, self.busy)
        if self.busy:
            self.work_row.title.set_text(title)
            self.work_row.set_subtitle(words)
            self.stop_button.set_sensitive(can_stop)
            self.spinner.start()
            widgets.show(self.lacks_row, False)
            widgets.show(self.out_row, False)
        else:
            self.spinner.stop()
        self.allow()

    def on_lacks(self, _button):
        language = self.choice.get("LANG")
        self.begin("Getting what is missing", locales.Work("add", language, self.choice.get("LC_TIME") or language))

    def on_sign_out(self, _button):
        if kiteui.confirm(self.window, "Sign out now?", "All your apps will be closed. Save your work first.",
                          ok="Sign out"):
            from kiteshell import quick
            quick.sign_out()

    # ------------------------------------------------------- clock, calendar --
    def show_clock(self):
        if self.settings is not None:
            self.time_drop.set_quietly("12h" if self.settings.get_string("clock-format") == "12h" else "24h")
        else:
            self.time_drop.set_sensitive(False)

    def on_time_format(self, value):
        if self.settings is not None:
            self.settings.set_string("clock-format", value)

    def on_date_order(self, order):
        self.save(lambda: locales.set_date_order(order))

    def on_week_start(self, day):
        self.save(lambda: locales.set_week_start(day))

    # --------------------------------------------------------- whole computer --
    def on_login(self, _button):
        language = self.choice.get("LANG")
        if language and language in self.ready:
            self.begin("Changing the language of this computer",
                       locales.Work("computer", language, self.choice.get("LC_TIME") or language, letters=False),
                       well="New accounts now start with %s, and the login screen writes the date its way."
                       % self.words(language))
