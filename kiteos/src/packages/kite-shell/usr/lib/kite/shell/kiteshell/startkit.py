"""What the parts of KiteOS Start (start.py, startapps.py, startresults.py,
startfoot.py) are made of: icons, key chips, one kind of thing to press, and
the two layouts."""
import hashlib
import os
import sys

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango  # noqa: E402

from . import appicon, startdata, tips  # noqa: E402

# App icons drawn once at each size and kept as PNGs: drawing ~40 SVG icons
# took half a second of every opening on the N4020.
ICON_CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"),
                          "kite-start", "icons")


def touch(event):
    """An enter made from a finger: no hover look on Start's tiles (owner,
    2026-12-07: no hover from touch)."""
    from .taskbar import from_touch
    return from_touch(event)


def kiteui():
    """KiteOS's shared toolkit."""
    lib = os.environ.get("KITE_UI_LIB", "/usr/lib/kite/ui")
    if os.path.isdir(lib) and lib not in sys.path:
        sys.path.append(lib)
    import kiteui as toolkit
    return toolkit


def style(widget, *names):
    ctx = widget.get_style_context()
    for name in names:
        ctx.add_class(name)
    return widget


def mark(widget, name, on):
    ctx = widget.get_style_context()
    (ctx.add_class if on else ctx.remove_class)(name)


def clear(box):
    for child in box.get_children():
        box.remove(child)
        child.destroy()


def label(text, *classes, end=Pango.EllipsizeMode.END, xalign=0.0):
    """One line of words that never makes Start wider: cut with "…"."""
    return style(Gtk.Label(label=text, xalign=xalign, ellipsize=end, max_width_chars=1), *classes)


def chip(text):
    """A key's name in its small box."""
    return style(Gtk.Label(label=text, valign=Gtk.Align.CENTER), "key")


def symbol(name, size=16):
    image = Gtk.Image.new_from_icon_name(name, Gtk.IconSize.MENU)
    image.set_pixel_size(size)
    return image


# -------------------------------------------------------------------- icons --
def cached_icon(theme, gicon, size, scale):
    """GICON drawn at SIZE (x SCALE), from ICON_CACHE when the icon file
    is no newer than the cached copy; None if the theme has no such icon.
    A package's files carry the time they were built, so the time the file
    was put there (ctime) counts too: an update's new drawing shows at once."""
    info = theme.lookup_by_gicon_for_scale(gicon, size, scale, Gtk.IconLookupFlags.FORCE_SIZE)
    if info is None:
        return None
    src = info.get_filename()
    path = None
    if src:
        key = hashlib.sha1(("%s|%d|%d" % (src, size, scale)).encode()).hexdigest()
        path = os.path.join(ICON_CACHE, key + ".png")
        try:
            put = os.stat(src)
            if os.path.getmtime(path) >= max(put.st_mtime, put.st_ctime):
                return GdkPixbuf.Pixbuf.new_from_file(path)
        except (OSError, GLib.Error):
            pass
    try:
        pb = info.load_icon()
    except GLib.Error:
        return None
    if path is not None:
        try:
            os.makedirs(ICON_CACHE, exist_ok=True)
            pb.savev(path + ".tmp", "png", [], [])
            os.replace(path + ".tmp", path)
        except (OSError, GLib.Error):
            pass
    return pb


class Icons:
    """The apps' icons as pictures, kept: the same app stands in the row of
    cards, in All Apps and in a search. Forgotten with the icon theme."""

    def __init__(self):
        self.kept = {}

    def clear(self):
        self.kept = {}

    def image(self, app, size, scale):
        key = (app["id"], size, scale)
        if key not in self.kept:
            gicon = appicon.of(app["info"]) or Gio.ThemedIcon.new("application-x-executable")
            pb = cached_icon(Gtk.IconTheme.get_default(), gicon, size, scale)
            self.kept[key] = Gdk.cairo_surface_create_from_pixbuf(pb, scale, None) if pb is not None else gicon
        found = self.kept[key]
        if isinstance(found, Gio.Icon):
            image = Gtk.Image.new_from_gicon(found, Gtk.IconSize.DIALOG)
            image.set_pixel_size(size)
            return image
        return Gtk.Image.new_from_surface(found)


