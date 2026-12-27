"""Settings > Region and language on a phone: the laptop's page without the language of the whole
computer, which a phone with one person does not have, and without the short date, which stands on
the laptop's taskbar and nowhere here (the region sets it). A language is used from the next start
on: nobody signs out here."""
import subprocess

import kitemobile as km
import kiteui

from .. import desktop, host

desk = desktop.module("pages.region")
desk.READY = "The new language is ready. Restart the phone to use it."


class Page(desk.Page):
    rows = tuple(r for r in desk.Page.rows if r[0] not in ("login", "date-order"))

    def build(self):
        column = super().build()
        self.out_row.title.set_text("Restart to use it")
        self.out_row.set_subtitle("Apps start with the new language and formats from the phone's next start on.")
        host.out(self.anchors["date-order"])
        return column

    def on_sign_out(self, _button):
        if km.confirm(self.window, "Restart the phone now?", "All your apps are closed. Save your work first.", ok="Restart"):
            kiteui.run_async(lambda: subprocess.run(["systemctl", "reboot"], check=False), lambda _r: None, lambda _e: None)

    def fill(self, *args):
        super().fill(*args)
        host.show(self.login_section, False)
