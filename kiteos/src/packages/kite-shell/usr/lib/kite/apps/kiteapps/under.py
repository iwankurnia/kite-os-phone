"""A moving picture UNDER a GTK window: Video's film, Camera's preview.

GTK 3 draws a window with the processor. With its own video sinks each frame is
taken out of the graphics chip, painted into the window's picture and sent back
with it, 60 times a second at 1080p60. Here GStreamer's waylandsink hands each
frame to the compositor as it is, and the graphics chip scales it and puts the
window over it. What lies over the picture (the controls, subtitles) is ordinary
GTK and is drawn only when it changes.

    hole = Hole()                   a widget: a hole in the window, black until there is a picture
    hole.sink                       the waylandsink for the pipeline; None: draw with GTK's sinks
    hole.start(go)                  before the pipeline starts, each time: GO() once the sink has its place
    hole.show_picture(True)         the first frame is there (False: over)

How: a surface of our own is a subsurface of the window, placed below it, and
waylandsink makes the picture a subsurface of that (by itself it would lie over
the window and hide the controls). The window is see-through where the hole is.
Spoken with ctypes over GTK's own Wayland connection. From the phone's
kitemedia/under.py; what a laptop needs besides: windows that are resized (Room),
colours that are right (make_sink), and a window that says which of it is opaque,
so that what it covers may rest (docs/HANDOFF.md, "Covered windows rest").

Without Wayland, waylandsink or the compositor's part `sink` is None.
"""
import ctypes
import mmap
import os
import re
import sys

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Gst", "1.0")
gi.require_version("GstVideo", "1.0")
import cairo  # noqa: E402
from gi.repository import Gdk, GLib, Gst, GstVideo, Gtk  # noqa: E402,F401  (GstVideo: the sink's overlay calls)

from . import common  # noqa: E402

common.use_toolkit()
import kiteui  # noqa: E402

DESTROY = 1                     # WL_MARSHAL_FLAG_DESTROY
NO_FRAME_MS = 500           # a window that gets no frames within this is not to be seen
DRAG_S, LATELY_S = 0.2, 0.25                # s: a change so soon after another is a drag; how long Wayfire may be behind
EDGE = 96                   # px the hole is smaller than the picture in a drag
# 0 to 255 made 16 to 235 (and the colours 16 to 240), before a unit that takes it for that anyway
NARROW = {"contrast": 0.859, "brightness": 13.7, "saturation": 1.023}
CORNER = 8                      # px: a window's round corners are not opaque
SEE_THROUGH = "kite-see-through"        # the window's class while there is a hole in it (kite-ui.css)
_state = {"wayland": None}
_GLOBAL = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_char_p, ctypes.c_uint32)
_REMOVE = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32)
WANTED = {b"wl_compositor": 4, b"wl_subcompositor": 1, b"wl_shm": 1}


class _Listener(ctypes.Structure):
    _fields_ = [("added", _GLOBAL), ("removed", _REMOVE)]


class _Wayland:
    """What our own surfaces need of the compositor."""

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
        if not all(name in self.globals for name in WANTED):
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
            i = ctypes.c_int32
            pool = self.make(self.globals[b"wl_shm"], 0, "wl_shm_pool", ctypes.c_void_p(None), i(fd), i(mmap.PAGESIZE))
            self.wl.wl_display_flush(self.display)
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
    """The surface below one window, on which the sink puts the picture. It does not wait for the window's
    own frames (set_desync): wlroots would then hold back a frame the sink sends meanwhile until its
    next one, for which the sink waits in turn, and the film would stand still."""

    def __init__(self, wayland_, gdk_window):
        self.wayland = w = wayland_
        parent = w.gdk.gdk_wayland_window_get_wl_surface(hash(gdk_window))
        if not parent:
            raise RuntimeError("the window has no surface yet")
        none, i = ctypes.c_void_p(None), ctypes.c_int32
        self.surface = w.make(w.globals[b"wl_compositor"], 0, "wl_surface", none)
        self.sub = w.make(w.globals[b"wl_subcompositor"], 1, "wl_subsurface", none, ctypes.c_void_p(self.surface),
                          ctypes.c_void_p(parent))
        w.send(self.sub, 3, ctypes.c_void_p(parent))            # place_below the window
        w.send(self.sub, 5)                                     # set_desync
        w.send(self.surface, 1, ctypes.c_void_p(w.pixel), i(0), i(0))
        w.send(self.surface, 2, i(0), i(0), i(1), i(1))
        self.commit()

    def commit(self):
        """The place the sink asked for counts from here on."""
        self.wayland.send(self.surface, 6)
        self.wayland.wl.wl_display_flush(self.wayland.display)

    def close(self):
        self.wayland.send(self.sub, 0, destroy=True)
        self.wayland.send(self.surface, 0, destroy=True)
        self.wayland.wl.wl_display_flush(self.wayland.display)


