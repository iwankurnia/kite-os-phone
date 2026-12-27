"""A moving picture UNDER a GTK window: Camera's viewfinder and Video's film.

GTK 3 draws with the processor. With gtksink or gtkglsink each frame becomes
part of GTK's own picture of the window: copied, and at 1080 x 2220 sent to
the graphics chip as a whole, 30 times a second. Here GStreamer's waylandsink
hands each frame to the compositor as it is (a DMABuf from the decoder or the
camera is not copied at all), and the graphics chip puts the window over it.

    picture = Picture()             a widget: a hole in the window
    picture.sink                    the waylandsink for the pipeline, or None
    picture.ready()                 before the pipeline starts, each time
    picture.set_turn("90r")         as videoflip's directions

Photographs go the same way (Pixels, Sprite): the compositor gets the picture once
and cuts, scales and moves it, so a pinch or a swipe draws nothing here.

What lies over the hole (buttons, subtitles, the countdown) is ordinary GTK
and is drawn only when it changes, not with each frame.

How: a wl_surface of our own is a subsurface of the window, placed below it,
and waylandsink makes the picture a subsurface of that (it must be below:
waylandsink by itself lies over the window and hides every button). The
window is see-through where the hole is. Spoken with ctypes over GTK's own
connection, as kitemobile/motion.py; how to give waylandsink that connection
is from kite-phone (kitephone/client/video.py).

Without Wayland, waylandsink or the compositor's part, `sink` is None and the
app takes the way it has on a laptop.
"""
import ctypes
import math
import mmap
import os

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gst", "1.0")
import cairo  # noqa: E402
from gi.repository import Gdk, GLib, Gst, Gtk  # noqa: E402

DESTROY = 1                     # WL_MARSHAL_FLAG_DESTROY
_state = {"wayland": None}
_GLOBAL = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_char_p, ctypes.c_uint32)
_REMOVE = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32)
WANTED = {b"wl_compositor": 4, b"wl_subcompositor": 1, b"wl_shm": 1}
VIEWPORTER = b"wp_viewporter"   # cuts and scales a surface's picture on the graphics chip


class _Message(ctypes.Structure):
    _fields_ = [("name", ctypes.c_char_p), ("signature", ctypes.c_char_p), ("types", ctypes.POINTER(ctypes.c_void_p))]


class _Interface(ctypes.Structure):
    _fields_ = [("name", ctypes.c_char_p), ("version", ctypes.c_int), ("method_count", ctypes.c_int),
                ("methods", ctypes.POINTER(_Message)), ("event_count", ctypes.c_int), ("events", ctypes.POINTER(_Message))]


class _Listener(ctypes.Structure):
    _fields_ = [("added", _GLOBAL), ("removed", _REMOVE)]


