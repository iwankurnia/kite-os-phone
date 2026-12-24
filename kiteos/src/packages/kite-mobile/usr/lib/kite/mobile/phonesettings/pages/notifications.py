"""Settings > Notifications on a phone: do not disturb and a switch for each app;
the laptop's page as it is."""
from .. import desktop, host

desk = desktop.module("pages.notifications")


class Page(desk.Page):
    def build(self):
        column = super().build()
        children = column.get_children()
        column.remove(children[-1])
        column.pack_start(host.note("An app that is off shows nothing: no banner, no sound, no badge, and nothing in the "
                                    "list of notifications."), False, False, 0)
        return column
