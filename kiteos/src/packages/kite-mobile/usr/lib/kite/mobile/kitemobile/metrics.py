"""Sizes and settings of a phone's screen, in one place (docs/PHONE-UX.md)."""
import kiteui
from gi.repository import Gtk

SCREEN = (360, 740)             # the first phone; everything works from 360 x 640 to 430 x 932
STATUS_BAR = 36                 # what the system covers at the top, and at the bottom
GESTURE_BAR = 24
TARGET = 48                     # the smallest thing a finger is asked to hit
OFTEN = 56                      # what is used often or stands in a row
EDGE = 64                       # in a corner or at the edge
MARGIN = 12                     # a card's distance to the screen's edge
SLOP = 8                        # a finger moves this far before it is a drag

PAGE_TIMEOUT = 600              # ms the kit waits for the compositor's page_done
SMALL = 150                     # ms, small states
CUT_SCALE = 1.3                 # the tab pill's words grow no further than this (audit: names shorten)


def text_scale():
    """1.0 at the ordinary text size, 1.6 at 160 %."""
    return kiteui.text_scale()


def reduced_motion():
    return kiteui.kitetouch.reduce_motion()


def animate(widget, duration, step, done=None):
    """Call STEP(t) with an eased t from 0 to 1 over DURATION ms on WIDGET's
    frames, then DONE(). At once with reduced motion or when the widget is
    not on the screen. Returns a function that stops it (without DONE).
    The easing is cubic-bezier(.2, 0, 0, 1), close enough by 1-(1-t)^3.6."""
    state = {"on": True, "id": 0}
    if not widget.get_mapped() or duration <= 0 or reduced_motion() or \
            not Gtk.Settings.get_default().get_property("gtk-enable-animations"):
        step(1.0)
        if done:
            done()
        return lambda: None
    start = [None]

    def tick(_widget, clock):
        if not state["on"]:
            return False
        now = clock.get_frame_time() / 1000.0
        if start[0] is None:
            start[0] = now
        t = min(1.0, (now - start[0]) / duration)
        step(1.0 - (1.0 - t) ** 3.6)
        if t < 1.0:
            return True
        state["on"] = False
        if done:
            done()
        return False
    state["id"] = widget.add_tick_callback(tick)

    def stop():
        if state["on"]:
            state["on"] = False
            widget.remove_tick_callback(state["id"])
    return stop
