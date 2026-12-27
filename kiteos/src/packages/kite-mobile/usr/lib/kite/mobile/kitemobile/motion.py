"""The client's half of docs/MOTION-CONTRACT.md: tell the compositor what a
surface is, and hear from it when something was moved or put away.

    m = Motion(window)              # any Gtk.Window, before or after it is shown
    if m.available: ...             # the plug-in kite-mobile-motion is there
    m.role("sheet")
    m.page("push", done)            # call it in the turn that changes the page
    m.back("page")                  # what a Back would do now
    m.on_back, m.on_dismissed, m.on_insets, m.on_visibility = ...

kite_motion_v1 (compositor/protocols/kite-motion-v1.xml) spoken with ctypes
over GTK's own Wayland connection, so a request is in order with the window's
frames; no new library. Without the protocol (`available` False) every call is
harmless and page(..., done) calls DONE at once.

Costs: one look at the registry for each process (a round trip when the first
window opens), then a message for a page change. Nothing polls.
"""
import ctypes
import os

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib  # noqa: E402

from . import metrics  # noqa: E402

MANAGER = b"kite_motion_manager_v1"
ROLES = {"app": 0, "sheet": 1, "shade_left": 2, "shade_right": 3, "start": 4, "home": 5, "keyboard": 6, "card": 7,
         "lock": 8, "task_view": 9}
PAGES = {"push": 0, "pop": 1, "replace": 2, "cut": 3, "reset": 4}
BACKS = {"leave": 0, "page": 1, "quiet": 2}
DISMISS = {"none": 0, "drag": 1, "outside": 2, "back": 4, "all": 7}
REASONS = ("drag", "outside", "back", "client", "other", "aside")
VISIBILITY = ("parked", "arriving", "shown", "leaving")

# The messages of kite_motion_surface_v1 in the protocol file's order: (name,
# signature). tests/mobile/test_motion.py compares them with the file.
REQUESTS = (("destroy", ""), ("set_role", "u"), ("page", "uu"), ("set_back", "u"), ("ack_back", "u"),
            ("forget_pages", ""), ("set_page_colour", "u"), ("set_dismiss", "u"), ("follow_finger", ""), ("show", ""),
            ("hide", ""), ("set_field", "iiii"), ("set_head", "u"))
EVENTS = (("page_done", "u"), ("back", "u"), ("dismissed", "u"), ("visibility", "u"), ("insets", "iiii"))
OPCODE = {name: i for i, (name, _s) in enumerate(REQUESTS)}


class Message(ctypes.Structure):
    _fields_ = [("name", ctypes.c_char_p), ("signature", ctypes.c_char_p),
                ("types", ctypes.POINTER(ctypes.c_void_p))]


class Interface(ctypes.Structure):
    _fields_ = [("name", ctypes.c_char_p), ("version", ctypes.c_int),
                ("method_count", ctypes.c_int), ("methods", ctypes.POINTER(Message)),
                ("event_count", ctypes.c_int), ("events", ctypes.POINTER(Message))]


_GLOBAL = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_char_p, ctypes.c_uint32)
_REMOVE = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32)
_ONE = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32)
_FOUR = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, *[ctypes.c_int32] * 4)


class _RegistryListener(ctypes.Structure):
    _fields_ = [("added", _GLOBAL), ("removed", _REMOVE)]


class _SurfaceListener(ctypes.Structure):
    _fields_ = [("page_done", _ONE), ("back", _ONE), ("dismissed", _ONE), ("visibility", _ONE), ("insets", _FOUR)]


