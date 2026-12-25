"""Scrolling with a finger.

`Kinetic` takes a Gtk.ScrolledWindow's touch scrolling over from GTK 3: the
page starts to follow after 8 px, without a jump; a second flick adds to the
first; it glides longer and then really stops (curves.Fling); past its end it
gives a little and comes back; a finger on a gliding page stops it and
presses nothing. The mouse, a touchpad and a pen keep GTK's own ways.

`Scroller` is a ready one for a page: downwards only, with pull to refresh.

What a frame costs: a page of the kit (window.Page) is moved by the compositor,
see strips.py. Anywhere else GTK keeps the content's picture a little larger
than the view and paints the whole view from it, rows are not drawn again; the
picture past the end is moved the same way. No layout happens while a page moves
(measured in tests/mobile/perf.py).
"""
import gi

gi.require_version("Gtk", "3.0")
import kiteui  # noqa: E402
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from . import curves, metrics  # noqa: E402
from .touch import SecondFinger, claim, lead, when  # noqa: E402

fling_curve = curves.Fling
_overlay = Gtk.ScrolledWindow.set_overlay_scrolling     # adapt.py takes it from the apps
VERTICAL, HORIZONTAL = Gtk.Orientation.VERTICAL, Gtk.Orientation.HORIZONTAL


def _room(adj):
    return adj.get_upper() - adj.get_page_size() - adj.get_lower()


def _can_move(adj, step):
    """ADJ can go further in the direction of STEP."""
    if _room(adj) < 1:
        return False
    return adj.get_value() < adj.get_upper() - adj.get_page_size() - 0.5 if step > 0 \
        else adj.get_value() > adj.get_lower() + 0.5


def _destroy_content(sw):
    """GTK 3 destroys what a container holds, but not what is in a scroller:
    gtk_scrolled_window_remove takes the content out of the viewport it made
    itself before that is destroyed. Such content is only unparented, and
    everything that a callback or an attribute ties to it stays in the memory
    for good, as Python's collector cannot see references that GTK holds."""
    inner = sw.get_child()
    if isinstance(inner, Gtk.Viewport):
        inner = inner.get_child()
    if inner is not None:
        inner.destroy()


