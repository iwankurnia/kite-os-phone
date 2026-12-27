"""A Wayland client whose every frame a test decides: windows, a wallpaper, a
taskbar, a lock screen, in plain colours that can be found again in a film.
From the phone project (kite-os-phone).

Nothing is drawn by itself; `draw()` attaches one picture and commits. Sizes
are logical, the pictures are in the screen's own pixels.
"""
import importlib
import mmap
import os
import subprocess
import sys

import numpy as np
from pywayland.client import Display

from film import S

HERE = os.path.dirname(os.path.abspath(__file__))


def protocols(folder):
    """The protocols beside the core one, made for pywayland once."""
    std = "/usr/share/wayland-protocols/"
    files = ["/usr/share/wayland/wayland.xml", std + "stable/xdg-shell/xdg-shell.xml", std + "stable/viewporter/viewporter.xml",
             std + "staging/ext-session-lock/ext-session-lock-v1.xml", std + "unstable/text-input/text-input-unstable-v3.xml",
             std + "unstable/idle-inhibit/idle-inhibit-unstable-v1.xml", std + "staging/xdg-activation/xdg-activation-v1.xml",
             std + "unstable/xdg-decoration/xdg-decoration-unstable-v1.xml", os.path.join(HERE, "protocols", "wlr-layer-shell-unstable-v1.xml")]
    out = os.path.join(folder, "proto")
    if not os.path.exists(os.path.join(out, "__init__.py")):
        os.makedirs(out, exist_ok=True)
        subprocess.run([sys.executable, "-m", "pywayland.scanner", "-i", *files, "-o", out], check=True, stderr=subprocess.DEVNULL)
        open(os.path.join(out, "__init__.py"), "a").close()
    sys.path.insert(0, folder)
    return [importlib.import_module("proto." + n) for n in
            ("wayland", "xdg_shell", "viewporter", "ext_session_lock_v1", "text_input_unstable_v3", "idle_inhibit_unstable_v1",
             "xdg_activation_v1", "xdg_decoration_unstable_v1", "wlr_layer_shell_unstable_v1")]


LAYERS = {"background": 0, "bottom": 1, "top": 2, "overlay": 3}


