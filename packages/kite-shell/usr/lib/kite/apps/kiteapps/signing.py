"""Choosing and making a signature, for Preview: the small window by the Sign button and the dialog for a new one. GTK.
What a signature is and where it is kept: signatures.py."""
import os

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402

from . import cameradata, common, signatures  # noqa: E402

WHERE = "Your signatures stay on this computer, in your account only."
WHAT = "This is a picture of your signature, not a digital signature with a certificate."
PAD_H = 128
MOUSE, THIN, THICK = 3.4, 1.4, 6.0          # the line's width in pixels: without a pen's pressure, and from least to most of it


def preview(art, colour, width, height):
    """A small picture of a signature, on paper: black ink would not be seen in dark mode."""
    area = Gtk.DrawingArea()
    area.set_size_request(width, height)
    area.art, area.colour = art, colour

    def draw(w, cr):
        room_w, room_h = w.get_allocated_width(), w.get_allocated_height()
        cr.set_source_rgb(1, 1, 1)
        cr.rectangle(0, 0, room_w, room_h)
        cr.fill()
        if w.art is not None:
            aw, ah = w.art[1]
            f = min((room_w - 16) / aw, (room_h - 12) / ah)
            cr.translate((room_w - aw * f) / 2.0, (room_h - ah * f) / 2.0)
            signatures.draw(cr, w.art, w.colour, aw * f, ah * f)
        return False
    area.connect("draw", draw)
    return area


def menu(win, beside, use):
    """The signatures that are kept, in a popover BESIDE a control; USE(art, colour) with the one that is chosen. With
    none kept: the dialog for a new one at once."""
    found = signatures.kept()
    if not found:
        make(win, use)
        return None
    pop = Gtk.Popover(relative_to=beside)
    kiteui.add_class(pop, "kite-menu")
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    box.set_border_width(10)
    rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    rows.set_border_width(3)                    # room for the focus's frame, which the scrolled part would cut

    def chosen(_b, art, colour):
        pop.popdown()
        use(art, colour)

    def delete(_b, path, row):
        pop.popdown()
        if kiteui.confirm(win, "Delete this signature?", "It is taken off this computer. PDFs that bear it keep it.",
                          ok="Delete", destructive=True):
            try:
                signatures.forget(path)
            except OSError as e:
                kiteui.message(win, "The signature could not be deleted", e.strerror, error=True)
    for n, (path, art, colour) in enumerate(found):
        row = Gtk.Box(spacing=4)
        take = Gtk.Button()
        kiteui.add_class(take, "kite-sign-choice")
        take.add(preview(art, colour, 210, 60))
        take.set_tooltip_text("Put this signature on the page")
        take.get_accessible().set_name("Signature %d" % (n + 1))
        take.connect("clicked", chosen, art, colour)
        away = kiteui.round_button("edit-delete-symbolic", "Delete this signature")
        away.connect("clicked", delete, path, row)
        row.pack_start(take, True, True, 0)
        row.pack_start(away, False, False, 0)
        rows.pack_start(row, False, False, 0)
    scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_width=True, propagate_natural_height=True)
    scroller.set_max_content_height(max(80, min(260, win.get_child().get_allocated_height() - 260)))
    scroller.add(rows)
    box.pack_start(scroller, True, True, 0)
    new = kiteui.pill_button("New signature…", "list-add-symbolic")
    new.set_halign(Gtk.Align.FILL)
    new.connect("clicked", lambda *_: (pop.popdown(), make(win, use)))
    box.pack_start(new, False, False, 0)
    words = kiteui.label(WHERE + " " + WHAT, "kite-muted", wrap=True)
    words.set_max_width_chars(34)
    box.pack_start(words, False, False, 0)
    pop.add(box)
    pop.connect("closed", lambda p: GLib.idle_add(lambda: (p.destroy(), False)[1]))
    box.show_all()
    pop.popup()
    return pop


