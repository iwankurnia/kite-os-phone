"""The share sheet: what is shared, to which app, and Copy, Bluetooth, Print and
the way to Files. Apps ask for it with `kite-share FILE...` or the shell's action
`share`, for words or a link with `kite-share --text WORDS` or `share-text`; an app can take part with X-KiteOS-Share=true in its launcher or by
opening the file's type."""
import os
import re
import shutil
import subprocess
from urllib.parse import quote

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk  # noqa: E402

import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402

from . import cells, device, log  # noqa: E402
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


# What CUPS turns into pages without another program
PRINTS = ("application/pdf", "image/jpeg", "image/png", "text/plain")


def can_print(paths):
    kinds = [Gio.content_type_guess(p, None)[0] or "" for p in paths]
    return shutil.which("lp") is not None and all(any(Gio.content_type_is_a(k, p) for p in PRINTS) for k in kinds)


def made_to_share(path):
    """Is PATH only there to be shared (words from an app, a photo without its place)? It is thrown away after a day."""
    folder = os.path.join(GLib.get_user_cache_dir(), "kite", "share")
    return os.path.realpath(path).startswith(os.path.realpath(folder) + os.sep)


def save(paths):
    """Copies of PATHS in Downloads; where the first one is."""
    import kitemedia                            # noqa: F401 - it says where the apps' modules are
    from kiteapps import common
    from kitefiles import names
    folder = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD) or os.path.expanduser("~/Downloads")
    os.makedirs(folder, exist_ok=True)
    made = [common.write_new(lambda p=path: os.path.join(folder, names.free_name(
        os.path.basename(p), lambda n: os.path.lexists(os.path.join(folder, n)))), lambda tmp, p=path: shutil.copyfile(p, tmp))
        for path in paths]
    return made[0]


def targets(apps, paths, but=None):
    """Desktop ids that can take PATHS: the ones that send things first, without BUT, the app that shares them."""
    kinds = {Gio.content_type_guess(p, None)[0] for p in paths}
    out = []
    for app in apps.sorted():
        if app is but:
            continue
        info = app.info
        says = info.get_string("X-KiteOS-Share") == "true"
        opens = all(any(Gio.content_type_is_a(k, t) for t in (info.get_supported_types() or [])) for k in kinds)
        if says or opens:
            low = app.id.lower()
            out.append((0 if says or any(s in low for s in SENDERS) else 1, app.name.casefold(), app.id))
    return [app_id for _rank, _name, app_id in sorted(out)]


def split_words(words):
    """(title, address or None) of shared WORDS: what stands large, and the link in them when that is all there is beside it."""
    lines = [line.strip() for line in words.strip().split("\n") if line.strip()]
    link = lines[-1] if lines and re.fullmatch(r"https?://\S+", lines[-1]) and len(lines) <= 2 else None
    return (lines[0] if lines else ""), link


# How a program takes words: by an address of its own. Mail has the title apart; who gets it is asked there.
TAKES_WORDS = (("sms", "sms:?body=%(all)s"), ("mailto", "mailto:?subject=%(title)s&body=%(rest)s"), ("tg", "tg://msg?text=%(all)s"),
               ("whatsapp", "whatsapp://send?text=%(all)s"))


def takers(apps, words, but=None):
    """[(desktop id, address to open)] of the apps that can send WORDS, and the browsers for a link; without BUT, which shares them."""
    title, link = split_words(words)
    parts = {"all": quote(words.strip()), "title": quote(title if link and title != link else ""), "rest": quote(link or words.strip())}
    found = []
    for scheme, how in (*TAKES_WORDS, *((("https", link.replace("%", "%%")),) if link else ())):
        infos = [Gio.AppInfo.get_default_for_uri_scheme(scheme)] if scheme != "https" else Gio.AppInfo.get_all_for_type("x-scheme-handler/https")
        for info in infos:
            app = info.get_id() if info is not None else None
            if app in apps.all and apps.all[app] is not but and app not in [a for a, _uri in found]:
                found.append((app, how % parts))
    return found + web_takers(apps, words, but)


