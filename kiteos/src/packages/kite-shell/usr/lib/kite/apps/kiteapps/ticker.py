"""Updates that run only while a window is in sight (Clock, Sound Recorder).

A clock face or a seek bar wants a new picture once a second (or ten times),
but only while someone can see it. GTK 3 on Wayland paints a window only when
the compositor asks for a frame, and Wayfire asks only windows it shows:
not a minimised one, one on another desktop, behind the lock screen, or one
covered by others ("Covered windows rest", HANDOFF.md). So each tick waits
for the previous one to be painted (the frame clock's "after-paint"):

    tick -> update the labels, queue a draw -> painted? -> arm the next tick

Out of sight, the last tick's draw is never painted and nothing is armed:
no wake-ups at all. Back in sight, the compositor asks for that frame, the
paint happens, and the next tick is armed (at once when the picture is
stale). Ticks fall on whole periods of the wall clock (a clock's second
changes with the real second) unless align=False.

    t = Ticker(widget, update, period=1.0)
    t.set_running(True)          # update() now, then every period while seen
    t.set_running(False)

next_delay() may say how long until the next tick (a count-down changes
when its own seconds run out, not the wall clock's).

Also Seen(widget, on_change): on_change(False) when a draw queued while it
is needed has not been painted within HIDDEN_MS (out of sight), on_change(True)
at the next paint. For work driven by something else (Sound Recorder's level
meter is fed by GStreamer messages, which it switches off while unseen).
"""
import math
import time

from gi.repository import GLib

HIDDEN_MS = 300


class Ticker:
    def __init__(self, widget, update, period=1.0, align=True, next_delay=None):
        self.widget, self.update, self.period, self.align = widget, update, float(period), align
        self.next_delay = next_delay  # seconds to the next tick, when it is not a whole period
        self.running = False
        self.source = 0
        self.waiting = False          # ticked; the next tick waits for its paint
        self.last = 0.0
        self.clock = None
        self.handler = 0
        self.ticks = 0                # for tests and measurements
        widget.connect("realize", self._attach)
        widget.connect("unrealize", self._detach)
        if widget.get_realized():
            self._attach()

    # ---- the frame clock ----
    def _attach(self, *_):
        clock = self.widget.get_frame_clock()
        if clock is None or clock is self.clock:
            return
        self._detach()
        self.clock = clock
        self.handler = clock.connect("after-paint", self._painted)

    def _detach(self, *_):
        if self.clock is not None and self.handler:
            self.clock.disconnect(self.handler)
        self.clock, self.handler = None, 0
        self._disarm()
        if self.running:
            self.waiting = True       # the first paint after it is shown again arms it

    # ---- running ----
    def set_running(self, on):
        on = bool(on)
        if on == self.running:
            return
        self.running = on
        if on:
            self._disarm()
            self._fire()
        else:
            self._disarm()
            self.waiting = False

    def kick(self):
        """Update now (something changed), and go on from there."""
        if self.running:
            self._disarm()
            self._fire()
        else:
            self.update()

    def _delay_ms(self):
        now = time.time()
        if self.next_delay is not None:
            delay = min(self.period, max(0.0, self.next_delay()))
        elif self.align:
            delay = (math.floor(now / self.period) + 1) * self.period - now
        else:
            delay = self.period
        return max(1, int(delay * 1000) + 1)

    def _arm(self):
        if not self.source and self.running:
            self.source = GLib.timeout_add(self._delay_ms(), self._fire)

    def _disarm(self):
        if self.source:
            GLib.source_remove(self.source)
            self.source = 0

    def _fire(self):
        self.source = 0
        if not self.running:
            return False
        self.last = time.time()
        self.ticks += 1
        self.update()
        self.waiting = True
        self.widget.queue_draw()
        return False

    def _painted(self, _clock):
        if not self.running or not self.waiting or self.source:
            return
        self.waiting = False
        if time.time() - self.last >= self.period:
            # it was out of sight: what it shows is old, so tick at once
            self.source = GLib.idle_add(self._fire)
        else:
            self._arm()


class Seen:
    """Is WIDGET's window painted? Ask with need(): it queues a draw, and
    when that draw is not painted within HIDDEN_MS the window is out of
    sight: on_change(False). The next paint: on_change(True)."""

    def __init__(self, widget, on_change):
        self.widget, self.on_change = widget, on_change
        self.seen = True
        self.pending = 0              # the timer that says "not painted"
        self.clock = None
        self.handler = 0
        widget.connect("realize", self._attach)
        widget.connect("unrealize", self._detach)
        if widget.get_realized():
            self._attach()

    def _attach(self, *_):
        clock = self.widget.get_frame_clock()
        if clock is None or clock is self.clock:
            return
        self._detach()
        self.clock = clock
        self.handler = clock.connect("after-paint", self._painted)

    def _detach(self, *_):
        if self.clock is not None and self.handler:
            self.clock.disconnect(self.handler)
        self.clock, self.handler = None, 0
        if self.pending:
            GLib.source_remove(self.pending)
            self.pending = 0

    def need(self):
        """A new picture is wanted: draw it, and notice if it never comes."""
        self.widget.queue_draw()
        if not self.pending and self.seen:
            self.pending = GLib.timeout_add(HIDDEN_MS, self._unseen)

    def _unseen(self):
        self.pending = 0
        if self.seen:
            self.seen = False
            self.on_change(False)
        return False

    def _painted(self, _clock):
        if self.pending:
            GLib.source_remove(self.pending)
            self.pending = 0
        if not self.seen:
            self.seen = True
            self.on_change(True)
