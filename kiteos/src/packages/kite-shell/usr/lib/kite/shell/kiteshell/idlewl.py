"""kite-powerd's own connection to the compositor: "the seat has been idle
for N seconds" / "someone is back" (ext-idle-notify-v1), and an idle
inhibitor while an app keeps the screen on (idle-inhibit-unstable-v1).
No GTK, no GDK: libwayland-client through ctypes, as kiteapps/awake.py does,
on the default event queue of a connection of its own.

    client = IdleClient(on_idled, on_resumed)
    client.connect()                 # False: no compositor or no protocol
    client.watch(120)                # idled after 120 s without input; None: stop
    client.inhibit(True)             # the seat is never idle while held
    GLib.unix_fd_add_full(..., client.fd(), ..., lambda *_: client.dispatch())
    client.close()

Why the daemon speaks the protocol itself rather than running swayidle as a
sensor: it needs this connection anyway for the inhibitor (swayidle cannot
hold one, and the compositor's own screen-off timer and its idle
notifications stop only for an inhibitor; Wayfire 0.9 counts every
zwp_idle_inhibitor_v1 whatever its surface shows, src/core/core.cpp); the
threshold can change at once without restarting a child; and there is one
process, not three. The inhibitor lives exactly as long as this connection:
if the daemon dies, the compositor drops it and the screen goes off again.

Wayfire's idle_inhibitor_t also tells the idle notifier (wlroots'
wlr_idle_notifier_v1_set_inhibited): while any inhibitor is held, a
fullscreen window's too ([idle] disable_on_fullscreen), the notification
reports "resumed" and is not idled again until the inhibitor goes.
"""
import ctypes
import ctypes.util

NOTIFIER = b"ext_idle_notifier_v1"
INHIBIT_MANAGER = b"zwp_idle_inhibit_manager_v1"
MARSHAL_DESTROY = 1             # WL_MARSHAL_FLAG_DESTROY


class _Message(ctypes.Structure):
    _fields_ = [("name", ctypes.c_char_p), ("signature", ctypes.c_char_p),
                ("types", ctypes.POINTER(ctypes.c_void_p))]


class _Interface(ctypes.Structure):
    _fields_ = [("name", ctypes.c_char_p), ("version", ctypes.c_int),
                ("method_count", ctypes.c_int), ("methods", ctypes.POINTER(_Message)),
                ("event_count", ctypes.c_int), ("events", ctypes.POINTER(_Message))]


_GLOBAL = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_char_p,
                           ctypes.c_uint32)
_REMOVE = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32)
_EVENT = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p)


class _RegistryListener(ctypes.Structure):
    _fields_ = [("global_", _GLOBAL), ("global_remove", _REMOVE)]


_DONE = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32)


class _SyncListener(ctypes.Structure):
    _fields_ = [("done", _DONE)]


class _NotificationListener(ctypes.Structure):
    _fields_ = [("idled", _EVENT), ("resumed", _EVENT)]


class Error(Exception):
    pass


