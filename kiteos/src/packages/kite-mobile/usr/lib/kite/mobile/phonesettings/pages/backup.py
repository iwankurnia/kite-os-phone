"""Settings > Backup on a phone: the laptop's page; the place is a memory card or a
USB drive, and the button is as wide as the card it is in. Under it the way over from an old phone, which is in Contacts."""
import kitemobile as km
import kiteui
from gi.repository import Gtk

from .. import desktop, host
from ..words import phone_words


desk = desktop.page("backup")


class Page(desk):
    rows = tuple(getattr(desk, "rows", ())) + (("old-phone", "Move from an Android phone", "import transfer switch sms texts calls contacts old phone"),)

    def build(self):
        column = super().build()
        card = self.bar.get_parent()
        for button in (self.now_button, self.stop_button):
            host.out(button)
            button.set_halign(Gtk.Align.FILL)
            card.pack_start(kiteui.add_class(button, "km-big"), False, False, 0)
        way = self.anchor("old-phone", km.Row("Move from an Android phone", "Contacts, texts, calls and photos, step by step", icon="phone-symbolic",
                                              on_activate=open_old_phone))
        return host.body(column, km.Section("Another phone"), km.Card(way))

    def show_notes(self, notes):
        super().show_notes([type(n)(phone_words(n.words).replace("external disk", "memory card"), n.lost, n.names) for n in notes])

    def all_names(self, names):
        """In a sheet: no list that scrolls inside a page, and a button for a thumb."""
        button = km.TextButton("Show all %d" % len(names), lambda: km.message(self.window, "Not all is in the backup", "\n".join(names)), "main")
        button.set_halign(Gtk.Align.START)
        return button


def open_old_phone():
    from kitecalls import ui
    ui.start(["kite-contacts", "--old-phone"])