class Library:
    """libwayland-client on the Wayland connection DISPLAY (a wl_display address)."""

    def __init__(self, display):
        self.display = display
        wl = self.wl = ctypes.CDLL("libwayland-client.so.0")
        for name, res, args in (
                ("wl_proxy_get_version", ctypes.c_uint32, [ctypes.c_void_p]),
                ("wl_proxy_add_listener", ctypes.c_int, [ctypes.c_void_p] * 3),
                ("wl_proxy_destroy", None, [ctypes.c_void_p]),
                ("wl_proxy_create_wrapper", ctypes.c_void_p, [ctypes.c_void_p]),
                ("wl_proxy_wrapper_destroy", None, [ctypes.c_void_p]),
                ("wl_proxy_set_queue", None, [ctypes.c_void_p] * 2),
                ("wl_display_create_queue", ctypes.c_void_p, [ctypes.c_void_p]),
                ("wl_event_queue_destroy", None, [ctypes.c_void_p]),
                ("wl_display_roundtrip_queue", ctypes.c_int, [ctypes.c_void_p] * 2),
                ("wl_display_flush", ctypes.c_int, [ctypes.c_void_p])):
            function = getattr(wl, name)
            function.restype, function.argtypes = res, args
        # The two that every frame of a scroll calls dozens of times, not through CDLL: that hands Python to another thread for
        # each call, and beside one that loads pictures the next call waits up to 5 ms for its turn. They only write into memory.
        quick = ctypes.PyDLL("libwayland-client.so.0")
        quick.wl_proxy_get_version.restype, quick.wl_proxy_get_version.argtypes = ctypes.c_uint32, [ctypes.c_void_p]
        wl.wl_proxy_get_version = quick.wl_proxy_get_version
        self.marshal = quick.wl_proxy_marshal_flags         # variadic: every argument is given its type
        self.marshal.restype = ctypes.c_void_p
        self._keep = []

    def messages(self, table):
        """(count, array) for an Interface, from ((name, signature), ...) without objects in them."""
        array = (Message * len(table))()
        self._keep.append(array)
        for i, (name, signature) in enumerate(table):
            none = (ctypes.c_void_p * max(1, len(signature)))()
            self._keep.append(none)
            array[i] = Message(name.encode(), signature.encode(), ctypes.cast(none, ctypes.POINTER(ctypes.c_void_p)))
        return len(table), array

    def bind(self, wanted):
        """{name: proxy} for the globals WANTED {name: (interface, version)} that the compositor has.
        The registry is looked through on an event queue of our own, so that
        nothing of GTK's is handled in the middle of it."""
        wl, found = self.wl, {}
        queue = wl.wl_display_create_queue(self.display)
        wrapper = wl.wl_proxy_create_wrapper(self.display)
        wl.wl_proxy_set_queue(wrapper, queue)
        registry = self.marshal(ctypes.c_void_p(wrapper), ctypes.c_uint32(1),
                                ctypes.c_void_p(ctypes.addressof(ctypes.c_void_p.in_dll(wl, "wl_registry_interface"))),
                                ctypes.c_uint32(wl.wl_proxy_get_version(wrapper)), ctypes.c_uint32(0),
                                ctypes.c_void_p(None))

        def added(_data, reg, name, interface, version):
            if interface in wanted and interface not in found:
                kind, most = wanted[interface]
                version = min(version, most)
                found[interface] = self.marshal(ctypes.c_void_p(reg), ctypes.c_uint32(0), ctypes.byref(kind),
                                                ctypes.c_uint32(version), ctypes.c_uint32(0), ctypes.c_uint32(name),
                                                ctypes.c_char_p(interface), ctypes.c_uint32(version), ctypes.c_void_p(None))
        listener = _RegistryListener(_GLOBAL(added), _REMOVE(lambda *_a: None))
        wl.wl_proxy_add_listener(registry, ctypes.byref(listener), None)
        wl.wl_display_roundtrip_queue(self.display, queue)
        wl.wl_proxy_destroy(registry)
        wl.wl_proxy_wrapper_destroy(wrapper)
        for proxy in found.values():
            wl.wl_proxy_set_queue(proxy, None)      # what comes from it is GTK's to hand out
        wl.wl_event_queue_destroy(queue)
        return found


