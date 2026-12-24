"""Keep the screen on while a video plays, and let it go again on pause.

First choice: kite-powerd's KeepScreenOn (org.kiteos.Power1 on the session
bus): no dim, no lock, no screen off, no idle sleep, and the hold ends by
itself if the app crashes (it belongs to the app's bus connection). Settings
> Battery shows it under "Keeping the computer awake".

Without kite-powerd (an X11 session, a broken one), the two locks of
before, both taken on play and dropped on pause, stop or close:

* the compositor's: a Wayland idle inhibitor on the window's surface
  (zwp_idle_inhibit_manager_v1, which Wayfire has). The seat is not idle
  while it is held, so nothing dims or locks, and Wayfire does not switch
  the screen off. GTK 3 does not speak this protocol, so it is asked for
  here through libwayland-client with ctypes, on a private event queue so
  GDK's own queue is never touched;
* logind's: an "idle" inhibitor ("block"), which keeps idle sleep away.
  Not "sleep": closing the lid or choosing Sleep must still work while a
  video plays.

Nothing here runs on its own: no thread, no timer. Anything that fails
(X11, no protocol, no logind) leaves that lock out quietly.
"""
import ctypes
import ctypes.util
import os


class _WlMessage(ctypes.Structure):
    _fields_ = [("name", ctypes.c_char_p), ("signature", ctypes.c_char_p),
                ("types", ctypes.POINTER(ctypes.c_void_p))]


class _WlInterface(ctypes.Structure):
    _fields_ = [("name", ctypes.c_char_p), ("version", ctypes.c_int),
                ("method_count", ctypes.c_int), ("methods", ctypes.POINTER(_WlMessage)),
                ("event_count", ctypes.c_int), ("events", ctypes.POINTER(_WlMessage))]


_GLOBAL = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_char_p,
                           ctypes.c_uint32)
_REMOVE = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32)


class _Listener(ctypes.Structure):
    _fields_ = [("global_", _GLOBAL), ("global_remove", _REMOVE)]


def _pointer(gobject):
    """The C pointer behind a PyGObject wrapper."""
    get = ctypes.pythonapi.PyCapsule_GetPointer
    get.restype = ctypes.c_void_p
    get.argtypes = [ctypes.py_object, ctypes.c_char_p]
    return get(gobject.__gpointer__, None)


