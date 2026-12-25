"""Whose the finger is.

A gesture that takes a finger over (a page begins to scroll, a row to slide,
a long press is one) calls claim(). GTK 3 then cancels that finger for the
widgets below, but only for those that know it as a finger: to a list row, a
button or a switch it has given the first finger as a press of the mouse
(GTK's emulation, under another name: no sequence), and that press lived on.
The row was activated when the finger lifted, after a scroll (found by the
browser track, 25 December 2026: a long menu could delete by scrolling).

So the widget that got the press is told of a cancel it understands, in the
way kitetouch.py does it for touches the compositor takes back.
"""
import math

import gi

gi.require_version("Gtk", "3.0")
import kiteui  # noqa: E402
from gi.repository import GLib, Gtk  # noqa: E402

from . import metrics  # noqa: E402

kitetouch = kiteui.kitetouch


def when(gesture):
    """When GESTURE's finger was where it is told to be, in seconds, by the touch screen's own clock. Not when this
    program got round to hearing of it: a busy one hears of a whole flick at once, and it had no speed then."""
    event = gesture.get_last_event(gesture.get_last_updated_sequence())
    ms = event.get_time() if event is not None else 0
    return ms / 1000.0 if ms else GLib.get_monotonic_time() / 1e6


def lead(way):
    """How much of WAY, a finger's first movement that counts, what it moves does not follow: the few pixels until
    it was a drag, and no more. A busy program hears of a long pull in one jump, and that is no lead."""
    return math.copysign(min(abs(way), metrics.SLOP), way)


def claim(gesture):
    """The finger of GESTURE is GESTURE's from here on: nothing under it is
    pressed any more, nothing happens when it lifts."""
    gesture.set_state(Gtk.EventSequenceState.CLAIMED)
    row = release_press()
    while row is not None and not isinstance(row, (Gtk.ListBoxRow, Gtk.FlowBoxChild)):
        row = row.get_parent()
    if row is not None:
        _stay_up(row, gesture)


def _stay_up(row, gesture):
    """The pressed look goes from ROW: what the finger met is something inside it
    (an event box), and _heal looks only further down. The list remembers the
    row until the finger lifts and may give the look back when the finger is
    over it: always, as the page goes with the finger."""
    def lit(_row, _before):
        if row.get_state_flags() & Gtk.StateFlags.ACTIVE:
            row.unset_state_flags(Gtk.StateFlags.ACTIVE)

    def over(*_):
        while links:
            thing, link = links.pop()
            if thing.handler_is_connected(link):
                thing.disconnect(link)
    links = [(row, row.connect("state-flags-changed", lit)), (gesture, gesture.connect("end", over)),
             (gesture, gesture.connect("cancel", over))]
    lit(row, None)


def release_press():
    """Take back the press the first finger made, wherever it landed. After
    GTK is done with this event and before the next one (the lift, perhaps).
    -> the widget, or None."""
    kitetouch.watch_cancels()                       # remembers what a finger pressed; once per program
    watch = kitetouch._WATCH
    target = watch["target"]
    if target is not None and not watch["heal"]:
        watch["heal"] = GLib.idle_add(kitetouch._heal, target, priority=GLib.PRIORITY_HIGH)
    return target[0] if target is not None else None


class SecondFinger:
    """While GESTURE of WIDGET has a finger, another one presses nothing. Call
    free() when GESTURE has claimed its finger: this gesture, which saw that
    finger too, lets go of it and is ready for the next."""

    def __init__(self, widget, busy):
        self.busy = busy
        self.other = Gtk.GestureDrag.new(widget)
        self.other.set_touch_only(True)
        self.other.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self.other.connect("drag-begin", self._begin)

    def free(self):
        self.other.reset()

    def _begin(self, gesture, _x, _y):
        if self.busy():
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
