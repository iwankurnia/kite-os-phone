"""Taskbar and dock auto-hide: what the rest of the shell needs to know.

`kite-shell-config set kite-shell taskbar_autohide VALUE` (Settings) for the
taskbar, and `dock_autohide VALUE` for the tablet layout's dock (owner,
2026-12-14: "separate taskbar and dock hide setting"). The bar reads the one
for what it is now (set_docked()); a dock with no dock_autohide of its own
hides as the taskbar does, as before the split. The values:

    false     the bar is always there and windows end above it (the default)
    true      as Windows' "Automatically hide the taskbar": the bar slides
              away when the pointer leaves it and comes back when the
              pointer touches the bottom edge of the screen
    overlap   the bar stays until the focused window covers its place, then
              hides the same way (better than Windows for a laptop screen
              that is mostly used with maximised windows)
    maximized the bar stays until the focused window is maximised or full
              screen, then hides the same way. It keeps its place (windows
              end above it, as with auto-hide off) while no window on its
              screen's desktop is maximised or full screen; with one, the
              place goes and stays gone while the focus moves, so maximised
              windows never resize at a change of focus (also read:
              maximised, fullscreen)

In both, only the focused window counts (owner, 2026-12-10): focus a window
that does not cover the bar, or none, and the bar comes up; focus one that
does and it goes again.

While it hides, windows have the whole screen. A swipe up from the bottom
edge of a touch screen brings a hidden bar back for a few seconds
(reveal_by_touch(), from kiteshell/gestures.py); with the bar up the swipe
opens Task view. It stays up while one of its
pop-ups, Start, a menu, the keyboard (Super+T) or notification cards are
on screen: those call hold(reason, True) and hold(reason, False).

    autohide.mode()          "off", "always", "overlap" or "maximized", for
                             the bar as it is now (taskbar or dock)
    autohide.set_docked(on)  the bar says whether it is the dock
    autohide.room()          px that things floating over the bar's place
                             (pop-ups, Start, notification cards, the volume
                             pop-up) leave free at the bottom: the bar's
                             height while it has given its place up, else 0
                             (the bar's exclusive zone keeps them above it)
    autohide.taken()         px of the screen's height that the bar, the
                             on-screen keyboard under it and the tablet
                             layout's status bar take: a card fits in what is
                             left
    autohide.hold(reason, on)
    autohide.reveal_by_touch()  True when a hidden bar came up for a finger

The bar itself (kiteshell/panel.py) registers with set_handler() and
set_revealer(), and tells note_zone() what place it keeps.
"""
from . import shellconf

KEY = "taskbar_autohide"
DOCK_KEY = "dock_autohide"
KEYS = (KEY, DOCK_KEY)
HEIGHT = 40                 # the bar's height now (panel.size_dock: Taskbar size, or the dock's with its gap)
KEYBOARD = 0                # the on-screen keyboard's height while it is up (set_keyboard)
TRIGGER = 2                 # px of the bottom edge that bring the bar back
TRIGGER_SHARED = 8          # the same where another screen lies below: the pointer does not stop there,
DWELL_MS = 120              # and has to stay this long (going down to that screen it only passes)
HIDE_DELAY_MS = 500         # the pointer gone this long: the bar slides away
SLIDE_MS = 150             # (pop-ups' slides; the bar: SHOW_MS, HIDE_MS)
SHOW_MS = 220               # the bar comes up, decelerating
HIDE_MS = 180               # the bar goes, accelerating away
TOUCH_MS = 3000            # a bar brought up by a finger stays this long after the last touch
ALL_EDGES = 15              # tiled-edges of a maximised window (top, bottom, left, right)

_handler = None
_revealer = None
_zone = None                # the bar's exclusive zone as it last set it (None: no bar)
_holds = set()
taken_changed = []          # called when taken() changes: an open card fits itself in again
_docked = False             # the bar is the tablet layout's dock (panel.set_dock)


def parse_mode(value):
    value = str(value or "").strip().lower()
    if value in ("overlap", "windows", "intellihide", "dodge"):
        return "overlap"
    if value in ("maximized", "maximised", "fullscreen", "full-screen", "maximize", "maximise"):
        return "maximized"
    if value in shellconf.TRUE or value == "always":
        return "always"
    return "off"


def mode_for(values, docked):
    """The mode from shell.ini's VALUES for the taskbar, or for the dock
    (DOCKED): its own dock_autohide, or the taskbar's while it has none."""
    if docked:
        own = values.get(DOCK_KEY)
        if own is not None and str(own).strip():
            return parse_mode(own)
    return parse_mode(values.get(KEY))


def mode():
    return mode_for(shellconf.values(), _docked)


def set_docked(on):
    global _docked
    _docked = bool(on)


def docked():
    return _docked


def room():
    if mode() == "off":
        return 0
    if _zone is not None and _zone > 0:
        return 0                # "maximized" with nothing filling the screen: the zone keeps them up
    return HEIGHT


