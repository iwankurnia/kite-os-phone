# video.py: the picture of KiteOS Phone's own window. The phone's H.264 or
# H.265 stream is decoded on the graphics chip (VA-API) and drawn by
# waylandsink on a subsurface of the GTK window's own Wayland surface, so a
# frame stays on the graphics chip from decoding to the screen (SMOOTHER-
# STREAMING.md §4; measured 2026-12-11 on the Fujitsu: 2.8 % of a core at
# 30 fps, where GTK 3's own GL area copied every frame for 13 %).
#
# GTK 3 has no Python binding for its Wayland handles, so they are read
# through ctypes (gdk_wayland_*), and waylandsink is given GTK's own Wayland
# connection (a context), or its subsurface could not join the window.
import collections
import ctypes

import gi
gi.require_version("Gst", "1.0")
gi.require_version("GstVideo", "1.0")
from gi.repository import GLib, Gst, GstVideo  # noqa: E402

OFFSET_WINDOW = 4_000_000_000    # ns of arrivals the buffer's timing is taken from
DECODERS = {"h264": ("h264parse", "vah264dec"), "h265": ("h265parse", "vah265dec")}
_libs = {}


def _lib(name):
    if name not in _libs:
        _libs[name] = ctypes.CDLL(name)
    return _libs[name]


def _c_api():
    gdk = _lib("libgdk-3.so.0")
    wl = _lib("libgstwayland-1.0.so.0")
    gst = _lib("libgstreamer-1.0.so.0")
    for f, res, args in ((gdk.gdk_wayland_window_get_wl_surface, ctypes.c_void_p, [ctypes.c_void_p]),
                         (gdk.gdk_wayland_display_get_wl_display, ctypes.c_void_p, [ctypes.c_void_p]),
                         (wl.gst_wl_display_handle_context_new, ctypes.c_void_p, [ctypes.c_void_p]),
                         (gst.gst_element_set_context, None, [ctypes.c_void_p, ctypes.c_void_p]),
                         (gst.gst_context_unref, None, [ctypes.c_void_p])):
        f.restype, f.argtypes = res, args
    get = ctypes.pythonapi.PyCapsule_GetPointer
    get.restype, get.argtypes = ctypes.c_void_p, [ctypes.py_object, ctypes.c_char_p]
    return gdk, wl, gst


def _pointer(obj):
    """The C pointer of a GObject (a GdkWindow, GdkDisplay, GstElement)."""
    return ctypes.pythonapi.PyCapsule_GetPointer(obj.__gpointer__, None)


def available(codec):
    """True when this computer can decode CODEC on its graphics chip and draw
    it in a Wayland window: the VA decoder loads, and waylandsink is there."""
    Gst.init(None)
    names = DECODERS.get(codec)
    if not names:
        return False
    for name in names + ("appsrc", "waylandsink"):
        if Gst.ElementFactory.find(name) is None:
            return False
    try:
        _c_api()
    except (OSError, AttributeError):
        return False
    dec = Gst.ElementFactory.make(names[1], None)
    if dec is None:
        return False
    ok = dec.set_state(Gst.State.READY) != Gst.StateChangeReturn.FAILURE
    dec.set_state(Gst.State.NULL)
    return ok


