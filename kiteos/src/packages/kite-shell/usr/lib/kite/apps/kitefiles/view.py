"""The folder view: one list of entries shown in one of Windows Explorer's
layouts: Extra large, Large and Medium icons (an icon grid at three sizes),
List (small icons with the name beside them, in rows), Details (columns:
name, size, type, modified) and Tiles (a middle-sized icon with the name,
type and size beside it). Compact view draws every layout with less room
round each item; file name extensions can be left out of the names shown.
All read the same Gtk.ListStore through a filter for type-to-filter. Folders load asynchronously in batches through Gio, the store
fills in chunks on idle, pictures get thumbnails from one short-lived worker
thread, and a Gio.FileMonitor watches the view's folder only."""
import os
import threading
import time

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, GObject, Gtk, Pango  # noqa: E402

import kitepic  # noqa: E402
import kitetouch  # noqa: E402
import kiteui  # noqa: E402

from . import dragging, hug, names, places, search, thumbs  # noqa: E402
from .grid import Grid  # noqa: E402

(COL_NAME, COL_SHORT, COL_PATH, COL_PIX, COL_SMALL, COL_SIZE, COL_TYPE, COL_DATE, COL_IS_DIR,
 COL_BRIGHT) = range(10)    # COL_BRIGHT: False for an item that is cut (drawn faded until pasted)
MODES = ("xlarge", "large", "icons", "list", "details", "tiles")
LEGACY_MODES = {"grid": "icons"}          # round one saved "grid" and "list" (= details)
# Grid sizes per layout: (icon, thumbnail, item width). Extra large stops at
# 192 px pictures (Windows: 256): a folder of photos keeps ~150 KB a picture
# (THUMB_DENSITY makes that ~260 KB on a scaled screen).
GRID_SIZES = {"xlarge": (144, 192, 212), "large": (96, 128, 136), "icons": (64, 88, 100)}
TILE_ICON = 48            # Tiles: the picture beside the name, type and size
TILE_WIDTH = 256
# Compact view (Windows' option of the same name): the room round an item,
# (normal, compact), for the grid, List and Tiles.
PADDING = {"grid": (6, 2), "list": (3, 1), "tiles": (6, 2)}
GRID_ICON, GRID_THUMB = GRID_SIZES["icons"][:2]
LIST_ICON = 24
# Photos on a scaled screen get a third more pixels each way, enough for a
# 125 % screen to show them pixel for pixel, not the 2 that GTK's scale says:
# that would be four times the memory for a folder of photos. Icons (one
# picture for many files) get the whole scale.
THUMB_DENSITY = 4 / 3.0
# Details in a narrow window: the name keeps at least NAME_WIDTH and the other
# columns show while they fit beside it, in this order (the date first, the
# type last); NAME_MIN is as narrow as a name can be dragged.
NAME_WIDTH = 200
NAME_MIN = 120
FIT_ORDER = ("date", "size", "type")


def fit_columns(width, name_width, columns):
    """The keys of COLUMNS ([(key, width)], the most needed first) that fit
    in WIDTH beside a name of NAME_WIDTH."""
    room = width - name_width
    shown = set()
    for key, w in columns:
        if w <= room:
            shown.add(key)
            room -= w
    return shown


def mode_from_setting(value, legacy_list="details"):
    """A saved layout name (round one wrote "grid" or "list") as one of MODES."""
    if value == "list" and legacy_list:
        return legacy_list
    value = LEGACY_MODES.get(value, value)
    return value if value in MODES else "icons"
BATCH = 400
MANY = 200                 # changes on the disk from which a list is made again whole, out of sight
FIRST = 200                # rows shown at once while the rest of a big folder fills out of sight
ATTRS = ",".join((
    "standard::name", "standard::display-name", "standard::type", "standard::size", "time::created",
    "standard::content-type", "standard::fast-content-type", "standard::icon", "standard::is-hidden",
    "standard::is-backup", "standard::is-symlink", "standard::symlink-target", "time::modified",
    "access::can-write", "standard::target-uri", kiteui.CUSTOM_ICON_ATTRS))
# On pseudo file systems (/proc, /sys, /dev): names and types only, never a
# look inside a "file" to guess its kind (it may never end or never answer).
FAST_ATTRS = ATTRS.replace("standard::content-type,", "").replace("," + kiteui.CUSTOM_ICON_ATTRS, "")


class Entry:
    """One item in a folder (or in Trash, Recent, search results)."""
    __slots__ = ("name", "path", "is_dir", "size", "mtime", "ctime", "content_type", "type_name", "gicon",
                 "hidden", "is_link", "link_target", "subtitle", "trash_item", "uri")

    def __init__(self, path, info=None):
        self.path = path
        self.uri = None
        self.trash_item = None
        self.subtitle = None
        if info is None:
            info = query(path)
        if info is None:
            self.name = names.base(path)
            self.is_dir, self.size, self.mtime, self.ctime = False, 0, 0, 0
            self.content_type, self.type_name = "application/octet-stream", "File"
            self.gicon = Gio.ThemedIcon.new("text-x-generic")
            self.hidden, self.is_link, self.link_target = names.is_hidden(self.name), False, None
            return
        self.name = info.get_display_name() or names.base(path)
        ftype = info.get_file_type()
        self.is_dir = ftype == Gio.FileType.DIRECTORY or ftype == Gio.FileType.MOUNTABLE
        self.size = info.get_size()
        mt = info.get_modification_date_time()
        self.mtime = mt.to_unix() if mt is not None else 0
        # when it was made (statx), where the file system keeps it; else 0
        self.ctime = info.get_attribute_uint64("time::created") if info.has_attribute("time::created") else 0
        ct = (info.get_content_type() if info.has_attribute("standard::content-type") else None) \
            or info.get_attribute_string("standard::fast-content-type") or ""
        icon = info.get_icon()
        if ct == names.EMPTY:
            ct = names.kind_of_empty(info.get_name())
            icon = Gio.content_type_get_icon(ct)
        self.content_type = ct
        self.type_name = "Folder" if self.is_dir else (Gio.content_type_get_description(ct) if ct else "File")
        self.gicon = (self.is_dir and kiteui.custom_folder_icon(info)) or icon or \
            Gio.ThemedIcon.new("text-x-generic")
        self.hidden = info.get_is_hidden() or info.get_is_backup() or names.is_hidden(self.name)
        self.is_link = info.get_is_symlink()
        self.link_target = info.get_symlink_target() if self.is_link else None

    @property
    def is_picture(self):
        return self.content_type in thumbs.PICTURE_TYPES


def query(path, follow=True):
    try:
        flags = Gio.FileQueryInfoFlags.NONE if follow else Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS
        attrs = FAST_ATTRS if places.on_pseudo(path) else ATTRS
        info = Gio.File.new_for_path(path).query_info(attrs, flags, None)
    except GLib.Error:
        if follow:
            return query(path, follow=False)     # a broken link
        return None
    return info


# ------------------------------------------------------------- icon cache --

def surface_type():
    """The type of a list column that holds pictures (cairo surfaces: they
    know the screen's scale, a pixbuf does not)."""
    return Gtk.CellRendererPixbuf.find_property("surface").value_type


def picture_size(surface):
    """(width, height) of a picture in units."""
    kx, ky = surface.get_device_scale()
    return round(surface.get_width() / kx), round(surface.get_height() / ky)


def thumb_pixels(size, scale):
    """The pixels of a photo shown SIZE units long at GTK's SCALE."""
    return size if scale <= 1 else int(round(size * THUMB_DENSITY))


class Icons:
    """Surfaces for GIcons at the grid and list sizes, made once each."""

    def __init__(self):
        self.cache = {}
        self.theme = Gtk.IconTheme.get_default()
        self.theme.connect("changed", lambda *_: self.cache.clear())

    def get(self, gicon, size, scale=None):
        """GICON at SIZE units, sharp at GTK's SCALE (the first screen's)."""
        scale = scale or kitepic.scale_of()
        key = (gicon.to_string() if gicon else "", size, scale)
        pix = self.cache.get(key)
        if pix is None:
            pix = kitepic.surface(self._load(gicon, size, scale), size)
            self.cache[key] = pix
        return pix

    def _load(self, gicon, size, scale):
        flags = Gtk.IconLookupFlags.FORCE_SIZE
        for icon in (gicon, Gio.ThemedIcon.new("text-x-generic")):
            if icon is None:
                continue
            try:
                info = self.theme.lookup_by_gicon_for_scale(icon, size, scale, flags)
                if info is not None:
                    return info.load_icon()
            except GLib.Error:
                continue
        return GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, size, size)


ICONS = None


def icons():
    global ICONS
    if ICONS is None:
        ICONS = Icons()
    return ICONS


def _runs(numbers):
    """[(first, last)] of the sorted NUMBERS that follow on each other."""
    out = []
    for n in numbers:
        if out and out[-1][1] == n - 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return out


def grid_layout(widget, text, width):
    """The name under an icon as it is drawn: wrapped at WIDTH, at most
    hug.MAX_LINES lines, "…" at the end of the last one when it does not fit
    (owner, 2026-12-04: two lines, as the desktop icons). Pango cuts it, so a
    long name without spaces cannot run past the second line."""
    layout = widget.create_pango_layout(text)
    layout.set_width(int(width * Pango.SCALE))
    layout.set_wrap(Pango.WrapMode.WORD_CHAR)
    layout.set_ellipsize(Pango.EllipsizeMode.END)
    layout.set_height(-hug.MAX_LINES)
    layout.set_alignment(Pango.Alignment.CENTER)
    attrs = Pango.AttrList()
    try:
        attrs.insert(Pango.attr_insert_hyphens_new(False))   # no "Calculato-r"
    except (AttributeError, TypeError):
        pass
    layout.set_attributes(attrs)
    return layout


def _name_text(_layout, cell, model, it, _data):
    cell.set_property("text", model.get_value(it, COL_SHORT) or "")


def picture_sizes(mode):
    """(icon, picture) of the pictures in COL_PIX for MODE: the grid's, or
    Tiles' middle size."""
    if mode == "tiles":
        return TILE_ICON, TILE_ICON
    return GRID_SIZES.get(mode, GRID_SIZES["icons"])[:2]


def _tile_text(_layout, cell, model, it, _data):
    """Tiles: the name, then the type and the size in grey under it."""
    name = GLib.markup_escape_text(model.get_value(it, COL_SHORT) or "")
    lines = [model.get_value(it, COL_TYPE) or "", model.get_value(it, COL_SIZE) or ""]
    rest = "\n".join(GLib.markup_escape_text(t) for t in lines if t)
    cell.set_property("markup", name + ('\n<span alpha="62%%" size="smaller">%s</span>' % rest if rest else ""))


