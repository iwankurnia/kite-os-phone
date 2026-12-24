"""Settings > Printers: the printers this computer knows (CUPS), which one is
used first, and adding one.

CUPS finds printers on the network that speak IPP Everywhere by itself and
lists them here; anything else (a USB printer that needs a driver, a
printer by its address) is added in system-config-printer, which "Add a
printer" opens, as Windows' "Add device" opens its own wizard. The list is
read when the page is shown and after the printer window closes; nothing is
polled.
"""
import subprocess

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402

from .. import printers, widgets  # noqa: E402
from ..page import BasePage  # noqa: E402


class Page(BasePage):
    id = "printers"
    title = "Printers"
    icon = "printer-symbolic"
    keywords = ("printer", "print", "scanner", "cups", "default printer", "queue", "paper")
    rows = (("printers", "Printers", "default ready paused"),
            ("add", "Add a printer", "new printer usb network ip"))

    def available(self):
        return printers.available()

    def build(self):
        self.window_proc = None
        self.list = kiteui.Card()
        self.list_section = self.anchor("printers", widgets.section("Printers", self.list))
        add = kiteui.pill_button("Add…", compact=True)
        add.connect("clicked", lambda *_: self.open_manager())
        add_card = kiteui.Card()
        self.add_row = add_card.add_row(self.row("add", "A printer on the network is usually found by itself",
                                                 add, icon="list-add-symbolic"))
        add.set_sensitive(printers.manager() is not None)
        if printers.manager() is None:
            self.add_row.set_subtitle("The printer set-up program (system-config-printer) is not installed.")
        self.status = widgets.note("")
        self.status.set_no_show_all(True)
        return widgets.column(self.list_section, self.status, widgets.section("Add", add_card))

    def shown(self):
        self.later(printers.read, self.fill)

    def fill(self, found):
        found_printers, default, running = found
        self.list.clear()
        if not running:
            self.list.add_row(kiteui.Row("The printing service is not running",
                                         "CUPS has to run to print; it starts by itself when the computer "
                                         "starts.", icon="printer-symbolic"))
        elif not found_printers:
            self.list.add_row(kiteui.Row("No printers yet",
                                         "Switch the printer on and connect it to the same network, or plug "
                                         "it in; then use Add.", icon="printer-symbolic"))
        for printer in found_printers:
            is_default = printer["name"] == default
            controls = Gtk.Box(spacing=8)
            if is_default:
                controls.pack_start(kiteui.label("Default", "kite-tag", "accent"), False, False, 0)
            else:
                make = kiteui.pill_button("Make default", compact=True)
                make.connect("clicked", lambda _b, n=printer["name"]: self.make_default(n))
                controls.pack_start(make, False, False, 0)
            if printers.manager():
                more = kiteui.round_button("emblem-system-symbolic", "Printer settings and queue", compact=True)
                more.connect("clicked", lambda *_: self.open_manager())
                controls.pack_start(more, False, False, 0)
            title = printer["description"] or printer["name"].replace("_", " ")
            words = printer["words"] + (" · %s" % printer["location"] if printer["location"] else "")
            row = kiteui.Row(title, words, icon="printer-symbolic", control=controls)
            self.list.add_row(row)
        self.list.show_all()

    def make_default(self, name):
        kiteui.run_async(lambda: printers.set_default(name), lambda _ok: self.shown())

    def say(self, text):
        self.status.set_text(text)
        self.status.set_visible(bool(text))

    def open_manager(self):
        program = printers.manager()
        if program is None:
            return
        try:
            proc = subprocess.Popen([program], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError as e:
            self.say("The printer set-up program could not be started: %s" % e)
            return
        # read the list again once that window is closed (one child watch, no timer)
        GLib.child_watch_add(GLib.PRIORITY_DEFAULT, proc.pid, lambda *_: self.on_screen and self.shown())
