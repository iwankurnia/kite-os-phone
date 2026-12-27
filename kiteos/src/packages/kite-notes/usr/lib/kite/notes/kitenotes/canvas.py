"""The writing surface of KiteOS Notes: a notebook's pages one under the
other, zoom and scrolling, and what the pen, a finger and the mouse do.

Input (owner's design, 2026-12-18):
- Touch draws (the default): one finger writes with the chosen tool; two
  fingers move the page and pinch to zoom (a stroke the first finger began is
  taken back when the second arrives). While a pen is near the screen, or
  was lifted under PALM_MS ago, a finger does not write: a palm resting on
  the screen leaves no marks.
- Whenever the pen writes, Touch draws becomes Pen only by itself (owner,
  2026-12-19: "every time a pen writes"); choosing Touch on the switch lasts
  until the pen writes again.
  The palm guard lasts PALM_MS after the last pen event (hovering sends them).
- Pen only: only a pen (or the mouse) writes; one finger moves the page,
  two fingers move and zoom; a quick tap still places or picks a text box
  with the Text tool and clears the selection with the Lasso.
- The pen's eraser end, and its side button held down, erase with the
  eraser's settings whatever the tool. The mouse writes like a pen; the
  middle button moves the page; Ctrl + wheel and a touchpad pinch zoom.

Holding the pen still for SNAP_MS at the end of a pen stroke turns it into
a clean line, rectangle, circle, ellipse or triangle (shapes.recognise);
with the highlighter, into a straight line.

Drawing: each page is kept as a picture at the current zoom (CACHE_PAGES of
them, none over CACHE_PIXELS), so the stroke being written is drawn over a
ready picture and only the area it touches is redrawn. Nothing animates and
no timer runs while nobody writes.
"""
import math
import time

import cairo
from gi.repository import Gdk, GLib, Gtk

import kiteui

from . import edit, model, render, shapes

PPMM = 96 / 25.4                        # screen pixels per millimetre at 100 %
GAP = 24                                # px between pages
TOP = 72                                # px above the first page (room for the tool bar)
SIDE = 32                               # px at either side of the widest page
ZOOM_MIN, ZOOM_MAX = 0.25, 5.0
CACHE_PAGES = 6
CACHE_PIXELS = 18_000_000
PALM_MS = 600
SNAP_MS = 550
SNAP_SLOP_MM = 1.5
MIN_STEP_UNITS = 15                     # 0.15 mm between kept samples
TAP_MS, TAP_SLOP = 300, 12
UNDO_LIMIT = 200
HANDLE = 14                             # px: the resize handle of a selection
KEEP_MS = 1000                          # typed text goes on the page, and to the disk, this long after the first letter not there
PAD = 100                               # units round what is drawn again: a letter's tail, a line's soft edge
SETTLE_MS = 200                         # after the last move or zoom step, the page is drawn sharp again


def _now():
    return time.monotonic() * 1000


def touches(a, b):
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def changed_box(before, after):
    """Where a page looks otherwise with the items AFTER than with those
    BEFORE (edits make new items, they never change one), or None: anywhere."""
    were, are = {id(i) for i in before}, {id(i) for i in after}
    if [id(i) for i in before if id(i) in are] != [id(i) for i in after if id(i) in were]:
        return None                     # another order: what lies over what
    box = None
    for item in [i for i in before if id(i) not in are] + [i for i in after if id(i) not in were]:
        box = render.union(box, render.known_bounds(item))
    return box and (box[0] - PAD, box[1] - PAD, box[2] + PAD, box[3] + PAD)