# ------------------------------------------------------------- the view ----

class HugPixbuf(Gtk.CellRendererPixbuf):
    """The icon of an item in the grid, drawn over its highlight: a rounded
    box round the icon and the name under it (hug.py), only as wide as the
    wider of the two, from the states the view gives the cell (hover,
    selected, the keyboard cursor). Measuring a name is kept per name, and
    only the items on screen are drawn, so 5,000 files cost nothing more."""

    def __init__(self):
        super().__init__()
        self.wrap = 96
        self.layouts = {}         # (name, width): its lines, and how large they are
        self.ticks = False        # selection mode: every item shows its tick box
        self.flash = None         # the view's kitetouch.GrabFlash (a finger's hold: the grabbed flash)

    def layout(self, widget, text, width=None):
        """(the name's layout, its width and height)."""
        key = (text, width or self.wrap)
        found = self.layouts.get(key)
        if found is None:
            if len(self.layouts) > 1000:
                self.layouts.clear()
            layout = grid_layout(widget, text, key[1])
            _ink, logical = layout.get_pixel_extents()
            found = self.layouts[key] = (layout, logical.width, logical.height)
        return found

    def text_size(self, widget, text):
        return self.layout(widget, text)[1:]

    def do_render(self, cr, widget, background, cell, flags):
        self.highlight = None
        states = Gtk.CellRendererState
        selected = bool(flags & states.SELECTED)
        hover = bool(flags & states.PRELIT)
        focused = bool(flags & states.FOCUSED) and widget.has_focus()
        grab = self.grab_level(widget, background)
        box = None
        if selected or hover or focused or self.ticks or grab:
            picture = self.get_property("surface")
            icon_w, icon_h = picture_size(picture) if picture is not None else (cell.width, cell.height)
            icon_top = hug.icon_top(cell.y, cell.height, self.get_property("ypad"), icon_h)
            text_w, text_h = self.text_size(widget, self.get_property("stock-detail") or "")
            # the name's cell follows this one (the view's spacing, then its own 2 px pad)
            text_top = cell.y + cell.height + widget.get_spacing() + 2
            x, y, w, h = hug.hug_box(background.x, background.width, icon_top, icon_w, icon_h,
                                     text_top, text_w, text_h)
            ctx = widget.get_style_context()
            found, accent = ctx.lookup_color("theme_selected_bg_color")
            fg = ctx.get_color(Gtk.StateFlags.NORMAL)
            if not found:
                accent = fg
            box = (x, y, w, h, accent, fg, icon_top)
            if selected or hover or focused or grab:
                # each cell may only draw inside its own part of the item, so the
                # name's cell (HugText) draws the same box again for its part
                self.highlight = (background.x, (x, y, w, h), selected, hover, focused, accent, fg, grab)
                paint_box(cr, self.highlight)
        Gtk.CellRendererPixbuf.do_render(self, cr, widget, background, cell, flags)
        if self.ticks and box is not None:
            # the tick box at the top left of the highlight, over the icon's
            # corner (Windows 11's item check boxes), inside this cell
            x, y, w, h, accent, fg, icon_top = box
            radius = TICK_RADIUS
            cx = x + 4 + radius
            cy = max(y + 4 + radius, cell.y + radius + 1)
            kitetouch.paint_tick(cr, cx, cy, radius, selected, accent, fg, tick_base(widget))

    def grab_level(self, widget, background):
        """How strong the grabbed flash is on the item being drawn (0: not
        the grabbed item, or no finger holds one). The item is found from
        the middle of its area (bin window coordinates, as the cells get
        them and get_path_at_pos takes them)."""
        flash = self.flash
        if flash is None or not flash.active:
            return 0.0
        path = widget.get_path_at_pos(int(background.x + background.width / 2),
                                      int(background.y + background.height / 2))
        return flash.level(path) if path is not None else 0.0


def paint_box(cr, box):
    """The item's highlight. GRAB (0 to 1, a finger's hold: the grabbed
    flash, kitetouch.flash_level) brightens it toward the accent: a
    stronger fill and a firmer, wider rim."""
    _cell_x, (x, y, w, h), selected, hover, focused, accent, fg = box[:7]
    grab = box[7] if len(box) > 7 else 0.0
    strong = kiteui.high_contrast()
    cr.save()
    hug.rounded(cr, x + 0.5, y + 0.5, w - 1, h - 1)
    if selected or grab:
        alpha = (0.24 if hover else 0.16) if selected else 0.0
        alpha += (0.52 - alpha) * grab
        if strong:
            alpha = max(alpha, 0.25)
        cr.set_source_rgba(accent.red, accent.green, accent.blue, alpha)
        cr.fill_preserve()
    elif hover:
        cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.20 if strong else 0.06)
        cr.fill_preserve()
    if selected or focused or grab:
        if strong:                      # as every chosen thing then: outlined, not only tinted
            cr.set_source_rgba(fg.red, fg.green, fg.blue, 1)
        else:
            cr.set_source_rgba(accent.red, accent.green, accent.blue, 0.7 + 0.3 * grab)
        cr.set_line_width(2 if strong and (selected or grab) else 1 + grab)
        cr.stroke()
    cr.new_path()
    cr.restore()


TICK_RADIUS = 9          # the tick box of selection mode: 18 px across


def tick_base(widget):
    """The inside of an empty tick box: the view's own background colour."""
    found, base = widget.get_style_context().lookup_color("theme_base_color")
    return base if found else None


class TickCell(Gtk.CellRenderer):
    """The tick box of selection mode in List and Details: a cell before the
    icon, shown only in selection mode, ticked when its row is selected."""

    def __init__(self):
        super().__init__()
        self.set_fixed_size(2 * TICK_RADIUS + 10, 2 * TICK_RADIUS + 4)
        self.set_visible(False)

    def do_render(self, cr, widget, background, cell, flags):
        ctx = widget.get_style_context()
        found, accent = ctx.lookup_color("theme_selected_bg_color")
        fg = ctx.get_color(Gtk.StateFlags.NORMAL)
        on = bool(flags & Gtk.CellRendererState.SELECTED)
        kitetouch.paint_tick(cr, cell.x + cell.width / 2.0, cell.y + cell.height / 2.0, TICK_RADIUS,
                             on, accent if found else fg, fg, tick_base(widget))


class HugText(Gtk.CellRendererText):
    """The name under an icon in the grid: draws the rest of the highlight
    box its icon's cell (HugPixbuf, drawn just before it) worked out."""

    def __init__(self, picture_cell):
        super().__init__()
        self.first_cell = picture_cell

    def do_render(self, cr, widget, background, cell, flags):
        drawn = getattr(self.first_cell, "highlight", None)
        if drawn is not None and drawn[0] == background.x:
            paint_box(cr, drawn)
        # drawn here rather than by GtkCellRendererText, which in GTK 3 can
        # wrap or ellipsize but not both: a long name ran past its lines
        width = self.get_property("wrap-width")
        if width <= 0:
            width = cell.width
        layout = self.first_cell.layout(widget, self.get_property("text") or "", width)[0]
        ctx = widget.get_style_context()
        ctx.save()
        ctx.set_state(self.get_state(widget, flags))
        Gtk.render_layout(ctx, cr, cell.x + (cell.width - width) / 2.0, cell.y + self.get_property("ypad"), layout)
        ctx.restore()


