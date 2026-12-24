"""Where things are: the picture letterboxed in its window, a window point
as a phone pixel (scrcpy screen.c sc_screen_convert_window_to_frame_coords),
GTK scrolls as scrcpy's scroll amounts, one scroll direction a touchpad
gesture, and the window's picture area as the size the flex display is
asked for.

Follows kite-phone-mac's Geometry.swift. Window sizes and points are GTK's
(logical pixels, top-left origin); the frame is the video's size in phone
pixels. Momentum is left out: KiteOS's compositor plug-in
(kite-phone-keys) already glides a touchpad scroll.
"""
import math

from ..encoder import MAX_SIDE
from .control import Position

# GTK 3 touchpad scrolling as wheel notches. Android scrolls a notch by
# about 64 dp; GDK gives a touchpad's travel as libinput's value / 10 (one
# unit is about ten pixels of travel), so 6.4 units a notch keeps the page
# under the fingers at one dp a point. Not measured on the device yet.
TOUCHPAD_UNITS_PER_NOTCH = 6.4


def _round(x):
    """Swift's rounded(): halves away from zero."""
    return math.floor(x + 0.5) if x >= 0 else -math.floor(-x + 0.5)


def fit_rect(frame_w, frame_h, view_w, view_h):
    """The picture's rectangle (x, y, w, h) in a view: the frame scaled to
    fit and centred (scrcpy's letterbox). The whole view before the frame
    size is known."""
    if frame_w <= 0 or frame_h <= 0 or view_w <= 0 or view_h <= 0:
        return 0.0, 0.0, float(max(view_w, 0)), float(max(view_h, 0))
    scale = min(view_w / frame_w, view_h / frame_h)
    w, h = frame_w * scale, frame_h * scale
    return (view_w - w) / 2, (view_h - h) / 2, w, h


def _int32(v):
    return max(-0x80000000, min(0x7FFFFFFF, v))


def frame_point(px, py, view_w, view_h, frame_w, frame_h):
    """A point in the view as a pixel of the video frame (x, y). Points in
    the letterbox map outside the frame (the server ignores them), as
    scrcpy's do."""
    x0, y0, w, h = fit_rect(frame_w, frame_h, view_w, view_h)
    if w <= 0 or h <= 0:
        return 0, 0
    x = (px - x0) * frame_w / w
    y = (py - y0) * frame_h / h
    return _int32(math.floor(x)), _int32(math.floor(y))


def position(px, py, view_w, view_h, frame_w, frame_h):
    """The control.Position for a view point, or None before the frame size
    is known (or for one too large for the message)."""
    if not (0 < frame_w <= 0xFFFF and 0 < frame_h <= 0xFFFF):
        return None
    x, y = frame_point(px, py, view_w, view_h, frame_w, frame_h)
    return Position(x, y, int(frame_w), int(frame_h))


def _clamp16(v):
    return min(max(v, -16.0), 16.0)


def scroll_amount(dx, dy, touchpad=False, units_per_notch=TOUCHPAD_UNITS_PER_NOTCH):
    """A GTK smooth scroll's deltas (GdkEventScroll delta_x/delta_y: positive
    right and down; a wheel notch is 1) as scrcpy's (hscroll, vscroll):
    positive right and up, one unit a notch, at most 16. A touchpad's
    deltas are travel, not notches: UNITS_PER_NOTCH of them make one."""
    k = 1.0 / units_per_notch if touchpad else 1.0
    return _clamp16(dx * k), _clamp16(-dy * k)


# GdkScrollDirection (GTK 3)
GDK_SCROLL_UP = 0
GDK_SCROLL_DOWN = 1
GDK_SCROLL_LEFT = 2
GDK_SCROLL_RIGHT = 3
GDK_SCROLL_SMOOTH = 4


