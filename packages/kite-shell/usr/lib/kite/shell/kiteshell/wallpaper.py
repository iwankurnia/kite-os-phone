"""The wallpaper: one background surface per monitor.

The picture is the "wallpaper" of ~/.config/kite/desktop.json (Settings
writes that file), scaled to cover the monitor and cut to its middle.
Monitors that come and go get or lose their surface. A Gio file monitor on
desktop.json brings a new picture in at once; after such a change
/usr/lib/kite/desktop/kite-accent is run so the accent colour follows the
picture.

Each monitor's surface holds a Gtk.Overlay: the picture is its child, and
the desktop icons (kiteshell.desktop) put their layer over it on the first
monitor. `hooks` are called as HOOK(monitor, overlay, window, added) when a
monitor's surface comes or goes. A press on the bare wallpaper (any
monitor) closes the shell's pop-ups and Start.

Per screen and slideshow (`[kite-shell]` in shell.ini, kiteshell/shellconf.py):

    wallpaper_<OUTPUT>    a picture for that screen alone (wallpaper_HDMI-A-1);
                          the others keep desktop.json's
    wallpaper_fit         how a picture fills a screen of another shape: fill
                          (the default: covers it, the rest cut evenly), fit
                          (whole, bands of the accent darkened round it),
                          stretch, centre (its own size), tile
    wallpaper_fit_<OUTPUT>  the same for one screen
    slideshow_folder      a folder of pictures shown in turn (name order) on
    slideshow_minutes     every screen without a picture of its own, every N
                          minutes; 0 or missing: no slideshow

The slideshow is one GLib timeout at that interval. It does not run in
Battery saver (/run/kite/power says "saving"; watched only while a slideshow
is set) and it waits while the screen is off or locked: when the time comes
the next picture is put up from the wallpaper's next frame, and the
compositor sends no frames to a screen that is off, so the timer is set
again only once the screen shows; nothing is decoded for a screen nobody
sees. The accent colour stays the one of desktop.json's picture (a theme
written every few minutes would restyle every app each time).

The lock screen's frosted picture (kitelock/wallpaper.py) is made here
ahead of time, so that locking only reads a file: after desktop.json's
picture changes, after a monitor of a new size comes, and a minute
after the shell starts, `kite-lock --prepare WxH ...` runs at the lowest
priority (nice 19) for the sizes not kept yet; it ends when it is done (a
fraction of a second per size). Nothing runs when the pictures are there.

Costs nothing while idle: the picture is decoded once per monitor size, kept
as one surface, and drawn only when the compositor asks for the background.
One inotify watch on ~/.config/kite, and the shell's one on shell.ini. With
a slideshow: one wake every N minutes (none in Battery saver) and one
picture decoded per screen at each change.
"""
import json
import os

DEFAULT = "/usr/share/backgrounds/kite/bloom.jpg"
NAMESPACE = "kite-wallpaper"
ACCENT = "/usr/lib/kite/desktop/kite-accent"
POWER_STATE = os.environ.get("KITE_POWER_STATE", "/run/kite/power")
PICTURES = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff")
SCREEN_KEY = "wallpaper_"
FIT_KEY = "wallpaper_fit"
FITS = ("fill", "fit", "stretch", "centre", "tile")
LOCK_NAME = "org.kiteos.Lock"
LOCK_PREPARE = os.environ.get("KITE_LOCK_PREPARE", "/usr/lib/kite/shell/kite-lock")
PREPARE_FIRST = 60              # seconds after the shell starts (the session is busy before)
PREPARE_SETTLE = 3              # seconds after a change (several changes, one run)


def config_path():
    home = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(home, "kite", "desktop.json")


