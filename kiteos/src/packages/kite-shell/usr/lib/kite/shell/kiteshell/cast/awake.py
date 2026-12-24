"""Keep the screen on while casting, so it neither dims, locks, blanks nor
sleeps in the middle of a presentation. Never blocks shutdown or sleep
itself: closing the lid or choosing Sleep still works.

What KiteOS does when idle (checked 2026-12-21): Wayfire's idle plug-in
switches the screens off ([idle] dpms_timeout) and kite-idle's swayidle
dims, locks and starts sleep; both are told "idle" by the compositor, which
stays quiet while a Wayland idle inhibitor exists. kite-idle-sleep also
reads logind's inhibitors before it dims or puts the computer to sleep.
Nothing owns org.freedesktop.ScreenSaver yet. So, in this order:

  1. org.freedesktop.ScreenSaver.Inhibit, when some program owns that name
     (a future kite-powerd); then nothing else is needed;
  2. otherwise a Wayland idle inhibitor (zwp_idle_inhibit_manager_v1) on a
     surface of our own that is never shown, through libwayland-client with
     ctypes (no GTK in the engine), and
  3. a logind "idle" inhibitor (mode block), for kite-idle-sleep.

The Wayland inhibitor and the logind lock end with this process, so a crash
leaves nothing behind. Costs: one socket to the compositor while casting;
no timer.
"""
import ctypes
import ctypes.util
import os


class _Message(ctypes.Structure):
    _fields_ = [("name", ctypes.c_char_p), ("signature", ctypes.c_char_p),
                ("types", ctypes.POINTER(ctypes.c_void_p))]


class _Interface(ctypes.Structure):
    _fields_ = [("name", ctypes.c_char_p), ("version", ctypes.c_int),
                ("method_count", ctypes.c_int), ("methods", ctypes.POINTER(_Message)),
                ("event_count", ctypes.c_int), ("events", ctypes.POINTER(_Message))]


_GLOBAL = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_char_p, ctypes.c_uint32)
_REMOVE = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32)


class _Listener(ctypes.Structure):
    _fields_ = [("global_", _GLOBAL), ("global_remove", _REMOVE)]


class WaylandInhibitor:
    """Our own connection to the compositor holding one idle inhibitor."""
    MANAGER = b"zwp_idle_inhibit_manager_v1"

    def __init__(self):
        self.display = None
        self.watch = None
        self.inhibitor = None
        wl = self.wl = ctypes.CDLL(ctypes.util.find_library("wayland-client") or "libwayland-client.so.0")
        for name, res, args in (
                ("wl_display_connect", ctypes.c_void_p, [ctypes.c_char_p]),
                ("wl_display_disconnect", None, [ctypes.c_void_p]),
                ("wl_display_get_fd", ctypes.c_int, [ctypes.c_void_p]),
                ("wl_display_roundtrip", ctypes.c_int, [ctypes.c_void_p]),
                ("wl_display_dispatch", ctypes.c_int, [ctypes.c_void_p]),
                ("wl_display_flush", ctypes.c_int, [ctypes.c_void_p]),
                ("wl_proxy_get_version", ctypes.c_uint32, [ctypes.c_void_p]),
                ("wl_proxy_add_listener", ctypes.c_int, [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p])):
            fn = getattr(wl, name)
            fn.restype, fn.argtypes = res, args
        self.marshal = wl.wl_proxy_marshal_flags          # variadic
        self.marshal.restype = ctypes.c_void_p
        registry_iface = ctypes.addressof(ctypes.c_void_p.in_dll(wl, "wl_registry_interface"))
        self.compositor_iface = ctypes.addressof(ctypes.c_void_p.in_dll(wl, "wl_compositor_interface"))
        self.surface_iface = ctypes.addressof(ctypes.c_void_p.in_dll(wl, "wl_surface_interface"))
        # The protocol's two interfaces, as wayland-scanner would write them.
        self._inh_methods = (_Message * 1)(_Message(b"destroy", b"", None))
        self.inhibitor_iface = _Interface(b"zwp_idle_inhibitor_v1", 1, 1, self._inh_methods, 0, None)
        self._types = (ctypes.c_void_p * 2)(ctypes.addressof(self.inhibitor_iface), self.surface_iface)
        self._mgr_methods = (_Message * 2)(_Message(b"destroy", b"", None),
                                          _Message(b"create_inhibitor", b"no", self._types))
        self.manager_iface = _Interface(self.MANAGER, 1, 2, self._mgr_methods, 0, None)

        self.display = wl.wl_display_connect(None)
        if not self.display:
            raise RuntimeError("no Wayland compositor")
        registry = self.marshal(ctypes.c_void_p(self.display), ctypes.c_uint32(1), ctypes.c_void_p(registry_iface),
                                ctypes.c_uint32(wl.wl_proxy_get_version(self.display)), ctypes.c_uint32(0),
                                ctypes.c_void_p(None))
        self.manager = self.compositor = None

        def on_global(_data, reg, name, interface, version):
            if interface == self.MANAGER and not self.manager:
                self.manager = self.marshal(ctypes.c_void_p(reg), ctypes.c_uint32(0), ctypes.byref(self.manager_iface),
                                            ctypes.c_uint32(1), ctypes.c_uint32(0), ctypes.c_uint32(name),
                                            ctypes.c_char_p(self.MANAGER), ctypes.c_uint32(1), ctypes.c_void_p(None))
            elif interface == b"wl_compositor" and not self.compositor:
                self.compositor = self.marshal(ctypes.c_void_p(reg), ctypes.c_uint32(0),
                                               ctypes.c_void_p(self.compositor_iface), ctypes.c_uint32(1),
                                               ctypes.c_uint32(0), ctypes.c_uint32(name),
                                               ctypes.c_char_p(b"wl_compositor"), ctypes.c_uint32(1),
                                               ctypes.c_void_p(None))

        self._listener = _Listener(_GLOBAL(on_global), _REMOVE(lambda *_: None))
        wl.wl_proxy_add_listener(registry, ctypes.byref(self._listener), None)
        wl.wl_display_roundtrip(self.display)
        if not self.manager or not self.compositor:
            self.close()
            raise RuntimeError("the compositor has no idle inhibitor")
        self.surface = self.marshal(ctypes.c_void_p(self.compositor), ctypes.c_uint32(0),
                                    ctypes.c_void_p(self.surface_iface), ctypes.c_uint32(1), ctypes.c_uint32(0),
                                    ctypes.c_void_p(None))
        self.inhibitor = self.marshal(ctypes.c_void_p(self.manager), ctypes.c_uint32(1),
                                      ctypes.byref(self.inhibitor_iface), ctypes.c_uint32(1), ctypes.c_uint32(0),
                                      ctypes.c_void_p(None), ctypes.c_void_p(self.surface))
        wl.wl_display_roundtrip(self.display)
        # Read what the compositor sends (new outputs and the like) so its
        # buffer for us never fills.
        try:
            from gi.repository import GLib
            self.watch = GLib.io_add_watch(wl.wl_display_get_fd(self.display), GLib.PRIORITY_DEFAULT,
                                           GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, self._ready)
        except ImportError:
            pass

    def _ready(self, _fd, cond):
        from gi.repository import GLib
        if cond & (GLib.IO_HUP | GLib.IO_ERR) or self.wl.wl_display_dispatch(self.display) < 0:
            self.watch = None
            return False
        return True

    def close(self):
        if self.watch:
            from gi.repository import GLib
            GLib.source_remove(self.watch)
            self.watch = None
        if self.display:
            # Disconnecting destroys the inhibitor and the surface with it.
            self.wl.wl_display_disconnect(self.display)
            self.display = None
            self.inhibitor = None