class _Wayland:
    """The three globals a surface of our own needs."""

    def __init__(self):
        display = Gdk.Display.get_default()
        if type(display).__name__ != "GdkWaylandDisplay":
            raise RuntimeError("not on Wayland")
        gdk = self.gdk = ctypes.CDLL("libgdk-3.so.0")
        gst = self.gst = ctypes.CDLL("libgstreamer-1.0.so.0")
        gwl = self.gwl = ctypes.CDLL("libgstwayland-1.0.so.0")
        wl = self.wl = ctypes.CDLL("libwayland-client.so.0")
        one = [ctypes.c_void_p]
        for function, res, args in (
                (gdk.gdk_wayland_display_get_wl_display, ctypes.c_void_p, one),
                (gdk.gdk_wayland_window_get_wl_surface, ctypes.c_void_p, one),
                (gwl.gst_wl_display_handle_context_new, ctypes.c_void_p, one),
                (gst.gst_element_set_context, None, one * 2), (gst.gst_context_unref, None, one),
                (wl.wl_proxy_get_version, ctypes.c_uint32, one), (wl.wl_proxy_destroy, None, one),
                (wl.wl_proxy_add_listener, ctypes.c_int, one * 3), (wl.wl_proxy_create_wrapper, ctypes.c_void_p, one),
                (wl.wl_proxy_wrapper_destroy, None, one), (wl.wl_proxy_set_queue, None, one * 2),
                (wl.wl_display_create_queue, ctypes.c_void_p, one), (wl.wl_event_queue_destroy, None, one),
                (wl.wl_display_roundtrip_queue, ctypes.c_int, one * 2), (wl.wl_display_flush, ctypes.c_int, one)):
            function.restype, function.argtypes = res, args
        # Not CDLL: that lets another thread have Python for each call, and with one that draws the next call waits 5 ms
        quick = ctypes.PyDLL("libwayland-client.so.0")
        wl.wl_proxy_get_version = quick.wl_proxy_get_version
        wl.wl_proxy_get_version.restype, wl.wl_proxy_get_version.argtypes = ctypes.c_uint32, one
        self.marshal = quick.wl_proxy_marshal_flags         # variadic: every argument is given its type
        self.marshal.restype = ctypes.c_void_p
        self.display = gdk.gdk_wayland_display_get_wl_display(hash(display))
        self.globals = {}
        self._viewport_interfaces()
        self._find()
        if not all(name in self.globals for name in WANTED):
            raise RuntimeError("the compositor has no subsurfaces")
        self.pixel = self._clear_pixel()

    def _viewport_interfaces(self):
        """wp_viewporter and wp_viewport (stable/viewporter.xml), as wayland-scanner
        would write them: libwayland does not carry them."""
        def table(*messages):
            array = (_Message * len(messages))()
            for i, (name, signature, types) in enumerate(messages):
                kinds = (ctypes.c_void_p * max(1, len(types)))(*types)
                self._keep.append(kinds)
                array[i] = _Message(name, signature, ctypes.cast(kinds, ctypes.POINTER(ctypes.c_void_p)))
            self._keep.append(array)
            return len(messages), array
        self._keep = []
        none = [None] * 4
        self.viewport_iface = _Interface(b"wp_viewport", 1, *table(
            (b"destroy", b"", []), (b"set_source", b"ffff", none), (b"set_destination", b"ii", none[:2])), 0, None)
        surface = ctypes.addressof(ctypes.c_void_p.in_dll(self.wl, "wl_surface_interface"))
        self.viewporter_iface = _Interface(b"wp_viewporter", 1, *table(
            (b"destroy", b"", []), (b"get_viewport", b"no", [ctypes.addressof(self.viewport_iface), surface])), 0, None)

    def iface(self, name):
        own = {"wp_viewporter": "viewporter_iface", "wp_viewport": "viewport_iface"}.get(name)
        if own:
            return ctypes.c_void_p(ctypes.addressof(getattr(self, own)))
        return ctypes.c_void_p(ctypes.addressof(ctypes.c_void_p.in_dll(self.wl, name + "_interface")))

    def _find(self):
        """On an event queue of our own, so that nothing of GTK's is handled
        in the middle of it."""
        wl = self.wl
        queue = wl.wl_display_create_queue(self.display)
        wrapper = wl.wl_proxy_create_wrapper(self.display)
        wl.wl_proxy_set_queue(wrapper, queue)
        registry = self.make(wrapper, 1, "wl_registry", ctypes.c_void_p(None))

        def added(_data, reg, name, interface, version):
            if (interface in WANTED or interface == VIEWPORTER) and interface not in self.globals:
                version = min(version, WANTED.get(interface, 1))
                self.globals[interface] = self.marshal(
                    ctypes.c_void_p(reg), ctypes.c_uint32(0), self.iface(interface.decode()), ctypes.c_uint32(version),
                    ctypes.c_uint32(0), ctypes.c_uint32(name), ctypes.c_char_p(interface), ctypes.c_uint32(version),
                    ctypes.c_void_p(None))
        listener = _Listener(_GLOBAL(added), _REMOVE(lambda *_a: None))
        wl.wl_proxy_add_listener(registry, ctypes.byref(listener), None)
        wl.wl_display_roundtrip_queue(self.display, queue)
        wl.wl_proxy_destroy(registry)
        wl.wl_proxy_wrapper_destroy(wrapper)
        for proxy in self.globals.values():
            wl.wl_proxy_set_queue(proxy, None)              # GTK's queue from here on
        wl.wl_event_queue_destroy(queue)

    def make(self, proxy, opcode, interface, *args):
        """A request that makes a new object (its new_id is a NULL in ARGS)."""
        return self.marshal(ctypes.c_void_p(proxy), ctypes.c_uint32(opcode), self.iface(interface),
                            ctypes.c_uint32(self.wl.wl_proxy_get_version(proxy)), ctypes.c_uint32(0), *args)

    def send(self, proxy, opcode, *args, destroy=False):
        self.marshal(ctypes.c_void_p(proxy), ctypes.c_uint32(opcode), ctypes.c_void_p(None),
                     ctypes.c_uint32(self.wl.wl_proxy_get_version(proxy)), ctypes.c_uint32(DESTROY if destroy else 0), *args)

    def _clear_pixel(self):
        """A wl_buffer of one see-through pixel: a surface without a picture is
        not there, and neither is what hangs on it."""
        fd = os.memfd_create("kite-under", os.MFD_CLOEXEC)
        try:
            os.ftruncate(fd, mmap.PAGESIZE)
            pool = self.make(self.globals[b"wl_shm"], 0, "wl_shm_pool", ctypes.c_void_p(None), ctypes.c_int32(fd),
                             ctypes.c_int32(mmap.PAGESIZE))
            self.wl.wl_display_flush(self.display)
            i = ctypes.c_int32
            pixel = self.make(pool, 0, "wl_buffer", ctypes.c_void_p(None), i(0), i(1), i(1), i(4), ctypes.c_uint32(0))
            self.send(pool, 1, destroy=True)
        finally:
            os.close(fd)
        return pixel

    def context(self, element):
        """Give ELEMENT GTK's connection."""
        context = self.gwl.gst_wl_display_handle_context_new(self.display)
        if context:
            self.gst.gst_element_set_context(hash(element), context)
            self.gst.gst_context_unref(context)


