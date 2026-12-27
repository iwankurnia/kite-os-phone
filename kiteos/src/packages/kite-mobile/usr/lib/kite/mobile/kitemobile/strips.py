"""A page's content as pictures that the compositor moves while the page glides.

GTK 3 paints the whole window for each step of a scrolled page and the compositor
takes all of it over again: ten million bytes written, read and sent, sixty times
a second. Here the content is painted once, in strips of STRIP px. While the page
moves they lie as subsurfaces UNDER the window, which has a hole where the page
is; a step is then a message with a few numbers, and one new strip now and then.
What lies over the page (title row, tabs, buttons) stays in the window as it is.

    ground      the page's colour and Mica, one surface, plain pixels
    strips      the content, as high as the window at most: cut at its edges, so
                that the window keeps its size for whoever moves it
    window      GTK's own, clear over the page

At rest the page is in the window again, painted from the same strips; they
take the place of the picture GTK keeps itself. What the content wants painted
again comes from GDK (the viewport's invalidate handler).

The first frame of a glide has the most to do, so what can be is done before:
a finger that lands on the page has the strips and the ground laid under the
window, where nobody sees them (`warm`), and they stay there for a while after
the page has stopped. Then the window alone is painted when the page moves.

GTK knows whole px only, three pixels of this screen: a page that is slow moved
in jerks. The strips stand on the screen's own pixels (`fine`).

Needs wl_subcompositor and wp_viewporter; without them, with KITE_STRIPS=0 and
for content that is not in a viewport nothing changes: GTK does it.
"""
import ctypes
import math
import mmap
import os
import weakref
import struct

import gi

gi.require_version("Gtk", "3.0")
import cairo  # noqa: E402
from gi.repository import GLib, Gtk  # noqa: E402

from . import motion  # noqa: E402

STRIP = 96                      # px: two rows at most are painted at once
SPARE = 2                       # strips ready beyond the edge the page moves to, one less beyond the other
MORE = 1                        # px of the next strip that each has below: between two whole px it shows a part of them
BEHIND = 5                      # s after another window came in front their memory goes
HANDFUL = 3                     # strips laid at once for a finger that has only just landed
COOL = 5                        # s after the last finger they are taken from under the window: it is one picture again
ARGB32 = 0
_P, _U, _I = ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int32
_INVALID = ctypes.CFUNCTYPE(None, _P, _P)
_RELEASE = ctypes.CFUNCTYPE(None, _P, _P)
MATCH_DATA = 1 << 4             # G_SIGNAL_MATCH_DATA


class _BufferListener(ctypes.Structure):
    _fields_ = [("release", _RELEASE)]


class Wayland:
    """The few requests of Wayland's own that this needs, on GTK's connection."""
    WANTED = {b"wl_compositor": 4, b"wl_subcompositor": 1, b"wl_shm": 1, b"wp_viewporter": 1}

    def __init__(self, display):
        self.base = base = motion.Library(display)
        self.wl = base.wl
        self.faces = {name: ctypes.c_void_p.in_dll(self.wl, name.decode() + "_interface") for name in
                      (b"wl_compositor", b"wl_subcompositor", b"wl_shm", b"wl_shm_pool", b"wl_buffer", b"wl_surface",
                       b"wl_subsurface", b"wl_region")}
        self.faces[b"wp_viewport"] = motion.Interface(b"wp_viewport", 1, *base.messages(
            (("destroy", ""), ("set_source", "ffff"), ("set_destination", "ii"))), 0, None)
        port = (_P * 2)(ctypes.addressof(self.faces[b"wp_viewport"]), ctypes.addressof(self.faces[b"wl_surface"]))
        calls = (motion.Message * 2)(motion.Message(b"destroy", b"", None),
                                     motion.Message(b"get_viewport", b"no", ctypes.cast(port, ctypes.POINTER(_P))))
        self.keep = [port, calls]
        self.faces[b"wp_viewporter"] = motion.Interface(b"wp_viewporter", 1, 2, calls, 0, None)
        self.found = base.bind({name: (self.faces[name], version) for name, version in self.WANTED.items()})
        self.all_there = set(self.found) == set(self.WANTED)
        if self.all_there:
            self.nowhere = self.make(self.found[b"wl_compositor"], 1, b"wl_region")     # an empty region: takes no touches
            self.listener = _BufferListener(_RELEASE(self._released))
            self.busy = {}                      # wl_buffer -> the Picture the compositor still reads

    def make(self, proxy, opcode, kind, *values):
        """A request that makes an object of KIND; VALUES as ctypes, None where the new one's number goes."""
        version = self.wl.wl_proxy_get_version(proxy)
        return self.base.marshal(_P(proxy), _U(opcode), ctypes.byref(self.faces[kind]), _U(version), _U(0), *(values or (_P(None),)))

    def send(self, proxy, opcode, *values, last=False):
        self.base.marshal(_P(proxy), _U(opcode), _P(None), _U(self.wl.wl_proxy_get_version(proxy)), _U(1 if last else 0), *values)

    def _released(self, _data, buffer):
        picture = self.busy.pop(buffer, None)
        if picture is not None:
            picture.read = True


