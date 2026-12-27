"""Touch-screen helpers shared by KiteOS Files, the desktop icons and the
lists whose items open with a double click.

The touch rule (owner, 2026-12-07), for a finger on a touch screen only; a
mouse, a touchpad and a pen work exactly as before:

1. A quick tap (lifted before HOLD_MS without moving past SLOP_PX) on an
   item that is not selected selects it, on the LIFT. Nothing opens. A
   finger that rests on such an item for HOLD_MS selects it too (when the
   hold completes), and only selects it: no grab, no flash, no drag.
2. A quick tap on an item that IS selected opens it. So a quick double tap
   still opens (the first tap selects, the second opens), with no time
   limit between the two taps and no 5 px limit on where the second lands.
3. Drag and drop, the same everywhere in KiteOS (owner, the same day), is
   the SECOND step of a sequence, never a shortcut: first a quick tap
   selects the item, then touch and HOLD that (now selected) item for
   HOLD_MS without moving past SLOP_PX to grab it (it flashes), then move
   past drag_px() to drag it; lifting drops. Moving before the hold is
   never a drag: the view scrolls (Files) or nothing happens (an icon on
   the desktop); on a bare background the rubber band, as before.
4. Held and lifted without passing drag_px(): the right-click menu.
5. A touch the system takes back (the compositor's edge swipe, its held
   lift that becomes a right click: wl_touch.cancel, GDK's touch cancel)
   never selects, opens or drags, and leaves no rubber band or highlight
   behind (owner: "don't trigger select on the desktop while swiping from
   the edge"). Nothing is selected on a finger's press for that reason:
   the edge swipe starts as an ordinary touch-down on whatever is under it.

TapToOpen below is that state machine; attach() wires the taps to a
GtkListBox, GtkFlowBox or GtkTreeView, hold_gate() keeps a widget's own GTK
drag source (drag_source_set, a model drag source) from starting a drag
from a finger until the rule says DRAG, and Files and the desktop drive
TapToOpen from their own handlers. GTK never sees a finger's press on an
item (it would select, or arm a drag, on the press): the views select on
the lift themselves, and hold_gate hands GTK the press only once the rule
says DRAG. GTK's own double-click activation must not fire for a finger as
well: touch_now() tells an activation handler that the event behind it
came from a finger, so it can leave the opening to the rule.

Cancelled touches (watch_cancels(), installed by every TapToOpen and every
kiteui.Window): GTK 3 gives a widget that got a finger's press nothing when
that touch is cancelled (no release: its press stays down, as found on the
Fujitsu, 2026-12-07: a GtkListBox, Files' side bar, then activated the row
of the cancelled touch on the next tap, and a stale press started a drag
from the next finger's first motion). So every touch cancel in the program
ends every TapToOpen's touch (on_cancel) and gives the widget that got the
press a touch cancel of its own that its gestures do understand, and takes
the pressed look off it.

The menu is the compositor's: kite-touchpad (Touchscreen mode, on every
computer with a touch screen) marks one finger held still (SLOP_PX) for
HOLD_MS as held; when a held finger lifts without having moved past the
slop, it cancels the app's touch (the app gets no lift) and sends a right
click through its virtual pointer; a held finger that moves past the slop is
left with the app, which starts the drag. The app sees the hold itself, to
show it (the grabbed flash, below): a one-shot timer of HOLD_MS started by a
finger's press on an item (TapToOpen with on_hold), cancelled by the lift,
a right click, a move past the slop, a new press or cancel(); when it fires
with the finger still within the slop the item is HELD. The first motion
event at least HOLD_MS after the press, with the finger still within the
slop, is the hold too (the fallback, should the timer be late). Relying on the compositor for the menu
means one menu, opened the same way everywhere (also in apps that know
nothing of this), by the same right-click code as a mouse (a right click on
an item that is not selected selects it). The app only makes sure a held
touch never counts as a tap (a lift HOLD_MS or later after the press is not
a tap; a lift with no time, GDK_CURRENT_TIME, is not either) and opens no
menu of its own, so there is never a second menu.

The drag threshold: GTK starts a drag (or the rubber band) after
gtk-dnd-drag-threshold, 8 px; a held finger drags after DRAG_MM instead (at
least DRAG_MIN_PX, above the compositor's 14 px slop, so a held finger that
wobbles stays held). The numbers: HOLD_MS 500 ms, SLOP_PX 14 px, drag_px()
4 mm by the screen's real size (21 px on the Chromebook's 11.6 inch panel),
never under 16 px.

The grabbed flash (owner, 2026-12-07: "give a flashing effect when the
item is already grabbed"): the moment the hold completes, the item under the
finger flashes, its highlight brightening to the accent colour and back
twice within FLASH_MS (350 ms), then keeps a subtle grabbed look (GRABBED)
until the finger lifts, the right click comes or the drag starts. With
Reduce motion on (reduce_motion()) there is no blinking: the grabbed look
at once. GrabFlash keeps the time and says how strong the highlight is
(level()); each view draws it its own way (Files' grid in its highlight
cell, List and Details and Preview's thumbnails with paint_grab() over the
item, the desktop in its own drawing, title tabs with the CSS class
"grabbed"). A mouse, a touchpad and a pen never start it. The drag picture
never shows it: the flash ends (on_unhold) before the drag begins.

And the round tick box of selection mode (Files' Select button, the
desktop's Select): paint_tick(). In selection mode a tap ticks or unticks,
as before; the rule above is not used there.

Battery: nothing runs at rest. A few comparisons per press, only for touch
presses; while a finger is down on an item of a view that shows the hold,
one 500 ms one-shot timer (gone at the lift); once it fires, a 16 ms redraw
timer for the 350 ms of the flash (about 22 redraws of one item), then
nothing until the lift. Reduce motion: no redraw timer at all. The cancel
watch is two GObject emission hooks (touch-event, button-press-event and
button-release-event): a type check per emission, only while something is
touched or clicked; nothing at rest.
"""
import collections
import math
import os
import weakref

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

import kiteglide  # noqa: E402,F401  (in this folder: a finger's flick glides on as on a phone)