class WaylandInhibitor:
    """zwp_idle_inhibit_manager_v1 for one window."""
    MANAGER = b"zwp_idle_inhibit_manager_v1"

    def __init__(self):
        self.ok = False
        self.inhibitor = None
        try:
            self._setup()
        except Exception as e:                        # X11, no libwayland, no protocol
            self.error = str(e)

    def _setup(self):
        from gi.repository import Gdk
        display = Gdk.Display.get_default()
        if display is None or type(display).__name__ != "GdkWaylandDisplay":
            raise RuntimeError("not on Wayland")
        wl = self.wl = ctypes.CDLL(ctypes.util.find_library("wayland-client") or "libwayland-client.so.0")
        gdk = self.gdk = ctypes.CDLL("libgdk-3.so.0")
        gdk.gdk_wayland_display_get_wl_display.restype = ctypes.c_void_p
        gdk.gdk_wayland_display_get_wl_display.argtypes = [ctypes.c_void_p]
        gdk.gdk_wayland_window_get_wl_surface.restype = ctypes.c_void_p
        gdk.gdk_wayland_window_get_wl_surface.argtypes = [ctypes.c_void_p]
        for name, res, args in (
                ("wl_display_create_queue", ctypes.c_void_p, [ctypes.c_void_p]),
                ("wl_proxy_create_wrapper", ctypes.c_void_p, [ctypes.c_void_p]),
                ("wl_proxy_wrapper_destroy", None, [ctypes.c_void_p]),
                ("wl_proxy_set_queue", None, [ctypes.c_void_p, ctypes.c_void_p]),
                ("wl_proxy_get_version", ctypes.c_uint32, [ctypes.c_void_p]),
                ("wl_proxy_add_listener", ctypes.c_int, [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]),
                ("wl_display_roundtrip_queue", ctypes.c_int, [ctypes.c_void_p, ctypes.c_void_p]),
                ("wl_display_flush", ctypes.c_int, [ctypes.c_void_p])):
            fn = getattr(wl, name)
            fn.restype = res
            fn.argtypes = args
        self.marshal = wl.wl_proxy_marshal_flags          # variadic: argtypes left open
        self.marshal.restype = ctypes.c_void_p
        self.display = gdk.gdk_wayland_display_get_wl_display(_pointer(display))
        registry_iface = ctypes.c_void_p.in_dll(wl, "wl_registry_interface")
        self.surface_iface = ctypes.addressof(ctypes.c_void_p.in_dll(wl, "wl_surface_interface"))
        registry_iface = ctypes.addressof(registry_iface)

        # The protocol's two interfaces, as wayland-scanner would write them.
        self._inh_methods = (_WlMessage * 1)(_WlMessage(b"destroy", b"", None))
        self.inhibitor_iface = _WlInterface(b"zwp_idle_inhibitor_v1", 1, 1, self._inh_methods, 0, None)
        self._types = (ctypes.c_void_p * 2)(ctypes.addressof(self.inhibitor_iface), self.surface_iface)
        self._mgr_methods = (_WlMessage * 2)(_WlMessage(b"destroy", b"", None),
                                            _WlMessage(b"create_inhibitor", b"no", self._types))
        self.manager_iface = _WlInterface(self.MANAGER, 1, 2, self._mgr_methods, 0, None)

        self.queue = wl.wl_display_create_queue(self.display)
        wrapper = wl.wl_proxy_create_wrapper(self.display)
        wl.wl_proxy_set_queue(wrapper, self.queue)
        registry = self.marshal(ctypes.c_void_p(wrapper), ctypes.c_uint32(1), ctypes.c_void_p(registry_iface),
                                ctypes.c_uint32(wl.wl_proxy_get_version(wrapper)), ctypes.c_uint32(0),
                                ctypes.c_void_p(None))
        wl.wl_proxy_wrapper_destroy(wrapper)
        if not registry:
            raise RuntimeError("no registry")
        self.manager = None

        def on_global(_data, reg, name, interface, version):
            if interface == self.MANAGER and not self.manager:
                self.manager = self.marshal(
                    ctypes.c_void_p(reg), ctypes.c_uint32(0), ctypes.byref(self.manager_iface),
                    ctypes.c_uint32(1), ctypes.c_uint32(0), ctypes.c_uint32(name),
                    ctypes.c_char_p(self.MANAGER), ctypes.c_uint32(1), ctypes.c_void_p(None))

        self._listener = _Listener(_GLOBAL(on_global), _REMOVE(lambda *_: None))
        wl.wl_proxy_add_listener(registry, ctypes.byref(self._listener), None)
        wl.wl_display_roundtrip_queue(self.display, self.queue)
        if not self.manager:
            raise RuntimeError("the compositor has no idle inhibitor")
        self.ok = True

    def hold(self, gdk_window):
        if not self.ok or self.inhibitor or gdk_window is None:
            return bool(self.inhibitor)
        try:
            surface = self.gdk.gdk_wayland_window_get_wl_surface(_pointer(gdk_window))
            if surface:
                self.inhibitor = self.marshal(
                    ctypes.c_void_p(self.manager), ctypes.c_uint32(1), ctypes.byref(self.inhibitor_iface),
                    ctypes.c_uint32(1), ctypes.c_uint32(0), ctypes.c_void_p(None), ctypes.c_void_p(surface))
                self.wl.wl_display_flush(self.display)
        except Exception:
            self.inhibitor = None
        return bool(self.inhibitor)

    def release(self):
        if self.inhibitor:
            # destroy (opcode 0) with WL_MARSHAL_FLAG_DESTROY
            self.marshal(ctypes.c_void_p(self.inhibitor), ctypes.c_uint32(0), ctypes.c_void_p(None),
                         ctypes.c_uint32(1), ctypes.c_uint32(1))
            self.inhibitor = None
            self.wl.wl_display_flush(self.display)