class Pad(Gtk.DrawingArea):
    """A sheet to write on with the mouse, a finger or a pen."""

    def __init__(self, changed):
        super().__init__()
        self.changed, self.strokes, self.now, self.colour = changed, [], None, signatures.COLOURS[0][1]
        self.set_size_request(280, PAD_H)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK | Gdk.EventMask.BUTTON_MOTION_MASK |
                        Gdk.EventMask.TOUCH_MASK)
        self.connect("draw", self._draw)
        self.connect("button-press-event", self._press)
        self.connect("motion-notify-event", self._motion)
        self.connect("button-release-event", self._release)
        self.connect("touch-event", self._touch)
        self.connect("realize", lambda *_: self.get_window().set_cursor(Gdk.Cursor.new_from_name(self.get_display(), "crosshair")))
        self.get_accessible().set_name("Write your signature here")

    @staticmethod
    def _width(event):
        """The line's width from a pen's pressure. (PyGObject gives get_axis() with or without "found".)"""
        try:
            got = event.get_axis(Gdk.AxisUse.PRESSURE)
            value = float((got[1] if got[0] else 0) if isinstance(got, tuple) else got or 0)
        except (TypeError, AttributeError, ValueError, IndexError):
            value = 0.0
        return THIN + (THICK - THIN) * min(1.0, value) if value > 0 else MOUSE

    def _press(self, _w, event):
        if event.button == 1 and event.type == Gdk.EventType.BUTTON_PRESS:
            self.now = [(event.x, event.y, self._width(event))]
            self.strokes.append(self.now)
            self.queue_draw()
        return True

    def _motion(self, _w, event):
        if self.now is not None:
            width = self.now[-1][2] * 0.6 + self._width(event) * 0.4        # (without steps)
            self.now.append((event.x, event.y, width))
            self.queue_draw()
        return True

    def _release(self, _w, _event):
        if self.now is not None:
            self.now = None
            self.changed()
        return True

    def _touch(self, _w, event):
        """The compositor took the finger back, or a second one came: that line was not meant."""
        second = event.type == Gdk.EventType.TOUCH_BEGIN and not event.touch.emulating_pointer
        if (second or event.type == Gdk.EventType.TOUCH_CANCEL) and self.now is not None:
            self.strokes.remove(self.now)
            self.now = None
            self.queue_draw()
            self.changed()
        return False

    def clear(self):
        self.strokes, self.now = [], None
        self.queue_draw()
        self.changed()

    def _draw(self, _w, cr):
        from .preview import hex_to_rgb
        w, h = self.get_allocated_width(), self.get_allocated_height()
        cr.set_source_rgb(1, 1, 1)
        cr.rectangle(0, 0, w, h)
        cr.fill()
        cr.set_source_rgb(0.72, 0.74, 0.78)
        cr.set_line_width(1)
        cr.move_to(24, round(h * 0.74) + 0.5)
        cr.line_to(w - 24, round(h * 0.74) + 0.5)
        cr.stroke()
        cr.set_source_rgb(*hex_to_rgb(self.colour))
        cr.set_line_cap(1)
        cr.set_line_join(1)
        for stroke in self.strokes:
            signatures.draw_stroke(cr, stroke)
        return False


