"""KiteOS Phone and a finger (owner, 2026-12-10: "scrolling with touchscreen
clicked the item in all tab ... scrolling should not tap the item, dnd still
works").

Apps: as Start's tiles, each tile asks for touch (Start's get it from their
drag source's gesture). Without it the tile's window got a pretend mouse
press with no movement: the list did not scroll and the lift opened the app.
Photos: KiteOS Files' rule (kitetouch.hold_gate): a tap selects, a tap on a
selected photo opens it, a selected photo held flashes (TileFlash) and then
drags; a slide only scrolls. Files: no hover look from a finger."""
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
PHONE = os.path.join(HERE, "..", "..", "packages", "kite-phone", "usr", "lib", "kite", "phone")


def source(name):
    with open(os.path.join(PHONE, name), encoding="utf-8") as f:
        return f.read()


def class_body(text, name):
    start = text.index("class %s(" % name)
    nxt = re.compile(r"^class \w+\(", re.M).search(text, start + 1)
    return text[start:nxt.start() if nxt else len(text)]


def test_apps_tiles_take_a_finger_as_a_touch():
    app = source("kite-phone")
    tile = app[app.index("hover = Gtk.EventBox()"):app.index("child = Gtk.FlowBoxChild()", app.index("hover = Gtk.EventBox()"))]
    assert "Gdk.EventMask.TOUCH_MASK" in tile and "Gdk.EventMask.BUTTON_MOTION_MASK" in tile


def test_photos_follow_the_files_rule_before_the_drag_source():
    pages = source(os.path.join("kitephone", "pages.py"))
    photos = class_body(pages, "PhotosPage")
    gate = photos.index("kitetouch.hold_gate(self.flow")
    assert gate < photos.index("self.flow.drag_source_set(")
    assert gate < photos.index('self.flow.connect("button-press-event", self.on_press)')
    assert 'connect("child-activated", kitetouch.unless_touch(' in photos
    for part in ("on_hold=self.on_hold", "on_unhold=self.on_unhold", "is_selected=", "select=",
                 "activate=lambda child: self.open_item(child.item)", "self.flash = TileFlash(self.flow)"):
        assert part in photos, part
    # held: the scrolled window stops taking the slide, so it drags
    assert "set_kinetic_scrolling(False)" in photos and "set_kinetic_scrolling(True)" in photos


def test_files_tab_has_no_touch_hover_after_its_drag_source():
    pages = source(os.path.join("kitephone", "pages.py"))
    files = class_body(pages, "FilesPage")
    assert files.index("self.card.drag_source_set(") < files.index("no_touch_hover(self.card)")


def test_tile_flash_paints_over_the_held_tile():
    pages = source(os.path.join("kitephone", "pages.py"))
    flash = class_body(pages, "TileFlash")
    assert "kitetouch.GrabFlash" in flash and 'connect_after("draw"' in flash
    assert "kitetouch.paint_grab(cr, a.x, a.y, a.width, a.height" in flash
