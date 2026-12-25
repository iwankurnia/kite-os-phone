"""A finger that rests, by the compositor's word and not by this program's clock.

A long press is a timer here: the finger came, so and so long nothing was heard.
But the lift may be known already and only not here yet, when the compositor or this program
was busy drawing for half a second: a short tap on an app opened its menu instead of the
app, a letter its accents (seen in the emulator on 25 December 2026; a slow phone does the
same). So when the timer is over, the compositor is asked for all it has, and what
came is dealt with first. Costs two round trips for each long press, nothing else."""
from gi.repository import GLib


def still_down(widget, there, then):
    """THEN() if THERE() still says that the finger is down, after everything that has happened meanwhile."""
    display = widget.get_display()
    for _twice in range(2):                     # a lift the compositor reads in the round of the first answer
        display.sync()

    def sure():
        if there():
            then()
        return False
    # after the events that are waiting (GDK's have the default priority), before anything is drawn
    GLib.idle_add(sure, priority=GLib.PRIORITY_DEFAULT + 1)


def long_press(gesture, then):
    """THEN(x, y) for a Gtk.GestureLongPress that is one."""
    def pressed(g, x, y):
        finger = g.get_last_updated_sequence()
        still_down(g.get_widget(), lambda: g.is_active() and g.handles_sequence(finger), lambda: then(x, y))
    gesture.connect("pressed", pressed)
