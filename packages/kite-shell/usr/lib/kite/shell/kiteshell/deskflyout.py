"""The taskbar's desktops flyout, as in Windows 11.

Resting the pointer on the taskbar's Task view button for SHOW_MS shows a
small card above the button with every desktop (kiteshell/taskview.py's
Card: a picture of the desktop as Task view shows it, its name, the current
one marked with the accent, a close button on the card under the pointer) and
"New desktop" at the end, as in Task view.

* A click on a desktop goes there and the flyout goes (vswitch slides).
* "New desktop" adds one, as Task view's does (no switch), and the flyout
  shows it at once.
* It goes when the pointer has been off both the button and the card for
  GRACE_MS (time to move from one to the other), at once on any press on
  the taskbar (a click on the button still opens Task view), and when Task
  view opens. It does not show while Task view is open.

Battery: nothing of it exists while it is hidden: no window, no pictures,
no listener, no timer. The window is made when it shows and destroyed when
it goes; the desktops' pictures are asked of the compositor once as it
shows (kite-overview/desktop-picture, one call per desktop) and again
only when the desktops change while it is up (a desktop added or closed,
a switch). The two timers are one-shot and started only by the pointer
crossing the button or the card.
"""
import gi
gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from . import desktops, taskview  # noqa: E402

SHOW_MS = 400            # resting on the button this long (as the taskbar's previews)
GRACE_MS = 300           # off the button and the card this long: it goes
LARGEST = 160            # px: the widest a desktop's picture is here
GAP = 8                  # between the card and the bar, and the screen's edges
TIP = "Task view"

_shown = None            # the flyout on screen, if any


def hide_all():
    """Task view is opening (or something else wants the screen): the
    flyout goes."""
    if _shown is not None:
        _shown.hide()


def card_left(centre, window_width, monitor_width, shadow=taskview.SHADOW, gap=GAP):
    """The window's left margin: the card (WINDOW_WIDTH less its clear
    shadow margin on each side) centred on CENTRE, kept GAP away from the
    screen's edges."""
    card = max(1, window_width - 2 * shadow)
    x = int(round(centre - card / 2.0))
    x = max(gap, min(x, monitor_width - card - gap))
    return x - shadow


class Hover:
    """When the flyout shows and goes, from the pointer alone. SHOW and HIDE
    are called to do it (SHOW returns whether it showed); ADD and REMOVE
    are GLib.timeout_add and GLib.source_remove (stand-ins in the tests).
    One timer at most, and only while the pointer is moving between things."""

    def __init__(self, show, hide, add, remove):
        self.show, self.hide = show, hide
        self.add, self.remove = add, remove
        self.on_button = False
        self.on_card = False
        self.shown = False
        self.blocked = False         # a press on the button: not again until the pointer leaves it
        self.due = 0

    def cancel(self):
        if self.due:
            self.remove(self.due)
            self.due = 0

    def enter_button(self):
        self.on_button = True
        self.cancel()
        if not self.shown and not self.blocked:
            self.due = self.add(SHOW_MS, self.fire_show)

    def leave_button(self):
        self.on_button = False
        self.blocked = False
        self.cancel()
        if self.shown and not self.on_card:
            self.due = self.add(GRACE_MS, self.fire_hide)

    def enter_card(self):
        self.on_card = True
        self.cancel()

    def leave_card(self):
        self.on_card = False
        self.cancel()
        if self.shown and not self.on_button:
            self.due = self.add(GRACE_MS, self.fire_hide)

    def pressed(self):
        """Any press on the taskbar: the flyout goes at once."""
        self.cancel()
        self.blocked = self.on_button
        if self.shown:
            self.hide()

    def fire_show(self):
        self.due = 0
        if self.on_button and not self.shown and not self.blocked:
            self.shown = bool(self.show())
        return False

    def fire_hide(self):
        self.due = 0
        if self.shown and not (self.on_button or self.on_card):
            self.hide()
        return False

    def gone(self):
        """The flyout has gone (by any way)."""
        self.shown = False
        self.on_card = False
        self.cancel()


