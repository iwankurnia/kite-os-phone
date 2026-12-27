"""The status bar of the tablet layout (kiteshell/tabletlayout.py), along the
top of the main screen, as on an Android tablet (owner, 2026-12-13):

    | (bell app app app •)      (Sun 13 Dec  09:41)      tray (phone net vol bat) |

Left: the bell (crossed out while Do not disturb is on, as the taskbar's),
then the apps that have notifications in the list, newest first, three at
most, each its own icon in its colours (owner tried Android's monochrome
small icons first and chose these); a dot after them when more apps have
notifications. Middle: the date and time on one line
(12 or 24 hours and the order of day and month as the taskbar's clock).
Right: the tray (the taskbar's own Tray, moved here while the layout is in
force), then the status icons the taskbar's quick-settings pill shows.
The bell with the app icons, the clock and the status icons are three
groups with the taskbar's hover pill (owner: "hover group like in the
taskbar"); a group stays marked while the shade it opens is open.

Touch and the mouse:
    swipe down on the left or middle   the notification shade comes down
                                       with the finger (clock.py's Calendar
                                       in shade mode, popup.py)
    swipe down on the right            Quick settings comes down the same way
    tap with a finger                  the same, opened at once; again: closed
    click with the mouse               the taskbar's pop-up instead (owner:
                                       "click will simply bring popup like
                                       in the taskbar before"), dropping
                                       down under the group clicked: the
                                       bell's the notifications alone, the
                                       clock's the calendar alone (owner:
                                       "separate notification and calendar")
    tap on an app's tray icon          that app's menu, as before
Three zones, landscape and portrait alike (owner; zone_for): the left 35 %
pulls down the notifications alone, the middle 30 % the calendar alone, the
right 35 % Quick settings. The bar stays above an open shade, so a swipe on its other side
goes straight to the other shade.

A full-screen app covers the bar (it is on the TOP layer, as the taskbar).
A swipe down from the screen's top edge (the compositor's kite-edge plug-in,
kiteshell/gestures.py) brings it in over the app for REVEAL_MS (reveal); a
second swipe down, on the bar, opens a shade over the app.

Its glass is Mica (owner, 2026-12-13: "utilize mika for top bar and shade";
kiteshell/mica.py): the screen's wallpaper, frosted, under the bar's tint, so
it reads the same over any window; it is redrawn when the wallpaper changes.
The compositor's live blur is not used for it.

The bar is a layer-shell surface (namespace `kite-statusbar`, exclusive zone
HEIGHT) on the taskbar's screen; it exists only while the tablet layout is
in force (the taskbar makes it and destroys it, kiteshell/panel.py).

Costs while idle: nothing of its own. The time is the taskbar's clock (one
wake a minute), the icons follow the signals the taskbar already listens to
(the notification history, the status, Do not disturb). A reveal over a
full-screen app adds one timer of REVEAL_MS. Whether the focused window is
maximised (no shadow then) follows the compositor's window events while the
bar exists: a Python wake per event and one look 100 ms after they settle. Mica: the frosted wallpaper is
made once per picture and screen size (a thread, then kept) and drawn as one
small scaled picture when the bar redraws (the clock, once a minute).
"""
import datetime

NAMESPACE = "kite-statusbar"
HEIGHT = 30                 # owner, 2026-12-13 (32, then 28 tried)
SHADOW = 16                 # px of soft shadow under the bar (owner: "give some shadow from top bar")
SHADOW_ALPHA = 0.13         # its darkness right under the bar, fading to nothing ("more smooth")
ICON = 16
NOTE_ICONS = 3              # notification icons at most (owner: "shows 3 max")
REVEAL_MS = 3000            # a bar brought in over a full-screen app stays this long
DRAG_START = 10             # px down before a press on the bar becomes a pull
SIDE_SHARE = 0.35           # the left (notifications) and right (Quick settings) shares of the bar


# ------------------------------------------------------------- no GTK here --