POWERD = ("org.kiteos.Power1", "/org/kiteos/Power1", "org.kiteos.Power1")


class Work:
    """Unseen work that must go on, a copy for one: on a phone the app is not
    paused and the phone does not sleep until done() (kite-powerd's StayAwake,
    docs/BACKGROUND.md there). Waits for nothing, and does nothing on a
    computer without kite-mobile."""

    def __init__(self, who, why):
        self.cookie, self.over = 0, False
        self.bus = None
        if not os.path.isdir(os.path.join(os.environ.get("KITE_MOBILE_DIR", "/usr/lib/kite/mobile"), "kitelife")):
            return
        try:
            from gi.repository import Gio, GLib
            self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            self.bus.call(*POWERD, "StayAwake", GLib.Variant("(ss)", (who, why)), GLib.VariantType.new("(u)"),
                          Gio.DBusCallFlags.NO_AUTO_START, 5000, None, self._held)
        except Exception:
            self.bus = None

    def _held(self, bus, result):
        try:
            self.cookie = bus.call_finish(result).unpack()[0]
        except Exception:
            return
        if self.over:
            self.done()

    def done(self):
        self.over = True
        if self.cookie:
            from gi.repository import Gio, GLib
            cookie, self.cookie = self.cookie, 0
            self.bus.call(*POWERD, "Release", GLib.Variant("(u)", (cookie,)), None, Gio.DBusCallFlags.NO_AUTO_START,
                          5000, None, None)


class Awake:
    """hold(window) on play, release() on pause: kite-powerd's KeepScreenOn,
    or both locks of before without it."""

    def __init__(self, who="Video", why="Playing a video"):
        self.who, self.why = who, why
        self.wayland = None
        self.fd = -1
        self.cookie = 0

    def hold(self, gdk_window):
        if self.cookie:
            return True
        self.cookie = self._powerd("KeepScreenOn")
        if self.cookie:
            return True
        if self.wayland is None:
            self.wayland = WaylandInhibitor()
        held = self.wayland.hold(gdk_window)
        if self.fd < 0:
            self.fd = self._logind()
        return held or self.fd >= 0

    def release(self):
        if self.cookie:
            cookie, self.cookie = self.cookie, 0
            self._powerd("Release", cookie)
        if self.wayland is not None:
            self.wayland.release()
        if self.fd >= 0:
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.fd = -1

    def held(self):
        return bool(self.cookie) or bool(self.wayland and self.wayland.inhibitor) or self.fd >= 0

    def _powerd(self, method, cookie=None):
        """KeepScreenOn -> its cookie, Release(cookie); 0 when kite-powerd is
        not there (never started for it)."""
        try:
            from gi.repository import Gio, GLib
            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            if method == "Release":
                args, reply = GLib.Variant("(u)", (cookie,)), None
            else:
                args, reply = GLib.Variant("(ss)", (self.who, self.why)), GLib.VariantType.new("(u)")
            answer = bus.call_sync(POWERD[0], POWERD[1], POWERD[2], method, args, reply,
                                   Gio.DBusCallFlags.NO_AUTO_START, 1000, None)
            return answer.unpack()[0] if reply is not None else 0
        except Exception:
            return 0

    def _logind(self):
        try:
            from gi.repository import Gio, GLib
            bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
            reply, fds = bus.call_with_unix_fd_list_sync(
                "org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager",
                "Inhibit", GLib.Variant("(ssss)", ("idle", self.who, self.why, "block")),
                GLib.VariantType.new("(h)"), Gio.DBusCallFlags.NONE, 2000, None, None)
            return fds.get(reply.unpack()[0])
        except Exception:
            return -1