class Video:
    """appsrc ! parse ! VA decoder ! waylandsink, drawn into WIDGET's window.

    push() takes one access unit (a frame, its codec config in front) with
    the phone's time stamp in microseconds; it may be called from any thread.
    BUFFER_MS > 0 holds each frame that long after its phone time so frames
    that came in a bunch are shown evenly (scrcpy's --video-buffer)."""

    def __init__(self, codec, widget, buffer_ms=0, on_error=None, rect=None):
        Gst.init(None)
        parse, dec = DECODERS[codec]
        self.widget = widget
        self.on_error = on_error
        self.rect = rect                # () -> (x, y, w, h) in the window, in points; else the widget's area
        self.shown = 0
        self.offsets = collections.deque()     # (arrival, arrival - phone time) of the last OFFSET_WINDOW ns
        self.buffer_ns = max(0, int(buffer_ms or 0)) * 1_000_000
        caps = "video/x-%s,stream-format=byte-stream,alignment=au" % codec
        sync = "true max-lateness=-1 qos=false ts-offset=%d" % self.buffer_ns if self.buffer_ns else "false"
        self.pipe = Gst.parse_launch(
            "appsrc name=src is-live=true format=time caps=%s ! %s ! %s ! "
            "waylandsink name=sink sync=%s" % (caps, parse, dec, sync))
        self.src = self.pipe.get_by_name("src")
        self.sink = self.pipe.get_by_name("sink")
        self.sink.get_static_pad("sink").add_probe(Gst.PadProbeType.BUFFER, self._count)
        self.gdk, self.wl, self.gst = _c_api()
        bus = self.pipe.get_bus()
        bus.set_sync_handler(self._on_sync)
        bus.add_signal_watch()
        bus.connect("message::error", self._on_error)

    def start(self):
        self.pipe.set_state(Gst.State.PLAYING)

    def stop(self):
        self.pipe.set_state(Gst.State.NULL)

    def push(self, data, pts_us):
        buf = Gst.Buffer.new_wrapped(data)
        clock = self.pipe.get_clock() if self.buffer_ns else None
        if clock is not None:
            # each frame on the phone's own clock, placed by the quickest
            # arrival of the last few seconds: the sink shows it ts-offset
            # (the buffer) after that, so a bunch comes out at the phone's
            # pace and one later than its turn is shown at once. Taken from
            # the first frame alone, a late first frame (usual at the start)
            # held every frame after it that much longer (owner: "touch very
            # delay", 2026-12-11); scrcpy's buffer keeps measuring too.
            now = clock.get_time() - self.pipe.get_base_time()
            phone = pts_us * 1000
            self.offsets.append((now, now - phone))
            while self.offsets and now - self.offsets[0][0] > OFFSET_WINDOW:
                self.offsets.popleft()
            buf.pts = phone + min(o for _, o in self.offsets)
        self.src.emit("push-buffer", buf)

    def area(self):
        if self.rect:
            return self.rect()
        a = self.widget.get_allocation()
        return a.x, a.y, a.width, a.height

    def place(self):
        """Puts the picture on its area of the window (in points)."""
        x, y, w, h = self.area()
        if w > 1 and h > 1:
            self.sink.set_render_rectangle(int(x), int(y), int(w), int(h))
            if self.shown:      # before its first frame the sink has nothing to draw again
                self.sink.expose()

    def describe(self):
        """For the log: the decoder's output and the delay the pipeline adds."""
        q = Gst.Query.new_latency()
        lat = ""
        if self.pipe.query(q):
            live, low, high = q.parse_latency()
            lat = ", pipeline latency %.0f ms" % (low / 1e6)
        caps = self.sink.get_static_pad("sink").get_current_caps()
        return "%s%s, buffer %d ms" % (caps.to_string().split(",")[0] if caps else "?", lat, self.buffer_ns // 1_000_000)

    def _count(self, pad, info):
        self.shown += 1
        return Gst.PadProbeReturn.OK

    def _on_sync(self, bus, msg):
        # runs on GStreamer's thread: only hands over pointers
        if msg.type == Gst.MessageType.NEED_CONTEXT:
            kind = msg.parse_context_type()[1]
            if kind in ("GstWlDisplayHandleContextType", "GstWaylandDisplayHandleContextType"):
                display = self.gdk.gdk_wayland_display_get_wl_display(_pointer(self.widget.get_display()))
                ctx = self.wl.gst_wl_display_handle_context_new(display) if display else None
                if ctx:
                    self.gst.gst_element_set_context(_pointer(msg.src), ctx)
                    self.gst.gst_context_unref(ctx)
        elif GstVideo.is_video_overlay_prepare_window_handle_message(msg):
            window = self.widget.get_toplevel().get_window()
            surface = self.gdk.gdk_wayland_window_get_wl_surface(_pointer(window))
            msg.src.set_window_handle(surface)
            x, y, w, h = self.area()
            msg.src.set_render_rectangle(int(x), int(y), max(int(w), 1), max(int(h), 1))
            # the picture's surface is new: its position applies only when the
            # window commits, and a still GTK window does not (it stayed at the
            # window's corner, under the title bar, owner's screenshot
            # 2026-12-11): the window is drawn again now and as it settles
            GLib.idle_add(self.commit_window)
            for ms in (100, 400, 1000):
                GLib.timeout_add(ms, self.commit_window)
        return Gst.BusSyncReply.PASS

    def commit_window(self):
        """Has GTK draw (and so commit) the window, which applies the
        picture's surface position."""
        self.place()
        self.widget.queue_draw()
        return False

    def _on_error(self, bus, msg):
        err, debug = msg.parse_error()
        if self.on_error:
            GLib.idle_add(self.on_error, "%s (%s)" % (err.message, debug))