def fixed(value):
    """A wl_fixed_t: 24 bits, a point, 8 bits."""
    return ctypes.c_int32(int(round(value * 256)))


class _Under:
    """The surface below one window."""

    def __init__(self, wayland, gdk_window):
        self.wayland = wayland
        parent = wayland.gdk.gdk_wayland_window_get_wl_surface(hash(gdk_window))
        if not parent:
            raise RuntimeError("the window has no surface yet")
        none = ctypes.c_void_p(None)
        self.surface = wayland.make(wayland.globals[b"wl_compositor"], 0, "wl_surface", none)
        self.sub = wayland.make(wayland.globals[b"wl_subcompositor"], 1, "wl_subsurface", none,
                                ctypes.c_void_p(self.surface), ctypes.c_void_p(parent))
        i = ctypes.c_int32
        wayland.send(self.sub, 3, ctypes.c_void_p(parent))              # place_below the window
        wayland.send(self.sub, 5)                                      # set_desync: frames do not wait for GTK
        wayland.send(self.surface, 1, ctypes.c_void_p(wayland.pixel), i(0), i(0))
        wayland.send(self.surface, 2, i(0), i(0), i(1), i(1))
        wayland.send(self.surface, 6)

    def commit(self):
        """What was asked of the pictures on this surface since the last time
        appears, all of it in one frame."""
        self.wayland.send(self.surface, 6)
        self.wayland.wl.wl_display_flush(self.wayland.display)

    def close(self):
        self.wayland.send(self.sub, 0, destroy=True)
        self.wayland.send(self.surface, 0, destroy=True)
        self.wayland.wl.wl_display_flush(self.wayland.display)


class Pixels:
    """A picture in memory that the compositor reads: made on any thread (the
    drawing into it is what takes time), shown by a Sprite."""

    def __init__(self, width, height):
        self.width, self.height, self.stride = width, height, width * 4
        self.fd = os.memfd_create("kite-picture", os.MFD_CLOEXEC)
        os.ftruncate(self.fd, self.stride * height)
        self.map = mmap.mmap(self.fd, self.stride * height)

    def surface(self):
        """A cairo surface (no alpha) that draws straight into it."""
        return cairo.ImageSurface.create_for_data(self.map, cairo.FORMAT_RGB24, self.width, self.height, self.stride)

    def close(self):
        if self.fd >= 0:
            os.close(self.fd)
            self.fd = -1
            try:
                self.map.close()
            except BufferError:                 # a cairo surface still looks at it: it goes with that
                pass


