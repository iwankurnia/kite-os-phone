"""What is playing: the card in Quick settings and on the lock screen."""
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk  # noqa: E402

import kitemobile as km  # noqa: E402

from . import look  # noqa: E402

COVER = 56


class Cover(Gtk.DrawingArea):
    """The record's picture, read off the main loop, once for each address."""

    def __init__(self, size=COVER):
        super().__init__()
        self.size, self.address, self.picture = size, None, None
        self.set_size_request(size, size)
        self.set_valign(Gtk.Align.CENTER)

    def show_address(self, address):
        if address == self.address:
            return
        self.address, self.picture = address, None
        self.queue_draw()
        if address and address.startswith(("file://", "/", "http://", "https://")):
            file = Gio.File.new_for_path(address) if address.startswith("/") else Gio.File.new_for_uri(address)
            file.read_async(GLib.PRIORITY_LOW, None, self._opened, address)

    def _opened(self, file, result, address):
        try:
            stream = file.read_finish(result)
        except GLib.Error:
            return
        side = self.size * self.get_scale_factor()
        GdkPixbuf.Pixbuf.new_from_stream_at_scale_async(stream, side, side, True, None, self._read, address)

    def _read(self, _stream, result, address):
        try:
            picture = GdkPixbuf.Pixbuf.new_from_stream_finish(result)
        except GLib.Error:
            return
        if address == self.address:
            self.picture = picture
            self.queue_draw()

    def do_draw(self, cr):
        import cairo
        size = self.size
        look.rounded(cr, 0, 0, size, size, 8)
        cr.clip()
        if self.picture is not None:
            part = size / float(min(self.picture.get_width(), self.picture.get_height()))
            cr.translate((size - self.picture.get_width() * part) / 2, (size - self.picture.get_height() * part) / 2)
            cr.scale(part, part)
            Gdk.cairo_set_source_pixbuf(cr, self.picture, 0, 0)
        else:
            fill = cairo.LinearGradient(0, 0, size, size)
            fill.add_color_stop_rgb(0, .957, .494, .376)
            fill.add_color_stop_rgb(1, .549, .286, .808)
            cr.set_source(fill)
        cr.paint()
        return False


class MediaCard(look.Glass):
    def __init__(self, shell, kind="card"):
        super().__init__(kind, 24)
        self.shell = shell
        self.shown = None
        row = Gtk.Box(spacing=16)
        for side in ("top", "bottom", "start"):
            getattr(row, "set_margin_" + side)(16)
        self.row = row
        self.cover = Cover()
        row.pack_start(self.cover, False, False, 0)
        both = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        both.set_valign(Gtk.Align.CENTER)
        self.where = km.Label("", "ms-small")
        self.title = km.Label("", "ms-media-title")
        self.artist = km.Label("", "ms-media-artist")
        for label in (self.where, self.title, self.artist):
            both.pack_start(label, False, False, 0)
        row.pack_start(both, True, True, 0)
        self.play = km.IconButton("media-playback-pause-symbolic", "Pause", lambda: self.command("PlayPause"), size=24)
        self.play.get_style_context().add_class("ms-round")
        self.next = km.IconButton("media-skip-forward-symbolic", "Next", lambda: self.command("Next"), size=24)
        self.next.get_style_context().add_class("ms-round")
        self.next.get_style_context().add_class("quiet")
        both_buttons = Gtk.Box(spacing=0)
        both_buttons.pack_start(self.play, False, False, 0)
        both_buttons.pack_start(self.next, False, False, 0)
        row.pack_end(both_buttons, False, False, 0)
        self.pack_start(row, True, True, 0)
        row.show_all()
        self.set_no_show_all(True)

    def command(self, what):
        self.shell.device.players.command(what)

    def refresh(self):
        self.show_player(self.shell.device.players.current())

    def show_player(self, player):
        self.set_visible(player is not None)
        if player is None or player == self.shown:
            return
        self.shown = dict(player)
        self.where.set_text(player["identity"] or "Playing")
        self.title.set_text(player["title"])
        self.artist.set_text(player["artist"])
        self.artist.set_visible(bool(player["artist"]))
        self.cover.show_address(player["art"])
        playing = player["status"] == "Playing"
        self.play.image.set_from_icon_name("media-playback-pause-symbolic" if playing else "media-playback-start-symbolic",
                                           Gtk.IconSize.BUTTON)
        self.play.image.set_pixel_size(24)
        self.play.get_accessible().set_name("Pause" if playing else "Play")
        self.next.set_visible(bool(player["can_next"]))
        self.row.set_margin_end(4 if player["can_next"] else 16)       # what is drawn last ends 16 from the edge
