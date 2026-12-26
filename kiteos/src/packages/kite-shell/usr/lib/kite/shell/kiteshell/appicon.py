"""The icon of an installed app, the theme's own drawing first.

A web app installed from Brave or Chrome names its icon by file
(".../icons/hicolor/512x512/apps/brave-<id>-Default.png"), which no icon theme
can replace. When the theme in use has a drawing under that name (the KiteOS
theme draws the well-known ones: artwork/icons/kite-icons.py, "installed web
apps"), that one is shown, so the taskbar and Start stay one set (owner,
2026-12-15). The app's own name is asked first, because one address can be
two apps: WhatsApp Business is web.whatsapp.com again, told apart only by the
name the owner gave it (2026-12-20). A web app in another browser profile
("...-Profile 1", "...-Default_2") finds the drawing of its Default twin.
Everything else keeps the icon its desktop file asks for; phone apps' pictures
live elsewhere and are never touched.
"""
import os
import re

# brave-<32 letters a-p>-<profile>: the file name Chromium gives a web app's icon
_WEB_APP = re.compile(r"^(brave|chrome|chromium|msedge|vivaldi)-([a-p]{32})-(.+)$")


def pictures():
    """The shared kitepic module (/usr/lib/kite/ui): sharp pictures."""
    import sys
    lib = os.environ.get("KITE_UI_LIB", "/usr/lib/kite/ui")
    if os.path.isdir(lib) and lib not in sys.path:
        sys.path.append(lib)
    import kitepic
    return kitepic


def _slug(label):
    """"WhatsApp Business" -> "whatsapp-business", as the theme names brands."""
    return re.sub(r"[^a-z0-9]+", "-", (label or "").lower()).strip("-")


def themed_name(path, lookup, label=None):
    """The icon name to use instead of the picture PATH, or None. LOOKUP(name)
    gives the file the theme in use has for a name, or None; LABEL is the app's
    name. hicolor does not count: that is the app's own picture again."""
    if not path or "/icons/hicolor/" not in path:
        return None
    name = os.path.splitext(os.path.basename(path))[0]
    tries = [name]
    web = _WEB_APP.match(name)
    if web:
        tries = [_slug(label)] + tries + [f"{web.group(1)}-{web.group(2)}-Default"]
    for wanted in dict.fromkeys(t for t in tries if t):
        found = lookup(wanted)
        if found and "/hicolor/" not in found:
            return wanted
    return None


def of(info):
    """INFO (a Gio.AppInfo, or None) -> its Gio.Icon, or None."""
    from gi.repository import Gio, Gtk
    icon = info.get_icon() if info is not None else None
    if not isinstance(icon, Gio.FileIcon):
        return icon

    def lookup(name):
        theme = Gtk.IconTheme.get_default()
        found = theme.lookup_icon(name, 48, 0) if theme is not None else None
        return found.get_filename() if found is not None else None
    name = themed_name(icon.get_file().get_path(), lookup, info.get_name())
    return Gio.ThemedIcon.new(name) if name else icon


# ---- as large to the eye as its neighbours: the dock ----
SEEN = .66                      # how much of its box an icon fills to the eye, KiteOS's own on average
LIMIT = .12                     # at most so much larger or smaller than it is drawn

_even = {}


def outline(picture):
    """(left, top, right, foot) of what is drawn in PICTURE, in its pixels, or None."""
    width, height, stride, data = picture.get_width(), picture.get_height(), picture.get_rowstride(), picture.get_pixels()
    rows = [max(data[y * stride + 3:y * stride + width * 4:4]) > 12 for y in range(height)]
    columns = [max(data[x * 4 + 3:(height - 1) * stride + width * 4:stride]) > 12 for x in range(width)]
    if not any(rows) or not any(columns):
        return None
    return columns.index(True), rows.index(True), width - columns[::-1].index(True), height - rows[::-1].index(True)


def weigh(picture, found):
    """(how much of its box PICTURE fills to the eye, its middle by weight): the
    filled area and the outline FOUND have the same say."""
    from gi.repository import GdkPixbuf
    small = picture.scale_simple(40, 40, GdkPixbuf.InterpType.BILINEAR)
    data, stride = small.get_pixels(), small.get_rowstride()
    alpha = [data[y * stride + 3:y * stride + 160:4] for y in range(40)]
    total = float(sum(map(sum, alpha))) or 1.0
    middle = (sum(sum(row[c] for row in alpha) * (c + .5) for c in range(40)) / total / 40,
              sum(sum(row) * (r + .5) for r, row in enumerate(alpha)) / total / 40)
    size = float(max(picture.get_width(), picture.get_height()))
    wide, high = (found[2] - found[0]) / size, (found[3] - found[1]) / size
    return (total / 255 / 1600 * wide * high) ** .5, middle


def balanced(load, box):
    """A surface of BOX x BOX pixels with the icon LOAD(size) gives, as large to
    the eye as others and by its weight in the middle, never cut off; or None."""
    import cairo
    from gi.repository import Gdk
    picture = load(box)
    found = outline(picture) if picture is not None and picture.get_has_alpha() else None
    if found is None:
        return None
    seen, middle = weigh(picture, found)
    longest = max(found[2] - found[0], found[3] - found[1])
    own = int(round(box * min(max((SEEN / seen) ** .5, 1 - LIMIT), 1 + LIMIT, box / float(longest))))
    for _again in range(4):                     # what is really drawn at that size decides
        picture = load(own) or picture
        found = outline(picture)
        if found is None or max(found[2] - found[0], found[3] - found[1]) <= box:
            break
        own -= 1
    if found is None:
        return None

    def place(weight, low, up):
        return max(-low, min(box - up, int(round(box / 2.0 - weight * own))))
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, box, box)
    cr = cairo.Context(surface)
    Gdk.cairo_set_source_pixbuf(cr, picture, place(middle[0], found[0], found[2]), place(middle[1], found[1], found[3]))
    cr.paint()
    return surface


def even(gicon, size, scale):
    """The icon GICON as a surface SIZE units large, evened out with KiteOS's
    other icons for a row where few stand side by side. None for an icon that
    is not the KiteOS theme's: others fill their square, and stay as they are.
    Drawn once for each size, until forget() (another icon theme)."""
    from gi.repository import GLib, Gtk
    theme = Gtk.IconTheme.get_default()
    if theme is None or gicon is None:
        return None
    key = (gicon.to_string(), size, scale)
    if key not in _even:
        def load(px):
            info = theme.lookup_by_gicon_for_scale(gicon, px, 1, Gtk.IconLookupFlags.FORCE_SIZE)
            try:
                return info.load_icon()
            except (AttributeError, GLib.Error):
                return None
        info = theme.lookup_by_gicon_for_scale(gicon, size, scale, 0)
        own = "/icons/KiteOS/" in ((info.get_filename() if info else None) or "")
        surface = _even[key] = balanced(load, size * scale) if own else None
        if surface is not None:
            surface.set_device_scale(scale, scale)
    return _even[key]


def show(image, gicon, size, evened=False):
    """GICON in the Gtk.Image IMAGE, SIZE units large; EVENED: for the dock."""
    from gi.repository import Gtk
    surface = even(gicon, size, image.get_scale_factor()) if evened else None
    if surface is not None:
        image.set_from_surface(surface)
    else:
        image.set_from_gicon(gicon, Gtk.IconSize.LARGE_TOOLBAR)
    image.set_pixel_size(size)


def forget():
    _even.clear()
