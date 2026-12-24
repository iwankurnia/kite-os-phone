"""Settings > Printers on a phone: the printers CUPS found by itself. A phone has
no set-up program for others, and says so."""
import kitemobile as km
import kiteui

from .. import desktop, host

desk = desktop.module("pages.printers")
printers = desktop.module("printers")


class Page(desk.Page):
    def build(self):
        super().build()
        return host.body(self.list, self.status,
                         host.note("Printers on the same Wi-Fi that print without a driver (nearly all since 2015) appear "
                                   "here by themselves. Others cannot be added on the phone."))

    def shown(self):
        if not printers.available():
            self.host.set_state("empty", "Printing is not installed", "KiteOS prints with CUPS, which is not on this phone.",
                                icon="printer-symbolic")
            return
        super().shown()

    def fill(self, found):
        known, default, running = found
        self.list.clear()
        if not running:
            self.list.add_row(km.Row("The printing service is not running", "It starts when something is printed",
                                     icon="printer-symbolic"))
        elif not known:
            self.list.add_row(km.Row("No printers found", "Switch the printer on and connect it to the same Wi-Fi",
                                     icon="printer-symbolic"))
        for printer in known:
            first = printer["name"] == default
            title = printer["description"] or printer["name"].replace("_", " ")
            words = ", ".join(w for w in (printer["words"], printer["location"]) if w)
            tick = kiteui.add_class(kiteui.icon_image("object-select-symbolic", 20), "km-tick") if first else None
            row = km.Row(title, words + (", printed to first" if first else ""), icon="printer-symbolic", control=tick,
                         on_activate=None if first else lambda n=printer["name"]: self.make_default(n), chevron=False)
            self.list.add_row(row)
        self.list.show_all()
