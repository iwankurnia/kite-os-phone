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
import gi

gi.require_version("Gtk", "3.0")
import kiteui  # noqa: E402
from gi.repository import GLib, Gtk  # noqa: E402

kitetouch = kiteui.kitetouch


def claim(gesture):
    """The finger of GESTURE is GESTURE's from here on: nothing under it is
    pressed any more, nothing happens when it lifts."""
    gesture.set_state(Gtk.EventSequenceState.CLAIMED)
    release_press()


def release_press():
    """Take back the press the first finger made, wherever it landed. After
    GTK is done with this event and before the next one (the lift, perhaps)."""
    kitetouch.watch_cancels()                       # remembers what a finger pressed; once per program
    watch = kitetouch._WATCH
    target = watch["target"]
    if target is not None and not watch["heal"]:
        watch["heal"] = GLib.idle_add(kitetouch._heal, target, priority=GLib.PRIORITY_HIGH)


def only_one_finger(widget, gesture, busy):
    """While BUSY() is true (GESTURE has its finger), a second finger on WIDGET
    presses nothing."""
    both = Gtk.GestureZoom.new(widget)
    both.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
    both.group(gesture)

    def begun(g, _sequence):
        if busy():
            for sequence in g.get_sequences():
                g.set_sequence_state(sequence, Gtk.EventSequenceState.CLAIMED)
    both.connect("begin", begun)
    widget.kite_second_finger = both
    return both