class Picture:
    """Memory the compositor can read, with a Cairo surface on it."""

    def __init__(self, wayland, width, height, scale):
        self.way, self.width, self.height, self.scale = wayland, width, height, scale
        w, h = width * scale, height * scale
        self.size = w * h * 4
        fd = os.memfd_create("kite-strip", os.MFD_CLOEXEC)
        try:
            os.ftruncate(fd, self.size)
            self.memory = mmap.mmap(fd, self.size)
            pool = wayland.make(wayland.found[b"wl_shm"], 0, b"wl_shm_pool", _P(None), ctypes.c_int(fd), _I(self.size))
            self.buffer = wayland.make(pool, 0, b"wl_buffer", _P(None), _I(0), _I(w), _I(h), _I(w * 4), _U(ARGB32))
            wayland.send(pool, 1, last=True)
        finally:
            os.close(fd)
        wayland.wl.wl_proxy_add_listener(self.buffer, ctypes.byref(wayland.listener), None)
        self.surface = cairo.ImageSurface.create_for_data(self.memory, cairo.FORMAT_ARGB32, w, h, w * 4)
        self.surface.set_device_scale(scale, scale)
        self.read = True                        # the compositor has taken it over
        self.version = 0                        # counts what was painted into it

    def lend(self):
        self.read = False
        self.way.busy[self.buffer] = self

    def close(self):
        self.way.busy.pop(self.buffer, None)
        self.way.send(self.buffer, 0, last=True)
        self.surface.finish()
        self.surface = None
        try:
            self.memory.close()
        except BufferError:                     # Cairo lets go of it with the last reference
            pass


class Layer:
    """A subsurface under the window PARENT (a wl_surface)."""

    def __init__(self, wayland, parent):
        self.way = wayland
        self.surface = wayland.make(wayland.found[b"wl_compositor"], 0, b"wl_surface")
        self.sub = wayland.make(wayland.found[b"wl_subcompositor"], 1, b"wl_subsurface", _P(None), _P(self.surface), _P(parent))
        self.port = wayland.make(wayland.found[b"wp_viewporter"], 1, b"wp_viewport", _P(None), _P(self.surface))
        wayland.send(self.surface, 5, _P(wayland.nowhere))
        wayland.send(self.sub, 3, _P(parent))   # right under the window: over what was put there before
        self.index = None                       # which strip of its page
        self.shown = None                       # what it shows, and how it is cut
        self.at = None

    def show(self, picture, y, top, height, x=0, left=0, width=None):
        """PICTURE from TOP on (parts of a px too), HEIGHT of it, at Y in the window; sideways the same with LEFT, WIDTH and X."""
        way = self.way
        width = picture.width if width is None else width
        if self.at != (x, y):
            self.at = (x, y)
            way.send(self.sub, 1, _I(x), _I(y))
        want = (picture, picture.version, top, height, left, width)
        if self.shown != want:
            if self.shown is None or self.shown[:2] != want[:2]:
                way.send(self.surface, 8, _I(picture.scale))
                way.send(self.surface, 1, _P(picture.buffer), _I(0), _I(0))
                way.send(self.surface, 9, _I(0), _I(0), _I(picture.width * picture.scale), _I(picture.height * picture.scale))
                picture.lend()
            way.send(self.port, 1, _I(round(left * 256)), _I(round(top * 256)), _I(width << 8), _I(height << 8))
            way.send(self.port, 2, _I(width), _I(height))
            self.shown = want
            way.send(self.surface, 6)

    def hide(self):
        if self.shown is not None:
            self.shown = None
            self.way.send(self.port, 1, *[_I(-256)] * 4)
            self.way.send(self.port, 2, _I(-1), _I(-1))
            self.way.send(self.surface, 1, _P(None), _I(0), _I(0))
            self.way.send(self.surface, 6)

    def close(self):
        for proxy in (self.port, self.sub, self.surface):
            self.way.send(proxy, 0, last=True)


