"""Settings > Keyboard on a phone: the keyboard on the screen first; what is only for a connected
one after it: its layouts (the one on the screen has letters of its own, kitemobile/keymodel.py)
and its repeat. Window keys and shortcuts are the laptop's.
Not here, because nothing on a phone would follow them: the sound of keys (the phone's
keyboard has none) and the clipboard's history (its card belongs to the laptop's shell)."""
import kitemobile as km

from .. import desktop, host

desk = desktop.module("pages.keyboard")


class Page(desk.Page):
    rows = tuple((r[0], "Layouts of a connected keyboard", r[2]) if r[0] == "layout" else r for r in desk.Page.rows
                 if r[0] not in ("window-keys", "own-shortcuts", "shortcuts", "osk-split", "osk-sound", "clipboard"))

    def build(self):
        self.laptop = super().build()       # what is not taken out of it lives on in it

        out = host.out
        screen = self.anchors["osk-auto"].get_parent()
        for key in ("osk-split", "osk-sound"):
            screen.remove(self.anchors[key])
        self.anchors["osk-auto"].title.set_text("Open it by itself")
        self.anchors["osk-auto"].set_subtitle("When you tap a text field. With a connected keyboard it stays closed")
        add = km.Row("Add a layout", icon="list-add-symbolic", on_activate=lambda: self.on_add_layout(None))
        self.anchors["switch-key"].set_subtitle("The keys that go from one layout to the next")
        repeat = self.anchors["repeat"].get_parent()
        test = out(self.test)
        test.set_placeholder_text("Try it here")
        km.set_name(test, "Try the keyboard here")
        host.show(self.layout_card, False)          # empty until the layouts are read: a line and nothing else
        return host.body(km.Section("On the screen"), out(screen), km.Section("Languages and layouts"), out(self.layout_card),
                         km.Card(add), host.note("The keyboard on the screen has the Latin letters in the order of the first one: QWERTY, "
                                                 "QWERTZ or AZERTY. Hold a letter for its accents."), test,
                         host.fold("Connected keyboard", "How keys repeat, and the key that changes the layout",
                                   out(repeat), out(self.switch_card)))

    def fill(self, info):
        super().fill(info)
        host.show(self.layout_card)
