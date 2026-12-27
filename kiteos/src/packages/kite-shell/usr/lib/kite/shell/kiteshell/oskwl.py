"""The on-screen keyboard's Wayland side (part of kite-shell), in plain ctypes
over libwayland-client, so nothing new is installed (no pywayland).

Two protocols, both on Wayfire 0.9 with its `input-method-v1` plug-in loaded:

* zwp_input_method_v1 (the weston input-method protocol). The compositor
  relays text-input-v3 (GTK 3 and 4, Chromium) and text-input-v1 from the
  focused client to the one program that bound this global: `activate` when a
  text field gets the focus, `deactivate` when it loses it. Characters go
  back with the context's `commit_string`.
* zwp_virtual_keyboard_v1 for the keys that are not text: Backspace, Enter,
  Tab, the arrows. A small keymap of just those keys is sent once.

    client = ImeClient(on_activate, on_deactivate)   # connects, binds, or raises Unavailable
    client.fd                                        # poll this; call client.dispatch() when readable
    client.commit_text("a")                          # into the active field
    client.press("BackSpace"); client.release("BackSpace")   # or tap("Enter")
    client.close()

Costs: one socket, read only when the compositor sends something (a field
gaining or losing focus); no timers. The interface tables (INTERFACES) and the
keymap text are plain data and are checked by tests/shell/test_osk_wl.py.
"""
import ctypes
import os
import time

from . import oskmodel

WL_MARSHAL_FLAG_DESTROY = 1


class Unavailable(Exception):
    """No compositor, or it lacks the protocols (the plug-in is not loaded)."""


# ---------------------------------------------------------------- data --
# Interface tables, from input-method-unstable-v1.xml (weston) and
# virtual-keyboard-unstable-v1.xml. Each message: (name, signature, [interface
# name or None for each argument]).
INTERFACES = {
    "zwp_input_method_v1": (1, [], [
        ("activate", "n", ["zwp_input_method_context_v1"]),
        ("deactivate", "o", ["zwp_input_method_context_v1"]),
    ]),
    "zwp_input_method_context_v1": (1, [
        ("destroy", "", []),
        ("commit_string", "us", [None, None]),
        ("preedit_string", "uss", [None, None, None]),
        ("preedit_styling", "uuu", [None, None, None]),
        ("preedit_cursor", "i", [None]),
        ("delete_surrounding_text", "iu", [None, None]),
        ("cursor_position", "ii", [None, None]),
        ("modifiers_map", "a", [None]),
        ("keysym", "uuuuu", [None] * 5),
        ("grab_keyboard", "n", ["wl_keyboard"]),
        ("key", "uuuu", [None] * 4),
        ("modifiers", "uuuuu", [None] * 5),
        ("language", "us", [None, None]),
        ("text_direction", "uu", [None, None]),
    ], [
        ("surrounding_text", "suu", [None] * 3),
        ("reset", "", []),
        ("content_type", "uu", [None, None]),
        ("invoke_action", "uu", [None, None]),
        ("commit_state", "u", [None]),
        ("preferred_language", "s", [None]),
    ]),
    "zwp_virtual_keyboard_manager_v1": (1, [
        ("create_virtual_keyboard", "on", ["wl_seat", "zwp_virtual_keyboard_v1"]),
    ], []),
    "zwp_virtual_keyboard_v1": (1, [
        ("keymap", "uhu", [None, None, None]),
        ("key", "uuu", [None, None, None]),
        ("modifiers", "uuuu", [None] * 4),
        ("destroy", "", []),
    ], []),
}
# Opcodes of the requests used below (their index in the lists above).
CTX_COMMIT_STRING, CTX_DESTROY = 1, 0
CTX_GRAB_KEYBOARD, CTX_KEY, CTX_MODIFIERS = 9, 10, 11
VK_KEYMAP, VK_KEY = 0, 1

# The keys the virtual keyboard can press: name -> (evdev code, keysym name).
KEYS = {
    "Escape": (1, "Escape"), "BackSpace": (14, "BackSpace"), "Tab": (15, "Tab"), "Enter": (28, "Return"),
    "Home": (102, "Home"), "Up": (103, "Up"), "Left": (105, "Left"), "Right": (106, "Right"),
    "End": (107, "End"), "Down": (108, "Down"), "Delete": (111, "Delete"),
}