def zone_for(x, width, portrait=False):
    """Which shade a press at X on a bar WIDTH px wide belongs to (owner,
    2026-12-13, landscape and portrait alike): "notes" (the notifications
    alone) on the left 35 %, "calendar" (the calendar alone) in the middle
    30 %, "quick" (Quick settings) on the right 35 %."""
    width = max(1, int(width))
    if x < width * SIDE_SHARE:
        return "notes"
    if x < width * (1.0 - SIDE_SHARE):
        return "calendar"
    return "quick"


def clock_text(now, twenty_four=True, order=None):
    """"Sun 13 Dec  09:41" (dmy, ymd), "Sun Dec 13  9:41 AM" (mdy)."""
    from . import clock
    order = clock.date_order(order)
    day = clock.weekday_abbr(now.weekday())
    month = clock.month_abbr(now.month)
    if order == "mdy":
        date = "%s %s %d" % (day, month, now.day)
    else:
        date = "%s %d %s" % (day, now.day, month)
    return "%s %s" % (date, clock.time_text(now, twenty_four))


def note_apps(history, limit=NOTE_ICONS):
    """The apps with notifications in HISTORY (newest first) that are still
    unread: ([one note per app, newest app first] at most LIMIT, more apps
    than that?)."""
    from . import clock
    from .notify import is_unread
    seen = []
    picked = []
    for note in filter(is_unread, history or []):
        key = clock.app_key(note)
        if key in seen:
            continue
        seen.append(key)
        if len(picked) < limit:
            picked.append(note)
    return picked, len(seen) > limit


# ------------------------------------------------------------------ the bar --

def _gtk():
    import gi
    gi.require_version("Gdk", "3.0")
    gi.require_version("Gtk", "3.0")
    gi.require_version("GtkLayerShell", "0.1")
    from gi.repository import Gdk, GLib, Gtk, GtkLayerShell
    return Gdk, GLib, Gtk, GtkLayerShell


def note_icon(note, size=ICON):
    """An app's notification icon in the status bar: the app's own icon, in
    its colours (owner, 2026-12-13, after trying Android's monochrome small
    icons: "just use original application icon"); the generic app icon when
    it has none (a second bell beside the bell read as a mistake)."""
    _Gdk, _GLib, Gtk, _ls = _gtk()
    from . import notify
    gicon = notify.app_gicon(note.get("app_name") or note.get("app") or "",
                             note.get("desktop_entry") or "", note.get("app_icon") or "")
    if gicon is not None:
        img = Gtk.Image.new_from_gicon(gicon, Gtk.IconSize.MENU)
    else:
        img = Gtk.Image.new_from_icon_name("application-x-executable", Gtk.IconSize.MENU)
        img.set_property("use-fallback", True)
    img.set_pixel_size(size)
    return img


def shadow_stops(steps=12, alpha=None):
    """(offset, alpha) stops of the shadow: ALPHA under the bar, easing out
    to nothing as (1 - t) cubed, as a real soft shadow fades."""
    alpha = SHADOW_ALPHA if alpha is None else alpha
    return [(i / float(steps), alpha * (1.0 - i / float(steps)) ** 3) for i in range(steps + 1)]


def output_entry(outputs, monitor):
    """The compositor's entry (list-outputs) for MONITOR's screen."""
    if not isinstance(outputs, list) or not outputs:
        return None
    if monitor is not None:
        geo = monitor.get_geometry()
        for o in outputs:
            g = o.get("geometry") or {}
            if g.get("x") == geo.x and g.get("y") == geo.y:
                return o
    return outputs[0]


def draw_shadow(widget, cr):
    """The soft shadow under the bar: SHADOW_ALPHA black fading to nothing
    along an eased curve (many stops, so no band shows where it ends)."""
    import cairo
    height = max(1, widget.get_allocated_height())
    gradient = cairo.LinearGradient(0, 0, 0, height)
    for offset, alpha in shadow_stops():
        gradient.add_color_stop_rgba(offset, 0, 0, 0, alpha)
    cr.set_source(gradient)
    cr.paint()
    return False


def is_touch(gesture):
    """Did a finger (or a pen) start GESTURE, rather than the mouse?"""
    Gdk, _GLib, _Gtk, _ls = _gtk()
    if gesture.get_current_sequence() is not None:
        return True                                 # touch events have a sequence
    event = gesture.get_last_event(None)
    device = event.get_source_device() if event is not None else gesture.get_device()
    source = device.get_source() if device is not None else None
    return source in (Gdk.InputSource.TOUCHSCREEN, Gdk.InputSource.PEN, Gdk.InputSource.ERASER)


