"""KiteOS Paint: the window (GTK 3). Title bar with File, Edit and View and
Save, Undo, Redo (as Windows 11 Paint's), the ribbon, the text tool's bar,
the canvas and the status bar; opening, saving, printing, the clipboard and
the unsaved-changes question."""
import errno
import os
import tempfile

import cairo
import gi

gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango  # noqa: E402

import kiteprint  # noqa: E402
import kiteui  # noqa: E402

from kiteapps import common, imglist, keepinfo  # noqa: E402
from kitefiles import names  # noqa: E402

from . import canvas as canvas_mod  # noqa: E402
from . import core, dialogs, raster, ribbon  # noqa: E402

PRGNAME = "kite-paint"
DEFAULT_SIZE = (1120, 760)
LABELS_FROM = 480                   # px under the title bar from which the ribbon names its groups
NARROW_MENUS = 560                  # px: below this File, Edit and View fold into one menu


def settings_file():
    return core.settings_path(common.config_dir())


def load_settings():
    return core.clean_settings(common.load_json(settings_file()))


def writable_savers():
    return {f.get_name() for f in GdkPixbuf.Pixbuf.get_formats() if f.is_writable()}


def surface_from_pixbuf(pb):
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, pb.get_width(), pb.get_height())
    cr = cairo.Context(s)
    Gdk.cairo_set_source_pixbuf(cr, pb, 0, 0)
    cr.set_operator(cairo.OPERATOR_SOURCE)
    cr.paint()
    return s


def pixbuf_from_surface(surface):
    surface.flush()
    return Gdk.pixbuf_get_from_surface(surface, 0, 0, surface.get_width(), surface.get_height())


def load_picture(path):
    """The picture file PATH as a pixbuf (turned as its camera said). Runs
    off the main loop; raises GLib.Error or ValueError.

    Its size is read from the file's header first (get_file_info) and a
    picture over core.MAX_PIXELS is refused before anything is decoded: a
    small, highly compressed PNG can say 25000 x 25000, and decoding it in
    the app host would let the OOM killer take every hosted app with it."""
    info = GdkPixbuf.Pixbuf.get_file_info(path)
    fmt, width, height = info[0], info[1], info[2]
    if fmt is not None and width > 0 and height > 0 and not core.fits(width, height):
        raise ValueError(core.too_large(width, height))
    pb = GdkPixbuf.Pixbuf.new_from_file(path)
    if not core.fits(pb.get_width(), pb.get_height()):     # a header that said less than the file holds
        raise ValueError(core.too_large(pb.get_width(), pb.get_height()))
    if (pb.get_option("orientation") or "1") != "1":
        pb = pb.apply_embedded_orientation() or pb          # the unturned copy goes at once
    return pb


def write_picture(pb, path, fmt, quality, original=None):
    """Write PB to PATH through a file beside it, renamed into place once it is
    on the disk. A link stays one (what it leads to is written), and a file marked
    read-only stays as it is: the rename would not have asked."""
    path = os.path.realpath(path)
    if os.path.exists(path) and not os.access(path, os.W_OK):
        raise PermissionError(errno.EACCES, "The file is read-only. Save it under another name, or change that in its "
                              "Properties in Files.", path)
    folder = os.path.dirname(os.path.abspath(path)) or "."
    fd, tmp = tempfile.mkstemp(prefix=".kite-paint-", suffix=os.path.splitext(path)[1], dir=folder)
    os.close(fd)
    try:
        keys, values = core.saver_options(fmt, quality)
        # (the date, the camera and the colours' profile of the photo that was opened: kiteapps/keepinfo.py)
        keepinfo.save(pb, tmp, core.format_info(fmt)[3], keys, values, original, touched=True)
        try:
            os.chmod(tmp, os.stat(path).st_mode & 0o7777)
        except OSError:
            os.chmod(tmp, 0o644)
        with open(tmp, "rb") as f:
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _message(e):
    return getattr(e, "message", None) or getattr(e, "strerror", None) or str(e)