# Characters typed with no text field (owner, 2026-12-10: the taskbar's keyboard
# button opens the board anywhere, also over apps that do not speak Wayland's
# text input): each character gets a key of its own in the virtual keyboard's
# keymap, as wtype does, and the keymap is sent again when a new one is needed.
# Evdev codes 130..247 (xkb keycodes up to 255), clear of KEYS; when all are
# taken, the character used longest ago gives up its key.
CHAR_CODES = tuple(range(130, 248))


def keysym_name(ch):
    """The xkb keysym name of a character (xkbcommon reads "U00E9" as é)."""
    return "U%04X" % ord(ch)


class CharKeys:
    """Which key types which character (no Wayland, so it is tested alone)."""

    def __init__(self, codes=CHAR_CODES):
        self.free = list(codes)
        self.codes = {}                       # character -> code, least recently used first

    def code(self, ch):
        """(code, changed): the key for CH; CHANGED when the keymap must be sent again."""
        if ch in self.codes:
            code = self.codes.pop(ch)
            self.codes[ch] = code
            return code, False
        if self.free:
            code = self.free.pop(0)
        else:
            code = self.codes.pop(next(iter(self.codes)))
        self.codes[ch] = code
        return code, True

    def symbols(self):
        return [(code, keysym_name(ch)) for ch, code in self.codes.items()]


def keymap_text(chars=()):
    """An xkb keymap holding KEYS and the (code, keysym name) pairs CHARS
    (xkb keycode = evdev code + 8)."""
    keys = list(KEYS.values()) + list(chars)
    codes = "".join(" <K%d> = %d;" % (code, code + 8) for code, _sym in keys)
    syms = "".join(" key <K%d> { [ %s ] };" % (code, sym) for code, sym in keys)
    return ('xkb_keymap {\n'
            'xkb_keycodes "kite-osk" { minimum = 8; maximum = 255;%s };\n'
            'xkb_types "kite-osk" { include "complete" };\n'
            'xkb_compat "kite-osk" { include "complete" };\n'
            'xkb_symbols "kite-osk" {%s };\n'
            '};\n' % (codes, syms))


def arg_count(signature):
    return sum(1 for c in signature if c.isalpha())


# ------------------------------------------------------------- ctypes --
class _Message(ctypes.Structure):
    _fields_ = [("name", ctypes.c_char_p), ("signature", ctypes.c_char_p),
                ("types", ctypes.POINTER(ctypes.c_void_p))]


class _Interface(ctypes.Structure):
    _fields_ = [("name", ctypes.c_char_p), ("version", ctypes.c_int),
                ("method_count", ctypes.c_int), ("methods", ctypes.POINTER(_Message)),
                ("event_count", ctypes.c_int), ("events", ctypes.POINTER(_Message))]


class _Tables:
    """Our interfaces as libwayland wants them, built once and kept alive."""

    def __init__(self, lib):
        self.keep = []
        self.by_name = {}
        for name in INTERFACES:
            iface = _Interface()
            iface.name = name.encode()
            self.by_name[name] = iface
        for name, (version, requests, events) in INTERFACES.items():
            iface = self.by_name[name]
            iface.version = version
            iface.method_count, iface.methods = self.messages(lib, requests)
            iface.event_count, iface.events = self.messages(lib, events)
        self.lib = lib

    def address(self, lib, name):
        if name in self.by_name:
            return ctypes.addressof(self.by_name[name])
        return ctypes.addressof(_Interface.in_dll(lib, name + "_interface"))

    def messages(self, lib, items):
        if not items:
            return 0, None
        array = (_Message * len(items))()
        for i, (name, signature, types) in enumerate(items):
            table = (ctypes.c_void_p * max(1, len(types)))()
            for j, t in enumerate(types):
                table[j] = self.address(lib, t) if t else None
            self.keep.append(table)
            array[i].name = name.encode()
            array[i].signature = signature.encode()
            array[i].types = ctypes.cast(table, ctypes.POINTER(ctypes.c_void_p))
        self.keep.append(array)
        return len(items), ctypes.cast(array, ctypes.POINTER(_Message))

    def get(self, name):
        return ctypes.addressof(self.by_name[name])


