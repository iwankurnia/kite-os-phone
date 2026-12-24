"""Settings > Appearance on a phone: mode, wallpaper, accent, icons, motion. The
laptop's page without its taskbar, pointer, screens and second set of sizes."""
import kitemobile as km

from .. import desktop, host

desk = desktop.module("pages.appearance")
widgets = desktop.module("widgets")
LEFT_OUT = ("screen", "taskbar-align", "taskbar-size", "autohide", "dock-autohide", "dock-size", "taskbar-desktops",
            "cursor-theme", "cursor-size", "text-size", "document-font", "fonts", "fit")


class Page(desk.Page):
    rows = tuple(r for r in desk.Page.rows if r[0] not in LEFT_OUT)

    def build(self):
        super().build()
        self.mode_row.get_parent().remove(self.mode_row)
        words = host.note("")
        self.mode_words = words
        self.mode_row.set_subtitle = lambda text: words.set_text(desktop.phone_words(text or ""))
        self.mode_group.get_parent().remove(self.mode_group)
        self.flow.set_min_children_per_line(2)
        self.flow.set_max_children_per_line(3)
        sections = {row: self.anchors[row] for row in ("wallpaper", "accent", "icons", "font", "motion", "reset")}
        look = km.Card()
        for key in ("icons", "font"):
            row = sections[key]
            row.get_parent().remove(row)
            look.add_row(row)
        accent = sections["accent"].get_parent()
        accent.get_parent().remove(accent)
        show = self.anchors["slideshow"].get_parent()
        show.remove(self.anchors["fit"])
        for part in (sections["wallpaper"], show, sections["motion"].get_parent(), sections["reset"].get_parent()):
            part.get_parent().remove(part)
        return host.body(self.anchor("mode", self.mode_group), words, km.Section("Wallpaper"), sections["wallpaper"], show,
                         km.Section("Colour"), accent, km.Section("Icons and letters"), look, km.Section("Movement"),
                         sections["motion"].get_parent(), sections["reset"].get_parent(),
                         host.note("The size of text is in Display."))
