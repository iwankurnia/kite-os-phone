"""The share sheet: what is shared, to whom, to which app, and Copy, Print,
Open with. Apps ask for it with `kite-share FILE...` or the shell's action
`share`; an app can take part with X-KiteOS-Share=true in its launcher or by
opening the file's type."""
import os

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk  # noqa: E402

import kitemobile as km  # noqa: E402

from . import cells, device, log  # noqa: E402
from .home import CellGrid  # noqa: E402
from .surface import Layer, Surface  # noqa: E402

SENDERS = ("kite-messages", "org.kiteos.Messages", "whatsapp", "telegram", "org.telegram.desktop", "signal",
           "thunderbird", "org.gnome.Geary", "kite-mail")


def describe(paths):
    """("Kite festival.jpg", "JPEG picture · 3.4 MB") or ("3 files", "12 MB")."""
    import kiteui
    sizes = 0
    for path in paths:
        try:
            sizes += os.path.getsize(path)
        except OSError:
            pass
    size = kiteui.format_size(sizes)
    if len(paths) == 1:
        kind, _sure = Gio.content_type_guess(paths[0], None)
        return os.path.basename(paths[0]), "%s · %s" % (Gio.content_type_get_description(kind) or "File", size)
    return "%d files" % len(paths), size


def targets(apps, paths):
    """Desktop ids that can take PATHS: the ones that send things first."""
    kinds = {Gio.content_type_guess(p, None)[0] for p in paths}
    out = []
    for app in apps.sorted():
        info = app.info
        says = info.get_string("X-KiteOS-Share") == "true"
        opens = all(any(Gio.content_type_is_a(k, t) for t in (info.get_supported_types() or [])) for k in kinds)
        if says or opens:
            low = app.id.lower()
            out.append((0 if says or any(s in low for s in SENDERS) else 1, app.name.casefold(), app.id))
    return [app_id for _rank, _name, app_id in sorted(out)]


class ShareSheet(Surface):
    """A surface with a kit sheet in it: the app stays behind, dimmed."""
    parks = False

    def __init__(self, shell, paths):
        super().__init__(shell, "kite-share", "card", layer=Layer.TOP, keys=True)
        self.paths = [p for p in paths if p]

    def open(self):
        if not self.paths:
            self.destroy()
            return
        self.show()
        name, about = describe(self.paths)
        sheet = km.Sheet(self, "Share", on_closed=lambda _r: self._over())
        head = Gtk.Box(spacing=16)
        head.pack_start(self._picture(), False, False, 0)
        both = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        both.set_valign(Gtk.Align.CENTER)
        both.pack_start(km.Label(name, "ms-media-title"), False, False, 0)
        both.pack_start(km.Label(about, "ms-small"), False, False, 0)
        head.pack_start(both, True, True, 0)
        sheet.add(head)
        grid = CellGrid(4)
        for app_id in targets(self.shell.apps, self.paths)[:8]:
            cell = cells.Cell(self.shell.apps, app_id, self.shell.apps.all[app_id].name, "plain")
            cell.connect("clicked", lambda _c, a=app_id: (sheet.close(), self.send(a)))
            grid.put(cell)
        grid.set_margin_start(4)
        grid.set_margin_end(4)
        if grid.count:
            sheet.add(grid)
        else:
            sheet.add(km.Label("No app here takes this kind of file.", "ms-small", lines=2, xalign=0.5))
        rows = km.Card(km.Row("Copy", icon="edit-copy-symbolic", chevron=False, on_activate=lambda: (self.copy(), sheet.close())),
                       km.Row("Save to Files", icon="folder-symbolic", chevron=False,
                              on_activate=lambda: (sheet.close(), device.run(["kite-files", os.path.dirname(self.paths[0])]))),
                       km.Row("Print", icon="document-print-symbolic", chevron=False,
                              on_activate=lambda: (sheet.close(), device.run(["kite-preview", "--print"] + self.paths))))
        sheet.add(rows)
        sheet.open()

    def _picture(self):
        side = 48 * self.get_scale_factor()
        try:
            picture = GdkPixbuf.Pixbuf.new_from_file_at_scale(self.paths[0], side, side, True)
            return Gtk.Image.new_from_surface(Gdk.cairo_surface_create_from_pixbuf(picture, self.get_scale_factor(), None))
        except GLib.Error:
            kind, _sure = Gio.content_type_guess(self.paths[0], None)
            image = Gtk.Image.new_from_gicon(Gio.content_type_get_icon(kind), Gtk.IconSize.DIALOG)
            image.set_pixel_size(48)
            return image

    def send(self, app_id):
        uris = [GLib.filename_to_uri(os.path.abspath(p), None) for p in self.paths]
        if not self.shell.apps.launch(app_id, uris=uris):
            log("share: %s did not start" % app_id)

    def copy(self):
        board = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        try:
            board.set_image(GdkPixbuf.Pixbuf.new_from_file(self.paths[0]))
        except GLib.Error:
            board.set_text("\n".join(self.paths), -1)

    ended = False

    def _over(self):
        if not self.ended:
            self.ended = True
            GLib.timeout_add(400, lambda: self.destroy() and False)

    def dismissed(self, _reason):               # the compositor took it away (a swipe up, Home)
        self._over()

    def ground(self, cr):
        del cr