class PaintWindow(kiteui.Window):
    def __init__(self, app, settings):
        super().__init__(application=app, title="Untitled - Paint", default_size=DEFAULT_SIZE)
        self.set_icon_name(PRGNAME)
        self.s = settings
        self.path = None
        self.fmt = None
        self.slot = 1
        self.saving = False
        self.copying = None         # a large picture on its way to the clipboard
        self.close_after_save = False
        self.closing = False
        self.message_source = 0
        self.canvas = canvas_mod.Canvas(settings, notify=self._notified, ask=self._ask)

        self._build_header()
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.ribbon, self.builder = ribbon.build(self)
        self.ribbon_bar = Gtk.Box()
        kiteui.add_class(self.ribbon_bar, "kite-paint-ribbon-bar")
        self.ribbon_bar.pack_start(self.ribbon, True, True, 0)
        body.pack_start(self.ribbon_bar, False, False, 0)
        self.text_bar = self._build_text_bar()
        body.pack_start(self.text_bar, False, False, 0)
        body.pack_start(self.canvas, True, True, 0)
        self.status = self._build_status()
        body.pack_start(self.status, False, False, 0)
        self.add(body)
        self.labels_shown = None
        body.connect("size-allocate", self._allocated)      # (the window's own has its shadow in it)
        self.connect("delete-event", self._delete)
        self._actions()
        self.drag_dest_set(Gtk.DestDefaults.ALL, [], Gdk.DragAction.COPY)
        self.drag_dest_add_uri_targets()
        self.connect("drag-data-received", self._dropped)
        self.sync_ui()
        self._title()

    # ---------------------------------------------------------- title bar --
    def _menu_item(self, menu, text, callback, hint=None, check=None):
        if check is not None:
            item = Gtk.CheckMenuItem()
            item.set_active(check)
            item.kite_busy = False
            item.connect("toggled", lambda it: None if it.kite_busy else callback())
        else:
            item = Gtk.MenuItem()
            item.connect("activate", lambda *_: callback())
        row = Gtk.Box(spacing=16)
        row.pack_start(kiteui.short_words(kiteui.label(text), 48), True, True, 0)       # a recent picture's name
        if hint:
            row.pack_end(kiteui.label(hint, "kite-muted", "kite-menu-key"), False, False, 0)
        item.add(row)
        menu.append(item)
        return item

    def _menu(self):
        menu = Gtk.Menu()
        kiteui.add_class(menu, "kite-menu", "kite-context-menu")
        return menu

    def _file_menu(self, menu):
        self._menu_item(menu, "New", self.new_picture, "Ctrl+N")
        self._menu_item(menu, "Open…", self.open_dialog, "Ctrl+O")
        recent = self._menu_item(menu, "Recent", lambda: None)
        sub = self._menu()
        recent.set_submenu(sub)

        def fill_recent(*_):
            for child in sub.get_children():
                sub.remove(child)
            files = core.recent_files_shown(self.s["recent_files"])
            for p in files:
                self._menu_item(sub, names.base(p), lambda p=p: self.open_path(p))
            if not files:
                empty = self._menu_item(sub, "No recent pictures", lambda: None)
                empty.set_sensitive(False)
            sub.show_all()
        menu.connect("show", fill_recent)
        menu.append(Gtk.SeparatorMenuItem())
        self._menu_item(menu, "Save", self.save, "Ctrl+S")
        self._menu_item(menu, "Save as…", self.save_as, "F12")
        menu.append(Gtk.SeparatorMenuItem())
        self._menu_item(menu, "Print…", self.print_picture, "Ctrl+P")
        self._menu_item(menu, "Set as desktop background", self.set_wallpaper)
        self._menu_item(menu, "Image properties…", self.properties_dialog, "Ctrl+E")
        menu.append(Gtk.SeparatorMenuItem())
        self._menu_item(menu, "Close", self.close)

    def _edit_menu(self, menu):
        items = {}
        items["undo"] = self._menu_item(menu, "Undo", self.canvas.undo, "Ctrl+Z")
        items["redo"] = self._menu_item(menu, "Redo", self.canvas.redo, "Ctrl+Y")
        menu.append(Gtk.SeparatorMenuItem())
        items["cut"] = self._menu_item(menu, "Cut", self.cut, "Ctrl+X")
        items["copy"] = self._menu_item(menu, "Copy", self.copy, "Ctrl+C")
        self._menu_item(menu, "Paste", self.paste, "Ctrl+V")
        self._menu_item(menu, "Paste from…", self.paste_from)
        menu.append(Gtk.SeparatorMenuItem())
        self._menu_item(menu, "Select all", self.select_all, "Ctrl+A")
        items["delete"] = self._menu_item(menu, "Delete", self.delete_selection, "Delete")
        items["crop"] = self._menu_item(menu, "Crop to selection", self.crop, "Ctrl+Shift+X")

        def update(*_):
            c = self.canvas
            sel = c.region is not None or c.floating is not None
            items["undo"].set_sensitive(c.history.can_undo() or c.has_pending())
            items["redo"].set_sensitive(c.history.can_redo())
            for k in ("cut", "copy", "delete", "crop"):
                items[k].set_sensitive(sel)
        menu.connect("show", update)

    def _view_menu(self, menu):
        self._menu_item(menu, "Zoom in", lambda: self.canvas.zoom_in(), "Ctrl+Plus")
        self._menu_item(menu, "Zoom out", lambda: self.canvas.zoom_out(), "Ctrl+Minus")
        self._menu_item(menu, "Actual size (100%)", lambda: self.canvas.set_zoom(1.0), "Ctrl+1")
        self._menu_item(menu, "Fit to window", lambda: self.canvas.fit(enlarge=True), "Ctrl+0")
        menu.append(Gtk.SeparatorMenuItem())
        checks = {}
        checks["rulers"] = self._menu_item(menu, "Rulers", lambda: self.toggle_view("rulers"), "Ctrl+R",
                                           check=self.s["rulers"])
        checks["grid"] = self._menu_item(menu, "Gridlines", lambda: self.toggle_view("grid"), "Ctrl+G",
                                         check=self.s["grid"])
        checks["status_bar"] = self._menu_item(menu, "Status bar", lambda: self.toggle_view("status_bar"),
                                               check=self.s["status_bar"])
        menu.append(Gtk.SeparatorMenuItem())
        self._menu_item(menu, "Full screen", self.toggle_fullscreen, "F11")

        def update(*_):
            for key, item in checks.items():
                item.kite_busy = True
                item.set_active(self.s[key])
                item.kite_busy = False
        menu.connect("show", update)

    def _menu_button(self, label, fill):
        b = Gtk.MenuButton()
        b.add(Gtk.Label(label=label))
        kiteui.add_class(b, "kite-paint-menu-button", "flat")
        menu = self._menu()
        fill(menu)
        menu.show_all()
        b.set_popup(menu)
        b.set_valign(Gtk.Align.CENTER)
        return b

    def _build_header(self):
        """File, Edit and View, then Save, Undo and Redo, as Windows 11 Paint's
        title bar; narrower, the three menus fold into one, and narrower
        still Save goes (it is in the File menu and on Ctrl+S)."""
        self.undo_buttons, self.redo_buttons = [], []

        def actions(save=True):
            box = Gtk.Box(spacing=0)
            if save:
                b = kiteui.round_button("document-save-symbolic", "Save (Ctrl+S)")
                b.connect("clicked", lambda *_: self.save())
                box.pack_start(b, False, False, 0)
            u = kiteui.round_button("edit-undo-symbolic", "Undo (Ctrl+Z)")
            u.connect("clicked", lambda *_: (self.canvas.undo(), self.sync_ui()))
            r = kiteui.round_button("edit-redo-symbolic", "Redo (Ctrl+Y)")
            r.connect("clicked", lambda *_: (self.canvas.redo(), self.sync_ui()))
            box.pack_start(u, False, False, 0)
            box.pack_start(r, False, False, 0)
            self.undo_buttons.append(u)
            self.redo_buttons.append(r)
            return box

        def menu_words():
            box = Gtk.Box(spacing=0)
            for label, fill in (("File", self._file_menu), ("Edit", self._edit_menu), ("View", self._view_menu)):
                box.pack_start(self._menu_button(label, fill), False, False, 0)
            return box

        def menu_one():
            b = Gtk.MenuButton()
            b.add(kiteui.icon_image("open-menu-symbolic"))
            kiteui.add_class(b, "kite-round", "flat")
            b.set_tooltip_text("Menu")
            b.set_valign(Gtk.Align.CENTER)
            top = self._menu()
            for label, fill in (("File", self._file_menu), ("Edit", self._edit_menu), ("View", self._view_menu)):
                item = Gtk.MenuItem(label=label)
                sub = self._menu()
                fill(sub)
                item.set_submenu(sub)
                top.append(item)
            top.show_all()
            b.set_popup(top)
            return b

        variants = []
        for words, save in ((True, True), (False, True), (False, False)):
            row = Gtk.Box(spacing=4)
            row.pack_start(menu_words() if words else menu_one(), False, False, 0)
            row.pack_start(actions(save), False, False, 0)
            variants.append(row)
        self.menus = kiteui.Squeezer(*variants)
        self.header.pack_start(self.menus)

    # ------------------------------------------------------------ text bar --
    def _build_text_bar(self):
        bar = kiteui.Wrap(spacing=6, line_spacing=4)
        families = sorted({f.get_name() for f in self.get_pango_context().list_families()}, key=str.lower)
        self.font_combo = Gtk.ComboBoxText()
        for name in families:
            self.font_combo.append(name, name)
        if self.s["font"] not in families:
            self.font_combo.prepend(self.s["font"], self.s["font"])
        self.font_combo.set_active_id(self.s["font"])
        self.font_combo.set_tooltip_text("Font")
        self.font_combo.set_wrap_width(1)
        self.font_combo.connect("changed", lambda c: self.set_option("font", c.get_active_id() or "Sans"))
        cell = self.font_combo.get_cells()[0] if self.font_combo.get_cells() else None
        if cell is not None:
            cell.set_property("ellipsize", Pango.EllipsizeMode.END)
            cell.set_property("width-chars", 16)
        self.size_combo = Gtk.ComboBoxText.new_with_entry()
        for n in core.FONT_SIZES:
            self.size_combo.append(str(n), str(n))
        self.size_combo.get_child().set_text(str(self.s["font_size"]))
        self.size_combo.get_child().set_width_chars(3)
        self.size_combo.set_tooltip_text("Font size")
        self.size_combo.connect("changed", self._font_size_changed)
        self.text_toggles = {}
        bar.pack_start(self.font_combo)
        bar.pack_start(self.size_combo)
        for key, icon_name, tip in (("bold", "format-text-bold-symbolic", "Bold (Ctrl+B)"),
                                    ("italic", "format-text-italic-symbolic", "Italic (Ctrl+I)"),
                                    ("underline", "format-text-underline-symbolic", "Underline (Ctrl+U)")):
            b = kiteui.round_button(icon_name, tip, toggle=True)
            b.set_active(self.s[key])
            b.connect("toggled", lambda btn, k=key: None if self.builder.busy else self.set_option(k, btn.get_active()))
            self.text_toggles[key] = b
            bar.pack_start(b)
        fill = Gtk.CheckButton(label="Fill background")
        fill.set_active(self.s["text_fill"])
        fill.connect("toggled", lambda b: None if self.builder.busy else self.set_option("text_fill", b.get_active()))
        self.text_toggles["text_fill"] = fill
        bar.pack_start(fill)
        for child in bar.get_children():
            child.show_all()
        bar.show()
        # kiteui.Wrap has no CSS padding of its own: the band round it does
        band = Gtk.Box()
        kiteui.add_class(band, "kite-paint-text-bar")
        bar.set_margin_start(10)
        bar.set_margin_end(10)
        bar.set_margin_top(4)
        bar.set_margin_bottom(4)
        band.pack_start(bar, True, True, 0)
        band.set_no_show_all(True)
        return band

    def _font_size_changed(self, combo):
        if self.builder.busy:
            return
        text = combo.get_child().get_text().strip()
        try:
            n = int(float(text))
        except ValueError:
            return
        if 1 <= n <= 999:
            self.set_option("font_size", n)

    # ---------------------------------------------------------- status bar --
    def _build_status(self):
        bar = Gtk.Box(spacing=14)
        kiteui.add_class(bar, "kite-paint-status")

        def item(icon_name):
            box = Gtk.Box(spacing=5)
            box.pack_start(kiteui.icon_image(icon_name), False, False, 0)
            lab = kiteui.label("", "kite-paint-status-text")
            box.pack_start(lab, False, False, 0)
            return box, lab
        self.pos_box, self.pos_label = item("input-mouse-symbolic")
        self.sel_box, self.sel_label = item("kite-paint-select-symbolic")
        self.size_box, self.size_label = item("image-x-generic-symbolic")
        self.note = kiteui.label("", "kite-muted", ellipsize=True)
        for b in (self.pos_box, self.sel_box, self.size_box):
            b.set_no_show_all(True)
            for c in b.get_children():
                c.show()
            bar.pack_start(b, False, False, 0)
        bar.pack_start(self.note, True, True, 0)
        # the zoom: − slider + and the percentage; in a narrow window only the percentage
        self.zoom_label = Gtk.MenuButton()
        self.zoom_text = Gtk.Label(label="100%")
        self.zoom_label.add(self.zoom_text)
        kiteui.add_class(self.zoom_label, "kite-paint-zoom-label", "flat")
        self.zoom_label.set_tooltip_text("Zoom")
        zmenu = self._menu()
        for z in reversed(core.ZOOM_STEPS):
            self._menu_item(zmenu, core.zoom_label(z), lambda z=z: self.canvas.set_zoom(z))
        zmenu.append(Gtk.SeparatorMenuItem())
        self._menu_item(zmenu, "Fit to window", lambda: self.canvas.fit(enlarge=True), "Ctrl+0")
        zmenu.show_all()
        self.zoom_label.set_popup(zmenu)
        slider_box = Gtk.Box(spacing=2)
        minus = kiteui.round_button("zoom-out-symbolic", "Zoom out", compact=True)
        minus.connect("clicked", lambda *_: self.canvas.zoom_out())
        plus = kiteui.round_button("zoom-in-symbolic", "Zoom in", compact=True)
        plus.connect("clicked", lambda *_: self.canvas.zoom_in())
        self.zoom_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, 0.001)
        self.zoom_scale.set_draw_value(False)
        self.zoom_scale.get_accessible().set_name("Zoom")
        self.zoom_scale.set_size_request(120, -1)
        self.zoom_scale.connect("value-changed", self._zoom_slid)
        slider_box.pack_start(minus, False, False, 0)
        slider_box.pack_start(self.zoom_scale, False, False, 0)
        slider_box.pack_start(plus, False, False, 0)
        self.zoom_squeeze = kiteui.Squeezer(slider_box, Gtk.Box())
        right = Gtk.Box(spacing=4)
        right.pack_start(self.zoom_squeeze, False, False, 0)
        right.pack_start(self.zoom_label, False, False, 0)
        bar.pack_end(right, False, False, 0)
        return bar

    def _zoom_slid(self, scale):
        if self.builder.busy:
            return
        self.canvas.set_zoom(core.slider_to_zoom(scale.get_value()))

    def say(self, text):
        """A short note in the status bar, gone at the next change."""
        self.note.set_text(text or "")

    def _status(self):
        c = self.canvas
        pos = c.pointer_image
        op = c.op or {}
        if op.get("kind") == "canvas":
            self.size_label.set_text("%d × %d px" % op["size"])
        else:
            self.size_label.set_text("%d × %d px" % (c.width, c.height))
        self.size_box.show()
        self.pos_label.set_text("%d, %d px" % pos if pos else "")
        self.pos_box.set_visible(pos is not None)
        sel = c.selection_rect()
        self.sel_label.set_text("%d × %d px" % (sel[2], sel[3]) if sel else "")
        self.sel_box.set_visible(bool(sel))

    # -------------------------------------------------------------- state --
    def sync_ui(self):
        c = self.canvas
        self.builder.sync()
        self.builder.busy = True
        try:
            self.text_bar.set_visible(c.tool == "text")
            for key, b in self.text_toggles.items():
                b.set_active(self.s[key])
            if self.font_combo.get_active_id() != self.s["font"]:
                self.font_combo.set_active_id(self.s["font"])
            entry = self.size_combo.get_child()
            if not entry.has_focus() and entry.get_text() != str(self.s["font_size"]):
                entry.set_text(str(self.s["font_size"]))
            self.zoom_scale.set_value(core.zoom_to_slider(c.zoom))
        finally:
            self.builder.busy = False
        self.zoom_text.set_text(core.zoom_label(c.zoom))
        for b in self.undo_buttons:
            b.set_sensitive(c.history.can_undo() or c.has_pending())
        for b in self.redo_buttons:
            b.set_sensitive(c.history.can_redo())
        self.status.set_visible(self.s["status_bar"])
        self._status()

    def _notified(self, what):
        if isinstance(what, tuple) and what[0] == "menu":
            self._selection_menu(what[1])
            return
        if what == "position":
            self._status()
            return
        if what == "picture":
            self.say("")
            self._title()
        if what == "colours":
            self._remember_colour(self.s["primary"])
            self.save_settings()
        self.sync_ui()

    def _ask(self, question):
        if question == "enlarge":
            return dialogs.ask_enlarge(self)
        return False

    def _title(self):
        self.set_title(core.title_for(self.path, self.canvas.dirty()))
        self.header.set_title(core.title_for(self.path, self.canvas.dirty()))

    def save_settings(self):
        try:
            common.save_json(settings_file(), self.s)
        except OSError:
            pass

    def _allocated(self, _w, alloc):
        shown = alloc.height >= LABELS_FROM
        if shown != self.labels_shown:
            self.labels_shown = shown
            GLib.idle_add(lambda: (ribbon.set_labels(self.ribbon, shown), False)[1])

    # ----------------------------------------------------------- commands --
    def choose_tool(self, tool):
        self.canvas.set_tool(tool)
        self.canvas.area.grab_focus()
        self.sync_ui()

    def choose_brush(self, kind):
        self.s["brush"] = kind
        self.save_settings()
        self.choose_tool("brush")

    def choose_shape(self, kind):
        self.s["shape"] = kind
        self.save_settings()
        if self.canvas.shape is not None:
            self.canvas.commit_shape()
        self.choose_tool("shape")

    def set_select_mode(self, mode):
        self.canvas.select_mode = mode
        self.choose_tool("select")

    def set_size(self, key, value):
        self.s["sizes"][key] = int(value)
        self.canvas.restyle()
        self.save_settings()

    def set_option(self, key, value):
        if key == "slot":
            self.slot = value
            self.sync_ui()
            return
        self.s[key] = value
        self.canvas.restyle()
        self.save_settings()
        self.sync_ui()

    def toggle_transparent(self):
        self.s["transparent_selection"] = not self.s["transparent_selection"]
        self.canvas.area.queue_draw()
        self.save_settings()
        self.sync_ui()

    def choose_colour(self, colour, button=1):
        key = "secondary" if button == 3 or (button == 1 and self.slot == 2) else "primary"
        self.s[key] = colour
        self.canvas.restyle()
        self.save_settings()
        self.sync_ui()

    def _remember_colour(self, colour):
        self.s["recent_colours"] = core.push_recent(self.s["recent_colours"], colour)

    def edit_colours(self):
        key = "primary" if self.slot == 1 else "secondary"
        colour = dialogs.edit_colours(self, self.s[key], self.s["recent_colours"])
        if not colour:
            return
        self.s[key] = colour
        if colour not in self.s["custom"] and colour not in (c for _n, c in core.PALETTE):
            self.s["custom"] = ([c for c in self.s["custom"] if c != colour] + [colour])[-core.CUSTOM_SLOTS:]
        self._remember_colour(colour)
        self.canvas.restyle()
        self.save_settings()
        self.sync_ui()

    def toggle_view(self, key):
        self.s[key] = not self.s[key]
        self.save_settings()
        self.canvas._layout()
        self.canvas.area.queue_draw()
        self.sync_ui()

    def toggle_fullscreen(self):
        win = self.get_window()
        if win is not None and win.get_state() & Gdk.WindowState.FULLSCREEN:
            self.unfullscreen()
        else:
            self.fullscreen()

    def select_all(self):
        self.canvas.select_all()
        self.sync_ui()

    def invert_selection(self):
        self.canvas.invert_selection()

    def delete_selection(self):
        self.canvas.delete_selection()

    def crop(self):
        self.canvas.crop()
        self.sync_ui()

    def resize_dialog(self):
        c = self.canvas
        c.commit_text()
        c.commit_shape()
        w, h = c.target_size()
        sel = c.floating is not None or c.region is not None
        out = dialogs.resize_and_skew(self, w, h, sel)
        if out:
            nw, nh, ax, ay = out
            result = core.skew_size(nw, nh, ax, ay)
            if not core.fits(*result):      # the selection's new pixels too: a surface of that size is made
                kiteui.message(self, "That is too large", core.too_large(*result), error=True)
                return
            c.resize_skew(nw, nh, ax, ay)

    def properties_dialog(self):
        c = self.canvas
        out = dialogs.image_properties(self, c.width, c.height)
        if out:
            c.set_canvas_size(*out)

    def _selection_menu(self, event):
        c = self.canvas
        sel = c.region is not None or c.floating is not None
        kiteui.popup_menu(c.area, event, [
            ("Cut", self.cut, sel, "edit-cut-symbolic", "Ctrl+X"),
            ("Copy", self.copy, sel, "edit-copy-symbolic", "Ctrl+C"),
            ("Paste", self.paste, True, "edit-paste-symbolic", "Ctrl+V"),
            None,
            ("Select all", self.select_all, True, "edit-select-all-symbolic", "Ctrl+A"),
            ("Invert selection", self.invert_selection, c.region is not None, None),
            ("Delete", self.delete_selection, sel, "edit-delete-symbolic", "Delete"),
            ("Crop to selection", self.crop, sel, "kite-paint-crop-symbolic", "Ctrl+Shift+X"),
            None,
            ("Rotate right 90°", lambda: c.rotate(90), True, "object-rotate-right-symbolic"),
            ("Flip horizontal", lambda: c.flip(True), True, "object-flip-horizontal-symbolic"),
            ("Resize and skew…", self.resize_dialog, True, "kite-paint-resize-symbolic", "Ctrl+W")])

    # ----------------------------------------------------------- clipboard --
    def _clipboard(self):
        return Gtk.Clipboard.get_for_display(self.get_display(), Gdk.SELECTION_CLIPBOARD)

    def _to_clipboard(self, pixels, own):
        """A large picture is made ready on a thread; paste() here does not wait for it. OWN: PIXELS were made for this
        and nobody draws on them (another copy of 24 megapixels takes 0.1 s)."""
        if not common.is_large(pixels.get_width(), pixels.get_height()):
            self.copying = None
            common.copy_now(pixbuf_from_surface(pixels))
            return
        pixels = self.copying = pixels if own else raster.copy_surface(pixels)

        def over(_error=None):
            if self.copying is pixels:
                self.copying = None
        common.copy_picture(lambda: pixbuf_from_surface(pixels), over, over)

    def copy(self):
        own = self.canvas.floating is None      # else they are the floating selection's, which goes on being changed
        pixels = self.canvas.selected_pixels()
        if pixels is None:
            return False
        self._to_clipboard(pixels, own)
        self.say("Copied %d × %d px" % (pixels.get_width(), pixels.get_height()))
        return True

    def cut(self):
        own = self.canvas.floating is None
        pixels = self.canvas.cut()
        if pixels is None:
            return False
        self._to_clipboard(pixels, own)
        self.sync_ui()
        return True

    def paste(self):
        """A picture on the clipboard (a screenshot, a copied picture), else
        a picture file copied in Files."""
        clip = self._clipboard()

        def got_image(_clip, pb):
            if pb is not None:
                if not core.fits(pb.get_width(), pb.get_height()):
                    kiteui.message(self, "The picture on the clipboard is too large",
                                   core.too_large(pb.get_width(), pb.get_height()), error=True)
                    return
                self.paste_surface(surface_from_pixbuf(pb))
                return
            clip.request_uris(got_uris)

        def got_uris(_clip, uris):
            paths = [Gio.File.new_for_uri(u).get_path() for u in (uris or [])]
            paths = [p for p in paths if p and imglist.is_image_name(p)]
            if paths:
                self._load_then(paths[0], self.paste_surface)
            else:
                self.say("The clipboard has no picture")
        if self.copying is not None:            # copied here a moment ago, on its way to the clipboard
            self.paste_surface(raster.copy_surface(self.copying))
            return
        clip.request_image(got_image)

    def paste_surface(self, surface):
        result = self.canvas.paste(surface)
        if result == "refuse":
            kiteui.message(self, "That picture is too large to paste",
                           core.too_large(surface.get_width(), surface.get_height()), error=True)
        elif result == "no-room":
            self.say("Pasted; the canvas cannot grow to %d × %d on this computer" % (
                max(surface.get_width(), self.canvas.width), max(surface.get_height(), self.canvas.height)))
        self.sync_ui()

    def paste_from(self):
        path = self._choose_file("Paste from")
        if path:
            self._load_then(path, self.paste_surface)

    # ----------------------------------------------------------- files --
    def _choose_file(self, title):
        dialog = Gtk.FileChooserDialog(title=title, transient_for=self, action=Gtk.FileChooserAction.OPEN)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        kiteui.add_class(dialog.add_button("Open", Gtk.ResponseType.OK), "suggested-action")
        pics = Gtk.FileFilter()
        pics.set_name("Pictures")
        pics.add_pixbuf_formats()
        dialog.add_filter(pics)
        folder = os.path.dirname(self.path) if self.path else self.s["last_folder"] or GLib.get_user_special_dir(
            GLib.UserDirectory.DIRECTORY_PICTURES)
        if folder and os.path.isdir(folder):
            dialog.set_current_folder(folder)
        answer = dialog.run()
        path = dialog.get_filename()
        dialog.destroy()
        return path if answer == Gtk.ResponseType.OK else None

    def _load_then(self, path, then):
        self.say("Opening %s…" % names.base(path))

        def done(pb):
            self.say("")
            then(surface_from_pixbuf(pb))

        def failed(e):
            self.say("")
            kiteui.message(self, "Paint cannot read “%s”" % names.base(path), _message(e), error=True)
            return False
        kiteui.run_async(lambda: load_picture(path), done, failed)

    def pristine(self):
        """A new window nobody has drawn in yet (a file opened from Files may use it)."""
        return self.path is None and not self.canvas.dirty() and not self.canvas.history.can_undo()

    def confirm_leave(self, then):
        """Ask about unsaved changes, then THEN() unless the person stayed."""
        self.canvas.commit_pending()
        dirty = self.canvas.dirty()
        answer = dialogs.ask_save(self, names.base(self.path) if self.path else "Untitled") if dirty else None
        choice = core.close_choice(dirty, answer)
        if choice == "go":
            then()
        elif choice == "save":
            self.save(then=then)

    def new_picture(self):
        def go():
            self.path, self.fmt = None, None
            self.canvas.set_picture(raster.new_surface(*core.DEFAULT_SIZE, colour="#FFFFFF"))
            self._title()
            self.sync_ui()
        self.confirm_leave(go)

    def open_dialog(self):
        def go():
            path = self._choose_file("Open")
            if path:
                self.open_path(path, asked=True)
        self.confirm_leave(go)

    def open_path(self, path, asked=False):
        def go():
            def loaded(surface):
                self.path = os.path.abspath(path)
                self.fmt = core.format_of_path(path)
                self.canvas.set_picture(surface)
                self.s["recent_files"] = core.push_recent_file(self.s["recent_files"], self.path)
                self.s["last_folder"] = os.path.dirname(self.path)
                self.save_settings()
                self._title()
                self.sync_ui()
            self._load_then(path, loaded)
        if asked:
            go()
        else:
            self.confirm_leave(go)

    def _dropped(self, _w, ctx, _x, _y, data, _info, time):
        paths = [Gio.File.new_for_uri(u).get_path() for u in data.get_uris() or []]
        paths = [p for p in paths if p and os.path.isfile(p)]
        Gtk.drag_finish(ctx, bool(paths), False, time)
        if paths:
            GLib.idle_add(lambda: (self.open_path(paths[0]), False)[1])

    def save(self, then=None):
        self.canvas.commit_pending()
        writable = writable_savers()
        fmt = self.fmt or core.format_of_path(self.path or "")
        if not self.path or fmt not in core.writable_formats(writable):
            return self.save_as(then=then)
        self._write(self.path, fmt, then)
        return True

    def save_as(self, then=None):
        self.canvas.commit_pending()
        formats = core.writable_formats(writable_savers())
        dialog = Gtk.FileChooserDialog(title="Save as", transient_for=self, action=Gtk.FileChooserAction.SAVE)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        kiteui.add_class(dialog.add_button("Save", Gtk.ResponseType.OK), "suggested-action")
        dialog.set_do_overwrite_confirmation(True)
        folder = os.path.dirname(self.path) if self.path else self.s["last_folder"] or GLib.get_user_special_dir(
            GLib.UserDirectory.DIRECTORY_PICTURES)
        if folder and os.path.isdir(folder):
            dialog.set_current_folder(folder)
        fmt = self.fmt if self.fmt in formats else "png"
        base = os.path.basename(self.path) if self.path else "Untitled.png"
        dialog.set_current_name(core.with_extension(base, fmt))
        extra = Gtk.Box(spacing=12)
        extra.pack_start(kiteui.label("Save as type"), False, False, 0)
        combo = Gtk.ComboBoxText()
        for f in formats:
            info = core.format_info(f)
            combo.append(f, "%s (%s)" % (info[1], ", ".join("*" + e for e in info[2][:2])))
        combo.set_active_id(fmt)
        extra.pack_start(combo, False, False, 0)
        qlabel = kiteui.label("Quality")
        quality = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 10, 100, 1)
        quality.set_size_request(140, -1)
        quality.set_value(self.s["jpeg_quality"])
        quality.set_value_pos(Gtk.PositionType.RIGHT)
        extra.pack_start(qlabel, False, False, 0)
        extra.pack_start(quality, False, False, 0)
        extra.show_all()

        def format_changed(*_):
            f = combo.get_active_id()
            lossy = core.format_info(f)[5]
            qlabel.set_visible(lossy)
            quality.set_visible(lossy)
            dialog.set_current_name(core.with_extension(dialog.get_current_name() or base, f))
        combo.connect("changed", format_changed)
        format_changed()
        dialog.set_extra_widget(extra)
        answer = dialog.run()
        target, fmt, q = dialog.get_filename(), combo.get_active_id(), int(quality.get_value())
        dialog.destroy()
        if answer != Gtk.ResponseType.OK or not target:
            return False
        typed = core.format_of_path(target)
        if typed in formats:
            fmt = typed                 # a name typed with another known extension wins, as Windows
        asked, target = target, core.with_extension(target, fmt)
        if not kiteui.confirm_replace(self, asked, target):
            return False
        self.s["jpeg_quality"] = q
        self._write(target, fmt, then, rename=True)
        return True

    def _write(self, path, fmt, then=None, rename=False):
        c = self.canvas
        problem = core.save_problem(fmt, c.width, c.height)
        if problem:
            kiteui.message(self, "Paint cannot save this as %s" % core.format_info(fmt)[1], problem, error=True)
            return
        if self.saving:
            return
        surface = c.surface
        flatten = core.needs_flatten(fmt) and raster.has_transparency(surface)
        available = core.mem_info("MemAvailable")
        if not core.save_has_room(c.width, c.height, flatten, available):
            kiteui.message(self, "Not enough memory to save now",
                           "Saving this picture needs about %d MB more. Close other apps and try again."
                           % (core.save_extra_bytes(c.width, c.height, flatten) // 1000000), error=True)
            return
        # the picture as it is now; it goes on to the encoder as a pixbuf, which is made on the thread as well (0.2 s
        # for 12 MP) unless there is no room for both
        if flatten:
            now = [raster.flatten(surface)]
        elif core.save_has_room(c.width, c.height, True, available):
            now = [raster.copy_surface(surface)]
        else:
            now = [pixbuf_from_surface(surface)]

        def work():
            pb = now.pop()
            if isinstance(pb, cairo.Surface):
                pb = pixbuf_from_surface(pb)
            write_picture(pb, path, fmt, quality, original)
        original = self.path if self.path and os.path.isfile(self.path) else None
        token = c.history.token()
        quality = self.s["jpeg_quality"]
        self.saving = True
        self.say("Saving…")

        def done(_result):
            self.saving = False
            self.say("Saved")
            if rename:
                self.path, self.fmt = os.path.abspath(path), fmt
            c.saved.mark(token)
            self.s["recent_files"] = core.push_recent_file(self.s["recent_files"], path)
            self.s["last_folder"] = os.path.dirname(os.path.abspath(path))
            self.save_settings()
            self._title()
            if then:
                then()
            if self.close_after_save:
                self.close_after_save = False
                self.close()                    # it asks when something was drawn while it saved

        def failed(e):
            self.saving = False
            self.close_after_save = False
            self.say("")
            kiteui.message(self, "Paint could not save “%s”" % names.base(path), _message(e), error=True)
            return False
        kiteui.run_async(work, done, failed)

    def set_wallpaper(self):
        def go():
            if not self.path:
                return
            try:
                imglist.set_wallpaper(self.path)
            except OSError as e:
                kiteui.message(self, "Could not set the desktop background", _message(e), error=True)
                return
            self.say("Set as desktop background")
        self.canvas.commit_pending()
        if self.path and not self.canvas.dirty():
            go()
            return
        if kiteui.confirm(self, "Save the picture first?",
                          "The desktop background is a saved picture.", ok="Save"):
            self.save(then=go)

    def print_picture(self, export=None):
        """At its own size, 96 pixels an inch, unless it does not fit the page (EXPORT: write a PDF there
        instead, without a dialog: the tests)."""
        self.canvas.commit_pending()
        shown = self.canvas.surface
        w, h = shown.get_width(), shown.get_height()
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)         # a copy: painting goes on meanwhile
        cr = cairo.Context(surface)
        cr.set_source_surface(shown, 0, 0)
        cr.paint()
        surface.flush()

        def draw(cr, _n, _chosen):
            cr.scale(72 / 96.0, 72 / 96.0)
            cr.set_source_surface(surface, 0, 0)
            cr.paint()
        kiteprint.pages(self, names.base(self.path) if self.path else "Untitled", [(w * 72 / 96.0, h * 72 / 96.0)], draw,
                        export=export, said=self.say, tab="Picture")

    # ------------------------------------------------------------- closing --
    def _delete(self, *_):
        if self.closing:
            return False
        if self.saving:
            # closed while a save runs: close when it is done (not silently nothing)
            self.close_after_save = True
            self.say("Saving… the window closes when it is done")
            return True
        self.canvas.commit_pending()
        if not self.canvas.dirty():
            return False

        def go():
            self.closing = True
            self.destroy()
        self.confirm_leave(go)
        return True

    # ------------------------------------------------------------- actions --
    ACTIONS = (("new", "new_picture"), ("open", "open_dialog"), ("save", "save"), ("save-as", "save_as"),
               ("print", "print_picture"), ("properties", "properties_dialog"),
               ("undo", "undo"), ("redo", "redo"), ("cut", "cut"), ("copy", "copy"), ("paste", "paste"),
               ("select-all", "select_all"), ("delete", "delete_selection"), ("crop", "crop"),
               ("resize", "resize_dialog"), ("zoom-in", "zoom_in"), ("zoom-out", "zoom_out"),
               ("zoom-100", "zoom_100"), ("zoom-fit", "zoom_fit"), ("rulers", "rulers"), ("grid", "grid"),
               ("fullscreen", "toggle_fullscreen"), ("bold", "bold"), ("italic", "italic"),
               ("underline", "underline"))

    def _actions(self):
        extra = {"undo": self.canvas.undo, "redo": self.canvas.redo, "zoom_in": lambda: self.canvas.zoom_in(),
                 "zoom_out": lambda: self.canvas.zoom_out(), "zoom_100": lambda: self.canvas.set_zoom(1.0),
                 "zoom_fit": lambda: self.canvas.fit(enlarge=True), "rulers": lambda: self.toggle_view("rulers"),
                 "grid": lambda: self.toggle_view("grid"),
                 "bold": lambda: self.set_option("bold", not self.s["bold"]),
                 "italic": lambda: self.set_option("italic", not self.s["italic"]),
                 "underline": lambda: self.set_option("underline", not self.s["underline"])}
        for name, method in self.ACTIONS:
            fn = extra.get(method) or getattr(self, method)
            a = Gio.SimpleAction.new(name, None)
            a.connect("activate", lambda _a, _p, f=fn: (f(), self.sync_ui()))
            self.add_action(a)

    ACCELS = {"new": ["<Primary>n"], "open": ["<Primary>o"], "save": ["<Primary>s"],
              "save-as": ["F12", "<Primary><Shift>s"], "print": ["<Primary>p"], "properties": ["<Primary>e"],
              "undo": ["<Primary>z"], "redo": ["<Primary>y", "<Primary><Shift>z"], "cut": ["<Primary>x"],
              "copy": ["<Primary>c"], "paste": ["<Primary>v"], "select-all": ["<Primary>a"],
              "delete": ["Delete"], "crop": ["<Primary><Shift>x"], "resize": ["<Primary>w"],
              "zoom-in": ["<Primary>plus", "<Primary>equal", "<Primary>KP_Add", "<Primary>Page_Up"],
              "zoom-out": ["<Primary>minus", "<Primary>KP_Subtract", "<Primary>Page_Down"],
              "zoom-100": ["<Primary>1"], "zoom-fit": ["<Primary>0"], "rulers": ["<Primary>r"],
              "grid": ["<Primary>g"], "fullscreen": ["F11"], "bold": ["<Primary>b"], "italic": ["<Primary>i"],
              "underline": ["<Primary>u"]}

    def do_key_press_event(self, event):
        """While a text box has the keys, they are its own first (Delete,
        Ctrl+C, Ctrl+A, arrows); Paint's shortcuts take only what it does not use."""
        focus = self.get_focus()
        if isinstance(focus, (Gtk.TextView, Gtk.Entry)):
            if self.propagate_key_event(event):
                return True
            if self.activate_key(event):
                return True
            return False
        return Gtk.ApplicationWindow.do_key_press_event(self, event)