def _load():
    try:
        lib = ctypes.CDLL("libwayland-client.so.0")
    except OSError as e:
        raise Unavailable("libwayland-client: %s" % e)
    lib.wl_display_connect.restype = ctypes.c_void_p
    lib.wl_display_connect.argtypes = [ctypes.c_char_p]
    lib.wl_display_disconnect.argtypes = [ctypes.c_void_p]
    lib.wl_display_get_fd.argtypes = [ctypes.c_void_p]
    lib.wl_display_dispatch.argtypes = [ctypes.c_void_p]
    lib.wl_display_roundtrip.argtypes = [ctypes.c_void_p]
    lib.wl_display_flush.argtypes = [ctypes.c_void_p]
    lib.wl_proxy_add_listener.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    lib.wl_proxy_get_version.argtypes = [ctypes.c_void_p]
    lib.wl_proxy_marshal_flags.restype = ctypes.c_void_p
    return lib


def _marshal(lib, proxy, opcode, interface, version, flags, *args):
    """wl_proxy_marshal_flags with the argument types of ARGS (ints are
    32-bit, bytes are strings, None and addresses are pointers)."""
    types = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32]
    values = []
    for a in args:
        if isinstance(a, ctypes.c_void_p):
            types.append(ctypes.c_void_p)
            a = a.value
        elif isinstance(a, int):
            types.append(ctypes.c_int32 if a < 0 else ctypes.c_uint32)
        elif isinstance(a, bytes):
            types.append(ctypes.c_char_p)
        else:
            types.append(ctypes.c_void_p)
        values.append(a)
    lib.wl_proxy_marshal_flags.argtypes = types
    return lib.wl_proxy_marshal_flags(proxy, opcode, interface, version, flags, *values)


_GLOBAL = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_char_p, ctypes.c_uint32)
_REMOVE = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32)
_ACTIVATE = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
_STR_UU = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32, ctypes.c_uint32)
_NONE = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p)
_UU = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32)
_U = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32)
_STR = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p)


class _RegistryListener(ctypes.Structure):
    _fields_ = [("global_", _GLOBAL), ("global_remove", _REMOVE)]


class _ImeListener(ctypes.Structure):
    _fields_ = [("activate", _ACTIVATE), ("deactivate", _ACTIVATE)]


_KEYMAP = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int32, ctypes.c_uint32)
_SERIAL_OBJ = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p)
_SERIAL_OBJ_ARR = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p,
                                   ctypes.c_void_p)
_KEY4 = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32,
                         ctypes.c_uint32)
_MODS5 = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32,
                          ctypes.c_uint32, ctypes.c_uint32)
_INT2 = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int32, ctypes.c_int32)


class _KeyboardListener(ctypes.Structure):
    """wl_keyboard's events (the grab's object is version 1; repeat_info is never sent to it)."""
    _fields_ = [("keymap", _KEYMAP), ("enter", _SERIAL_OBJ_ARR), ("leave", _SERIAL_OBJ), ("key", _KEY4),
                ("modifiers", _MODS5), ("repeat_info", _INT2)]


class _CtxListener(ctypes.Structure):
    _fields_ = [("surrounding_text", _STR_UU), ("reset", _NONE), ("content_type", _UU),
                ("invoke_action", _UU), ("commit_state", _U), ("preferred_language", _STR)]