FINGER_MM = 6.0           # half of this round an icon still means it (Files' _near)
DRAG_MM = 4.0             # a finger moves this far before a drag starts
DRAG_MIN_PX = 16          # ... and never less (the compositor's long-press slop is 14 px)
HOLD_MS = 500             # the compositor's hold (kite-touchpad longpress_t.delay_ms): a touch
                          # held still this long grabs (drag) or is the right click, never a tap
LONG_MS = HOLD_MS
SLOP_PX = 14.0            # ... "still": within this (kite-touchpad longpress_t.slop, straight line)
FLASH_MS = 350            # the grabbed flash: two pulses in this long (owner, 2026-12-07)
FLASH_PULSES = 2
FLASH_FRAME_MS = 16       # ... redrawn this often while it flashes (and only then)
GRABBED = 0.35            # how strong the grabbed look is after the flash (0 none, 1 the peak)
FALLBACK_PX_PER_MM = 5.0  # logical px per mm when the screen gives no size (a 13 to 14 inch laptop)
FINGER_PX_RANGE = (16, 64)

# What a touch turned out to be (TapToOpen).
NONE = None
SELECT = "select"         # a quick tap on an item that was not selected: select it (on the lift)
OPEN = "open"             # a tap on a selected item: open it
DRAG = "drag"             # a held item was moved past the drag threshold: start the drag
MENU = "menu"             # a right click (the compositor's, for a held finger) ended the touch

_TOUCH_TYPES = None


def _touch_types():
    global _TOUCH_TYPES
    if _TOUCH_TYPES is None:
        E = Gdk.EventType
        _TOUCH_TYPES = (E.TOUCH_BEGIN, E.TOUCH_UPDATE, E.TOUCH_END, E.TOUCH_CANCEL)
    return _TOUCH_TYPES


def touch_crossing(event):
    """True for an enter or leave that GDK made from a finger (mode
    TOUCH_BEGIN / TOUCH_END, or its source device is the touch screen): hover
    looks must not follow it (owner, 2026-12-07: no hover from touch)."""
    try:
        if event.mode in (Gdk.CrossingMode.TOUCH_BEGIN, Gdk.CrossingMode.TOUCH_END):
            return True
    except AttributeError:
        pass
    return is_touch(event)


def pointer_gone(event):
    """True when, after a leave, the pointer lies over no window of this
    program any more: the compositor gave it to another window, or to
    KiteOS's touch shield (kite-touch takes the mouse pointer's focus off
    everything after a finger, so nothing hovers; that leave comes from the
    mouse, mode NORMAL, and get_pointer() still reads the spot inside the
    widget where the mouse was left). A leave GDK makes inside the program,
    for a child window that moved under a pointer that stayed, leaves the
    pointer over one of its windows, so this is False for it."""
    try:
        device = event.get_device()
        if device is None:
            return False
        window = device.get_window_at_position()[0]
    except (AttributeError, TypeError, ValueError, IndexError):
        return False
    return window is None


def is_touch(event):
    """True for a press, motion or release made by a finger on a touch
    screen: a touch event, or the button event GDK or GTK makes from one
    (its source device is the touch screen). A pen, a mouse, a touchpad and
    kite-touchpad's virtual pointer (Touchpad mode, the long-press right
    click) are not touch."""
    if event is None:
        return False
    try:
        if event.type in _touch_types():
            return True
    except AttributeError:
        pass
    try:
        device = event.get_source_device()
    except (AttributeError, TypeError):
        device = None
    if device is None:
        return False
    try:
        return device.get_source() == Gdk.InputSource.TOUCHSCREEN
    except (AttributeError, TypeError):
        return False


def physical(width_px, height_px, width_mm, height_mm):
    """(px per mm across, px per mm down) when a screen reports a plausible
    size (40 to 600 dpi), else None (as the on-screen keyboard's
    oskmodel.physical)."""
    try:
        if width_mm and height_mm and width_mm > 0 and height_mm > 0:
            px_x, px_y = width_px / float(width_mm), height_px / float(height_mm)
            if 40 / 25.4 <= px_x <= 600 / 25.4 and 40 / 25.4 <= px_y <= 600 / 25.4:
                return px_x, px_y
    except (TypeError, ZeroDivisionError):
        pass
    return None


def px_per_mm(widget=None):
    """Logical (event) pixels per millimetre on the screen WIDGET is on, or
    the main screen. A monitor's geometry is in logical pixels, the unit of
    event coordinates, so a scaled screen is counted right."""
    try:
        display = Gdk.Display.get_default()
        monitor = None
        window = widget.get_toplevel().get_window() if widget is not None else None
        if window is not None and window.get_window_type() == Gdk.WindowType.OFFSCREEN:
            window = None             # off screen (tests, previews): on no monitor
        if display is not None and window is not None:
            monitor = display.get_monitor_at_window(window)
        if monitor is None and display is not None:
            monitor = display.get_primary_monitor() or (display.get_monitor(0) if display.get_n_monitors() else None)
        if monitor is not None:
            g = monitor.get_geometry()
            found = physical(g.width, g.height, monitor.get_width_mm(), monitor.get_height_mm())
            if found:
                return (found[0] + found[1]) / 2.0
    except (AttributeError, TypeError):
        pass
    return FALLBACK_PX_PER_MM


def finger_px(widget=None, ppmm=None):
    """How far apart (each way, logical px) two taps may be and still be one
    place: FINGER_MM on this screen, held to FINGER_PX_RANGE."""
    ppmm = ppmm or px_per_mm(widget)
    low, high = FINGER_PX_RANGE
    return int(max(low, min(high, round(FINGER_MM * ppmm))))


def drag_px(widget=None, ppmm=None):
    """How far a finger moves before a drag starts (logical px)."""
    ppmm = ppmm or px_per_mm(widget)
    mouse = 8
    try:
        settings = widget.get_settings() if widget is not None else Gtk.Settings.get_default()
        mouse = settings.get_property("gtk-dnd-drag-threshold")
    except (AttributeError, TypeError):
        pass
    return int(max(mouse, DRAG_MIN_PX, round(DRAG_MM * ppmm)))


def beyond_drag(widget, x0, y0, x, y, touch):
    """True once a press at X0, Y0 that is now at X, Y has moved far enough to
    start a drag: GTK's threshold for a mouse, drag_px() for a finger."""
    if not touch:
        if widget is not None:
            return widget.drag_check_threshold(int(x0), int(y0), int(x), int(y))
        return max(abs(x - x0), abs(y - y0)) > 8
    return max(abs(x - x0), abs(y - y0)) > drag_px(widget)