class Client(Library):
    """The motion protocol on one Wayland connection."""

    def __init__(self, display):
        super().__init__(display)
        self.surface_iface = Interface(b"kite_motion_surface_v1", 2, *self.messages(REQUESTS), *self.messages(EVENTS))
        types = (ctypes.c_void_p * 2)(ctypes.addressof(self.surface_iface),
                                      ctypes.addressof(ctypes.c_void_p.in_dll(self.wl, "wl_surface_interface")))
        methods = (Message * 2)(Message(b"destroy", b"", None),
                                Message(b"get_surface", b"no", ctypes.cast(types, ctypes.POINTER(ctypes.c_void_p))))
        self._keep += [types, methods]
        self.manager_iface = Interface(MANAGER, 2, 2, methods, 0, None)
        self.manager = self.bind({MANAGER: (self.manager_iface, 2)}).get(MANAGER)
        self.version = self.wl.wl_proxy_get_version(self.manager) if self.manager else 0

    def surface(self, wl_surface, listener):
        proxy = self.marshal(ctypes.c_void_p(self.manager), ctypes.c_uint32(1), ctypes.byref(self.surface_iface),
                             ctypes.c_uint32(self.version), ctypes.c_uint32(0), ctypes.c_void_p(None), ctypes.c_void_p(wl_surface))
        self.wl.wl_proxy_add_listener(proxy, ctypes.byref(listener), None)
        return proxy

    def send(self, proxy, request, *values):
        self.marshal(ctypes.c_void_p(proxy), ctypes.c_uint32(OPCODE[request]), ctypes.c_void_p(None), ctypes.c_uint32(self.version),
                     ctypes.c_uint32(1 if request == "destroy" else 0), *[ctypes.c_uint32(v & 0xffffffff) for v in values])


_client = {"looked": False, "client": None, "gdk": None}


def _gdk():
    if _client["gdk"] is None:
        gdk = ctypes.CDLL("libgdk-3.so.0")
        for name in ("gdk_wayland_display_get_wl_display", "gdk_wayland_window_get_wl_surface"):
            function = getattr(gdk, name)
            function.restype, function.argtypes = ctypes.c_void_p, [ctypes.c_void_p]
        _client["gdk"] = gdk
    return _client["gdk"]


def wl_display():
    """The wl_display GTK is connected to, or None."""
    display = Gdk.Display.get_default()
    if display is None or type(display).__name__ != "GdkWaylandDisplay":
        return None
    return _gdk().gdk_wayland_display_get_wl_display(hash(display))


def wl_surface(window):
    """The wl_surface of a Gdk.Window that is a window of its own, or None."""
    return _gdk().gdk_wayland_window_get_wl_surface(hash(window)) if window is not None else None


def client():
    """The process's Client, or None (no Wayland, no plug-in, KITE_MOTION=0)."""
    if not _client["looked"]:
        _client["looked"] = True
        display = Gdk.Display.get_default()
        if os.environ.get("KITE_MOTION") != "0" and display is not None and \
                type(display).__name__ == "GdkWaylandDisplay":
            try:
                found = Client(_gdk().gdk_wayland_display_get_wl_display(hash(display)))
                _client["client"] = found if found.manager else None
            except (OSError, AttributeError) as e:
                print("kitemobile: no motion protocol: %s" % e, flush=True)
    return _client["client"]


