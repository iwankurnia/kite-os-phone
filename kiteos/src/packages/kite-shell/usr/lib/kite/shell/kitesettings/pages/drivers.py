"""Settings > Drivers: the firmware this computer's hardware asks for, and a
button that installs what is missing.

What kite-drivers --window showed, as rows. `kite-drivers` (kite-system) does
the survey and the installing; this page only calls it: with no arguments it
lists, `pkexec kite-drivers install` installs (it takes the KiteOS USB stick
if one is plugged in, otherwise Debian online). Nothing is read until the
page is shown, and then once; there is nothing to listen to.
"""
import os

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

import kiteui  # noqa: E402

from .. import sysinfo, util, widgets  # noqa: E402
from ..page import BasePage  # noqa: E402

KIND_ICONS = {"ok": "emblem-ok-symbolic", "missing": "dialog-warning-symbolic", "idle": "emblem-default-symbolic",
              "absent": "window-close-symbolic"}


def kite_drivers():
    return os.environ.get("KITE_DRIVERS", "/usr/sbin/kite-drivers")


def survey():
    """The parsed `kite-drivers` output, or None when it is not installed."""
    if not os.access(kite_drivers(), os.X_OK):
        return None
    rc, out = util.run([kite_drivers()], timeout=120)
    if not out and rc != 0:
        return {"rows": [], "missing": False, "notes": ["kite-drivers could not be run."], "no_list": False}
    return sysinfo.parse_drivers(out)


class Page(BasePage):
    id = "drivers"
    title = "Drivers"
    icon = "preferences-system-drivers-symbolic"   # not a drafting compass (A4-18)
    keywords = ("firmware", "wi-fi", "wifi", "bluetooth", "graphics", "sound", "hardware", "missing", "install",
                "usb stick", "microcode", "device")
    rows = (("status", "Firmware status", "missing needed installed"),
            ("install", "Install what is missing", "usb stick online"))

    def build(self):
        self.working = False
        self.head = kiteui.label("", "kite-mode-title", wrap=True)
        self.line = kiteui.label("", "kite-muted", wrap=True)
        self.button = kiteui.pill_button("Install what is missing", suggested=True)
        self.button.connect("clicked", self.on_install)
        self.refresh_button = kiteui.pill_button("Check again")
        self.refresh_button.connect("clicked", lambda *_: self.shown())
        self.spinner = widgets.spinner()
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        text.pack_start(self.head, False, False, 0)
        text.pack_start(self.line, False, False, 0)
        # the buttons go under the words, and under each other, when narrow
        actions = kiteui.Wrap()
        for widget in (self.spinner, self.refresh_button, self.button):
            actions.pack_start(widget)
        actions.set_valign(Gtk.Align.CENTER)
        top = kiteui.Reflow(text, actions)
        self.summary = self.anchor("status", kiteui.card_box(top, padding=16))
        self.card = kiteui.Card()
        self.card_section = widgets.section("Firmware", self.card)
        self.notes = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.how = widgets.note("New Wi-Fi card or adapter? Plug in the KiteOS USB stick (or go online) and "
                                "press “Install what is missing”. Your password is asked for.")
        self.empty = Gtk.Box()
        widgets.show(self.empty, False)
        self.anchor("install", self.button)
        return widgets.column(self.empty, self.summary, self.card_section, self.notes, self.how)

    def shown(self):
        if self.working:
            return
        self.head.set_text("Looking at this computer…")
        self.line.set_text("")
        self.spinner.start()
        self.refresh_button.set_sensitive(False)
        if not self.card.get_children():        # nothing known yet: no empty card, no dead button
            for part in (self.card_section, self.notes, self.how, self.button):
                widgets.show(part, False)
        self.later(survey, self.fill)

    # ----------------------------------------------------------------- showing --
    def fill(self, data, after=""):
        self.spinner.stop()
        self.refresh_button.set_sensitive(True)
        for child in self.empty.get_children():
            self.empty.remove(child)
        if data is None:
            self.empty.pack_start(kiteui.empty_state("cpu-symbolic",
                                                     "Drivers cannot be checked here",
                                                     "kite-drivers is not installed on this computer."),
                                  True, True, 0)
            widgets.show(self.empty)
            for part in (self.summary, self.card_section, self.notes, self.how):
                widgets.show(part, False)
            return
        widgets.show(self.empty, False)
        for part in (self.summary, self.card_section):
            widgets.show(part)
        # the install hint only beside the install button (A4-15)
        widgets.show(self.how, bool(data["missing"]) and not data["no_list"])
        if data["no_list"]:
            self.head.set_text("The firmware list is missing")
            self.line.set_text("Plug in the KiteOS USB stick and press “Check again”.")
        elif data["missing"]:
            self.head.set_text("Some firmware is missing")
            self.line.set_text("Parts marked Missing do not work fully until it is installed.")
        else:
            self.head.set_text("This computer has the firmware it needs")
            self.line.set_text(after)
        self.line.set_visible(bool(self.line.get_text()))
        widgets.show(self.button, bool(data["missing"]))
        self.button.set_sensitive(True)
        self.card.clear()
        for row in data["rows"]:
            tag = kiteui.label(row["state"], "kite-chip", "accent" if row["kind"] == "ok" else None)
            tag.set_valign(Gtk.Align.CENTER)
            self.card.add_row(kiteui.Row(row["name"], row["package"], icon=KIND_ICONS.get(row["kind"]), control=tag))
        widgets.show(self.card_section, bool(data["rows"]))
        for child in self.notes.get_children():
            self.notes.remove(child)
        # One sentence per state (A4-15, A1-26): kite-drivers' own lines are
        # for its terminal; the card already says what they say.
        notes = [] if data["no_list"] else data["notes"]
        for note in [n for n in notes if not n.startswith(("Missing:", "Nothing is missing"))
                     and "run this again" not in n.lower() and "no firmware list" not in n.lower()]:
            self.notes.pack_start(widgets.note(note), False, False, 0)
        self.notes.show_all()
        self.notes.set_visible(bool(self.notes.get_children()))

    # ----------------------------------------------------------------- changes --
    def on_install(self, _button):
        if self.working:
            return
        self.working = True
        self.button.set_sensitive(False)
        self.refresh_button.set_sensitive(False)
        self.head.set_text("Installing…")
        self.line.set_text("This can take a few minutes. Your password is asked for first.")
        self.line.set_visible(True)
        self.spinner.start()

        def work():
            rc, log = util.run(["pkexec", kite_drivers(), "install"], timeout=1800)
            return rc, log, survey()

        def done(result):
            self.working = False
            self.refresh_button.set_sensitive(True)
            rc, log, data = result
            if data is not None and not data["missing"] and rc == 0:
                self.fill(data, "Installed. Restart, or unplug the device and plug it in again.")
            else:
                self.fill(data)
                if rc != 0:
                    tail = [ln for ln in log.strip().splitlines() if ln.strip()][-3:]
                    self.line.set_text("Installing did not finish. %s" % " ".join(tail))
                    self.line.set_visible(True)

        def failed(error):
            self.working = False
            self.refresh_button.set_sensitive(True)
            self.button.set_sensitive(True)
            self.spinner.stop()
            self.head.set_text("Installing did not start")
            self.line.set_text(str(error))

        kiteui.run_async(work, done, failed)