class Room:
    """How large the picture may be, and the hole over it, while the window's size changes (no GTK).

    The picture follows just after the window's own frame. That is right for one change (maximised, snapped).
    While somebody drags the window's edge Wayfire goes on showing an older frame of the window, for as long as
    the program is behind the pointer, but moves the picture at once, and tells nobody. So in a drag the picture is as
    small as the window was lately, and the hole EDGE px smaller still: the window draws black around it, and never shows
    what is behind the window."""

    def __init__(self):
        self.lately = []                        # (when, width, height)
        self.dragging = False

    def change(self, now, width, height):
        self.dragging = bool(self.lately) and now - self.lately[-1][0] < DRAG_S
        self.lately = [was for was in self.lately if now - was[0] < LATELY_S] if self.dragging else []
        self.lately.append((now, width, height))

    def settle(self):
        """The size has not changed for a while."""
        self.dragging, self.lately = False, self.lately[-1:]

    def picture(self):
        return min(w for _t, w, _h in self.lately), min(h for _t, _w, h in self.lately)

    def hole(self):
        less = EDGE if self.dragging else 0
        width, height = self.picture()
        return max(0, width - less), max(0, height - less)


def wayland():
    """The process's _Wayland, or None (said once)."""
    if _state["wayland"] is None:
        _state["wayland"] = False
        try:
            _state["wayland"] = _Wayland()
        except (OSError, AttributeError, RuntimeError, ValueError) as e:
            print("kiteapps.under: GTK draws the picture: %s" % e, file=sys.stderr)
    return _state["wayland"] or None


_mends = {}                 # a film's colour description -> how the video unit is set for it (mend_for)


def _bars(turn, colours):
    """The seven colour bars, described as COLOURS, made RGB by the element TURN: [(r, g, b)], or None."""
    pipe = Gst.parse_launch(
        "videotestsrc num-buffers=1 pattern=smpte ! video/x-raw,format=NV12,width=224,height=96,colorimetry=%s ! "
        "%s ! video/x-raw,format=RGBx ! appsink name=out sync=false" % (colours, turn))
    pipe.set_state(Gst.State.PLAYING)
    sample = pipe.get_by_name("out").emit("try-pull-sample", 2 * Gst.SECOND)
    try:
        if sample is None:
            return None
        buffer = sample.get_buffer()
        ok, info = buffer.map(Gst.MapFlags.READ)
        if not ok:
            return None
        try:
            data = bytes(info.data)
        finally:
            buffer.unmap(info)
        row = len(data) // 96 * 20
        return [tuple(data[row + x * 4:row + x * 4 + 3]) for x in range(16, 224, 32)]
    finally:
        pipe.set_state(Gst.State.NULL)


def close(one, other, most=10):
    """Are two rows of colours the same to the eye?"""
    return bool(one and other) and all(abs(a - b) <= most for p, q in zip(one, other) for a, b in zip(p, q))


def mend_for(caps):
    """How the video unit must be set to make the right RGB of a picture with these CAPS: {} as it is, {its
    property: value}, or None when it cannot. Asked of the unit itself, once for each colour description: Intel's
    reads the full range of a camera's JPEG as the narrow one of films (whites and darks run together), which can be
    taken back beforehand; others may err elsewhere. 0.03 to 0.2 s, on any thread."""
    colours = caps.get_structure(0).get_string("colorimetry") if caps is not None and caps.get_size() else None
    if not colours:
        return {}
    if colours not in _mends:
        _mends[colours] = None
        try:
            right = _bars("videoconvert", colours)
            for mend in ({}, NARROW):
                if close(_bars("vapostproc " + " ".join("%s=%s" % part for part in mend.items()), colours), right):
                    _mends[colours] = mend
                    break
        except GLib.Error as e:
            print("kiteapps.under: %s" % e.message, file=sys.stderr)
        if _mends[colours] is None:
            print("kiteapps.under: the video unit gets the colours of %s wrong" % colours, file=sys.stderr)
    return _mends[colours]


def opaque_region(whole, hole, corners):
    """The opaque part of a window: WHOLE (x, y, width, height) without the HOLE
    and, with CORNERS, without its four round ones."""
    region = cairo.Region(cairo.RectangleInt(*whole))
    region.subtract(cairo.RectangleInt(*hole))
    if corners:
        x, y, width, height = whole
        for left in (x, x + width - CORNER):
            for top in (y, y + height - CORNER):
                region.subtract(cairo.RectangleInt(left, top, CORNER, CORNER))
    return region