_state = {"looked": False, "wayland": None}


def wayland():
    """The process's Wayland, or None where a page has to be moved by GTK."""
    if not _state["looked"]:
        _state["looked"] = True
        display = motion.wl_display() if os.environ.get("KITE_STRIPS") != "0" else None
        if display:
            try:
                found = Wayland(display)
                _state["wayland"] = found if found.all_there else None
            except (OSError, AttributeError, ValueError) as e:
                print("kitemobile: pages are moved by GTK: %s" % e, flush=True)
    return _state["wayland"]


_c = {}
_windows = weakref.WeakValueDictionary()        # a viewport's GdkWindow -> the Strips of what is in it


@_INVALID
def _invalid(window, region):
    """GDK's news of what has to be painted again; one function for good, as GDK calls it to the window's end."""
    strips = _windows.get(window)
    if strips is not None:
        strips.invalidated(region)


def _gdk():
    if not _c:
        gdk, cairo_c, gobject = ctypes.CDLL("libgdk-3.so.0"), ctypes.CDLL("libcairo.so.2"), ctypes.CDLL("libgobject-2.0.so.0")
        gdk.gdk_window_set_invalidate_handler.argtypes = [_P, _P]
        gdk.gdk_window_set_invalidate_handler.restype = None
        cairo_c.cairo_region_get_extents.argtypes = [_P, _P]
        cairo_c.cairo_region_get_extents.restype = None
        for name in ("g_signal_handlers_block_matched", "g_signal_handlers_unblock_matched"):
            getattr(gobject, name).argtypes = [_P, ctypes.c_int, ctypes.c_uint, _U, _P, _P, _P]
            getattr(gobject, name).restype = ctypes.c_uint
        _c.update(gdk=gdk, cairo=cairo_c, gobject=gobject)
    return _c