def still_down(there, then, late=lambda: None):
    """THEN() if THERE() still says that the finger is down after everything the compositor knows was heard, else LATE().

    A long press is a timer in the program: the finger came, and for so long nothing was heard. The lift may be
    known already and only not here yet, when the compositor or the program was busy for half a second: a short
    tap opened a menu, and Backspace took more than was asked. So the compositor is asked for all it has when the
    timer is over: two round trips for each long press, nothing else."""
    display = Gdk.Display.get_default()
    if display is None:                         # (tests without a screen)
        return then() if there() else late()
    for _twice in range(2):                     # a lift the compositor reads in the round of the first answer
        display.sync()

    def sure():
        then() if there() else late()
        return False
    # after the events that are waiting (GDK's have the default priority), before anything is drawn
    GLib.idle_add(sure, priority=GLib.PRIORITY_DEFAULT + 1)


def long_press(gesture, then):
    """THEN(x, y) for a Gtk.GestureLongPress that is one."""
    def pressed(g, x, y):
        finger = g.get_last_updated_sequence()
        still_down(lambda: g.is_active() and g.handles_sequence(finger), lambda: then(x, y))
    gesture.connect("pressed", pressed)


class TapToOpen:
    """The touch rule (see the top) for one view, as a state machine with no
    GTK in it (the GTK-facing helpers below and the views feed it).

    States:
      IDLE      no finger down, or its touch is decided and over
      PASSIVE   a finger is down on no item (or a press with Ctrl or Shift):
                the view does what it always did (the rubber band)
      SELECTING a finger is down on an item that was NOT selected: a quick
                tap selects it (release() says SELECT), a hold selects it
                (ON_SELECT, when the hold completes) and nothing more: it is
                never grabbed, never dragged, never opened
      PENDING   a finger is down on an item that WAS selected, still, before
                HOLD_MS
      HELD      ... and has been held still for HOLD_MS: the item is grabbed
      MOVED     the finger moved past SLOP_PX before the hold (or on an
                item that was not selected): a scroll (or nothing); never a
                drag, never a tap
      DRAGGING  the held finger moved past the drag threshold: the drag

    press(item, selected, x, y, time_ms, threshold): the finger is down.
    Nothing is decided yet (NONE): a view selects nothing on a finger's
    press (an edge swipe starts as one, and is then cancelled).
    motion(x, y, time_ms): DRAG once, when a HELD finger has moved past the
    threshold (each way, as GTK measures a drag) from where it went down.
    release(x, y, time_ms): for a quick tap (lifted before HOLD_MS within
    SLOP_PX) SELECT on an item that was not selected (unless the hold has
    selected it already), OPEN on one that was; else NONE. IDLE after.
    The answer is kept in `last` until the next press.
    secondary(): a right click (a mouse's, or the compositor's for a held
    finger): MENU when a touch was under way, which is then over; the
    caller shows the menu as for any right click.
    cancel() / reset(): forget the touch (a mouse press, a drag that ended,
    selection mode).
    cancelled(): the system took the touch back (a touch cancel: an edge
    swipe, the compositor's held lift): forgotten, and ON_CANCEL runs when
    a touch was under way, so the view can take back what it showed.
    other_finger(): a second finger came down: no hold, no tap (as the
    compositor's long press). GTK 3 tells a widget without touch events of
    the first finger only, so today no view calls it; a second finger is
    then seen as the first one moving past the slop, or as the lift.

    ON_HOLD(item) and ON_UNHOLD(item), when given, show the hold (the
    grabbed flash) of a SELECTED item: its press starts a one-shot timer of
    HOLD_MS (TIMEOUT_ADD / SOURCE_REMOVE, GLib's by default; tests give
    their own); it is stopped by the lift, a move past the slop, a second
    finger, a new press, a right click, cancel() or cancelled(). When it
    fires on a finger still within the slop (PENDING), the state becomes
    HELD and ON_HOLD runs, the same as when a motion event finds the hold
    first. ON_UNHOLD runs once when a HELD touch ends any way: the drag
    (before motion() returns DRAG, so the drag picture is drawn without it),
    the lift, the right click, a new press, cancel(). Without ON_HOLD no
    timer is started for a selected item. ON_SELECT(item), when given, is
    the same timer for an item that was NOT selected: the hold selects it
    (once); without ON_SELECT a hold on such an item selects nothing."""

    IDLE, PASSIVE, SELECTING, PENDING, HELD, MOVED, DRAGGING = (
        "idle", "passive", "selecting", "pending", "held", "moved", "dragging")

    def __init__(self, on_hold=None, on_unhold=None, timeout_add=None, source_remove=None,
                 on_select=None, on_cancel=None):
        self.on_hold, self.on_unhold = on_hold, on_unhold
        self.on_select, self.on_cancel = on_select, on_cancel
        self._timeout_add, self._source_remove = timeout_add, source_remove
        self._timer = 0
        self.state = self.IDLE
        self.last = NONE
        self.reset()
        _LIVE.add(self)
        watch_cancels()

    def reset(self):
        self._stop_timer()
        held, item = self.state == self.HELD, getattr(self, "item", None)
        self.state = self.IDLE
        self.item = None
        self.selected = False
        self.chosen = False            # the hold has selected an item that was not selected
        self.x0 = self.y0 = 0.0
        self.t0 = 0
        self.threshold = DRAG_MIN_PX
        if held:
            self._unheld(item)

    cancel = reset

    def cancelled(self):
        """The system took the finger's touch back (a touch cancel)."""
        was = self.active
        self.reset()
        self.last = NONE
        if was and self.on_cancel is not None:
            self.on_cancel()
        return was

    # -- the hold timer (only while a finger is down on an item, and only
    #    with on_hold for a selected one, on_select for one that was not)
    @property
    def timing(self):
        """The hold timer is running."""
        return bool(self._timer)

    def _start_timer(self):
        self._stop_timer()
        add = self._timeout_add or GLib.timeout_add
        self._timer = add(HOLD_MS, self._timer_fired) or 0

    def _stop_timer(self):
        timer, self._timer = self._timer, 0
        if timer:
            (self._source_remove or GLib.source_remove)(timer)

    def _timer_fired(self, *_):
        self._timer = 0
        if self._timeout_add is None:       # (a test's own clock is never late)
            t0 = self.t0
            still_down(lambda: self.t0 == t0 and self.state in (self.PENDING, self.SELECTING), self._held)
        else:
            self._held()
        return False

    def _held(self):
        if self.state == self.PENDING:
            self._grab()
        elif self.state == self.SELECTING:
            self._choose()

    def _grab(self):
        """A finger has been held still on a selected item for HOLD_MS: it
        is grabbed."""
        self._stop_timer()
        self.state = self.HELD
        if self.on_hold is not None:
            self.on_hold(self.item)

    def _choose(self):
        """A finger has rested on an item that was not selected for HOLD_MS:
        the hold selects it, and that is all it does."""
        self._stop_timer()
        if self.chosen or self.on_select is None:
            return
        self.chosen = True
        self.on_select(self.item)

    def _unheld(self, item):
        if self.on_unhold is not None:
            self.on_unhold(item)

    def other_finger(self):
        self._stop_timer()
        if self.state in (self.PENDING, self.SELECTING):
            self.state = self.MOVED

    @property
    def grabbing(self):
        """A finger is on an item and nothing is decided yet (SELECTING,
        PENDING or HELD)."""
        return self.state in (self.SELECTING, self.PENDING, self.HELD)

    @property
    def armed(self):
        """... and that item was selected when the finger went down (PENDING
        or HELD)."""
        return self.state in (self.PENDING, self.HELD)

    @property
    def active(self):
        """A finger's touch is under way (pressed and not yet lifted)."""
        return self.state != self.IDLE

    def press(self, item, selected, x, y, time_ms, threshold=DRAG_MIN_PX, hold=True):
        """HOLD=False: no hold timer (selection mode, where a hold does
        nothing but the compositor's right click)."""
        self.reset()
        self.last = NONE
        self.x0, self.y0, self.t0 = float(x), float(y), time_ms
        self.threshold = threshold
        if item is None:
            self.state = self.PASSIVE
            return NONE
        self.item, self.selected = item, bool(selected)
        if selected:
            self.state = self.PENDING
            if self.on_hold is not None and hold:
                self._start_timer()
        else:
            self.state = self.SELECTING
            if self.on_select is not None and hold:
                self._start_timer()
        return NONE

    def moved(self, x, y):
        """Past the drag threshold (each way, as GTK measures a drag)."""
        return max(abs(x - self.x0), abs(y - self.y0)) > self.threshold

    def strayed(self, x, y):
        """Past the compositor's slop (a straight line, as it measures)."""
        return math.hypot(x - self.x0, y - self.y0) > SLOP_PX

    def _held_for(self, time_ms):
        return bool(time_ms) and time_ms - self.t0 >= HOLD_MS

    def motion(self, x, y, time_ms):
        if self.state == self.SELECTING:
            if self._held_for(time_ms) and not self.chosen and self.on_select is not None:
                self._choose()             # it rested until now: selected (the timer's fallback)
            if self.strayed(x, y):
                self._stop_timer()
                self.state = self.MOVED    # never a drag, never a tap
            return NONE
        if self.state == self.PENDING:
            if self._held_for(time_ms):
                self._grab()               # it stayed still until now: grabbed (the timer's fallback)
            elif self.strayed(x, y):
                self._stop_timer()
                self.state = self.MOVED    # moved before the hold: never a drag
                return NONE
        if self.state == self.HELD and self.moved(x, y):
            self.state = self.DRAGGING
            self._unheld(self.item)        # the flash ends before the drag picture is made
            return DRAG
        return NONE

    def release(self, x, y, time_ms, long_ms=HOLD_MS):
        self._stop_timer()
        state = self.state
        dt = (time_ms or 0) - self.t0
        quick = bool(time_ms) and 0 <= dt < long_ms
        self.state = self.IDLE
        if state == self.HELD:
            self._unheld(self.item)
        result = NONE
        if quick and not self.strayed(x, y):
            if state == self.PENDING and self.selected:
                result = OPEN
            elif state == self.SELECTING and not self.chosen:
                result = SELECT
        self.last = result
        return result

    def secondary(self):
        was = self.active
        self.reset()
        self.last = NONE
        return MENU if was else NONE