def scroll_direction_amount(direction):
    """A GTK scroll with a direction (no deltas) as one notch:
    (hscroll, vscroll); (0, 0) for GDK_SCROLL_SMOOTH."""
    return {GDK_SCROLL_UP: (0.0, 1.0), GDK_SCROLL_DOWN: (0.0, -1.0),
            GDK_SCROLL_LEFT: (-1.0, 0.0), GDK_SCROLL_RIGHT: (1.0, 0.0)}.get(direction, (0.0, 0.0))


def display_pixels(points_w, points_h, scale, max_side=MAX_SIDE, limits=None, fps=0):
    """The picture area in points as the display size asked for, in pixels
    (KiteOS follow_display: one dp a point at the screen's scale, so pixels
    = points x scale; SCALE has the window's picture quality in it). With
    LIMITS (encoder.Limits, what the phone's encoder takes) that many, or the
    most of the same shape that fits at FPS frames a second; asked again at
    every resize, so a window made smaller has its whole quality again. When
    the phone has not said: both sides shrink together so the long one is at
    most MAX_SIDE (kite-phone-mac PhoneResolution.maxSide). None when nothing
    is left."""
    if points_w <= 0 or points_h <= 0 or scale <= 0:
        return None
    fw, fh = points_w * scale, points_h * scale
    if limits is not None:
        return limits.largest(fw, fh, fps)
    long_side = max(fw, fh)
    if max_side > 0 and long_side > max_side:
        k = max_side / long_side
        fw, fh = fw * k, fh * k
    w, h = _round(fw), _round(fh)
    if w < 1 or h < 1:
        return None
    return min(w, 0xFFFF), min(h, 0xFFFF)


def keep_aspect(proposed_w, proposed_h, current_w, current_h, aspect_w, aspect_h, min_width):
    """A picture area kept at the picture's shape as the window is resized
    (phone-size mode): the side dragged more leads, the other follows.
    -> (w, h)."""
    if aspect_w <= 0 or aspect_h <= 0:
        return proposed_w, proposed_h
    ratio = aspect_h / aspect_w
    dw, dh = abs(proposed_w - current_w), abs(proposed_h - current_h)
    w = proposed_w if dw >= dh else proposed_h / ratio
    w = max(w, min_width)
    return _round(w), _round(w * ratio)


class ScrollAxisLock:
    """One direction a touchpad gesture: its first few units decide vertical
    or horizontal, and the rest of it moves only that way, so a sideways
    swipe does not scroll up or down too (owner, 2026-12-11). A new gesture
    (the first event after a GTK scroll stop, or a fresh touchpad scroll)
    decides again. Mouse wheels pass as they are.

    DECIDE_AFTER is in GDK's touchpad units: the Mac's 3 points of travel
    are about 0.3 of them (see TOUCHPAD_UNITS_PER_NOTCH)."""
    UNDECIDED = "undecided"
    HORIZONTAL = "horizontal"
    VERTICAL = "vertical"
    DECIDE_AFTER = 0.3

    def __init__(self, decide_after=None):
        self.decide_after = self.DECIDE_AFTER if decide_after is None else decide_after
        self.reset()

    def reset(self):
        self.axis = self.UNDECIDED
        self._x = 0.0
        self._y = 0.0

    def filter(self, dx, dy, began=False, touchpad=True):
        """(dx, dy) with the other axis taken out; (0, 0) while deciding."""
        if not touchpad:
            return dx, dy
        if began:
            self.reset()
        if self.axis == self.UNDECIDED:
            self._x += dx
            self._y += dy
            if abs(self._x) + abs(self._y) < self.decide_after:
                return 0.0, 0.0
            self.axis = self.HORIZONTAL if abs(self._x) > abs(self._y) else self.VERTICAL
            # what was held back while deciding goes with this step
            return (self._x, 0.0) if self.axis == self.HORIZONTAL else (0.0, self._y)
        return (dx, 0.0) if self.axis == self.HORIZONTAL else (0.0, dy)
