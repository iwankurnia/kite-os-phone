"""Settings > Your account on a phone: name, picture, PIN. One person uses a phone:
other accounts, their kinds and the login screen's picture are the laptop's."""
import kitemobile as km
import kiteui
from gi.repository import Gtk

from .. import desktop, host
from .security import change_secret

desk = desktop.module("pages.users")


class Page(desk.Page):
    title = "Your account"
    rows = (("picture", "Your picture", "avatar photo face"), ("password", "PIN or password", "change code secret"))

    def build(self):
        super().build()
        head = Gtk.Box(spacing=16)
        kiteui.add_class(head, "km-app-head")
        self.avatar.get_parent().remove(self.avatar)
        head.pack_start(self.avatar, False, False, 0)
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        words.set_valign(Gtk.Align.CENTER)
        words.pack_start(km.Label(self.name, "km-app-name", lines=2), False, False, 0)
        words.pack_start(km.Label("Your picture shows on the lock screen", "km-row-second", lines=2), False, False, 0)
        head.pack_start(words, True, True, 0)
        self.avatars.get_parent().remove(self.avatars)
        self.avatars.set_min_children_per_line(4)
        self.avatars.set_max_children_per_line(4)
        pick = kiteui.card_box(self.avatars, padding=8)
        own = km.Row("Choose a picture", "From your photos", icon="folder-pictures-symbolic",
                     on_activate=lambda: self.on_choose_picture(None))
        self.away = km.Row("Remove the picture", icon="user-trash-symbolic", chevron=False,
                           on_activate=lambda: self.on_remove_picture(None))
        code = km.Row("Change PIN or password", "Unlocks the phone and approves changes", icon="dialog-password-symbolic",
                      on_activate=lambda: change_secret(self.window))
        self.anchor("picture", pick)
        self.anchor("password", code)
        return host.body(head, km.Section("Your picture"), pick, km.Card(own, self.away), self.status, km.Section("Security"),
                         km.Card(code))

    def load_people(self):
        """Nobody else has an account here."""

    def show_face(self, pixbuf, path):
        super().show_face(pixbuf, path)
        host.show(self.away, pixbuf is not None)
