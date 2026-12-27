"""Task view: the search field, the keyboard and the desktops' names.

What Task view looks like is the compositor's: KiteOS's plug-in kite-overview
(compositor/kite-wayfire; what it takes from GNOME's overview is in
docs/notes/gnome-task-view.md) shows the desktop as a card with its windows
side by side, the desktops beside it, their thumbnails, titles and close
buttons, and answers the pointer, a finger and the touchpad by itself. The
shell adds what needs a real text field:

* the **search field** (a layer-shell surface, namespace
  `kite-taskview-search`, layer OVERLAY), a pill at the top centre. It has the
  keyboard while Task view is open. What is typed shows there and the windows
  whose title and app id do not hold it go (kite-overview/filter), on every
  desktop; when only another desktop has a match, Task view goes there.
  Backspace takes a letter off, Escape clears the text and a second Escape
  closes. Enter opens the chosen window, else the last used one that matches;
  when none does, Start opens with the words. The plug-in fades the field in
  and out with the picture (it follows the fingers).
* the **keyboard**: the arrow keys and Tab / Shift+Tab choose a window (an
  accent ring), Enter or Space opens it, Delete or Ctrl+W closes it; Page
  Up/Down and Home/End, or Ctrl+Super+Left/Right, change the desktop;
  Ctrl+Super+D adds one, Ctrl+Super+F4 closes the one on screen, F2 names it.
* a **name for a desktop**: a click or a tap on the name under its thumbnail, a
  right click on the thumbnail, a finger or the pen held on it, or F2 opens a
  small field there.

The plug-in's news come on `kite-overview/watch`: "opening" (whoever opened
it: a key, the taskbar's button, three fingers) shows the field, brings a
hidden taskbar up and takes the desktop's icons off the wallpaper; "closing"
gives the keyboard and the icons back; "closed" hides the field.

The taskbar reports its own presses (`pressed_on_bar`, kiteshell/panel.py):
any press on it closes Task view first. On empty bar space that is all; on a
button, the button then does what it always does. A press on the Task view
button closes it and its click then does not open it again (`press_done`
forgets the press once the click is over). Start closes it too.

Switching desktops with the keys while Task view is closed shows the
desktop's name for a moment in the middle of the screen.

Actions of org.kiteos.Shell (`kite-shell-action NAME`): `task-view`
(open/close), `desktop-new` (add one and go there), `desktop-close` (close the one
on screen), `desktop-left`, `desktop-right`.

Without the plug-in (a compositor without kite-wayfire-plugins) `task-view`
opens Wayfire's own `scale` and nothing more.

Battery: while Task view is closed nothing runs but two connections to the
compositor, silent until a desktop changes. The surfaces are built on first use
and only hidden after. Nothing polls.

    python3 -m kiteshell.taskview      run it alone (testing)
"""
import os
import sys

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango  # noqa: E402

from . import desktops, tips, wf  # noqa: E402

NAMESPACE = "kite-taskview"
SEARCH_NAMESPACE = "kite-taskview-search"       # the plug-in fades this one with its picture (PILL_ID)
SHARE = os.environ.get("KITE_SHELL_SHARE", "/usr/share/kite/shell")
SHADOW = 20              # px round a floating card for its shadow
OSD_MS = 900
HAND_OVER_MS = 60        # Task view has closed and the window behind has the keyboard: then Start
OSD_WAIT_MS = 40         # a desktop that came or went renumbers the others: that is no switch
SEARCH_WIDTH = 400       # the search field's width (it never grows with the text)
SEARCH_TOP = 12          # px over it (kite-overview-layout.hpp, SEARCH_TOP)
RENAME_WIDTH = 140         # no wider than leaves the names beside it in sight
EVENTS = ["wset-workspace-changed"]
PLUGIN = "kite-overview/"
POWER_STATE = os.environ.get("KITE_POWER_STATE", "/run/kite/power")
HINT = "Type to search windows"


# ------------------------------------------------------------ pure logic --