class Flyout:
    """The flyout of one Task view button (kiteshell/panel.py makes it)."""

    def __init__(self, app, button):
        self.app = app
        self.button = button
        self.model = desktops.get()
        self.window = None
        self.row = None
        self.cards = []
        self.hover = Hover(self.show, self.hide, GLib.timeout_add, GLib.source_remove)
        # What taskview.Card reads from its "view".
        self.thumb = (LARGEST, 90)
        self.current = 0
        self.placed = []
        self.pictures_of = {}
        self.pictures = {}
        self.plugin = set()
        self.out_w, self.out_h = 1366, 768
        self.tip_due = False               # the tooltip comes back once the pointer leaves the button
        button.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        button.connect("enter-notify-event", self.on_button_crossing, True)
        button.connect("leave-notify-event", self.on_button_crossing, False)

    # ---- the pointer ----
    def on_button_crossing(self, _button, event, entering):
        if event.detail == Gdk.NotifyType.INFERIOR:
            return False
        if entering:
            from .taskbar import from_touch
            if from_touch(event):
                return False                     # a finger: no flyout (the tap opens Task view)
            self.hover.enter_button()
        else:
            self.hover.leave_button()
            # Not on the crossing a press's grab makes, nor while Task view
            # is open (the tooltip would pop up over it).
            view = self.task_view()
            if (self.tip_due and getattr(event, "mode", Gdk.CrossingMode.NORMAL) == Gdk.CrossingMode.NORMAL
                    and not (view is not None and view.open)):
                self.tip_due = False
                self.button.set_tooltip_text(TIP)
        return False

    def on_card_crossing(self, _window, event, entering):
        if entering:
            self.hover.enter_card()
        elif event.detail != Gdk.NotifyType.INFERIOR:      # not onto a card inside it
            self.hover.leave_card()
        return False

    def pressed(self):
        """The taskbar calls this for every press on it."""
        self.hover.pressed()

    # ---- showing and going ----
    def task_view(self):
        parts = getattr(self.app, "parts", None) or {}
        return parts.get("taskview")

    def show(self):
        global _shown
        view = self.task_view()
        if view is not None and view.open:
            return False
        if self.button.get_window() is None or not self.button.get_mapped():
            return False
        if _shown is not None and _shown is not self:
            _shown.hide()
        self.model.reload()                # another program may have changed the desktops
        self.plugin = taskview.plugin_calls()
        self.build()
        self.refresh()
        self.window.show()
        _shown = self
        self.model.connect(self.on_model_changed)
        from . import autohide
        autohide.hold("flyout", True)
        # No tooltip over its own flyout (as the panel's pop-ups).
        self.tip_due = False
        self.button.set_tooltip_text(None)
        self.button.trigger_tooltip_query()
        return True

    def hide(self):
        global _shown
        if _shown is self:
            _shown = None
        self.model.disconnect(self.on_model_changed)
        if self.window is not None:
            # Off the screen now; destroyed once the click that hid it (a
            # card's own release, maybe) is over.
            win = self.window
            win.hide()
            GLib.idle_add(lambda: win.destroy() and False)
        self.window = self.row = None
        self.cards = []
        self.pictures_of = {}
        self.pictures = {}
        self.placed = []
        from . import autohide
        autohide.hold("flyout", False)
        # Not back while the pointer is still on the button: it would pop
        # up over Task view after a click, or right after the flyout.
        on_button = self.hover.on_button
        self.hover.gone()
        if on_button:
            self.tip_due = True
        else:
            self.button.set_tooltip_text(TIP)

    def build(self):
        taskview.load_css()
        self.window = taskview.layer_window("KiteOS desktops flyout", "kite-taskview", layer="TOP",
                                            anchors=("BOTTOM", "LEFT"))
        self.window.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.window.connect("enter-notify-event", self.on_card_crossing, True)
        self.window.connect("leave-notify-event", self.on_card_crossing, False)
        self.row = Gtk.Box(spacing=12, margin=taskview.SHADOW)
        self.row.get_style_context().add_class("tv-strip")
        self.row.get_style_context().add_class("tv-flyout")
        self.window.add(self.row)
        self.row.connect("size-allocate", taskview.input_to_card, self.window)
        self.row.show()

    def refresh(self):
        """The cards again: the desktops, their pictures, the place."""
        if self.window is None:
            return
        info = self.model.focused_output()
        geo = info.get("geometry") or {}
        self.out_w, self.out_h = geo.get("width") or self.out_w, geo.get("height") or self.out_h
        self.current = (info.get("workspace") or {}).get("x", 0)
        count = self.model.count
        has_new = count < desktops.MAX_DESKTOPS
        self.thumb = taskview.thumb_size(self.out_w, self.out_h, count, has_new, largest=LARGEST)
        self.pictures_of = taskview.desktop_pictures(self.model, self.thumb, self.button.get_scale_factor(),
                                                     self.plugin)
        # Without the compositor's pictures the cards draw boxes where the windows are.
        self.placed = [] if self.pictures_of else self.model.placed_views()
        for child in self.row.get_children():
            child.destroy()
        self.cards = []
        for i, name in enumerate(self.model.names()):
            card = taskview.Card(self, i, name)
            self.cards.append(card)
            self.row.pack_start(card.root, False, False, 0)
        if has_new:
            self.row.pack_start(taskview.new_desktop_card(self.thumb, self.on_new_desktop), False, False, 0)
        self.row.show_all()
        self.place()

    def place(self):
        """Above the bar, centred on the button, on the button's screen."""
        from gi.repository import GtkLayerShell as L
        from . import autohide
        display = Gdk.Display.get_default()
        monitor = display.get_monitor_at_window(self.button.get_window()) if display else None
        top = self.button.get_toplevel()
        spot = self.button.translate_coordinates(top, 0, 0) or (0, 0)
        centre = spot[0] + self.button.get_allocated_width() / 2.0
        width = monitor.get_geometry().width if monitor is not None else self.out_w
        window_width = self.window.get_preferred_width()[1]
        if L.is_supported() and L.is_layer_window(self.window):
            if monitor is not None:
                L.set_monitor(self.window, monitor)
            L.set_margin(self.window, L.Edge.LEFT, card_left(centre, window_width, width))
            L.set_margin(self.window, L.Edge.BOTTOM, GAP - taskview.SHADOW + autohide.room())
        self.window.resize(1, 1)

    def on_model_changed(self):
        if self.window is not None:
            self.refresh()

    # ---- what taskview.Card asks of its view ----
    def wallpaper(self, w, h):
        return taskview.wallpaper_picture(self.pictures, w, h)

    def on_card_click(self, index):
        view = self.task_view()
        self.hide()
        if view is not None:
            view.go_to(index)
        elif index != self.model.current():
            self.model.switch(index)

    def on_new_desktop(self):
        if self.model.add() is None:
            # at the most already: as Task view, not without a word (A3-22)
            view = self.task_view()
            if view is not None:
                view.show_osd(-1, text="%d desktops at most" % desktops.MAX_DESKTOPS)
        return True

    def on_close_desktop(self, index):
        self.model.close(index)            # its listener draws the flyout again