def load_apps():
    apps, seen = [], set()
    for info in Gio.AppInfo.get_all():
        if not info.should_show() or not isinstance(info, Gio.DesktopAppInfo):
            continue
        aid = info.get_id()
        if aid in seen:
            continue
        seen.add(aid)
        apps.append({"id": aid, "name": info.get_display_name() or info.get_name(),
                     "generic": info.get_generic_name() or "",
                     "keywords": list(info.get_keywords() or []),
                     "categories": [c for c in (info.get_categories() or "").split(";") if c],
                     "exec": info.get_executable() or "", "info": info,
                     "command": info.get_commandline() or "",
                     "wmclass": info.get_startup_wm_class() or "",
                     "phone": info.get_string(startdata.PHONE_CATEGORY) or "",
                     "phone_name": info.get_string(startdata.PHONE_CATEGORY + "-Name") or ""})
    return apps


# ------------------------------------------------------------ a thing to press --
def soft_hover(widget):
    """The class "hover" while the pointer is on WIDGET; a finger gives none."""
    def enter(w, event):
        if not touch(event):
            mark(w, "hover", True)
        return False

    def leave(w, event):
        if event.detail != Gdk.NotifyType.INFERIOR:
            mark(w, "hover", False)
        return False
    widget.connect("enter-notify-event", enter)
    widget.connect("leave-notify-event", leave)


class Item(Gtk.Button):
    """A card, a row, a chip: WHAT it stands for (a tuple, start.py's activate)
    and WHERE it is ("card", "row", "cell", "result" ...). The keyboard, a
    finger and a screen reader have it as a button; the soft fill under the
    pointer is a class of its own, which a finger does not give."""

    def __init__(self, start, what, where, name, *classes):
        super().__init__(relief=Gtk.ReliefStyle.NONE, focus_on_click=False)
        self.start, self.what, self.where = start, what, where
        style(self, "item", *classes)
        self.get_accessible().set_name(name)
        self.connect("clicked", lambda _b: start.activate(self))
        soft_hover(self)
        self.connect("button-press-event", start.on_button)

    @property
    def key(self):
        """What start.json calls it: a desktop id or "folder:NAME"."""
        return startdata.fkey(self.what[1]) if self.what[0] == "folder" else self.what[1]