def web_takers(apps, words, but=None):
    """The web apps whose site says that it takes words (kitewebapps.share)."""
    import sys
    if "/usr/lib/kite/webapps" not in sys.path:
        sys.path.append(os.environ.get("KITE_WEBAPPS_LIB", "/usr/lib/kite/webapps"))
    try:
        from kitewebapps import share, store
    except ImportError:
        return []
    found = []
    for app in store.every_app():
        name, uri = store.PREFIX + app["id"] + ".desktop", share.address(app, words)
        if uri and name in apps.all and apps.all[name] is not but:
            found.append((name, uri))
    return found


_owner = []


def put_files(paths):
    import kitemedia                            # noqa: F401
    from kitefiles.clipboard import Clipboard
    if not _owner:
        _owner.append(Clipboard())
    _owner[0].put("copy", [os.path.abspath(p) for p in paths])


def find_printers():
    """([printers], the usual one, does CUPS run): those that were set up, and those that say on the network that they are there."""
    from kitesettings import printers
    found, usual, running = printers.read()
    names = {p["name"] for p in found}
    try:
        seen = subprocess.run(["lpstat", "-e"], capture_output=True, text=True, timeout=15, env=dict(os.environ, LC_ALL="C"))
        for name in seen.stdout.split():
            if name not in names:
                found.append({"name": name, "description": "", "words": "On the network"})
    except (OSError, subprocess.SubprocessError):
        pass
    return found, usual, running or bool(found)


