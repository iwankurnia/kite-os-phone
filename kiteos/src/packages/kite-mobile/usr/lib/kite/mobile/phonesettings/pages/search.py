"""Settings > Search on a phone: the laptop's page; adding a folder is a row, not a button."""
import kitemobile as km

from .. import desktop, host


class Page(desktop.page("search")):
    def build(self):
        column = super().build()
        section = self.anchors["excluded"]
        for button in [w for w in section.get_children() if type(w).__name__ in ("Button", "PillButton")]:
            host.out(button)
        section.pack_start(km.Card(km.Row("Add a folder", icon="list-add-symbolic", on_activate=self.on_add)))
        return column