# Every TapToOpen there is (weakly), so a touch cancel anywhere in the
# program ends the touch of each (TapToOpen.cancelled).
_LIVE = weakref.WeakSet()
_WATCH = {"on": False, "target": None, "heal": 0}


def _heal(target):
    """A finger's touch that reached TARGET (widget, event window, device,
    source device) was cancelled: give the widget a touch cancel its own
    gestures follow (GTK 3 turned the finger into a button press for them,
    and passes a cancel of a pointer-emulating touch on to nobody), a leave
    (so its hover look goes), and take the pressed look (:active) off it and
    what it holds."""
    _WATCH["heal"] = 0
    widget, window, device, source = target[:4]
    try:
        if window is None or window.is_destroyed() or not widget.get_realized():
            return False
        ev = Gdk.Event.new(Gdk.EventType.TOUCH_CANCEL)
        ev.touch.window = window
        ev.touch.send_event = 1           # ours: the watch below leaves it alone
        ev.touch.emulating_pointer = False
        ev.touch.time = Gdk.CURRENT_TIME
        if device is not None:
            ev.set_device(device)
        if source is not None:
            ev.set_source_device(source)
        Gtk.main_do_event(ev)
        # and a leave: a button that the finger's enter lit keeps its hover
        # look until it is told the pointer went (owner, 2026-12-10: the
        # tab pills stayed lit after a held touch the compositor took back)
        leave = Gdk.Event.new(Gdk.EventType.LEAVE_NOTIFY)
        leave.crossing.window = window
        leave.crossing.send_event = 1
        leave.crossing.mode = Gdk.CrossingMode.TOUCH_END
        leave.crossing.detail = Gdk.NotifyType.ANCESTOR
        leave.crossing.time = Gdk.CURRENT_TIME
        leave.crossing.x = leave.crossing.y = -1.0
        if device is not None:
            leave.set_device(device)
        if source is not None:
            leave.set_source_device(source)
        Gtk.main_do_event(leave)
        _unpress(widget)
    except (AttributeError, TypeError, ValueError):
        pass
    return False


