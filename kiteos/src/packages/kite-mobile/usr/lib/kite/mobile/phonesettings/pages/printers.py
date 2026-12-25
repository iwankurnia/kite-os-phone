"""Settings > Printers on a phone: those that say on the Wi-Fi that they are there. CUPS keeps no list of them (without
cups-browsed, a program that would run all day): it is asked to look around, which takes five seconds. A phone has no
set-up program for others, and says so."""
import json
import os

import kitemobile as km
import kiteui
from gi.repository import GLib

from .. import desktop, host

desk = desktop.module("pages.printers")
printers = desktop.module("printers")
util = desktop.module("util")
FIREWALL = os.path.join(os.environ.get("KITE_FIREWALL_RUN", "/run/kite/firewall"), "state.json")


def parse_around(text):
    """The names in `lpstat -l -e`: "NAME network|permanent|temporary URI URI", also of printers no queue was made for."""
    return [words[0] for words in (line.split() for line in (text or "").splitlines())
            if len(words) > 1 and words[1] in ("network", "permanent", "temporary")]


def read():
    """(printers, default, running): those with a queue as lpstat -p tells them, then the others around."""
    known, default, running = printers.read()
    around = util.run(["lpstat", "-l", "-e"], timeout=25, env=dict(os.environ, LC_ALL="C"))
    have = {p["name"] for p in known}
    known += [{"name": name, "state": "idle", "words": "Ready", "description": "", "location": ""}
              for name in parse_around(around[1]) if name not in have]
    default = default or own_default()
    return known, default, running or around[0] == 0


def own_default(path=None):
    """What was chosen here before (lpoptions -d); lpstat names it only when it has a queue."""
    for line in util.read_text(path or os.path.expanduser("~/.cups/lpoptions")).splitlines():
        if line.startswith("Default "):
            return line.split()[1]
    return ""


def shut_out():
    """The name of the network in use on which the firewall lets nothing find the phone, so that no printer's answer comes
    in either; None when there is none."""
    try:
        with open(FIREWALL, encoding="utf-8") as f:
            state = json.load(f)
        if state.get("enabled"):
            return next((i.get("name") or i.get("device") for i in state.get("interfaces") or []
                         if i.get("kind") in ("wifi", "ethernet") and i.get("profile") == "public"), None)
    except (OSError, ValueError, AttributeError):
        pass
    return None


class Page(desk.Page):
    rows = (("printers", "Printers", "default ready paused wi-fi network"),)

    def build(self):
        self.laptop = super().build()       # what is not taken out of it lives on in it
        self.public = km.Card(km.Row("", "", icon="security-high-symbolic", on_activate=self.open_firewall, lines=5))
        self.public_row = self.public.get_children()[0]
        host.show(self.public, False)
        return host.body(self.public, self.list, self.status,
                         host.note("Printers on the same Wi-Fi that print without a driver (nearly all since 2015) appear "
                                   "here by themselves. Others cannot be added on the phone."))

    def actions(self):
        return (km.IconButton("view-refresh-symbolic", "Look again", self.look),) if printers.available() else ()

    def shown(self):
        if not printers.available():
            self.host.set_state("empty", "Printing is not installed", "KiteOS prints with CUPS, which is not on this phone.",
                                icon="printer-symbolic")
            return
        self.look()

    def look(self):
        self.list.clear()
        self.list.add_row(km.Row("Looking for printers…", icon="printer-symbolic"))
        self.list.show_all()
        network = shut_out()
        host.show(self.public, network is not None)
        if network is not None:
            self.public_row.title.set_text("“%s” is public" % network)
            self.public_row.set_subtitle("On a public network the firewall keeps the phone and its printers from finding each other. If the "
                                         "network is yours, make it private in Firewall")
        self.later(read, self.fill)

    def open_firewall(self):
        try:
            GLib.spawn_async(["kite-firewall", "networks"], flags=GLib.SpawnFlags.SEARCH_PATH)
        except GLib.Error as e:
            self.window.snack("Firewall did not start: %s" % e.message)

    def make_default(self, name):
        def done(fine):
            if not fine and self.on_screen:
                self.window.snack("Not chosen: the printer did not answer")
            elif self.on_screen:
                self.look()
        kiteui.run_async(lambda: printers.set_default(name), done)

    def fill(self, found):
        known, default, running = found
        self.list.clear()
        if not running:
            self.list.add_row(km.Row("The printing service does not answer", "Restarting the phone starts it again",
                                     icon="printer-symbolic"))
        elif not known:
            self.list.add_row(km.Row("No printers found", "Switch the printer on and connect it to the same Wi-Fi",
                                     icon="printer-symbolic"))
        for printer in known:
            first = printer["name"] == default
            title = printer["description"] or printer["name"].replace("_", " ")
            words = ", ".join(w for w in (printer["words"], printer["location"]) if w)
            tick = host.tick() if first else None
            row = km.Row(title, words + (", printed to first" if first else ". Tap to print to it first"), icon="printer-symbolic",
                         control=tick, on_activate=None if first else lambda n=printer["name"]: self.make_default(n), chevron=False)
            self.list.add_row(row)
        self.list.show_all()
