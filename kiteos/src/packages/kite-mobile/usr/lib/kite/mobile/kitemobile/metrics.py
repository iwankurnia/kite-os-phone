"""Sizes and settings of a phone's screen, in one place (docs/PHONE-UX.md)."""
import os
import threading
import traceback

import kiteui
from gi.repository import Gdk, GLib, Gtk

STRICT = os.environ.get("KITE_KIT_STRICT") == "1"       # the tests: a fault in an app's use of the kit is an exception
_told = set()

SCREEN = (360, 740)             # the first phone; everything works from 360 x 640 to 430 x 932
STATUS_BAR = 36                 # what the system covers at the top, and at the bottom
GESTURE_BAR = 24

# The families of docs/PHONE-UX.md ("Spacing", "Balance"). A screen picks from
# them by name and has no number of its own; tests/mobile measures it.
HAIR, SMALL, GAP, MARGIN, WIDE, FAR, VAST = DISTANCES = (4, 8, 12, 16, 24, 32, 48)
# MARGIN    from the screen's edge to everything on a page, both sides; from a
#           card's edge to what is in it; between a row's symbol and its words
# GAP       card to card; between tiles; two buttons side by side
# SMALL     a section's name to its card; what belongs together
# WIDE      a card to the next section's name; the last card to the tab pill
TARGET, OFTEN, TWO_LINES, WITH_PICTURE = HEIGHTS = (48, 56, 64, 72)
EDGE = 64                       # what a finger gets in a corner or at the edge
MINOR, ICON, APP, PICTURE, TILE = SYMBOLS = (20, 24, 32, 40, 48)
# MINOR in chips, fields, arrows; ICON in rows and buttons; APP an app in a list;
# PICTURE a person, a folder, a file; TILE an app on a tile of 64
ROUND_INNER, ROUND, ROUND_TILE, ROUND_SHEET = ROUNDS = (8, 12, 16, 24)      # else half the height

# Words: name -> (px, height of a line); the look of each is .km-t-NAME in mobile.css
WORDS = {"title": (28, 34), "small": (18, 24), "number": (56, 64), "head": (18, 24), "body": (16, 22), "value": (14, 20),
         "tab": (14, 20), "second": (13, 18), "section": (13, 18), "hint": (12, 16)}
FONT_LINE = 1.2102              # Inter's own line for 1 px of size

SLOP = 8                        # a finger moves this far before it is a drag
PAGE_TIMEOUT = 600              # ms the kit waits for the compositor's page_done
QUICK = 150                     # ms, small states
CUT_SCALE = 1.3                 # words that are large already, and the pill's, grow no further than this


def misuse(what):
    """The app uses the kit in a way that cannot work. In the tests that is an
    exception; a person gets the nearest thing that does work, and the log a
    line that says where."""
    if STRICT:
        raise RuntimeError(what)
    here = os.path.dirname(os.path.abspath(__file__))
    frame = next((f for f in reversed(traceback.extract_stack()) if os.path.dirname(os.path.abspath(f.filename)) != here), None)
    line = "%s (%s:%d)" % (what, frame.filename, frame.lineno) if frame else what
    if line not in _told:
        _told.add(line)
        print("kitemobile: %s" % line, flush=True)


def elsewhere(what, *args):
    """True when this is not the main thread, where GTK may not be touched (it
    ends the program, sooner or later): WHAT(*ARGS) then runs there in a moment."""
    if threading.current_thread() is threading.main_thread():
        return False
    misuse("%s was called from a thread: use kiteui.run_async and its done()" % getattr(what, "__qualname__", what))
    GLib.idle_add(lambda: what(*args) and False)
    return True


def text_scale():
    """1.0 at the ordinary text size, 1.6 at 160 %."""
    return kiteui.text_scale()


def reduced_motion():
    return kiteui.kitetouch.reduce_motion()


def after_layout(window, call):
    """CALL() once the window has been laid out, before that is painted: what it changes is in the same frame. (From an
    idle it is in the next one, and a field that had to be brought into sight jumped there.)"""
    gdk = window.get_window()
    if gdk is None:
        GLib.idle_add(lambda: call() and False, priority=GLib.PRIORITY_HIGH_IDLE)
        return
    clock, link = gdk.get_frame_clock(), []

    def now(_clock):
        if link:
            clock.disconnect(link.pop())
            call()
    link.append(clock.connect_after("layout", now))
    clock.request_phase(Gdk.FrameClockPhase.LAYOUT)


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