def rgb_formats(caps):
    """The DMABuf formats without alpha among those that CAPS (vapostproc's) names."""
    return re.findall(r"\bX[BR]24(?::0x[0-9a-f]+)?", caps)


def make_sink():
    """(the sink for the pipeline, its waylandsink), or (None, None).

    The video unit makes RGB of each frame first: which of the two ways YUV can be
    meant (BT.601 or BT.709) is not told to the compositor, which takes the older one:
    greens and reds would be off. Without VA-API GTK's sinks are the better way."""
    screen, turn, only = (Gst.ElementFactory.make(n, name) for n, name in (
        ("waylandsink", None), ("vapostproc", "turn"), ("capsfilter", None)))
    if screen is None or turn is None:
        return None, None
    formats = rgb_formats(turn.get_static_pad("src").get_pad_template_caps().to_string())
    if not formats:
        return None, None
    only.set_property("caps", Gst.Caps.from_string("video/x-raw(memory:DMABuf),format=DMA_DRM,drm-format={%s}" %
                                                   ",".join(formats)))
    Gst.util_set_object_arg(screen, "rotate-method", "auto")    # an upright film of a phone lies on its side in the file
    sink = Gst.Bin.new("under")
    for part in (turn, only, screen):
        sink.add(part)
    turn.link(only)
    only.link(screen)
    sink.add_pad(Gst.GhostPad.new("sink", turn.get_static_pad("sink")))
    return sink, screen


