"""Lists that glide after a finger's flick as far as a phone's do.

GTK 3 slows a flicked list by friction alone, and by much of it: a flick at
1,000 px/s ends after 250 px, the last third of a second of it a creep. Phones go
400 to 500 px and then really stop. Importing this module gives every
Gtk.ScrolledWindow of the program that way of slowing down, for a finger only:

- GTK still drags the list, with all its rules and those of kitetouch (hold to
  grab, a slide that is a drag). Only what comes after the lift is taken over.
- A second flick the same way adds to the first.
- A finger on a gliding list stops it, and presses nothing; it can pull it on.

The mouse, a touchpad and a pen keep GTK's own ways, and so does a view that
scrolls in both directions (a picture that is zoomed in). Costs nothing at rest:
one gesture for each scroller, which hears only fingers; a frame callback while
a list glides. From the phone's kitemobile/scroll.py and curves.py.
"""
import math
import os
import sys
import weakref

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

FRICTION = 1.9              # 1/s: slower by what it has left ...
DRAG = 260.0                # px/s^2: ... and by this much, which ends the last slow stretch
SLOWEST, FASTEST = 60.0, 7000.0     # px/s: slower is no flick
WINDOW = 0.10               # s: a finger's last movement, which counts for its speed
RESTED = 0.05               # s without a movement before the lift: it was put there, not flicked


class Fling:
    """How far a list is T seconds after it was let go at VELOCITY px/s."""

    def __init__(self, velocity):
        self.sign = -1.0 if velocity < 0 else 1.0
        self.v0 = min(abs(velocity), FASTEST)
        self.duration = math.log(1.0 + self.v0 * FRICTION / DRAG) / FRICTION
        self.distance = self.position(self.duration)

    def position(self, t):
        t = min(max(t, 0.0), self.duration)
        a = self.v0 + DRAG / FRICTION
        return self.sign * (a / FRICTION * (1.0 - math.exp(-FRICTION * t)) - DRAG / FRICTION * t)

    def velocity(self, t):
        if t >= self.duration:
            return 0.0
        return self.sign * ((self.v0 + DRAG / FRICTION) * math.exp(-FRICTION * t) - DRAG / FRICTION)


class Speed:
    """A speed from the last WINDOW seconds: the slope of a straight line
    through the points, so that one late event does not throw the list away."""

    def __init__(self):
        self.points = []

    def add(self, t, x):
        if self.points and t <= self.points[-1][0]:
            self.points[-1] = (self.points[-1][0], x)
            return
        self.points.append((t, x))
        while self.points[0][0] < t - WINDOW:
            self.points.pop(0)

    def value(self, now):
        points = [p for p in self.points if p[0] >= now - WINDOW]
        if len(points) < 2 or now - points[-1][0] > RESTED or points[-1][0] - points[0][0] < 0.004:
            return 0.0
        mt, mx = (sum(p[i] for p in points) / len(points) for i in (0, 1))
        return sum((p[0] - mt) * (p[1] - mx) for p in points) / sum((p[0] - mt) ** 2 for p in points)


def room(adj):
    return adj.get_upper() - adj.get_page_size() - adj.get_lower()