def thumb_size(output_width, output_height, count, has_new, largest=128):
    """Size of one desktop's picture in the taskbar's flyout: at most LARGEST
    px wide, all cards and gaps inside 90 % of the screen, the screen's
    shape."""
    cards = count + (1 if has_new else 0)
    room = int(output_width * 0.9) - 2 * SHADOW - 28 - (cards - 1) * 12
    width = max(80, min(largest, room // max(cards, 1)))
    ratio = (output_height / output_width) if output_width > 0 else 0.5625
    return width, max(40, int(round(width * ratio)))


def is_close_key(keyval, state):
    """Super+W or Super+Tab, Task view's own keys, pressed while it is open
    (the compositor's bindings take them first; this is for one that has none)."""
    return (keyval in (Gdk.KEY_w, Gdk.KEY_W, Gdk.KEY_Tab)
            and bool(state & (Gdk.ModifierType.SUPER_MASK | Gdk.ModifierType.MOD4_MASK)))


def desktop_keys(keyval, state):
    """Ctrl+Super+Left/Right/D/F4 seen by Task view itself: "left",
    "right", "new", "close" or None."""
    mods = Gdk.ModifierType.SUPER_MASK | Gdk.ModifierType.MOD4_MASK
    if not (state & Gdk.ModifierType.CONTROL_MASK and state & mods):
        return None
    return {Gdk.KEY_Left: "left", Gdk.KEY_Right: "right", Gdk.KEY_d: "new", Gdk.KEY_D: "new",
            Gdk.KEY_F4: "close"}.get(keyval)


def nav_direction(keyval, state):
    """The way an arrow key or Tab moves Task view's selection: "left",
    "right", "up", "down", "next", "prev" or None (not with Ctrl, Alt or
    Super: those are other keys)."""
    if state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.MOD1_MASK
                | Gdk.ModifierType.SUPER_MASK | Gdk.ModifierType.MOD4_MASK):
        return None
    if keyval == Gdk.KEY_ISO_Left_Tab:
        return "prev"
    if keyval in (Gdk.KEY_Tab, Gdk.KEY_KP_Tab):
        return "prev" if state & Gdk.ModifierType.SHIFT_MASK else "next"
    return {Gdk.KEY_Left: "left", Gdk.KEY_KP_Left: "left", Gdk.KEY_Right: "right",
            Gdk.KEY_KP_Right: "right", Gdk.KEY_Up: "up", Gdk.KEY_KP_Up: "up",
            Gdk.KEY_Down: "down", Gdk.KEY_KP_Down: "down"}.get(keyval)


def is_close_window_key(keyval, state):
    """Delete, or Ctrl+W: close the window in the selection ring."""
    others = (Gdk.ModifierType.MOD1_MASK | Gdk.ModifierType.SUPER_MASK | Gdk.ModifierType.MOD4_MASK
              | Gdk.ModifierType.SHIFT_MASK)
    if state & others:
        return False
    if keyval in (Gdk.KEY_Delete, Gdk.KEY_KP_Delete):
        return not state & Gdk.ModifierType.CONTROL_MASK
    return keyval in (Gdk.KEY_w, Gdk.KEY_W) and bool(state & Gdk.ModifierType.CONTROL_MASK)


def desktop_move(keyval, state):
    """The desktop a key goes to: "prev", "next", "first", "last" or None
    (Page Up/Down, Home, End: as GNOME)."""
    if state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.MOD1_MASK | Gdk.ModifierType.SHIFT_MASK
                | Gdk.ModifierType.SUPER_MASK | Gdk.ModifierType.MOD4_MASK):
        return None
    return {Gdk.KEY_Page_Up: "prev", Gdk.KEY_KP_Page_Up: "prev", Gdk.KEY_Page_Down: "next",
            Gdk.KEY_KP_Page_Down: "next", Gdk.KEY_Home: "first", Gdk.KEY_KP_Home: "first",
            Gdk.KEY_End: "last", Gdk.KEY_KP_End: "last"}.get(keyval)


def bar_lift():
    """Task view brings a hidden taskbar up (owner, 2026-12-10: "when
    taskbar is hide, then I open task viewer please show the taskbar"). A bar
    that hides keeps no place of its own, so the work area runs to the
    screen's foot: the cards stay this much higher. 0 when the bar keeps its
    place (no auto-hide, or "maximized" with nothing filling the screen)."""
    try:
        from . import autohide
        return autohide.room()
    except Exception:
        return 0


def battery_saver():
    """Battery saver is on: the windows' pictures are brought up to date less
    often."""
    try:
        with open(POWER_STATE, encoding="ascii", errors="replace") as f:
            return f.read().strip() == "saving"
    except OSError:
        return False


def typed(keyval, state):
    """The character a key adds to the search, or None."""
    if state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.MOD1_MASK
                | Gdk.ModifierType.SUPER_MASK | Gdk.ModifierType.MOD4_MASK):
        return None
    code = Gdk.keyval_to_unicode(keyval)
    if code < 32 or code == 127:
        return None
    return chr(code)


# -------------------------------------------------------------------- UI --

_css_loaded = False


def load_css():
    global _css_loaded
    if _css_loaded:
        return
    _css_loaded = True
    path = os.path.join(SHARE, "taskview.css")
    screen = Gdk.Screen.get_default()
    if screen is None or not os.path.exists(path):
        return
    provider = Gtk.CssProvider()
    try:
        provider.load_from_path(path)
    except GLib.Error as e:
        print("kiteshell.taskview: %s" % e.message, file=sys.stderr)
        return
    Gtk.StyleContext.add_provider_for_screen(screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)


