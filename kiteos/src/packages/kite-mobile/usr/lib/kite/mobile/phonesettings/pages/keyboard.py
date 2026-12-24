"""Settings > Keyboard on a phone: the keyboard on the screen first, its layouts and
sounds, the clipboard; a connected keyboard's repeat after them. Window keys and
shortcuts are the laptop's."""
import kitemobile as km

from .. import desktop, host

desk = desktop.module("pages.keyboard")


class Page(desk.Page):
    rows = tuple(r for r in desk.Page.rows if r[0] not in ("window-keys", "own-shortcuts", "shortcuts", "osk-split"))

    def build(self):
        super().build()

        def out(widget):
            widget.get_parent().remove(widget)
            return widget
        screen = self.anchors["osk-auto"].get_parent()
        screen.remove(self.anchors["osk-split"])
        self.anchors["osk-auto"].title.set_text("Open it by itself")
        self.anchors["osk-auto"].set_subtitle("When you tap a text field. With a connected keyboard it stays closed")
        self.anchors["osk-sound"].set_subtitle("A soft tap at each key")
        clip = self.anchors["clipboard"].get_parent()
        self.anchors["clipboard"].set_subtitle("Keeps the last 25 things you copy, in memory only, never passwords")
        add = km.Row("Add a language or layout", icon="list-add-symbolic", on_activate=lambda: self.on_add_layout(None))
        self.anchors["switch-key"].set_subtitle("The keys that go from one layout to the next")
        repeat = self.anchors["repeat"].get_parent()
        test = out(self.test)
        test.set_placeholder_text("Try it here")
        km.set_name(test, "Try the keyboard here")
        return host.body(km.Section("On the screen"), out(screen), km.Section("Languages and layouts"), out(self.layout_card),
                         km.Card(add), test, km.Section("Clipboard"), out(clip),
                         host.fold("Connected keyboard", "How keys repeat, and the key that changes the layout",
                                   out(repeat), out(self.switch_card)))
