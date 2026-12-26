"""A Wayland client whose every frame a test decides: apps, Home, shades, a
keyboard, dialogs, in plain colours that can be found again in a film.

Nothing is drawn by itself; `draw()` attaches one picture and commits. Sizes
are logical, the buffers are at the screen's scale of 3.
"""
import importlib
import mmap
import os
import subprocess
import sys

import numpy as np
from pywayland.client import Display
from pywayland.protocol.wayland import WlCompositor, WlSeat, WlShm

HERE = os.path.dirname(os.path.abspath(__file__))
SCALE = 3


def protocols(folder):
    """The protocols beside the core one, made for pywayland once."""
    root = os.path.join(HERE, "..", "..", "..", "protocols", "kite-motion-v1.xml")
    xdg = "/usr/share/wayland-protocols/stable/xdg-shell/xdg-shell.xml"
    layer = os.path.join(HERE, "protocols", "wlr-layer-shell-unstable-v1.xml")
    method = os.path.join(HERE, "protocols", "input-method-unstable-v2.xml")
    lock = "/usr/share/wayland-protocols/staging/ext-session-lock/ext-session-lock-v1.xml"
    text = "/usr/share/wayland-protocols/unstable/text-input/text-input-unstable-v3.xml"
    idle = "/usr/share/wayland-protocols/unstable/idle-inhibit/idle-inhibit-unstable-v1.xml"
    out = os.path.join(folder, "proto")
    os.makedirs(out, exist_ok=True)
    subprocess.run([sys.executable, "-m", "pywayland.scanner", "-i", "/usr/share/wayland/wayland.xml", xdg, layer, method, lock,
                    text, idle, os.path.normpath(root), "-o", out], check=True, stderr=subprocess.DEVNULL)
    open(os.path.join(out, "__init__.py"), "a").close()
    sys.path.insert(0, folder)
    return (importlib.import_module("proto.xdg_shell"), importlib.import_module("proto.wlr_layer_shell_unstable_v1"),
            importlib.import_module("proto.kite_motion_v1"), importlib.import_module("proto.wayland"),
            importlib.import_module("proto.input_method_unstable_v2"),
            importlib.import_module("proto.text_input_unstable_v3"),
            importlib.import_module("proto.ext_session_lock_v1"),
            importlib.import_module("proto.idle_inhibit_unstable_v1"))


ROLES = {"app": 0, "sheet": 1, "shade_left": 2, "shade_right": 3, "start": 4, "home": 5, "keyboard": 6, "card": 7,
         "lock": 8, "task_view": 9}
PAGES = {"push": 0, "pop": 1, "replace": 2, "cut": 3, "reset": 4}
BACKS = {"leave": 0, "page": 1, "quiet": 2}
LAYERS = {"background": 0, "bottom": 1, "top": 2, "overlay": 3}