class Hole(Gtk.DrawingArea):
    """The hole, and the sink whose picture shows in it."""
    __gtype_name__ = "KiteVideoHole"

    def __init__(self):
        super().__init__()
        self.sink = self.wlsink = self.under = self.top = None
        self.shown = False
        self.go = None                          # what waits for the hole to have a place
        self.giving = False
        self.given = False                      # the sink has been told to draw here
        self.rect = None
        self.room, self.settling = Room(), 0
        self.waiting = []                       # what is done after the window's next frame
        self.late = 0
        self.clock = None
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.set_can_focus(True)                # as GTK's own: else the first button gets the window's keys
        self.wayland = wayland()
        if self.wayland is not None:
            self.sink, self.wlsink = make_sink()
        self.connect_after("size-allocate", lambda *_: self.place())
        self.connect("map", self._mapped)
        self.connect("unmap", self._unmapped)

    def do_draw(self, cr):
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 1)
        cr.paint()
        if self.shown and self.room.lately:
            cr.set_source_rgba(0, 0, 0, 0)
            cr.rectangle(0, 0, *self.room.hole())
            cr.fill()
        return False

    def shown_and_missed(self):
        """How many frames the compositor took, and how many it gave no turn."""
        stats = self.wlsink.get_property("stats")
        return stats.get_uint64("rendered")[1], stats.get_uint64("dropped")[1]

    def check_colours(self, wrong):
        """Once the sink knows its picture: WRONG() when the video unit cannot make the right colours of it."""
        caps = self.sink.get_static_pad("sink").get_current_caps()
        turn = self.sink.get_by_name("turn")

        def told(mend):
            if self.sink.get_static_pad("sink").get_current_caps() is not caps and \
                    self.sink.get_static_pad("sink").get_current_caps() != caps:
                return                          # another film by now, with a check of its own
            if mend is None:
                wrong()
                return
            for name in NARROW:
                turn.set_property(name, mend.get(name, turn.find_property(name).default_value))
        kiteui.run_async(lambda: mend_for(caps), told, lambda _e: None)

    def show_when_there(self, wrong):
        """The same as show_picture(True), once the sink has had a frame (a camera takes its time)."""
        self.show_picture(False)
        there = []

        def came(_pad, _info):
            there.append(1)
            if len(there) < 2:                  # the second: the first is on its way then
                return Gst.PadProbeReturn.OK
            GLib.idle_add(lambda: (self.show_picture(True), self.check_colours(wrong), False)[2])
            return Gst.PadProbeReturn.REMOVE
        self.sink.get_static_pad("sink").add_probe(Gst.PadProbeType.BUFFER, came)

    def show_picture(self, shown):
        if shown != self.shown:
            self.shown = shown
            self.queue_draw()

    # ---- what of the window is opaque
    def _see_through(self, on):
        """Before the first frame of a film: the compositor works out what can be
        seen when a surface comes, and a picture under a window that calls itself
        opaque would be hidden for good, and get no turn to be drawn."""
        context = self.top.get_style_context()
        if context.has_class(SEE_THROUGH) != on:
            (context.add_class if on else context.remove_class)(SEE_THROUGH)    # GTK then calls none of it opaque
            self._opaque()
            self.top.queue_draw()

    def _opaque(self, *_):
        """GTK has just said how much of the window is opaque: all of it, or
        with a hole none. What is not the hole still is, and the picture says so itself."""
        window, page = self.top.get_window(), self.top.get_child()
        if window is None or page is None or not self.top.get_style_context().has_class(SEE_THROUGH):
            return
        spot = self.translate_coordinates(self.top, 0, 0)
        if spot is None:
            window.set_opaque_region(None)
            return
        a, header = page.get_allocation(), getattr(self.top, "header", None)
        above = header.get_allocated_height() if header is not None and header.get_mapped() else 0
        window.set_opaque_region(opaque_region(
            (a.x, a.y - above, a.width, a.height + above),
            spot + (self.get_allocated_width(), self.get_allocated_height()), not self.top.is_maximized()))

    # ---- the surface
    def start(self, go):
        """GO() as soon as the hole is on the screen."""
        self.go = go
        self._begin()

    def _begin(self):
        if self.go is None or not self._attach() or self.get_allocated_height() < 2:
            return
        self._give_soon()

    def _give_soon(self):
        """The sink gets its place once the window has said that it is see-through.
        Once: a second time at once would take away what the first one made."""
        if not self.giving:
            self.giving = True
            self._see_through(True)
            self.after_frame(self._give)

    def _attach(self):
        window = self.get_toplevel().get_window() if self.get_mapped() else None
        if self.sink is None or window is None or self.under is not None:
            return self.under is not None
        try:
            self.under = _Under(self.wayland, window)
        except RuntimeError:
            return False
        if self.top is None:
            self.top = self.get_toplevel()
            for signal in ("size-allocate", "style-updated", "state-flags-changed"):
                self.top.connect_after(signal, self._opaque)
            self.top.connect("unmap", self._closed)
        self.queue_draw()                       # the surface's place counts from the window's next frame
        return True

    def _mapped(self, *_):
        if self.given and self.under is not None:       # back with its page
            self._see_through(True)

    def _unmapped(self, *_):
        """Another page of the window: it covers the picture. The surfaces stay for
        the next film: new ones under the same window were not shown any more."""
        self.waiting, self.giving = [], False
        if self.top is not None:
            self._see_through(False)

    def _closed(self, *_):
        if self.under is not None:
            self.wlsink.set_window_handle(0)
            self.under.close()
            self.under = self.rect = None

    def _give(self):
        self.giving = False
        if self.under is None:
            return
        self.given = True
        self.wayland.context(self.wlsink)
        self.wlsink.set_window_handle(self.under.surface)
        self.rect = None
        self.room = Room()
        self.place()
        self._follow()
        go, self.go = self.go, None
        if go is not None:
            go()

    def place(self):
        """The hole has another size or place."""
        if self.go is not None and not self.giving:
            self._begin()
        if self.under is None or not self.given:
            return
        spot = self.translate_coordinates(self.get_toplevel(), 0, 0)
        rect = (spot or (0, 0)) + (self.get_allocated_width(), self.get_allocated_height())
        if spot is None or rect[2] < 2 or rect[3] < 2 or rect == self.rect:
            return
        self.rect = rect
        self.room.change(GLib.get_monotonic_time() / 1e6, rect[2], rect[3])
        if self.settling:
            GLib.source_remove(self.settling)
        self.settling = GLib.timeout_add(int(DRAG_S * 1000), self._settled)
        self.after_frame(self._follow)

    def _settled(self):
        self.settling = 0
        if self.room.dragging:
            self.room.settle()
            self.after_frame(self._follow)
        return False

    def _follow(self):
        """The picture goes where the window's last frame has the hole."""
        if self.under is not None and self.rect is not None:
            self.wlsink.set_render_rectangle(*self.rect[:2], *self.room.picture())
            self.under.commit()

    def after_frame(self, do):
        """DO() once the window's next frame is with the compositor, or after a
        moment for a window that gets none (it is covered or minimised)."""
        clock = self.get_frame_clock()
        if clock is not None and clock is not self.clock:
            self.clock = clock
            clock.connect_after("after-paint", self._framed)
        self.waiting.append(do)
        if not self.late:
            self.late = GLib.timeout_add(NO_FRAME_MS, self._framed)
        self.queue_draw()

    def _framed(self, *_):
        if self.late:
            GLib.source_remove(self.late)
            self.late = 0
        waiting, self.waiting = self.waiting, []
        for do in waiting:
            do()
        return False
