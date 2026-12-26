"""Settings > Your account on a phone: name, picture, PIN. One person uses a phone:
other accounts, their kinds and the login screen's picture are the laptop's."""
import kitemobile as km
import kiteui
from .. import desktop, host
from .security import change_secret

desk = desktop.module("pages.users")


class Page(desk.Page):
    title = "Your account"
    rows = (("picture", "Your picture", "avatar photo face"), ("password", "PIN or password", "change code secret"))

    def build(self):
        self.laptop = super().build()       # what is not taken out of it lives on in it
        head = host.Head(host.out(self.avatar), self.name, "Your picture shows in Start and in Settings")
        host.out(self.avatars)
        self.avatars.set_min_children_per_line(4)
        self.avatars.set_max_children_per_line(4)
        pick = kiteui.card_box(self.avatars, padding=km.SMALL)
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

    def fill(self, info):
        super().fill(info)
        for number, child in enumerate(self.avatars.get_children(), 1):
            km.set_name(child, "Picture %d" % number)

    def load_people(self):
        """Nobody else has an account here."""

    def show_face(self, pixbuf, path):
        super().show_face(pixbuf, path)
        host.show(self.away, pixbuf is not None)