class FolderView(Gtk.Box):
    """Signals: activated(path), selection-changed(), menu(path_or_None, event),
    loaded(), dropped(paths, folder, action)."""

    __gsignals__ = {
        "activated": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "selection-changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "menu": (GObject.SignalFlags.RUN_FIRST, None, (object, object)),
        "loaded": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "dropped": (GObject.SignalFlags.RUN_FIRST, None, (object, str, str)),
        "failed": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "gone": (GObject.SignalFlags.RUN_FIRST, None, (str,)),          # the folder shown is no longer there
    }

    def __init__(self, mode="icons"):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        kiteui.add_class(self, "kite-files-view")
        self.mode = mode_from_setting(mode, legacy_list=None)
        self._scale = kitepic.scale_of(self)      # GTK's; the pictures are made for it
        self.connect("notify::scale-factor", self._scale_changed)
        self.grid_icon, self.grid_thumb = picture_sizes(self.mode)
        self.sort_key, self.sort_desc, self.show_hidden = "name", False, False
        self.dense = False         # Compact view
        self.show_extensions = True
        self.folder = None
        self.pseudo = False        # the folder is on /proc, /sys, /dev ...
        self.entries = {}          # path -> Entry
        self.order = []            # entries in shown order (hidden ones left out)
        self.rows = {}             # path -> Gtk.TreeIter into the store (a ListStore's iters persist;
                                   # a TreeRowReference per row made every insert O(n), A3-3)
        self.filter_text = ""
        self.cut_paths = set()
        self.generation = 0
        self.monitor = None
        self.loading = False
        self._pending = []
        self._looking = False      # changes on the disk are being read off the main loop
        self._change_cost = 0.0    # seconds the last ones took to show
        # Touch (kitetouch.TapToOpen): a quick tap selects (on the lift), a
        # tap on a selected item opens it; touch and hold a SELECTED item
        # grabs it (then a slide drags it, a lift is the compositor's right
        # click), a hold on one that is not selected only selects it; a
        # slide before the hold scrolls, never drags; a cancelled touch
        # (an edge swipe) leaves nothing behind. GTK never sees a finger's
        # press on an item.
        # Selection mode (Files' Select button): a tap or click ticks an
        # item instead of opening it (a finger's on the lift).
        # The moment a finger's hold completes, the item under it flashes
        # (kitetouch.GrabFlash: the grid in its highlight cell, List and
        # Details over the row) and keeps a grabbed look until the lift,
        # the right click or the drag.
        self.tap = kitetouch.TapToOpen(on_hold=self._grabbed, on_unhold=self._ungrabbed,
                                       on_select=self._hold_selects, on_cancel=self._touch_cancelled)
        self._flash = None         # the GrabFlash of the view a finger holds an item in
        self._flashes = {}         # view -> its GrabFlash
        self._touch_press = None   # (widget, x, y, path, press event, GTK did not see it) of a finger's press
        self._pressed_row = None   # what a drag that GTK begins in Details would take along
        self._held = None          # (widget, x, y, path, event, what the lift does): a mouse's press on a row (_hold_row)
        self._touch_saved = None   # (widget, selected paths) before a finger's press GTK saw (a cancel restores it)
        self._touch_band = False   # that finger has gone past drag_px(): GTK sees its motion (the rubber band)
        self._touch_drag = None    # the view whose drag the touch rule started (drag-begin sets its picture)
        self._no_kinetic = None    # the scrolled window whose finger scrolling is held off for a held touch
        self.select_mode = False
        self._ticks = []           # the TickCells of List and Details
        self._typeahead = ""
        self._typeahead_timer = 0
        self._monitor_timer = 0
        self._monitor_changes = {}
        self._thumb_queue = []
        self._thumb_lock = threading.Lock()
        self._thumb_running = False
        self._fill_source = 0
        self._search_cancel = None
        self._select_after = []
        self._cancellable = None

        self.store = self._new_store()
        self.paths = []            # the path of each of its rows, in their order: asking GTK for 5,000 takes 0.1 s
        self.filter = self.store

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=100)
        self.pack_start(self.stack, True, True, 0)
        self._build_grid()
        self._build_compact()
        self._build_tiles()
        self._build_list()
        self.empty = kiteui.empty_state("folder-symbolic", "This folder is empty",
                                        "Drop files here, or paste with Ctrl+V.")
        empty_box = Gtk.EventBox()
        empty_box.add(self.empty)
        empty_box.connect("button-press-event", self._empty_pressed)
        self._dnd_dest(empty_box, highlight=False)
        self.stack.add_named(empty_box, "empty")
        spinner_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        spinner_box.set_valign(Gtk.Align.CENTER)
        spinner_box.set_halign(Gtk.Align.CENTER)
        self.spinner = Gtk.Spinner()
        self.spinner.set_size_request(28, 28)
        spinner_box.pack_start(self.spinner, False, False, 0)
        self.stack.add_named(spinner_box, "loading")
        self.connect("destroy", lambda *_: self.stop())
        self.connect("destroy", lambda *_: self._fit_source and GLib.source_remove(self._fit_source))
        self.connect("destroy", lambda *_: self.tap.cancel())    # no hold timer outlives the view
        names.kitetime.follow(self._dates_again)
        self.connect("destroy", lambda *_: names.kitetime.forget(self._dates_again))

    @staticmethod
    def _new_store():
        return Gtk.ListStore(str, str, str, surface_type(), surface_type(), str, str, str, bool, bool)

    # ---------------------------------------------------------- widgets --
    def _build_grid(self):
        grid = Grid(self.filter, COL_NAME)
        kiteui.add_class(grid, "kite-files-grid", "kite-files-icons")
        grid.set_selection_mode(Gtk.SelectionMode.MULTIPLE)
        grid.set_item_padding(6)
        grid.set_row_spacing(4)
        grid.set_column_spacing(4)
        grid.set_margin(12)
        grid.set_activate_on_single_click(False)
        # the icon's cell also draws the item's highlight, hugging the icon
        # and its name (Windows 11), from the states the view gives it; the
        # view's own full-cell fill is transparent (files.css .kite-files-icons)
        pix = HugPixbuf()
        pix.set_property("yalign", 1.0)
        grid.pack_start(pix, False)
        grid.add_attribute(pix, "surface", COL_PIX)
        # the name, for the highlight: in a property GTK has and this cell has no use for, as one of
        # Python's own took a third of the time that a folder of 5,000 needs to be laid out
        grid.add_attribute(pix, "stock-detail", COL_SHORT)
        text = HugText(pix)
        text.set_property("wrap-mode", Pango.WrapMode.WORD_CHAR)
        text.set_property("xalign", 0.5)
        text.set_property("alignment", Pango.Alignment.CENTER)
        text.set_property("yalign", 0.0)
        grid.pack_start(text, False)
        grid.add_attribute(text, "text", COL_SHORT)
        grid.add_attribute(pix, "sensitive", COL_BRIGHT)
        self._grid_pix, self._grid_text = pix, text
        self.grid = grid
        pix.flash = self._flashes[grid] = kitetouch.GrabFlash(lambda path: self._redraw_item(grid, path))
        grid.connect("style-updated", self._fix_text_heights)
        self._size_grid()
        self._hook_iconview(grid)

        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroller.add(grid)
        self.stack.add_named(scroller, "grid")

    def _grid_sizes(self):
        """The grid's (icon, picture, width): its layout's, or Medium's while
        another layout is shown."""
        return GRID_SIZES.get(self.mode, GRID_SIZES["icons"])

    def _size_grid(self):
        icon, thumb, width = self._grid_sizes()
        self.grid_icon, self.grid_thumb = picture_sizes(self.mode)
        self.grid.set_item_width(width)
        self._grid_pix.set_fixed_size(-1, thumb)
        self._grid_text.set_property("wrap-width", width - 4)
        self._grid_pix.wrap = width - 4
        self._fix_text_heights()

    def _fix_text_heights(self, *_):
        """Every name cell is a fixed size (two lines under an icon, one in
        List): the views then never measure 5,000 names one by one to lay
        themselves out (A3-3), and a name is never taller than two lines.
        Worked out again when the text size changes."""
        self._grid_pix.layouts.clear()          # (another font, or another size of it)
        metrics = self.grid.get_pango_context().get_metrics(None, None)
        line = (metrics.get_ascent() + metrics.get_descent()) / Pango.SCALE + 1
        width = self._grid_sizes()[2]
        self._grid_text.set_fixed_size(width - 12, int(line * hug.MAX_LINES + 5))
        if getattr(self, "_compact_text", None) is not None:
            self._compact_text.set_fixed_size(-1, int(line + 3))
        if getattr(self, "_tile_text", None) is not None:
            self._tile_text.set_fixed_size(-1, int(line * 3 + 4))

    def _name_tooltip(self, view, x, y, keyboard, tooltip):
        """A file's whole name as a tooltip, only when the view shows it cut
        short (owner, 2026-12-02: tooltips only where they are needed): in
        the grid when the name was cut to fit its two lines, in List
        and Details when it is wider than its place."""
        ok, _x, _y, model, path, it = view.get_tooltip_context(x, y, keyboard)
        if not ok or it is None:
            return False
        name = model.get_value(it, COL_NAME) or ""
        if view is getattr(self, "grid", None):
            text = model.get_value(it, COL_SHORT) or ""
            cut = grid_layout(view, text, self._grid_pix.wrap).is_ellipsized()
        else:
            if view is getattr(self, "tree", None):
                room = self.columns["name"].get_width() - (LIST_ICON + 12) - 12
            else:
                icon = TILE_ICON if view is getattr(self, "tiles", None) else LIST_ICON
                room = view.get_item_width() - icon - view.get_spacing() - 2 * view.get_item_padding() - 8
            cut = view.create_pango_layout(name).get_pixel_size()[0] > room
        if not cut:
            return False
        tooltip.set_text(name)
        if view is getattr(self, "tree", None):
            view.set_tooltip_row(tooltip, path)
        else:
            view.set_tooltip_item(tooltip, path)
        return True

    def _hook_iconview(self, view):
        view.set_has_tooltip(True)
        view.connect("query-tooltip", self._name_tooltip)
        view.connect("item-activated", lambda v, p: self._gtk_activate(p))
        view.connect("selection-changed", self._selection_moved)
        view.connect("button-press-event", self._pressed)
        view.connect("button-release-event", self._released)
        view.connect("motion-notify-event", self._motion)
        view.connect("key-press-event", self._key)
        self._dnd(view)

    def _build_compact(self):
        """Explorer's List: small icons with the name beside them."""
        view = Grid(self.filter, COL_NAME)
        kiteui.add_class(view, "kite-files-grid", "kite-files-compact")
        view.set_selection_mode(Gtk.SelectionMode.MULTIPLE)
        view.set_item_orientation(Gtk.Orientation.HORIZONTAL)
        view.set_item_width(232)
        view.set_item_padding(3)
        view.set_row_spacing(0)
        view.set_column_spacing(4)
        view.set_spacing(8)
        view.set_margin(10)
        view.set_activate_on_single_click(False)
        tick = TickCell()
        view.pack_start(tick, False)
        self._ticks.append(tick)
        pix = Gtk.CellRendererPixbuf()
        pix.set_fixed_size(LIST_ICON, LIST_ICON)
        view.pack_start(pix, False)
        view.add_attribute(pix, "surface", COL_SMALL)
        view.add_attribute(pix, "sensitive", COL_BRIGHT)
        text = Gtk.CellRendererText(ellipsize=Pango.EllipsizeMode.MIDDLE, xalign=0.0)
        view.pack_start(text, True)
        view.set_cell_data_func(text, _name_text, None)      # a right-to-left name keeps its extension at the end (A4-28)
        self._hook_iconview(view)
        self._flashes[view] = kitetouch.ItemFlash(view)
        self.compact = view
        self._compact_text = text
        self._fix_text_heights()
        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroller.add(view)
        self.stack.add_named(scroller, "compact")

    def _build_tiles(self):
        """Explorer's Tiles: a middle-sized picture with the name, the type
        and the size beside it, the tiles side by side in rows."""
        view = Grid(None, COL_NAME)
        kiteui.add_class(view, "kite-files-grid", "kite-files-compact", "kite-files-tiles")
        view.set_selection_mode(Gtk.SelectionMode.MULTIPLE)
        view.set_item_orientation(Gtk.Orientation.HORIZONTAL)
        view.set_item_width(TILE_WIDTH)
        view.set_item_padding(PADDING["tiles"][0])
        view.set_row_spacing(2)
        view.set_column_spacing(4)
        view.set_spacing(10)
        view.set_margin(10)
        view.set_activate_on_single_click(False)
        tick = TickCell()
        view.pack_start(tick, False)
        self._ticks.append(tick)
        pix = Gtk.CellRendererPixbuf()
        pix.set_fixed_size(TILE_ICON, TILE_ICON)
        view.pack_start(pix, False)
        view.add_attribute(pix, "surface", COL_PIX)
        view.add_attribute(pix, "sensitive", COL_BRIGHT)
        text = Gtk.CellRendererText(ellipsize=Pango.EllipsizeMode.END, xalign=0.0, yalign=0.5)
        view.pack_start(text, True)
        view.set_cell_data_func(text, _tile_text, None)
        self._hook_iconview(view)
        self._flashes[view] = kitetouch.ItemFlash(view)
        self.tiles = view
        self._tile_text = text
        self._fix_text_heights()
        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroller.add(view)
        self.stack.add_named(scroller, "tiles")

    def _build_list(self):
        tree = Gtk.TreeView(model=self.filter)
        kiteui.add_class(tree, "kite-files-list")
        tree.set_headers_visible(True)
        tree.set_rubber_banding(True)
        tree.set_enable_search(False)
        # every column is FIXED, so the rows are all one height and the tree
        # never measures each of 5,000 rows to lay itself out (A3-3)
        tree.set_fixed_height_mode(False)
        tree.get_selection().set_mode(Gtk.SelectionMode.MULTIPLE)
        tree.set_has_tooltip(True)
        tree.connect("query-tooltip", self._name_tooltip)
        self.columns = {}

        col = Gtk.TreeViewColumn("Name")
        tick = TickCell()
        col.pack_start(tick, False)
        self._ticks.append(tick)
        pix = Gtk.CellRendererPixbuf()
        pix.set_padding(6, 0)
        pix.set_fixed_size(LIST_ICON + 12, LIST_ICON + 6)     # one row height whatever the picture
        self._tree_pix = pix
        col.pack_start(pix, False)
        col.add_attribute(pix, "surface", COL_SMALL)
        col.add_attribute(pix, "sensitive", COL_BRIGHT)
        text = Gtk.CellRendererText(ellipsize=Pango.EllipsizeMode.MIDDLE)
        col.pack_start(text, True)
        col.set_cell_data_func(text, _name_text, None)
        col.set_expand(True)
        col.set_resizable(True)
        col.set_sizing(Gtk.TreeViewColumnSizing.FIXED)
        col.set_fixed_width(NAME_WIDTH)        # it takes every pixel the others leave
        col.set_min_width(NAME_MIN)
        self._add_column(tree, col, "name")
        for title, column, key, width, xalign in (("Size", COL_SIZE, "size", 90, 1.0),
                                                  ("Type", COL_TYPE, "type", 170, 0.0),
                                                  ("Modified", COL_DATE, "date", self._date_width(tree), 0.0)):
            cell = Gtk.CellRendererText(xalign=xalign, ellipsize=Pango.EllipsizeMode.END)
            kiteui.add_class(tree, "kite-files-list")
            col = Gtk.TreeViewColumn(title, cell, text=column)
            col.set_resizable(True)
            col.set_fixed_width(width)
            col.set_sizing(Gtk.TreeViewColumnSizing.FIXED)
            if xalign == 1.0:
                col.set_alignment(1.0)
            self._add_column(tree, col, key)
            cell.set_property("foreground-rgba", None)
        tree.set_fixed_height_mode(True)
        tree.connect("row-activated", lambda t, p, c: self._gtk_activate(p))
        tree.get_selection().connect("changed", self._selection_moved)
        tree.connect("button-press-event", self._pressed)
        tree.connect("button-release-event", self._released)
        tree.connect("motion-notify-event", self._motion)
        tree.connect("key-press-event", self._key)
        self._dnd(tree)
        self._flashes[tree] = kitetouch.ItemFlash(tree)
        self.tree = tree
        # The columns never hold the window wide: in a narrow window the
        # less needed ones step aside (fit_columns), and a column widened by
        # hand past the window's width scrolls sideways.
        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.AUTOMATIC)
        scroller.add(tree)
        scroller.connect("size-allocate", self._details_allocated)
        self._fit_width = 0
        self._fit_source = 0
        self.stack.add_named(scroller, "details")

    def _details_allocated(self, _scroller, allocation):
        if allocation.width != self._fit_width:
            self._fit_width = allocation.width
            if not self._fit_source:            # never inside a layout pass
                self._fit_source = GLib.idle_add(self._fit_columns_now)

    def _fit_columns_now(self):
        self._fit_source = 0
        self.fit_columns(self._fit_width)
        return False

    def fit_columns(self, width):
        """Show the columns that fit WIDTH beside a name of NAME_WIDTH, the
        most needed first (FIT_ORDER); the name takes what is left."""
        shown = fit_columns(width, min(self.columns["name"].get_fixed_width(), NAME_WIDTH),
                            [(key, self.columns[key].get_fixed_width()) for key in FIT_ORDER])
        for key in FIT_ORDER:
            col = self.columns[key]
            if col.get_visible() != (key in shown):
                col.set_visible(key in shown)

    def _add_column(self, tree, col, key):
        col.set_clickable(True)
        col.connect("clicked", self._header_clicked, key)
        self.columns[key] = col
        tree.append_column(col)

    def _header_clicked(self, _col, key):
        if self.sort_key == key:
            self.set_sort(key, not self.sort_desc)
        else:
            self.set_sort(key, key == "date")
        if hasattr(self, "on_sort_changed"):
            self.on_sort_changed(self.sort_key, self.sort_desc)

    @property
    def widget(self):
        return {"details": self.tree, "list": self.compact, "tiles": self.tiles}.get(self.mode, self.grid)

    def _page_name(self):
        return {"details": "details", "list": "compact", "tiles": "tiles"}.get(self.mode, "grid")

    def set_mode(self, mode):
        mode = mode_from_setting(mode, legacy_list=None)
        if mode == self.mode:
            return
        keep = self.selected_paths()
        old_size = self.grid_thumb
        self.mode = mode
        if mode in GRID_SIZES or mode == "tiles":
            self._size_grid()
        if self.grid_thumb != old_size:
            # The grid's pictures are made for one size: make them again.
            self._select_after = keep
            self.set_entries([], keep_loading=self.loading)
        self._set_models()
        self._show_page()
        self.select_paths(keep)
        self.widget.grab_focus()

    def _scale_changed(self, *_a):
        """The window is on a screen with another scale (or the scale was
        changed in Settings): the pictures again, for that one."""
        scale = kitepic.scale_of(self)
        if scale == self._scale:
            return
        self._scale = scale
        self._select_after = self.selected_paths()
        self.set_entries([], keep_loading=self.loading)

    def _show_page(self):
        if self.loading and not len(self.store):
            self.stack.set_visible_child_name("loading")
            self.spinner.start()
            return
        self.spinner.stop()
        if len(self.filter) == 0 and not self.loading:
            self.stack.set_visible_child_name("empty")
        else:
            self.stack.set_visible_child_name(self._page_name())
        for key, col in self.columns.items():
            col.set_sort_indicator(key == self.sort_key)
            col.set_sort_order(Gtk.SortType.DESCENDING if self.sort_desc else Gtk.SortType.ASCENDING)

    def set_empty_text(self, title, text=None, icon="folder-symbolic"):
        children = self.empty.get_children()
        children[0].set_from_icon_name(icon, Gtk.IconSize.DIALOG)
        children[0].set_pixel_size(48)
        children[1].set_text(title)
        children[2].set_text(text or "")
        children[2].set_visible(bool(text))

    # ---------------------------------------------------------- loading --
    def stop(self):
        """Forget the shown folder: monitor, loads, thumbnails, searches."""
        self.generation += 1
        self._looking = False
        if self.monitor is not None:
            self.monitor.cancel()
            self.monitor = None
        if self._fill_source:
            GLib.source_remove(self._fill_source)
            self._fill_source = 0
        if self._monitor_timer:
            GLib.source_remove(self._monitor_timer)
            self._monitor_timer = 0
        if self._search_cancel is not None:
            self._search_cancel.set()
            self._search_cancel = None
        with self._thumb_lock:
            self._thumb_queue = []
        if getattr(self, "_cancellable", None) is not None:
            self._cancellable.cancel()
            self._cancellable = None

    def _reset(self):
        self.stop()
        self.pseudo = False
        self.entries = {}
        self.order = []
        self.rows = {}
        self.filter_text = ""
        self.store, self.paths = self._new_store(), []
        self.filter = self._model_for(self.store)
        self._set_models()

    def load(self, folder, select=None):
        """Show FOLDER (a local path). SELECT: paths to select once loaded."""
        self._reset()
        self.folder = folder
        self.loading = True
        self._select_after = select or []
        self._show_page()
        gen = self.generation
        self._cancellable = Gio.Cancellable()
        gfile = Gio.File.new_for_path(folder)
        self._gfile = gfile
        self.pseudo = places.on_pseudo(folder)
        gfile.enumerate_children_async(FAST_ATTRS if self.pseudo else ATTRS, Gio.FileQueryInfoFlags.NONE,
                                       GLib.PRIORITY_DEFAULT, self._cancellable, self._enumerated, gen)
        self.monitor = None
        if not self.pseudo:            # the kernel's own folders: no watch (it cannot follow them anyway)
            try:
                self.monitor = gfile.monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, None)
                self.monitor.connect("changed", self._monitor_changed, gen)
            except GLib.Error:
                self.monitor = None

    def _enumerated(self, gfile, result, gen):
        if gen != self.generation:
            return
        try:
            enum = gfile.enumerate_children_finish(result)
        except GLib.Error as e:
            self.loading = False
            self._show_page()
            if not e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.CANCELLED):
                self.emit("failed", e.message)
            return
        self._pending = []
        enum.next_files_async(BATCH, GLib.PRIORITY_DEFAULT, self._cancellable, self._batch, gen)

    def _batch(self, enum, result, gen):
        if gen != self.generation:
            enum.close_async(GLib.PRIORITY_LOW, None, None, None)
            return
        try:
            infos = enum.next_files_finish(result)
        except GLib.Error as e:
            infos = []
            if e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.CANCELLED):
                return
        for info in infos:
            path = os.path.join(self.folder, info.get_name())
            self._pending.append(Entry(path, info))
        if infos:
            enum.next_files_async(BATCH, GLib.PRIORITY_DEFAULT, self._cancellable, self._batch, gen)
            return
        enum.close_async(GLib.PRIORITY_LOW, None, None, None)
        self.set_entries(self._pending)
        self._pending = []

    def _model_for(self, store):
        """What the views show: the store itself, or a filter over it while
        something is typed to filter by. Without a filter no Python call is
        made per row when a big folder is shown."""
        if not self.filter_text:
            return store
        model = store.filter_new()
        model.set_visible_func(self._visible)
        return model

    def _set_models(self):
        """Only the view on screen is attached to the model: a hidden one
        would lay itself out for every row too (A3-3); set_mode() attaches
        the next one."""
        shown = self.widget
        for view in (self.grid, self.compact, self.tiles, self.tree):
            want = self.filter if view is shown else None
            if view.get_model() is not want:
                view.set_model(want)

    def set_entries(self, entries, keep_loading=False, quiet=False):
        """Show ENTRIES (sorted here). A big folder must not freeze the
        window (A3-3, 3.75 s stalls with 5,000 files): the first FIRST rows
        are shown at once; the rest goes into a second store that no view
        watches, a chunk per idle call, and that store is swapped in whole
        when it is full. A view attached to a store re-lays out on every
        insert; detached, a fill costs only the appends. QUIET: the folder
        is shown already and only changed: what is on the screen stays there,
        pictures too, until the new list is whole."""
        gen = self.generation
        if self._fill_source:                 # a fill still running would fill the new store twice
            GLib.source_remove(self._fill_source)
            self._fill_source = 0
        for e in entries:
            self.entries[e.path] = e
        self.order = names.sort_entries([e for e in self.entries.values() if self._shown(e)],
                                        self.sort_key, self.sort_desc)
        order = list(self.order)
        kept, top = (self.selected_paths(), self._scrolled()) if quiet else ([], 0)
        quiet = quiet and len(order) > FIRST
        self._late_thumbs = {}                # pictures that come while the new list fills
        old, old_rows, fresh = self.store, self.rows, {e.path for e in entries}
        if not quiet:
            store = self._new_store()
            self.store, self.paths = store, []
            self.rows = {}
            for e in order[:FIRST]:
                self._append(e)
            self.filter = self._model_for(store)
            self._set_models()

        def finish():
            self._fill_source = 0
            if not keep_loading:
                self.loading = False
            self._show_page()
            self._queue_thumbs(entries if quiet else self.order)
            if self._select_after:
                self.select_paths(self._select_after)
                self._select_after = []
            elif kept and not quiet:          # the folder shrank to one that is shown at once
                self.select_paths(kept, scroll=False)
            if top and not quiet:
                GLib.idle_add(lambda: (self._scroll_to(top), False)[1])
            self.emit("loaded")
            return False

        if len(order) <= FIRST:
            finish()
            return
        self._show_page()
        full = self._new_store()
        full_rows, full_paths = {}, [e.path for e in order]
        todo = order

        def fill():
            if gen != self.generation:
                return False
            chunk, todo[:] = todo[:BATCH], todo[BATCH:]
            for e in chunk:
                values = self._row_values(e)
                if quiet and e.is_picture and e.path in old_rows and e.path not in fresh:
                    row = old[old_rows[e.path]]
                    values[COL_PIX], values[COL_SMALL] = row[COL_PIX], row[COL_SMALL]
                full_rows[e.path] = full.append(values)
            if todo:
                return True
            for path, pictures in self._late_thumbs.items():
                if path in full_rows and path not in fresh:
                    full[full_rows[path]][COL_PIX], full[full_rows[path]][COL_SMALL] = pictures
            # Swap the full store in, keeping what the person did meanwhile.
            keep = [] if self._select_after else self.selected_paths()   # finish() selects _select_after
            at = self._scrolled()
            self.store, self.rows, self.paths = full, full_rows, full_paths
            self.filter = self._model_for(full)
            self._set_models()
            if keep:
                self.select_paths(keep, scroll=False)
            if at:
                GLib.idle_add(lambda: (self._scroll_to(at), False)[1])
            return finish()

        self._fill_source = GLib.idle_add(fill, priority=GLib.PRIORITY_DEFAULT_IDLE)

    def _scrolled(self):
        shown = self.stack.get_visible_child()
        return shown.get_vadjustment().get_value() if isinstance(shown, Gtk.ScrolledWindow) else 0

    def _scroll_to(self, top):
        shown = self.stack.get_visible_child()
        if isinstance(shown, Gtk.ScrolledWindow) and shown.get_vadjustment() is not None:
            shown.get_vadjustment().set_value(top)

    def _shown(self, e):
        return self.show_hidden or not e.hidden

    def _row_values(self, e):
        ic, scale = icons(), self._scale
        size = "" if e.is_dir else names.format_size(e.size)
        type_text = e.subtitle if e.subtitle is not None else e.type_name
        shown = e.name if self.show_extensions or e.is_dir else names.without_extension(e.name)
        return [e.name, names.ltr_name(shown), names.row_path(e.path),
                ic.get(e.gicon, self.grid_icon, scale), ic.get(e.gicon, LIST_ICON, scale),
                size, type_text, names.format_date(e.mtime), e.is_dir, e.path not in self.cut_paths]

    @staticmethod
    def _date_width(tree):
        """Room for the longest date in it: "Yesterday, 12:48 pm" with large text is more than the usual 150."""
        longest = "Yesterday, %s" % names.kitetime.clock((2026, 12, 26, 12, 48, 0, 0, 0, 0))
        return max(150, tree.create_pango_layout(longest).get_pixel_size()[0] + 14)

    def _dates_again(self):
        """Settings changed the clock to 12 or 24 hours: the dates that are shown follow."""
        self.columns["date"].set_fixed_width(self._date_width(self.tree))
        for e in self.entries.values():
            it = self._iter_for(e.path)
            if it is not None:
                self.store.set_value(it, 7, names.format_date(e.mtime))

    def _append(self, e, position=None):
        values = self._row_values(e)
        it = self.store.append(values) if position is None else self.store.insert(position, values)
        self.rows[e.path] = it
        self.paths.insert(len(self.paths) if position is None else position, e.path)

    def _drop_row(self, path, it):
        at = self.store.get_path(it).get_indices()[0]
        self.store.remove(it)
        del self.paths[at]

    def _iter_for(self, path):
        it = self.rows.get(path)
        if it is None or not self.store.iter_is_valid(it):
            return None
        return it

    def _reorder(self):
        """Another order of the same files: GTK puts the rows it has in it. False when they have to be made anew."""
        order = names.sort_entries([e for e in self.entries.values() if self._shown(e)], self.sort_key, self.sort_desc)
        if order and not self._fill_source and self.filter is self.store and len(order) == len(self.paths):
            at = {path: n for n, path in enumerate(self.paths)}
            moved = [at.get(e.path) for e in order]
            if None not in moved:
                self.order, self.paths = order, [e.path for e in order]
                if isinstance(self.widget, Gtk.IconView):
                    self.widget.will_reorder(moved)
                self.store.reorder(moved)
                self._show_page()
                chosen = self.selected_paths()
                self._scroll_to(0) if not chosen else self._show_row(self.paths.index(chosen[0]))
                self.emit("loaded")
                return True
        return False

    def resort(self):
        keep = self.selected_paths()
        self._select_after = keep
        self.set_entries([])

    def set_sort(self, key, descending):
        self.sort_key, self.sort_desc = key, descending
        if not self._reorder():
            self.resort()

    def set_show_hidden(self, show):
        self.show_hidden = show
        self.resort()

    def set_show_extensions(self, show):
        """File name extensions in the names shown (Windows' View > Show)."""
        show = bool(show)
        if show == self.show_extensions:
            return
        self.show_extensions = show
        if self.entries:
            self.resort()

    def set_dense(self, on):
        """Compact view: less room round every item, in every layout."""
        on = bool(on)
        if on == self.dense:
            return
        self.dense = on
        k = 1 if on else 0
        self.grid.set_item_padding(PADDING["grid"][k])
        self.grid.set_row_spacing(0 if on else 4)
        self.compact.set_item_padding(PADDING["list"][k])
        self.tiles.set_item_padding(PADDING["tiles"][k])
        self.tiles.set_row_spacing(0 if on else 2)
        self._tree_pix.set_fixed_size(LIST_ICON + 12, LIST_ICON + (0 if on else 6))
        if self.tree.get_model() is not None:      # fixed-height rows: measured again only on a new model
            model = self.tree.get_model()
            keep = self.selected_paths()
            self.tree.set_model(None)
            self.tree.set_model(model)
            self.select_paths(keep, scroll=False)
            for key, col in self.columns.items():      # a new model clears the sort arrow
                col.set_sort_indicator(key == self.sort_key)
                col.set_sort_order(Gtk.SortType.DESCENDING if self.sort_desc else Gtk.SortType.ASCENDING)

    def set_cut(self, paths):
        self.cut_paths = set(paths)
        for path in list(self.rows):
            it = self._iter_for(path)
            if it is not None:
                self.store[it][COL_BRIGHT] = path not in self.cut_paths

    # ------------------------------------------------- following the disk --
    def _monitor_changed(self, _mon, gfile, other, event, gen):
        if gen != self.generation:
            return
        E = Gio.FileMonitorEvent
        if gfile.get_path() == self.folder and event in (E.DELETED, E.UNMOUNTED, E.MOVED_OUT, E.RENAMED):
            if not os.path.isdir(self.folder):
                GLib.idle_add(lambda: (gen == self.generation and self.emit("gone", self.folder), False)[1])
            return
        if event in (E.MOVED_OUT, E.DELETED):
            self._monitor_changes[gfile.get_path()] = "gone"
        elif event in (E.MOVED_IN, E.CREATED, E.CHANGES_DONE_HINT, E.ATTRIBUTE_CHANGED):
            self._monitor_changes[gfile.get_path()] = "check"
        elif event == E.RENAMED:
            self._monitor_changes[gfile.get_path()] = "gone"
            if other is not None:
                self._monitor_changes[other.get_path()] = "check"
        else:
            return
        if not self._monitor_timer:
            # every change lays the whole view out again: a quarter of the time at most
            self._monitor_timer = GLib.timeout_add(min(5000, max(250, int(4000 * self._change_cost))),
                                                   self._apply_changes, gen)

    def _apply_changes(self, gen):
        if gen != self.generation:
            self._monitor_timer = 0
            return False
        if self._fill_source or self._looking:
            return True                 # a big fill is still running: changes wait for the full store
        self._monitor_timer = 0
        changes, self._monitor_changes = self._monitor_changes, {}
        changes = [(p, what) for p, what in changes.items() if p and os.path.dirname(p) == self.folder]

        def look():
            there, gone = [], []
            for path, what in changes:
                name = os.path.basename(path)
                if what == "check" and os.path.lexists(path) and \
                        not (name.startswith(".") and ".kite-part-" in name):
                    there.append(Entry(path))
                else:
                    gone.append(path)
            return there, gone

        def show(found):
            if gen != self.generation:
                return
            self._looking = False
            started = time.monotonic()
            there, gone = found
            if len(there) + len(gone) >= MANY:
                for path in gone:
                    self.entries.pop(path, None)
                self.set_entries(there, quiet=True)
            else:
                for e in there:
                    self.update_entry(e)
                self.remove_entries(gone)
            self._show_page()
            self.emit("selection-changed")
            # with the layout and the drawing that follow
            GLib.idle_add(lambda: (setattr(self, "_change_cost", time.monotonic() - started), False)[1],
                          priority=GLib.PRIORITY_LOW)
        if len(changes) <= 20:
            show(look())
        else:
            self._looking = True
            kiteui.run_async(look, show, lambda _e: setattr(self, "_looking", False))
        return False

    def update_entry(self, e):
        if self._fill_source:           # the list that is being made would miss it
            self._later(e.path, "check")
            return
        old = self.entries.get(e.path)
        self.entries[e.path] = e
        it = self._iter_for(e.path)
        if it is not None and old is not None and old.name == e.name and self._shown(e):
            self.store.set(it, list(range(10)), self._row_values(e))
            self._queue_thumbs([e])
            return
        if it is not None:
            self._drop_row(e.path, it)
            self.rows.pop(e.path, None)
            self.order = [o for o in self.order if o.path != e.path]
        if not self._shown(e):
            return
        # Insert at its sorted place.
        index = names.place_for(e, self.order, self.sort_key, self.sort_desc)
        self.order.insert(index, e)
        self._append(e, index)
        self._queue_thumbs([e])

    def _later(self, path, what):
        self._monitor_changes[path] = what
        if not self._monitor_timer:
            self._monitor_timer = GLib.timeout_add(250, self._apply_changes, self.generation)

    def remove_entries(self, paths):
        if self._fill_source:
            for path in paths:
                self._later(path, "gone")
            return
        for path in paths:
            self.entries.pop(path, None)
            it = self._iter_for(path)
            if it is not None:
                self._drop_row(path, it)
            self.rows.pop(path, None)
        paths = set(paths)
        self.order = [o for o in self.order if o.path not in paths]

    # ------------------------------------------------------- thumbnails --
    def _queue_thumbs(self, entries):
        if self.pseudo:
            return
        todo = [e for e in entries if e.is_picture and not e.is_dir]
        if not todo:
            return
        gen = self.generation
        with self._thumb_lock:
            self._thumb_queue.extend((gen, e.path, e.content_type, self.grid_thumb) for e in todo)
            if self._thumb_running:
                return
            self._thumb_running = True
        threading.Thread(target=self._thumb_worker, daemon=True).start()

    def _thumb_worker(self):
        while True:
            with self._thumb_lock:
                if not self._thumb_queue:
                    self._thumb_running = False
                    return
                gen, path, ct, size = self._thumb_queue.pop(0)
            if gen != self.generation or size != self.grid_thumb or not thumbs.wanted(path, ct, size):
                continue
            pix = thumbs.load(path, thumb_pixels(size, self._scale))
            if pix is not None:
                GLib.idle_add(self._thumb_done, gen, path, pix, size)

    def _thumb_done(self, gen, path, pix, size=None):
        if gen != self.generation or (size is not None and size != self.grid_thumb):
            return False
        it = self._iter_for(path)
        if it is not None:
            self.store[it][COL_PIX] = kitepic.surface(pix, size or self.grid_thumb)
            w, h = pix.get_width(), pix.get_height()
            s = LIST_ICON * self._scale / float(max(w, h))
            small = pix.scale_simple(max(1, int(w * s)), max(1, int(h * s)), GdkPixbuf.InterpType.BILINEAR)
            self.store[it][COL_SMALL] = kitepic.surface(small, LIST_ICON)
            if self._fill_source:
                self._late_thumbs[path] = (self.store[it][COL_PIX], self.store[it][COL_SMALL])
        return False

    # ------------------------------------------------------------- search --
    def set_filter(self, text):
        had = bool(self.filter_text)
        self.filter_text = text
        if had and text:
            self.filter.refilter()
        elif had != bool(text):
            self.filter = self._model_for(self.store)
            self._set_models()
        self._show_page()

    def _visible(self, model, it, _data):
        if not self.filter_text:
            return True
        name = model[it][COL_NAME]
        return name is not None and search.matcher(self.filter_text)(name)

    def search(self, root, query, on_done=None):
        """Show names matching QUERY below ROOT, as they are found."""
        self._reset()
        self.folder = None
        self.loading = True
        self._select_after = []
        self._show_page()
        gen = self.generation
        cancel = threading.Event()
        self._search_cancel = cancel
        show_hidden = self.show_hidden

        def work():
            for batch in search.walk(root, query, cancel, show_hidden=show_hidden,
                                     skip=places.system_pseudo()):
                found = []
                for path in batch:
                    e = Entry(path)
                    rel = os.path.relpath(os.path.dirname(path), root)
                    e.subtitle = "This folder" if rel == "." else rel
                    found.append(e)
                GLib.idle_add(self._search_batch, gen, found)
            GLib.idle_add(self._search_end, gen, on_done)

        threading.Thread(target=work, daemon=True).start()

    def _search_batch(self, gen, found):
        if gen != self.generation:
            return False
        for e in found:
            self.entries[e.path] = e
            self.order.append(e)
            self._append(e)
        self._show_page()
        self._queue_thumbs(found)
        self.emit("selection-changed")
        return False

    def _search_end(self, gen, on_done):
        if gen != self.generation:
            return False
        self.loading = False
        self._search_cancel = None
        self._show_page()
        if on_done:
            on_done(len(self.order))
        return False

    # ---------------------------------------------------------- selection --
    def _listed(self):
        """The paths in the order they are shown in."""
        if self.filter is self.store:
            return self.paths
        return [names.path_of_row(row[COL_PATH]) for row in self.filter]

    def _model_paths(self, tree_paths):
        listed = self._listed()
        return [listed[n] for n in (p.get_indices()[0] for p in tree_paths) if n < len(listed)]

    def selected_paths(self):
        w = self.widget
        if isinstance(w, Gtk.IconView):
            listed = self._listed()
            return [listed[n] for n in sorted(w.chosen) if n < len(listed)]
        _model, rows = self.tree.get_selection().get_selected_rows()
        return self._model_paths(rows)

    def selected_entries(self):
        return [self.entries[p] for p in self.selected_paths() if p in self.entries]

    def _selection_moved(self, *_):
        if not getattr(self, "_quiet", False):
            self.emit("selection-changed")

    def select_paths(self, paths, scroll=True):
        """Select PATHS in the view on screen. One "selection-changed" at the
        end, not one per row: with 5,000 rows chosen, a signal per row made
        the window re-read the whole selection 5,000 times (minutes)."""
        wanted = set(paths)
        w, tree_sel = self.widget, self.tree.get_selection()
        numbers = [n for n, path in enumerate(self._listed()) if path in wanted]
        self._quiet = True
        try:
            for view in (self.grid, self.compact, self.tiles):
                if view is not w and view.chosen:
                    view.unselect_all()
            if isinstance(w, Gtk.IconView):
                w.choose(numbers)
                if numbers and scroll:
                    w.set_cursor(Gtk.TreePath.new_from_indices([numbers[0]]), None, False)
            else:
                if numbers and scroll:          # first: GTK's cursor chooses its row and no other
                    self._show_row(numbers[0])
                tree_sel.unselect_all()
                for first, last in _runs(numbers):
                    tree_sel.select_range(Gtk.TreePath.new_from_indices([first]), Gtk.TreePath.new_from_indices([last]))
        finally:
            self._quiet = False
        self.emit("selection-changed")

    def _show_row(self, n):
        path = Gtk.TreePath.new_from_indices([n])
        if isinstance(self.widget, Gtk.IconView):
            self.widget.scroll_to_path(path, False, 0, 0)
        elif self.tree.get_selection().count_selected_rows() < 2:
            self.tree.set_cursor(path, None, False)
            self.tree.scroll_to_cell(path, None, False, 0, 0)
        else:
            self.tree.scroll_to_cell(path, None, False, 0, 0)

    def select_all(self):
        w = self.widget
        if isinstance(w, Gtk.IconView):
            w.select_all()
        else:
            self.tree.get_selection().select_all()

    def unselect_all(self):
        self._unselect(self.widget)

    def invert_selection(self):
        chosen = set(self.selected_paths())
        self.select_paths([p for p in self._listed() if p not in chosen], scroll=False)

    def count(self):
        return len(self.filter)

    def path_at(self, widget, x, y):
        if isinstance(widget, Gtk.IconView):
            return widget.get_path_at_pos(int(x), int(y))
        hit = self.tree.get_path_at_pos(int(x), int(y))
        return hit[0] if hit else None

    def _is_selected(self, widget, tree_path):
        if isinstance(widget, Gtk.IconView):
            return widget.path_is_selected(tree_path)
        return self.tree.get_selection().path_is_selected(tree_path)

    # ------------------------------------------------------------- mouse --
    def _activate(self, tree_path):
        paths = self._model_paths([tree_path])
        if paths:
            self.emit("activated", paths[0])

    def _gtk_activate(self, tree_path):
        """GTK's own activation (a mouse's double click, Enter): a finger's
        is left to the touch rule, which has opened the item already."""
        if not kitetouch.touch_now():
            self._activate(tree_path)

    def _pressed(self, widget, event):
        touch = kitetouch.is_touch(event)
        if event.type != Gdk.EventType.BUTTON_PRESS:
            if event.button == 1 and widget is self.tree and not touch and not self.select_mode and \
                    event.type == Gdk.EventType._2BUTTON_PRESS:
                tree_path, self._held = self.path_at(widget, event.x, event.y), None
                if tree_path is not None:           # (GTK did not see the press on a chosen row: _hold_row)
                    self._activate(tree_path)
                    return True
            if event.button == 1 and (touch or self.select_mode):
                # GTK's own double click is the mouse's: a finger opens by
                # the touch rule (kitetouch.TapToOpen), and in selection
                # mode nothing opens on a double click
                return True
            return False
        self._kinetic_back()
        if not touch:
            # a mouse, touchpad or pen press, or the long press's right
            # click (kite-touchpad's virtual pointer): any touch is over
            self.tap.cancel()
            self._touch_press = self._touch_saved = None
        self._touch_band = False
        if event.button == 3:
            widget.grab_focus()
            tree_path = self.path_at(widget, event.x, event.y)
            if tree_path is None:
                if not self.select_mode:
                    self._unselect(widget)
                self.emit("menu", None, event)
            else:
                if not self._is_selected(widget, tree_path):
                    if not self.select_mode:      # selection mode: the item joins the ticked ones
                        self._unselect(widget)
                    if isinstance(widget, Gtk.IconView):
                        widget.select_path(tree_path)
                        widget.set_cursor(tree_path, None, False)
                    else:
                        self.tree.get_selection().select_path(tree_path)
                self.emit("menu", self._model_paths([tree_path])[0], event)
            return True
        if event.button == 1:
            tree_path = self._pressed_row = self.path_at(widget, event.x, event.y)
            if tree_path is None and touch and isinstance(widget, Gtk.IconView):
                # a finger that lands in the gap round an icon or its name
                # still means that item
                tree_path = self._near(widget, event.x, event.y)
            mods = event.state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK)
            if touch and (tree_path is not None and not mods):
                # a finger on an item: the rule's, GTK does not see the press
                # (it would select on the press, and an edge swipe that
                # starts here would leave that selection and GTK's press
                # behind). The lift selects (a quick tap), opens (a quick
                # tap on a selected item) or, in selection mode, ticks; a
                # held SELECTED item is grabbed for a drag; held and lifted,
                # the compositor's right click
                selected = not self.select_mode and self._is_selected(widget, tree_path)
                self.tap.press(tree_path, selected, event.x, event.y, event.time, kitetouch.drag_px(widget),
                               hold=not self.select_mode)
                # (widget, x, y, path, press event, GTK did not see the press)
                self._touch_press = (widget, event.x, event.y, tree_path, event.copy(), True)
                widget.grab_focus()
                return True
            if self.select_mode:
                widget.grab_focus()
                if tree_path is not None and not touch:
                    self._toggle_path(widget, tree_path)
                if touch:
                    self.tap.press(None, False, event.x, event.y, event.time, kitetouch.drag_px(widget))
                    self._touch_press = (widget, event.x, event.y, None, event.copy(), True)
                return True               # no drag, no rubber band, nothing opens
            if touch:
                # the bare background (or Ctrl/Shift): GTK's, as before (the
                # rubber band); what was selected is kept, so that a cancelled
                # touch (an edge swipe) can put it back
                self.tap.press(None, False, event.x, event.y, event.time, kitetouch.drag_px(widget))
                self._touch_press = (widget, event.x, event.y, None, event.copy(), False)
                self._touch_saved = (widget, self._selected_tree_paths(widget))
            if widget is self.tree and not touch and tree_path is not None and self._hold_row(tree_path, event, mods):
                return True
            if tree_path is None and widget is self.tree and not event.state & (
                    Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK):
                self._unselect(widget)
        if event.button == 2:
            tree_path = self.path_at(widget, event.x, event.y)
            if tree_path is not None:
                path = self._model_paths([tree_path])[0]
                e = self.entries.get(path)
                if e is not None and e.is_dir and hasattr(self, "on_middle_click"):
                    self.on_middle_click(path)
                    return True
        return False

    def _hold_row(self, tree_path, event, mods):
        """Details: a press with Ctrl, and one on a chosen row, may begin a drag of all that are chosen, so what it does
        to the choice is done at the lift (GTK draws a rubber band with Ctrl). True: GTK need not see it."""
        chosen = self._is_selected(self.tree, tree_path)
        if mods & Gdk.ModifierType.SHIFT_MASK or not (chosen or mods):
            return False
        if not chosen:
            self.tree.get_selection().select_path(tree_path)
        self.tree.grab_focus()
        self._held = (self.tree, event.x, event.y, tree_path, event.copy(), ("without" if mods else "alone") if chosen else None)
        return True

    def _let_go(self, event):
        held, self._held = self._held, None
        if held is None or event is None or event.button != 1:
            return False
        if held[5] and self.path_at(self.tree, event.x, event.y) == held[3]:
            if held[5] == "alone":
                self._select_only(self.tree, held[3])
            else:
                self.tree.get_selection().unselect_path(held[3])
        return True

    def _released(self, widget, event):
        if self._held is not None and widget is self.tree:
            return self._let_go(event)
        held, self._touch_press = self._touch_press, None
        if event is None or not kitetouch.is_touch(event) or event.button != 1:
            return False
        self._touch_saved = None
        decision = self.tap.release(event.x, event.y, event.time)
        self._kinetic_back()
        if held is not None and held[0] is widget and held[5]:
            tree_path = held[3]
            if self.select_mode:
                if tree_path is not None and decision in (kitetouch.SELECT, kitetouch.OPEN):
                    self._toggle_path(widget, tree_path)       # a quick tap ticks or unticks
            elif decision == kitetouch.OPEN:
                self._activate(tree_path)
            elif decision == kitetouch.SELECT:
                self._select_only(widget, tree_path)
            return True                   # GTK saw no press: it gets no lift either
        return False

    def _select_only(self, widget, tree_path):
        """A finger's tap (or hold) on an item that was not selected: it is
        selected alone, as a click selects it."""
        self._unselect(widget)
        if isinstance(widget, Gtk.IconView):
            widget.select_path(tree_path)
            widget.set_cursor(tree_path, None, False)
        else:
            self.tree.get_selection().select_path(tree_path)
            self.tree.set_cursor(tree_path, None, False)

    def _hold_selects(self, tree_path):
        """A finger rested on an item that was not selected for the hold
        time: it is selected, and that is all (no grab, no drag)."""
        held = self._touch_press
        if held is None or held[3] is None or self.select_mode:
            return
        self._select_only(held[0], held[3])

    def _selected_tree_paths(self, widget):
        if isinstance(widget, Gtk.IconView):
            return [p.copy() for p in widget.get_selected_items()]
        _model, rows = self.tree.get_selection().get_selected_rows()
        return [p.copy() for p in rows]

    def _touch_cancelled(self):
        """The system took a finger's touch back (an edge swipe, the
        compositor's held lift): nothing was selected, opened or dragged by
        it. A touch on the background that GTK saw (its rubber band) gets
        its lift, far away, and the selection from before it is put back."""
        held, self._touch_press = self._touch_press, None
        saved, self._touch_saved = self._touch_saved, None
        self._kinetic_back()
        self._ungrabbed()
        if held is None or held[5]:
            return
        widget, press = held[0], held[4]
        try:
            release = Gdk.Event.new(Gdk.EventType.BUTTON_RELEASE)
            release.button.window = press.get_window()
            release.button.x = release.button.y = -10000.0
            release.button.button = 1
            release.button.time = press.get_time()
            release.button.state = Gdk.ModifierType.BUTTON1_MASK
            release.set_device(press.get_device())
            release.set_source_device(press.get_source_device())
            widget.event(release)
        except (AttributeError, TypeError, ValueError):
            pass
        if saved is not None and saved[0] is widget:
            self._unselect(widget)
            for tree_path in saved[1]:
                if isinstance(widget, Gtk.IconView):
                    widget.select_path(tree_path)
                else:
                    self.tree.get_selection().select_path(tree_path)

    def _motion(self, widget, event):
        """A finger's motion (kitetouch's drag rule, the same everywhere):
        a finger that went down on an item never lets its motion through to
        GTK, so GTK's own drag source can never start a drag from a finger;
        the drag is started here, only for a finger HELD still for
        kitetouch.HOLD_MS (the item is grabbed: finger scrolling is then
        held off) that then moves past kitetouch.drag_px(). A finger that
        moves before the hold scrolls the view (the scrolled window's, which
        sees the motion first). A finger on the bare background goes through
        past drag_px(), for the rubber band, as before."""
        if not kitetouch.is_touch(event):
            held = self._held
            if held is None or held[0] is not widget:
                return False
            if not event.state & Gdk.ModifierType.BUTTON1_MASK:
                self._held = None                   # its lift went somewhere else
            elif widget.drag_check_threshold(int(held[1]), int(held[2]), int(event.x), int(event.y)):
                self._held = None
                self._start_drag(widget, held)
            return True
        held = self._touch_press
        if held is None or held[0] is not widget:
            # A finger's motion with no touch of ours under way. GTK must not
            # see it: after a held lift (the compositor's right click cancels
            # the touch, so GTK never got its release) GTK still thinks the
            # old press is down, and the next finger's first motion started
            # its drag at once (found on the Fujitsu, 2026-12-07: the drag was
            # cancelled during drag-begin and GTK crashed).
            return True
        if held[3] is not None:
            decision = self.tap.motion(event.x, event.y, event.time)
            if self.tap.state == self.tap.HELD and self._no_kinetic is None:
                self._kinetic_off(widget)     # grabbed: a slide now drags, not scrolls
            if decision == kitetouch.DRAG:
                self._touch_press = None
                self._start_drag(widget, held)
            return True
        if held[5]:
            return True                   # selection mode's background: nothing
        if self._touch_band or kitetouch.beyond_drag(widget, held[1], held[2], event.x, event.y, True):
            self._touch_band = True       # GTK's rubber band from here on (the press stays ours to undo)
            return False
        return True

    def _grabbed(self, tree_path):
        """A finger's hold completed on an item (the hold timer, or the
        first motion after it): the item flashes, and finger scrolling is
        held off so the slide that follows drags it."""
        held = self._touch_press
        if held is None or tree_path is None:
            return
        widget = held[0]
        if self._no_kinetic is None:
            self._kinetic_off(widget)
        flash = self._flashes.get(widget)
        if flash is not None:
            if self._flash is not None and self._flash is not flash:
                self._flash.stop()
            self._flash = flash
            flash.start(tree_path)

    def _ungrabbed(self, _tree_path=None):
        """The hold is over (the drag starts, the lift, the right click):
        the item looks as before (also in the drag's picture)."""
        flash, self._flash = self._flash, None
        if flash is not None:
            flash.stop()

    def _redraw_item(self, widget, tree_path):
        rect = kitetouch.item_rect(widget, tree_path)
        if rect is None:
            widget.queue_draw()
            return
        x, y, w, h = rect
        widget.queue_draw_area(int(x) - 2, int(y) - 2, int(w) + 4, int(h) + 4)

    def _start_drag(self, widget, held):
        """The touch rule's drag of the selection (the held item is in it:
        the press selected it), from where the finger went down."""
        targets = widget.drag_source_get_target_list() or Gtk.TargetList.new(self.TARGETS)
        actions = Gdk.DragAction.COPY | Gdk.DragAction.MOVE | Gdk.DragAction.LINK
        self._touch_drag = (widget, held[3], held[1], held[2])
        try:
            widget.drag_begin_with_coordinates(targets, actions, 1, held[4], int(held[1]), int(held[2]))
        except (TypeError, ValueError):
            self._touch_drag = None
            self._kinetic_back()

    def _drag_begin(self, widget, context):
        """The picture for a drag the touch rule started: the item under the
        finger, held where the finger is. GTK's own picture would come from
        its last press, which was not this one, so it is not used."""
        own, self._touch_drag = self._touch_drag, None
        if own is None or own[0] is not widget:
            if kitetouch.touch_now():
                # GTK's own drag source started a drag from a finger: only
                # the touch rule may (backstop; _motion keeps it from GTK)
                # (cancelled once GTK has finished starting it: a cancel
                # inside drag-begin crashed GTK 3 on Wayland)
                widget.stop_emission_by_name("drag-begin")
                GLib.idle_add(lambda c=context: Gtk.drag_cancel(c) and False)
                return True
            if widget is not self.tree or self._pressed_row is None:
                return False
            own = (widget, self._pressed_row, 0, 0)
        widget.stop_emission_by_name("drag-begin")
        self._ungrabbed()                 # the picture is the item as it looks, never the flash
        _w, tree_path, x, y = own
        try:
            if isinstance(widget, Gtk.IconView):
                surface = widget.drag_picture(tree_path)
                ok, rect = widget.get_cell_rect(tree_path, None)
            else:
                row = self.filter[tree_path]
                surface = dragging.row_picture(widget, row[COL_SMALL], LIST_ICON, names.shown(row[COL_NAME] or ""),
                                               widget.get_selection().count_selected_rows())
                scale = widget.get_scale_factor()
                surface.set_device_offset(-14 * scale, -14 * scale)
                Gtk.drag_set_icon_surface(context, surface)
                return True
            if surface is not None and ok:
                scale = widget.get_scale_factor()
                hx = max(0, min(x - rect.x, rect.width))
                hy = max(0, min(y - rect.y, rect.height))
                surface.set_device_offset(-hx * scale, -hy * scale)
                Gtk.drag_set_icon_surface(context, surface)
        except (AttributeError, TypeError, ValueError):
            pass
        return True

    def _drag_end(self, _widget, _context):
        self._kinetic_back()
        if self.tap.state == self.tap.DRAGGING:
            self.tap.cancel()
        return False

    def _kinetic_off(self, widget):
        """Hold off the scrolled window's finger scrolling once a finger has
        grabbed an item (held still for HOLD_MS), so its slide drags the item
        instead of scrolling the view; _kinetic_back() turns it on again
        (lift, drag end, the next press, the compositor's right click)."""
        self._kinetic_back()
        scroller = widget.get_parent()
        if isinstance(scroller, Gtk.ScrolledWindow) and scroller.get_kinetic_scrolling():
            scroller.set_kinetic_scrolling(False)
            self._no_kinetic = scroller

    def _kinetic_back(self):
        scroller, self._no_kinetic = self._no_kinetic, None
        if scroller is not None:
            scroller.set_kinetic_scrolling(True)

    def _near(self, widget, x, y):
        """The item a finger meant when it landed just beside one (in the
        padding round its icon and name): probes a few points within half a
        finger's width."""
        reach = kitetouch.finger_px(widget) / 2.0
        for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0), (-1, -1), (1, -1), (-1, 1), (1, 1)):
            for step in (0.5, 1.0):
                hit = widget.get_path_at_pos(int(x + dx * reach * step), int(y + dy * reach * step))
                if hit is not None:
                    return hit
        return None

    def _toggle_path(self, widget, tree_path):
        """Selection mode: tick or untick one item."""
        if isinstance(widget, Gtk.IconView):
            if widget.path_is_selected(tree_path):
                widget.unselect_path(tree_path)
            else:
                widget.select_path(tree_path)
            widget.set_cursor(tree_path, None, False)
        else:
            sel = self.tree.get_selection()
            if sel.path_is_selected(tree_path):
                sel.unselect_path(tree_path)
            else:
                sel.select_path(tree_path)

    def set_select_mode(self, on):
        """Selection mode on or off: every item shows a tick box, and a tap or
        click ticks it (the window shows "N selected", Select all and Done)."""
        on = bool(on)
        if on == self.select_mode:
            return
        self.select_mode = on
        self.tap.reset()
        self._touch_press = None
        self._kinetic_back()
        self._grid_pix.ticks = on
        for tick in self._ticks:
            tick.set_visible(on)
        # the List layout keeps each item's size: make it measure them again
        for view in (self.compact, self.tiles):
            pad = view.get_item_padding()
            view.set_item_padding(pad + 1)
            view.set_item_padding(pad)
        self.columns["name"].queue_resize()
        for w in (self.grid, self.compact, self.tiles, self.tree):
            w.queue_draw()

    def _empty_pressed(self, widget, event):
        if event.button == 3:
            self.emit("menu", None, event)
            return True
        return False

    def _unselect(self, widget):
        if isinstance(widget, Gtk.IconView):
            widget.unselect_all()
        else:
            self.tree.get_selection().unselect_all()

    # ---------------------------------------------------------- type-ahead --
    def _key(self, widget, event):
        state = event.state & Gtk.accelerator_get_default_mod_mask()
        if state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.MOD1_MASK | Gdk.ModifierType.SUPER_MASK):
            return False
        ch = Gdk.keyval_to_unicode(event.keyval)
        if not ch or ch < 32 or ch == 127 or (ch == 32 and not self._typeahead):
            return False
        self._typeahead += chr(ch)
        if self._typeahead_timer:
            GLib.source_remove(self._typeahead_timer)
        self._typeahead_timer = GLib.timeout_add(1000, self._typeahead_reset)
        wanted = search.fold(self._typeahead)
        for row in self.filter:
            if search.fold(row[COL_NAME]).startswith(wanted):
                self.select_paths([names.path_of_row(row[COL_PATH])])
                break
        return True

    def _typeahead_reset(self):
        self._typeahead = ""
        self._typeahead_timer = 0
        return False

    # -------------------------------------------------------- drag and drop --
    TARGETS = [Gtk.TargetEntry.new("text/uri-list", 0, 0)]

    def _dnd(self, widget):
        actions = Gdk.DragAction.COPY | Gdk.DragAction.MOVE | Gdk.DragAction.LINK
        kitetouch.safe_drag(widget)
        widget.enable_model_drag_source(Gdk.ModifierType.BUTTON1_MASK, self.TARGETS, actions)
        widget.connect("drag-data-get", self._drag_get)
        widget.connect("drag-begin", self._drag_begin)
        widget.connect("drag-end", self._drag_end)
        widget.kite_dragged = self.selected_paths
        # a drop that says "moved" asks GTK to take the row away; the files' own news does that
        widget.connect("drag-data-delete", lambda w, _context: w.stop_emission_by_name("drag-data-delete"))
        self._dnd_dest(widget, highlight=True)

    def _dnd_dest(self, widget, highlight):
        actions = Gdk.DragAction.COPY | Gdk.DragAction.MOVE
        if highlight:
            widget.enable_model_drag_dest(self.TARGETS, actions)
        else:
            widget.drag_dest_set(0, self.TARGETS, actions)
        if isinstance(widget, Gtk.IconView):
            widget.accepts = lambda path: bool(self.filter[path][COL_IS_DIR])
            widget.does = lambda context, path, time: dragging.action(widget, context, self._folder_at(path), time)
        else:
            widget.connect("drag-motion", self._drag_over)
            widget.connect("drag-drop", self._drag_dropped)
        widget.connect("drag-data-received", self._drag_received)

    def _folder_at(self, tree_path):
        """The folder that a drop on the row TREE_PATH goes into: that one, else the one that is shown."""
        row = self._model_paths([tree_path]) if tree_path is not None else None
        entry = self.entries.get(row[0]) if row else None
        return row[0] if entry is not None and entry.is_dir else self.folder

    def _drag_over(self, widget, context, x, y, time):
        """Details, and an empty folder: GTK marks the row, and what would be done is ours to say."""
        if widget.drag_dest_find_target(context, None) == Gdk.Atom.intern("NONE", False):
            return False
        tree_path = None
        if widget is self.tree:
            Gtk.TreeView.do_drag_motion(widget, context, x, y, time)        # (it scrolls at the edges, too)
            hit = widget.get_dest_row_at_pos(x, y)
            tree_path = hit[0] if hit else None
            if tree_path is not None and self._folder_at(tree_path) != self.folder:
                widget.set_drag_dest_row(tree_path, Gtk.TreeViewDropPosition.INTO_OR_AFTER)
            else:
                widget.set_drag_dest_row(None, Gtk.TreeViewDropPosition.BEFORE)     # a file takes nothing in
        Gdk.drag_status(context, dragging.action(widget, context, self._folder_at(tree_path), time), time)
        return True

    @staticmethod
    def _drag_dropped(widget, context, _x, _y, time):
        target = widget.drag_dest_find_target(context, None)
        if target == Gdk.Atom.intern("NONE", False):
            return False
        widget.drag_get_data(context, target, time)
        return True

    def _drag_get(self, widget, _ctx, data, _info, _time):
        uris = [names.path_to_uri(p) for p in self.selected_paths()]
        data.set_uris(uris)

    def _drag_received(self, widget, ctx, x, y, data, _info, time):
        if isinstance(widget, Gtk.TreeView):
            widget.stop_emission_by_name("drag-data-received")      # GTK's own looks for a row
        if dragging.looked(widget, ctx, data):
            return
        if isinstance(widget, Gtk.TreeView):
            widget.set_drag_dest_row(None, Gtk.TreeViewDropPosition.BEFORE)
        uris = data.get_uris() or []
        paths = [p for p in (names.uri_to_path(u) for u in uris) if p]
        target = self.folder
        if isinstance(widget, (Gtk.IconView, Gtk.TreeView)):
            tree_path = None
            if isinstance(widget, Gtk.IconView):
                # PyGObject's override gives (path, position) or None, as
                # TreeView.get_dest_row_at_pos does (not GTK's bool first)
                item = widget.get_dest_item_at_pos(x, y)
                tree_path = item[0] if item else None
            else:
                hit = widget.get_dest_row_at_pos(x, y)
                tree_path = hit[0] if hit else None
            if tree_path is not None:
                row = self._model_paths([tree_path])
                if row and row[0] in self.entries and self.entries[row[0]].is_dir and row[0] not in paths:
                    target = row[0]
        if not paths or not target:
            Gtk.drag_finish(ctx, False, False, time)
            return
        op = dragging.operation(paths, target, dragging.mods_now(widget), ctx)
        Gtk.drag_finish(ctx, True, False, time)
        if all(os.path.dirname(p) == target for p in paths) and op == "move":
            return
        self.emit("dropped", paths, target, op)