class Motion:
    """One window's side of the contract. What is said before the window has
    a surface is kept and said then."""

    def __init__(self, window):
        self.window = window
        self.client = client()
        self.available = self.client is not None
        self.proxy = None
        self.serial = 0
        self.waiting = {}                       # serial -> (done, timer)
        self.back_serial = None
        self.moves_back = True                  # the compositor shows the page below by itself (not in the shell's surfaces)
        self.state = {}                         # request -> its last arguments
        self.on_back = self.on_dismissed = self.on_insets = self.on_visibility = None
        if not self.available:
            return
        self._listener = _SurfaceListener(_ONE(self._page_done), _ONE(self._back), _ONE(self._dismissed),
                                          _ONE(self._visibility), _FOUR(self._insets))
        # GDK makes a new wl_surface each time a window is shown again
        window.connect("map", lambda *_: self._attach())
        window.connect("unmap", lambda *_: self._detach())
        window.connect("destroy", lambda *_: self._detach())
        window.connect("realize", lambda *_: self._attach())
        if window.get_realized():
            self._attach()

    def _attach(self):
        window = self.window.get_window()
        if self.proxy or window is None:
            return
        surface = _gdk().gdk_wayland_window_get_wl_surface(hash(window))
        if not surface:
            return
        self.proxy = self.client.surface(surface, self._listener)
        for request, values in self.state.items():
            self.client.send(self.proxy, request, *values)

    def _detach(self):
        if self.proxy:
            self.client.send(self.proxy, "destroy")
            self.proxy = None
        for serial in list(self.waiting):
            self._finish(serial)

    def _say(self, request, *values, keep=False):
        if not self.available:
            return
        if keep:
            if self.state.get(request) == values:
                return
            self.state[request] = values
        if self.proxy:
            self.client.send(self.proxy, request, *values)

    # -- what the window says
    def role(self, name):
        self._say("set_role", ROLES[name], keep=True)

    def back(self, kind):
        self._say("set_back", BACKS[kind], keep=True)

    def dismiss(self, *ways):
        self._say("set_dismiss", sum(DISMISS[w] for w in ways), keep=True)

    def page_colour(self, rgb):
        self._say("set_page_colour", rgb, keep=True)

    def forget_pages(self):
        self._say("forget_pages")

    def field(self, x, y, width, height):
        """The line of the text cursor, in the frame that is painted now."""
        if self.available and self.client.version >= 2:
            self._say("set_field", x, y, width, height, keep=True)

    def head(self, height):
        """So much at the top stays when the page moves for the keyboard."""
        if self.available and self.client.version >= 2:
            self._say("set_head", height, keep=True)

    def follow_finger(self):
        self._say("follow_finger")

    def show(self):
        self._say("show")

    def hide(self):
        self._say("hide")

    def page(self, kind, done=None):
        """The next frame shows another page. DONE() when it is in place."""
        if self.back_serial is not None and kind == "pop" and self.moves_back:
            serial, self.back_serial = self.back_serial, None
            self._say("ack_back", serial)       # the compositor has moved it already
        elif self.proxy:
            self.serial = (self.serial % 0x7fffffff) + 1
            self._say("page", self.serial, PAGES[kind])
            if done:
                serial = self.serial
                self.waiting[serial] = (done, GLib.timeout_add(metrics.PAGE_TIMEOUT, self._late, serial))
            return
        if done:
            GLib.idle_add(lambda: done() and False)

    # -- what the compositor says (called by libwayland: never raise)
    def _late(self, serial):
        done, _timer = self.waiting.pop(serial, (None, 0))
        if done:
            done()
        return False

    def _finish(self, serial):
        done, timer = self.waiting.pop(serial, (None, 0))
        if timer:
            GLib.source_remove(timer)
        if done:
            done()

    def _later(self, callback, *args):
        """Run CALLBACK from the main loop, not from inside libwayland."""
        def run():
            callback(*args)
            return False
        GLib.idle_add(run, priority=GLib.PRIORITY_HIGH)

    def _page_done(self, _data, _proxy, serial):
        self._later(self._finish, serial)

    def _back(self, _data, _proxy, serial):
        self._later(self._go_back, serial)

    def _go_back(self, serial):
        self.back_serial = serial
        handled = self.on_back() if self.on_back else False
        if self.back_serial is not None:        # nothing was popped: show the page as it is
            self.back_serial = None
            self._say("ack_back", serial)
            if not handled:
                self.window.queue_draw()

    def _dismissed(self, _data, _proxy, reason):
        if self.on_dismissed:
            self._later(self.on_dismissed, REASONS[reason] if reason < len(REASONS) else "other")

    def _visibility(self, _data, _proxy, state):
        if self.on_visibility and state < len(VISIBILITY):
            self._later(self.on_visibility, VISIBILITY[state])

    def _insets(self, _data, _proxy, top, right, bottom, left):
        if self.on_insets:
            self._later(self.on_insets, top, right, bottom, left)