# ------------------------------------------------------------------- layouts --
class Cells(Gtk.Grid):
    """Items in COLUMNS equal columns, in the order of `keys`, all as high as
    the highest."""

    def __init__(self, columns, gap, line_gap, words=0):
        super().__init__(column_homogeneous=True, column_spacing=gap)
        self.columns, self.line_gap, self.words = columns, line_gap, words
        self.sizes = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.VERTICAL)
        self.keys = []
        self.items = {}
        self.first = 0          # the first one shown, and how many (a folder's page)
        self.most = None

    def fill(self, items):
        for child in list(self.items.values()):
            self.remove(child)
            child.destroy()
        self.items = {i.key: i for i in items}
        self.keys = list(self.items)
        self.arrange()

    def put(self, item):
        """One more, at the end."""
        self.items[item.key] = item
        self.keys.append(item.key)
        self.arrange()

    def arrange(self):
        """Two rows of the grid for a line: its items and the gap to the next one."""
        shown = self.keys[self.first:None if self.most is None else self.first + self.most]
        new = []
        for child in self.get_children():
            if getattr(child, "key", None) not in shown:
                self.remove(child)
        for n, key in reversed(list(enumerate(shown))):     # a Gtk.Grid counts its children from the last one put in
            item, (line, column) = self.items[key], divmod(n, self.columns)
            if item.get_parent() is self:
                self.child_set_property(item, "left-attach", column)
                self.child_set_property(item, "top-attach", 2 * line)
            else:
                self.sizes.add_widget(item)
                self.attach(item, column, 2 * line, 1, 1)
                new.append(item)
        for n in range(len(shown), self.columns):           # an empty place keeps the columns' width
            self.attach(_Blank(), n, 0, 1, 1)
        for line in range((len(shown) - 1) // self.columns):
            self.attach(_Blank(height_request=self.line_gap), 0, 2 * line + 1, 1, 1)
        self.show_all()
        if self.get_toplevel().is_toplevel():               # before, they do not have their font yet
            self.fit(new)

    def fit(self, items=None):
        """The names of ITEMS (all that are shown) in the room there is."""
        for item in self.shown_items() if items is None else items:
            fit_words(item.words, self.words)

    def shown_items(self):
        return [self.items[k] for k in self.keys if self.items[k].get_parent() is self and self.items[k].get_visible()]


class _Blank(Gtk.Box):
    key = None


class Columns(Gtk.Container):
    """All Apps: lines in two columns."""
    __gtype_name__ = "KiteStartColumns"
    sides = ((), ())            # GTK may walk the children before __init__ ends

    def __init__(self, gap):
        super().__init__()
        self.set_has_window(False)
        self.gap = gap
        self.sides = ([], [])

    def fill(self, left, right):
        for side in self.sides:
            for child in list(side):
                self.remove(child)
                child.destroy()
        for side, children in zip(self.sides, (left, right)):
            for child in children:
                child.set_parent(self)
                side.append(child)
        self.show_all()
        self.queue_resize()

    def children(self):
        return [c for side in self.sides for c in side]

    def do_add(self, child):
        child.set_parent(self)
        self.sides[0].append(child)

    def do_remove(self, child):
        for side in self.sides:
            if child in side:
                side.remove(child)
                child.unparent()
                self.queue_resize()

    def do_forall(self, _internals, callback, *data):
        for child in self.children():
            callback(child, *data)

    def do_child_type(self):
        return Gtk.Widget.__gtype__

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_get_preferred_width(self):
        return 200, 200

    def do_get_preferred_height(self):
        return self.do_get_preferred_height_for_width(max(200, self.get_allocated_width()))

    def do_get_preferred_height_for_width(self, _width):
        height = max(sum(c.get_preferred_height()[1] for c in side) for side in self.sides)
        return height, height

    def do_size_allocate(self, area):
        self.set_allocation(area)
        wide = (area.width - self.gap) // 2
        for col, side in enumerate(self.sides):
            y = area.y
            for child in side:
                high = child.get_preferred_height()[1]
                child.size_allocate(_rect(area.x + col * (wide + self.gap), y, wide, high))
                y += high


def _rect(x, y, width, height):
    r = Gdk.Rectangle()
    r.x, r.y, r.width, r.height = x, y, max(1, width), max(1, height)
    return r


SHOWN = 0.6             # a cut word shows at least so much of itself, or it is broken over two lines


def fit_words(words, width):
    """WORDS (two_lines) on a line WIDTH px wide: a word that is only a little too
    long (large text) ends in "…" and is not broken in two."""
    if words.get_lines() < 2:
        return
    each = words.get_text().split()
    wide = [words.create_pango_layout(w).get_pixel_size()[0] for w in each]
    if max(wide, default=0) <= width or max(wide) * SHOWN > width:
        return
    if len(each) > 1 and max(wide[:-1]) <= width and words.create_pango_layout(" ".join(each[:-1])).get_pixel_size()[0] <= width:
        words.set_line_wrap_mode(Pango.WrapMode.WORD)       # only the last one, and it has a line of its own
    else:
        words.set_line_wrap(False)
        words.set_lines(1)


def two_lines(text):
    """A name under an icon: up to two lines, then "…"."""
    words = Gtk.Label(label=text, justify=Gtk.Justification.CENTER, max_width_chars=11, lines=2,
                      ellipsize=Pango.EllipsizeMode.END, valign=Gtk.Align.START)
    tips.long_words(words)
    return words