class ShareSheet(Surface):
    """A surface with a kit sheet in it: the app stays behind, dimmed."""
    parks = False

    def __init__(self, shell, paths=(), words=""):
        super().__init__(shell, "kite-share", "card", layer=Layer.TOP, keys=True)
        self.paths = [p for p in paths if p]
        self.words = words.strip()

    def open(self):
        if not (self.paths or self.words):
            self.destroy()
            return
        self.show()
        if self.words:
            title, link = split_words(self.words)
            rest = self.words[len(title):].strip()
            name, about = title, " ".join((link if link and link != title else rest).split())[:200] or "Text"
        else:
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
        apps = takers(self.shell.apps, self.words, self.sharing_app()) if self.words else \
            [(app_id, None) for app_id in targets(self.shell.apps, self.paths, self.sharing_app())]
        for app_id, uri in apps[:8]:
            cell = cells.Cell(self.shell.apps, app_id, self.shell.apps.all[app_id].name, "plain")
            cell.connect("clicked", lambda _c, a=app_id, u=uri: (sheet.close(), self.send(a, u)))
            grid.put(cell)
        grid.set_margin_start(4)
        grid.set_margin_end(4)
        if grid.count:
            sheet.add(grid)
        else:
            sheet.add(km.Label("No other app here takes %s. App Centre has apps for mail and chat." % (
                "words" if self.words else "this kind of file"), "ms-small", lines=3, xalign=0.5))
        rows = km.Card(km.Row("Copy", icon="edit-copy-symbolic", chevron=False, on_activate=lambda: (self.copy(), sheet.close())))
        if self.words:
            sheet.add(rows)
            self.sheet = sheet
            return sheet.open()
        if any(made_to_share(p) for p in self.paths):
            rows.add_row(km.Row("Save in Downloads", icon="folder-download-symbolic", chevron=False,
                                on_activate=lambda: (sheet.close(), self.keep())))
        else:
            rows.add_row(km.Row("Show in Files", icon="folder-symbolic", chevron=False,
                                on_activate=lambda: (sheet.close(), device.run(["kite-files", self.paths[0]]))))
        from kitesettings import obex
        if obex.available():
            rows.add_row(km.Row("Bluetooth", icon="bluetooth-symbolic", chevron=False, on_activate=lambda: (
                sheet.close(), device.run(["kite-settings", "send-files"] + [os.path.abspath(p) for p in self.paths]))))
        if can_print(self.paths):
            rows.add_row(km.Row("Print", icon="document-print-symbolic", on_activate=self.print_on))
        sheet.add(rows)
        self.sheet = sheet
        return sheet.open()

    def sharing_app(self):
        state = self.shell.mover.state
        return self.shell.apps.by_key(state["app_id"]) if state["base"] == "app" else None

    def _picture(self):
        side = 48 * self.get_scale_factor()
        if self.words:
            image = Gtk.Image.new_from_icon_name("globe-symbolic" if split_words(self.words)[1] else "format-text-plaintext-symbolic", Gtk.IconSize.DIALOG)
            image.set_pixel_size(32)
            image.set_size_request(48, 48)
            return image
        try:
            picture = GdkPixbuf.Pixbuf.new_from_file_at_scale(self.paths[0], side, side, True)
            return Gtk.Image.new_from_surface(Gdk.cairo_surface_create_from_pixbuf(picture, self.get_scale_factor(), None))
        except GLib.Error:
            kind, _sure = Gio.content_type_guess(self.paths[0], None)
            image = Gtk.Image.new_from_gicon(Gio.content_type_get_icon(kind), Gtk.IconSize.DIALOG)
            image.set_pixel_size(48)
            return image

    def send(self, app_id, uri=None):
        uris = [uri] if uri else [GLib.filename_to_uri(os.path.abspath(p), None) for p in self.paths]
        if not self.shell.apps.launch(app_id, uris=uris):
            log("share: %s did not start" % app_id)
            self.say("Not shared", "%s did not start." % self.shell.apps.all[app_id].name)

    def copy(self):
        """One picture as a picture, which chat apps and Notes take; all else as files, for Files, mail and chat apps."""
        if self.words:
            clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
            title, link = split_words(self.words)       # (of a page: its address, which is what one pastes)
            clipboard.set_text(link or self.words, -1)
            return self.say("Copied", link or title)
        if len(self.paths) == 1:
            try:
                Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_image(GdkPixbuf.Pixbuf.new_from_file(self.paths[0]))
            except GLib.Error:
                put_files(self.paths)
        else:
            put_files(self.paths)
        return self.say("Copied", describe(self.paths)[0])

    def keep(self):
        """Files shows the copy when it is there."""
        kiteui.run_async(lambda: save(self.paths), lambda path: device.run(["kite-files", path]),
                         lambda e: self.say("Not saved", getattr(e, "strerror", None) or str(e)))

    def say(self, title, text):
        """In the shade: the sheet is gone by then."""
        self.shell.tell(title, GLib.markup_escape_text(text))

    # -- Print: which printer, and it is on its way
    def print_on(self):
        sheet = self.sheet
        for child in sheet.column.get_children():
            child.destroy()
        sheet.title_label.set_text("Print")
        words = km.Label("Looking for printers…", "ms-small", lines=6)
        sheet.add(words)
        sheet.column.show_all()
        sheet.fit()

        def found(answer):
            printers, usual, running = answer
            if sheet.closed:
                return
            if not printers:
                words.set_text("No printer was found. Switch it on, and connect it and this phone to the same Wi-Fi."
                               if running else "The printing service does not run. Restarting the phone starts it.")
                sheet.fit()
                return
            words.destroy()
            card = km.Card()
            for printer in sorted(printers, key=lambda p: p["name"] != usual):
                card.add_row(km.Row(printer["description"] or printer["name"].replace("_", " "), printer["words"],
                                    icon="printer-symbolic", chevron=False,
                                    on_activate=lambda p=printer: (sheet.close(), self.send_to_printer(p))))
            sheet.add(card)
            sheet.column.show_all()
            sheet.fit()
        from kitesettings import printers
        kiteui.run_async(find_printers, found, lambda _e: found(([], "", printers.available())))

    def send_to_printer(self, printer):
        name = printer["description"] or printer["name"].replace("_", " ")

        def work():
            return subprocess.run(["lp", "-d", printer["name"], "--", *self.paths], stdin=subprocess.DEVNULL, capture_output=True,
                                  text=True, timeout=60)

        def done(result):
            if result.returncode:
                self.say("Not printed", result.stderr.strip()[-200:] or "“%s” did not take it." % name)
            else:
                self.say("Sent to %s" % name, describe(self.paths)[0])
        kiteui.run_async(work, done, lambda e: self.say("Not printed", str(e)))

    ended = False

    def _over(self):
        if not self.ended:
            self.ended = True
            GLib.timeout_add(400, lambda: self.destroy() and False)

    def dismissed(self, _reason):               # the compositor took it away (a swipe up, Home)
        self._over()

    def ground(self, cr):
        del cr