class Sprite:
    """One picture under the window, placed, cut and scaled by the graphics
    chip: moving or zooming it draws nothing. UNDER.commit() shows what place()
    asked for."""

    def __init__(self, wayland_, under, pixels):
        self.wayland, self.under, self.pixels = wayland_, under, pixels
        w, none, i = wayland_, ctypes.c_void_p(None), ctypes.c_int32
        self.surface = w.make(w.globals[b"wl_compositor"], 0, "wl_surface", none)
        self.sub = w.make(w.globals[b"wl_subcompositor"], 1, "wl_subsurface", none, ctypes.c_void_p(self.surface),
                          ctypes.c_void_p(under.surface))
        self.viewport = w.make(w.globals[VIEWPORTER], 1, "wp_viewport", none, ctypes.c_void_p(self.surface))
        pool = w.make(w.globals[b"wl_shm"], 0, "wl_shm_pool", none, i(pixels.fd), i(pixels.stride * pixels.height))
        self.buffer = w.make(pool, 0, "wl_buffer", none, i(0), i(pixels.width), i(pixels.height), i(pixels.stride),
                             ctypes.c_uint32(1))        # XRGB8888
        w.send(pool, 1, destroy=True)
        self.shown = False

    def place(self, x, y, width, height, view):
        """The whole picture would lie at X, Y, WIDTH x HEIGHT (any fraction);
        only what is inside VIEW (x, y, w, h: whole units) is shown. The place
        inside is exact to 1/256 of a pixel of the picture, so that a slow
        finger moves it smoothly although surfaces stand on whole units."""
        left, top = max(view[0], math.ceil(x - 1e-6)), max(view[1], math.ceil(y - 1e-6))
        right = min(view[0] + view[2], math.floor(x + width + 1e-6))
        bottom = min(view[1] + view[3], math.floor(y + height + 1e-6))
        w = self.wayland
        if right - left < 1 or bottom - top < 1:
            self.hide()
            return
        kx, ky = self.pixels.width / float(width), self.pixels.height / float(height)
        sx, sy = max(0.0, (left - x) * kx), max(0.0, (top - y) * ky)
        # never a hair past the picture's edge: that would be a protocol error
        sw = min((right - left) * kx, self.pixels.width - sx - 1 / 128.0)
        sh = min((bottom - top) * ky, self.pixels.height - sy - 1 / 128.0)
        if sw < 1 / 64.0 or sh < 1 / 64.0:
            self.hide()
            return
        w.send(self.viewport, 1, fixed(sx), fixed(sy), fixed(sw), fixed(sh))
        w.send(self.viewport, 2, ctypes.c_int32(right - left), ctypes.c_int32(bottom - top))
        w.send(self.sub, 1, ctypes.c_int32(left), ctypes.c_int32(top))
        if not self.shown:
            self.shown = True
            i = ctypes.c_int32
            w.send(self.surface, 1, ctypes.c_void_p(self.buffer), i(0), i(0))
            w.send(self.surface, 2, i(0), i(0), i(1 << 20), i(1 << 20))
        w.send(self.surface, 6)

    def hide(self):
        if self.shown:
            self.shown = False
            i = ctypes.c_int32
            self.wayland.send(self.surface, 1, ctypes.c_void_p(None), i(0), i(0))
            self.wayland.send(self.surface, 6)

    def close(self):
        w = self.wayland
        for proxy in (self.viewport, self.sub, self.surface, self.buffer):
            w.send(proxy, 0, destroy=True)
        self.pixels.close()


def wayland():
    """The process's _Wayland, or None (said once)."""
    if _state["wayland"] is None:
        _state["wayland"] = False
        if os.environ.get("KITE_MEDIA_UNDER") != "0":
            try:
                _state["wayland"] = _Wayland()
            except (OSError, AttributeError, RuntimeError, ValueError) as e:
                print("kitemedia: pictures are drawn by GTK: %s" % e, flush=True)
    return _state["wayland"] or None