def _unpress(widget, limit=400):
    """Row after row before what is in them: in a list of 200 the pressed one
    was past the limit and stayed grey while the list scrolled."""
    todo, seen = collections.deque([widget]), 0
    while todo and seen < limit:
        w = todo.popleft()
        seen += 1
        try:
            if w.get_state_flags() & Gtk.StateFlags.ACTIVE:
                w.unset_state_flags(Gtk.StateFlags.ACTIVE)
            if isinstance(w, Gtk.Container):
                todo.extend(w.get_children())
        except (AttributeError, TypeError):
            pass


def _cancel_taps():
    for tap in list(_LIVE):
        try:
            tap.cancelled()
        except Exception:           # one view's trouble must not keep the others from it
            import traceback
            traceback.print_exc()


def _watch_hook(widget, event, *_args):
    """The emission hook of touch-event, button-press-event and
    button-release-event (every widget, every emission along the way up):
    remembers which widget a finger's press reached first, forgets it at the
    lift, and on a touch cancel ends every TapToOpen's touch and heals that
    widget (_heal, at once after this event)."""
    try:
        kind = event.type
        if kind == Gdk.EventType.TOUCH_UPDATE or kind == Gdk.EventType.MOTION_NOTIFY:
            return True
        if kind == Gdk.EventType.TOUCH_CANCEL:
            if getattr(event.touch, "send_event", 0):
                return True                 # our own (_heal)
            target, _WATCH["target"] = _WATCH["target"], None
            if target is not None or any(t.active for t in _LIVE):
                _cancel_taps()
            if target is not None and not _WATCH["heal"]:
                # after GTK has finished with this event, before any other
                _WATCH["heal"] = GLib.idle_add(_heal, target, priority=GLib.PRIORITY_HIGH)
            return True
        if kind == Gdk.EventType.TOUCH_BEGIN or (kind == Gdk.EventType.BUTTON_PRESS and is_touch(event)):
            if not getattr(event.touch if kind == Gdk.EventType.TOUCH_BEGIN else event.button, "send_event", 0):
                # the first emission is on the widget the event is for; the
                # rest go up its parents with the same event (same window,
                # same time), and GTK's button press made from a touch
                # follows its touch-begin
                window, time = event.get_window(), event.get_time()
                current = _WATCH["target"]
                if current is None or current[1] != window or current[4] != time:
                    _WATCH["target"] = (widget, window, event.get_device(), event.get_source_device(), time)
        elif kind == Gdk.EventType.TOUCH_END or (kind == Gdk.EventType.BUTTON_RELEASE and is_touch(event)):
            _WATCH["target"] = None
    except (AttributeError, TypeError, ValueError):
        pass
    return True


def watch_cancels():
    """Install the cancel watch (once per program; see the top)."""
    if _WATCH["on"]:
        return
    _WATCH["on"] = True
    try:
        from gi.repository import GObject
        for name in ("touch-event", "button-press-event", "button-release-event"):
            GObject.add_emission_hook(Gtk.Widget, name, _watch_hook)
    except (AttributeError, TypeError, ValueError, ImportError):
        pass


def pointer_nowhere(event):
    """The pointer of EVENT is over no window of this program just now, though
    a button is down: a pop-up came or went under it. GTK 3 takes the window
    a drag starts from out of that and hands the compositor nothing, which
    ends the whole program ("Error 22 dispatching to Wayland display"): the
    shell went that way when an icon was dragged as Start opened. A drag has
    to wait for the next movement."""
    try:
        device = event.get_device()
        return device is not None and device.get_window_at_position()[0] is None
    except (AttributeError, TypeError):
        return False


def _hold_back(_widget, event):
    return event.type == Gdk.EventType.MOTION_NOTIFY and bool(event.motion.state & Gdk.ModifierType.BUTTON1_MASK) \
        and pointer_nowhere(event)


def safe_drag(widget):
    """Call before WIDGET.drag_source_set(): GTK's own start of a drag then
    does not see a movement over no window ("event" comes before the signals
    it listens to)."""
    widget.connect("event", _hold_back)
    return widget


def current_event():
    """The event GTK is handling now (Gtk.get_current_event), or None."""
    try:
        return Gtk.get_current_event()
    except (AttributeError, TypeError):
        return None


def touch_now():
    """True while GTK handles an event made by a finger: an activation
    signal (row-activated, item-activated, child-activated) GTK emits from a
    finger's double tap is then left to the touch rule, which has already
    opened the item (or deliberately did not). Enter on the keyboard and a
    mouse's double click are not touch, so they activate as before."""
    return is_touch(current_event())


def unless_touch(callback):
    """CALLBACK wrapped for an activation signal: called as before, except
    for an activation made by a finger (touch_now)."""
    def guarded(*args):
        if touch_now():
            return None
        return callback(*args)
    return guarded


def _mods(event):
    try:
        return event.state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK)
    except (AttributeError, TypeError):
        return 0


def select_only(widget, item):
    """Select ITEM alone in WIDGET (a GtkListBox row, a GtkFlowBox child,
    a GtkTreeView or GtkIconView path), as a click on it would."""
    try:
        if isinstance(widget, Gtk.ListBox):
            widget.select_row(item)
        elif isinstance(widget, Gtk.FlowBox):
            widget.unselect_all()
            widget.select_child(item)
        elif isinstance(widget, Gtk.TreeView):
            selection = widget.get_selection()
            selection.unselect_all()
            selection.select_path(item)
            widget.set_cursor(item, None, False)
        elif isinstance(widget, Gtk.IconView):
            widget.unselect_all()
            widget.select_path(item)
            widget.set_cursor(item, None, False)
    except (AttributeError, TypeError, ValueError):
        pass