def spans(value, height, content):
    """[(index, y, top, high)]: which strips a window HEIGHT high shows of CONTENT px when VALUE is
    at its upper edge (below 0: pulled down), where, and which part of each. Whole numbers, but for TOP when VALUE
    is none: the window is made of whole px, and what lies between two of them is cut from the pictures."""
    out = []
    value, part = math.floor(value), value - math.floor(value)
    first = max(0, value // STRIP)
    for index in range(first, (max(0, min(content, value + height)) + STRIP - 1) // STRIP):
        y = index * STRIP - value
        top, end = max(0, -y), min(STRIP, content - index * STRIP, height - y)
        if end > top:
            out.append((index, y + top, top + part if part else top, end - top))
    return out


def see_through(widget):
    """There is a hole in WIDGET's window. GTK tells the compositor that nothing can be seen through a window, again each
    time it lays something out; GDK passes on what holds at the end of the painting. So say it while painting."""
    window = widget.get_toplevel().get_window()
    if window is not None:
        window.set_opaque_region(cairo.Region())


def solid(widget):
    """The hole is closed again: as GTK says it itself."""
    top = widget.get_toplevel()
    if top.get_window() is not None and not top.get_app_paintable() and \
            top.get_style_context().get_background_color(top.get_state_flags()).alpha >= 1:
        top.get_window().set_opaque_region(cairo.Region(cairo.RectangleInt(
            0, 0, top.get_allocated_width(), top.get_allocated_height())))


def beside(x, width):
    """(place, left, wide): a picture WIDTH px wide, with one clear px more at each side, shown X px (parts too) to the right
    of where it belongs, and cut at the window's edges; None when nothing of it is in sight."""
    place = max(0, math.floor(x))
    left = place - x + 1                        # in the picture, whose own first px is clear
    wide = min(width - place, math.ceil(width + x) if x < 0 else width)
    return (place, left, wide) if wide > 0 else None


class Slides:
    """Pictures side by side under the window of WIDGET (Home's pages), moved by the compositor: a step is a message, where the
    window was painted and sent again as far as they reach."""

    def __init__(self, widget):
        self.widget = widget
        self.layers = {}                        # which picture -> its Layer
        self.free = []
        widget.connect("unrealize", lambda *_: self.close())

    def ready(self):
        """Whether it can be done here and now; else the window paints them."""
        top = self.widget.get_toplevel()
        window = top.get_window() if isinstance(top, Gtk.Window) else None
        return window is not None and self.widget.get_mapped() and wayland() is not None and bool(motion.wl_surface(window))

    def picture(self, width, height, scale):
        """For a page of that size: draw at (1, 0) into its .surface."""
        return Picture(wayland(), width + 2, height, scale)

    def show(self, places, y):
        """PLACES: {which: (picture, x)}. Seen with the window's next frame."""
        width = self.widget.get_allocated_width()
        left, _top = self.widget.translate_coordinates(self.widget.get_toplevel(), 0, 0)
        seen = {which: (picture, beside(x, width)) for which, (picture, x) in places.items()}
        for which in [w for w in self.layers if w not in seen or seen[w][1] is None]:
            layer = self.layers.pop(which)
            layer.hide()
            self.free.append(layer)
        for which, (picture, at) in seen.items():
            if at is None:
                continue
            layer = self.layers.get(which)
            if layer is None:
                surface = motion.wl_surface(self.widget.get_toplevel().get_window())
                layer = self.layers[which] = self.free.pop() if self.free else Layer(wayland(), surface)
            layer.show(picture, y, 0, picture.height, left + at[0], at[1], at[2])

    def hide(self):
        """Nothing lies there from the window's next frame on."""
        for layer in self.layers.values():
            layer.hide()
            self.free.append(layer)
        self.layers = {}

    def close(self):
        self.hide()
        for layer in self.free:
            layer.close()
        self.free = []


class Strips:
    """For the ScrolledWindow of KINETIC, whose content is in a Gtk.Viewport and
    is moved upwards and downwards only. GROUND(cr) paints what lies under it."""

    def __init__(self, kinetic, ground):
        self.kinetic, self.sw, self.ground = kinetic, kinetic.sw, ground
        self.port = self.window = self.pointer = None
        self.kept = {}                          # index -> Picture
        self.dirty = {}                         # index -> (top, foot) that has to be painted
        self.layers = []                        # Layers, one for each strip in sight, used again
        self.under = self.floor = None          # the ground's Layer and Picture
        self.gliding = self.over = False        # OVER: its scroller is destroyed
        self.laid = False                       # floor and strips lie under the window, seen or not
        self.cool = 0
        self.clock = self.adj = self.surface = self.size = None
        self.link = self.follow = 0
        sw = self.sw
        self.last, self.way = 0, 1              # where the page was a frame ago, which way it goes
        self.watch = None                       # (window, handler): is it the one in front?
        self.timer = 0
        sw.connect("draw", self._draw)
        sw.connect("map", self._mapped)
        sw.connect("unmap", lambda *_: self.forget())
        sw.connect("destroy", self._gone)
        sw.connect("size-allocate", self._sized)

    def _gone(self, *_):
        self.over = True
        _windows.pop(self.pointer, None)
        self.port = self.window = self.pointer = None

    # -- what is there
    def _content(self):
        inner = self.sw.get_child()
        return inner.get_child() if isinstance(inner, Gtk.Viewport) else None

    def _ready(self):
        """True when the content is painted by us. The viewport tells us from then on what is out of date."""
        port = self.sw.get_child()
        if self.over or not isinstance(port, Gtk.Viewport) or port.get_child() is None or port.get_bin_window() is None or \
                self.sw.get_policy()[0] != Gtk.PolicyType.NEVER or wayland() is None:
            return False
        window = port.get_bin_window()
        if window is not self.window:
            _windows.pop(self.pointer, None)
            self.port, self.window, self.pointer = port, window, hash(window)
            _windows[self.pointer] = self
            self._drop()
            _gdk()["gdk"].gdk_window_set_invalidate_handler(self.pointer, ctypes.cast(_invalid, _P))
        return True

    def value(self):
        """What is at the upper edge, pulled past the end or not."""
        return int(self.sw.get_vadjustment().get_value() + round(self.kinetic.over))

    def fine(self):
        """The same while it moves, on the screen's own pixels."""
        scale = self.sw.get_scale_factor()
        return round((self.sw.get_vadjustment().get_value() + self.kinetic.over) * scale) / scale

    def _high(self):
        return self.window.get_height()

    def invalidated(self, region):
        """From GDK, in the content's coordinates: a widget wants to be painted."""
        box = (ctypes.c_int * 4)()
        _gdk()["cairo"].cairo_region_get_extents(region, ctypes.byref(box))
        _x, y, _w, h = box
        for index in list(self.kept):
            top, foot = y - index * STRIP, y + h - index * STRIP
            if foot > 0 and top < STRIP + MORE:
                was = self.dirty.get(index)
                top, foot = max(0, top), min(STRIP + MORE, foot)
                self.dirty[index] = (min(top, was[0]), max(foot, was[1])) if was else (top, foot)

    def _paint(self, index):
        """Bring one strip up to date -> its Picture, and whether anything was painted."""
        width, scale = self.sw.get_allocated_width(), self.sw.get_scale_factor()
        picture = self.kept.get(index)
        if picture is not None and (picture.width, picture.scale) != (width, scale):
            self.kept.pop(index).close()
            picture = None
        if picture is None:
            picture = self.kept[index] = Picture(wayland(), width, STRIP + MORE, scale)
            self.dirty[index] = (0, STRIP + MORE)
        part = self.dirty.pop(index, None)
        if part is None:
            return picture, False
        content = self._content()
        place = content.get_allocation()
        cr = cairo.Context(picture.surface)
        cr.rectangle(0, part[0], width, part[1] - part[0])
        cr.clip()
        cr.set_operator(cairo.OPERATOR_CLEAR)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        cr.translate(place.x, place.y - index * STRIP)
        content.draw(cr)
        picture.surface.flush()
        picture.version += 1
        return picture, True

    def _tidy(self, value, height):
        """Keep what is in sight and a little beyond."""
        first, last = value // STRIP - SPARE + (self.way > 0), (value + height) // STRIP + SPARE - (self.way < 0)
        for index in [i for i in self.kept if not first <= i <= last]:
            self.kept.pop(index).close()
            self.dirty.pop(index, None)

    # -- at rest: in the window
    def _draw(self, sw, cr):
        if not self._ready():
            return False                        # GTK's own way
        if self.gliding:
            see_through(sw)
            cr.set_operator(cairo.OPERATOR_CLEAR)
            cr.paint()
            cr.set_operator(cairo.OPERATOR_OVER)
        else:
            value, height = self.value(), sw.get_allocated_height()
            _x0, y0, _x1, y1 = cr.clip_extents()
            for index, y, top, high in spans(value, height, self._high()):
                if y < y1 and y + high > y0:
                    picture, _new = self._paint(index)
                    cr.save()
                    cr.rectangle(0, y, picture.width, high)
                    cr.clip()
                    cr.set_source_surface(picture.surface, 0, y - top)
                    cr.paint()
                    cr.restore()
            self._tidy(value, height)
        self.kinetic.bar.paint(cr)
        return True

    # -- in motion: under the window
    def _floor(self):
        """The ground in a surface of its own -> the window's wl_surface, or None where it cannot be."""
        if not self.sw.get_mapped() or self.sw.get_opacity() < 1 or not self._ready():
            return None
        top = self.sw.get_toplevel()
        surface = motion.wl_surface(top.get_window())
        if not surface or self.sw.translate_coordinates(top, 0, 0) != (0, 0):
            return None
        if self.laid:
            return surface
        self.size = (self.sw.get_allocated_width(), self.sw.get_allocated_height())
        size = (top.get_allocated_width(), top.get_allocated_height())
        if self.under is None:
            self.under = Layer(wayland(), surface)
        if self.floor is None or (self.floor.width, self.floor.height) != size:
            if self.floor is not None:
                self.floor.close()
            self.floor = Picture(wayland(), *size, 1)
        cr = cairo.Context(self.floor.surface)
        if top.get_app_paintable():             # a surface of the shell paints its own (GROUND)
            cr.set_operator(cairo.OPERATOR_CLEAR)
            cr.paint()
            cr.set_operator(cairo.OPERATOR_OVER)
        else:
            Gtk.render_background(top.get_style_context(), cr, 0, 0, *size)
        self.ground(cr)
        self.floor.surface.flush()
        self.floor.version += 1
        solid = wayland().make(wayland().found[b"wl_compositor"], 1, b"wl_region")
        wayland().send(solid, 1, _I(0), _I(0), _I(size[0]), _I(size[1]))
        wayland().send(self.under.surface, 4, _P(solid))        # Home and whatever else is behind need no painting
        wayland().send(solid, 0, last=True)
        self.under.show(self.floor, 0, 0, size[1])
        self.surface, self.laid = surface, True
        return surface

    def warm(self):
        """A finger has landed on the page, and may move it in a moment."""
        self._cool_later()
        if self.gliding or self.kinetic.held is False or self._floor() is None:
            return False
        left = self._lay(self.fine(), HANDFUL)[2]
        self.sw.queue_draw_area(0, 0, 1, 1)     # what lies under the window comes with a frame of the window's
        if left:
            GLib.timeout_add(12, self.warm)
        return False

    def glide(self):
        """The page begins to move."""
        if self.gliding or self.kinetic.axis != Gtk.Orientation.VERTICAL or self._floor() is None:
            return
        self.gliding = self.sw.get_toplevel().kite_gliding = True
        if self.cool:
            GLib.source_remove(self.cool)
            self.cool = 0
        # the viewport stays where it is until the page has stopped: moving it paints the whole window
        self.adj = self.sw.get_vadjustment()
        _gdk()["gobject"].g_signal_handlers_block_matched(hash(self.adj), MATCH_DATA, 0, 0, None, None, hash(self.port))
        self.clock = self.sw.get_toplevel().get_window().get_frame_clock()
        self.link = self.clock.connect("paint", self._step)
        self.follow = self.adj.connect("value-changed", lambda _a: self.moved())
        self.last = self.fine()
        self.sw.queue_draw()

    def _cool_later(self):
        if self.cool:
            GLib.source_remove(self.cool)
        self.cool = GLib.timeout_add_seconds(COOL, self._cooled)

    def _cooled(self):
        self.cool = 0
        if self.laid and not self.gliding:
            self._take_up()
            if self.sw.get_mapped():
                self.sw.queue_draw_area(0, 0, 1, 1)
        return False

    def _take_up(self):
        """Nothing lies under the window any more, from its next frame on."""
        self.laid = False
        for layer in self.layers:
            layer.hide()
        if self.under is not None:
            self.under.hide()


    def moved(self):
        """Another place: a frame of the window, in which GTK paints no more than the bar's strip."""
        self.kinetic.bar.repaint()

    def _step(self, _clock):
        """In the frame's painting, after GTK's: everything is laid out, and what is said
        here goes to the compositor with the window's own frame."""
        if not self.gliding or not self._ready():
            return
        value = self.fine()
        painted, now, _left = self._lay(value)
        self._tidy(math.floor(value), self.sw.get_allocated_height())
        if self.dirty.keys() & now:
            self.moved()
        elif not painted and value != self.last:
            self._ahead(now, value - self.last)
        self.last = value

    def _lay(self, value, most=99):
        """The strips for VALUE in their places, MOST new ones -> whether any had to be painted, which they are, and
        whether some are left."""
        wanted = spans(value, self.sw.get_allocated_height(), self._high())
        while len(self.layers) < len(wanted):
            self.layers.append(Layer(wayland(), self.surface))
        # a strip stays on its layer as long as it is in sight
        have = {layer.index: layer for layer in self.layers if layer.shown is not None}
        now = {index for index, *_rest in wanted}
        for index, layer in list(have.items()):
            if index not in now:
                layer.hide()
                del have[index]
        free, painted = [layer for layer in self.layers if layer.shown is None], False
        for index, y, top, high in wanted:
            picture = self.kept.get(index)
            if index not in have:
                most -= 1
                if most < 0:                    # each is a megabyte for the compositor to take over
                    return painted, now, True
            if picture is not None and not picture.read and index in self.dirty and index in have:
                fresh = False                   # the compositor still reads it: with the next frame
            else:
                picture, fresh = self._paint(index)
            layer = have.get(index)
            if layer is None:
                layer = free.pop()
                layer.index = index
            layer.show(picture, y, top, high)
            painted = painted or fresh
        return painted, now, False

    def _ahead(self, now, step):
        """A frame that needed no new strip paints the next one: one with two in it would be late."""
        self.way = 1 if step > 0 else -1
        edge = max(now, default=0) if step > 0 else min(now, default=0)
        for index in range(edge + self.way, edge + self.way * (SPARE + 1), self.way):
            if 0 <= index * STRIP < self._high() and (index not in self.kept or index in self.dirty):
                self._paint(index)
                return

    def rest(self):
        """The page has stopped, or something else begins: into the window with it."""
        if not self.gliding:
            return
        self.gliding = self.sw.get_toplevel().kite_gliding = False
        self.clock.disconnect(self.link)
        self.adj.disconnect(self.follow)
        self._cool_later()                      # the next flick finds everything where it is
        whole = round(self.adj.get_value())
        if whole != self.adj.get_value():       # GTK's own place for it is a whole px
            self.adj.set_value(whole)
        gobject = _gdk()["gobject"]
        gobject.g_signal_handlers_unblock_matched(hash(self.adj), MATCH_DATA, 0, 0, None, None, hash(self.port))
        self.kinetic.bar.quiet = True
        self.adj.value_changed()                # the viewport follows
        self.kinetic.bar.quiet = False
        self.kinetic.settle_picture()
        solid(self.sw)
        self.sw.queue_draw()

    def _sized(self, _sw, allocation):
        if (allocation.width, allocation.height) != self.size:
            if self.gliding:
                self.rest()                     # the keyboard, another way up
            if self.laid:
                self._take_up()

    # -- memory: 14 to 16 MB for a page as long as the screen or longer
    def _mapped(self, *_):
        top = self.sw.get_toplevel()
        if isinstance(top, Gtk.Window) and self.watch is None:
            self.watch = (top, top.connect("notify::is-active", self._in_front))

    def _in_front(self, top, _what):
        """Behind another app, or Home, the window's own picture is enough."""
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        if not top.is_active():
            self.timer = GLib.timeout_add_seconds(BEHIND, self._behind)

    def _behind(self):
        self.timer = 0
        if not self.gliding:
            self._drop()
            if self.sw.get_mapped():
                self.sw.queue_draw_area(0, 0, 1, 1)     # the compositor lets go of the strips with a frame of the window's
        return False

    def _drop(self):
        if self.laid and not self.gliding:
            self._take_up()
        for picture in self.kept.values():
            picture.close()
        self.kept.clear()
        self.dirty.clear()

    def forget(self):
        """The page is not on the screen: nothing of it is kept."""
        if self.watch is not None:
            self.watch[0].disconnect(self.watch[1])
            self.watch = None
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        if self.gliding:
            self.rest()
        if self.cool:
            GLib.source_remove(self.cool)
            self.cool = 0
        self._drop()
        old = self.layers + ([self.under] if self.under is not None else [])
        self.layers, self.under = [], None
        if old:                                 # later: they are on the screen until the window's next frame
            GLib.timeout_add(500, lambda: [layer.close() for layer in old] and False)
        if self.floor is not None:
            self.floor.close()
            self.floor = None