class Client:
    def __init__(self, folder):
        self.xdg, self.layer, self.motion, self.wl, self.im, self.ti, self.sl, self.idle = protocols(folder)
        self.names, self.shown = {}, []         # interface -> number and version; each one that is there
        self.display = Display()
        self.display.connect()
        self.registry = self.display.get_registry()
        self.registry.dispatcher["global"] = self._global
        self.display.roundtrip()
        self.compositor = self._bind(self.wl.WlCompositor, 4)
        self.shm = self._bind(self.wl.WlShm, 1)
        self.seat = self._bind(self.wl.WlSeat, 5)
        self.wm = self._bind(self.xdg.XdgWmBase, 1)
        self.wm.dispatcher["ping"] = lambda wm, serial: wm.pong(serial)
        # (what a program in a sandbox is not shown is None)
        self.shell = self._bind(self.layer.ZwlrLayerShellV1, 3) if self.layer.ZwlrLayerShellV1.name in self.names else None
        self.manager = self._bind(self.motion.KiteMotionManagerV1, 2)
        self.subs = self._bind(self.wl.WlSubcompositor, 1)
        self.inhibitors = self._bind(self.idle.ZwpIdleInhibitManagerV1, 1)
        self.data = self._bind(self.wl.WlDataDeviceManager, 3)
        self.touches = []   # (what, surface name, x, y)
        self.keys = []
        self.surfaces = {}
        self.display.roundtrip()
        self.touch = self.seat.get_touch()
        self.touch.dispatcher["down"] = self._down
        self.touch.dispatcher["up"] = lambda t, serial, time, i: self.touches.append(("up", None, i, 0))
        self.touch.dispatcher["motion"] = lambda t, time, i, x, y: self.touches.append(("motion", None, x, y))
        self.touch.dispatcher["cancel"] = lambda t: self.touches.append(("cancel", None, 0, 0))
        self.keyboard = self.seat.get_keyboard()
        self.keyboard.dispatcher["key"] = lambda k, serial, time, key, state: self.keys.append((key, int(state)))
        self.keyboard.dispatcher["enter"] = self._enter
        self.keyboard.dispatcher["leave"] = self._leave
        self.focus, self.serial = None, 0
        self.device = self.data.get_data_device(self.seat)
        self.offers, self.asked = [], []        # what others have copied; who wanted ours
        self.device.dispatcher["data_offer"] = lambda d, offer: self.offers.append(offer)
        # The keyboard's half of text input: with nobody there Wayfire tells no
        # field that it has the focus.
        # (The phone's own list of plug-ins has the older protocol instead, for KiteOS's keyboard.)
        if self.im.ZwpInputMethodManagerV2.name in self.names:
            self.method = self._bind(self.im.ZwpInputMethodManagerV2, 1).get_input_method(self.seat)
        if self.ti.ZwpTextInputManagerV3.name in self.names:
            self.field = self._bind(self.ti.ZwpTextInputManagerV3, 1).get_text_input(self.seat)
        self.display.roundtrip()

    def lock(self, picture):
        """The lock screen of another program: PICTURE until unlock()."""
        self.locking = self._bind(self.sl.ExtSessionLockManagerV1, 1).lock()
        screen = self._bind(self.wl.WlOutput, 1)
        self.lock_surface = self.compositor.create_surface()
        self.lock_surface.set_buffer_scale(SCALE)
        role = self.locking.get_lock_surface(self.lock_surface, screen)
        role.dispatcher["configure"] = lambda r, serial, w, h: r.ack_configure(serial)
        self.sync()
        self.sync()
        self.lock_picture = self.buffer(picture)
        self.lock_surface.attach(self.lock_picture, 0, 0)
        self.lock_surface.damage_buffer(0, 0, picture.shape[1], picture.shape[0])
        self.lock_surface.commit()
        self.lock_role = role
        self.sync()

    def unlock(self):
        self.locking.unlock_and_destroy()
        self.lock_role.destroy()
        self.lock_surface.destroy()
        self.sync()

    def cursor_at(self, x, y, w, h):
        """A text field of the window with the focus has its cursor here."""
        self.field.enable()
        self.field.set_cursor_rectangle(x, y, w, h)
        self.field.commit()
        self.sync()

    def no_cursor(self):
        self.field.disable()
        self.field.commit()
        self.sync()

    def _global(self, registry, name, interface, version):
        self.shown.append(interface)
        self.names[interface] = (name, version)

    def _bind(self, cls, version):
        name, there = self.names[cls.name]
        return self.registry.bind(name, cls, min(version, there))

    def _name(self, surface):
        for n, s in self.surfaces.items():
            if s.surface == surface:
                return n
        return None

    def _down(self, touch, serial, time, surface, i, x, y):
        self.touches.append(("down", self._name(surface), round(x), round(y)))

    def _enter(self, keyboard, serial, surface, keys):
        self.focus, self.serial = self._name(surface), serial

    def _leave(self, keyboard, serial, surface):
        self.focus = None

    def sync(self):
        if self.display.roundtrip() < 0:
            raise EOFError("the compositor has ended the connection")

    def copy(self, text="words"):
        """To the clipboard (only who has the keyboard may)."""
        source = self.data.create_data_source()
        source.offer("text/plain")

        def send(_source, mime, fd):
            self.asked.append(mime)
            os.write(fd, text.encode())
            os.close(fd)
        source.dispatcher["send"] = send
        source.dispatcher["cancelled"] = lambda src: src.destroy()
        self.device.set_selection(source, self.serial)
        return source

    def paste(self):
        """What the last offer holds."""
        read, write = os.pipe()
        self.offers[-1].receive("text/plain", write)
        os.close(write)
        self.sync()
        self.sync()
        os.set_blocking(read, False)
        try:
            return os.read(read, 100).decode()
        except BlockingIOError:
            return None
        finally:
            os.close(read)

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
    """What an app window, a dialog and a shell surface have in common."""

    def __init__(self, client, name, role=None):
        self.client, self.name = client, name
        self.surface = client.compositor.create_surface()
        self.surface.set_buffer_scale(SCALE)
        self.log = []
        self.motion = None
        self.size = (0, 0)
        self.configured = False
        self.pages_done, self.backs = [], []
        self.where = None
        self.insets = None
        self.last, self.drawn = None, (0, 0)
        client.surfaces[name] = self
        if role:
            self.motion = client.manager.get_surface(self.surface)
            d = self.motion.dispatcher
            d["page_done"] = lambda m, serial: self.pages_done.append(serial)
            d["back"] = lambda m, serial: self.backs.append(serial)
            d["dismissed"] = lambda m, why: self.log.append(("dismissed", int(why)))
            d["visibility"] = self._visibility
            d["insets"] = self._insets
            self.motion.set_role(ROLES[role])

    def _visibility(self, m, state):
        self.where = ("parked", "arriving", "shown", "leaving")[int(state)]
        self.log.append(("visibility", self.where))

    def _insets(self, m, *sides):
        self.insets = sides

    def draw(self, picture, opaque=True):
        h, w = picture.shape[0] // SCALE, picture.shape[1] // SCALE
        if opaque:
            region = self.client.compositor.create_region()
            region.add(0, 0, w, h)
            self.surface.set_opaque_region(region)
            region.destroy()
        else:
            self.surface.set_opaque_region(None)
        before, self.last, self.drawn = self.last, self.client.buffer(picture), (w, h)
        self.surface.attach(self.last, 0, 0)
        self.surface.damage_buffer(0, 0, w * SCALE, h * SCALE)
        self.surface.commit()
        self.client.sync()
        if before:                  # the compositor has its own copy; kept, ten million bytes a picture stay mapped there
            before.destroy()


