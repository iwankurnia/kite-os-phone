"""Settings > Region and language: your language, the formats of dates,
numbers and money, the taskbar clock's format, and the language of the
login screen.

Your language and formats are written to ~/.config/kite/locale.conf and
take effect the next time you sign in (locales.py says who reads what).
The clock's 12 or 24 hours (GSettings clock-format) and the order of its
short date (kite-shell-config kite-shell date_order) change the taskbar at
once. The login screen's language is the computer's (/etc/default/locale),
set through systemd-localed with an administrator's password.

Only the languages installed on this computer are offered (`locale -a`).
Nothing here runs while the page is hidden.
"""
import datetime

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402

from .. import locales, util, widgets  # noqa: E402
from ..page import BasePage  # noqa: E402

SCHEMA = "org.gnome.desktop.interface"
LOCALED = "org.freedesktop.locale1"


def interface_settings():
    source = Gio.SettingsSchemaSource.get_default()
    if source is None or source.lookup(SCHEMA, True) is None:
        return None
    return Gio.Settings.new(SCHEMA)


class Page(BasePage):
    id = "region"
    title = "Region and language"
    icon = "globe-symbolic"
    keywords = ("language", "region", "locale", "country", "formats", "date format", "number format",
                "currency", "money", "decimal", "24 hour", "12 hour", "clock", "translation")
    rows = (("language", "Language", "display language translation"),
            ("formats", "Regional format", "dates numbers money currency decimal measurement metric"),
            ("time-format", "Time format", "24 hour 12 hour am pm clock"),
            ("date-order", "Short date", "date order day month year clock taskbar"),
            ("login", "Login screen and new accounts", "system language whole computer"))

    def build(self):
        self.names = {}             # locale -> words
        self.choice = {}
        self.settings = interface_settings()
        self.message = Gtk.Box()
        widgets.show(self.message, False)

        self.language_button = widgets.shrinkable(kiteui.pill_button("…", compact=True))
        self.language_button.connect("clicked", self.on_language)
        self.formats_button = widgets.shrinkable(kiteui.pill_button("…", compact=True))
        self.formats_button.connect("clicked", self.on_formats)
        card = kiteui.Card()
        card.add_row(self.row("language", "Apps and the desktop use it where they are translated",
                              self.language_button, icon="globe-symbolic"))
        self.formats_row = self.row("formats", "Dates, numbers and money", self.formats_button,
                                    icon="accessories-calculator-symbolic")
        card.add_row(self.formats_row)
        self.sign_in_note = widgets.note("")
        self.sign_in_note.set_no_show_all(True)
        self.language_section = widgets.section("Language and region", card, self.sign_in_note)

        today = datetime.date.today()
        self.time_drop = widgets.dropdown((("24h", "24-hour (13:00)"), ("12h", "12-hour (1:00 pm)")), None,
                                          self.on_time_format)
        self.date_drop = widgets.dropdown(
            [(order, "%s (%s)" % (locales.short_date(order, today.year, today.month, today.day), words))
             for order, words in (("dmy", "day first"), ("mdy", "month first"), ("ymd", "year first"))],
            None, self.on_date_order)
        clock = kiteui.Card()
        clock.add_row(self.row("time-format", "On the taskbar and the lock screen", self.time_drop,
                               icon="preferences-system-time-symbolic"))
        clock.add_row(self.row("date-order", "Under the time on the taskbar", self.date_drop,
                               icon="office-calendar-symbolic"))
        self.clock_section = widgets.section("Clock", clock)

        self.login_value = kiteui.label("", "kite-muted", ellipsize=True)
        self.login_value.set_max_width_chars(26)
        self.login_button = kiteui.pill_button("Use mine", compact=True)
        self.login_button.connect("clicked", self.on_login)
        login = kiteui.Card()
        login.add_row(self.row("login", "The login screen and new accounts use it. Changing it asks for an "
                               "administrator's password.", widgets.buttons(self.login_value, self.login_button),
                               icon="computer-symbolic", title="Language of this computer"))
        self.login_section = widgets.section("Whole computer", login)

        self.empty = widgets.note("Only the languages installed on this computer are listed. More can be added "
                                  "with “sudo dpkg-reconfigure locales”.")
        return widgets.column(self.message, self.language_section, self.clock_section, self.login_section,
                              self.empty)

    # ------------------------------------------------------------ life cycle --
    def shown(self):
        self.reread()

    def reread(self):
        self.show_clock()
        self.later(self.gather, self.fill)

    def gather(self):
        names = locales.installed()
        described = locales.describe(names)
        choice = locales.read_choice()
        formats = choice.get("LC_TIME") or choice.get("LANG")
        examples = locales.format_examples(formats) if formats else None
        return {"described": described, "choice": choice, "examples": examples,
                "system": locales.system_language(), "order": locales.date_order()}

    def fill(self, info):
        self.names = dict(info["described"])
        self.choice = info["choice"]
        language, formats = self.choice.get("LANG", ""), self.choice.get("LC_TIME", "")
        widgets.button_words(self.language_button, self.words(language))
        widgets.button_words(self.formats_button, self.words(formats))
        examples = info["examples"]
        if examples:
            self.formats_row.set_subtitle("%s · %s · %s" % (examples["date"], examples["number"], examples["money"]))
        has = bool(self.names)
        self.language_button.set_sensitive(has)
        self.formats_button.set_sensitive(has)
        self.login_value.set_text(self.words(locales.normalise(info["system"]) or ""))
        self.login_button.set_sensitive(bool(language) and language != info["system"])
        self.date_drop.set_quietly(info["order"])

    def words(self, name):
        if not name:
            return "English (computer default)"      # C.UTF-8: untranslated, ISO-like formats
        return self.names.get(name) or locales.fallback_words(name)

    def say(self, text, kind=None):
        for child in self.message.get_children():
            self.message.remove(child)
        if text:
            self.message.pack_start(kiteui.banner(text, kind), True, True, 0)
        widgets.show(self.message, bool(text))

    # ----------------------------------------------------------------- choices --
    def choose(self, title, current):
        items = sorted(self.names.items(), key=lambda item: item[1].lower())
        return widgets.choose_from_list(self.window, title, [(n, "%s  ·  %s" % (w, n)) for n, w in items],
                                        current, placeholder="Search for a language or country")

    def write(self, **choice):
        try:
            locales.write_choice(**choice)
        except OSError as e:
            kiteui.message(self.window, "The choice could not be saved", str(e), error=True)
            return False
        self.signed_in_note()
        return True

    def on_language(self, _button):
        picked = self.choose("Language", self.choice.get("LANG"))
        if picked and picked != self.choice.get("LANG") and self.write(language=picked):
            self.later(self.gather, self.fill)

    def on_formats(self, _button):
        picked = self.choose("Regional format", self.choice.get("LC_TIME"))
        if not picked or picked == self.choice.get("LC_TIME") or not self.write(formats=picked):
            return

        def suggest(examples):
            # the taskbar's short date follows the region's own order, as Windows does
            if examples and examples.get("order") in locales.DATE_ORDERS:
                self.on_date_order(examples["order"])
                self.date_drop.set_quietly(examples["order"])
            self.later(self.gather, self.fill)
        self.later(lambda: locales.format_examples(picked), suggest)

    def signed_in_note(self):
        self.sign_in_note.set_text("Sign out and in again to see the change everywhere.")
        self.sign_in_note.set_visible(True)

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

    def on_login(self, _button):
        language = self.choice.get("LANG")
        if not language:
            return
        formats = self.choice.get("LC_TIME") or language

        def done(bus, result):
            try:
                bus.call_finish(result)
                if self.on_screen:
                    self.say("The login screen and new accounts now use %s." % self.words(language))
            except GLib.Error as e:
                if self.on_screen:
                    reason = util.bus_error(e)
                    if "ServiceUnknown" in e.message or "not provided" in reason:
                        reason = "the language service (systemd-localed) is not available"
                    self.say("The computer's language was not changed: %s." % reason, "error")
            self.later(self.gather, self.fill)

        try:
            bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        except GLib.Error as e:
            self.say("The computer's language was not changed: %s." % util.bus_error(e), "error")
            return
        bus.call(LOCALED, "/org/freedesktop/locale1", LOCALED, "SetLocale",
                 GLib.Variant("(asb)", (locales.localed_args(language, formats), True)), None,
                 Gio.DBusCallFlags.ALLOW_INTERACTIVE_AUTHORIZATION, 120000, None, done)