class Maker(Gtk.Dialog):
    """A new signature: drawn, typed or from a picture."""

    def __init__(self, win):
        super().__init__(title="New signature", transient_for=win, modal=True)
        self.art, self.colour, self.typed, self.pictured = None, signatures.COLOURS[0][1], None, None
        self.watch, self.token = None, 0
        self.add_button("Cancel", Gtk.ResponseType.CANCEL)
        self.ok = self.add_button("Use it", Gtk.ResponseType.OK)
        kiteui.add_class(self.ok, "suggested-action")
        self.set_default_response(Gtk.ResponseType.OK)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.pack_start(kiteui.label("New signature", "kite-dialog-title"), False, False, 0)
        note = kiteui.label(WHAT, "kite-muted", wrap=True)
        note.set_max_width_chars(54)
        box.pack_start(note, False, False, 0)
        ways = [("draw", "Draw")] + ([("type", "Type")] if signatures.have_hand_font() else []) + [("picture", "Picture")]
        self.ways = kiteui.pill_group(ways, on_change=self._way)
        self.ways.set_halign(Gtk.Align.START)
        inks = [(c, name) for name, c in signatures.COLOURS]
        self.inks = kiteui.pill_group(inks, on_change=self._ink)
        box.pack_start(kiteui.Reflow(self.ways, self.inks), False, False, 0)
        self.stack = Gtk.Stack(hhomogeneous=True, vhomogeneous=True)       # (the dialog keeps its size)

        draw = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.pad = Pad(self._changed)
        self.clear = kiteui.pill_button("Clear")
        self.clear.connect("clicked", lambda *_: self.pad.clear())
        draw.pack_start(self._framed(self.pad), True, True, 0)
        hint = kiteui.label("Write with the mouse, a finger or a pen.", "kite-muted", wrap=True)
        draw.pack_start(kiteui.Reflow(hint, self.clear), False, False, 0)
        self.stack.add_named(draw, "draw")

        typed = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.name = Gtk.Entry(placeholder_text="Your name", activates_default=True, max_length=80)
        kiteui.add_class(self.name, "kite-field")
        self.name.connect("changed", self._named)
        self.name_view = preview(None, self.colour, 280, PAD_H - 40)
        typed.pack_start(self.name, False, False, 0)
        typed.pack_start(self._framed(self.name_view), True, True, 0)
        self.stack.add_named(typed, "type")

        picture = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.picture_view = preview(None, self.colour, 280, PAD_H - 56)
        self.said = kiteui.label("Sign on white paper with a dark pen, and take a picture of it in good light. The paper is "
                                 "taken away, only the ink stays.", "kite-muted", wrap=True)
        self.said.set_max_width_chars(50)
        choose = kiteui.pill_button("Choose a picture…", "document-open-symbolic")
        choose.connect("clicked", lambda *_: self._choose())
        photo = kiteui.pill_button("Take a photo…", "camera-photo-symbolic")
        photo.connect("clicked", lambda *_: self._camera())
        buttons = kiteui.Wrap()
        buttons.pack_start(choose)
        buttons.pack_start(photo)
        picture.pack_start(self._framed(self.picture_view), True, True, 0)
        picture.pack_start(self.said, False, False, 0)
        picture.pack_start(buttons, False, False, 0)
        self.stack.add_named(picture, "picture")
        for page in (draw, typed, picture):
            page.set_border_width(2)            # room for the frame of what has the focus
        box.pack_start(self.stack, True, True, 0)

        self.keep = Gtk.CheckButton()
        words = kiteui.label("Keep it for the next time. " + WHERE, wrap=True)
        words.set_max_width_chars(54)
        self.keep.add(words)
        self.keep.set_active(True)
        box.pack_start(self.keep, False, False, 0)
        area = self.get_content_area()
        area.set_border_width(20)
        # in a small window it scrolls rather than run past the screen's edge
        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_width=True, propagate_natural_height=True)
        scroller.set_max_content_height(max(260, (win.get_screen().get_height() if win.get_screen() else 768) - 140))
        scroller.add(box)
        area.pack_start(scroller, True, True, 0)
        kiteui.dialog_look(self)
        self.connect("destroy", lambda *_: self._stop_watching())
        self._changed()
        area.show_all()

    @staticmethod
    def _framed(widget):
        frame = Gtk.Box()
        kiteui.add_class(frame, "kite-sign-paper")
        frame.pack_start(widget, True, True, 0)
        return frame

    def _way(self, way):
        self.stack.set_visible_child_name(way)
        if way == "type":
            self.name.grab_focus()
        self._changed()

    def _ink(self, colour):
        self.colour = self.pad.colour = colour
        for view in (self.pad, self.name_view, self.picture_view):
            if view is not self.pad:
                view.colour = colour
            view.queue_draw()

    def _changed(self):
        way = self.ways.get_active_id()
        self.clear.set_sensitive(bool(self.pad.strokes))
        self.art = {"draw": lambda: signatures.from_strokes(self.pad.strokes), "type": lambda: self.typed,
                    "picture": lambda: self.pictured}[way]()
        self.ok.set_sensitive(self.art is not None)

    def _named(self, entry):
        self.typed = self.name_view.art = signatures.from_name(entry.get_text())
        self.name_view.queue_draw()
        self._changed()

    def _choose(self):
        dialog = Gtk.FileChooserDialog(title="Choose a picture", transient_for=self, action=Gtk.FileChooserAction.OPEN)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        kiteui.add_class(dialog.add_button("Open", Gtk.ResponseType.OK), "suggested-action")
        pictures = Gtk.FileFilter()
        pictures.set_name("Pictures")
        pictures.add_pixbuf_formats()
        dialog.add_filter(pictures)
        folder = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES)
        if folder:
            dialog.set_current_folder(folder)
        answer, path = dialog.run(), dialog.get_filename()
        dialog.destroy()
        if answer == Gtk.ResponseType.OK and path:
            self._load(path)

    def _camera(self):
        """Camera opens; the photo taken there comes here by itself."""
        folder = cameradata.special_dir(cameradata.PHOTO)
        try:
            os.makedirs(folder, exist_ok=True)
            info = Gio.DesktopAppInfo.new("kite-camera.desktop")
            if info is None:
                raise OSError("There is no Camera on this computer.")
            info.launch([], common.launch_context(self))
        except (OSError, GLib.Error) as e:
            self.said.set_text("Camera could not be opened: %s" % (getattr(e, "message", None) or getattr(e, "strerror", None) or e))
            return
        self.said.set_text("Take the photo in Camera, then come back here.")
        self._stop_watching()
        self.watch = Gio.File.new_for_path(folder).monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, None)
        self.watch.connect("changed", self._photo)

    def _photo(self, _monitor, file, other, event):
        kinds = Gio.FileMonitorEvent
        here = other if event == kinds.RENAMED else file
        if event in (kinds.RENAMED, kinds.MOVED_IN, kinds.CHANGES_DONE_HINT) and here is not None:
            path = here.get_path()
            if path.lower().endswith(cameradata.PHOTO_EXT) and not os.path.basename(path).startswith("."):
                self._load(path)

    def _stop_watching(self):
        if self.watch is not None:
            self.watch.cancel()
            self.watch = None

    def _load(self, path):
        self.token += 1
        token = self.token
        self.said.set_text("Looking for the signature…")

        def done(art):
            if token != self.token or not self.get_realized():
                return
            self.pictured = self.picture_view.art = art
            self.said.set_text("Only the ink is taken. Not right? Try more light, or a darker pen.")
            self.picture_view.queue_draw()
            self._changed()

        def failed(e):
            if token != self.token or not self.get_realized():
                return
            self.said.set_text(str(e) if isinstance(e, signatures.NoSignature) else "This picture cannot be opened.")
        kiteui.run_async(lambda: signatures.from_picture(path), done, failed)


def make(win, use):
    """Ask for a new signature, keep it when wanted, and USE(art, colour)."""
    dialog = Maker(win)
    answer = dialog.run()
    art, colour, keep = dialog.art, dialog.colour, dialog.keep.get_active()
    dialog.destroy()
    if answer != Gtk.ResponseType.OK or art is None:
        return
    if keep:
        try:
            signatures.save(art, colour)
        except OSError as e:
            kiteui.message(win, "The signature is not kept", "%s. It is put on the page all the same." % e.strerror, error=True)
    use(art, colour)