class Client:
    def __init__(self, folder):
        self.wl, self.xdg, self.vp, self.sl, self.ti, self.idle, self.act, self.deco, self.layer = protocols(folder)
        self.names, self.outputs = {}, []
        self.display = Display()
        self.display.connect()
        self.registry = self.display.get_registry()
        self.registry.dispatcher["global"] = self._global
        self.display.roundtrip()
        self.compositor = self.bind(self.wl.WlCompositor, 4)
        self.shm = self.bind(self.wl.WlShm, 1)
        self.seat = self.bind(self.wl.WlSeat, 5)
        self.viewports = self.bind(self.vp.WpViewporter, 1)
        self.wm = self.bind(self.xdg.XdgWmBase, 3)
        self.wm.dispatcher["ping"] = lambda wm, serial: wm.pong(serial)
        # (what a program in a sandbox is not shown is None)
        self.shell = self.bind(self.layer.ZwlrLayerShellV1, 3)
        self.subs = self.bind(self.wl.WlSubcompositor, 1)
        self.inhibitors = self.bind(self.idle.ZwpIdleInhibitManagerV1, 1)
        self.activation = self.bind(self.act.XdgActivationV1, 1)
        self.decorations = self.bind(self.deco.ZxdgDecorationManagerV1, 1)
        self.keys, self.presses, self.surfaces = [], [], {}
        self.focus = None
        self.display.roundtrip()
        self.keyboard = self.seat.get_keyboard()
        self.keyboard.dispatcher["key"] = lambda k, serial, time, key, state: self.keys.append((key, int(state)))
        self.keyboard.dispatcher["enter"] = lambda k, serial, surface, keys: setattr(self, "focus", self._name(surface))
        self.keyboard.dispatcher["leave"] = lambda k, serial, surface: setattr(self, "focus", None)
        self.pointer = self.seat.get_pointer()
        self.pointer.dispatcher["button"] = lambda p, serial, time, button, state: self.presses.append((button, int(state)))
        texts = self.bind(self.ti.ZwpTextInputManagerV3, 1)
        self.new_field = lambda: texts.get_text_input(self.seat)
        self.field = self.new_field() if texts else None
        self.display.roundtrip()

    def _global(self, registry, name, interface, version):
        self.names[interface] = (name, version)
        if interface == "wl_output":
            self.outputs.append(name)

    def bind(self, cls, version):
        if cls.name not in self.names:
            return None
        name, there = self.names[cls.name]
        return self.registry.bind(name, cls, min(version, there))

    def all_outputs(self):
        """Every screen there has been."""
        return [self.registry.bind(name, self.wl.WlOutput, 1) for name in self.outputs]

    def token(self, surface):
        """What a program shows to be let to the front."""
        got = []
        t = self.activation.get_activation_token()
        t.dispatcher["done"] = lambda _t, word: got.append(word)
        t.set_surface(surface)
        t.commit()
        self.sync()
        t.destroy()
        return got[0]

    def _name(self, surface):
        return next((n for n, s in self.surfaces.items() if s.surface == surface), None)

    def sync(self):
        if self.display.roundtrip() < 0:
            raise EOFError("the compositor has ended the connection")

    # -- the lock screen: a program that draws one picture
    def lock(self):
        self.locking = self.bind(self.sl.ExtSessionLockManagerV1, 1).lock()
        self.locked = False
        self.locking.dispatcher["locked"] = lambda _l: setattr(self, "locked", True)
        self.page_again()

    def page_again(self):
        """A page for the screen there is now."""
        self.surfaces.pop("lock", None)
        self.lock_page = Surface(self, "lock")
        self.lock_role = self.locking.get_lock_surface(self.lock_page.surface, self.bind(self.wl.WlOutput, 1))

        def configure(role, serial, w, h):
            role.ack_configure(serial)
            self.lock_size = (w, h)
        self.lock_role.dispatcher["configure"] = configure
        self.sync()
        self.sync()

    def unlock(self):
        self.locking.unlock_and_destroy()
        self.lock_role.destroy()
        self.lock_page.gone()

    # -- a text field
    def enter_field(self, purpose, hint=0):
        """The program puts the cursor into a field and says what it is for, in one go."""
        self.field.enable()
        self.field.set_content_type(hint, purpose)
        self.field.set_cursor_rectangle(10, 10, 2, 20)
        self.field.commit()
        self.sync()

    def leave_field(self):
        self.field.disable()
        self.field.commit()
        self.sync()

    def buffer(self, picture):
        """PICTURE: height x width x 4 (BGRA, premultiplied)."""
        h, w = picture.shape[:2]
        fd = os.memfd_create("puppet")
        os.ftruncate(fd, h * w * 4)
        with mmap.mmap(fd, h * w * 4) as m:
            m.write(picture.tobytes())
        pool = self.shm.create_pool(fd, h * w * 4)
        b = pool.create_buffer(0, w, h, w * 4, self.wl.WlShm.format.argb8888.value)
        pool.destroy()
        os.close(fd)
        return b


class Surface:
    """What a window, a shell surface and the lock screen have in common."""

    def __init__(self, client, name):
        self.client, self.name = client, name
        self.surface = client.compositor.create_surface()
        self.view = client.viewports.get_viewport(self.surface)
        self.size = (0, 0)
        self.last, self.drawn = None, (0, 0)
        client.surfaces[name] = self

    def draw(self, picture, opaque=True):
        h, w = round(picture.shape[0] / S), round(picture.shape[1] / S)
        region = self.client.compositor.create_region()
        if opaque:
            region.add(0, 0, w, h)
        self.surface.set_opaque_region(region)
        region.destroy()
        before, self.last, self.drawn = self.last, self.client.buffer(picture), (w, h)
        self.view.set_destination(w, h)
        self.surface.attach(self.last, 0, 0)
        self.surface.damage_buffer(0, 0, picture.shape[1], picture.shape[0])
        self.surface.commit()
        self.client.sync()
        if before:                  # the compositor has its own copy
            before.destroy()

    def gone(self, sync=True):
        if self.last:
            self.last.destroy()
        self.view.destroy()
        self.surface.destroy()
        if self.client.surfaces.get(self.name) is self:
            del self.client.surfaces[self.name]
        if sync:
            self.client.sync()


class Part:
    """A subsurface of the Surface OVER at X, Y, as a browser's video."""

    def __init__(self, over, x, y, picture):
        c = self.client = over.client
        self.surface = c.compositor.create_surface()
        self.view = c.viewports.get_viewport(self.surface)
        self.sub = c.subs.get_subsurface(self.surface, over.surface)
        self.sub.set_position(x, y)
        self.sub.set_desync()
        self.view.set_destination(round(picture.shape[1] / S), round(picture.shape[0] / S))
        self.surface.attach(c.buffer(picture), 0, 0)
        self.surface.damage_buffer(0, 0, picture.shape[1], picture.shape[0])
        self.surface.commit()
        c.sync()

    def gone(self):
        self.sub.destroy()
        self.view.destroy()
        self.surface.destroy()
        self.client.sync()