class IdleClient:
    def __init__(self, on_idled, on_resumed, library=None):
        self.on_idled, self.on_resumed = on_idled, on_resumed
        self.library = library
        self.display = None
        self.notifier = self.seat = self.compositor = self.manager = None
        self.notification = self.surface = self.inhibitor = None
        self.timeout = None
        self.error = None

    # ------------------------------------------------------------ set up --
    def _load(self):
        wl = ctypes.CDLL(self.library or ctypes.util.find_library("wayland-client") or "libwayland-client.so.0")
        for name, res, args in (
                ("wl_display_connect", ctypes.c_void_p, [ctypes.c_char_p]),
                ("wl_display_disconnect", None, [ctypes.c_void_p]),
                ("wl_display_get_fd", ctypes.c_int, [ctypes.c_void_p]),
                ("wl_display_dispatch", ctypes.c_int, [ctypes.c_void_p]),
                ("wl_display_dispatch_pending", ctypes.c_int, [ctypes.c_void_p]),
                ("wl_display_roundtrip", ctypes.c_int, [ctypes.c_void_p]),
                ("wl_display_prepare_read", ctypes.c_int, [ctypes.c_void_p]),
                ("wl_display_read_events", ctypes.c_int, [ctypes.c_void_p]),
                ("wl_display_cancel_read", None, [ctypes.c_void_p]),
                ("wl_display_flush", ctypes.c_int, [ctypes.c_void_p]),
                ("wl_display_get_error", ctypes.c_int, [ctypes.c_void_p]),
                ("wl_proxy_get_version", ctypes.c_uint32, [ctypes.c_void_p]),
                ("wl_proxy_add_listener", ctypes.c_int, [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]),
                ("wl_proxy_destroy", None, [ctypes.c_void_p])):
            fn = getattr(wl, name)
            fn.restype = res
            fn.argtypes = args
        self.marshal = wl.wl_proxy_marshal_flags            # variadic: argtypes left open
        self.marshal.restype = ctypes.c_void_p
        self.wl = wl
        self.iface_registry = ctypes.addressof(ctypes.c_void_p.in_dll(wl, "wl_registry_interface"))
        self.iface_seat = ctypes.addressof(ctypes.c_void_p.in_dll(wl, "wl_seat_interface"))
        self.iface_compositor = ctypes.addressof(ctypes.c_void_p.in_dll(wl, "wl_compositor_interface"))
        self.iface_surface = ctypes.addressof(ctypes.c_void_p.in_dll(wl, "wl_surface_interface"))
        self.iface_callback = ctypes.addressof(ctypes.c_void_p.in_dll(wl, "wl_callback_interface"))

        # The two protocols' interfaces, as wayland-scanner would write them.
        self._n_events = (_Message * 2)(_Message(b"idled", b"", None), _Message(b"resumed", b"", None))
        self._n_methods = (_Message * 1)(_Message(b"destroy", b"", None))
        self.notification_iface = _Interface(b"ext_idle_notification_v1", 1, 1, self._n_methods, 2, self._n_events)
        self._notifier_types = (ctypes.c_void_p * 3)(ctypes.addressof(self.notification_iface), None,
                                                     self.iface_seat)
        self._notifier_methods = (_Message * 2)(_Message(b"destroy", b"", None),
                                                _Message(b"get_idle_notification", b"nuo", self._notifier_types))
        self.notifier_iface = _Interface(NOTIFIER, 1, 2, self._notifier_methods, 0, None)

        self._inh_methods = (_Message * 1)(_Message(b"destroy", b"", None))
        self.inhibitor_iface = _Interface(b"zwp_idle_inhibitor_v1", 1, 1, self._inh_methods, 0, None)
        self._mgr_types = (ctypes.c_void_p * 2)(ctypes.addressof(self.inhibitor_iface), self.iface_surface)
        self._mgr_methods = (_Message * 2)(_Message(b"destroy", b"", None),
                                           _Message(b"create_inhibitor", b"no", self._mgr_types))
        self.manager_iface = _Interface(INHIBIT_MANAGER, 1, 2, self._mgr_methods, 0, None)

    def connect(self, timeout=5.0):
        """Connect to $WAYLAND_DISPLAY and find the protocols. True when the
        idle notifier is there (the inhibitor is optional). Never waits more
        than TIMEOUT seconds for a compositor that does not answer (one
        shutting down); self.display is None then."""
        try:
            self._load()
        except (OSError, AttributeError, ValueError) as e:
            self.error = "libwayland-client: %s" % e
            return False
        self.display = self.wl.wl_display_connect(None)
        if not self.display:
            self.error = "no Wayland compositor to connect to"
            return False
        registry = self.marshal(ctypes.c_void_p(self.display), ctypes.c_uint32(1), ctypes.c_void_p(self.iface_registry),
                                ctypes.c_uint32(self.wl.wl_proxy_get_version(self.display)), ctypes.c_uint32(0),
                                ctypes.c_void_p(None))
        if not registry:
            self.error = "no registry"
            self.close()
            return False
        self.registry = registry

        def bind(reg, name, iface, want, have):
            version = min(want, have)
            return self.marshal(ctypes.c_void_p(reg), ctypes.c_uint32(0), iface, ctypes.c_uint32(version),
                                ctypes.c_uint32(0), ctypes.c_uint32(name), ctypes.c_char_p(self._name_of(iface)),
                                ctypes.c_uint32(version), ctypes.c_void_p(None))

        def on_global(_data, reg, name, interface, version):
            try:
                if interface == NOTIFIER and not self.notifier:
                    self.notifier = bind(reg, name, ctypes.byref(self.notifier_iface), 1, version)
                elif interface == INHIBIT_MANAGER and not self.manager:
                    self.manager = bind(reg, name, ctypes.byref(self.manager_iface), 1, version)
                elif interface == b"wl_seat" and not self.seat:
                    self.seat = bind(reg, name, ctypes.c_void_p(self.iface_seat), 1, version)
                elif interface == b"wl_compositor" and not self.compositor:
                    self.compositor = bind(reg, name, ctypes.c_void_p(self.iface_compositor), 1, version)
            except Exception as e:                   # never raise through C
                self.error = str(e)

        self._registry_listener = _RegistryListener(_GLOBAL(on_global), _REMOVE(lambda *_a: None))
        self.wl.wl_proxy_add_listener(registry, ctypes.byref(self._registry_listener), None)
        self._notification_listener = _NotificationListener(_EVENT(self._idled), _EVENT(self._resumed))
        if not self.roundtrip(timeout):
            self.close()
            return False
        if not (self.notifier and self.seat):
            self.error = "the compositor has no ext-idle-notify-v1"
            return False
        return True

    def roundtrip(self, timeout):
        """wl_display_roundtrip with a time limit: a wl_display.sync, then
        read until its callback is done. False on a broken connection or
        when the compositor does not answer within TIMEOUT seconds."""
        import select
        import time
        done = []
        callback = self.marshal(ctypes.c_void_p(self.display), ctypes.c_uint32(0),       # wl_display.sync
                                ctypes.c_void_p(self.iface_callback),
                                ctypes.c_uint32(self.wl.wl_proxy_get_version(self.display)), ctypes.c_uint32(0),
                                ctypes.c_void_p(None))
        if not callback:
            self.error = "the compositor closed the connection"
            return False
        self._sync_done = _SyncListener(_DONE(lambda *_a: done.append(True)))
        self.wl.wl_proxy_add_listener(callback, ctypes.byref(self._sync_done), None)
        end = time.monotonic() + timeout
        ok = True
        while not done:
            while self.wl.wl_display_prepare_read(self.display) != 0:
                if self.wl.wl_display_dispatch_pending(self.display) < 0:
                    ok = False
                    break
            if not ok or done:
                if not ok:
                    break
                self.wl.wl_display_cancel_read(self.display)
                break
            self.wl.wl_display_flush(self.display)
            left = end - time.monotonic()
            ready = select.select([self.wl.wl_display_get_fd(self.display)], [], [], max(0, left))[0] if left > 0 else []
            if not ready:
                self.wl.wl_display_cancel_read(self.display)
                self.error = "the compositor did not answer within %g s" % timeout
                ok = False
                break
            if self.wl.wl_display_read_events(self.display) < 0 \
                    or self.wl.wl_display_dispatch_pending(self.display) < 0:
                self.error = "the compositor closed the connection"
                ok = False
                break
        self.wl.wl_proxy_destroy(callback)
        return ok and bool(done)

    def _name_of(self, iface):
        if isinstance(iface, ctypes.c_void_p):
            names = {self.iface_seat: b"wl_seat", self.iface_compositor: b"wl_compositor"}
            return names[iface.value]
        return iface._obj.name

    # ---------------------------------------------------------- the events --
    def _idled(self, _data, _proxy):
        try:
            self.on_idled(self.timeout)
        except Exception as e:                       # never raise through C
            self.error = "idled: %s" % e

    def _resumed(self, _data, _proxy):
        try:
            self.on_resumed()
        except Exception as e:
            self.error = "resumed: %s" % e

    # ------------------------------------------------------------ requests --
    def watch(self, seconds):
        """Be told after SECONDS without input (and when it ends); None or 0:
        not at all. A new notification starts counting from now."""
        if not self.notifier or not self.seat:
            return False
        if self.notification:
            self.marshal(ctypes.c_void_p(self.notification), ctypes.c_uint32(0), ctypes.c_void_p(None),
                         ctypes.c_uint32(1), ctypes.c_uint32(MARSHAL_DESTROY))
            self.notification = None
        self.timeout = int(seconds) if seconds else None
        if self.timeout:
            ms = min(self.timeout * 1000, 0xFFFFFFFF)
            self.notification = self.marshal(
                ctypes.c_void_p(self.notifier), ctypes.c_uint32(1), ctypes.byref(self.notification_iface),
                ctypes.c_uint32(1), ctypes.c_uint32(0), ctypes.c_void_p(None), ctypes.c_uint32(ms),
                ctypes.c_void_p(self.seat))
            if self.notification:
                self.wl.wl_proxy_add_listener(self.notification, ctypes.byref(self._notification_listener), None)
        self.flush()
        return bool(self.notification) or not self.timeout

    def inhibit(self, on):
        """Hold (True) or drop (False) an idle inhibitor on a surface of our
        own that is never shown. False when the compositor cannot."""
        if on and not self.inhibitor:
            if not self.manager or not self.compositor:
                return False
            if not self.surface:
                self.surface = self.marshal(ctypes.c_void_p(self.compositor), ctypes.c_uint32(0),
                                            ctypes.c_void_p(self.iface_surface),
                                            ctypes.c_uint32(self.wl.wl_proxy_get_version(self.compositor)),
                                            ctypes.c_uint32(0), ctypes.c_void_p(None))
            if not self.surface:
                return False
            self.inhibitor = self.marshal(ctypes.c_void_p(self.manager), ctypes.c_uint32(1),
                                          ctypes.byref(self.inhibitor_iface), ctypes.c_uint32(1),
                                          ctypes.c_uint32(0), ctypes.c_void_p(None), ctypes.c_void_p(self.surface))
        elif not on and self.inhibitor:
            self.marshal(ctypes.c_void_p(self.inhibitor), ctypes.c_uint32(0), ctypes.c_void_p(None),
                         ctypes.c_uint32(1), ctypes.c_uint32(MARSHAL_DESTROY))
            self.inhibitor = None
        self.flush()
        return bool(self.inhibitor) == bool(on)

    # -------------------------------------------------------- the main loop --
    def fd(self):
        return self.wl.wl_display_get_fd(self.display) if self.display else -1

    def dispatch(self):
        """Read and handle what the compositor sent (the fd is readable).
        False once the connection is broken (the compositor has gone)."""
        if not self.display:
            return False
        if self.wl.wl_display_dispatch(self.display) < 0:
            self.error = "connection lost (error %d)" % self.wl.wl_display_get_error(self.display)
            return False
        return self.flush()

    def flush(self):
        if not self.display:
            return False
        self.wl.wl_display_flush(self.display)          # EAGAIN (a full socket) is sent later
        return True

    def close(self):
        if self.display:
            self.wl.wl_display_disconnect(self.display)
        self.display = None
        self.notifier = self.seat = self.compositor = self.manager = None
        self.notification = self.surface = self.inhibitor = None