def layer_window(title, css, layer="OVERLAY", anchors=(), margins=None, keyboard="NONE",
                 namespace=NAMESPACE):
    gi.require_version("GtkLayerShell", "0.1")
    from gi.repository import GtkLayerShell as L
    win = Gtk.Window(type=Gtk.WindowType.TOPLEVEL, decorated=False, resizable=False)
    win.set_title(title)
    if L.is_supported():
        L.init_for_window(win)
        L.set_namespace(win, namespace)
        L.set_layer(win, getattr(L.Layer, layer))
        for edge in anchors:
            L.set_anchor(win, getattr(L.Edge, edge), True)
        for edge, px in (margins or {}).items():
            L.set_margin(win, getattr(L.Edge, edge), px)
        L.set_keyboard_mode(win, getattr(L.KeyboardMode, keyboard))
    win.set_app_paintable(True)
    visual = win.get_screen().get_rgba_visual()
    if visual is not None:
        win.set_visual(visual)
    win.get_style_context().add_class(css)
    win.connect("delete-event", lambda *_: True)
    return win


def set_keyboard(win, mode):
    from gi.repository import GtkLayerShell as L
    if L.is_supported() and L.is_layer_window(win):
        L.set_keyboard_mode(win, getattr(L.KeyboardMode, mode))


def input_to_card(widget, alloc, win):
    """Only the card takes clicks, not the clear margin round it for its
    shadow: a click there is a click on empty space (it closes Task view)."""
    import cairo
    rect = (alloc.x, alloc.y, alloc.width, alloc.height)

    def apply():
        # After GTK's own allocation of the window, which sets the window's
        # input region itself; the region goes out with the next commit.
        win.input_shape_combine_region(cairo.Region(cairo.RectangleInt(*rect)))
        win.queue_draw()
        return False
    GLib.idle_add(apply)


def theme_modes():
    """(apps' mode, the shell's) from kitetheme: ("light", "light") when it
    is not loaded. The miniatures draw windows in the apps' colours and the
    rings in the shell's."""
    try:
        import kitetheme
        f = kitetheme.follower()
        return f.state if f is not None and f.state else ("light", "light")
    except Exception:
        return ("light", "light")


def accent(widget):
    ok, colour = widget.get_style_context().lookup_color("theme_selected_bg_color")
    return colour if ok else Gdk.RGBA(0.1, 0.45, 0.9, 1)


def desktop_pictures(model, thumb, scale_factor, plugin):
    """{desktop: pixbuf}: each desktop's miniature from the compositor
    (kite-overview/desktop-picture, at THUMB's size in device pixels), as Task
    view shows it; {} without the plug-in's call (PLUGIN: what plugin_calls()
    found). One call per desktop, only when asked."""
    out = {}
    if "desktop-picture" not in plugin:
        return out
    sf = scale_factor or 1
    here = model.focused_output().get("id")
    for i in range(model.count):
        data = {"x": i, "width": thumb[0] * sf, "height": thumb[1] * sf}
        if here is not None:
            data["output-id"] = here
        try:
            path = (wf.call(PLUGIN + "desktop-picture", data) or {}).get("path")
            if path:
                out[i] = GdkPixbuf.Pixbuf.new_from_file(path)
        except (wf.Error, GLib.Error) as e:
            print("kiteshell.taskview: %s" % e)
            break
    return out


def wallpaper_picture(cache, w, h):
    """The wallpaper cut to W x H (as the desktop shows it), kept in CACHE
    ({(path, w, h): pixbuf or None}) until the size or the wallpaper
    changes."""
    from . import wallpaper
    path = wallpaper.wallpaper_path()
    key = (path, w, h)
    if key not in cache:
        cache.clear()
        try:
            pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, w * 3, h * 3, True)
            sw, sh, left, top = wallpaper.cover(pb.get_width(), pb.get_height(), w, h)
            pb = pb.scale_simple(sw, sh, GdkPixbuf.InterpType.BILINEAR)
            cache[key] = pb.new_subpixbuf(left, top, w, h)
        except (GLib.Error, ValueError):
            cache[key] = None
    return cache[key]


def new_desktop_card(thumb, on_click):
    """"New desktop" at the end of a row of cards: a "+" in a frame of
    THUMB's size; ON_CLICK on a left click."""
    box = Gtk.EventBox(visible_window=False)
    box.get_style_context().add_class("tv-card")
    box.add_events(Gdk.EventMask.BUTTON_RELEASE_MASK | Gdk.EventMask.ENTER_NOTIFY_MASK
                   | Gdk.EventMask.LEAVE_NOTIFY_MASK)
    column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    frame = Gtk.Box()
    frame.get_style_context().add_class("tv-new")
    frame.set_size_request(*thumb)
    plus = Gtk.Image.new_from_icon_name("list-add-symbolic", Gtk.IconSize.LARGE_TOOLBAR)
    frame.set_center_widget(plus)
    label = Gtk.Label(label="New desktop")
    label.get_style_context().add_class("tv-name")
    slot = Gtk.Box()
    slot.set_size_request(-1, 22)                 # as the desktops' names
    slot.set_center_widget(label)
    column.pack_start(frame, False, False, 0)
    column.pack_start(slot, False, False, 0)
    box.add(column)
    box.connect("enter-notify-event", lambda _b, e: _touch(e) or frame.get_style_context().add_class("hover"))
    box.connect("leave-notify-event", lambda *_a: frame.get_style_context().remove_class("hover"))
    box.connect("button-release-event", lambda _b, e: e.button == 1 and on_click())
    return box