def attach(widget, item_at, is_selected, activate, tap=None, select=None):
    """The touch rule for a list whose items open with a double click
    (GtkListBox, GtkFlowBox, GtkTreeView with activate-on-single-click off):

    ITEM_AT(x, y) gives the item under a press (None for none), IS_SELECTED(
    item) says whether it is selected, ACTIVATE(item) opens it (what the
    list's activation signal does; connect that signal through
    unless_touch so GTK's own double tap does not open it again), SELECT(
    item) selects it alone (select_only() by default).

    GTK never sees a finger's press on an item (it would select on the
    press, and a cancelled touch, such as the compositor's edge swipe,
    would leave the selection behind and GTK's press down): a quick tap on
    an item that is not selected selects it on the lift, as does a finger
    resting on it for HOLD_MS; a quick tap on a selected item opens it; a
    slide is left to the scrolled window (a list has nothing to drag); a
    held touch is the compositor's right click. A finger on no item, every
    other press (a mouse, a touchpad, a pen, the right click) goes to GTK
    as before and ends any touch under way. Returns the TapToOpen."""
    select = select or (lambda item: select_only(widget, item))
    tap = tap or TapToOpen()
    if tap.on_select is None:
        tap.on_select = select
    seen = {"gtk": False}          # GTK saw the finger's press (no item: its own, as before)

    def pressed(w, event):
        if not is_touch(event):
            tap.cancel()
            return False
        if getattr(event, "button", 1) != 1:
            tap.secondary()
            return False
        if event.type != Gdk.EventType.BUTTON_PRESS:
            return True                       # GTK's own double click: not for a finger
        item = None if _mods(event) else item_at(event.x, event.y)
        tap.press(item, item is not None and bool(is_selected(item)), event.x, event.y, event.time, drag_px(w))
        seen["gtk"] = item is None
        return not seen["gtk"]

    def moved(_w, event):
        if tap.grabbing and is_touch(event):
            tap.motion(event.x, event.y, event.time)   # a list has nothing to drag: only noted
        return False

    def released(_w, event):
        if not is_touch(event) or getattr(event, "button", 1) != 1:
            return False
        item, gtk_saw = tap.item, seen["gtk"]
        seen["gtk"] = True                    # no touch of ours any more: GTK's lifts are its own
        decision = tap.release(event.x, event.y, event.time)
        if decision == OPEN:
            activate(item)
        elif decision == SELECT:
            select(item)
        return not gtk_saw                     # GTK saw no press: it gets no lift either

    widget.connect("button-press-event", pressed)
    widget.connect("motion-notify-event", moved)
    widget.connect("button-release-event", released)
    widget.connect("destroy", lambda *_: tap.cancel())       # no hold timer outlives the widget
    widget.kite_tap = tap
    return tap


def release_far(widget, press):
    """End a press GTK was given for a finger whose touch the system took
    back (a touch cancel: an edge swipe, the compositor's held lift): GTK
    gets its lift, far away, so a rubber band or press it started ends
    (GtkIconView has no gestures, so a synthetic cancel does not reach it;
    the same as Files' _touch_cancelled)."""
    if press is None:
        return
    try:
        release = Gdk.Event.new(Gdk.EventType.BUTTON_RELEASE)
        release.button.window = press.get_window()
        release.button.x = release.button.y = -10000.0
        release.button.button = 1
        release.button.time = press.get_time()
        release.button.state = Gdk.ModifierType.BUTTON1_MASK
        release.set_device(press.get_device())
        release.set_source_device(press.get_source_device())
        widget.event(release)
    except (AttributeError, TypeError, ValueError):
        pass


def hold_gate(widget, item_at=None, tap=None, on_hold=None, on_unhold=None, is_selected=None, select=None,
              activate=None, on_stray=None, on_cancel=None):
    """The touch rule for a widget with its own GTK drag source
    (drag_source_set, or a GtkIconView / GtkTreeView model drag source):
    GTK never sees a finger's press on an item (it would select, and arm
    its drag, on the press). A quick tap on an item that is not selected
    selects it on the lift (SELECT(item)), as does a finger resting on it
    for HOLD_MS (and that is all: no grab, no drag); a quick tap on a
    selected item is ACTIVATE(item), when given. A finger held still on a
    SELECTED item for HOLD_MS grabs it (ON_HOLD, the flash), and once it
    then moves past drag_px() GTK is handed the press and the motion, and
    starts its own drag from that press. A finger that moves past the slop
    first (or on an item that was not selected) never drags: ON_STRAY(item,
    press_event, event) is told once (a title tab moves its window then).
    A mouse, touchpad or pen is not touched.

    For a widget with drag_source_set, call this BEFORE drag_source_set: its
    handlers must run before the drag source's. ITEM_AT(x, y) gives the
    item under a press (None: no item, GTK's as before, such as a rubber
    band); without it the whole widget is one item. IS_SELECTED(item) says
    whether it is selected (without it every item counts as selected, so a
    hold grabs it). ON_HOLD(item) and ON_UNHOLD(item) show the hold (the
    grabbed flash; see TapToOpen): the moment the hold completes, and when
    it ends (the drag, the lift, the right click). ON_CANCEL() runs when
    the system takes the touch back (an edge swipe). Returns the
    TapToOpen."""
    off = []                                   # the scrolled window held off while grabbed
    gate = {"press": None, "gtk": False, "replay": False}

    def back():
        while off:
            off.pop().set_kinetic_scrolling(True)

    def hold_off():
        # grabbed: the scrolled window's finger scrolling is held off, so
        # the slide that follows drags instead of scrolling
        if off:
            return
        scroller = widget.get_parent()
        if isinstance(scroller, Gtk.ScrolledWindow) and scroller.get_kinetic_scrolling():
            scroller.set_kinetic_scrolling(False)
            off.append(scroller)

    def held(item):
        hold_off()
        if on_hold is not None:
            on_hold(item)

    def chosen(item):
        if select is not None:
            select(item)

    def cancelled():
        back()
        press, gate["press"] = gate["press"], None
        if gate["gtk"]:
            gate["gtk"] = False
            release_far(widget, press)         # GTK had this press (empty space): end its rubber band
        if on_cancel is not None:
            on_cancel()

    if tap is None:
        tap = TapToOpen(on_hold=held, on_unhold=on_unhold)
    elif on_hold is not None or on_unhold is not None:
        tap.on_hold, tap.on_unhold = held, on_unhold
    tap.on_select, tap.on_cancel = chosen, cancelled

    def pressed(w, event):
        if gate["replay"]:
            return False                       # the press handed to GTK for the drag
        back()
        if not is_touch(event):
            tap.cancel()
            gate["press"] = None
            return False
        if getattr(event, "button", 1) != 1:
            tap.secondary()
            gate["press"] = None
            return False
        if event.type != Gdk.EventType.BUTTON_PRESS:
            return False
        item = item_at(event.x, event.y) if item_at is not None else w
        if _mods(event):
            item = None
        selected = item is not None and (is_selected is None or bool(is_selected(item)))
        tap.press(item, selected, event.x, event.y, event.time, drag_px(w))
        gate["press"], gate["gtk"] = event.copy(), item is None
        if item is not None and w.get_can_focus():
            w.grab_focus()                     # as GTK's own press would have
        return item is not None                # GTK sees no finger's press on an item

    def moved(w, event):
        if not is_touch(event) or tap.state in (tap.IDLE, tap.PASSIVE):
            return False
        before = tap.state
        decision = tap.motion(event.x, event.y, event.time)
        if tap.state == tap.MOVED and before != tap.MOVED and on_stray is not None:
            on_stray(tap.item, gate["press"], event)
        if tap.state == tap.HELD:
            hold_off()
        if decision == DRAG and gate["press"] is not None and not gate["gtk"]:
            # GTK starts its own drag from the press, now that the rule says
            # so: it gets the press, then this motion
            gate["replay"], gate["gtk"] = True, True
            try:
                w.event(gate["press"])
            finally:
                gate["replay"] = False
        return tap.state != tap.DRAGGING       # GTK sees it only once it is a drag

    def released(_w, event):
        back()
        if not is_touch(event) or getattr(event, "button", 1) != 1:
            return False
        item, gtk_saw = tap.item, gate["gtk"]
        had = gate["press"] is not None
        gate["press"], gate["gtk"] = None, False
        decision = tap.release(event.x, event.y, event.time)
        if decision == SELECT and select is not None:
            select(item)
        elif decision == OPEN and activate is not None:
            activate(item)
        return had and not gtk_saw             # GTK saw no press: it gets no lift either

    widget.connect("drag-end", lambda *_: (back(), tap.cancel()))
    widget.connect("destroy", lambda *_: tap.cancel())       # no hold timer outlives the widget

    widget.connect("button-press-event", pressed)
    widget.connect("motion-notify-event", moved)
    widget.connect("button-release-event", released)
    widget.kite_hold = tap
    return tap


