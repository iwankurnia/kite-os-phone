"""Settings > Appearance on a phone: mode, wallpaper, accent, icons, motion. The
laptop's page without its taskbar, pointer, screens and second set of sizes."""
import kitemobile as km

from .. import desktop, host

desk = desktop.module("pages.appearance")
widgets = desktop.module("widgets")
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
        self.flow.set_min_children_per_line(3)
        self.flow.set_max_children_per_line(3)
        self.swatches.set_min_children_per_line(6)
        self.swatches.set_max_children_per_line(6)
        self.swatches.set_margin_start(km.MARGIN - 1)
        self.swatches.set_margin_end(km.MARGIN - 1)
        choose = next(w for w in self.anchors["wallpaper"].get_children() if w is not self.flow)
        host.out(choose)
        own = km.Card(self.row("own-picture", "From your photos", title="Choose a picture", icon="folder-pictures-symbolic",
                               on_activate=lambda: self.on_choose(None)))
        sections = {row: self.anchors[row] for row in ("wallpaper", "accent", "icons", "font", "motion", "reset")}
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
        child = super().add_thumbnail(path, name, pixbuf)
        km.set_name(child, name)
        return child
