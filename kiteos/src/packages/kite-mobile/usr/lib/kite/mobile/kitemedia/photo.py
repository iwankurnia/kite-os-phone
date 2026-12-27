"""Photographs under the window: the compositor holds the picture as a texture,
and a swipe or a pinch only says where it goes (under.Sprite). GTK draws
nothing while a finger moves.

    layer = Layer(widget)           over WIDGET's area
    layer.usable                    False: draw with cairo, as on a laptop
    layer.put(key, pixels(pixbuf))  pixels() on a worker thread: it is the slow part
    layer.show([(key, x, y, w, h)]) these, in one frame; the others are hidden
"""
import cairo
from gi.repository import Gdk

from . import under

LONGEST = 3200                  # px: 3200 x 2400 is 29 MB here and again on the graphics chip


def pixels(pixbuf, longest=LONGEST):
    """PIXBUF as under.Pixels, at most LONGEST px on its longer side; what is
    see-through lies on light grey."""
    w, h = pixbuf.get_width(), pixbuf.get_height()
    k = min(1.0, longest / float(max(w, h)))
    out = under.Pixels(max(1, round(w * k)), max(1, round(h * k)))
    surface = out.surface()
    cr = cairo.Context(surface)
    if pixbuf.get_has_alpha():
        cr.set_source_rgb(0.92, 0.92, 0.92)
        cr.paint()
    cr.scale(out.width / float(w), out.height / float(h))
    Gdk.cairo_set_source_pixbuf(cr, pixbuf, 0, 0)
    cr.get_source().set_filter(cairo.FILTER_GOOD if k < 1 else cairo.FILTER_FAST)
    cr.paint()
    surface.flush()
    return out


class Layer:
    """COLOUR (red, green, blue): what no picture covers; None: nothing is there."""

    def __init__(self, widget, colour=(0, 0, 0)):
        self.widget, self.colour = widget, colour
        self.ground = self.ground_at = None
        self.wayland = under.wayland()
        self.usable = self.wayland is not None and under.VIEWPORTER in self.wayland.globals
        self.under = None
        self.sprites = {}                       # key -> Sprite
        widget.connect("unmap", lambda *_: self.detach())

    def attach(self):
        if self.under is None and self.usable and self.widget.get_mapped():
            window = self.widget.get_toplevel().get_window()
            try:
                self.under = under._Under(self.wayland, window)
                if self.colour is not None:     # made first: under all the others
                    dot = under.Pixels(1, 1)
                    cr = cairo.Context(dot.surface())
                    cr.set_source_rgb(*self.colour)
                    cr.paint()
                    cr.get_target().flush()
                    self.ground, self.ground_at = under.Sprite(self.wayland, self.under, dot), None
                self.widget.get_toplevel().queue_draw_area(0, 0, 1, 1)      # its place counts from the window's next frame
            except RuntimeError as e:
                print("kitemedia: %s" % e, flush=True)
                self.usable = False
        return self.under is not None

    def detach(self):
        for key in list(self.sprites):
            self.drop(key)
        if self.ground is not None:
            self.ground.close()
            self.ground = None
        if self.under is not None:
            self.under.close()
            self.under = None

    def put(self, key, made):
        """MADE (pixels) is the picture KEY from now on."""
        if not self.attach():
            made.close()
            return False
        old = self.sprites.pop(key, None)
        self.sprites[key] = under.Sprite(self.wayland, self.under, made)
        if old is not None:
            old.close()
        return True

    def changed(self, key):
        """Something was drawn into the picture KEY: the compositor takes it anew when it is shown next."""
        if key in self.sprites:
            self.sprites[key].shown = False

    def has(self, key):
        return key in self.sprites

    def drop(self, key):
        sprite = self.sprites.pop(key, None)
        if sprite is not None:
            sprite.close()

    def keep(self, keys):
        for key in [k for k in self.sprites if k not in keys]:
            self.drop(key)

    def show(self, places):
        if self.under is None:
            return
        spot = self.widget.translate_coordinates(self.widget.get_toplevel(), 0, 0) or (0, 0)
        view = (spot[0], spot[1], self.widget.get_allocated_width(), self.widget.get_allocated_height())
        shown = set()
        if self.ground is not None and self.ground_at != view:
            self.ground.place(*view, view)
            self.ground_at = view
        for key, x, y, width, height in places:
            sprite = self.sprites.get(key)
            if sprite is not None:
                sprite.place(view[0] + x, view[1] + y, width, height, view)
                shown.add(key)
        for key, sprite in self.sprites.items():
            if key not in shown:
                sprite.hide()
        self.under.commit()