def taken():
    if _docked:
        from . import statusbar             # the dock's layout has a bar at the top too
        return HEIGHT + KEYBOARD + statusbar.HEIGHT
    return HEIGHT + KEYBOARD


def set_keyboard(px):
    """The bar says how tall the on-screen keyboard under it is (0: none)."""
    global KEYBOARD
    if px != KEYBOARD:
        KEYBOARD = px
        for call in list(taken_changed):
            call()


def zone(mode_, filled):
    """The bar's exclusive zone: its height without auto-hide, and in
    "maximized" mode while no window fills the screen (FILLED: fills() for
    any window, focused or not); else 0."""
    if mode_ == "off" or (mode_ == "maximized" and not filled):
        return HEIGHT
    return 0


def note_zone(px):
    """The bar says what place it keeps (None: no bar)."""
    global _zone
    _zone = px


def hold(reason, on):
    """Keep the bar up for REASON (any string) while ON."""
    if on:
        _holds.add(reason)
    else:
        _holds.discard(reason)
    if _handler is not None:
        try:
            _handler()
        except Exception as e:
            print("kiteshell.autohide: %s" % e)


def held():
    return set(_holds)


def set_handler(callback):
    global _handler
    _handler = callback


def set_revealer(callback):
    """CALLBACK() brings a hidden bar up for a finger and says whether it did."""
    global _revealer
    _revealer = callback


def reveal_by_touch():
    """A swipe up from the bottom edge: True when it brought the hidden bar
    up (the swipe is then used up), False when the bar was already up or
    there is none."""
    if _revealer is None:
        return False
    try:
        return bool(_revealer())
    except Exception as e:
        print("kiteshell.autohide: %s" % e)
        return False


def strip(shared):
    """px of the hidden bar left on screen; SHARED: another screen lies below."""
    return TRIGGER_SHARED if shared else TRIGGER


def should_show(mode_, pointer, holds, covered):
    """Whether the bar is up: always without auto-hide; with it while the
    pointer is on it or something holds it; in "overlap" mode also while no
    window covers its place, in "maximized" mode while none fills the screen
    (COVERED: covers() or fills() for the focused window, see focused())."""
    if mode_ == "off":
        return True
    if pointer or holds:
        return True
    if mode_ in ("overlap", "maximized"):
        return not covered
    return False


def covers(view, output, height=None):
    """Whether VIEW (window-rules/list-views) covers the bar's place on
    OUTPUT (list-outputs): a mapped app window, not minimised, on the
    desktop OUTPUT shows, reaching into its bottom HEIGHT px (None: the
    bar's height now)."""
    if height is None:
        height = HEIGHT
    if view.get("role") != "toplevel" or not view.get("mapped", True) or view.get("minimized"):
        return False
    if view.get("output-id") != output.get("id"):
        return False
    geo = view.get("geometry") or {}
    out = output.get("geometry") or {}
    width, screen = out.get("width", 0), out.get("height", 0)
    x, y = geo.get("x", 0), geo.get("y", 0)
    w, h = geo.get("width", 0), geo.get("height", 0)
    if w <= 0 or h <= 0 or width <= 0 or screen <= 0:
        return False
    # list-views gives places relative to the desktop on screen: a window
    # on another desktop is a screen width or more to the side.
    if x + w <= 0 or x >= width:
        return False
    return y + h > screen - height and y < screen


def fills(view, output):
    """Whether VIEW (window-rules/list-views) fills OUTPUT's screen for the
    "maximized" mode: a mapped app window, not minimised, on the desktop
    OUTPUT shows, that is full screen or maximised (tiled to all four
    edges: `tiled-edges` 15). Asked of the focused window only (focused())."""
    if view.get("role") != "toplevel" or not view.get("mapped", True) or view.get("minimized"):
        return False
    if view.get("output-id") != output.get("id"):
        return False
    if not view.get("fullscreen") and view.get("tiled-edges") != ALL_EDGES:
        return False
    geo = view.get("geometry") or {}
    width = (output.get("geometry") or {}).get("width", 0)
    x, w = geo.get("x", 0), geo.get("width", 0)
    return width > 0 and w > 0 and x + w > 0 and x < width      # on the desktop on screen


def focused(views):
    """The focused app window in VIEWS (window-rules/list-views), or None:
    the only one "overlap" and "maximized" ask about (owner, 2026-12-10)."""
    for view in views or ():
        if isinstance(view, dict) and view.get("role") == "toplevel" and view.get("activated") \
                and not view.get("minimized"):
            return view
    return None


def ease_out(t):
    """Decelerating (cubic): for what comes into view."""
    t = min(1.0, max(0.0, t))
    return 1.0 - (1.0 - t) ** 3


def ease_in(t):
    """Accelerating (cubic): for what leaves."""
    t = min(1.0, max(0.0, t))
    return t * t * t
