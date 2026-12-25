"""The share sheet: what is shared, to which app, and Copy, Show in Files, Print. Apps ask for it with `kite-share FILE...` or the shell's action
`share`; an app can take part with X-KiteOS-Share=true in its launcher or by
opening the file's type."""
import os
import shutil

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk  # noqa: E402

import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402

from . import cells, device, printing  # noqa: E402
from .home import CellGrid  # noqa: E402
from .surface import Layer, Surface  # noqa: E402

SENDERS = ("kite-messages", "org.kiteos.Messages", "whatsapp", "telegram", "org.telegram.desktop", "signal",
           "thunderbird", "org.gnome.Geary", "kite-mail")


def describe(paths):
    """("Kite festival.jpg", "JPEG picture · 3.4 MB") or ("3 files", "12 MB")."""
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


def made_to_share(path):
    """A copy that only exists for this (kitemedia.share throws it away after a day)?"""
    cache = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return os.path.realpath(path).startswith((os.path.realpath(cache) + os.sep, "/tmp/", "/run/"))


def keep(paths):
    """Copies of PATHS in Documents, where Files shows them; the first one's new path."""
    folder = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOCUMENTS) or os.path.join(os.path.expanduser("~"), "Documents")
    os.makedirs(folder, exist_ok=True)
    kept = []
    for path in paths:
        stem, ending = os.path.splitext(os.path.basename(path))
        target, n = os.path.join(folder, stem + ending), 1
        while os.path.lexists(target):
            n += 1
            target = os.path.join(folder, "%s (%d)%s" % (stem, n, ending))
        kept.append(shutil.copy2(path, target))
    return kept[0]


_files = []                     # what owns the clipboard while files are on it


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
        def row(words, icon, call):
            return km.Row(words, icon=icon, chevron=False, on_activate=lambda: (call(), sheet.close()))
        rows = km.Card(row("Copy", "edit-copy-symbolic", self.copy),
                       row("Save to Files", "folder-symbolic", self.keep) if any(made_to_share(p) for p in self.paths) else
                       row("Show in Files", "folder-symbolic", lambda: device.run(["kite-files", self.paths[0]])))
        if printing.can({Gio.content_type_guess(p, None)[0] for p in self.paths}):
            rows.add_row(row("Print", "document-print-symbolic", self.print_them))
        sheet.add(rows)
        sheet.open()

    def failed(self, title, words):
        from . import ask
        ask.card(self.shell, title, words, [("OK", None, True)])

    def keep(self):
        kiteui.run_async(lambda: keep(self.paths), lambda path: device.run(["kite-files", path]),
                         lambda e: self.failed("Not saved", "%s." % (getattr(e, "strerror", None) or e)))

    def print_them(self):
        """To the only printer there is, or the one that is chosen."""
        from . import ask

        def to(name, words):
            kiteui.run_async(lambda: printing.send(name, self.paths), lambda why: self.failed("Not printed", why) if why else
                             self.shell.tell("Sent to the printer", words, "document-print-symbolic"),
                             lambda e: self.failed("Not printed", str(e)))

        def show(answer):
            names, default = answer
            names.sort(key=lambda n: n[0] != default)
            if not names:
                self.failed("No printer found", "Switch the printer on and connect it to the same Wi-Fi. Settings, Printers shows what is there.")
            elif len(names) == 1:
                to(*names[0])
            else:
                ask.card(self.shell, "Print with", "", [], rows=[(words, "", lambda n=name, w=words: to(n, w)) for name, words in names[:5]] +
                         [("Do not print", "", lambda: None)])
        kiteui.run_async(printing.found, show, lambda _e: show(([], "")))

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
            self.failed("%s did not start" % self.shell.apps.all[app_id].name, "Nothing was shared.")

    def copy(self):
        """One picture as a picture, to paste into a message; all else as files."""
        try:
            if len(self.paths) != 1:
                raise ValueError("several")
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_image(GdkPixbuf.Pixbuf.new_from_file(self.paths[0]))
        except (GLib.Error, ValueError):
            import sys
            apps = os.environ.get("KITE_APPS_DIR", "/usr/lib/kite/apps")
            if apps not in sys.path:
                sys.path.append(apps)
            from kitefiles.clipboard import Clipboard
            if not _files:
                _files.append(Clipboard())
            _files[0].put("copy", self.paths)
        self.shell.tell("Copied", describe(self.paths)[0], "edit-copy-symbolic")

    ended = False

    def _over(self):
        if not self.ended:
            self.ended = True
            GLib.timeout_add(400, lambda: self.destroy() and False)

    def dismissed(self, _reason):               # the compositor took it away (a swipe up, Home)
        self._over()

    def ground(self, cr):
        del cr


