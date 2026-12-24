"""Settings > Region and language on a phone: the laptop's page without the login
screen's own language, which a phone with one person does not have."""
from .. import desktop, host

desk = desktop.module("pages.region")


class Page(desk.Page):
    rows = tuple(r for r in desk.Page.rows if r[0] != "login")

    def build(self):
        column = super().build()
        self.empty.set_text("Only the languages on this phone are listed.")
        return column

    def fill(self, *args):
        super().fill(*args)
        host.show(self.login_section, False)