class Part:
    """A subsurface of the Surface OVER at X, Y: strips of a page, a video."""

    def __init__(self, over, x, y, picture, below=True):
        c, h, w = over.client, picture.shape[0], picture.shape[1]
        self.client, self.over = c, over
        self.surface = c.compositor.create_surface()
        self.surface.set_buffer_scale(SCALE)
        self.sub = c.subs.get_subsurface(self.surface, over.surface)
        if below:
            self.sub.place_below(over.surface)
        empty = c.compositor.create_region()
        self.surface.set_input_region(empty)
        empty.destroy()
        self.surface.attach(c.buffer(picture), 0, 0)
        self.surface.damage_buffer(0, 0, w, h)
        self.move(x, y)
        self.surface.commit()

    def move(self, x, y):
        self.sub.set_position(int(x), int(y))

    def gone(self):
        self.sub.destroy()
        self.surface.destroy()


class Window(Surface):
    def __init__(self, client, name, app_id=None, role="app", parent=None, least=None):
        super().__init__(client, name, role)
        self.xs = client.wm.get_xdg_surface(self.surface)
        self.top = self.xs.get_toplevel()
        self.wanted = []    # every size asked for
        self.closed = False
        self.xs.dispatcher["configure"] = self._configure
        self.top.dispatcher["configure"] = self._size
        self.top.dispatcher["close"] = self._close
        self.top.set_title(name)
        self.top.set_app_id(app_id or name)
        if parent:
            self.top.set_parent(parent.top)
        if least:
            self.top.set_min_size(*least)
        self.surface.commit()
        client.sync()
        client.sync()

    def _size(self, top, w, h, states):
        self.size = (w, h)
        self.wanted.append((w, h))

    def _configure(self, xs, serial):
        self.xs.ack_configure(serial)
        self.configured = True
        if self.last and self.size in ((0, 0), (self.drawn[0], 0), self.drawn):
            self.surface.commit()       # nothing new to draw: only the answer, as every toolkit does

    def _close(self, top):
        self.closed = True

    def menu(self, x, y, picture):
        """A pop-up of this window, without a grab."""
        h, w = picture.shape[0] // SCALE, picture.shape[1] // SCALE
        place = self.client.wm.create_positioner()
        place.set_size(w, h)
        place.set_anchor_rect(x, y, 1, 1)
        place.set_anchor(5)     # top left
        place.set_gravity(8)    # to the bottom right
        m = Surface(self.client, self.name + ".menu")
        m.xs = self.client.wm.get_xdg_surface(m.surface)
        m.popup = m.xs.get_popup(self.xs, place)
        m.xs.dispatcher["configure"] = lambda xs, serial: xs.ack_configure(serial)
        m.done = False

        def done(popup):
            m.done = True
        m.popup.dispatcher["popup_done"] = done
        m.surface.commit()
        self.client.sync()
        m.draw(picture)

        def gone():
            m.popup.destroy()
            m.xs.destroy()
            m.surface.destroy()
            del self.client.surfaces[m.name]
            self.client.sync()
        m.gone = gone
        return m

    def gone(self):
        """The client closes its window."""
        if self.last:
            self.last.destroy()
        self.top.destroy()
        self.xs.destroy()
        if self.motion:
            self.motion.destroy()
        self.surface.destroy()
        del self.client.surfaces[self.name]
        self.client.sync()