def wallpaper_path(config=None, default=DEFAULT):
    """The picture desktop.json names, or the default one."""
    try:
        with open(config or config_path(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    value = data.get("wallpaper") if isinstance(data, dict) else None
    if isinstance(value, str) and value.strip():
        return os.path.expanduser(value.strip())
    return default


def screen_keys(choices):
    """The per-screen picture keys of CHOICES (not the fit keys)."""
    return [k for k in (choices or {}) if k.startswith(SCREEN_KEY) and not k.startswith(FIT_KEY)]


def fit_mode(choices, output=None):
    """How the picture fills screen OUTPUT: wallpaper_fit_<OUTPUT>, else
    wallpaper_fit, else "fill". "center" is taken as "centre"."""
    for key in ((FIT_KEY + "_" + output) if output else None, FIT_KEY):
        value = str((choices or {}).get(key) or "").strip().lower() if key else ""
        if value == "center":
            value = "centre"
        if value in FITS:
            return value
    return "fill"


def placement(mode, image_width, image_height, width, height):
    """Where the picture goes on a WIDTH x HEIGHT screen for MODE (not
    tile): (scaled width, scaled height, x, y) with x and y the picture's
    top left corner on the screen (negative where it is cut)."""
    if image_width <= 0 or image_height <= 0 or width <= 0 or height <= 0:
        return max(width, 0), max(height, 0), 0, 0
    if mode == "stretch":
        return width, height, 0, 0
    if mode == "centre":
        w, h = image_width, image_height
    else:
        ratio = (min if mode == "fit" else max)(width / image_width, height / image_height)
        w = max(1, int(round(image_width * ratio)))
        h = max(1, int(round(image_height * ratio)))
        if mode != "fit":
            w, h = max(width, w), max(height, h)
    return w, h, (width - w) // 2, (height - h) // 2


def screen_picture(choices, output, fallback):
    """The picture for screen OUTPUT: CHOICES' wallpaper_<OUTPUT> when it
    names a file that is there, else FALLBACK."""
    if output and output != "fit" and not output.startswith("fit_"):
        value = (choices or {}).get(SCREEN_KEY + output)
        if value:
            value = os.path.expanduser(value.strip())
            if os.path.isfile(value):
                return value
    return fallback


def slideshow_pictures(folder):
    """The pictures in FOLDER, in name order (case aside); [] if none."""
    try:
        names = os.listdir(os.path.expanduser(folder))
    except (OSError, TypeError):
        return []
    found = [n for n in names if n.lower().endswith(PICTURES) and not n.startswith(".")]
    return [os.path.join(os.path.expanduser(folder), n) for n in sorted(found, key=lambda n: n.casefold())]


def next_picture(pictures, current):
    """The one after CURRENT in PICTURES (round to the first), or the first."""
    if not pictures:
        return None
    try:
        return pictures[(pictures.index(current) + 1) % len(pictures)]
    except ValueError:
        return pictures[0]


def slideshow_settings(choices):
    """(folder, minutes) from shell.ini's choices; minutes 0: no slideshow."""
    folder = (choices or {}).get("slideshow_folder") or ""
    try:
        minutes = int(float((choices or {}).get("slideshow_minutes") or 0))
    except ValueError:
        minutes = 0
    if not folder.strip() or minutes <= 0:
        return None, 0
    return folder.strip(), max(1, minutes)


def saving(path=None):
    try:
        with open(path or POWER_STATE, encoding="utf-8") as f:
            return f.read().strip() == "saving"
    except OSError:
        return False


def cover(image_width, image_height, width, height):
    """How to fill WIDTH x HEIGHT with the picture: (scaled width, scaled
    height, left cut, top cut). The picture keeps its shape, nothing of the
    monitor stays empty, and what does not fit is cut evenly on both sides."""
    if image_width <= 0 or image_height <= 0 or width <= 0 or height <= 0:
        return max(width, 0), max(height, 0), 0, 0
    scale = max(width / image_width, height / image_height)
    scaled_width = max(width, int(round(image_width * scale)))
    scaled_height = max(height, int(round(image_height * scale)))
    return scaled_width, scaled_height, (scaled_width - width) // 2, (scaled_height - height) // 2


def stamp(path):
    """Something that changes when the picture does."""
    try:
        info = os.stat(path)
        return (path, info.st_mtime_ns, info.st_size)
    except OSError:
        return (path, 0, 0)


class Wallpaper:
    def __init__(self, app):
        import gi
        gi.require_version("Gdk", "3.0")
        gi.require_version("Gtk", "3.0")
        gi.require_version("GtkLayerShell", "0.1")
        from gi.repository import Gdk, Gio
        self.app = app
        self.config = config_path()
        self.path = wallpaper_path(self.config)
        self.stamp = stamp(self.path)
        self.listeners = []                     # called when desktop.json changes
        self.hooks = []                         # HOOK(monitor, overlay, window, added)
        self.windows = {}                       # monitor -> window
        self.overlays = {}                      # monitor -> Gtk.Overlay
        self.cache = {}                         # (path, width, height, scale) -> surface
        self.choices = {}                       # shell.ini's [kite-shell]
        self.slide = None                       # the slideshow's picture now, or None
        self.slide_timer = 0
        self.slide_tick = None                  # (window, tick id) waiting for a frame
        self.slide_minutes = 0
        self.power_monitor = None
        self.prepare_timer = 0
        self.preparing = None                   # the kite-lock --prepare that runs
        self.display = Gdk.Display.get_default()
        from . import shellconf
        self.choices = shellconf.values()
        shellconf.watch(self.on_choices)
        self.display.connect("monitor-added", lambda _d, m: self.add(m))
        self.display.connect("monitor-removed", lambda _d, m: self.remove(m))
        for i in range(self.display.get_n_monitors()):
            self.add(self.display.get_monitor(i))
        try:
            os.makedirs(os.path.dirname(self.config), exist_ok=True)
        except OSError:
            pass
        self.monitor = Gio.File.new_for_path(self.config).monitor_file(Gio.FileMonitorFlags.NONE, None)
        self.monitor.set_rate_limit(200)
        self.monitor.connect("changed", self.on_config_changed)
        # At login kite-accent is run by the session's set-up (kite-shell-init),
        # so it is not run again here (A1-7).
        self.setup_slideshow()
        self.prepare_lock(PREPARE_FIRST)

    # ---- monitors ----
    def add(self, monitor):
        from gi.repository import Gtk, GtkLayerShell
        if monitor is None or monitor in self.windows:
            return
        win = Gtk.Window()
        win.set_decorated(False)
        win.get_style_context().add_class("kite-wallpaper")
        GtkLayerShell.init_for_window(win)
        GtkLayerShell.set_namespace(win, NAMESPACE)
        GtkLayerShell.set_layer(win, GtkLayerShell.Layer.BACKGROUND)
        GtkLayerShell.set_monitor(win, monitor)
        for edge in (GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT,
                     GtkLayerShell.Edge.TOP, GtkLayerShell.Edge.BOTTOM):
            GtkLayerShell.set_anchor(win, edge, True)
        GtkLayerShell.set_exclusive_zone(win, -1)       # under the bar as well
        GtkLayerShell.set_keyboard_mode(win, GtkLayerShell.KeyboardMode.NONE)
        from gi.repository import Gdk
        area = Gtk.DrawingArea()
        area.kite_monitor = monitor
        area.connect("draw", self.on_draw)
        area.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        area.connect("button-press-event", lambda *_a: close_popups(self.app) and False)
        overlay = Gtk.Overlay()
        overlay.add(area)
        win.add(overlay)
        win.connect("delete-event", lambda *_a: True)
        self.windows[monitor] = win
        self.overlays[monitor] = overlay
        win.show_all()
        self.run_hooks(monitor, True)
        if self.prepare_timer == 0 and self.preparing is None and hasattr(self, "monitor"):
            self.prepare_lock(PREPARE_SETTLE)       # a monitor that came later

    def remove(self, monitor):
        win = self.windows.pop(monitor, None)
        overlay = self.overlays.pop(monitor, None)
        if win is not None:
            self.run_hooks(monitor, False, overlay, win)
            win.destroy()
        self.trim_cache()

    def run_hooks(self, monitor, added, overlay=None, win=None):
        overlay = overlay or self.overlays.get(monitor)
        win = win or self.windows.get(monitor)
        for hook in list(self.hooks):
            try:
                hook(monitor, overlay, win, added)
            except Exception as e:
                print("kiteshell.wallpaper: %s" % e)

    @staticmethod
    def picture_area(win):
        overlay = win.get_child()
        return overlay.get_child() if overlay is not None else None

    def trim_cache(self):
        """Forget pictures in sizes no monitor has any more."""
        sizes = set()
        for monitor, win in self.windows.items():
            child = self.picture_area(win)
            if child is not None:
                path, mode = self.picture_for(monitor)
                size = (path, child.get_allocated_width(), child.get_allocated_height(), child.get_scale_factor())
                sizes.add(size if mode == "fill" else size + (mode,))
        for key in [k for k in self.cache if k not in sizes]:
            del self.cache[key]

    # ---- the picture ----
    def path_for(self, monitor):
        """The picture for MONITOR: its own (wallpaper_<OUTPUT>), else the
        slideshow's, else desktop.json's."""
        return self.picture_for(monitor)[0]

    def cache_key(self, monitor, width, height, scale):
        """The key the picture drawn on MONITOR at that size is kept under
        (the desktop icons read it to see how light the picture is)."""
        path, mode = self.picture_for(monitor)
        key = (path, width, height, scale)
        return key if mode == "fill" else key + (mode,)

    def picture_for(self, monitor):
        """(picture, fit) for MONITOR."""
        fallback = self.slide or self.path
        keys = [k for k in self.choices if k.startswith(SCREEN_KEY)]
        if not keys:
            return fallback, "fill"
        from . import screens
        try:
            name = screens.output_name(monitor)
        except Exception:
            name = None
        return screen_picture(self.choices, name, fallback), fit_mode(self.choices, name)

    def render(self, width, height, scale, window, picture=None, mode="fill", backdrop=(0.11, 0.16, 0.23)):
        from gi.repository import Gdk, GdkPixbuf, GLib
        W, H = width * scale, height * scale
        for path in (picture or self.path, self.path, DEFAULT):
            try:
                info = GdkPixbuf.Pixbuf.get_file_info(path)
                if info is None or info[0] is None:
                    continue
                _format, image_width, image_height = info
                if mode == "fill":
                    w, h, x, y = cover(image_width, image_height, W, H)
                    pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, w, h, False)
                    x = min(x, max(0, pixbuf.get_width() - W))
                    y = min(y, max(0, pixbuf.get_height() - H))
                    pixbuf = pixbuf.new_subpixbuf(x, y, min(W, pixbuf.get_width()), min(H, pixbuf.get_height()))
                    return Gdk.cairo_surface_create_from_pixbuf(pixbuf, scale, window)
                # The other fits: the picture on a backdrop of the accent, darkened.
                canvas = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, W, H)
                r, g, b = (max(0, min(255, int(c * 255))) for c in backdrop)
                canvas.fill((r << 24) | (g << 16) | (b << 8) | 0xFF)
                if mode == "tile":
                    tile = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, image_width * scale,
                                                                   image_height * scale, True)
                    tw, th = tile.get_width(), tile.get_height()
                    for ty in range(0, H, th):
                        for tx in range(0, W, tw):
                            tile.copy_area(0, 0, min(tw, W - tx), min(th, H - ty), canvas, tx, ty)
                else:
                    w, h, x, y = placement(mode, image_width * (scale if mode == "centre" else 1),
                                           image_height * (scale if mode == "centre" else 1), W, H)
                    pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, w, h, False)
                    sx, sy = max(0, -x), max(0, -y)
                    dx, dy = max(0, x), max(0, y)
                    cw, ch = min(w - sx, W - dx), min(h - sy, H - dy)
                    if cw > 0 and ch > 0:
                        pixbuf.composite(canvas, dx, dy, cw, ch, x, y, 1.0, 1.0,
                                         GdkPixbuf.InterpType.NEAREST, 255)
                return Gdk.cairo_surface_create_from_pixbuf(canvas, scale, window)
            except GLib.Error as e:
                print("kiteshell.wallpaper: %s: %s" % (path, e.message))
        return None

    def on_draw(self, area, cr):
        width, height = area.get_allocated_width(), area.get_allocated_height()
        path, mode = self.picture_for(getattr(area, "kite_monitor", None))
        key = (path, width, height, area.get_scale_factor()) if mode == "fill" else \
            (path, width, height, area.get_scale_factor(), mode)
        if key not in self.cache:
            found, colour = area.get_style_context().lookup_color("theme_selected_bg_color")
            backdrop = (colour.red * 0.45, colour.green * 0.45, colour.blue * 0.45) if found else \
                (0.11, 0.16, 0.23)
            self.cache[key] = self.render(width, height, key[3], area.get_window(), path, mode, backdrop)
            self.trim_cache()
        surface = self.cache.get(key)
        if surface is not None:
            cr.set_source_surface(surface, 0, 0)
        else:
            # No picture at all: the theme's accent, darkened.
            found, colour = area.get_style_context().lookup_color("theme_selected_bg_color")
            if found:
                cr.set_source_rgb(colour.red * 0.45, colour.green * 0.45, colour.blue * 0.45)
            else:
                cr.set_source_rgb(0.11, 0.16, 0.23)
        cr.paint()
        return True

    # ---- changes ----
    def on_config_changed(self, _monitor, _file, _other, _event):
        for listener in list(self.listeners):     # the panel reads taskbar_align
            try:
                listener()
            except Exception as e:
                print("kiteshell.wallpaper: %s" % e)
        path = wallpaper_path(self.config)
        new = stamp(path)
        if new == self.stamp:
            return
        self.path, self.stamp = path, new
        self.redraw()
        self.run_accent()
        self.prepare_lock(PREPARE_SETTLE)

    def redraw(self):
        self.cache.clear()
        for win in self.windows.values():
            win.queue_draw()

    def on_choices(self, keys):
        """shell.ini changed: a screen's own picture, the slideshow."""
        from . import shellconf
        self.choices = shellconf.values()
        if any(k.startswith(SCREEN_KEY) for k in keys):        # a screen's picture, a fit
            self.redraw()
        if keys & {"slideshow_folder", "slideshow_minutes"}:
            self.setup_slideshow()

    # ---- the slideshow ----
    def setup_slideshow(self):
        from gi.repository import Gio, GLib
        folder, minutes = slideshow_settings(self.choices)
        self.stop_slideshow()
        self.slide_minutes = minutes
        if not minutes:
            if self.slide is not None:
                self.slide = None
                self.redraw()
            return
        pictures = slideshow_pictures(folder)
        if self.slide not in pictures:
            self.slide = self.path if self.path in pictures else (pictures[0] if pictures else None)
            self.redraw()
        if os.path.exists(POWER_STATE):
            try:
                self.power_monitor = Gio.File.new_for_path(POWER_STATE).monitor_file(Gio.FileMonitorFlags.NONE, None)
                self.power_monitor.connect("changed", lambda *_a: self.arm_slideshow())
            except GLib.Error:
                self.power_monitor = None
        self.arm_slideshow()

    def stop_slideshow(self):
        from gi.repository import GLib
        if self.slide_timer:
            GLib.source_remove(self.slide_timer)
            self.slide_timer = 0
        if self.slide_tick is not None:
            win, tick = self.slide_tick
            try:
                win.remove_tick_callback(tick)
            except Exception:
                pass
            self.slide_tick = None
        if self.power_monitor is not None:
            self.power_monitor.cancel()
            self.power_monitor = None

    def arm_slideshow(self):
        """One timeout at the interval; none in Battery saver."""
        from gi.repository import GLib
        if self.slide_timer:
            GLib.source_remove(self.slide_timer)
            self.slide_timer = 0
        if not self.slide_minutes or saving() or self.slide_tick is not None:
            return
        self.slide_timer = GLib.timeout_add_seconds(self.slide_minutes * 60, self.on_slide_due)

    def on_slide_due(self):
        """Time for the next picture: put it up on the next frame (none
        comes while the screen is off), unless the screen is locked."""
        self.slide_timer = 0
        app = self.app
        conn = app.get_dbus_connection() if app is not None else None
        if conn is None:
            self.wait_for_frame()
            return False
        from gi.repository import Gio, GLib
        conn.call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "NameHasOwner",
                  GLib.Variant("(s)", (LOCK_NAME,)), GLib.VariantType.new("(b)"), Gio.DBusCallFlags.NONE,
                  1000, None, self.on_lock_answer)
        return False

    def on_lock_answer(self, conn, result):
        from gi.repository import GLib
        try:
            locked = conn.call_finish(result).unpack()[0]
        except GLib.Error:
            locked = False
        if locked:
            self.arm_slideshow()                 # not now: again after the interval
        else:
            self.wait_for_frame()

    def wait_for_frame(self):
        win = next((w for w in self.windows.values() if w.get_mapped()), None)
        if win is None:
            self.arm_slideshow()
            return
        self.slide_tick = (win, win.add_tick_callback(self.on_slide_frame))
        win.queue_draw()

    def on_slide_frame(self, _widget, _clock):
        self.slide_tick = None
        folder, minutes = slideshow_settings(self.choices)
        nxt = next_picture(slideshow_pictures(folder), self.slide) if minutes else None
        if nxt and nxt != self.slide:
            self.slide = nxt
            self.redraw()
        self.arm_slideshow()
        return False

    # ---- the lock screen's frosted picture ----
    def lock_sizes(self):
        """The monitors' sizes in device pixels."""
        sizes = set()
        for monitor in self.windows:
            geometry = monitor.get_geometry()
            scale = max(1, monitor.get_scale_factor())
            sizes.add((geometry.width * scale, geometry.height * scale))
        return sorted(sizes)

    def prepare_lock(self, delay):
        """In DELAY seconds, make the frosted picture for the sizes that do
        not have it yet (one run for several changes)."""
        from gi.repository import GLib
        if self.prepare_timer:
            GLib.source_remove(self.prepare_timer)
        self.prepare_timer = GLib.timeout_add_seconds(delay, self.on_prepare_due)

    def on_prepare_due(self):
        from gi.repository import Gio, GLib
        self.prepare_timer = 0
        if self.preparing is not None:          # once that one is done
            self.prepare_lock(PREPARE_SETTLE)
            return False
        try:
            from kitelock import wallpaper as lock_wallpaper
            picture = lock_wallpaper.desktop_wallpaper()
            missing = [s for s in self.lock_sizes() if not lock_wallpaper.is_cached(picture, *s)]
        except Exception as e:
            print("kiteshell.wallpaper: %s" % e)
            return False
        if not missing or not os.access(LOCK_PREPARE, os.X_OK):
            return False
        argv = ["nice", "-n", "19", LOCK_PREPARE, "--prepare"] + ["%dx%d" % s for s in missing]
        try:
            self.preparing = Gio.Subprocess.new(argv, Gio.SubprocessFlags.STDOUT_SILENCE |
                                                Gio.SubprocessFlags.STDERR_SILENCE)
        except GLib.Error as e:
            print("kiteshell.wallpaper: %s" % e.message)
            return False
        self.preparing.wait_async(None, self.on_prepared)
        return False

    def on_prepared(self, process, result):
        try:
            process.wait_finish(result)
        except Exception:
            pass
        self.preparing = None

    @staticmethod
    def run_accent():
        from gi.repository import Gio, GLib
        if not os.access(ACCENT, os.X_OK):
            return
        try:
            Gio.Subprocess.new([ACCENT], Gio.SubprocessFlags.STDOUT_SILENCE |
                               Gio.SubprocessFlags.STDERR_SILENCE)
        except GLib.Error:
            pass


def close_popups(app):
    """A press on the bare wallpaper: the panel's pop-ups and Start close
    (they also have their own click catchers; this covers other monitors
    and anything that slips past them)."""
    try:
        from . import popup
        popup.close_all()
    except Exception as e:
        print("kiteshell.wallpaper: %s" % e)
    start = getattr(app, "parts", {}).get("start")
    if start is not None and getattr(start, "is_open", False):
        try:
            start.close()
        except Exception as e:
            print("kiteshell.wallpaper: %s" % e)
    return True


def start(app):
    return Wallpaper(app)


if __name__ == "__main__":
    import sys
    from kiteshell import app as _app
    sys.exit(_app.run_alone("wallpaper"))