def _touch(event):
    """An enter made from a finger: no hover frame (owner, 2026-12-07)."""
    from .taskbar import from_touch
    return from_touch(event)


def rounded(cr, x, y, w, h, r):
    import math
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


class Card:
    """One desktop in the taskbar's flyout (kiteshell/deskflyout.py)."""

    def __init__(self, view, index, name):
        self.view = view
        self.index = index
        self.hover = False
        # The overlay is the card; the event box (the picture and the name)
        # is its main child, the close button floats over it. (An event box
        # round a GtkOverlay hears nothing: the overlay has its own window.)
        self.root = Gtk.Overlay()
        self.root.get_style_context().add_class("tv-card")
        self.box = Gtk.EventBox(visible_window=False, above_child=True)   # over the picture's window
        self.box.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK
                            | Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK)
        overlay = self.root
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.area = Gtk.DrawingArea()
        self.area.set_size_request(*view.thumb)
        self.area.connect("draw", self.draw)
        # The name is as wide as the picture, cut inside it, so every card
        # has the same width (A3-15); the whole name on hover.
        self.label = Gtk.Label(label=name, xalign=0.5, ellipsize=Pango.EllipsizeMode.END, max_width_chars=1)
        self.label.set_size_request(view.thumb[0], -1)
        self.label.get_style_context().add_class("tv-name")
        tips.when_cut(self.box, self.label)
        self.name_slot = Gtk.Box()
        self.name_slot.set_size_request(-1, 22)
        self.name_slot.set_center_widget(self.label)
        column.pack_start(self.area, False, False, 0)
        column.pack_start(self.name_slot, False, False, 0)
        self.box.add(column)
        overlay.add(self.box)
        self.close = Gtk.Button.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU)
        self.close.set_tooltip_text("Close desktop")
        self.close.get_style_context().add_class("tv-close")
        self.close.set_halign(Gtk.Align.END)
        self.close.set_valign(Gtk.Align.START)
        self.close.set_margin_top(4)
        self.close.set_margin_end(4)
        self.close.set_no_show_all(True)
        self.close.connect("clicked", lambda _b: view.on_close_desktop(index))
        overlay.add_overlay(self.close)
        if index == view.current:
            self.root.get_style_context().add_class("current")
        self.box.connect("enter-notify-event", self.on_enter)
        self.box.connect("leave-notify-event", self.on_leave)
        self.box.connect("button-release-event", self.on_release)
        self.close.connect("leave-notify-event", self.on_leave)

    def on_enter(self, *_a):
        if not self.hover:
            self.hover = True
            if self.view.model.can_close(self.index):
                self.close.show()
            self.area.queue_draw()
        return False

    def on_leave(self, widget, event):
        # Onto the close button (or back from it): still on the card.
        if event.detail == Gdk.NotifyType.INFERIOR:
            return False
        point = widget.translate_coordinates(self.root, int(event.x), int(event.y))
        a = self.root.get_allocation()
        if point is not None and 0 <= point[0] < a.width and 0 <= point[1] < a.height:
            return False
        self.hover = False
        self.close.hide()
        self.area.queue_draw()
        return False

    def on_release(self, _w, event):
        if event.button == 1:
            self.view.on_card_click(self.index)
        return True

    # ---- the picture ----
    def draw(self, area, cr):
        w, h = area.get_allocated_width(), area.get_allocated_height()
        view = self.view
        radius = 6
        rounded(cr, 0.5, 0.5, w - 1, h - 1, radius)
        cr.save()
        cr.clip()
        sf = area.get_scale_factor() or 1
        picture = view.wallpaper(w * sf, h * sf)
        if picture is not None:
            cr.save()
            cr.scale(1.0 / sf, 1.0 / sf)
            Gdk.cairo_set_source_pixbuf(cr, picture, 0, 0)
            cr.paint()
            cr.restore()
        else:
            cr.set_source_rgba(0.85, 0.87, 0.9, 1)
            cr.paint()
        mini = view.pictures_of.get(self.index)
        if mini is not None:
            # the compositor's miniature, in device pixels
            cr.save()
            cr.scale(1.0 / sf, 1.0 / sf)
            Gdk.cairo_set_source_pixbuf(cr, mini, 0, 0)
            cr.paint()
            cr.restore()
        sx = w / float(view.out_w or 1)
        sy = h / float(view.out_h or 1)
        apps_mode, shell_mode = theme_modes()
        dark_apps = apps_mode == "dark"
        for v, d in ([] if mini is not None else view.placed):
            if d != self.index or v.get("minimized"):
                continue
            g = v.get("geometry") or {}
            x = (g.get("x", 0) - (d - view.current) * view.out_w) * sx
            y = g.get("y", 0) * sy
            ww, hh = max(4, g.get("width", 0) * sx), max(3, g.get("height", 0) * sy)
            rounded(cr, x + 0.5, y + 0.5, ww - 1, hh - 1, 2)
            if dark_apps:                           # a dark window (kite-palette's card)
                cr.set_source_rgba(0.17, 0.17, 0.17, 0.96)
                cr.fill_preserve()
                cr.set_source_rgba(1, 1, 1, 0.16)
            else:
                cr.set_source_rgba(1, 1, 1, 0.94)
                cr.fill_preserve()
                cr.set_source_rgba(0, 0, 0, 0.18)
            cr.set_line_width(1)
            cr.stroke()
        cr.restore()
        current = self.index == view.current
        hover = self.hover
        if current or hover:
            colour = accent(area) if current else (Gdk.RGBA(1, 1, 1, 0.30) if shell_mode == "dark"
                                                   else Gdk.RGBA(0, 0, 0, 0.25))
            rounded(cr, 1, 1, w - 2, h - 2, radius)
            cr.set_source_rgba(colour.red, colour.green, colour.blue, colour.alpha)
            cr.set_line_width(2)
            cr.stroke()
        else:
            rounded(cr, 0.5, 0.5, w - 1, h - 1, radius)
            if shell_mode == "dark":
                cr.set_source_rgba(1, 1, 1, 0.12)
            else:
                cr.set_source_rgba(0, 0, 0, 0.12)
            cr.set_line_width(1)
            cr.stroke()
        return True