def see_through(window):
    """WINDOW can show what is under it. Call it before the window is shown;
    the parts that are not a hole draw their own ground."""
    visual = window.get_screen().get_rgba_visual()
    if visual is None:
        return False
    window.set_visual(visual)
    window.set_app_paintable(True)
    window.get_style_context().add_class("kk-see-through")
    window.connect("draw", _ground)
    return True


def _ground(window, cr):
    """GTK leaves the ground of such a window to us: the page's colour while
    nothing under it is to be seen."""
    ctx = window.get_style_context()
    if not ctx.has_class("kk-see-through"):
        found, c = ctx.lookup_color("kite_page")
        cr.set_source_rgb(*((c.red, c.green, c.blue) if found else (0.95, 0.95, 0.95)))
        cr.paint()
    return False


class Picture(Gtk.DrawingArea):
    """The hole, and the sink whose picture shows in it. INSET (left, top,
    right, bottom): how much of the widget the picture leaves free."""
    __gtype_name__ = "KiteMediaPicture"

    def __init__(self):
        super().__init__()
        self.sink = None
        self.under = None
        self.turn = "identity"
        self.shown = False
        self.given = False                      # the sink has been told to draw here
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.wayland = wayland()
        if self.wayland is not None:
            self.sink = Gst.ElementFactory.make("waylandsink", None)
            if self.sink is None:
                self.wayland = None
                print("kitemedia: no waylandsink: pictures are drawn by GTK", flush=True)
        self.connect("size-allocate", lambda *_: self.place())
        self.connect("map", self._mapped)
        self.connect("unmap", self._unmapped)

    def do_draw(self, cr):
        cr.set_operator(cairo.OPERATOR_SOURCE)
        if self.sink is None or not self.shown:
            cr.set_source_rgb(0, 0, 0)          # until the first frame is there: no look at Home behind
        else:
            cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        return False

    def set_shown(self, shown):
        """The first frame is there (or the picture is over): open or close the hole."""
        if shown != self.shown:
            self.shown = shown
            self.queue_draw()

    # -- the surface
    def _mapped(self, *_):
        if self._attach() and self.given:       # it went and came back with its page: a new surface
            self._give()

    def _attach(self):
        window = self.get_toplevel().get_window() if self.get_mapped() else None
        if self.wayland is None or window is None or self.under is not None:
            return self.under is not None
        try:
            self.under = _Under(self.wayland, window)
        except RuntimeError as e:
            print("kitemedia: %s" % e, flush=True)
            return False
        self.get_toplevel().queue_draw()        # the surface's place counts from the window's next frame
        return True

    def _unmapped(self, *_):
        if self.under is not None:
            self.sink.set_window_handle(0)
            self.under.close()
            self.under = None

    def ready(self):
        """The sink knows where to draw. False: it cannot (not on the screen)."""
        if self.sink is None or not self._attach():
            return False
        if self.get_allocated_height() < 2:     # mapped, and not yet laid out: the sink refuses a window without a size
            self.get_toplevel().check_resize()
            if self.get_allocated_height() < 2:
                return False
        self.given = True
        self._give()
        return True

    def _give(self):
        self.wayland.context(self.sink)
        self.sink.set_window_handle(self.under.surface)
        self.place()
        self._turned()

    def place(self):
        """The picture's room, in the window's units."""
        if self.under is None:
            return
        spot = self.translate_coordinates(self.get_toplevel(), 0, 0)
        width, height = self.get_allocated_width(), self.get_allocated_height()
        if spot is None or width < 2 or height < 2:
            return
        self.sink.set_render_rectangle(spot[0], spot[1], width, height)
        if self.shown:                          # a picture that stands still is drawn again in its new place
            self.sink.expose()
        GLib.idle_add(self._commit)

    def _commit(self):
        top = self.get_toplevel()
        if isinstance(top, Gtk.Window) and top.get_mapped():
            self.queue_draw()
        return False

    def set_turn(self, direction):
        self.turn = direction
        self._turned()

    def _turned(self):
        if self.sink is not None and self.sink.find_property("rotate-method") is not None:
            Gst.util_set_object_arg(self.sink, "rotate-method", self.turn)
