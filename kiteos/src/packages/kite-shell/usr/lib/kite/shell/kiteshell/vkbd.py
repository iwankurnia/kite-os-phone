"""The shell's own virtual keyboard: Ctrl+V (or Ctrl+Shift+V) after a pick
in the clipboard history, and the characters of an emoji, typed into the
window that has the focus (kiteshell/insert.py decides which and when).

It is a second zwp_virtual_keyboard_v1 beside the on-screen keyboard's
(kite-osk, kiteshell/oskwl.py): Wayland lets every client make one. It never
binds the input method (zwp_input_method_v1): Wayfire's input-method-v1
plug-in lets only one client hold that, and kite-osk may be holding it.

    with vkbd.VirtualKeyboard() as keys:    # connects; raises oskwl.Unavailable
        keys.paste(shift=False)             # Ctrl+V; shift=True: Ctrl+Shift+V
        keys.type_text("👍🏽")               # each code point a key of its own

The keymap is made for the job: Control, Shift and V on their usual evdev
codes (29, 42, 47), so a key that passes through kite-osk's keyboard grab
(read there with the computer's own keymap) is still Ctrl+V; a character
gets a key of its own from 130 up (oskwl.CharKeys), as wtype does.

Costs: nothing while unused. A connection is opened for one pick (a few
milliseconds) and closed straight after.
"""
import time

from . import oskwl

CTRL, SHIFT, V = 29, 42, 47                 # evdev codes (KEY_LEFTCTRL, KEY_LEFTSHIFT, KEY_V)
MOD_SHIFT, MOD_CONTROL = 1, 4               # xkb's real modifiers: Shift is bit 0, Control bit 2
VK_MODIFIERS, VK_DESTROY = 2, 3


def keymap_text(chars=()):
    """An xkb keymap with Control_L, Shift_L and v on their usual codes (and
    as modifiers), and the (code, keysym name) pairs CHARS."""
    keys = [(CTRL, "Control_L"), (SHIFT, "Shift_L"), (V, "v, V")] + list(chars)
    codes = "".join(" <K%d> = %d;" % (code, code + 8) for code, _sym in keys)
    syms = "".join(" key <K%d> { [ %s ] };" % (code, sym) for code, sym in keys)
    mods = " modifier_map Control { <K%d> }; modifier_map Shift { <K%d> };" % (CTRL, SHIFT)
    return ('xkb_keymap {\n'
            'xkb_keycodes "kite-shell" { minimum = 8; maximum = 255;%s };\n'
            'xkb_types "kite-shell" { include "complete" };\n'
            'xkb_compat "kite-shell" { include "complete" };\n'
            'xkb_symbols "kite-shell" {%s%s };\n'
            '};\n' % (codes, syms, mods))


def paste_sequence(shift=False):
    """[(kind, value...)] for Ctrl+V or Ctrl+Shift+V: the key presses and the
    modifier state the window sees with them (both sent, as wtype does: not
    every compositor works the modifiers out from a virtual keyboard's keys)."""
    mods = MOD_CONTROL | (MOD_SHIFT if shift else 0)
    out = [("key", CTRL, 1)]
    if shift:
        out.append(("key", SHIFT, 1))
    out += [("mods", mods), ("key", V, 1), ("key", V, 0)]
    if shift:
        out.append(("key", SHIFT, 0))
    out += [("key", CTRL, 0), ("mods", 0)]
    return out


class VirtualKeyboard:
    def __init__(self, display_name=None):
        self.lib = oskwl._load()
        self.tables = oskwl._Tables(self.lib)
        self.display = self.lib.wl_display_connect(display_name.encode() if display_name else None)
        if not self.display:
            raise oskwl.Unavailable("no Wayland display")
        self.globals = {}
        self.keep = []
        self.vk = None
        self.closed = False
        self.chars = oskwl.CharKeys()
        try:
            self.bind()
        except Exception:
            self.close()
            raise

    def bind(self):
        import ctypes
        lib = self.lib
        registry_iface = ctypes.addressof(ctypes.c_char.in_dll(lib, "wl_registry_interface"))
        self.registry = oskwl._marshal(lib, self.display, 1, registry_iface, 1, 0, None)
        listener = oskwl._RegistryListener(oskwl._GLOBAL(self.on_global), oskwl._REMOVE(lambda *a: None))
        self.keep.append(listener)
        lib.wl_proxy_add_listener(self.registry, ctypes.addressof(listener), None)
        lib.wl_display_roundtrip(self.display)
        if "wl_seat" not in self.globals or "zwp_virtual_keyboard_manager_v1" not in self.globals:
            raise oskwl.Unavailable("the compositor offers no virtual keyboard")
        seat = self.bind_global("wl_seat", 1)
        manager = self.bind_global("zwp_virtual_keyboard_manager_v1", 1)
        self.vk = oskwl._marshal(lib, manager, 0, self.tables.get("zwp_virtual_keyboard_v1"), 1, 0,
                                 ctypes.c_void_p(seat), None)
        self.send_keymap()

    def on_global(self, _data, _registry, name, interface, version):
        self.globals[interface.decode()] = (name, version)

    def bind_global(self, interface, version):
        name, offered = self.globals[interface]
        iface = self.tables.address(self.lib, interface)
        return oskwl._marshal(self.lib, self.registry, 0, iface, min(version, offered), 0,
                              name, interface.encode(), min(version, offered), None)

    def send_keymap(self):
        import os
        text = keymap_text(self.chars.symbols()).encode() + b"\0"
        fd = os.memfd_create("kite-shell-keymap", 0)
        try:
            os.write(fd, text)
            oskwl._marshal(self.lib, self.vk, oskwl.VK_KEYMAP, None, 1, 0, 1, fd, len(text))   # 1 = xkb_v1
            self.lib.wl_display_flush(self.display)
        finally:
            os.close(fd)

    def send(self, steps):
        for step in steps:
            if step[0] == "mods":
                oskwl._marshal(self.lib, self.vk, VK_MODIFIERS, None, 1, 0, step[1], 0, 0, 0)
            else:
                stamp = int(time.monotonic() * 1000) & 0xFFFFFFFF
                oskwl._marshal(self.lib, self.vk, oskwl.VK_KEY, None, 1, 0, stamp, step[1], step[2])
        self.lib.wl_display_flush(self.display)

    def paste(self, shift=False):
        self.send(paste_sequence(shift))
        self.lib.wl_display_roundtrip(self.display)

    def type_text(self, text):
        """TEXT as key presses, one key per code point (a new keymap when a
        character has no key yet)."""
        for ch in text:
            code, changed = self.chars.code(ch)
            if changed:
                self.send_keymap()
            self.send([("key", code, 1), ("key", code, 0)])
        self.lib.wl_display_roundtrip(self.display)

    def close(self):
        if self.closed:
            return
        self.closed = True
        if self.vk:
            oskwl._marshal(self.lib, self.vk, VK_DESTROY, None, 1, oskwl.WL_MARSHAL_FLAG_DESTROY)
            self.lib.wl_display_roundtrip(self.display)
        self.lib.wl_display_disconnect(self.display)

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()
        return False