class TaskView:
    def __init__(self, app):
        self.app = app
        self.model = desktops.get()
        self.model.connect(self.on_model_changed)
        self.open = False
        self.text = ""
        self.search = self.osd = self.rename = None
        self.renaming = -1
        self.renamed_from = ""          # the name in the field when it opened
        self.osd_timer = self.osd_wait = 0
        self.closed_by_press = False      # a press on the taskbar closed it (see pressed_on_bar)
        self.overview = None              # the plug-in's news
        self.for_start = ""               # words for Start, once Task view has closed
        for name, handler in (("task-view", lambda *_a: self.toggle()),
                              ("desktop-new", lambda *_a: self.key_new()),
                              ("desktop-close", lambda *_a: self.key_close()),
                              ("desktop-left", lambda *_a: self.key_step(-1)),
                              ("desktop-right", lambda *_a: self.key_step(1))):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", handler)
            app.add_action(action)
        self.watch = wf.Watch(self.on_event, EVENTS, again=self.model.changed)
        GLib.idle_add(self.first_sync)

    # ---- the compositor ----
    def first_sync(self):
        if self.model.start_plugin():
            self.listen()
        else:
            self.model.sync_grid()
        return False

    def listen(self):
        if self.overview is None or getattr(self.overview, "sock", None) is None:
            self.overview = wf.Watch(self.on_overview, method=PLUGIN + "watch", again=self.look_again)

    def look_again(self):
        """After a cut connection: the desktops as they are now, and Task view
        put away when it closed unheard."""
        state = self.ask("state")
        if state is None:
            return
        self.model.on_plan(state)
        if self.open and state.get("state") in ("closing", "closed"):
            self.on_overview({"event": "kite-overview", "state": "closed"})

    def ask(self, method, data=None):
        """One call to the plug-in: its answer, or None."""
        try:
            answer = wf.ask(PLUGIN + method, data or {})
            return answer if isinstance(answer, dict) else {}
        except wf.Error as e:
            print("kiteshell.taskview: %s" % e)
            return None

    @staticmethod
    def tell(method, data=None, then=None):
        """The same for what needs no answer: nothing waits, also for a compositor that is busy."""
        return wf.order(PLUGIN + method, data or {}, then)

    def on_event(self, event):
        self.model.on_event(event)
        if event.get("event") == "wset-workspace-changed" and not self.open:
            x = (event.get("new-workspace") or {}).get("x")
            if isinstance(x, int):
                self.forget_osd()
                self.osd_wait = GLib.timeout_add(OSD_WAIT_MS, self.osd_due, x)

    def osd_due(self, x):
        self.osd_wait = 0
        if not self.open:
            self.show_osd(x)
        return False

    def forget_osd(self):
        if self.osd_wait:
            GLib.source_remove(self.osd_wait)
            self.osd_wait = 0

    def on_overview(self, event):
        kind = event.get("event")
        if kind == "kite-overview/desktops":
            self.forget_osd()             # the same desktop under another number: no name to show
            named = self.end_rename(save=False)
            self.model.on_plan(event)
            self.name_after(named, event.get("map"))
        elif kind == "kite-overview/rename":
            self.start_rename(event)
        elif kind == "kite-overview":
            state = event.get("state")
            if state == "opening":
                self.show()
            elif state == "moved":
                self.follow()
            elif state == "closing":
                self.leave()
            elif state == "closed":
                self.leave()
                if self.search is not None:
                    self.search.hide()
                self.hand_over()

    # ---- the desktop actions (keys, gestures, other programs) ----
    def key_new(self):
        if self.model.add(then_switch=True) is None and self.model.count >= desktops.MAX_DESKTOPS:
            # Not without a word (A3-22).
            self.show_osd(-1, text="%d desktops at most" % desktops.MAX_DESKTOPS)

    def key_close(self):
        self.model.close(self.model.current())

    def key_step(self, delta):
        if self.open:
            self.tell("step", {"delta": delta})
        else:
            self.model.step(delta)

    def go_to(self, index):
        """A click on a desktop's card in the taskbar's flyout: that desktop
        at once. True when it acts."""
        if not 0 <= index < self.model.count or index == self.model.current():
            return False
        self.model.switch(index)
        return True

    # ---- open and close ----
    def toggle(self):
        if self.closed_by_press:
            return                         # the press on the Task view button closed it
        if self.open:
            self.close()
        else:
            self.start_open()

    def start_open(self, follow=False):
        """FOLLOW: a finger on its way up from the screen's edge takes it
        along (kite-edge)."""
        from . import deskflyout, popup
        deskflyout.hide_all()              # the taskbar's desktops flyout goes
        popup.close_all()
        self.listen()
        self.model.reload()                # another program may have changed the names
        data = {"lift": self.hold_bar(True), "saving": battery_saver(), "follow": bool(follow)}

        def answered(answer):
            if answer is None:
                self.hold_bar(False)
                if "open" not in plugin_calls():
                    wf.order("scale/toggle")    # a compositor without the plug-in; with it: it cannot open now
        if not self.tell("open", data, answered):
            self.hold_bar(False)

    def close(self):
        """Escape, Super+W: back to the window that had the focus."""
        self.tell("close")

    def pressed_on_bar(self, on_button=False):
        """The taskbar calls this for every press on it (see the module's
        notes). True when Task view was open and has closed. ON_BUTTON: the
        press is on one of the bar's buttons, whose own action follows on the
        release."""
        if not self.open:
            return False
        self.closed_by_press = True
        self.close()
        return True

    def press_done(self):
        self.closed_by_press = False

    def hold_bar(self, on):
        """Keep the taskbar up while Task view is open. The room it takes when
        it has no place of its own (bar_lift)."""
        try:
            from . import autohide
            room = bar_lift() if on else 0
            autohide.hold("taskview", on)
            return room
        except Exception as e:
            print("kiteshell.taskview: %s" % e)
            return 0

    def desktop_icons(self, shown):
        desktop = (getattr(self.app, "parts", None) or {}).get("desktop")
        if desktop is not None and hasattr(desktop, "set_away"):
            desktop.set_away(not shown)

    def show(self):
        """The plug-in is opening Task view."""
        self.build()
        self.for_start = ""
        if not self.open:
            self.open = True
            bar = getattr((getattr(self.app, "parts", None) or {}).get("panel"), "taskbar", None)
            if bar is not None:
                bar.hide_peek(now=True)    # a preview lay over the windows it shows
            room = self.hold_bar(True)
            if room:                       # (a gesture opened it: it knows nothing of the bar)
                self.tell("room", {"lift": room, "saving": battery_saver()})
        self.desktop_icons(False)
        self.set_text("")
        set_keyboard(self.search, "EXCLUSIVE")
        self.search.show()

    def follow(self):
        """The screen with the search field was unplugged, and Task view stays
        open on another one. The field's surface went with the screen: it comes
        up anew where the compositor has its focus now, with what was typed. A
        name that was being typed is kept."""
        if not self.open:
            return
        self.end_rename(save=True)
        if self.search is not None:
            self.search.hide()
            set_keyboard(self.search, "EXCLUSIVE")
            self.search.show()

    def leave(self):
        """It is closing: the keyboard goes back to the windows at once, and
        the icons are there again before the picture is gone."""
        if not self.open:
            return
        self.open = False
        self.end_rename(save=True)
        self.hold_bar(False)
        self.desktop_icons(True)
        self.text = ""
        if self.search is not None:
            set_keyboard(self.search, "NONE")
            self.search.queue_draw()       # the change goes out with a frame

    def on_model_changed(self):
        pass

    # ---- the search field ----
    def set_text(self, text):
        self.text = text
        if self.search is None:
            return
        context = self.query.get_style_context()
        self.query.set_text(text or HINT)
        if text:
            context.remove_class("placeholder")
        else:
            context.add_class("placeholder")
        self.note.hide()

    def search_for(self, text):
        self.set_text(text)
        answer = self.ask("filter", {"text": text})
        if text and answer is not None and answer.get("matches") == 0:
            self.note.set_text("Enter: search in Start")
            self.note.show()

    def on_search_key(self, _w, event):
        key, state = event.keyval, event.state
        desktop_key = desktop_keys(key, state)
        move = desktop_move(key, state)
        if is_close_key(key, state):
            self.close()
        elif desktop_key is not None:
            # Ctrl+Super+Left/Right/D/F4, for a compositor that has no such bindings
            {"left": lambda: self.key_step(-1), "right": lambda: self.key_step(1),
             "new": self.key_new, "close": self.key_close}[desktop_key]()
        elif move is not None:
            if move in ("prev", "next"):
                self.key_step(1 if move == "next" else -1)
            else:
                self.tell("go", {"desktop": 0 if move == "first" else self.model.count - 1})
        elif key == Gdk.KEY_F2:
            self.rename_current()
        elif key == Gdk.KEY_Escape:
            if self.text:
                self.search_for("")
            else:
                self.close()
        elif nav_direction(key, state) is not None:
            self.tell("select", {"direction": nav_direction(key, state)})
        elif is_close_window_key(key, state):
            self.tell("close-selected")
        elif key == Gdk.KEY_BackSpace:
            if self.text:
                self.search_for(self.text[:-1])
        elif key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            self.enter()
        elif key == Gdk.KEY_space and not self.text and self.chosen() is not None:
            self.tell("activate")          # Space with the ring shown, as Windows
        else:
            char = typed(key, state)
            if char is not None and (self.text or char != " "):
                self.search_for(self.text + char)
        return True

    def chosen(self):
        """The window in the ring, or None."""
        return (self.ask("state") or {}).get("selected")

    def enter(self):
        """The chosen window, else the last used that matches; when nothing
        does, the words go to Start, which knows apps and files."""
        answer = self.ask("state") or {}
        if answer.get("target") is not None:
            self.tell("activate")
        else:
            # (Start goes when a window gets the keyboard, so it waits for that)
            self.for_start = self.text
            self.close()

    def hand_over(self):
        words, self.for_start = self.for_start, ""
        start = (getattr(self.app, "parts", None) or {}).get("start")
        if words and start is not None and hasattr(start, "search_for"):
            GLib.timeout_add(HAND_OVER_MS, lambda: start.search_for(words) and False)

    # ---- a desktop's name ----
    def rename_current(self):
        """F2: the desktop on screen."""
        answer = self.ask("state") or {}
        index, thumbs = answer.get("current"), answer.get("thumbnails") or []
        if isinstance(index, int) and 0 <= index < len(thumbs):
            self.start_rename(dict(thumbs[index], desktop=index))

    def start_rename(self, event):
        """Asked for on a thumbnail or its name: a field in the name's place."""
        index = event.get("desktop")
        if not self.open or not isinstance(index, int) or not 0 <= index < self.model.count:
            return
        self.end_rename(save=True)        # another one's field was still open
        self.build_rename()
        self.renaming = index
        self.renamed_from = self.model.names()[index]
        entry = self.rename_entry
        entry.set_text(self.renamed_from)
        entry.set_placeholder_text(desktops.default_name(index))
        self.place_rename(event)
        set_keyboard(self.search, "NONE")
        self.rename.show()
        entry.grab_focus()
        entry.select_region(0, -1)

    def place_rename(self, event):
        """Under the thumbnail, in its middle, on the screen."""
        from gi.repository import GtkLayerShell as L
        if not (L.is_supported() and L.is_layer_window(self.rename)):
            return
        info = self.model.focused_output()
        width = (info.get("geometry") or {}).get("width") or 1366
        work = info.get("workarea") or {}
        middle = event.get("x", 0) + event.get("width", 0) / 2.0
        left = max(8, min(int(middle - RENAME_WIDTH / 2.0), width - RENAME_WIDTH - 8))
        top = event.get("y", 0) + event.get("height", 0) + 6 - work.get("y", 0)
        L.set_margin(self.rename, L.Edge.LEFT, left - SHADOW)
        L.set_margin(self.rename, L.Edge.TOP, max(0, top) - SHADOW)

    def on_rename_key(self, _entry, event):
        if event.keyval == Gdk.KEY_Escape:
            self.end_rename(save=False)
            return True
        return False

    def end_rename(self, save):
        """The field goes. SAVE: the desktop gets what was typed; otherwise
        that is the answer, as (desktop, name), None when nothing changed."""
        if self.renaming < 0:
            return None
        index, self.renaming = self.renaming, -1
        text = self.rename_entry.get_text()
        self.rename.hide()
        if self.open:
            set_keyboard(self.search, "EXCLUSIVE")
            self.search.queue_draw()
        if text == self.renamed_from:
            return None
        if save:
            self.model.rename(index, text)
            return None
        return index, text

    def name_after(self, named, plan):
        """Desktops came or went while a name was being typed (NAMED, from
        end_rename): it is still for the desktop it was typed for, wherever
        that is now (PLAN: the old number of each); nothing when that is
        gone."""
        if named is None or not isinstance(plan, list) or named[0] not in plan:
            return
        self.model.rename(plan.index(named[0]), named[1])

    # ---- building ----
    def build(self):
        if self.search is not None:
            return
        load_css()
        self.search = layer_window("KiteOS Task view search", "kite-taskview", namespace=SEARCH_NAMESPACE,
                                   anchors=("TOP",), margins={"TOP": SEARCH_TOP - SHADOW}, keyboard="EXCLUSIVE")
        pill = Gtk.Box(spacing=10, margin=SHADOW)
        pill.get_style_context().add_class("tv-search")
        icon = Gtk.Image.new_from_icon_name("system-search-symbolic", Gtk.IconSize.MENU)
        # The field's width stays (the query takes what the note leaves); a long
        # query is cut at its start, so what was just typed stays in sight (A3-5).
        self.query = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.START, width_chars=1, max_width_chars=1)
        self.query.get_style_context().add_class("query")
        self.query.set_hexpand(True)
        self.note = Gtk.Label()
        self.note.get_style_context().add_class("note")
        self.note.set_no_show_all(True)
        pill.pack_start(icon, False, False, 0)
        pill.pack_start(self.query, True, True, 0)
        pill.pack_end(self.note, False, False, 0)
        pill.set_size_request(SEARCH_WIDTH, -1)
        self.search.add(pill)
        pill.connect("size-allocate", input_to_card, self.search)
        pill.show_all()
        self.search.connect("key-press-event", self.on_search_key)

    def build_rename(self):
        if self.rename is not None:
            return
        self.rename = layer_window("KiteOS desktop's name", "kite-taskview", anchors=("TOP", "LEFT"),
                                   keyboard="EXCLUSIVE")
        card = Gtk.Box(margin=SHADOW)
        card.get_style_context().add_class("tv-rename-card")
        self.rename_entry = Gtk.Entry(max_length=40, width_chars=8)
        self.rename_entry.get_style_context().add_class("tv-rename")
        self.rename_entry.set_hexpand(True)
        self.rename_entry.connect("activate", lambda _e: self.end_rename(save=True) and None)
        self.rename_entry.connect("key-press-event", self.on_rename_key)
        card.add(self.rename_entry)
        card.set_size_request(RENAME_WIDTH, -1)
        self.rename.add(card)
        card.connect("size-allocate", input_to_card, self.rename)
        card.show_all()

    # ---- the desktop's name when switching by keys ----
    def show_osd(self, index, text=None):
        if self.osd is None:
            import cairo
            load_css()
            self.osd = layer_window("KiteOS desktop name", "kite-taskview", namespace="kite-osd")
            self.osd.connect("realize", lambda w: w.input_shape_combine_region(cairo.Region()))
            pill = Gtk.Box(margin=SHADOW)
            pill.get_style_context().add_class("tv-osd")
            self.osd_label = Gtk.Label()
            pill.set_center_widget(self.osd_label)
            self.osd.add(pill)
            pill.show_all()
        names = self.model.names()
        if text is None:
            text = names[index] if 0 <= index < len(names) else desktops.default_name(index)
        self.osd_label.set_text(text)
        if self.osd_timer:
            GLib.source_remove(self.osd_timer)
        self.osd_timer = GLib.timeout_add(OSD_MS, self.hide_osd)
        self.osd.resize(1, 1)
        self.osd.show()

    def hide_osd(self):
        self.osd_timer = 0
        if self.osd is not None:
            self.osd.hide()
        return False


def plugin_calls():
    """kite-overview's IPC calls the compositor has (none without the
    plug-in), without the prefix."""
    try:
        return {m[len(PLUGIN):] for m in wf.methods() if m.startswith(PLUGIN)}
    except wf.Error:
        return set()


_state = None


def start(app):
    """Called once by kite-shell after its application has started."""
    global _state
    if _state is None:
        _state = TaskView(app)
    return _state


def stop(_app):
    if _state is not None and _state.watch is not None:
        _state.watch.close()
    if _state is not None and _state.overview is not None:
        _state.overview.close()


def main(argv=None):
    argv = sys.argv if argv is None else argv
    if len(argv) > 1 and argv[1] in ("-h", "--help"):
        print(__doc__.strip())
        return 0
    app = Gtk.Application(application_id=os.environ.get("KITE_SHELL_APP_ID", "org.kiteos.Shell.Test.Taskview"))

    def startup(a):
        a.hold()
        start(a)
    app.connect("startup", startup)
    app.connect("activate", lambda a: None)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, 15, app.quit)
    return app.run(argv[:1])


if __name__ == "__main__":
    sys.exit(main())
