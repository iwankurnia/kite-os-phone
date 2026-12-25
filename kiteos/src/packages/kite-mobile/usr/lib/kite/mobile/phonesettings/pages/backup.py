"""Settings > Backup on a phone: the laptop's page; the place is a memory card or a
USB drive, and the button is as wide as the card it is in."""
import kiteui
from gi.repository import Gtk

from .. import desktop, host


class Page(desktop.page("backup")):
    def build(self):
        column = super().build()
        card = self.bar.get_parent()
        for button in (self.now_button, self.stop_button):
            host.out(button)
            button.set_halign(Gtk.Align.FILL)
            card.pack_start(kiteui.add_class(button, "km-big"), False, False, 0)
        return column