class Layer(Surface):
    def __init__(self, client, name, layer, role=None, size=(0, 0), anchor=15, zone=-1, namespace=None, keys=0):
        super().__init__(client, name, role)
        self.ls = client.shell.get_layer_surface(self.surface, None, LAYERS[layer], namespace or name)
        self.ls.dispatcher["configure"] = self._configure
        self.ls.set_size(*size)
        self.ls.set_anchor(anchor)
        self.ls.set_exclusive_zone(zone)
        self.ls.set_keyboard_interactivity(keys)
        self.surface.commit()
        client.sync()

    def _configure(self, ls, serial, w, h):
        self.size = (w, h)
        ls.ack_configure(serial)
        self.configured = True

    def gone(self):
        self.ls.destroy()
        if self.motion:
            self.motion.destroy()
        self.surface.destroy()
        del self.client.surfaces[self.name]
        self.client.sync()


# ------------------------------------------------------------- pictures --

def text(p, x, y, size=16, lines=("The quick brown fox jumps over the lazy dog",), rgb=(20, 20, 20)):
    """Words, to see how they look while they move."""
    from PIL import Image, ImageDraw, ImageFont
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", size * SCALE) \
        if os.path.exists("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf") else ImageFont.load_default(size * SCALE)
    i = Image.fromarray(p[..., [2, 1, 0]])
    d = ImageDraw.Draw(i)
    for n, one in enumerate(lines):
        d.text((x * SCALE, (y + n * size * 1.4) * SCALE), one, font=font, fill=rgb)
    p[..., [2, 1, 0]] = np.asarray(i)
    return p


def plain(w, h, rgb, alpha=255):
    p = np.empty((h * SCALE, w * SCALE, 4), np.uint8)
    p[:] = (rgb[2], rgb[1], rgb[0], alpha)
    return p


def box(p, x, y, w, h, rgb):
    p[int(y * SCALE):int((y + h) * SCALE), int(x * SCALE):int((x + w) * SCALE)] = (rgb[2], rgb[1], rgb[0], 255)
    return p


def app(w, h, rgb, step=40):
    """An app: one colour, a darker title, lines to see it move by."""
    p = plain(w, h, rgb)
    dark = tuple(c // 2 for c in rgb)
    box(p, 0, 0, w, 60, dark)
    for y in range(80, h, step):
        box(p, 24, y, w - 48, 2, dark)
    return p


def home(w, h, icons):
    """Home: a wallpaper that is nowhere the same, and its icons."""
    y, x = np.mgrid[0:h * SCALE, 0:w * SCALE]
    p = np.empty((h * SCALE, w * SCALE, 4), np.uint8)
    p[..., 0] = 200 + (x // 24 + y // 24) % 2 * 8
    p[..., 1] = 120 + y * 80 // (h * SCALE)
    p[..., 2] = 60 + x * 60 // (w * SCALE)
    p[..., 3] = 255
    for (ix, iy, iw, ih), rgb in icons:
        box(p, ix, iy, iw, ih, rgb)
    return p
