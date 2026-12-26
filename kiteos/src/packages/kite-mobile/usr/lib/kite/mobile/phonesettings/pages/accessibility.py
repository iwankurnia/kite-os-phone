"""Settings > Accessibility on a phone: text, contrast, motion; for a connected
keyboard the screen reader, sticky and slow keys."""
import kitemobile as km
import kiteui

from .. import desktop, host

desk = desktop.module("pages.accessibility")
util = desktop.module("util")
reader = desk.screenreader
# Orca says what has the keyboard's focus. A finger gives none, and nothing on the phone says what lies under one.
READER = {
    reader.MISSING: "Reads out what you reach with the keys of a connected keyboard, and what you type. It does not say what a finger "
                    "touches. Orca is not installed yet; it comes with its voice from the internet.",
    reader.OFF: "Reads out what you reach with the keys of a connected keyboard, and what you type. It does not say what a finger touches. "
                "Ctrl + Windows key + Enter turns it on and off from anywhere.",
    reader.ON: "Orca is reading what the keyboard reaches. Ctrl + Windows key + Enter turns it off."}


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
        self.anchors["contrast"].set_subtitle("Black on white, in dark mode white on black, and every line drawn. Your colour returns "
                                              "when it is off")
        km.set_name(self.anchors["contrast"], "High contrast, " + self.anchors["contrast"].subtitle.get_text())
        host.out(vision)
        card = self.anchors["screen-reader"].get_parent()
        host.out(card)
        self.reader_install.set_label("Install, 80 MB")
        keys = host.out(self.keys_section)
        keys.get_children()[0].destroy()            # its heading; the reader's card has the same one
        return host.body(km.Card(text), vision, km.Section("With a connected keyboard"), card, keys,
                         host.note("While the screen reader runs, apps in the background are not paused: it asks them all."))

    def shown(self):
        super().shown()
        if self.interface is not None:              # in dark mode it is GTK's other one
            self.contrast.set_quietly(self.interface.get_string("gtk-theme").startswith(desk.HIGH_CONTRAST))

    def on_contrast(self, on):
        super().on_contrast(on)
        tool = desk.os.environ.get("KITE_ACCENT", desk.ACCENT_TOOL)
        if on and desk.os.access(tool, desk.os.X_OK):   # it knows the mode, and which of the two goes with it
            kiteui.run_async(lambda: util.run(["setsid", "-f", tool], timeout=10, env=dict(desk.os.environ, KITE_SESSION="wayland")))

    def fill_reader(self, installed, note=None):
        super().fill_reader(installed, note)
        state = reader.state(installed, reader.enabled(self.reader_settings))
        if note is None and self.reader_settings is not None and desk.os.access(reader.STORAGE, desk.os.X_OK):
            self.reader_row.set_subtitle(READER[state])

    def on_reader(self, on):
        super().on_reader(on)
        self.reader_row.set_subtitle(READER[reader.ON if on else reader.OFF])

    def fill_keys(self, state):
        super().fill_keys(state)
        host.show(self.keys_missing, False)