def _session_bus():
    from gi.repository import Gio
    return Gio.bus_get_sync(Gio.BusType.SESSION, None)


def _call(bus, name, path, iface, method, args, reply, fd_list=False):
    from gi.repository import Gio, GLib
    if fd_list:
        return bus.call_with_unix_fd_list_sync(name, path, iface, method, args, GLib.VariantType.new(reply),
                                               Gio.DBusCallFlags.NONE, 3000, None, None)
    return bus.call_sync(name, path, iface, method, args, GLib.VariantType.new(reply),
                         Gio.DBusCallFlags.NONE, 3000, None).unpack()


class Awake:
    """hold(why) while casting, release() at the end; held() says what is
    in force, e.g. ["wayland", "logind"]."""

    def __init__(self, log=None, wayland=True, logind=True):
        self.log = log or (lambda text: None)
        self.use_wayland = wayland
        self.use_logind = logind
        self.cookie = None
        self.bus = None
        self.wayland = None
        self.fd = -1

    def hold(self, why):
        from gi.repository import GLib
        if self.held():
            return self.held()
        try:
            self.bus = _session_bus()
            owned = _call(self.bus, "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                          "NameHasOwner", GLib.Variant("(s)", ("org.freedesktop.ScreenSaver",)), "(b)")[0]
            if owned:
                self.cookie = _call(self.bus, "org.freedesktop.ScreenSaver", "/org/freedesktop/ScreenSaver",
                                    "org.freedesktop.ScreenSaver", "Inhibit",
                                    GLib.Variant("(ss)", ("kite-cast", why)), "(u)")[0]
        except Exception as e:                          # noqa: BLE001 - no session bus: the others
            self.log("screen saver inhibitor: %s" % e)
            self.cookie = None
        if self.cookie is None and self.use_wayland and os.environ.get("WAYLAND_DISPLAY"):
            try:
                self.wayland = WaylandInhibitor()
            except Exception as e:                      # noqa: BLE001
                self.log("Wayland idle inhibitor: %s" % e)
                self.wayland = None
        try:
            if not self.use_logind:
                raise RuntimeError("not asked for")
            bus = _system_bus()
            reply, fds = _call(bus, "org.freedesktop.login1", "/org/freedesktop/login1",
                               "org.freedesktop.login1.Manager", "Inhibit",
                               GLib.Variant("(ssss)", ("idle", "Cast", why, "block")), "(h)", fd_list=True)
            self.fd = fds.get(reply.unpack()[0])
        except Exception as e:                          # noqa: BLE001
            self.log("logind idle inhibitor: %s" % e)
            self.fd = -1
        return self.held()

    def held(self):
        out = []
        if self.cookie is not None:
            out.append("screensaver")
        if self.wayland is not None:
            out.append("wayland")
        if self.fd >= 0:
            out.append("logind")
        return out

    def release(self):
        if self.cookie is not None and self.bus is not None:
            try:
                from gi.repository import GLib
                _call(self.bus, "org.freedesktop.ScreenSaver", "/org/freedesktop/ScreenSaver",
                      "org.freedesktop.ScreenSaver", "UnInhibit", GLib.Variant("(u)", (self.cookie,)), "()")
            except Exception as e:                      # noqa: BLE001
                self.log("UnInhibit: %s" % e)
        self.cookie = None
        if self.wayland is not None:
            self.wayland.close()
            self.wayland = None
        if self.fd >= 0:
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.fd = -1


def _system_bus():
    from gi.repository import Gio
    return Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
