"""Pictures and icons that are sharp on a scaled screen (owner, 2026-12-16:
"in all place make sure the icon always looks sharp no matter the size").

A GdkPixbuf has no scale: Gtk.Image and the cell renderers show one of its
pixels per unit, and on a 125 % screen (GTK scale 2) it is stretched. GTK does
this right by itself for an icon given by NAME (Gtk.Image.new_from_icon_name
with set_pixel_size): use that where it will do. For a picture loaded by hand,
load it SCALE times as large and show it as a surface from here:

    image = kitepic.file_image(path, 48)                     # a file, 48 units
    image.set_from_surface(kitepic.surface(pixbuf, 48))      # a pixbuf with pixels to spare

Never take the scale from Gdk.Display.get_primary_monitor(): Wayland has none.
"""
import cairo
import gi

gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf  # noqa: E402


def scale_of(widget=None):
    """The GTK scale WIDGET is drawn at; without one (or before it is in a
    window) the first screen's."""
    if widget is not None:
        return max(1, widget.get_scale_factor())
    display = Gdk.Display.get_default()
    monitor = display.get_monitor(0) if display is not None and display.get_n_monitors() else None
    return max(1, monitor.get_scale_factor()) if monitor is not None else 1


def density(width, height, size):
    """How many pixels go to one unit when a WIDTH x HEIGHT picture is shown
    with its longer side SIZE units long. Never under 1: a smaller picture
    keeps its own size and is not blown up."""
    return max(1.0, max(width, height) / float(size))


def surface(pixbuf, size):
    """PIXBUF as a surface at most SIZE units long; pixels beyond that make it
    sharper, not larger."""
    # (Gdk.cairo_surface_create_from_pixbuf crashes without a display)
    out = cairo.ImageSurface(cairo.FORMAT_ARGB32, pixbuf.get_width(), pixbuf.get_height())
    cr = cairo.Context(out)
    Gdk.cairo_set_source_pixbuf(cr, pixbuf, 0, 0)
    cr.paint()
    k = density(pixbuf.get_width(), pixbuf.get_height(), size)
    out.set_device_scale(k, k)
    return out


def file_surface(path, size, scale=None):
    """The picture file PATH fitted into SIZE x SIZE units. Raises GLib.Error
    when it cannot be read."""
    px = size * (scale or scale_of())
    return surface(GdkPixbuf.Pixbuf.new_from_file_at_scale(path, px, px, True), size)


def file_image(path, size, scale=None):
    """A Gtk.Image of the picture file PATH (see file_surface)."""
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk
    return Gtk.Image.new_from_surface(file_surface(path, size, scale))