def _rgba(c, alpha=1.0):
    if c is None:
        return None
    if hasattr(c, "red"):
        return (c.red, c.green, c.blue, c.alpha * alpha)
    c = tuple(c)
    return c[:3] + ((c[3] if len(c) > 3 else 1.0) * alpha,)


def paint_tick(cr, cx, cy, radius, on, accent, fg=None, base=None):
    """The round tick box of selection mode, centred at CX, CY. ON: a filled
    ACCENT circle with a white tick. Off: an empty circle, BASE inside (the
    view's own background, so it reads in light and dark alike; white by
    default) and a rim of FG (softened, unless FG is an (r, g, b, a) tuple).
    Colours are (r, g, b), (r, g, b, a) or Gdk.RGBA."""
    cr.save()
    cr.new_path()
    cr.arc(cx, cy, radius, 0, 2 * math.pi)
    if on:
        cr.set_source_rgba(*_rgba(accent))
        cr.fill_preserve()
        cr.set_source_rgba(1, 1, 1, 0.9)
        cr.set_line_width(1)
        cr.stroke()
        # the tick: a short stroke down, a long one up, in white
        cr.set_line_width(max(1.5, radius * 0.22))
        cr.set_line_cap(1)        # cairo.LINE_CAP_ROUND
        cr.set_line_join(1)       # cairo.LINE_JOIN_ROUND
        cr.move_to(cx - radius * 0.45, cy + radius * 0.02)
        cr.line_to(cx - radius * 0.12, cy + radius * 0.36)
        cr.line_to(cx + radius * 0.48, cy - radius * 0.32)
        cr.set_source_rgb(1, 1, 1)
        cr.stroke()
    else:
        cr.set_source_rgba(*(_rgba(base, 0.9) or (1, 1, 1, 0.82)))
        cr.fill_preserve()
        # the rim: FG as given with an alpha of its own, else FG softened
        rim = tuple(fg) if isinstance(fg, tuple) and len(fg) == 4 else _rgba(fg, 0.55)
        cr.set_source_rgba(*(rim or (0.3, 0.3, 0.3, 0.55)))
        cr.set_line_width(1.25)
        cr.stroke()
    cr.new_path()
    cr.restore()


# ---------------------------------------------------- the grabbed flash --
def flash_level(elapsed_ms, still=False):
    """How strong the grabbed highlight is ELAPSED_MS after the hold
    completed, 0 (as before the hold) to 1 (the accent at its strongest):
    FLASH_PULSES pulses within FLASH_MS, rising from nothing and settling
    on GRABBED, the subtle look kept until the lift or the drag. STILL
    (Reduce motion): GRABBED at once, no pulse."""
    if still or elapsed_ms >= FLASH_MS:
        return GRABBED
    p = max(0.0, float(elapsed_ms)) / FLASH_MS
    base = GRABBED * p
    bump = math.sin(math.pi * FLASH_PULSES * p) ** 2
    return base + (1.0 - base) * bump


_SHELL_INI = [None, None]          # (mtime, reduce_motion) of shell.ini, read again when it changes


def _shell_reduce_motion():
    """[kite-shell] reduce_motion in ~/.config/kite/shell.ini (what
    kiteshell.shellconf reads; Settings writes it with GTK's own setting)."""
    home = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    path = os.path.join(home, "kite", "shell.ini")
    try:
        mtime = os.stat(path).st_mtime_ns
    except OSError:
        return False
    if _SHELL_INI[0] == (path, mtime):
        return _SHELL_INI[1]
    value, section = False, None
    try:
        with open(path, encoding="utf-8") as f:
            for raw in f:
                line = raw.strip()
                if line.startswith("[") and line.endswith("]"):
                    section = line[1:-1].strip()
                elif section == "kite-shell" and "=" in line and not line.startswith("#"):
                    key, val = line.split("=", 1)
                    if key.strip() == "reduce_motion":
                        value = val.strip().lower() in ("true", "1", "yes", "on")
    except (OSError, UnicodeDecodeError):
        return False
    _SHELL_INI[0], _SHELL_INI[1] = (path, mtime), value
    return value