class Glide:
    """The gliding of one scroller, which owns it (nothing here holds the
    scroller: what GTK holds, Python could not free)."""

    def __init__(self, scroller):
        self.scroller = weakref.ref(scroller)
        self.adj = self.fling = None
        self.tick = 0
        self.caught = self.off = False
        self.carried = 0.0
        me = weakref.ref(self)
        drag = self.drag = Gtk.GestureDrag.new(scroller)
        drag.set_touch_only(True)
        drag.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        for signal, name in (("drag-begin", "_begin"), ("drag-update", "_update"), ("drag-end", "_end"),
                             ("cancel", "_cancelled")):
            drag.connect(signal, lambda *args, n=name: getattr(me(), n)(*args[1:]) if me() is not None else None)
        scroller.connect("unmap", lambda *_: me().stop() if me() is not None else None)

    def _axis(self):
        """The adjustment of the one direction in which there is room."""
        scroller = self.scroller()
        policies = scroller.get_policy()
        found = [adj for adj, policy in ((scroller.get_vadjustment(), policies[1]), (scroller.get_hadjustment(), policies[0]))
                 if policy != Gtk.PolicyType.NEVER and room(adj) >= 1]
        return found[0] if len(found) == 1 else None

    def _finger(self):
        """(seconds, where the finger is along the list), on the window: a
        gesture's own offsets jump about while the list moves under it."""
        event = self.drag.get_last_event(self.drag.get_last_updated_sequence())
        if event is None:
            return 0.0, 0.0
        _ok, x, y = event.get_root_coords()
        return event.get_time() / 1000.0, y if self.adj is self.scroller().get_vadjustment() else x

    # ---- the finger
    def _begin(self, _x, _y):
        gliding = self.tick != 0
        speed = self.stop(caught=gliding)
        self.adj, self.speed = self._axis(), Speed()
        self.caught, self.carried = gliding, 0.0
        if self.adj is None:
            self._gtk(True)
            return
        self.start, self.carried = self.adj.get_value(), speed
        now, self.down = self._finger()
        self.speed.add(now, self.down)
        if gliding:
            # the finger is this gesture's: what is under it is not pressed, and the list follows it
            self.drag.set_state(Gtk.EventSequenceState.CLAIMED)

    def _update(self, _dx, _dy):
        if self.adj is None:
            return
        now, at = self._finger()
        self.speed.add(now, at)
        if self.caught:
            low = self.adj.get_lower()
            self.adj.set_value(min(low + room(self.adj), max(low, self.start + self.down - at)))

    def _end(self, _dx, _dy):
        adj, scroller = self.adj, self.scroller()
        self._gtk(True)
        if adj is None or not scroller.get_kinetic_scrolling():
            return                              # (held off: the finger dragged a thing)
        velocity = -self.speed.value(self._finger()[0])
        if abs(adj.get_value() - self.start) < 1 or abs(velocity) < SLOWEST or not self._goes_on(adj, velocity):
            return
        if velocity * self.carried > 0:
            velocity += self.carried
        self.fling, self.start = Fling(velocity), adj.get_value()
        self.began, self.at, self.shown = GLib.get_monotonic_time() / 1e6, 0.0, None
        self.tick = scroller.add_tick_callback(self._frame)
        self.window = scroller.get_toplevel()           # a key may go elsewhere in the list
        self.keys = self.window.connect("key-press-event", lambda *_: self.stop() and False)

    def _cancelled(self, _sequence):
        self.adj = None
        self._gtk(True)

    def _gtk(self, on):
        """GTK's own finger scrolling. Off while the list glides here: its gliding ends with it, and the
        finger that catches the list is not first GTK's, which would hand the press on to what is under it."""
        scroller = self.scroller()
        if on != self.off:                      # (off for another reason: not this one's to change)
            return
        if on or scroller.get_kinetic_scrolling():
            self.off = not on
            scroller.set_kinetic_scrolling(on)

    @staticmethod
    def _goes_on(adj, velocity):
        at = adj.get_value() - adj.get_lower()
        return at < room(adj) - 0.5 if velocity > 0 else at > 0.5

    # ---- the frames
    def _over(self):
        self.tick, self.fling = 0, None
        self.window.disconnect(self.keys)
        self._gtk(True)
        return False

    def stop(self, caught=False):
        """Stay where the list is; how fast it was. CAUGHT: by a finger."""
        speed = 0.0
        if self.tick:
            speed = self.fling.velocity(self.at)
            self.scroller().remove_tick_callback(self.tick)
            self._over()
            if caught:
                self._gtk(False)
        return speed

    def _frame(self, scroller, clock):
        self.at = max(0.0, clock.get_frame_time() / 1e6 - self.began)
        if self.shown is None:
            self._gtk(False)
            self.shown = self.adj.get_value()
        if abs(self.adj.get_value() - self.shown) > 1 or room(self.adj) < 1:
            return self._over()                         # somebody else moved it: a key, another folder
        wanted = self.start + self.fling.position(self.at)
        if (wanted - self.shown) * self.fling.sign > 0:     # (GTK may have been a frame ahead)
            self.adj.set_value(wanted)
        self.shown = self.adj.get_value()
        if self.at >= self.fling.duration or not self._goes_on(self.adj, self.fling.sign):
            return self._over()
        return True


def on_phone():
    """There kitemobile.scroll does it, with a phone's own rules (the edge that gives, sheets, swipes in a row)."""
    folder = os.environ.get("KITE_MOBILE_DIR", "/usr/lib/kite/mobile")
    if not os.path.isdir(folder):
        return False
    if folder not in sys.path:
        sys.path.append(folder)
    try:
        import kitemobile
        return kitemobile.active()
    except ImportError:
        return False


def install():
    if getattr(Gtk.ScrolledWindow, "kite_glides", False) or on_phone():
        return
    made = Gtk.ScrolledWindow.__init__

    def __init__(self, *args, **kwargs):
        made(self, *args, **kwargs)
        self.kite_glide = Glide(self)

    Gtk.ScrolledWindow.__init__ = __init__
    Gtk.ScrolledWindow.kite_glides = True


install()