class Window(Surface):
    def __init__(self, client, name, rgb=(90, 90, 90), app_id=None, size=(480, 320), picture=None, parent=None):
        super().__init__(client, name)
        self.rgb, self.free, self.picture = rgb, size, picture or app
        self.xs = client.wm.get_xdg_surface(self.surface)
        self.top = self.xs.get_toplevel()
        self.asked, self.closed = [], False
        self.xs.dispatcher["configure"] = self._configure
        self.top.dispatcher["configure"] = lambda top, w, h, states: self.asked.append((w, h))
        self.top.dispatcher["close"] = lambda top: setattr(self, "closed", True)
        self.top.set_title(name)
        self.top.set_app_id(app_id or name)
        if parent:
            self.top.set_parent(parent.top)
        self.serial = None
        self.surface.commit()
        client.sync()
        client.sync()
        self.answer()

    def _configure(self, xs, serial):
        self.serial = serial

    def answer(self):
        """Draws the size it was last asked for."""
        self.client.sync()
        if self.serial is None:
            return
        w, h = self.asked[-1]
        w, h = w or self.free[0], h or self.free[1]
        self.xs.ack_configure(self.serial)
        self.serial = None
        if (w, h) == self.drawn:
            self.surface.commit()
            self.client.sync()
        else:
            self.draw(self.picture(w, h, self.rgb))

    def gone(self, sync=True):
        self.top.destroy()
        self.xs.destroy()
        super().gone(sync)


class Popup(Surface):
    """A menu over the window (or the menu) OVER, at the box AT; GRAB: as menus are, it takes the keyboard."""

    def __init__(self, over, at, rgb=(70, 90, 70), grab=False):
        c = over.client
        super().__init__(c, "menu of " + over.name)
        x, y, w, h = at
        place = c.wm.create_positioner()
        place.set_size(w, h)
        place.set_anchor_rect(x, y, 1, 1)
        self.xs = c.wm.get_xdg_surface(self.surface)
        self.pop = self.xs.get_popup(over.xs, place)
        place.destroy()
        self.closed, asked = False, []
        self.xs.dispatcher["configure"] = lambda _xs, serial: asked.append(serial)
        self.pop.dispatcher["popup_done"] = lambda _p: setattr(self, "closed", True)
        if grab:
            self.pop.grab(c.seat, 1)
        self.surface.commit()
        c.sync()
        c.sync()
        if asked:
            self.xs.ack_configure(asked[-1])
            self.draw(plain(w, h, rgb))

    def gone(self, sync=True):
        self.pop.destroy()
        self.xs.destroy()
        super().gone(sync)


class Layer(Surface):
    def __init__(self, client, name, layer, size=(0, 0), anchor=15, zone=-1, keyboard=0, margin=None):
        super().__init__(client, name)
        self.ls = client.shell.get_layer_surface(self.surface, None, LAYERS[layer], name)
        self.ls.dispatcher["configure"] = self._configure
        self.ls.set_size(*size)
        self.ls.set_anchor(anchor)
        self.ls.set_exclusive_zone(zone)
        if margin:
            self.ls.set_margin(*margin)
        if keyboard:
            self.ls.set_keyboard_interactivity(keyboard)
        self.surface.commit()
        client.sync()

    def _configure(self, ls, serial, w, h):
        self.size = (w, h)
        ls.ack_configure(serial)

    def gone(self):
        self.ls.destroy()
        super().gone()


# ------------------------------------------------------------- pictures --

def plain(w, h, rgb, alpha=255):
    p = np.empty((round(h * S), round(w * S), 4), np.uint8)
    p[:] = (rgb[2], rgb[1], rgb[0], alpha)
    return p


def box(p, x, y, w, h, rgb):
    p[round(y * S):round((y + h) * S), round(x * S):round((x + w) * S)] = (rgb[2], rgb[1], rgb[0], 255)
    return p


def app(w, h, rgb):
    """A window: one colour with a dark bar at the top, and single pixels to see how sharp it is."""
    p = plain(w, h, rgb)
    dark = tuple(c // 2 for c in rgb)
    box(p, 0, 0, w, 40, dark)
    p[round(60 * S):round(100 * S):2, round(20 * S):round(60 * S)] = (255, 255, 255, 255)
    return p


def wallpaper(w, h):
    """Nowhere the same."""
    y, x = np.mgrid[0:round(h * S), 0:round(w * S)]
    p = np.empty(y.shape + (4,), np.uint8)
    p[..., 0] = 120 + (x // 24 + y // 24) % 2 * 8
    p[..., 1] = 90 + y * 60 // y.shape[0]
    p[..., 2] = 60 + x * 60 // y.shape[1]
    p[..., 3] = 255
    return p
