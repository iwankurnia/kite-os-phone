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
        self.marshal = wl.wl_proxy_marshal_flags            # variadic: every argument is given its type
        self.marshal.restype = ctypes.c_void_p
        self.display = gdk.gdk_wayland_display_get_wl_display(hash(display))
        self.globals = {}
        self._find()
        if len(self.globals) < len(WANTED):
            raise RuntimeError("the compositor has no subsurfaces")
        self.pixel = self._clear_pixel()

    def iface(self, name):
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
            if interface in WANTED and interface not in self.globals:
                version = min(version, WANTED[interface])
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

    def close(self):
        self.wayland.send(self.sub, 0, destroy=True)
        self.wayland.send(self.surface, 0, destroy=True)
        self.wayland.wl.wl_display_flush(self.wayland.display)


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
    return True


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
        self._attach()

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
        self.wayland.context(self.sink)
        self.sink.set_window_handle(self.under.surface)
        self.place()
        self._turned()
        return True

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