class Bar:
    """How far a page is: a thin bar at its right edge while it moves.

    GTK's own bars are out of the way for three reasons. Each step of a page
    lays its window out again, the bar's knob being a widget, with everything
    that listens to a new size. While one shows a timer runs twice a second,
    and goes on for good when the window is hidden meanwhile. And a finger
    never takes hold of one. Here one timer ends the bar, and a fade of 150 ms
    paints only its strip."""
    WIDE, EDGE, LEAST, REST = 3, 3, 40, 900

    def __init__(self, sw):
        self.sw = sw
        self.room = (metrics.SMALL, metrics.SMALL)      # what lies over the page's head and foot
        self.seen, self.last, self.timer = 0.0, 0.0, 0
        self.quiet = False                              # the value is told once more, nothing moved
        self.fade = self.adj = None
        self.link = 0
        _overlay(sw, False)
        for bar in (sw.get_vscrollbar(), sw.get_hscrollbar()):
            bar.set_no_show_all(True)
            bar.hide()
        sw.connect("notify::vadjustment", self._follow)
        sw.connect("unmap", lambda *_: self.away())
        sw.connect_after("draw", self._draw)
        self._follow()

    def _follow(self, *_):
        adj = self.sw.get_vadjustment()
        if adj is not self.adj:
            if self.adj is not None:
                self.adj.disconnect(self.link)
            self.adj, self.link = adj, adj.connect("value-changed", self._moved)

    def _moved(self, adj):
        if self.quiet or not self.sw.get_mapped() or _room(adj) < 1 or \
                self.sw.get_policy()[1] in (Gtk.PolicyType.NEVER, Gtk.PolicyType.EXTERNAL):
            return
        if self.fade:
            self.fade()
            self.fade = None
        self.seen, self.last = 1.0, GLib.get_monotonic_time() / 1000.0
        self.repaint()
        if not self.timer:
            self.timer = GLib.timeout_add(self.REST, self._rest)

    def _rest(self):
        """Not a new timer for each step: this one looks when the last was."""
        left = self.REST - (GLib.get_monotonic_time() / 1000.0 - self.last)
        if left > 20:
            self.timer = GLib.timeout_add(int(left), self._rest)
            return False
        self.timer = 0

        def step(t):
            self.seen = 1.0 - t
            if self.sw.get_mapped():
                self.repaint()
        self.fade = metrics.animate(self.sw, metrics.QUICK, step)
        return False

    def away(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        if self.fade:
            self.fade()
            self.fade = None
        self.seen = 0.0

    def repaint(self):
        """The strip it lies in is painted with the next frame."""
        wide = self.WIDE + 2 * self.EDGE
        self.sw.queue_draw_area(0 if self._left() else self.sw.get_allocated_width() - wide, 0, wide, self.sw.get_allocated_height())

    def _left(self):
        return self.sw.get_direction() == Gtk.TextDirection.RTL

    def _draw(self, _sw, cr):
        self.paint(cr)
        return False

    def paint(self, cr):
        sw, adj = self.sw, self.adj
        room, whole = _room(adj), adj.get_upper() - adj.get_lower()
        if self.seen <= 0 or room < 1:
            return
        head, foot = self.room
        high = sw.get_allocated_height() - head - foot
        long = max(self.LEAST, high * adj.get_page_size() / whole)
        if long >= high:
            return
        y = head + (high - long) * min(1.0, max(0.0, (adj.get_value() - adj.get_lower()) / room))
        x, r = self.EDGE if self._left() else sw.get_allocated_width() - self.EDGE - self.WIDE, self.WIDE / 2.0
        colour = sw.get_style_context().get_color(sw.get_state_flags())
        cr.set_source_rgba(colour.red, colour.green, colour.blue, 0.36 * self.seen)
        cr.set_line_width(self.WIDE)
        cr.set_line_cap(1)                      # round
        cr.move_to(x + r, y + r)
        cr.line_to(x + r, y + long - r)
        cr.stroke()


class Kinetic:
    """Touch scrolling for the Gtk.ScrolledWindow SW. PULL: called when the
    page was pulled down past PULL_AT and let go; True keeps it a little
    lower until hold(0). SHEET: called instead of
    pulling past the top (a sheet that wants the finger: Sheet)."""
    PULL_AT = 72                    # px of finger; the page shows about half

    def __init__(self, sw, pull=None, sheet=None):
        self.sw = sw
        self.pull, self.sheet = pull, sheet
        self.on_pull_move = None                # (px shown, armed): the refresh sign
        self.over = 0.0                         # px past the end, as shown
        self.axis = None
        self.speed = curves.Speed()
        self.tick = 0
        self.motion = None                      # ("fling" | "spring", what, started)
        self.target = None
        self.carried = 0.0
        sw.set_kinetic_scrolling(False)
        sw.set_capture_button_press(False)
        sw.kite_kinetic = self
        self.bar = Bar(sw)
        self.strips = None                      # strips.py: the compositor moves the page (window.Page)
        self.held = False                       # a finger is on it
        self.given = False                      # ... and pulls the sheet, no longer the page
        drag = self.drag = Gtk.GestureDrag.new(sw)
        drag.set_touch_only(True)
        drag.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        drag.connect("drag-begin", self._begin)
        drag.connect("drag-update", self._update)
        drag.connect("drag-end", self._end)
        drag.connect("cancel", self._cancelled)
        self.second = SecondFinger(sw, lambda: self.axis is not None and drag.is_active())
        sw.connect("unmap", lambda *_: self.stop(settle=True))
        sw.connect("destroy", _destroy_content)
        sw.connect_after("size-allocate", self._laid_out)

    # -- which way, and whose finger it is
    def _adj(self, axis=None):
        return self.sw.get_vadjustment() if (axis or self.axis) == VERTICAL else self.sw.get_hadjustment()

    def _policy(self, axis):
        h, v = self.sw.get_policy()
        return (v if axis == VERTICAL else h) != Gtk.PolicyType.NEVER

    def _wants(self, axis, step):
        """Whether this scroller has use for a move of STEP px along AXIS
        (positive: the content goes on)."""
        if not self._policy(axis):
            return False
        if _can_move(self._adj(axis), step):
            return True
        if axis == VERTICAL and step < 0 and (self.pull or self.sheet):
            return True
        # at its end: it gives (only a page that can move at all does)
        return axis == VERTICAL and _room(self._adj(axis)) >= 1 and self._gives()

    def _gives(self):
        return isinstance(self.sw.get_child(), Gtk.Viewport)

    def _inner(self, axis, step):
        """A scroller inside this one, under the finger, that can still go."""
        event = self.drag.get_last_event(self.drag.get_last_updated_sequence())
        widget = Gtk.get_event_widget(event) if event is not None else None
        while widget is not None and widget is not self.sw:
            inner = getattr(widget, "kite_kinetic", None)
            if inner is not None and inner._policy(axis) and _can_move(inner._adj(axis), step):
                return True
            if getattr(widget, "kite_takes_drag", None) == axis:      # a slider, a swipe row
                return True
            widget = widget.get_parent()
        return False

    # -- the finger
    led = False         # the page goes somewhere by itself while a finger is down that has not moved it (a tap into a field)

    def _begin(self, gesture, _x, _y):
        self.axis, self.held, self.given, self.led = None, True, False, False
        self.speed, self.began = curves.Speed(), when(gesture)
        moving = self.motion is not None
        self.carried = 0.0
        if moving:
            kind, what, started = self.motion
            if kind == "fling":
                self.carried = what.velocity(self._now() - started)
        fast = moving and (abs(self.carried) > 40 or abs(self.over) > 1)
        self.stop()
        if self.strips is not None and (self.pull or _room(self.sw.get_vadjustment()) >= 1):
            GLib.idle_add(self.strips.warm)     # after the pressed look of what lies under the finger
        if fast:                                # this touch only stops the page
            self.axis = VERTICAL if self._policy(VERTICAL) else HORIZONTAL
            self._grab(0.0)
            self._claim(gesture)

    def _claim(self, gesture):
        claim(gesture)
        self.second.free()

    def _grab(self, at):
        self.origin = at
        self.start = self._adj().get_value()
        self.start_over = curves.unrubber(self.over, self._view())
        self.speed.add(self.began, at)          # there it came down

    def _view(self):
        size = self.sw.get_allocation()
        return size.height if self.axis == VERTICAL else size.width

    def _update(self, gesture, dx, dy):
        if self.given:
            return
        if self.led:
            if max(abs(dx), abs(dy)) < metrics.SLOP:
                return
            self.stop()                         # the finger wants something else
            self.axis, self.led = None, False
        if self.axis is None:
            if max(abs(dx), abs(dy)) < metrics.SLOP:
                return
            axis = VERTICAL if abs(dy) >= abs(dx) else HORIZONTAL
            along = dy if axis == VERTICAL else dx
            if self._inner(axis, -along) or not self._wants(axis, -along):
                self._not_mine(gesture)
                return
            if axis == VERTICAL and along > 0 and self.sheet and not _can_move(self._adj(axis), -along):
                # Not denied: a gesture that is hears nothing more of its finger, and the sheet follows by it
                self.given, self.held = True, False
                self._claim(gesture)
                self._stopped()
                self.sheet(along)
                return
            self.axis = axis
            self._grab(lead(along))
            self._claim(gesture)
        along = (dy if self.axis == VERTICAL else dx) - self.origin
        self.speed.add(self._time(), -along)
        self._want(self.start + self.start_over - along)

    def _not_mine(self, gesture):
        gesture.set_state(Gtk.EventSequenceState.DENIED)
        self.held = False
        self._stopped()

    def _stopped(self):
        """Nothing moves the page and no finger holds it: it goes back into the window."""
        if self.strips is not None and self.strips.gliding and self.motion is None and self.target is None and not self.held:
            self.strips.rest()

    def _want(self, value):
        """Show VALUE with the next frame: finger events come more often than
        frames, and only the last of them is worth moving for."""
        self.target = value
        if not self.tick:
            self.tick = self.sw.add_tick_callback(self._frame)

    def _show(self, value):
        adj = self._adj()
        if self.strips is not None:
            self.strips.glide()
        low, high = adj.get_lower(), adj.get_lower() + max(0.0, _room(adj))
        inside = min(high, max(low, value))
        past = value - inside
        if abs(adj.get_value() - inside) > 0.01:
            adj.set_value(inside)
        if not (self.axis == VERTICAL and self._gives()) or (past < 0 and self.sheet and not self.pull):
            past = 0.0
        self._shift(curves.rubber(past, self._view()))

    def _shift(self, over):
        """Move the page's picture OVER px past its end (negative: down)."""
        fine = self.sw.get_scale_factor() if self.strips is not None and self.strips.gliding else 1
        if round(over * fine) == round(self.over * fine):
            self.over = over
            return
        self.over = over
        if fine > 1 or (self.strips is not None and self.strips.gliding):
            self.strips.moved()
            if self.on_pull_move:
                self.on_pull_move(max(0.0, -over), -over >= self.PULL_AT * 0.45)
            return
        viewport = self.sw.get_child()
        window = viewport.get_bin_window() if isinstance(viewport, Gtk.Viewport) else None
        if window is not None:
            adj = self._adj(VERTICAL)
            window.move(window.get_position()[0], int(-adj.get_value() - round(over)))
        if self.on_pull_move:
            self.on_pull_move(max(0.0, -over), -over >= self.PULL_AT * 0.45)

    def settle_picture(self):
        """The viewport is where its adjustment says: put it past the end again when it was there."""
        self._laid_out()

    def _laid_out(self, *_):
        if round(self.over):                    # a layout put the page's picture back in place
            over, self.over = self.over, 0.0
            self._shift(over)

    def _end(self, gesture, _dx, _dy):
        self.held = False
        self._let_go(gesture)
        self._stopped()

    def _let_go(self, gesture):
        if self.axis is None or self.led:       # (what it was led to it still goes to)
            self.led = False
            return
        if gesture.get_sequence_state(gesture.get_last_updated_sequence()) == Gtk.EventSequenceState.DENIED:
            self.axis = None
            return
        if self.target is not None:
            self._show(self.target)
            self.target = None
        velocity = self.speed.value(self._time())
        if self.over:
            if self.pull and self.over < 0 and -self.over >= self.PULL_AT * 0.45 and self.pull():
                self.hold(56)
            else:
                self._go("spring", curves.Spring(self.over))
            return
        if abs(velocity) < curves.FLING_MIN:
            self.stop()
            return
        if velocity * self.carried > 0:         # another flick the same way
            velocity += self.carried
        self.start = self._adj().get_value()
        self._go("fling", curves.Fling(velocity).to_whole(self.start))

    def _cancelled(self, _gesture, _sequence):
        self.held = False
        if self.axis is not None and not self.led:
            self.target = None
            if self.over:
                self._go("spring", curves.Spring(self.over))
            else:
                self.stop()
        self._stopped()

    def go_to(self, value):
        """The page glides to VALUE by itself (a field that has to be seen), in step with the keyboard."""
        self.led = self.held and self.axis is None
        self.axis = VERTICAL
        if self.strips is not None:
            self.strips.glide()
        self._go("way", curves.Spring(self._adj().get_value(), 0.0, end=float(round(value))))

    # -- frames
    def _now(self):
        return GLib.get_monotonic_time() / 1e6

    def _time(self):
        return when(self.drag)

    def _go(self, kind, what):
        self.motion = (kind, what, self._now())
        if not self.tick:
            self.tick = self.sw.add_tick_callback(self._frame)

    def _frame(self, _sw, clock):
        on = self._advance(clock)
        if not on:
            self._stopped()
        return on

    def _advance(self, clock):
        if self.target is not None:
            value, self.target = self.target, None
            self._show(value)
            if self.motion is None:
                self.tick = 0
                return False
            return True
        if self.motion is None:
            self.tick = 0
            return False
        kind, what, started = self.motion
        t = max(0.0, clock.get_frame_time() / 1e6 - started)
        if kind == "way":
            there = metrics.reduced_motion() or what.settled(t)
            self._adj().set_value(what.end if there else what.position(t))
            if there:
                self.motion, self.tick = None, 0
            return not there
        if metrics.reduced_motion() and kind == "spring":
            self.stop(settle=True)
            return False
        if kind == "fling":
            adj = self._adj()
            value = self.start + what.position(t)
            low, high = adj.get_lower(), adj.get_lower() + max(0.0, _room(adj))
            if value < low or value > high:     # it reached the end: a small bounce
                adj.set_value(min(high, max(low, value)))
                speed = what.velocity(t)
                if self.axis == VERTICAL and self._gives() and abs(speed) > 200:
                    self.motion = ("spring", curves.Spring(0.0, max(-2500.0, min(2500.0, speed))), started + t)
                    return True
                self.motion, self.tick = None, 0
                return False
            adj.set_value(value)
            if t >= what.duration:
                self.motion, self.tick = None, 0
                return False
            return True
        if what.settled(t):
            self._shift(what.end)
            self.motion, self.tick = None, 0
            return False
        self._shift(what.position(t))
        return True

    def stop(self, settle=False):
        """Hold the page where it is; SETTLE also puts it back within its ends."""
        self.motion = self.target = None
        if self.tick:
            self.sw.remove_tick_callback(self.tick)
            self.tick = 0
        if settle and self.over:
            self._shift(0.0)
        if self.strips is not None and self.strips.gliding:
            adj = self.sw.get_vadjustment()     # on a whole px now, as it stops: at rest GTK knows no other place for it
            adj.set_value(round(adj.get_value()))
        self._stopped()

    def hold(self, px):
        """Keep the page PX lower than its top (while it refreshes), or 0."""
        self.axis = VERTICAL
        self._go("spring", curves.Spring(self.over, 0.0, end=-float(px)))


class Scroller(Gtk.ScrolledWindow):
    """A page's scroller. ON_REFRESH: pulled down and let go, it is called
    and a spinner shows until `refreshed()`."""

    def __init__(self, child=None, on_refresh=None, horizontal=False):
        never, auto = Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC
        super().__init__(hscrollbar_policy=Gtk.PolicyType.EXTERNAL if horizontal else never,
                         vscrollbar_policy=never if horizontal else auto)
        self.set_shadow_type(Gtk.ShadowType.NONE)
        self.on_refresh = on_refresh
        self.refreshing = False
        if getattr(self, "kite_kinetic", None) is None:
            Kinetic(self)
        self.kinetic = self.kite_kinetic
        if on_refresh is not None:
            self.kinetic.pull = self._refresh
        if child is not None:
            self.add(child)

    def do_add(self, child):
        Gtk.ScrolledWindow.do_add(self, child)
        inner = self.get_child()
        if isinstance(inner, Gtk.Viewport):     # GTK jumps until a new field just touches the edge; window.reveal goes further, softly
            inner.set_focus_vadjustment(Gtk.Adjustment())

    # GTK takes the height that the content has at its natural width, without the lines that wrap on the screen
    def do_get_request_mode(self):
        if self.get_propagate_natural_height():
            return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH
        return Gtk.ScrolledWindow.do_get_request_mode(self)

    def do_get_preferred_height_for_width(self, width):
        least, wish = Gtk.ScrolledWindow.do_get_preferred_height(self)
        inner = self.get_child()
        content = inner.get_child() if isinstance(inner, Gtk.Viewport) else None
        if content is None or not self.get_propagate_natural_height():
            return least, wish
        wish, most = content.get_preferred_height_for_width(width)[1], self.get_max_content_height()
        wish = max(least, min(wish, most) if most > 0 else wish)
        return least, wish

    def _refresh(self):
        if not self.refreshing:
            self.refreshing = True
            self.on_refresh()
        return self.refreshing                  # hold the page a little lower

    def refreshed(self):
        self.refreshing = False
        self.kinetic.hold(0)