def group_button(name):
    """A button for the look of a group (the taskbar's hover pill); the bar's
    gesture does the opening, so it does nothing itself."""
    _Gdk, _GLib, Gtk, _ls = _gtk()
    button = Gtk.Button()
    button.set_can_focus(False)
    button.set_valign(Gtk.Align.CENTER)
    button.get_style_context().add_class("status-group")
    button.get_style_context().add_class(name)
    return button


class StatusBar:
    """Made by the taskbar when the tablet layout comes (panel.Panel), with
    the tray handed over; destroy() gives it back first."""

    def __init__(self, app, monitor=None):
        Gdk, GLib, Gtk, GtkLayerShell = _gtk()
        self.app = app
        self.monitor = monitor
        self.tray_widget = None
        self.reveal_due = 0
        self.press = None               # (x, y, zone) of a press in progress
        self.touch = False              # ... and whether a finger made it
        self.pulling = None             # the shade a pull drags, while it does
        self.last = (0.0, 0)            # the pull's last distance and time, for its speed
        self.speed = 0.0

        self.window = Gtk.Window()
        self.window.set_decorated(False)
        self.window.set_title("KiteOS status bar")
        self.window.get_style_context().add_class("kite-statusbar")
        self.window.kite_statusbar = True          # popup.py: a card it opens drops down under it
        # The bar and, under it, a see-through strip with its soft shadow;
        # only the bar takes the pointer and keeps windows away (exclusive
        # zone HEIGHT), so the shadow lies over the top of what is below.
        self.window.set_size_request(-1, HEIGHT + SHADOW)
        visual = self.window.get_screen().get_rgba_visual()
        if visual is not None:
            self.window.set_visual(visual)
        GtkLayerShell.init_for_window(self.window)
        GtkLayerShell.set_namespace(self.window, NAMESPACE)
        GtkLayerShell.set_layer(self.window, GtkLayerShell.Layer.TOP)
        for edge in (GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT, GtkLayerShell.Edge.TOP):
            GtkLayerShell.set_anchor(self.window, edge, True)
        GtkLayerShell.set_exclusive_zone(self.window, HEIGHT)
        GtkLayerShell.set_keyboard_mode(self.window, GtkLayerShell.KeyboardMode.NONE)
        if monitor is not None:
            GtkLayerShell.set_monitor(self.window, monitor)
        self.window.connect("delete-event", lambda *_a: True)
        # each redraw starts from clear, or the see-through shadow strip piles up
        from . import panel as panel_module
        self.window.set_app_paintable(True)
        self.window.connect("draw", panel_module.clear_window)

        self.bar = Gtk.Box()
        self.bar.get_style_context().add_class("status-bar")
        self.bar.set_size_request(-1, HEIGHT)
        self.bar.connect("draw", self.on_draw)          # Mica first, the tint (CSS) over it
        self.wallpaper_hooks = []
        self.follow_wallpaper()

        # Three groups with the taskbar's hover pill (buttons for the look
        # only: the bar's own gesture opens the shades).
        self.notes_group = group_button("status-notes-group")
        self.notes_group.kite_part = "notes"       # a click drops down the notifications alone
        self.left = Gtk.Box(spacing=8)
        self.left.get_style_context().add_class("status-notes")
        self.bell = Gtk.Image.new_from_icon_name("notifications-symbolic", Gtk.IconSize.MENU)
        self.bell.set_pixel_size(ICON)
        self.bell.set_halign(Gtk.Align.START)
        self.bell.set_valign(Gtk.Align.CENTER)
        # How many came since the notifications were last opened, in the
        # bell's top right corner, as the taskbar's (owner: "show count on the bell").
        bell = Gtk.Overlay(valign=Gtk.Align.CENTER)
        bell_space = Gtk.Box()
        bell_space.get_style_context().add_class("status-bell")
        bell_space.pack_start(self.bell, True, True, 0)
        bell.add(bell_space)
        self.badge = Gtk.Label(halign=Gtk.Align.END, valign=Gtk.Align.START)
        self.badge.get_style_context().add_class("status-badge")
        self.badge.set_no_show_all(True)
        bell.add_overlay(self.badge)
        bell.set_overlay_pass_through(self.badge, True)
        self.left.pack_start(bell, False, False, 0)
        self.more = Gtk.Label(label="•")
        self.more.get_style_context().add_class("status-more")
        self.more.set_no_show_all(True)
        self.left.pack_end(self.more, False, False, 0)
        self.note_images = []
        self.notes_group.add(self.left)
        self.bar.pack_start(self.notes_group, False, False, 0)

        self.clock_group = group_button("status-clock-group")
        self.clock_group.kite_part = "calendar"    # ... the calendar alone
        self.time = Gtk.Label()
        self.time.get_style_context().add_class("status-clock")
        self.clock_group.add(self.time)
        self.bar.set_center_widget(self.clock_group)

        self.right = Gtk.Box(spacing=8)
        self.right.get_style_context().add_class("status-right")
        self.tray_slot = Gtk.Box()
        self.tray_slot.get_style_context().add_class("status-tray")
        self.right.pack_start(self.tray_slot, False, False, 0)
        self.status_group = group_button("status-icons-group")
        self.icons = Gtk.Box(spacing=8)
        self.icons.get_style_context().add_class("status-icons")
        self.status_images = []
        self.battery_words = None       # the charge beside the battery's icon (a label, made when first needed)
        self.status_group.add(self.icons)
        self.right.pack_start(self.status_group, False, False, 0)
        self.bar.pack_end(self.right, False, False, 0)

        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        column.pack_start(self.bar, False, False, 0)
        self.shadow = Gtk.DrawingArea()
        self.shadow.set_size_request(-1, SHADOW)
        self.shadow.connect("draw", draw_shadow)
        column.pack_start(self.shadow, False, False, 0)
        column.show_all()
        self.window.add(column)
        self.window.connect("size-allocate", lambda *_a: self.input_bar_only())
        self.window.connect("realize", lambda *_a: self.input_bar_only())
        # No shadow while the focused window is maximised or full screen
        # (owner: "disable the shadow when focus app in fullscreen, I mean
        # maximized"): the compositor's window events, read 100 ms after
        # they settle, as the taskbar's auto-hide does.
        self.fill_due = 0
        self.fill_watch = None
        self.filled = False
        try:
            from . import panel as panel_module, wf
            self.fill_watch = wf.Watch(lambda _e: self.fill_soon(), panel_module.COVER_EVENTS, again=self.fill_soon)
        except Exception as e:
            print("kiteshell.statusbar: window events: %s" % e, flush=True)
        self.fill_soon()

        # A pull or a tap anywhere on the bar. CAPTURE, so a pull that starts
        # on a tray icon is still a pull; claimed only once it is one, so a
        # tap on a tray icon stays that icon's.
        self.drag = Gtk.GestureDrag.new(self.window)
        self.drag.set_button(0)
        self.drag.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self.drag.connect("drag-begin", self.on_begin)
        self.drag.connect("drag-update", self.on_update)
        self.drag.connect("drag-end", self.on_end)
        self.drag.connect("cancel", lambda *_a: self.on_cancel())
        self.bar.show_all()
        # A group stays marked while its shade is open, as a taskbar button
        # while its pop-up is.
        from . import popup
        self.popup_hooks = (self.mark_open, lambda _p: self.mark_open(None))
        popup.opened_hooks.append(self.popup_hooks[0])
        popup.closed_hooks.append(self.popup_hooks[1])

    def fill_soon(self):
        _Gdk, GLib, _Gtk, _ls = _gtk()
        if not self.fill_due:
            self.fill_due = GLib.timeout_add(100, self.check_fill)

    def check_fill(self):
        """The focused window fills the bar's screen (maximised or full
        screen): the shadow goes; back when it no longer does."""
        from . import autohide, wf
        self.fill_due = 0
        try:
            outputs = wf.call("window-rules/list-outputs")
            views = wf.call("window-rules/list-views")
        except wf.Error:
            return False
        output = output_entry(outputs, self.monitor)
        view = autohide.focused(views if isinstance(views, list) else [])
        filled = bool(output is not None and view is not None and autohide.fills(view, output))
        if filled != self.filled:
            self.filled = filled
            self.show_shadow()
        return False

    def show_shadow(self):
        """The shadow shows unless the focused window fills the screen or the
        bar is brought in over a full-screen app."""
        self.shadow.set_visible(not self.filled and not self.revealed())

    def input_bar_only(self):
        """Clicks on the shadow strip go through to the window under it."""
        import cairo
        gdk_window = self.window.get_window()
        if gdk_window is None:
            return
        width = max(1, self.window.get_allocated_width())
        gdk_window.input_shape_combine_region(cairo.Region(cairo.RectangleInt(0, 0, width, HEIGHT)), 0, 0)

    # ---- Mica ----
    def on_draw(self, widget, cr):
        try:
            from . import mica
            monitor = self.monitor
            if monitor is None:
                from . import screens
                monitor = screens.main_monitor()
            mica.paint_at(cr, widget, monitor, 0, 0)
        except Exception as e:
            print("kiteshell.statusbar: Mica: %s" % e, flush=True)
        return False

    def follow_wallpaper(self):
        """A new wallpaper (desktop.json or a screen's own in shell.ini):
        the bar's Mica is drawn again."""
        redraw = lambda *_a: self.bar.queue_draw()      # noqa: E731
        parts = getattr(self.app, "parts", {})
        listeners = getattr(parts.get("wallpaper"), "listeners", None)
        if isinstance(listeners, list):
            listeners.append(redraw)
            self.wallpaper_hooks.append((listeners, redraw))
        try:
            from . import shellconf
            shellconf.watch(redraw)
            self.wallpaper_hooks.append((None, redraw))
        except Exception:
            pass

    # ---- what it shows ----
    def show(self):
        self.window.show()

    def set_monitor(self, monitor):
        _Gdk, _GLib, _Gtk, GtkLayerShell = _gtk()
        if monitor is not None:
            self.monitor = monitor
            self.window.hide()
            GtkLayerShell.set_monitor(self.window, monitor)
            self.window.show()

    def take_tray(self, widget):
        """The taskbar's tray, moved here while the layout is in force."""
        if widget is None or widget is self.tray_widget:
            return
        parent = widget.get_parent()
        if parent is not None:
            parent.remove(widget)
        self.tray_slot.pack_start(widget, False, False, 0)
        widget.show()
        self.tray_widget = widget

    def give_tray(self):
        """Out of the bar again (the caller packs it back); None without one."""
        widget = self.tray_widget
        if widget is not None and widget.get_parent() is self.tray_slot:
            self.tray_slot.remove(widget)
        self.tray_widget = None
        return widget

    def set_clock(self, now=None, twenty_four=True):
        self.time.set_text(clock_text(now or datetime.datetime.now(), twenty_four))

    def set_status(self, names, tip=None, charge=""):
        """The status icons NAMES, and CHARGE ("87 %", or "") after the
        battery's, which is the last."""
        _Gdk, _GLib, Gtk, _ls = _gtk()
        while len(self.status_images) < len(names):
            img = Gtk.Image.new_from_icon_name("image-missing", Gtk.IconSize.MENU)
            img.set_pixel_size(ICON)
            self.icons.pack_start(img, False, False, 0)
            self.status_images.append(img)
        for i, img in enumerate(self.status_images):
            if i < len(names):
                img.set_from_icon_name(names[i], Gtk.IconSize.MENU)
                img.set_pixel_size(ICON)
                img.show()
            else:
                img.hide()
        if self.battery_words is None and charge:
            self.battery_words = Gtk.Label()
            self.battery_words.get_style_context().add_class("battery-percentage")
            self.icons.pack_start(self.battery_words, False, False, 0)
        if self.battery_words is not None:
            self.battery_words.set_text(charge)
            self.battery_words.set_visible(bool(charge))
            self.icons.reorder_child(self.battery_words, -1)
        from . import popup
        popup.set_tip(self.status_group, tip)

    def set_notes(self, history, dnd=False, count=0):
        """The left end's bell (Do not disturb, COUNT new) and app icons."""
        _Gdk, _GLib, Gtk, _ls = _gtk()
        picked, more = note_apps(history)
        for img in self.note_images:
            img.destroy()
        self.note_images = []
        for note in picked:
            img = note_icon(note)
            if img is None:
                continue
            self.left.pack_start(img, False, False, 0)
            self.left.reorder_child(img, len(self.note_images) + 1)     # after the bell
            img.show()
            self.note_images.append(img)
        self.more.set_visible(more)
        self.bell.set_from_icon_name("notifications-disabled-symbolic" if dnd else "notifications-symbolic",
                                     Gtk.IconSize.MENU)
        self.bell.set_pixel_size(ICON)
        from . import panel, popup
        self.badge.set_text(panel.badge_text(count))
        self.badge.set_visible(count > 0)
        tips = []
        if count:
            tips.append("%d new notification%s" % (count, "" if count == 1 else "s"))
        if dnd:
            tips.append("Do not disturb is on")
        popup.set_tip(self.notes_group, "\n".join(tips) or None)
        self.notes_group.get_accessible().set_name(", ".join(["Notifications"] + tips))

    # ---- over a full-screen app ----
    def reveal(self):
        """In over a full-screen app (a swipe down from the top edge) for
        REVEAL_MS; again while it shows: the time starts anew."""
        _Gdk, GLib, _Gtk, GtkLayerShell = _gtk()
        GtkLayerShell.set_layer(self.window, GtkLayerShell.Layer.OVERLAY)
        self.shadow.hide()                      # no shadow over a full-screen app (owner)
        if self.reveal_due > 0:
            GLib.source_remove(self.reveal_due)
        self.reveal_due = GLib.timeout_add(REVEAL_MS, self.on_reveal_over)
        top_edge_changed()                      # the bar takes the top's touches while it shows

    def revealed(self):
        return bool(self.reveal_due)

    def on_reveal_over(self):
        _Gdk, _GLib, _Gtk, GtkLayerShell = _gtk()
        self.reveal_due = 0
        from . import popup
        if popup.current() is None:
            GtkLayerShell.set_layer(self.window, GtkLayerShell.Layer.TOP)
            self.show_shadow()
            top_edge_changed()
        else:
            self.reveal_due = -1                # back once the shade closes (shade_closed)
        return False

    def shade_closed(self):
        _Gdk, _GLib, _Gtk, GtkLayerShell = _gtk()
        if self.reveal_due == -1:
            self.reveal_due = 0
            GtkLayerShell.set_layer(self.window, GtkLayerShell.Layer.TOP)
            self.show_shadow()
            top_edge_changed()

    # ---- pulls and taps ----
    def zone(self, x):
        return zone_for(x, self.bar.get_allocated_width(), self.portrait())

    def portrait(self):
        monitor = self.monitor
        if monitor is None:
            return False
        geo = monitor.get_geometry()
        return geo.height > geo.width

    def mark_open(self, pop):
        """The group of the shade POP (None: none) keeps its hover pill."""
        name = getattr(pop, "name", None)
        part = getattr(pop, "drop_part", None) or getattr(pop, "shade_part", None)   # one part, or both (None)
        for button, names in ((self.notes_group, ("calendar",)), (self.clock_group, ("calendar",)),
                              (self.status_group, ("quick",))):
            on = name in names and (part is None or getattr(button, "kite_part", part) == part)
            ctx = button.get_style_context()
            (ctx.add_class if on else ctx.remove_class)("open")

    def on_tray(self, x, y):
        """Is (X, Y) on a tray icon (whose tap is its own)?"""
        widget = self.tray_slot
        if not widget.get_visible() or widget.get_allocated_width() <= 1:
            return False
        spot = self.window.translate_coordinates(widget, int(x), int(y))
        if spot is None:
            return False
        return 0 <= spot[0] < widget.get_allocated_width() and 0 <= spot[1] < widget.get_allocated_height()

    def on_begin(self, gesture, x, y):
        self.touch = is_touch(gesture)
        self.press = (x, y, self.zone(x))
        self.pulling = None
        self.speed = 0.0

    def on_update(self, gesture, dx, dy):
        _Gdk, GLib, Gtk, _ls = _gtk()
        if self.press is None:
            return
        now = GLib.get_monotonic_time() // 1000
        if self.pulling is None:
            if dy < DRAG_START or abs(dx) > dy:
                return
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            self.pulling = shade_for(self.app, self.press[2])
            if self.pulling is None:
                return
            self.pulling.next_part = shade_part(self.press[2], self.portrait())
            self.pulling.drag_begin(dy, edge="top")
            self.last = (dy, now)
            return
        last_d, last_t = self.last
        if now > last_t:
            self.speed = (dy - last_d) / float(now - last_t)
        self.last = (dy, now)
        self.pulling.drag_to(dy)

    def on_end(self, _gesture, dx, dy):
        press, pulling = self.press, self.pulling
        self.press, self.pulling = None, None
        if press is None:
            return
        if pulling is not None:
            pulling.drag_end(dy, self.speed)
            return
        if abs(dx) > DRAG_START or abs(dy) > DRAG_START:
            return
        if self.on_tray(press[0], press[1]):
            return                              # the tray icon's own click
        shade = shade_for(self.app, press[2])
        if shade is None:
            return
        group = self.group_at(press[0], press[2])
        part = shade_part(press[2], self.portrait())
        if shade.is_open and not self.touch and not shade.shade and \
                getattr(shade, "drop_part", None) != getattr(group, "kite_part", None):
            shade.close(animate=False)              # the bell's card open, the clock clicked: switch
            shade.open(group, shade=False)
        elif shade.is_open and self.touch and shade.shade and getattr(shade, "shade_part", None) != part:
            shade.close(animate=False)              # the notifications' shade open, the clock tapped: switch
            shade.next_part = part
            shade.open(None, shade=True)
        elif shade.is_open:
            shade.close()
        elif self.touch:
            shade.next_part = part
            shade.open(None, shade=True)            # another open one gives way to it
        else:
            shade.open(group, shade=False)

    def group_at(self, x, zone):
        """The group a click at X opened (its pop-up drops down under it)."""
        if zone == "quick":
            return self.status_group
        if zone == "calendar":
            return self.clock_group
        spot = self.notes_group.translate_coordinates(self.bar, 0, 0)
        if spot is not None and x < spot[0] + self.notes_group.get_allocated_width():
            return self.notes_group
        return self.clock_group

    def on_cancel(self):
        if self.pulling is not None:
            self.pulling.drag_end(0, -1.0)
        self.press, self.pulling = None, None

    def destroy(self):
        _Gdk, GLib, _Gtk, _ls = _gtk()
        if self.reveal_due > 0:
            GLib.source_remove(self.reveal_due)
        self.reveal_due = 0
        if self.fill_due:
            GLib.source_remove(self.fill_due)
            self.fill_due = 0
        if self.fill_watch is not None:
            self.fill_watch.close()
            self.fill_watch = None
        for listeners, fn in self.wallpaper_hooks:
            try:
                if listeners is None:
                    from . import shellconf
                    shellconf.unwatch(fn)
                elif fn in listeners:
                    listeners.remove(fn)
            except Exception:
                pass
        self.wallpaper_hooks = []
        from . import popup
        for hooks, fn in ((popup.opened_hooks, self.popup_hooks[0]), (popup.closed_hooks, self.popup_hooks[1])):
            if fn in hooks:
                hooks.remove(fn)
        self.window.destroy()


def top_edge_changed():
    try:
        from . import gestures
        gestures.top_edge_changed()
    except Exception as e:
        print("kiteshell.statusbar: top edge: %s" % e, flush=True)


def shade_part(zone, portrait=False):
    """The part of the notification shade a ZONE pulls down: the
    notifications or the calendar alone (None: not a part of it)."""
    return zone if zone in ("notes", "calendar") else None


def shade_for(app, zone):
    """The pop-up a ZONE of the bar opens: the calendar with the
    notifications, or Quick settings."""
    try:
        if zone == "quick":
            from . import quick
            return quick.card(app)
        from . import clock
        return clock.calendar(app)
    except Exception as e:
        print("kiteshell.statusbar: %s: %s" % (type(e).__name__, e), flush=True)
        return None
