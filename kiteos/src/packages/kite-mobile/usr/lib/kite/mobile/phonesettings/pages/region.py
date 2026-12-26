"""Settings > Region and language on a phone: the laptop's page without the login
screen's own language, which a phone with one person does not have, and without the short
date, which stands on the laptop's taskbar and nowhere here (the region sets it for the
week's first day in the notifications' calendar)."""
from .. import desktop, host

desk = desktop.module("pages.region")


class Page(desk.Page):
    rows = tuple(r for r in desk.Page.rows if r[0] not in ("login", "date-order"))

    def build(self):
        column = super().build()
        self.empty.set_text("Only the languages on this phone are listed.")
        host.out(self.anchors["date-order"])
        return column

    def signed_in_note(self):
        super().signed_in_note()
        self.sign_in_note.set_text("Restart the phone to see the change everywhere.")   # nobody signs out here

    def fill(self, *args):
        super().fill(*args)
        host.show(self.login_section, False)