def reduce_motion():
    """Reduce motion is on: GTK's animations are off (Settings turns
    org.gnome.desktop.interface enable-animations off with it, which GTK
    reads as gtk-enable-animations) or the shell's own reduce_motion is set.
    Asked once per hold: one stat() of shell.ini."""
    try:
        settings = Gtk.Settings.get_default()
        if settings is not None and not settings.get_property("gtk-enable-animations"):
            return True
    except (AttributeError, TypeError):
        pass
    return _shell_reduce_motion()


def same_item(a, b):
    """A and B are the same item (Gtk.TreePaths compared by their indices)."""
    if a is None or b is None:
        return a is b
    if hasattr(a, "get_indices") and hasattr(b, "get_indices"):
        return list(a.get_indices()) == list(b.get_indices())
    return a == b


_ANY = object()


class GrabFlash:
    """The grabbed flash of one view (see the top). REDRAW(item) is asked to
    draw ITEM again (only its own area) whenever its look changes.

      start(item)    the hold completed on ITEM: the flash (or, with
                     Reduce motion, the steady grabbed look) begins
      stop()         the lift, the right click or the drag: back to normal
      level(item)    how strong ITEM's grabbed highlight is now (0 = none)
      state          OFF, FLASHING or GRABBED

    While it flashes a FLASH_FRAME_MS timer redraws the item, for FLASH_MS;
    then nothing runs until stop()."""

    OFF, FLASHING, GRABBED = "off", "flashing", "grabbed"

    def __init__(self, redraw, reduced=None, now_ms=None, timeout_add=None, source_remove=None):
        self.redraw = redraw
        self._reduced = reduced or reduce_motion
        self._now = now_ms or (lambda: GLib.get_monotonic_time() // 1000)
        self._timeout_add, self._source_remove = timeout_add, source_remove
        self._source = 0
        self.item = None
        self.t0 = 0
        self.still = False

    @property
    def state(self):
        if self.item is None:
            return self.OFF
        if self.still or self._now() - self.t0 >= FLASH_MS:
            return self.GRABBED
        return self.FLASHING

    @property
    def active(self):
        return self.item is not None

    def start(self, item):
        self.stop()
        if item is None:
            return
        self.item = item
        self.t0 = self._now()
        self.still = bool(self._reduced())
        if not self.still:
            add = self._timeout_add or GLib.timeout_add
            self._source = add(FLASH_FRAME_MS, self._tick) or 0
        self.redraw(item)

    def stop(self):
        source, self._source = self._source, 0
        if source:
            (self._source_remove or GLib.source_remove)(source)
        item, self.item = self.item, None
        if item is not None:
            self.redraw(item)

    def _tick(self, *_):
        if self.item is None:
            self._source = 0
            return False
        self.redraw(self.item)
        if self._now() - self.t0 >= FLASH_MS:
            self._source = 0
            return False
        return True

    def level(self, item=_ANY):
        if self.item is None or (item is not _ANY and not same_item(item, self.item)):
            return 0.0
        return flash_level(self._now() - self.t0, self.still)


def item_rect(view, path):
    """Where the item PATH of a GtkIconView or row of a GtkTreeView is, in
    the widget's own coordinates (x, y, width, height), or None."""
    try:
        if isinstance(view, Gtk.IconView):
            ok, rect = view.get_cell_rect(path, None)
            return (rect.x, rect.y, rect.width, rect.height) if ok else None
        if isinstance(view, Gtk.TreeView):
            rect = view.get_background_area(path, None)
            x, y = view.convert_bin_window_to_widget_coords(rect.x, rect.y)
            return (0, y, view.get_allocated_width(), rect.height)
    except (AttributeError, TypeError, ValueError):
        pass
    return None


def accent_of(widget):
    """The accent (theme_selected_bg_color) of WIDGET's theme, as (r, g, b)."""
    try:
        ctx = widget.get_style_context()
        found, colour = ctx.lookup_color("theme_selected_bg_color")
        if found:
            return colour.red, colour.green, colour.blue
    except (AttributeError, TypeError):
        pass
    return 0.10, 0.45, 0.91


def paint_grab(cr, x, y, w, h, accent, level, radius=5.0):
    """The grabbed highlight over an item at X, Y, W x H: a see-through
    ACCENT fill and an ACCENT rim, LEVEL strong (flash_level). Light enough
    that the item's own picture and name still read through it, on light
    and dark themes alike."""
    if level <= 0 or w <= 0 or h <= 0:
        return
    r, g, b = _rgba(accent)[:3]
    cr.save()
    cr.new_path()
    rx, ry, rw, rh = x + 1, y + 1, w - 2, h - 2
    rad = max(0.0, min(radius, rw / 2.0, rh / 2.0))
    cr.new_sub_path()
    cr.arc(rx + rw - rad, ry + rad, rad, -math.pi / 2, 0)
    cr.arc(rx + rw - rad, ry + rh - rad, rad, 0, math.pi / 2)
    cr.arc(rx + rad, ry + rh - rad, rad, math.pi / 2, math.pi)
    cr.arc(rx + rad, ry + rad, rad, math.pi, 3 * math.pi / 2)
    cr.close_path()
    cr.set_source_rgba(r, g, b, 0.30 * level)
    cr.fill_preserve()
    cr.set_source_rgba(r, g, b, min(1.0, 0.45 + 0.55 * level))
    cr.set_line_width(1.0 + 1.0 * level)
    cr.stroke()
    cr.new_path()
    cr.restore()


class ItemFlash(GrabFlash):
    """GrabFlash for a GtkIconView or GtkTreeView whose items the view draws
    itself (List and Details in Files, Preview's thumbnails): the grabbed
    highlight is painted over the item (paint_grab) after the view has drawn
    it, so a drag picture GTK makes from the item's cells never has it."""

    def __init__(self, view, **kwargs):
        self.view = view
        super().__init__(self._redraw, **kwargs)
        view.connect_after("draw", self._draw)

    def _redraw(self, item):
        rect = item_rect(self.view, item)
        if rect is not None:
            x, y, w, h = rect
            self.view.queue_draw_area(int(x) - 2, int(y) - 2, int(w) + 4, int(h) + 4)
        else:
            self.view.queue_draw()

    def _draw(self, view, cr):
        level = self.level()
        if level > 0:
            rect = item_rect(view, self.item)
            if rect is not None:
                paint_grab(cr, *rect, accent_of(view), level)
        return False