class Canvas(Gtk.Overlay):
    """callbacks: on_changed(page_id) after a page's items changed;
    on_page(page_id) when the page in view changes; on_state() when undo,
    redo or the selection change; on_menu(event, page_id) for a right click."""

    # what a phone has otherwise (kitemedia/notes.py there)
    top_room = foot_room = TOP      # px above the first page and below the last
    cache_pages, cache_pixels = CACHE_PAGES, CACHE_PIXELS
    grab = HANDLE + 6               # how near a selection's handle a press takes hold of it

    def __init__(self, prefs, on_changed=None, on_page=None, on_state=None, on_menu=None, on_pen=None):
        super().__init__()
        self.prefs = prefs
        self.on_changed = on_changed or (lambda pid: None)
        self.on_page = on_page or (lambda pid: None)
        self.on_state = on_state or (lambda: None)
        self.on_menu = on_menu
        self.on_pen = on_pen            # the first pen stroke while Touch draws (automatic Pen only)
        self.on_kept = lambda: None     # typed words are on the page: write them
        self.nb = None
        self.zoom = 1.0
        self.sx = self.sy = 0.0
        self.layout = []                # [(page_id, y, w, h)] in px at the current zoom, document space
        self.doc_w = self.doc_h = 0
        self.cache = {}                 # page id -> (scale, version, surface)
        self.versions = {}
        self.current = None
        self.active = None              # what the pointer or a finger is doing now
        self.touches = {}               # touch number -> (x, y)
        self.seqs = []
        self.next_seq = 0
        self.gesture = None             # two-finger move/zoom
        self.pen_seen_at = 0            # the last pen event (press, move, hover, lift): the palm guard
        self.pen_available = True       # False on a computer without a pen: Touch draws whatever was chosen
        self.selection = None           # {"page": id, "ids": set}
        self.undo_stack, self.redo_stack = [], []
        self.editing = None             # {"page", "item", "new"} while a text box is typed in
        self.hover = None               # (x, y) of the eraser circle
        self.zoom_settle = 0
        self.clip_items = []

        self.area = Gtk.DrawingArea()
        self.area.set_can_focus(True)
        self.area.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK |
                             Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.SCROLL_MASK |
                             Gdk.EventMask.SMOOTH_SCROLL_MASK | Gdk.EventMask.TOUCH_MASK |
                             Gdk.EventMask.PROXIMITY_IN_MASK | Gdk.EventMask.PROXIMITY_OUT_MASK |
                             Gdk.EventMask.TOUCHPAD_GESTURE_MASK | Gdk.EventMask.KEY_PRESS_MASK |
                             Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.area.get_style_context().add_class("kite-notes-canvas")
        self.area.connect("draw", self._draw)
        self.area.connect("size-allocate", lambda *_: self._allocated())
        self.area.connect("button-press-event", self._press)
        self.area.connect("motion-notify-event", self._motion)
        self.area.connect("button-release-event", self._release)
        self.area.connect("touch-event", self._touch)
        self.area.connect("scroll-event", self._scroll)
        self.area.connect("event", self._other_event)
        self.area.connect("leave-notify-event", lambda *_: self._set_hover(None))
        self.area.connect("grab-broken-event", self.reset_input)
        self.area.connect("unmap", self.reset_input)
        self.add(self.area)

        self.vadj = Gtk.Adjustment()
        self.hadj = Gtk.Adjustment()
        self.vadj.connect("value-changed", lambda a: self._scrolled_to(None, a.get_value()))
        self.hadj.connect("value-changed", lambda a: self._scrolled_to(a.get_value(), None))
        self.vbar = Gtk.Scrollbar(orientation=Gtk.Orientation.VERTICAL, adjustment=self.vadj)
        self.vbar.set_halign(Gtk.Align.END)
        self.vbar.get_style_context().add_class("overlay-indicator")
        self.hbar = Gtk.Scrollbar(orientation=Gtk.Orientation.HORIZONTAL, adjustment=self.hadj)
        self.hbar.set_valign(Gtk.Align.END)
        self.hbar.get_style_context().add_class("overlay-indicator")
        self.add_overlay(self.vbar)
        self.add_overlay(self.hbar)
        self.hbar.set_no_show_all(True)

        self.editor = None
        self.selbar = None              # the selection's action bar (made by the window)

    # ------------------------------------------------------------- notebook --
    def reset_input(self, *_args):
        """Forget every finger, gesture and half-done action (a notebook
        closing, the window losing its grab): a finger that was down then
        must not leave the canvas thinking two fingers are on it."""
        if self.active and self.active.get("kind") == "erase":
            self._cancel()
        self.active = None
        self.touches.clear()
        self.seqs = []
        self.gesture = None

    def set_notebook(self, nb, page_id=None, zoom=None):
        self.finish_text()
        self.reset_input()
        self.nb = nb
        self.cache.clear()
        self.versions.clear()
        self.selection = None
        self._hide_selbar()             # a selection of the notebook before must not leave its bar behind
        self.undo_stack, self.redo_stack = [], []
        self.active = None
        self.current = None
        if nb is None:
            self.layout = []
            self.area.queue_draw()
            return
        width = self.area.get_allocated_width()
        self._fit_pending = None
        if zoom is None:
            if width > 50:
                zoom = self._fit_zoom(width)
            else:                       # not laid out yet: fit once it has a size
                zoom = 1.0
                self._fit_pending = page_id or True
        self.zoom = zoom
        self.sx = self.sy = 0
        self._relayout()
        if page_id in nb.page_ids:
            self.show_page(page_id)
        self._update_current()
        self.on_state()

    def pages_changed(self, keep_view=True):
        """The page list changed (added, removed, moved, size or pattern)."""
        self.cache.clear()
        self._relayout(keep=keep_view)
        self._update_current()

    def page_changed(self, page_id, box=None):
        """BOX (model units): nothing else on it has changed, nor what is
        lifted off it; only that part is drawn again. A full page costs a
        hundred times what a word on it does."""
        old = self.versions.get(page_id, 0)
        self.versions[page_id] = old + 1
        if box is None or not self._mend(page_id, old, box):
            self.cache.pop(page_id, None)
            box = None
        self._queue_page(page_id, box)

    def _mend(self, pid, old, box):
        """The picture of a page of version OLD, brought up to date in BOX."""
        cached = self.cache.get(pid)
        if not cached or cached[1][0] != old or self.nb is None or pid not in self.nb.page_ids:
            return False
        skip = self._skip_ids(pid)
        other = cached[1][1] ^ skip     # lifted since, or put back
        for item in self.nb.page(pid)["items"] if other else ():
            if item.get("id") in other:
                box = render.union(box, changed_box([item], []))
        self._draw_part(cached[2], pid, cached[0], box, skip)
        self.cache[pid] = (cached[0], (old + 1, frozenset(skip)), cached[2])
        return True

    def _draw_part(self, surface, pid, scale, box, skip):
        """BOX of a page, from its paper up, on SURFACE; to whole pixels, so
        that nothing shows where it ends."""
        fine, k = self.area.get_scale_factor(), scale / model.UNIT
        x0, y0 = (math.floor(v * k * fine) / fine for v in box[:2])
        x1, y1 = (math.ceil(v * k * fine) / fine for v in box[2:])
        cr = cairo.Context(surface)
        cr.rectangle(x0, y0, x1 - x0, y1 - y0)
        cr.clip()
        render.draw_page_items(cr, self.nb, pid, self._page_near(pid, (x0 / k, y0 / k, x1 / k, y1 / k)), scale, skip=skip)
        surface.flush()

    def _page_near(self, pid, box):
        """The page with only what can be seen in BOX (a letter's tail reaches out of its item)."""
        page = self.nb.page(pid)
        box = (box[0] - PAD, box[1] - PAD, box[2] + PAD, box[3] + PAD)
        return dict(page, items=[i for i in page.get("items", ()) if touches(render.known_bounds(i), box)])

    def _fit_zoom(self, width):
        """The page width filling the view (never above 150 %), on a narrow
        window down to ZOOM_MIN."""
        widest = max((self.nb.size_mm(p)[0] for p in self.nb.page_ids), default=210)
        return min(1.5, max(ZOOM_MIN, (width - 2 * self.side_room(width)) / (widest * PPMM)))

    @staticmethod
    def side_room(width):
        """What stays free at either side of a page that fills the view."""
        return min(SIDE, width * 0.03)

    def _allocated(self):
        pending = getattr(self, "_fit_pending", None)
        if pending and self.nb and self.area.get_allocated_width() > 50:
            self._fit_pending = None
            self.zoom = self._fit_zoom(self.area.get_allocated_width())
            self._relayout()
            if pending is not True:
                self.show_page(pending)
            return
        self._relayout(keep=True)

    @property
    def scale(self):
        return self.zoom * PPMM

    # ------------------------------------------------------------- layout --
    def _relayout(self, keep=False):
        anchor = None
        if keep and self.layout and self.nb:
            anchor = self._view_anchor()
        self.layout = []
        y = self.top_room
        widest = 0
        if self.nb:
            for pid in self.nb.page_ids:
                w_mm, h_mm = self.nb.size_mm(pid)
                w, h = w_mm * self.scale, h_mm * self.scale
                self.layout.append((pid, y, w, h))
                y += h + GAP
                widest = max(widest, w)
        vw = self.area.get_allocated_width()
        self.doc_w = widest + 2 * (self.side_room(vw) if vw > 50 else SIDE)
        self.doc_h = y - GAP + self.foot_room if self.layout else 0
        if anchor:
            self._restore_anchor(anchor)
        self._clamp()
        self._sync_adjustments()
        self._place_editor()
        self._moved()

    def _view_anchor(self):
        """The page and the place in it at the top-left of the view, so a
        zoom or a new window size keeps it in place."""
        for pid, y, w, h in self.layout:
            if y + h >= self.sy:
                return pid, (self.sy - y) / self.scale, None
        return None

    def _restore_anchor(self, anchor):
        pid, dy_mm, _ = anchor
        for p, y, w, h in self.layout:
            if p == pid:
                self.sy = y + dy_mm * self.scale
                return

    def _view_size(self):
        return self.area.get_allocated_width(), self.area.get_allocated_height()

    def _clamp(self):
        vw, vh = self._view_size()
        self.sx = max(0, min(self.sx, max(0, self.doc_w - vw)))
        self.sy = max(0, min(self.sy, max(0, self.doc_h - vh)))

    def _sync_adjustments(self):
        vw, vh = self._view_size()
        self._syncing = True
        self.vadj.configure(self.sy, 0, max(self.doc_h, vh), 40, vh * 0.9, vh)
        self.hadj.configure(self.sx, 0, max(self.doc_w, vw), 40, vw * 0.9, vw)
        self._syncing = False
        self.vbar.set_visible(self.doc_h > vh + 1)
        self.hbar.set_visible(self.doc_w > vw + 1)

    def _scrolled_to(self, x, y):
        if getattr(self, "_syncing", False):
            return
        if x is not None:
            self.sx = x
        if y is not None:
            self.sy = y
        self._after_scroll()

    # -- moving (scrolling, panning, zooming): the pictures we have, stretched --
    # (owner, 2026-12-19: "zoom is laggy when page full": every step of a pinch
    # drew the whole page again at the new size; now the page's picture is
    # stretched while it moves, and drawn sharp once, SETTLE_MS after it stops)
    def _moving(self):
        return _now() < getattr(self, "_moving_until", 0)

    def _mark_moving(self):
        self._moving_until = _now() + SETTLE_MS
        if not getattr(self, "_settle_source", 0):
            self._settle_source = GLib.timeout_add(SETTLE_MS, self._settled)

    def _settled(self):
        left = getattr(self, "_moving_until", 0) - _now()
        if left > 5:                    # moved again meanwhile: wait for the rest
            self._settle_source = GLib.timeout_add(int(left) + 1, self._settled)
            return False
        self._settle_source = 0
        self._still()
        return False

    def _moved(self):
        """The pages are somewhere else, or of another size."""
        self.area.queue_draw()

    def _still(self):
        """Nothing has moved for SETTLE_MS: now sharp, at the size it stopped at."""
        self.area.queue_draw()

    def scroll_by(self, dx, dy):
        self._mark_moving()
        self.sx += dx
        self.sy += dy
        self._clamp()
        self._sync_adjustments()
        self._after_scroll()

    def _after_scroll(self):
        self._place_editor()
        self._place_selbar()
        self._update_current()
        self._moved()

    def page_x(self, w):
        vw, _vh = self._view_size()
        return (max(vw, self.doc_w) - w) / 2 - self.sx

    def page_rect(self, page_id):
        """(x, y, w, h) of a page in the view."""
        for pid, y, w, h in self.layout:
            if pid == page_id:
                return self.page_x(w), y - self.sy, w, h
        return None

    def page_at(self, vx, vy, near=False):
        """The page under a point of the view, and the point in model units on
        it. NEAR: the closest page when the point is between pages."""
        best = None
        for pid, y, w, h in self.layout:
            x = self.page_x(w)
            top = y - self.sy
            if x <= vx <= x + w and top <= vy <= top + h:
                return pid, self.to_units(pid, vx, vy)
            if near:
                dist = 0 if top <= vy <= top + h else min(abs(vy - top), abs(vy - top - h))
                if best is None or dist < best[0]:
                    best = (dist, pid)
        if best:
            return best[1], self.to_units(best[1], vx, vy)
        return None, (0, 0)

    def to_units(self, page_id, vx, vy):
        x, y, _w, _h = self.page_rect(page_id)
        k = model.UNIT / self.scale
        return ((vx - x) * k, (vy - y) * k)

    def to_view(self, page_id, ux, uy):
        x, y, _w, _h = self.page_rect(page_id)
        k = self.scale / model.UNIT
        return (x + ux * k, y + uy * k)

    def _update_current(self):
        _vw, vh = self._view_size()
        middle = self.sy + vh / 3
        found = None
        for pid, y, w, h in self.layout:
            if y <= middle <= y + h + GAP or found is None:
                found = pid
            if y > middle:
                break
        if found != self.current:
            self.current = found
            self.on_page(found)

    def show_page(self, page_id):
        for pid, y, w, h in self.layout:
            if pid == page_id:
                self.sy = y - self.top_room + 8
                self._clamp()
                self._sync_adjustments()
                self._after_scroll()
                return

    def set_zoom(self, zoom, vx=None, vy=None):
        """Zoom around a point of the view (its middle when not given)."""
        zoom = max(ZOOM_MIN, min(ZOOM_MAX, zoom))
        if abs(zoom - self.zoom) < 1e-4 or not self.nb:
            return
        vw, vh = self._view_size()
        vx = vw / 2 if vx is None else vx
        vy = vh / 2 if vy is None else vy
        pid, (ux, uy) = self.page_at(vx, vy, near=True)
        self._mark_moving()
        self.zoom = zoom
        self._relayout()
        if pid:
            x, y, w, h = self.page_rect(pid)
            nx, ny = x + ux * self.scale / model.UNIT, y + uy * self.scale / model.UNIT
            self.sx += nx - vx
            self.sy += ny - vy
            self._clamp()
            self._sync_adjustments()
        self._after_scroll()

    def fit_width(self):
        vw, _vh = self._view_size()
        self.set_zoom(self._fit_zoom(vw))

    # ------------------------------------------------------------- drawing --
    def _page_surface(self, cr, pid, w, h, moving=False):
        """(picture, its scale) of a page. At the current zoom when it fits in
        CACHE_PIXELS; a page bigger than that (zoomed far in) is kept smaller.
        While MOVING, a picture of the right contents at another zoom is used
        as it is (stretched) rather than drawn again."""
        scale = self.scale
        version = self._page_version(pid)
        cached = self.cache.get(pid)
        factor = self.area.get_scale_factor()
        fits = w * h * factor * factor <= self.cache_pixels
        want = scale if fits else scale * math.sqrt(self.cache_pixels / (w * h * factor * factor))
        if cached and cached[1] == version and (abs(cached[0] - want) < 1e-6 or moving):
            return cached[2], cached[0], False
        if cached and cached[1] == version:
            # the right contents at another zoom (a zoom has just stopped): the
            # sharp picture is drawn on a worker thread while this one is shown
            # stretched, so the app keeps reading the pen's events (Wayfire
            # drops an app that stops reading for about half a second)
            self._render_later(pid, want, version, factor)
            return cached[2], cached[0], True
        surface = self._new_picture(*self.nb.size_mm(pid), want, factor)
        render.draw_page(cairo.Context(surface), self.nb, pid, want, skip=self._skip_ids(pid))
        self._keep_picture(pid, want, version, surface)
        return surface, want, False

    @staticmethod
    def _new_picture(w_mm, h_mm, scale, factor):
        """An empty picture for a page (any thread)."""
        surface = cairo.ImageSurface(cairo.FORMAT_RGB24, int(math.ceil(w_mm * scale * factor)),
                                     int(math.ceil(h_mm * scale * factor)))
        surface.set_device_scale(factor, factor)
        return surface

    def _keep_picture(self, pid, scale, version, surface):
        self.cache[pid] = (scale, version, surface)
        while self._too_many():
            far = max(self.cache, key=lambda p: abs(self._page_index(p) - self._page_index(self.current)))
            if far == pid:
                break
            del self.cache[far]

    def _too_many(self):
        return len(self.cache) > self.cache_pages

    def _render_later(self, pid, want, version, factor):
        key = (pid, round(want, 6), version)
        pending = getattr(self, "_rendering", None)
        if pending is None:
            pending = self._rendering = set()
        if key in pending:
            return
        pending.add(key)
        nb = self.nb
        w_mm, h_mm = nb.size_mm(pid)
        skip = self._skip_ids(pid)
        items = list(nb.page(pid).get("items", []))     # a snapshot: edits replace the list, never change it

        def work():
            surface = self._new_picture(w_mm, h_mm, want, factor)
            page = dict(nb.page(pid), items=items)
            render.draw_page_items(cairo.Context(surface), nb, pid, page, want, skip=skip)
            return surface

        def done(surface):
            pending.discard(key)
            if self.nb is nb and pid in nb.page_ids and self._page_version(pid) == version:
                self._keep_picture(pid, want, version, surface)
                self._picture_came(pid)
            return False

        def failed(_error):
            pending.discard(key)
            return False
        kiteui.run_async(work, done, failed)

    def _page_version(self, pid):
        """What a page's picture has to show: its changes counted, and what is lifted off it."""
        return self.versions.get(pid, 0), frozenset(self._skip_ids(pid))

    def _picture_came(self, pid):
        self._queue_page(pid)

    def cached_page(self, pid):
        """(picture, scale) of the page as the canvas has it now, nothing
        lifted off it, or None: the side column makes its small picture from it."""
        cached = self.cache.get(pid)
        if cached and cached[1] == (self.versions.get(pid, 0), frozenset()):
            return cached[2], cached[0]
        return None

    def _page_index(self, pid):
        try:
            return self.nb.page_ids.index(pid)
        except (ValueError, AttributeError):
            return 0

    def _skip_ids(self, pid):
        skip = set()
        if self.selection and self.selection["page"] == pid and self.active and \
                self.active.get("kind") in ("move", "scale"):
            skip |= self.selection["ids"]
        if self.editing and self.editing["page"] == pid:
            skip.add(self.editing["item"]["id"])
        return skip

    def _draw(self, area, cr):
        ctx = area.get_style_context()
        vw, vh = self._view_size()
        Gtk.render_background(ctx, cr, 0, 0, vw, vh)
        if not self.nb:
            return False
        clip = cr.clip_extents()
        # On the screen's own pixels: the page's picture is then copied. Between two of them each pixel is mixed from
        # four, in each frame of a scroll (measured for the phone, 2026-12-26: more than half of the work).
        fine = area.get_scale_factor()
        for pid, y, w, h in self.layout:
            x, top = round(self.page_x(w) * fine) / fine, round((y - self.sy) * fine) / fine
            if top > clip[3] or top + h < clip[1]:
                continue
            cr.save()
            # a soft edge round the paper
            cr.set_source_rgba(0, 0, 0, 0.08)
            cr.rectangle(x - 1, top - 1, w + 2, h + 3)
            cr.rectangle(x, top, w, h)          # (not under the paper too)
            cr.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
            cr.fill()
            cr.set_fill_rule(cairo.FILL_RULE_WINDING)
            skip = self._skip_ids(pid)
            # with items lifted (moved, typed in), the page under them is kept as a
            # picture too: a PDF page is not drawn again for every move
            moving = self._moving()
            surface, pic_scale, sharp_coming = self._page_surface(cr, pid, w, h, moving)
            cr.translate(x, top)
            if abs(pic_scale - self.scale) < 1e-6:
                cr.set_source_surface(surface, 0, 0)
                cr.get_source().set_filter(cairo.FILTER_NEAREST)
                cr.paint()
            elif moving or sharp_coming:    # zooming, moving, or the sharp one still being drawn: stretched
                cr.save()
                cr.rectangle(0, 0, w, h)
                cr.clip()
                cr.scale(self.scale / pic_scale, self.scale / pic_scale)
                cr.set_source_surface(surface, 0, 0)
                cr.get_source().set_filter(cairo.FILTER_BILINEAR)
                cr.paint()
                cr.restore()
            else:                       # zoomed further than one picture can hold: drawn directly, sharp
                cr.save()
                cr.rectangle(0, 0, w, h)
                cr.clip()
                self._draw_near(cr, pid, skip)
                cr.restore()
            self._draw_overlays(cr, pid, w, h)
            cr.restore()
        return False

    def _draw_near(self, cr, pid, skip):
        """A page that is too large for one picture, where CR may draw."""
        k = model.UNIT / self.scale
        page = self._page_near(pid, tuple(v * k for v in cr.clip_extents()))
        render.draw_page_items(cr, self.nb, pid, page, self.scale, skip=skip)

    def _draw_overlays(self, cr, pid, w, h):
        """What is not on the page yet: the stroke being written, the lasso,
        the selection's frame, the eraser."""
        scale = self.scale
        k = scale / model.UNIT
        a = self.active
        if a and a.get("page") == pid:
            if a["kind"] == "stroke" and a.get("layer") is not None and a["layer"][0] == scale:
                # the stroke being written: its own layer, grown a piece at a time
                cr.set_source_surface(a["layer"][1], 0, 0)
                if a["item"].get("pen") == "pencil":    # through the paper's grain, as it will stay
                    bx0, by0, bx1, by1 = render.item_bounds(a["item"])
                    kk = scale / model.UNIT             # only over the stroke: the grain costs by area
                    cr.save()
                    cr.rectangle(bx0 * kk - 2, by0 * kk - 2, (bx1 - bx0) * kk + 4, (by1 - by0) * kk + 4)
                    cr.clip()
                    cr.push_group()
                    cr.mask(render.pencil_grain(scale))
                    cr.pop_group_to_source()
                    cr.mask(render.pencil_cloud(scale))
                    cr.restore()
                else:
                    cr.paint_with_alpha(self._live_alpha(a["item"]))
            elif a["kind"] == "stroke" and len(a["points"]) >= 3:
                item = a["item"]
                if item["tool"] == "highlighter":
                    cr.push_group()
                    render.draw_stroke(cr, item, scale)
                    cr.pop_group_to_source()
                    cr.paint_with_alpha(render.HIGHLIGHTER_ALPHA)
                else:
                    render.draw_stroke(cr, item, scale)
            elif a["kind"] == "lasso" and len(a["poly"]) > 1:
                cr.save()
                cr.set_line_width(1.5)
                cr.set_dash([5, 4])
                cr.set_source_rgba(0.15, 0.45, 0.9, 0.9)
                cr.move_to(a["poly"][0][0] * k, a["poly"][0][1] * k)
                for x, y in a["poly"][1:]:
                    cr.line_to(x * k, y * k)
                cr.close_path()
                cr.stroke_preserve()
                cr.set_source_rgba(0.15, 0.45, 0.9, 0.06)
                cr.fill()
                cr.restore()
            elif a["kind"] in ("move", "scale"):
                render.draw_items(cr, self.nb, a["preview"], scale)
            elif a["kind"] == "shape" and a.get("item"):
                render.draw_stroke(cr, a["item"], scale)
        if self.selection and self.selection["page"] == pid:
            items = self._selected_items()
            if a and a.get("kind") in ("move", "scale") and a.get("page") == pid:
                items = a["preview"]
            box = edit.bounds(items)
            if box:
                x0, y0, x1, y1 = (v * k for v in box)
                cr.save()
                cr.set_line_width(1.5)
                cr.set_dash([6, 4])
                cr.set_source_rgba(0.15, 0.45, 0.9, 1)
                cr.rectangle(x0 - 4, y0 - 4, x1 - x0 + 8, y1 - y0 + 8)
                cr.stroke()
                cr.set_dash([])
                cr.set_source_rgba(1, 1, 1, 1)
                cr.arc(x1 + 4, y1 + 4, HANDLE / 2, 0, 2 * math.pi)
                cr.fill_preserve()
                cr.set_source_rgba(0.15, 0.45, 0.9, 1)
                cr.set_line_width(2)
                cr.stroke()
                cr.restore()
        if self.editing and self.editing["page"] == pid and self.editor:
            item = self.editing["item"]
            h = self.editor.get_size_request()[1]
            cr.save()
            cr.set_line_width(1)
            cr.set_dash([4, 3])
            cr.set_source_rgba(0.15, 0.45, 0.9, 0.8)
            cr.rectangle(item["x"] * k - 3.5, item["y"] * k - 3.5, item["w"] * k + 7, max(h, 10) + 7)
            cr.stroke()
            cr.restore()
        if self.hover and self.hover[0] == pid:
            _p, ux, uy, radius = self.hover
            cr.save()
            cr.set_source_rgba(0.2, 0.2, 0.25, 0.7)
            cr.set_line_width(1)
            cr.arc(ux * k, uy * k, max(3, radius * k), 0, 2 * math.pi)
            cr.stroke()
            cr.restore()

    def _queue_page(self, pid, box=None):
        """Redraw a page, or only BOX (model units) of it."""
        rect = self.page_rect(pid) if pid else None
        if not rect:
            self.area.queue_draw()
            return
        x, y, w, h = rect
        if box is None:
            self.area.queue_draw_area(int(x) - 2, int(y) - 2, int(w) + 5, int(h) + 5)
            return
        k = self.scale / model.UNIT
        x0, y0, x1, y1 = box
        self.area.queue_draw_area(int(x + x0 * k) - 3, int(y + y0 * k) - 3,
                                  int((x1 - x0) * k) + 7, int((y1 - y0) * k) + 7)

    # ------------------------------------------------------------- input --
    @staticmethod
    def _source(event):
        device = event.get_source_device()
        source = device.get_source() if device else Gdk.InputSource.MOUSE
        tool = event.get_device_tool() if hasattr(event, "get_device_tool") else None
        if tool is not None:
            kind = tool.get_tool_type()
            if kind == Gdk.DeviceToolType.ERASER:
                return Gdk.InputSource.ERASER
            if kind in (Gdk.DeviceToolType.PEN, Gdk.DeviceToolType.BRUSH, Gdk.DeviceToolType.PENCIL):
                return Gdk.InputSource.PEN
        return source

    @staticmethod
    def _pressure(event):
        """The pen's pressure as 1-255 (half way when there is none). PyGObject
        gives get_axis() as (found, value) on a Gdk.Event but as the bare value
        on the Gdk.EventButton/EventMotion a handler receives (found on the
        Fujitsu's Wacom pen, 2026-12-19: every pen stroke failed on it)."""
        try:
            result = event.get_axis(Gdk.AxisUse.PRESSURE)
        except (TypeError, AttributeError):
            return model.PRESSURE_MAX // 2
        if isinstance(result, tuple):
            found, value = (result + (None,))[:2] if len(result) < 2 else result[:2]
        else:
            found, value = result is not None, result
        try:
            value = float(value)
        except (TypeError, ValueError):
            return model.PRESSURE_MAX // 2
        if found and value > 0:
            return int(max(1, min(model.PRESSURE_MAX, value * model.PRESSURE_MAX)))
        return model.PRESSURE_MAX // 2

    @staticmethod
    def _state(event):
        """The modifier and button state of an event, whichever form PyGObject
        hands it in (a flags value, or a (found, state) pair)."""
        state = getattr(event, "state", None)
        if state is None and hasattr(event, "get_state"):
            state = event.get_state()
        if isinstance(state, tuple):
            state = state[-1]
        try:
            return Gdk.ModifierType(int(state))
        except (TypeError, ValueError):
            return Gdk.ModifierType(0)

    def _other_event(self, _area, event):
        kind = event.type
        if kind in (Gdk.EventType.PROXIMITY_IN, Gdk.EventType.PROXIMITY_OUT):
            self.pen_seen_at = _now()
            if kind == Gdk.EventType.PROXIMITY_OUT:
                self._set_hover(None)
        elif kind == Gdk.EventType.TOUCHPAD_PINCH:
            phase = event.phase
            if phase == Gdk.TouchpadGesturePhase.BEGIN:
                self._pinch_zoom = self.zoom
            elif phase == Gdk.TouchpadGesturePhase.UPDATE and getattr(self, "_pinch_zoom", None):
                self.set_zoom(self._pinch_zoom * event.scale, event.x, event.y)
            else:
                self._pinch_zoom = None
            return True
        return False

    def _press(self, _area, event):
        if event.type != Gdk.EventType.BUTTON_PRESS or not self.nb:
            return True
        source = self._source(event)
        if source == Gdk.InputSource.TOUCHSCREEN:
            return True                 # fingers come through touch-event
        self.area.grab_focus()
        if source in (Gdk.InputSource.PEN, Gdk.InputSource.ERASER):
            self.pen_seen_at = _now()
            if self.on_pen and self.prefs["mode"] == "touch" and self.pen_available:
                self.on_pen()           # every time the pen writes: Pen only (owner, 2026-12-19)
        if event.button == 2 and source not in (Gdk.InputSource.PEN, Gdk.InputSource.ERASER):
            self.active = {"kind": "pan", "x": event.x, "y": event.y, "who": "pointer"}
            return True
        if event.button == 3 and source not in (Gdk.InputSource.PEN, Gdk.InputSource.ERASER):
            pid, _u = self.page_at(event.x, event.y, near=True)
            if self.on_menu:
                self.on_menu(event, pid)
            return True
        pen = source in (Gdk.InputSource.PEN, Gdk.InputSource.ERASER)
        if pen and event.button != 1:
            return True                 # a side button pressed while the pen hovers: only its state counts (below)
        side = self._state(event) & (Gdk.ModifierType.BUTTON2_MASK | Gdk.ModifierType.BUTTON3_MASK) if pen else 0
        erase = source == Gdk.InputSource.ERASER or bool(side)
        self._begin("pointer", event.x, event.y, self._pressure(event) if source in (
            Gdk.InputSource.PEN, Gdk.InputSource.ERASER) else None, erase=erase)
        return True

    def _motion(self, _area, event):
        source = self._source(event)
        if source == Gdk.InputSource.TOUCHSCREEN:
            return True
        if source in (Gdk.InputSource.PEN, Gdk.InputSource.ERASER):
            self.pen_seen_at = _now()       # hovering sends these all the time the pen is near
        if self.active and self.active.get("who") == "pointer":
            pressure = self._pressure(event) if source in (Gdk.InputSource.PEN, Gdk.InputSource.ERASER) else None
            self._move("pointer", event.x, event.y, pressure)
        else:
            tool = "eraser" if source == Gdk.InputSource.ERASER else self.prefs["tool"]
            if tool == "eraser" and self.nb:
                pid, (ux, uy) = self.page_at(event.x, event.y)
                self._set_hover((pid, ux, uy, self.prefs["eraser"]["size"]) if pid else None)
            elif self.hover:
                self._set_hover(None)
        return True

    def _release(self, _area, event):
        source = self._source(event)
        if source == Gdk.InputSource.TOUCHSCREEN:
            return True
        if source in (Gdk.InputSource.PEN, Gdk.InputSource.ERASER):
            self.pen_seen_at = _now()
        if self.active and self.active.get("who") == "pointer":
            self._end("pointer", event.x, event.y)
        return True

    def _seq_id(self, seq):
        for s, n in self.seqs:
            if s == seq:
                return n
        n = self.next_seq
        self.next_seq += 1
        self.seqs.append((seq, n))
        return n

    def _forget_seq(self, n):
        self.seqs = [(s, m) for s, m in self.seqs if m != n]

    def _touch(self, _area, event):
        kind = event.type
        if not self.nb and kind not in (Gdk.EventType.TOUCH_END, Gdk.EventType.TOUCH_CANCEL):
            return True
        n = self._seq_id(event.sequence)
        x, y = event.x, event.y
        if kind == Gdk.EventType.TOUCH_BEGIN:
            self.area.grab_focus()
            self.touches[n] = (x, y)
            if len(self.touches) >= 2:
                self._start_gesture()
            elif self._finger_writes() and not self._palm_guard():
                self._begin(n, x, y, None)
            else:
                self.active = {"kind": "finger", "who": n, "x": x, "y": y, "x0": x, "y0": y, "t": _now(),
                               "moved": False}
        elif kind == Gdk.EventType.TOUCH_UPDATE:
            if n not in self.touches:
                return True
            self.touches[n] = (x, y)
            if self.gesture:
                self._update_gesture()
            elif self.active and self.active.get("who") == n:
                self._move(n, x, y, None)
        elif kind in (Gdk.EventType.TOUCH_END, Gdk.EventType.TOUCH_CANCEL):
            self.touches.pop(n, None)
            self._forget_seq(n)
            if self.gesture:
                if len(self.touches) < 2:
                    self._end_gesture()
            elif self.active and self.active.get("who") == n:
                if kind == Gdk.EventType.TOUCH_CANCEL:
                    self._cancel()
                else:
                    self._end(n, x, y)
        return True

    def _finger_writes(self):
        """Touch draws, or a computer without a pen (where Pen only would leave
        nothing that writes)."""
        return self.prefs["mode"] == "touch" or not self.pen_available

    def _palm_guard(self):
        # by time, not by proximity: GTK 3 on KiteOS's Wayfire never delivers the
        # pen's proximity-out to the widget (Fujitsu, 2026-12-19), so a "pen is
        # near" flag stayed set and no finger could write again in Touch draws
        return _now() - self.pen_seen_at < PALM_MS

    def _start_gesture(self):
        # a stroke the first finger began is taken back: two fingers move the page
        if self.active and self.active.get("who") != "pointer":
            self._cancel()
        pts = list(self.touches.values())[:2]
        (x1, y1), (x2, y2) = pts
        self.gesture = {"cx": (x1 + x2) / 2, "cy": (y1 + y2) / 2, "d": max(1.0, math.hypot(x2 - x1, y2 - y1)),
                        "zoom": self.zoom}

    def _update_gesture(self):
        pts = list(self.touches.values())[:2]
        if len(pts) < 2:
            return
        (x1, y1), (x2, y2) = pts
        cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
        d = max(1.0, math.hypot(x2 - x1, y2 - y1))
        g = self.gesture
        self.scroll_by(g["cx"] - cx, g["cy"] - cy)
        g["cx"], g["cy"] = cx, cy
        target = g["zoom"] * d / g["d"]
        if abs(target - self.zoom) / self.zoom > 0.01:
            self.set_zoom(target, cx, cy)

    def _end_gesture(self):
        self.gesture = None
        self.active = None
        self.touches.clear() if not self.touches else None

    # -- what a press, a move and a lift do, for every kind of pointer --
    def _tool(self, erase):
        return "eraser" if erase else self.prefs["tool"]

    def _begin(self, who, vx, vy, pressure, erase=False):
        if self.active:                 # a press while something is half done: that one ends properly first
            if self.active.get("kind") == "erase" and self.active.get("changed"):
                a = self.active
                self.active = None
                self._record(a["page"], a["before"], list(self.nb.page(a["page"])["items"]))
            else:
                self._cancel()
        self.finish_text_unless_at(vx, vy)
        tool = self._tool(erase)
        if tool == "text":
            self.active = {"kind": "tap-text", "who": who, "x0": vx, "y0": vy, "t": _now()}
            return
        pid, (ux, uy) = self.page_at(vx, vy)
        if tool == "lasso":
            if self.selection:
                hit = self._selection_hit(vx, vy)
                if hit:
                    items = self._selected_items()
                    self.active = {"kind": hit, "who": who, "page": self.selection["page"],
                                   "start": self.to_units(self.selection["page"], vx, vy),
                                   "box": edit.bounds(items), "items": items, "preview": items}
                    self._hide_selbar()
                    self.page_changed(self.selection["page"], changed_box(items, []))
                    return
            self.clear_selection()
            if pid is None:
                return
            self.active = {"kind": "lasso", "who": who, "page": pid, "poly": [(ux, uy)], "x0": vx, "y0": vy}
            return
        if pid is None or self._unreadable(pid):        # it takes nothing
            self.active = {"kind": "none", "who": who}
            return
        self.clear_selection()
        if tool == "shape":
            conf = self.prefs["shape"]
            self.active = {"kind": "shape", "who": who, "page": pid, "start": (ux, uy), "item": None,
                           "conf": dict(conf)}
            return
        if tool == "eraser":
            self.active = {"kind": "erase", "who": who, "page": pid, "last": (ux, uy),
                           "before": list(self.nb.page(pid)["items"]), "changed": False}
            self._erase_at(pid, ux, uy)
            return
        conf = self.prefs[tool]
        p = pressure if pressure is not None else model.PRESSURE_MAX // 2
        item = {"id": model.new_id(), "type": "stroke", "tool": tool, "colour": conf["colour"],
                "width": int(conf["width"]), "points": [int(ux), int(uy), p], "t": model.now_ms()}
        if tool == "pen":
            item["pen"] = conf.get("style", "ballpoint")
        self.active = {"kind": "stroke", "who": who, "page": pid, "item": item, "points": item["points"],
                       "anchor": (ux, uy), "snap": 0, "snapped": False, "pressure": pressure is not None,
                       "layer": None}
        self._live_layer(self.active)
        self._arm_snap()
        self._queue_page(pid, render.item_bounds(item))

    def _move(self, who, vx, vy, pressure):
        a = self.active
        if not a or a.get("who") != who:
            return
        kind = a["kind"]
        if kind == "pan":
            self.scroll_by(a["x"] - vx, a["y"] - vy)
            a["x"], a["y"] = vx, vy
        elif kind == "finger":
            if not a["moved"] and math.hypot(vx - a["x0"], vy - a["y0"]) > TAP_SLOP:
                a["moved"] = True
            if a["moved"]:
                self.scroll_by(a["x"] - vx, a["y"] - vy)
                a["x"], a["y"] = vx, vy
        elif kind == "stroke":
            if a["snapped"]:
                return
            ux, uy = self.to_units(a["page"], vx, vy)
            pts = a["points"]
            if math.hypot(ux - pts[-3], uy - pts[-2]) < MIN_STEP_UNITS:
                return
            p = pressure if pressure is not None else model.PRESSURE_MAX // 2
            before = (min(pts[-3], ux), min(pts[-2], uy), max(pts[-3], ux), max(pts[-2], uy))
            pts.extend((int(ux), int(uy), p))
            if self._live_layer(a) is not None:
                self._live_pieces(a, len(pts) // 3 - 1)
            pad = a["item"]["width"] * 1.6 + 30
            self._queue_page(a["page"], (before[0] - pad, before[1] - pad, before[2] + pad, before[3] + pad))
            if math.hypot(ux - a["anchor"][0], uy - a["anchor"][1]) > SNAP_SLOP_MM * model.UNIT:
                a["anchor"] = (ux, uy)
                self._arm_snap()
        elif kind == "shape":
            ux, uy = self.to_units(a["page"], vx, vy)
            conf = a["conf"]
            pts = shapes.make(conf.get("kind", "rectangle"), a["start"][0], a["start"][1], ux, uy,
                              width=int(conf.get("width", 50)))
            old = render.item_bounds(a["item"]) if a["item"] else None
            a["item"] = None if pts is None else {
                "id": a["item"]["id"] if a["item"] else model.new_id(), "type": "stroke", "tool": "pen",
                "pen": "marker", "shape": conf.get("kind", "rectangle"), "colour": conf.get("colour", "#1d3a8a"),
                "width": int(conf.get("width", 50)), "points": pts, "t": model.now_ms()}
            new = render.item_bounds(a["item"]) if a["item"] else None
            box = render.union(old, new)
            if box:
                self._queue_page(a["page"], box)
        elif kind == "erase":
            ux, uy = self.to_units(a["page"], vx, vy)
            # along the whole way from the last sample: a quick swipe moves
            # further than the eraser is wide between two motion events
            lx, ly = a.get("last", (ux, uy))
            step = max(20.0, self.prefs["eraser"]["size"] * 0.5)
            count = max(1, int(math.hypot(ux - lx, uy - ly) / step))
            for i in range(1, count + 1):
                self._erase_at(a["page"], lx + (ux - lx) * i / count, ly + (uy - ly) * i / count)
            a["last"] = (ux, uy)
        elif kind == "lasso":
            ux, uy = self.to_units(a["page"], vx, vy)
            if math.hypot(ux - a["poly"][-1][0], uy - a["poly"][-1][1]) > 50:
                a["poly"].append((ux, uy))
                self._queue_page(a["page"])
        elif kind in ("move", "scale"):
            ux, uy = self.to_units(a["page"], vx, vy)
            sx, sy = a["start"]
            if kind == "move":
                a["preview"] = edit.move(a["items"], ux - sx, uy - sy)
            else:
                x0, y0, x1, y1 = a["box"]
                f = max(0.1, min(((ux - x0) / max(1, sx - x0)), ((uy - y0) / max(1, sy - y0))))
                a["preview"] = edit.scale(a["items"], x0, y0, f, f)
            self._queue_page(a["page"])

    def _end(self, who, vx, vy):
        a = self.active
        if not a or a.get("who") != who:
            return
        self.active = None
        self._disarm_snap(a)
        kind = a["kind"]
        if kind == "stroke":
            self._layer_done(a)
            self._commit_stroke(a)
        elif kind == "shape":
            if a.get("item"):
                a["item"]["t"] = model.now_ms()
                page = self.nb.page(a["page"])
                before = list(page["items"])
                self._apply(a["page"], before, before + [a["item"]])
        elif kind == "erase":
            self._set_hover(None)
            if a["changed"]:
                self._record(a["page"], a["before"], list(self.nb.page(a["page"])["items"]))
        elif kind == "lasso":
            ids = set(edit.lasso_select(self.nb.page(a["page"])["items"], a["poly"])) if len(a["poly"]) > 2 else set()
            self.selection = {"page": a["page"], "ids": ids} if ids else None
            self._queue_page(a["page"])
            self._place_selbar()
            self.on_state()
        elif kind in ("move", "scale"):
            changed = {i["id"]: i for i in a["preview"]}
            page = self.nb.page(a["page"])
            before = list(page["items"])
            after = [changed.get(i["id"], i) for i in before]
            self._apply(a["page"], before, after)
            self._place_selbar()
        elif kind == "tap-text":
            if math.hypot(vx - a["x0"], vy - a["y0"]) <= TAP_SLOP:
                self._text_tap(vx, vy)
        elif kind == "finger":
            if not a["moved"] and _now() - a["t"] < TAP_MS + 200:
                tool = self.prefs["tool"]
                if tool == "text":
                    self._text_tap(vx, vy)
                elif tool == "lasso":
                    if not self._selection_hit(vx, vy):
                        self.clear_selection()

    def _cancel(self):
        a = self.active
        self.active = None
        if not a:
            return
        self._disarm_snap(a)
        if a.get("kind") == "erase" and a.get("changed"):
            self.nb.page(a["page"])["items"] = a["before"]
            self.page_changed(a["page"])
            self.on_changed(a["page"])  # a save that ran mid-erase wrote the half-erased page: write it again
        elif a.get("page"):
            self._queue_page(a["page"])

    # -- shape snap --
    def _arm_snap(self):
        a = self.active
        if not a or a["kind"] != "stroke":
            return
        if a.get("snap"):
            GLib.source_remove(a["snap"])
        a["snap"] = GLib.timeout_add(SNAP_MS, self._snap_now)

    def _disarm_snap(self, a):
        if a and a.get("snap"):
            GLib.source_remove(a["snap"])
            a["snap"] = 0

    def _snap_now(self):
        a = self.active
        if not a or a["kind"] != "stroke":
            return False
        a["snap"] = 0
        pts = a["points"]
        if len(pts) < 9:
            return False
        result = None
        if a["item"]["tool"] == "highlighter":
            result = self._straight(pts)
        else:
            try:
                result = shapes.recognise(list(pts))
            except Exception:           # noqa: BLE001  (a recogniser fault never costs the stroke)
                result = None
        if result:
            box = render.item_bounds(a["item"])
            a["item"]["points"] = a["points"] = list(result["points"])
            a["snapped"] = True
            if a.get("layer") is not None:             # the clean shape replaces the hand-drawn one
                a["layer"] = None
                self._live_layer(a)
            self._queue_page(a["page"], render.union(box, render.item_bounds(a["item"])))
        return False

    @staticmethod
    def _straight(pts):
        x0, y0, x1, y1 = pts[0], pts[1], pts[-3], pts[-2]
        length = math.hypot(x1 - x0, y1 - y0)
        if length < 500:
            return None
        far = 0.0
        for i in range(0, len(pts) - 2, 3):
            far = max(far, abs((x1 - x0) * (y0 - pts[i + 1]) - (x0 - pts[i]) * (y1 - y0)) / length)
        if far > length * 0.08:
            return None
        p = pts[2]
        return {"kind": "line", "points": [x0, y0, p, x1, y1, p]}

    # -- strokes and erasing --
    # -- the stroke being written: a layer of its own, a piece at a time --
    # (owner, 2026-12-19: "after drawing for a moment, it become very laggy":
    # every move redrew the whole stroke so far, so the cost grew with its
    # length; now each move draws only its new piece)
    @staticmethod
    def _live_alpha(item):
        if item.get("tool") == "highlighter":
            return render.HIGHLIGHTER_ALPHA
        return 1.0

    def _live_layer(self, a):
        """The layer of the stroke being written, made at the current zoom
        (made again, the whole stroke on it, if the zoom changed)."""
        rect = self.page_rect(a["page"])
        if rect is None:
            return None
        scale = self.scale
        layer = a.get("layer")
        factor = self.area.get_scale_factor()
        x, y, w, h = rect
        left = top = 0
        if w * h * factor * factor > self.cache_pixels:     # zoomed far in: only what is in sight of it
            vw, vh = self._view_size()
            left, top = (math.floor(max(0, -v) * factor) / factor for v in (x, y))
            w, h = min(w - left, vw + 1), min(h - top, vh + 1)
        if layer is not None and layer[0] == scale and layer[2] == (left, top):
            return layer[1]
        if w < 1 or h < 1:
            a["layer"] = None
            return None
        size = (int(math.ceil(w * factor)), int(math.ceil(h * factor)), factor, left, top)
        kept = getattr(self, "_layer_kept", None)
        if kept is not None and kept[0] == size:
            # one layer for every stroke on a page this size: a fresh page-sized
            # surface per stroke cost more than the stroke; only the patch the
            # last stroke used is cleared
            surface = kept[1]
            if kept[2] is not None:
                cr = cairo.Context(surface)
                cr.set_operator(cairo.OPERATOR_CLEAR)
                cr.rectangle(*kept[2])
                cr.fill()
        else:
            surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, size[0], size[1])
            surface.set_device_scale(factor, factor)
            surface.set_device_offset(-left * factor, -top * factor)
        self._layer_kept = [size, surface, (left, top, w, h)]     # the patch: all of it, until the stroke ends
        a["layer"] = (scale, surface, (left, top))
        self._live_pieces(a, 0, whole=True)
        return surface

    def _layer_done(self, a):
        """The stroke ended: next time only the patch it covered is cleared."""
        kept = getattr(self, "_layer_kept", None)
        if kept is None or a.get("layer") is None or a["layer"][1] is not kept[1] or not a.get("item"):
            return
        k = self.scale / model.UNIT
        x0, y0, x1, y1 = render.item_bounds(a["item"])
        pad = 4
        kept[2] = (x0 * k - pad, y0 * k - pad, (x1 - x0) * k + 2 * pad, (y1 - y0) * k + 2 * pad)

    def _live_pieces(self, a, first, whole=False):
        """Draw the stroke's pieces from sample FIRST on (all of it: WHOLE) on
        its layer, opaque; the layer is shown with the tool's transparency."""
        layer = a.get("layer")
        if layer is None:
            return
        surface = layer[1]
        item = a["item"]
        pts = item["points"]
        k = self.scale / model.UNIT
        cr = cairo.Context(surface)
        cr.set_source_rgb(*render.hex_rgb(item.get("colour", "#000000")))
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        base = item.get("width", 50) * k
        style = item.get("pen")
        highlighter = item.get("tool") == "highlighter"
        n = len(pts) // 3
        if style == "pencil":
            render.pencil_pieces(cr, pts, base, k, render.hex_rgb(item.get("colour", "#000000")),
                                 first=0 if whole else first)
            return
        start = 0 if whole else max(0, first - 1)
        if n == 1 or (whole and n <= 1):
            w = base if highlighter else base * render.width_factor(pts[2], style)
            cr.arc(pts[0] * k, pts[1] * k, max(0.3, w / 2), 0, 2 * math.pi)
            cr.fill()
            return
        for i in range(start, n - 1):
            x0, y0, p0 = pts[3 * i], pts[3 * i + 1], pts[3 * i + 2]
            x1, y1, p1 = pts[3 * i + 3], pts[3 * i + 4], pts[3 * i + 5]
            w = base if highlighter else base * render.width_factor((p0 + p1) / 2, style)
            if style == "fountain":
                w *= render.nib_factor(x1 - x0, y1 - y0)
            cr.set_line_width(max(w, 0.3))
            cr.move_to(x0 * k, y0 * k)
            cr.line_to(x1 * k, y1 * k)
            cr.stroke()

    def _grow_cache(self, pid, item):
        """A finished pen stroke goes on top of everything (the ink layer):
        paint it onto the page's picture instead of drawing the whole page
        again (that cost grew with every stroke on the page)."""
        old = self.versions.get(pid, 0)
        self.versions[pid] = old + 1
        cached = self.cache.get(pid)
        if cached and cached[1] == (old, frozenset()):
            render.draw_stroke(cairo.Context(cached[2]), item, cached[0])
            self.cache[pid] = (cached[0], (old + 1, frozenset()), cached[2])
        else:
            self.cache.pop(pid, None)
        box = render.item_bounds(item)
        self._queue_page(pid, (box[0] - 100, box[1] - 100, box[2] + 100, box[3] + 100))

    def _commit_stroke(self, a):
        item = a["item"]
        if len(item["points"]) == 3:            # a dot: two samples on the same place
            item["points"] = item["points"] + [item["points"][0] + 1, item["points"][1], item["points"][2]]
        item["t"] = model.now_ms()
        page = self.nb.page(a["page"])
        before = list(page["items"])
        ink = item.get("tool") != "highlighter"         # pen ink is the top layer: painted on as it is
        self._apply(a["page"], before, before + [item], grown=item if ink else None)

    def _erase_at(self, pid, ux, uy):
        a = self.active
        radius = self.prefs["eraser"]["size"]
        self._set_hover((pid, ux, uy, radius))
        page = self.nb.page(pid)
        items, spot = page["items"], (ux - radius, uy - radius, ux + radius, uy + radius)
        near = [i for i in items if i.get("type") == "stroke" and touches(render.known_bounds(i), spot)]
        if not near:
            return
        changed = False
        if self.prefs["eraser"]["mode"] == "partial":
            out, close = [], set(map(id, near))
            for item in items:
                if id(item) in close:
                    pieces = edit.erase_partial(item, ux, uy, radius)
                    if pieces is not None:
                        out.extend(pieces)
                        changed = True
                        continue
                out.append(item)
        else:
            hit = set(edit.items_at(near, ux, uy, radius))
            out = [i for i in items if i["id"] not in hit]
            changed = bool(hit)
        if changed:
            page["items"] = out
            a["changed"] = True
            self.page_changed(pid, changed_box(items, out))

    def _set_hover(self, hover):
        old = self.hover
        self.hover = hover
        for h in (old, hover):
            if h:
                pad = h[3] + 200
                self._queue_page(h[0], (h[1] - pad, h[2] - pad, h[1] + pad, h[2] + pad))

    # ------------------------------------------------------------- changes --
    def _unreadable(self, pid):
        """Its file cannot be read: known once somebody has asked for it."""
        self.nb.page(pid)
        return pid in self.nb.damaged

    def _apply(self, pid, before, after, record=True, grown=None):
        self.nb.page(pid)["items"] = after
        if record:
            self._record(pid, before, after)
        if grown is not None:
            self._grow_cache(pid, grown)
        else:
            self.page_changed(pid, changed_box(before, after))
        self.on_changed(pid)
        self.on_state()

    def _record(self, pid, before, after):
        self.undo_stack.append((pid, before, after))
        del self.undo_stack[:-UNDO_LIMIT]
        self.redo_stack.clear()
        self.on_changed(pid)
        self.on_state()

    def can_undo(self):
        return bool(self.undo_stack)

    def can_redo(self):
        return bool(self.redo_stack)

    def undo(self):
        self.finish_text()
        if not self.undo_stack:
            return
        pid, before, after = self.undo_stack.pop()
        self.redo_stack.append((pid, before, after))
        if pid in self.nb.page_ids:
            self.clear_selection()
            self._apply(pid, after, before, record=False)

    def redo(self):
        self.finish_text()
        if not self.redo_stack:
            return
        pid, before, after = self.redo_stack.pop()
        self.undo_stack.append((pid, before, after))
        if pid in self.nb.page_ids:
            self.clear_selection()
            self._apply(pid, before, after, record=False)

    def forget_history(self, page_id=None):
        """After a page was removed, or the files changed underneath (a merge
        brought changes in): undo steps that no longer fit are dropped."""
        if page_id is None:
            self.undo_stack, self.redo_stack = [], []
        else:
            self.undo_stack = [s for s in self.undo_stack if s[0] != page_id]
            self.redo_stack = [s for s in self.redo_stack if s[0] != page_id]
        self.on_state()

    def add_items(self, pid, items, select=True):
        if self._unreadable(pid):
            return
        page = self.nb.page(pid)
        before = list(page["items"])
        self._apply(pid, before, before + list(items))
        if select:
            self.selection = {"page": pid, "ids": {i["id"] for i in items}}
            self._queue_page(pid)
            self._place_selbar()
            self.on_state()

    # ------------------------------------------------------------- selection --
    def _selected_items(self):
        if not self.selection:
            return []
        ids = self.selection["ids"]
        return [i for i in self.nb.page(self.selection["page"])["items"] if i["id"] in ids]

    def selected_items(self):
        return self._selected_items()

    def _selection_hit(self, vx, vy):
        """'scale' on the resize handle, 'move' inside the frame, else None."""
        if not self.selection or self.selection["page"] not in self.nb.page_ids:
            return None
        box = edit.bounds(self._selected_items())
        if not box:
            return None
        pid = self.selection["page"]
        k = self.scale / model.UNIT
        px, py, _w, _h = self.page_rect(pid)
        x0, y0, x1, y1 = px + box[0] * k - 4, py + box[1] * k - 4, px + box[2] * k + 4, py + box[3] * k + 4
        if math.hypot(vx - x1, vy - y1) <= self.grab:
            return "scale"
        if x0 <= vx <= x1 and y0 <= vy <= y1:
            return "move"
        return None

    def clear_selection(self):
        if self.selection:
            pid = self.selection["page"]
            self.selection = None
            self._queue_page(pid)
            self._hide_selbar()
            self.on_state()

    def select_all(self):
        if not self.current:
            return
        items = self.nb.page(self.current)["items"]
        if items:
            self.selection = {"page": self.current, "ids": {i["id"] for i in items}}
            self._queue_page(self.current)
            self._place_selbar()
            self.on_state()

    def change_selection(self, func):
        """Replace the selected items by func(items) (recolour, delete,
        duplicate): one undo step."""
        if not self.selection:
            return
        pid = self.selection["page"]
        page = self.nb.page(pid)
        ids = self.selection["ids"]
        before = list(page["items"])
        chosen = [i for i in before if i["id"] in ids]
        new = func(chosen)
        if new is None:
            after = [i for i in before if i["id"] not in ids]
            self.selection = None
            self._hide_selbar()
        else:
            by_id = {i["id"]: i for i in new}
            after = [by_id.pop(i["id"], i) if i["id"] in ids else i for i in before]
            after = [i for i in after if i["id"] not in ids or i["id"] in {n["id"] for n in new}]
            after += list(by_id.values())          # new items (duplicates) at the top
            self.selection = {"page": pid, "ids": {i["id"] for i in new}}
        self._apply(pid, before, after)
        self._place_selbar()

    def set_selbar(self, bar):
        self.selbar = bar
        bar.set_halign(Gtk.Align.START)
        bar.set_valign(Gtk.Align.START)
        bar.show_all()                  # its buttons shown once; the bar itself waits for a selection
        bar.hide()
        bar.set_no_show_all(True)       # (show_all() of the window leaves it alone; show() still works)
        self.add_overlay(bar)

    def _hide_selbar(self):
        if self.selbar:
            self.selbar.hide()

    def _place_selbar(self):
        if not self.selbar:
            return
        if not self.selection or self.active:
            self.selbar.hide()
            return
        box = edit.bounds(self._selected_items())
        rect = self.page_rect(self.selection["page"])
        if not box or not rect:
            self.selbar.hide()
            return
        k = self.scale / model.UNIT
        px, py, _w, _h = rect
        vw, vh = self._view_size()
        self.selbar.show()
        bw, bh = self.selbar.get_preferred_size()[1].width, self.selbar.get_preferred_size()[1].height
        x = px + (box[0] + box[2]) / 2 * k - bw / 2
        y = py + box[1] * k - bh - 16
        if y < 8:
            y = py + box[3] * k + 20
        self.selbar.set_margin_start(int(max(8, min(x, vw - bw - 8))))
        self.selbar.set_margin_top(int(max(8, min(y, vh - bh - 8))))

    # ------------------------------------------------------------- text --
    def _text_at(self, pid, ux, uy):
        for item in reversed(self.nb.page(pid)["items"]):
            if item.get("type") == "text":
                x0, y0, x1, y1 = render.item_bounds(item)
                if x0 <= ux <= x1 and y0 <= uy <= y1:
                    return item
        return None

    def _text_tap(self, vx, vy):
        pid, (ux, uy) = self.page_at(vx, vy)
        if pid is None or self._unreadable(pid):
            return
        item = self._text_at(pid, ux, uy)
        if item is None:
            w_mm, _h = self.nb.size_mm(pid)
            conf = self.prefs["text"]
            width = int(max(30 * model.UNIT, min(140 * model.UNIT, w_mm * model.UNIT - ux - 10 * model.UNIT)))
            item = {"id": model.new_id(), "type": "text", "x": int(ux), "y": int(uy - conf["size"] * 2),
                    "w": width, "text": "", "size": int(conf["size"]), "bold": bool(conf["bold"]),
                    "colour": conf["colour"], "t": model.now_ms()}
            self.start_text(pid, item, new=True)
        else:
            self.start_text(pid, item, new=False)

    def start_text(self, pid, item, new):
        self.finish_text()
        self.editing = {"page": pid, "item": dict(item), "new": new, "keep": 0,
                        "was": next((i for i in self.nb.page(pid)["items"] if i["id"] == item["id"]), None)}
        view = Gtk.TextView()
        view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        view.get_style_context().add_class("kite-notes-editor")
        view.get_buffer().set_text(item.get("text", ""))
        view.connect("key-press-event", self._editor_key)
        view.get_buffer().connect("changed", lambda *_: self._editor_grew())
        self.editor = view
        self._style_editor()
        self.add_overlay(view)
        view.set_halign(Gtk.Align.START)
        view.set_valign(Gtk.Align.START)
        view.show()
        self._place_editor()
        view.grab_focus()
        self.page_changed(pid, changed_box([item], []))
        view.connect("size-allocate", lambda *_: self._queue_page(pid))

    def _style_editor(self):
        if not self.editor or not self.editing:
            return
        item = self.editing["item"]
        provider = Gtk.CssProvider()
        size_px = item.get("size", 120) / 10 * render.PT_MM * self.scale
        r, g, b = (int(c * 255) for c in render.hex_rgb(item.get("colour", "#000000")))
        provider.load_from_data(("textview, textview text { font-family: %s; font-size: %.2fpx; font-weight: %s;"
                                 " color: rgb(%d,%d,%d); background-color: transparent; caret-color: rgb(%d,%d,%d); }"
                                 % (render.FONT, size_px, "bold" if item.get("bold") else "normal",
                                    r, g, b, r, g, b)).encode())
        ctx = self.editor.get_style_context()
        old = getattr(self.editor, "_kite_css", None)
        if old:
            ctx.remove_provider(old)
        ctx.add_provider(provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 10)
        self.editor._kite_css = provider

    def set_text_style(self, **changes):
        """Text tool's size, bold or colour: applied to the box being typed in."""
        if self.editing:
            self.editing["item"].update(changes)
            self._style_editor()
            self._place_editor()

    def _place_editor(self):
        if not self.editor or not self.editing:
            return
        item = self.editing["item"]
        rect = self.page_rect(self.editing["page"])
        if not rect:
            return
        x, y = self.to_view(self.editing["page"], item["x"], item["y"])
        k = self.scale / model.UNIT
        buf = self.editor.get_buffer()
        words = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False)
        # GtkOverlay sizes a child by its height at its smallest width: give
        # the box the height its text really takes (one line more while typing)
        one_line = item.get("size", 120) / 10 * render.PT_MM * self.scale * 1.5
        tall = render.text_height_units(dict(item, text=words + "\n" if words.endswith("\n") else words or " "),
                                        self.scale) * k
        self.editor.set_size_request(int(max(40, item["w"] * k)), int(max(one_line, tall) + 4))
        self.editor.set_margin_start(int(max(0, x)))
        self.editor.set_margin_top(int(max(0, y)))
        self.editor.queue_resize()

    def _editor_grew(self):
        if self.editor:
            self._place_editor()
        if self.editing:
            if not self.editing["keep"]:
                self.editing["keep"] = GLib.timeout_add(KEEP_MS, self._keep_due)

    def _keep_due(self):
        self.editing["keep"] = 0
        self.keep_text()
        self.on_kept()
        return False

    def keep_text(self):
        """What is typed so far goes on the page, and with it to the disk: a
        power cut in the middle of a long text costs its last words, not all
        of it. The box stays open, and undo knows one step (finish_text)."""
        if not self.editing or self.editing["page"] not in self.nb.page_ids:
            return
        if self.editing["keep"]:
            GLib.source_remove(self.editing["keep"])
            self.editing["keep"] = 0
        pid, words = self.editing["page"], self._typed()
        items = self.nb.page(pid)["items"]
        item = dict(self.editing["item"], text=words)
        item.pop("h", None)
        old = next((i for i in items if i["id"] == item["id"]), None)
        if (old or {}).get("text", "") == words:
            return
        rest = [i for i in items if i["id"] != item["id"]]
        if not words:
            after = rest
        elif old is None:
            after = rest + [item]
        else:
            after = [item if i["id"] == item["id"] else i for i in items]
        self.nb.page(pid)["items"] = after
        self.on_changed(pid)

    def _typed(self):
        buf = self.editor.get_buffer()
        return buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False).rstrip()

    def _editor_key(self, _view, event):
        if event.keyval == Gdk.KEY_Escape:
            self.finish_text()
            return True
        return False

    def finish_text_unless_at(self, vx, vy):
        if self.editing:
            self.finish_text()

    def finish_text(self):
        """Put what was typed on the page (an emptied box goes away)."""
        if not self.editing:
            return
        editing, view, words = self.editing, self.editor, self._typed()
        if editing["keep"]:
            GLib.source_remove(editing["keep"])
        self.editing, self.editor = None, None
        self.remove(view)
        view.destroy()
        pid = editing["page"]
        if pid not in self.nb.page_ids:
            return
        kept = list(self.nb.page(pid)["items"])
        # undo goes back to before the first letter: only this box is put back, not
        # what a merge brought onto the page meanwhile
        was, name = editing["was"], editing["item"]["id"]
        if was is None:
            before = [i for i in kept if i["id"] != name]
        elif any(i["id"] == name for i in kept):
            before = [was if i["id"] == name else i for i in kept]
        else:
            before = kept + [was]
        item = dict(editing["item"], text=words, t=model.now_ms())
        item.pop("h", None)
        old = next((i for i in before if i["id"] == item["id"]), None)
        if not words:
            after = [i for i in before if i["id"] != item["id"]]
        elif old is None:
            after = before + [item]
        else:
            if old.get("text") == words and all(old.get(k) == item.get(k) for k in ("size", "bold", "colour")):
                self._as_before(pid, kept, before)
                return
            after = [item if i["id"] == item["id"] else i for i in before]
        if after == before:
            self._as_before(pid, kept, before)
            return
        self._apply(pid, before, after)
        self.area.grab_focus()

    def _as_before(self, pid, kept, before):
        """Nothing came of the typing; what keep_text() put there meanwhile goes."""
        if kept != before:
            self.nb.page(pid)["items"] = before
            self.on_changed(pid)
        self.page_changed(pid)

    # ------------------------------------------------------------- keys and wheel --
    def _scroll(self, _area, event):
        state = self._state(event)
        deltas = event.get_scroll_deltas()         # (found, dx, dy), or (dx, dy) on some PyGObject forms
        if isinstance(deltas, tuple) and len(deltas) == 3:
            ok, dx, dy = deltas
        elif isinstance(deltas, tuple) and len(deltas) == 2:
            ok, (dx, dy) = True, deltas
        else:
            ok, dx, dy = False, 0, 0
        if not ok:
            d = event.direction
            dx = {Gdk.ScrollDirection.LEFT: -1, Gdk.ScrollDirection.RIGHT: 1}.get(d, 0)
            dy = {Gdk.ScrollDirection.UP: -1, Gdk.ScrollDirection.DOWN: 1}.get(d, 0)
            dx, dy = dx * 3, dy * 3
        if state & Gdk.ModifierType.CONTROL_MASK:
            if dy:
                self.set_zoom(self.zoom * (0.9 if dy > 0 else 1.1), event.x, event.y)
            return True
        if state & Gdk.ModifierType.SHIFT_MASK and not dx:
            dx, dy = dy, 0
        self.scroll_by(dx * 20, dy * 20)
        return True
