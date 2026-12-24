"""Settings > Appearance on a phone: mode, wallpaper, accent, icons, motion. The
laptop's page without its taskbar, pointer, screens and second set of sizes."""
import kitemobile as km
import kiteui

from .. import desktop, host

desk = desktop.module("pages.appearance")
widgets = desktop.module("widgets")
util = desktop.module("util")
desk.THUMB = (88, 132)           # upright, as the phone shows them
LEFT_OUT = ("screen", "taskbar-align", "taskbar-size", "autohide", "dock-autohide", "dock-size", "taskbar-desktops",
            "cursor-theme", "cursor-size", "text-size", "document-font", "fonts", "fit")


class Page(desk.Page):
    rows = tuple(r for r in desk.Page.rows if r[0] not in LEFT_OUT)

    def build(self):
        self.laptop = super().build()       # what is not taken out of it lives on in it
        words = host.note("")
        self.mode_words = words
        self.mode_row.set_subtitle = lambda text: words.set_text(desktop.phone_words(text or ""))
        host.out(self.mode_group)
        for side in ("start", "end", "top", "bottom"):
            self.flow.set_property("margin-" + side, km.SMALL)
        self.flow.set_min_children_per_line(3)
        self.flow.set_max_children_per_line(3)
        self.swatches.set_min_children_per_line(6)
        self.swatches.set_max_children_per_line(6)
        self.swatches.set_column_spacing(0)
        self.swatches.set_margin_start(km.SMALL - 1)            # the discs stand 8 inside their places
        self.swatches.set_margin_end(km.SMALL - 1)
        choose = next(w for w in self.anchors["wallpaper"].get_children() if w is not self.flow)
        host.out(choose)
        own = km.Card(self.row("own-picture", "From your photos", title="Choose a picture", icon="folder-pictures-symbolic",
                               on_activate=lambda: self.on_choose(None)))
        sections = {row: self.anchors[row] for row in ("wallpaper", "accent", "icons", "font", "motion", "reset")}
        reset = self.anchors["reset"]
        reset.title.set_text("Reset the look")
        reset.set_subtitle("Wallpaper, colours, icons and Start as KiteOS sets them up")
        look = km.Card()
        for key in ("icons", "font"):
            look.add_row(host.out(sections[key]))
        accent = sections["accent"].get_parent()
        host.out(accent)
        show = self.anchors["slideshow"].get_parent()
        show.remove(self.anchors["fit"])
        for part in (sections["wallpaper"], show, sections["motion"].get_parent(), sections["reset"].get_parent()):
            host.out(part)
        return host.body(self.anchor("mode", self.mode_group), words, km.Section("Wallpaper"), sections["wallpaper"], own, show,
                         km.Section("Colour"), accent, km.Section("Icons and letters"), look, km.Section("Movement"),
                         sections["motion"].get_parent(), sections["reset"].get_parent(),
                         host.note("The size of text is in Display."))

    def add_thumbnail(self, path, name, pixbuf):
        if path in self.children:               # the one in use is there before the others are read
            self.children[path].destroy()
        child = super().add_thumbnail(path, name, pixbuf)
        km.set_name(child, name)
        return child

    def on_reset(self, _button):
        if not km.confirm(self.window, "Reset the look?", "The wallpaper, the colours, the icons and the apps pinned in Start "
                          "go back to how KiteOS sets them up. Home, your files and your apps stay as they are. The screen "
                          "starts again, which takes a moment.", ok="Reset", danger=True):
            return

        def done(ok):
            if not ok:
                self.snack("Not everything could be reset")
            elif self.on_screen:
                self.shown()
        kiteui.run_async(lambda: util.run([util.shell_config(), "reset-desktop"], timeout=60)[0] == 0, done)

    def snack(self, text):
        if self.on_screen:
            self.window.snack(text)