class ImeClient:
    def __init__(self, on_activate, on_deactivate, display_name=None):
        """ON_ACTIVATE(hint, purpose) when a text field is entered, with 0 and 0;
        what it is for follows in the same breath with ON_CONTENT(hint, purpose)
        (kite-wayfire's patch 20; Debian's Wayfire says it with the field's next
        change only). ON_DEACTIVATE() when it is left."""
        self.on_activate, self.on_deactivate = on_activate, on_deactivate
        self.on_content = None
        self.lib = _load()
        self.tables = _Tables(self.lib)
        self.display = self.lib.wl_display_connect(display_name.encode() if display_name else None)
        if not self.display:
            raise Unavailable("no Wayland display")
        self.registry = None
        self.globals = {}
        self.ime = self.seat = self.vk_manager = self.vk = None
        self.ctx = None
        self.grab_proxy = None
        # The keyboard grab (oskmodel.Grab); KITE_OSK_NOGRAB=1 turns it off (a test and diagnosis switch).
        self.grabbing = not os.environ.get("KITE_OSK_NOGRAB")
        self.grab = oskmodel.Grab(self.forward_key, self.forward_modifiers, self.on_typing)
        self.on_physical_key = None
        self.chars = CharKeys()
        self.serial = 0
        self.purpose = self.hint = 0
        self.closed = False
        self.keep = []
        self.bind_all()

    # ---- start up ----
    def bind_all(self):
        lib = self.lib
        registry_iface = ctypes.addressof(ctypes.c_char.in_dll(lib, "wl_registry_interface"))
        # wl_display.get_registry is request 1
        self.registry = _marshal(lib, self.display, 1, registry_iface, 1, 0, None)
        listener = _RegistryListener(_GLOBAL(self.on_global), _REMOVE(lambda *a: None))
        self.keep.append(listener)
        lib.wl_proxy_add_listener(self.registry, ctypes.addressof(listener), None)
        lib.wl_display_roundtrip(self.display)
        if "zwp_input_method_v1" not in self.globals:
            self.close()
            raise Unavailable("the compositor has no zwp_input_method_v1 "
                              "(the input-method-v1 plug-in is not loaded)")
        self.ime = self.bind("zwp_input_method_v1", 1)
        ime_listener = _ImeListener(_ACTIVATE(self.on_ime_activate), _ACTIVATE(self.on_ime_deactivate))
        self.keep.append(ime_listener)
        lib.wl_proxy_add_listener(self.ime, ctypes.addressof(ime_listener), None)
        if "wl_seat" in self.globals and "zwp_virtual_keyboard_manager_v1" in self.globals:
            self.seat = self.bind("wl_seat", 1)
            self.vk_manager = self.bind("zwp_virtual_keyboard_manager_v1", 1)
            self.vk = _marshal(lib, self.vk_manager, 0, self.tables.get("zwp_virtual_keyboard_v1"), 1, 0,
                               ctypes.c_void_p(self.seat), None)
            self.send_keymap()
        lib.wl_display_roundtrip(self.display)

    def on_global(self, _data, _registry, name, interface, version):
        self.globals[interface.decode()] = (name, version)

    def bind(self, interface, version):
        name, offered = self.globals[interface]
        iface = self.tables.address(self.lib, interface)
        return _marshal(self.lib, self.registry, 0, iface, min(version, offered), 0,
                        name, interface.encode(), min(version, offered), None)

    def send_keymap(self):
        text = keymap_text(self.chars.symbols()).encode() + b"\0"
        fd = os.memfd_create("kite-osk-keymap", 0)
        try:
            os.write(fd, text)
            _marshal(self.lib, self.vk, VK_KEYMAP, None, 1, 0, 1, fd, len(text))   # 1 = xkb_v1
            self.lib.wl_display_flush(self.display)
        finally:
            os.close(fd)

    # ---- the input method ----
    def on_ime_activate(self, _data, _ime, ctx):
        self.drop_context()
        self.ctx = ctx
        listener = _CtxListener(_STR_UU(lambda *a: None), _NONE(lambda *a: None),
                                _UU(self.on_content_type), _UU(lambda *a: None),
                                _U(self.on_commit_state), _STR(lambda *a: None))
        self.ctx_listener = listener
        self.lib.wl_proxy_add_listener(ctx, ctypes.addressof(listener), None)
        self.purpose = self.hint = 0
        self.start_grab()
        self.on_activate(0, 0)

    def on_ime_deactivate(self, _data, _ime, ctx):
        self.drop_context()
        self.on_deactivate()

    def on_content_type(self, _data, _ctx, hint, purpose):
        self.hint, self.purpose = hint, purpose
        if self.on_content is not None:
            self.on_content(hint, purpose)

    def on_commit_state(self, _data, _ctx, serial):
        self.serial = serial

    def drop_context(self):
        self.grab_proxy = None
        if self.ctx:
            _marshal(self.lib, self.ctx, CTX_DESTROY, None, 1, WL_MARSHAL_FLAG_DESTROY)
            self.ctx = None
            self.flush()

    # ---- the keyboard grab ----
    def start_grab(self):
        """Take the keyboard of this context (every key, physical or virtual, comes to us)
        and give each event straight back to the application (oskmodel.Grab)."""
        self.grab.reset()
        if not self.grabbing or not self.ctx:
            return
        iface = self.tables.address(self.lib, "wl_keyboard")
        proxy = _marshal(self.lib, self.ctx, CTX_GRAB_KEYBOARD, iface, 1, 0, None)
        if not proxy:
            return
        listener = _KeyboardListener(
            _KEYMAP(self.on_grab_keymap), _SERIAL_OBJ_ARR(lambda *a: None), _SERIAL_OBJ(lambda *a: None),
            _KEY4(self.on_grab_key), _MODS5(self.on_grab_modifiers), _INT2(lambda *a: None))
        self.kb_listener = listener
        self.grab_proxy = proxy
        self.lib.wl_proxy_add_listener(proxy, ctypes.addressof(listener), None)

    def on_grab_keymap(self, _data, _kb, _format, fd, _size):
        try:
            os.close(fd)                      # the compositor's keymap is not needed: keys are passed on as codes
        except OSError:
            pass

    def on_grab_key(self, _data, _kb, _serial, time_ms, code, state):
        try:
            self.grab.key(time_ms, code, state)
        except Exception as e:                # the key was passed on first; a bug in the hiding costs nothing else
            print("kite-osk: grab: %s" % e, flush=True)

    def on_grab_modifiers(self, _data, _kb, _serial, depressed, latched, locked, group):
        self.grab.modifiers(depressed, latched, locked, group)

    def forward_key(self, time_ms, code, state):
        if self.ctx:
            _marshal(self.lib, self.ctx, CTX_KEY, None, 1, 0, self.serial, time_ms, code, state)
            self.flush()

    def forward_modifiers(self, depressed, latched, locked, group):
        if self.ctx:
            _marshal(self.lib, self.ctx, CTX_MODIFIERS, None, 1, 0, self.serial, depressed, latched, locked, group)
            self.flush()

    def on_typing(self):
        if self.on_physical_key is not None:
            self.on_physical_key()

    # ---- sending ----
    def commit_text(self, text):
        """Type TEXT into the active field; with none active (the board opened from
        the taskbar), through the virtual keyboard. False when neither can."""
        if not self.ctx:
            return self.type_keys(text)
        _marshal(self.lib, self.ctx, CTX_COMMIT_STRING, None, 1, 0, self.serial, text.encode("utf-8"))
        self.flush()
        return True

    def type_keys(self, text):
        """TEXT as key presses of the virtual keyboard, one key per character."""
        if not self.vk:
            return False
        for ch in text:
            if ch == "\n":
                self.tap("Enter")
                continue
            code, changed = self.chars.code(ch)
            if changed:
                self.send_keymap()
            stamp = int(time.monotonic() * 1000) & 0xFFFFFFFF
            _marshal(self.lib, self.vk, VK_KEY, None, 1, 0, stamp, code, 1)
            _marshal(self.lib, self.vk, VK_KEY, None, 1, 0, stamp, code, 0)
        self.flush()
        return True

    def key(self, name, down):
        if not self.vk or name not in KEYS:
            return False
        stamp = int(time.monotonic() * 1000) & 0xFFFFFFFF
        self.grab.own(KEYS[name][0], stamp)        # it comes back through the grab: not typing
        _marshal(self.lib, self.vk, VK_KEY, None, 1, 0, stamp, KEYS[name][0], 1 if down else 0)
        self.flush()
        return True

    def press(self, name):
        return self.key(name, True)

    def release(self, name):
        return self.key(name, False)

    def tap(self, name):
        return self.press(name) and self.release(name)

    def flush(self):
        if not self.closed:
            self.lib.wl_display_flush(self.display)

    # ---- the loop ----
    @property
    def fd(self):
        return self.lib.wl_display_get_fd(self.display)

    def dispatch(self):
        """Read and handle what the compositor sent. False when the
        connection is gone."""
        if self.closed:
            return False
        if self.lib.wl_display_dispatch(self.display) < 0:
            return False
        self.flush()
        return True

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.lib.wl_display_disconnect(self.display)
