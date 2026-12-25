"""Settings > Accessibility on a phone: text, contrast, motion, the screen reader;
sticky and slow keys for a connected keyboard."""
import kitemobile as km

from .. import desktop, host

desk = desktop.module("pages.accessibility")


class Page(desk.Page):
    rows = tuple(r for r in desk.Page.rows if r[0] not in ("a11y-pointer", "magnifier", "keys-missing"))

    def build(self):
        self.laptop = super().build()       # what is not taken out of it lives on in it
        vision = self.anchors["contrast"].get_parent()
        vision.remove(self.anchors["a11y-pointer"])
        self.anchors["a11y-text"].destroy()         # this one takes its place and its name
        text = km.Row("Text size", "Larger words in every app", icon="kite-text-size-symbolic",
                      on_activate=lambda: self.window.show_page("display", "text"))
        self.anchor("a11y-text", text)
        host.out(vision)
        reader = self.anchors["screen-reader"].get_parent()
        host.out(reader)
        self.reader_install.set_label("Install, 80 MB")
        keys = host.out(self.keys_section)
        keys.get_children()[0].set_text("With a connected keyboard")
        return host.body(km.Card(text), vision, km.Section("Screen reader"), reader,
                         host.note("While the screen reader runs, apps in the background are not paused: it asks them all."),
                         keys)

    def fill_keys(self, state):
        super().fill_keys(state)
        host.show(self.keys_missing, False)
