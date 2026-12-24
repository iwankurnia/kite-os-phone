"""KiteOS Paint: the canvas (GTK 3). The picture on a grey surround, zoom and
scrolling, and what a press, a move and a lift do with each tool, for a
mouse, a touchpad, a finger and a pen.

Input (lessons from KiteOS Notes, kitenotes/canvas.py):
- A finger comes through touch-event only: GTK's emulated pointer events for
  it are ignored. One finger draws with the tool; a second finger takes the
  first one's stroke back and the two move and pinch the picture.
- A pen's pressure comes from get_axis(), which PyGObject hands as a bare
  float on the EventButton/EventMotion a handler gets (core.pen_pressure
  takes both shapes). The eraser end erases whatever the tool.
- KiteOS's Wayfire never sends the pen's proximity-out, so the palm guard is
  a time: a finger does not draw for core.PALM_MS after the pen's last event.
- Nothing here holds the main loop long: a stroke draws only its new piece
  and asks to redraw only that rectangle; a fill runs in pieces from an idle
  callback; a big picture shrunk below FILTER_SMOOTH_BELOW is drawn with the
  fast filter while it moves and sharply SETTLE_MS after.
- Timers: the airbrush's (only while it is held) and the settle (one shot
  after a zoom or a scroll). Nothing runs while the canvas is idle."""
import math
import time

import cairo
import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from . import core, raster  # noqa: E402

SETTLE_MS = 180
PAGE_SHADOW = ((8, 0.018), (5, 0.03), (3, 0.045), (1.5, 0.06))   # (px out, opacity): the page's soft shadow
HANDLE = 7                          # px, a handle's square on screen
HIT = 9                             # px round a handle that still takes it
RULER = 20                          # px, the rulers' band
FILL_BUDGET = 0.04                  # s of fill work between two looks at the main loop
MASKS = (Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK | Gdk.EventMask.POINTER_MOTION_MASK
         | Gdk.EventMask.SCROLL_MASK | Gdk.EventMask.SMOOTH_SCROLL_MASK | Gdk.EventMask.TOUCH_MASK
         | Gdk.EventMask.TOUCHPAD_GESTURE_MASK | Gdk.EventMask.PROXIMITY_IN_MASK
         | Gdk.EventMask.PROXIMITY_OUT_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK | Gdk.EventMask.KEY_PRESS_MASK)
CURSORS = {"pencil": "crosshair", "brush": "crosshair", "eraser": "crosshair", "fill": "crosshair",
           "picker": "crosshair", "text": "text", "magnifier": "zoom-in", "select": "crosshair",
           "shape": "crosshair"}
HANDLE_CURSORS = {"nw": "nw-resize", "se": "se-resize", "ne": "ne-resize", "sw": "sw-resize",
                  "n": "n-resize", "s": "s-resize", "e": "e-resize", "w": "w-resize", "move": "move"}


def _now():
    return time.monotonic() * 1000.0


def source_of(event):
    """MOUSE, TOUCHSCREEN, TOUCHPAD, PEN or ERASER for an event (the tool
    the pen reports beats the device's own kind)."""
    device = event.get_source_device() if hasattr(event, "get_source_device") else None
    source = device.get_source() if device is not None else Gdk.InputSource.MOUSE
    tool = event.get_device_tool() if hasattr(event, "get_device_tool") else None
    if tool is not None:
        kind = tool.get_tool_type()
        if kind == Gdk.DeviceToolType.ERASER:
            return Gdk.InputSource.ERASER
        if kind in (Gdk.DeviceToolType.PEN, Gdk.DeviceToolType.BRUSH, Gdk.DeviceToolType.PENCIL):
            return Gdk.InputSource.PEN
    return source


def pressure_of(event):
    try:
        return core.pen_pressure(event.get_axis(Gdk.AxisUse.PRESSURE))
    except (TypeError, AttributeError, ValueError):
        return None


def state_of(event):
    state = getattr(event, "state", None)
    if state is None and hasattr(event, "get_state"):
        state = event.get_state()
    return core.state_value(state)


PEN_SOURCES = (Gdk.InputSource.PEN, Gdk.InputSource.ERASER)


class Canvas(Gtk.Overlay):
    """The drawing area with its scroll bars, in an overlay that also holds
    the text tool's box. The window sets `notify(what)` to hear of changes:
    "picture" (its pixels or size), "selection", "position", "zoom",
    "tool" (the picker went back to the tool before it), "colours"."""

    def __init__(self, settings, notify=None, ask=None):
        super().__init__()
        self.s = settings                       # the window's settings dict (colours, sizes, options)
        self.notify = notify or (lambda what: None)
        self.ask = ask or (lambda question: False)
        self.surface = raster.new_surface(*core.DEFAULT_SIZE, colour="#FFFFFF")
        self.history = raster.History()
        self.saved = core.Saved(self.history.token())
        self.zoom = 1.0
        self.tool = "pencil"
        self.previous_tool = "pencil"
        self.select_mode = "rect"               # or "free"
        self.region = None                      # raster.Region: what is selected
        self.floating = None                    # raster.Floating: lifted or pasted pixels
        self.shape = None                       # raster.Shape being placed
        self.text = None                        # {"rect": ...}: the text tool's box
        self.op = None                          # what a press started
        self.stroke = None
        self.fill_job = None
        self.airbrush_source = 0
        self.settle_source = 0
        self.moving = False                     # a pinch, a scroll: the fast filter until settled
        self.hover = None                       # (x, y) in the view, for the brush outline
        self.pointer_image = None
        self.touches = {}
        self.seq_ids = []
        self.next_seq = 1
        self.gesture = None
        self.pen_seen = -1e9
        self.pinch = None
        self._checker = None
        self.cursor_name = None
        self._bars_queued = False
        self._fit_later = False

        grid = Gtk.Grid()
        self.area = Gtk.DrawingArea()
        self.area.set_hexpand(True)
        self.area.set_vexpand(True)
        self.area.set_can_focus(True)
        self.area.add_events(MASKS)
        self.area.connect("draw", self._draw)
        self.area.connect("size-allocate", lambda *_: self._layout())
        self.area.connect("button-press-event", self._press)
        self.area.connect("motion-notify-event", self._motion)
        self.area.connect("button-release-event", self._release)
        self.area.connect("touch-event", self._touch)
        self.area.connect("scroll-event", self._scroll)
        self.area.connect("event", self._other_event)
        self.area.connect("leave-notify-event", self._leave)
        self.area.connect("key-press-event", self._key)
        self.area.connect("realize", self._realized)
        self.hadj = Gtk.Adjustment(value=0, lower=0, upper=1, step_increment=40, page_increment=200, page_size=1)
        self.vadj = Gtk.Adjustment(value=0, lower=0, upper=1, step_increment=40, page_increment=200, page_size=1)
        self.hadj.connect("value-changed", self._scrolled)
        self.vadj.connect("value-changed", self._scrolled)
        self.hbar = Gtk.Scrollbar(orientation=Gtk.Orientation.HORIZONTAL, adjustment=self.hadj)
        self.vbar = Gtk.Scrollbar(orientation=Gtk.Orientation.VERTICAL, adjustment=self.vadj)
        for bar in (self.hbar, self.vbar):
            bar.set_no_show_all(True)       # shown only when the picture is larger than the view
        grid.attach(self.area, 0, 0, 1, 1)
        grid.attach(self.vbar, 1, 0, 1, 1)
        grid.attach(self.hbar, 0, 1, 1, 1)
        self.add(grid)

        # the text tool's box: a real TextView, so typing, the input method,
        # the on-screen keyboard and the clipboard work as anywhere else
        self.text_view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False)
        self.text_view.get_style_context().add_class("kite-paint-text")
        self.text_view.set_no_show_all(True)
        self.text_css = Gtk.CssProvider()
        self.text_view.get_style_context().add_provider(self.text_css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 2)
        self.text_view.get_buffer().connect("changed", lambda *_: self._text_changed())
        self.text_view.connect("key-press-event", self._text_key)
        self.add_overlay(self.text_view)
        self.connect("get-child-position", self._child_position)
        self.connect("destroy", self._destroyed)

    def _destroyed(self, *_):
        """The window closed: no timer or idle callback outlives it."""
        self.fill_job = None
        self._stop_airbrush()
        if self.settle_source:
            GLib.source_remove(self.settle_source)
            self.settle_source = 0

    # ------------------------------------------------------------ the picture --
    @property
    def width(self):
        return self.surface.get_width()

    @property
    def height(self):
        return self.surface.get_height()

    def set_picture(self, surface, clean=True):
        """Show SURFACE as a new picture (New, Open): no history, saved."""
        self.cancel_pending()
        self.surface = surface
        self.history.clear()
        self.saved = core.Saved(self.history.token())
        self.region = None
        self._checker = None
        self.fit(enlarge=False)
        self.notify("picture")
        self.notify("selection")

    def dirty(self):
        return self.saved.dirty(self.history.token())

    def mark_saved(self):
        self.saved.mark(self.history.token())
        self.notify("picture")

    def _before(self, rect):
        self.history.touch(self.surface, rect)

    def _step(self, name, change):
        """Run CHANGE(before) as one undo step; redraw what it damaged."""
        self.history.begin(name, self.surface)
        box = change(self._before)
        self.history.end(self.surface)
        if box:
            self.damage_image(box)
        self.notify("picture")
        return box

    def _whole(self, name, new_surface):
        """Replace the picture by NEW_SURFACE (another size) as one step."""
        if new_surface is None:
            return
        self.history.push_whole(name, self.surface)
        self.surface = new_surface
        self._layout()
        self.area.queue_draw()
        self.notify("picture")

    def undo(self):
        if self.cancel_pending(undoing=True):
            return
        if not self.history.can_undo():
            return
        old = (self.width, self.height)
        self.surface, box = self.history.undo(self.surface)
        self._after_history(old, box)

    def redo(self):
        self.commit_pending()
        if not self.history.can_redo():
            return
        old = (self.width, self.height)
        self.surface, box = self.history.redo(self.surface)
        self._after_history(old, box)

    def _after_history(self, old, box):
        if (self.width, self.height) != old:
            self.region = None
            self._layout()
            self.area.queue_draw()
            self.notify("selection")
        elif box:
            self.damage_image(box)
        self.notify("picture")

    # ------------------------------------------------------------- pending --
    def has_pending(self):
        return bool(self.floating or self.shape or self.text)

    def commit_pending(self):
        """Put down whatever is still being placed: a moved or pasted
        selection, a shape, a text box (before saving, a tool change, undo)."""
        self.commit_text()
        self.commit_shape()
        self.commit_floating()

    def cancel_pending(self, undoing=False):
        """Undo while something is being placed takes that back first (as
        Paint). True when there was something."""
        if self.fill_job:
            self.fill_job = None
        if self.stroke:
            box = self.history.abort(self.surface)
            self.stroke = None
            self.op = None
            if box:
                self.damage_image(box)
            return True
        if self.text:
            self._hide_text()
            self.text = None
            self.area.queue_draw()
            return True
        if self.shape:
            self.shape = None
            self.area.queue_draw()
            return True
        if self.floating:
            fl = self.floating
            self.floating = None
            self.region = fl.hole           # lifted: selected where it was; pasted: gone
            self.area.queue_draw()
            self.notify("selection")
            return True
        if undoing and self.region:
            self.region = None
            self.area.queue_draw()
            self.notify("selection")
            return False
        return False

    def commit_floating(self):
        fl = self.floating
        if fl is None:
            return
        self.floating = None
        self._step("Move", lambda before: raster.put_down(self.surface, fl, self.s["secondary"],
                                                          self.s["transparent_selection"], before))
        self.region = None
        self.area.queue_draw()
        self.notify("selection")

    def commit_shape(self):
        sh = self.shape
        if sh is None:
            return
        self.shape = None
        if sh.kind == "polygon" and len(sh.points) < 2:
            self.area.queue_draw()
            return
        self._step(core.SHAPE_NAMES.get(sh.kind, "Shape"),
                   lambda before: raster.commit_shape(self.surface, sh, before))
        self.area.queue_draw()

    def commit_text(self):
        t = self.text
        if t is None:
            return
        buf = self.text_view.get_buffer()
        text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False)
        self._hide_text()
        self.text = None
        s = self.s
        if text.strip() or s["text_fill"]:
            self._step("Text", lambda before: raster.draw_text(
                self.surface, t["rect"], text, s["font"], s["font_size"], s["primary"],
                s["secondary"] if s["text_fill"] else None, s["bold"], s["italic"], s["underline"], before))
        self.area.queue_draw()
        self.area.grab_focus()

    # ----------------------------------------------------------------- tools --
    def set_tool(self, tool):
        if tool == self.tool:
            return
        if tool != "picker":
            self.previous_tool = tool
        elif self.tool != "picker":
            self.previous_tool = self.tool
        self.commit_pending()
        if tool not in ("select",) and self.region:
            self.region = None
            self.notify("selection")
        self.tool = tool
        self.hover = None
        self._update_cursor()
        self.area.queue_draw()

    def restyle(self):
        """The colours, size or shape options changed: a shape or text still
        being placed takes them, as in Paint."""
        if self.shape:
            sh = self.shape
            sh.outline, sh.fill = self.s["outline"], self.s["fill"]
            sh.width = self.s["sizes"]["shape"]
            sh.stroke_colour, sh.fill_colour = self.s["primary"], self.s["secondary"]
            self.area.queue_draw()
        if self.text:
            self._style_text()

    # ---------------------------------------------------------- coordinates --
    def view_size(self):
        r = RULER if self.s["rulers"] else 0
        return (max(1, self.area.get_allocated_width() - r), max(1, self.area.get_allocated_height() - r))

    def origin(self):
        r = RULER if self.s["rulers"] else 0
        vw, vh = self.view_size()
        ox, oy = core.canvas_origin(self.width, self.height, self.zoom, vw, vh,
                                    self.hadj.get_value(), self.vadj.get_value())
        return (ox + r, oy + r)

    def to_image(self, x, y):
        return core.view_to_image(x, y, self.zoom, self.origin())

    def to_view(self, x, y):
        return core.image_to_view(x, y, self.zoom, self.origin())

    def damage_image(self, rect, pad=2):
        if not rect:
            return
        x0, y0 = self.to_view(rect[0], rect[1])
        x1, y1 = self.to_view(rect[0] + rect[2], rect[1] + rect[3])
        self.area.queue_draw_area(int(math.floor(x0)) - pad, int(math.floor(y0)) - pad,
                                  int(math.ceil(x1 - x0)) + 2 * pad + 1, int(math.ceil(y1 - y0)) + 2 * pad + 1)

    def _layout(self):
        vw, vh = self.view_size()
        ew, eh = core.scroll_extent(self.width, self.height, self.zoom)
        for adj, extent, page in ((self.hadj, ew, vw), (self.vadj, eh, vh)):
            adj.configure(min(adj.get_value(), max(0, extent - page)), 0, max(extent, page), 40,
                          page * 0.9, page)
        want = (ew > vw, eh > vh)
        if want != (self.hbar.get_visible(), self.vbar.get_visible()) and not self._bars_queued:
            # never inside a size allocation: GTK would not lay the bars out
            self._bars_queued = True

            def bars():
                self._bars_queued = False
                vw2, vh2 = self.view_size()
                ew2, eh2 = core.scroll_extent(self.width, self.height, self.zoom)
                self.hbar.set_visible(ew2 > vw2)
                self.vbar.set_visible(eh2 > vh2)
                return False
            GLib.idle_add(bars)

    def _scrolled(self, *_):
        self._moving()
        self.area.queue_draw()
        if self.text:
            self.queue_resize()

    def _moving(self):
        """A big picture shrunk is drawn with the fast filter while it moves,
        then sharp once it has been still for SETTLE_MS."""
        if self.zoom >= core.FILTER_SMOOTH_BELOW:
            return
        self.moving = True
        if self.settle_source:
            GLib.source_remove(self.settle_source)
        self.settle_source = GLib.timeout_add(SETTLE_MS, self._settled)

    def _settled(self):
        self.settle_source = 0
        self.moving = False
        self.area.queue_draw()
        return False

    # ------------------------------------------------------------------ zoom --
    def set_zoom(self, z, anchor=None):
        """Zoom to Z keeping the picture's point under ANCHOR (view
        coordinates; the middle of the view without one) where it is."""
        z = core.clamp_zoom(z)
        if abs(z - self.zoom) < 1e-9:
            return
        vw, vh = self.view_size()
        r = RULER if self.s["rulers"] else 0
        if anchor is None:
            anchor = (r + vw / 2.0, r + vh / 2.0)
        ox, oy = self.origin()
        sx, sy = core.zoom_keep_point(self.zoom, z, (anchor[0] - r, anchor[1] - r), (ox - r, oy - r))
        self.zoom = z
        self._layout()
        self.hadj.set_value(max(0, min(sx, self.hadj.get_upper() - self.hadj.get_page_size())))
        self.vadj.set_value(max(0, min(sy, self.vadj.get_upper() - self.vadj.get_page_size())))
        self._moving()
        self.area.queue_draw()
        if self.text:
            self._style_text()
            self.queue_resize()
        self.notify("zoom")

    def zoom_in(self, anchor=None):
        self.set_zoom(core.zoom_step(self.zoom, 1), anchor)

    def zoom_out(self, anchor=None):
        self.set_zoom(core.zoom_step(self.zoom, -1), anchor)

    def fit(self, enlarge=False):
        vw, vh = self.view_size()
        if vw <= 1 or vh <= 1:              # not laid out yet: fit when it is
            self.zoom = 1.0
            self._fit_later = True
            return
        self.zoom = core.fit_zoom(self.width, self.height, vw, vh, enlarge=enlarge)
        self._layout()
        self.hadj.set_value(0)
        self.vadj.set_value(0)
        self._moving()
        self.area.queue_draw()
        if self.text:
            self._style_text()
            self.queue_resize()
        self.notify("zoom")

    def _realized(self, area):
        win = area.get_window()
        if win is not None:
            # every motion event, not one per frame: a fast pen stroke keeps its shape
            win.set_event_compression(False)
        self._update_cursor()

    # --------------------------------------------------------------- drawing --
    def _surround(self):
        """The room round the picture: the window's own colour a step
        darker, so it follows the theme (warm or cool, light or dark) and
        sits apart from the ribbon above it, as Windows 11 Paint's does."""
        import kiteui
        dark = kiteui.dark_content()
        found, c = self.area.get_style_context().lookup_color("theme_bg_color")
        if not found:
            return (0.125, 0.125, 0.125) if dark else (0.898, 0.910, 0.929)
        k = 0.72 if dark else 0.94
        return (c.red * k, c.green * k, c.blue * k)

    def _checker_pattern(self):
        if self._checker is None:
            tile = cairo.ImageSurface(cairo.FORMAT_RGB24, 16, 16)
            cr = cairo.Context(tile)
            cr.set_source_rgb(1, 1, 1)
            cr.paint()
            cr.set_source_rgb(0.85, 0.85, 0.85)
            cr.rectangle(0, 0, 8, 8)
            cr.rectangle(8, 8, 8, 8)
            cr.fill()
            self._checker = cairo.SurfacePattern(tile)
            self._checker.set_extend(cairo.EXTEND_REPEAT)
        return self._checker

    def _draw(self, area, cr):
        if self._fit_later and self.view_size()[0] > 1:
            self._fit_later = False
            GLib.idle_add(lambda: (self.fit(), False)[1])
        aw, ah = area.get_allocated_width(), area.get_allocated_height()
        cr.set_source_rgb(*self._surround())
        cr.paint()
        z = self.zoom
        ox, oy = self.origin()
        iw, ih = self.width * z, self.height * z
        # a soft shadow round the page, a little deeper below it: rings only,
        # the page covers the rest (a full-page fill per layer is wasted work)
        cr.save()
        cr.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
        for spread, alpha in PAGE_SHADOW:
            cr.rectangle(ox - spread, oy - spread + spread / 2, iw + 2 * spread, ih + 2 * spread)
            cr.rectangle(ox, oy, iw, ih)
            cr.set_source_rgba(0, 0, 0, alpha)
            cr.fill()
        cr.restore()
        cr.set_source_rgba(0, 0, 0, 0.12)            # a hair line, so a white page shows on a light room
        cr.rectangle(ox - 1, oy - 1, iw + 2, ih + 2)
        cr.rectangle(ox, oy, iw, ih)
        cr.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
        cr.fill()
        cr.set_fill_rule(cairo.FILL_RULE_WINDING)
        cr.save()
        cr.rectangle(ox, oy, iw, ih)
        cr.clip()
        cr.set_source(self._checker_pattern())
        cr.paint()
        cr.translate(ox, oy)
        cr.scale(z, z)
        cr.set_source_surface(self.surface, 0, 0)
        pattern = cr.get_source()
        if z >= 1.0:
            pattern.set_filter(cairo.FILTER_NEAREST)
        elif z < core.FILTER_SMOOTH_BELOW and not self.moving:
            pattern.set_filter(cairo.FILTER_GOOD)
        else:
            pattern.set_filter(cairo.FILTER_BILINEAR)
        cr.paint()
        if self.stroke is not None:
            raster.stroke_overlay(cr, self.stroke)
        fl = self.floating
        if fl is not None:
            if fl.hole is not None:
                fl.hole.path(cr, self.width, self.height)
                cr.set_source_rgb(*core.hex_to_unit(self.s["secondary"]))
                cr.fill()
                cr.set_fill_rule(cairo.FILL_RULE_WINDING)
            fl.draw(cr, self.s["transparent_selection"], self.s["secondary"], z)
        if self.shape is not None:
            self.shape.draw(cr)
        if self.text is not None and self.s["text_fill"]:
            cr.rectangle(*self.text["rect"])
            cr.set_source_rgb(*core.hex_to_unit(self.s["secondary"]))
            cr.fill()
        cr.restore()
        if self.s["grid"] and z >= core.GRID_FROM:
            self._draw_grid(cr, ox, oy, iw, ih)
        self._draw_marks(cr)
        if self.s["rulers"]:
            self._draw_rulers(cr, aw, ah, ox, oy)
        return False

    def _draw_grid(self, cr, ox, oy, iw, ih):
        x0, y0, x1, y1 = cr.clip_extents()
        z = self.zoom
        cr.save()
        cr.rectangle(ox, oy, iw, ih)
        cr.clip()
        cr.set_line_width(1)
        cr.set_source_rgba(0.5, 0.5, 0.5, 0.35)
        first = max(0, int((x0 - ox) / z))
        last = min(self.width, int((x1 - ox) / z) + 1)
        for i in range(first, last + 1):
            x = math.floor(ox + i * z) + 0.5
            cr.move_to(x, max(oy, y0))
            cr.line_to(x, min(oy + ih, y1))
        first = max(0, int((y0 - oy) / z))
        last = min(self.height, int((y1 - oy) / z) + 1)
        for j in range(first, last + 1):
            y = math.floor(oy + j * z) + 0.5
            cr.move_to(max(ox, x0), y)
            cr.line_to(min(ox + iw, x1), y)
        cr.stroke()
        cr.restore()

    def _accent(self):
        ctx = self.area.get_style_context()
        found, c = ctx.lookup_color("kite_accent")
        if not found:
            found, c = ctx.lookup_color("theme_selected_bg_color")
        return (c.red, c.green, c.blue) if found else (0.0, 0.4, 0.85)

    def _dashed_path(self, cr, draw_path):
        """A selection's outline: dark and light dashes, readable on any picture."""
        cr.set_line_width(1)
        draw_path()
        cr.set_source_rgb(1, 1, 1)
        cr.stroke_preserve()
        cr.set_dash([4, 4])
        cr.set_source_rgb(0.1, 0.1, 0.1)
        cr.stroke()
        cr.set_dash([])

    def _view_rect(self, rect):
        x0, y0 = self.to_view(rect[0], rect[1])
        x1, y1 = self.to_view(rect[0] + rect[2], rect[1] + rect[3])
        return (math.floor(x0) + 0.5, math.floor(y0) + 0.5, math.floor(x1) - math.floor(x0),
                math.floor(y1) - math.floor(y0))

    def _handles(self, cr, rect, names=core.HANDLES):
        accent = self._accent()
        for name, (hx, hy) in core.handle_points(self._view_rect(rect)).items():
            if name not in names:
                continue
            cr.rectangle(math.floor(hx - HANDLE / 2.0) + 0.5, math.floor(hy - HANDLE / 2.0) + 0.5, HANDLE, HANDLE)
            cr.set_source_rgb(1, 1, 1)
            cr.fill_preserve()
            cr.set_source_rgb(*accent)
            cr.set_line_width(1)
            cr.stroke()

    def _points(self, cr, points):
        accent = self._accent()
        for p in points:
            x, y = self.to_view(*p)
            cr.arc(x, y, HANDLE / 2.0 + 0.5, 0, 2 * math.pi)
            cr.set_source_rgb(1, 1, 1)
            cr.fill_preserve()
            cr.set_source_rgb(*accent)
            cr.set_line_width(1.5)
            cr.stroke()

    def _draw_marks(self, cr):
        """Selection outlines, handles, a lasso being drawn, the brush's outline."""
        op = self.op or {}
        if op.get("kind") == "select-new":
            rect = core.normalise_rect(*op["start"], *op["now"])
            self._dashed_path(cr, lambda: cr.rectangle(*self._view_rect(rect)))
        elif op.get("kind") == "lasso":
            pts = [self.to_view(*p) for p in op["points"]]
            if len(pts) > 1:
                def path():
                    cr.move_to(*pts[0])
                    for p in pts[1:]:
                        cr.line_to(*p)
                self._dashed_path(cr, path)
        elif op.get("kind") == "canvas":
            w, h = op["size"]
            self._dashed_path(cr, lambda: cr.rectangle(*self._view_rect((0, 0, w, h))))
        if self.floating is not None:
            rect = self.floating.rect
            self._dashed_path(cr, lambda: cr.rectangle(*self._view_rect(rect)))
            self._handles(cr, rect)
        elif self.region is not None and op.get("kind") not in ("select-new", "lasso"):
            reg = self.region

            def path():
                if reg.points:
                    pts = [self.to_view(*p) for p in reg.points]
                    cr.move_to(*pts[0])
                    for p in pts[1:]:
                        cr.line_to(*p)
                    cr.close_path()
                else:
                    cr.rectangle(*self._view_rect(reg.rect))
            self._dashed_path(cr, path)
            if not reg.inverted:
                self._dashed_path(cr, lambda: cr.rectangle(*self._view_rect(reg.box(self.width, self.height))))
        if self.shape is not None:
            sh = self.shape
            pts = sh.control_points()
            if sh.kind in core.BOX_SHAPES:
                self._dashed_path(cr, lambda: cr.rectangle(*self._view_rect(sh.rect())))
                self._handles(cr, sh.rect())
            if sh.kind == "curve":
                cr.set_source_rgba(*self._accent(), 0.6)
                cr.set_line_width(1)
                for a, b in ((sh.p0, sh.c1), (sh.p1, sh.c2)):
                    cr.move_to(*self.to_view(*a))
                    cr.line_to(*self.to_view(*b))
                cr.stroke()
            if pts:
                self._points(cr, pts)
        if self.text is not None:
            rect = self.text["rect"]
            self._dashed_path(cr, lambda: cr.rectangle(*self._view_rect(core.grow_rect(rect, 3 / self.zoom))))
            self._handles(cr, core.grow_rect(rect, 3 / self.zoom))
        if not self.has_pending() and op.get("kind") != "canvas":
            self._handles(cr, (0, 0, self.width, self.height), core.CANVAS_HANDLES)
        if self.hover is not None and self.op is None and self.tool in ("eraser", "brush") or \
                (self.hover is not None and self.stroke is not None and self.tool == "eraser"):
            x, y, size, square = self.hover_shape()
            cr.set_line_width(1)
            if square:
                cr.rectangle(math.floor(x) + 0.5, math.floor(y) + 0.5, size, size)
            else:
                cr.arc(x, y, size / 2.0, 0, 2 * math.pi)
            cr.set_source_rgba(1, 1, 1, 0.9)
            cr.stroke_preserve()
            cr.set_dash([2, 2])
            cr.set_source_rgba(0, 0, 0, 0.9)
            cr.stroke()
            cr.set_dash([])

    def hover_shape(self):
        """The brush's outline at the pointer: (x, y, size, square) in the view."""
        hx, hy = self.hover
        if self.tool == "eraser":
            size = self.s["sizes"]["eraser"]
            ix, iy = self.to_image(hx, hy)
            left = math.floor(ix - size / 2.0 + 0.5)
            top = math.floor(iy - size / 2.0 + 0.5)
            x, y = self.to_view(left, top)
            return (x, y, max(1, size * self.zoom), True)
        return (hx, hy, max(2, self.s["sizes"]["brush"] * self.zoom), False)

    def _hover_damage(self):
        if self.hover is None:
            return
        x, y, size, square = self.hover_shape()
        if square:
            self.area.queue_draw_area(int(x) - 3, int(y) - 3, int(size) + 7, int(size) + 7)
        else:
            r = size / 2.0
            self.area.queue_draw_area(int(x - r) - 3, int(y - r) - 3, int(size) + 7, int(size) + 7)

    def _draw_rulers(self, cr, aw, ah, ox, oy):
        import kiteui
        dark = kiteui.dark_content()
        bg = (0.17, 0.17, 0.17) if dark else (0.97, 0.97, 0.97)
        fg = (0.75, 0.75, 0.75) if dark else (0.35, 0.35, 0.35)
        cr.set_source_rgb(*bg)
        cr.rectangle(0, 0, aw, RULER)
        cr.rectangle(0, 0, RULER, ah)
        cr.fill()
        cr.set_source_rgb(*fg)
        cr.set_line_width(1)
        cr.move_to(0, RULER - 0.5)
        cr.line_to(aw, RULER - 0.5)
        cr.move_to(RULER - 0.5, 0)
        cr.line_to(RULER - 0.5, ah)
        cr.stroke()
        step = core.ruler_step(self.zoom)
        minor = step / 5.0 if step >= 5 else step
        cr.select_font_face("Sans")
        cr.set_font_size(9)
        z = self.zoom
        # across
        i0 = int(max(0, (RULER - ox) / z) // minor)
        i1 = int(((aw - ox) / z) // minor) + 1
        for i in range(i0, i1 + 1):
            v = i * minor
            x = math.floor(ox + v * z) + 0.5
            if x < RULER:
                continue
            major = abs(v / step - round(v / step)) < 1e-6
            cr.move_to(x, RULER - (9 if major else 4))
            cr.line_to(x, RULER)
            if major:
                cr.stroke()
                cr.move_to(x + 2, 9)
                cr.show_text("%d" % round(v))
        cr.stroke()
        j0 = int(max(0, (RULER - oy) / z) // minor)
        j1 = int(((ah - oy) / z) // minor) + 1
        for j in range(j0, j1 + 1):
            v = j * minor
            y = math.floor(oy + v * z) + 0.5
            if y < RULER:
                continue
            major = abs(v / step - round(v / step)) < 1e-6
            cr.move_to(RULER - (9 if major else 4), y)
            cr.line_to(RULER, y)
            if major:
                cr.stroke()
                cr.save()
                cr.move_to(9, y + 2)
                cr.rotate(math.pi / 2)
                cr.show_text("%d" % round(v))
                cr.restore()
        cr.stroke()
        cr.set_source_rgb(*bg)
        cr.rectangle(0, 0, RULER - 1, RULER - 1)
        cr.fill()

    # ------------------------------------------------------------------ input --
    def _seq(self, seq):
        for s, n in self.seq_ids:
            if s == seq:
                return n
        n = self.next_seq
        self.next_seq += 1
        self.seq_ids.append((seq, n))
        return n

    def _forget_seq(self, n):
        self.seq_ids = [(s, m) for s, m in self.seq_ids if m != n]

    def _press(self, _area, event):
        source = source_of(event)
        if source == Gdk.InputSource.TOUCHSCREEN:
            return True                 # fingers come through touch-event
        self.area.grab_focus()
        pen = source in PEN_SOURCES
        if pen:
            self.pen_seen = _now()
        if event.type == Gdk.EventType._2BUTTON_PRESS:
            self._double(event.x, event.y)
            return True
        if event.type != Gdk.EventType.BUTTON_PRESS:
            return True
        state = state_of(event)
        if event.button == 2 and not pen:
            self.op = {"kind": "pan", "who": "pointer", "x": event.x, "y": event.y}
            return True
        if pen and event.button != 1:
            return True                 # a side button pressed while hovering: only its state counts
        button = event.button
        if pen and state & (Gdk.ModifierType.BUTTON3_MASK | Gdk.ModifierType.BUTTON2_MASK):
            button = 3                  # the pen's side button held: the second colour
        self.hover = None
        self.begin("pointer", event.x, event.y, button, pressure_of(event) if pen else None,
                   bool(state & Gdk.ModifierType.SHIFT_MASK), eraser=source == Gdk.InputSource.ERASER,
                   event=event)
        return True

    def _motion(self, _area, event):
        source = source_of(event)
        if source == Gdk.InputSource.TOUCHSCREEN:
            return True
        pen = source in PEN_SOURCES
        if pen:
            self.pen_seen = _now()      # hovering sends these all the time the pen is near
        ix, iy = self.to_image(event.x, event.y)
        pos = (int(math.floor(ix)), int(math.floor(iy)))
        if pos != self.pointer_image:
            self.pointer_image = pos if 0 <= pos[0] < self.width and 0 <= pos[1] < self.height else None
            self.notify("position")
        state = state_of(event)
        if self.op and self.op.get("who") == "pointer":
            self.move("pointer", event.x, event.y, pressure_of(event) if pen else None,
                      bool(state & Gdk.ModifierType.SHIFT_MASK))
        else:
            self._hover_damage()
            self.hover = (event.x, event.y) if self.tool in ("eraser", "brush") else None
            self._hover_damage()
            self._update_cursor(event.x, event.y)
        return True

    def _release(self, _area, event):
        source = source_of(event)
        if source == Gdk.InputSource.TOUCHSCREEN:
            return True
        if source in PEN_SOURCES:
            self.pen_seen = _now()
        if self.op and self.op.get("who") == "pointer":
            self.end("pointer", event.x, event.y, bool(state_of(event) & Gdk.ModifierType.SHIFT_MASK))
        return True

    def _leave(self, *_):
        if self.hover is not None:
            self._hover_damage()
            self.hover = None
        if self.pointer_image is not None:
            self.pointer_image = None
            self.notify("position")
        return False

    def _touch(self, _area, event):
        kind = event.type
        n = self._seq(event.sequence)
        x, y = event.x, event.y
        if kind == Gdk.EventType.TOUCH_BEGIN:
            self.area.grab_focus()
            self.touches[n] = (x, y)
            if len(self.touches) >= 2:
                self._start_gesture()
            elif _now() - self.pen_seen < core.PALM_MS:
                pass                    # a palm beside the pen
            else:
                self.begin(n, x, y, 1, None, False)
        elif kind == Gdk.EventType.TOUCH_UPDATE:
            if n not in self.touches:
                return True
            self.touches[n] = (x, y)
            if self.gesture:
                self._update_gesture()
            elif self.op and self.op.get("who") == n:
                self.move(n, x, y, None, False)
        elif kind in (Gdk.EventType.TOUCH_END, Gdk.EventType.TOUCH_CANCEL):
            self.touches.pop(n, None)
            self._forget_seq(n)
            if self.gesture:
                if len(self.touches) < 2:
                    self.gesture = None
            elif self.op and self.op.get("who") == n:
                if kind == Gdk.EventType.TOUCH_CANCEL:
                    self.cancel_op()
                else:
                    self.end(n, x, y, False)
        return True

    def _start_gesture(self):
        # what the first finger began is taken back: two fingers move the picture
        if self.op and self.op.get("who") != "pointer":
            self.cancel_op()
        (x1, y1), (x2, y2) = list(self.touches.values())[:2]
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
            self.set_zoom(target, (cx, cy))

    def scroll_by(self, dx, dy):
        for adj, d in ((self.hadj, dx), (self.vadj, dy)):
            if d:
                adj.set_value(max(adj.get_lower(), min(adj.get_upper() - adj.get_page_size(), adj.get_value() + d)))

    def _scroll(self, _area, event):
        state = state_of(event)
        ctrl = state & Gdk.ModifierType.CONTROL_MASK
        found, dx, dy = event.get_scroll_deltas()
        if not found:
            dx, dy = 0.0, 0.0
            d = event.direction
            if d == Gdk.ScrollDirection.UP:
                dy = -1.0
            elif d == Gdk.ScrollDirection.DOWN:
                dy = 1.0
            elif d == Gdk.ScrollDirection.LEFT:
                dx = -1.0
            elif d == Gdk.ScrollDirection.RIGHT:
                dx = 1.0
        if ctrl:
            if abs(dy) >= 1.0 or not found:          # a wheel's click: one of Paint's steps
                (self.zoom_in if dy < 0 else self.zoom_out)((event.x, event.y))
            elif dy:
                self.set_zoom(self.zoom * math.exp(-dy * 0.25), (event.x, event.y))
            return True
        if state & Gdk.ModifierType.SHIFT_MASK and not dx:
            dx, dy = dy, 0.0
        step_x = self.hadj.get_page_size() ** (2.0 / 3.0)
        step_y = self.vadj.get_page_size() ** (2.0 / 3.0)
        self.scroll_by(dx * step_x, dy * step_y)
        return True

    def _other_event(self, _area, event):
        kind = event.type
        if kind in (Gdk.EventType.PROXIMITY_IN, Gdk.EventType.PROXIMITY_OUT):
            self.pen_seen = _now()
        elif kind == Gdk.EventType.TOUCHPAD_PINCH:
            phase = event.phase
            if phase == Gdk.TouchpadGesturePhase.BEGIN:
                self.pinch = self.zoom
            elif phase == Gdk.TouchpadGesturePhase.UPDATE and self.pinch:
                self.set_zoom(self.pinch * event.scale, (event.x, event.y))
            else:
                self.pinch = None
            return True
        return False

    def _key(self, _area, event):
        k = event.keyval
        if k == Gdk.KEY_Escape:
            if self.shape and self.shape.kind == "polygon" and not self.shape.closed:
                self.shape.closed = len(self.shape.points) >= 3
            self.commit_pending()
            if self.region:
                self.region = None
                self.area.queue_draw()
                self.notify("selection")
            return True
        if k in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            if self.shape and self.shape.kind == "polygon":
                self.shape.closed = len(self.shape.points) >= 3
            self.commit_pending()
            return True
        moves = {Gdk.KEY_Left: (-1, 0), Gdk.KEY_Right: (1, 0), Gdk.KEY_Up: (0, -1), Gdk.KEY_Down: (0, 1)}
        if k in moves and (self.region or self.floating):
            dx, dy = moves[k]
            if event.state & Gdk.ModifierType.SHIFT_MASK:
                dx, dy = dx * 10, dy * 10
            self.nudge(dx, dy)
            return True
        return False

    def _double(self, x, y):
        if self.shape and self.shape.kind == "polygon":
            if self.op and self.op.get("kind") == "polygon-point":
                self.op = None
            pts = self.shape.points
            if len(pts) >= 2 and pts[-1] == pts[-2]:
                pts.pop()
            self.shape.closed = len(pts) >= 3
            self.commit_shape()

    # -------------------------------------------- what a press, move and lift do --
    def _hit_canvas_handle(self, vx, vy):
        if self.has_pending():
            return None
        rect = self._view_rect((0, 0, self.width, self.height))
        for name, (hx, hy) in core.handle_points(rect).items():
            if name in core.CANVAS_HANDLES and max(abs(hx - vx), abs(hy - vy)) <= HIT:
                return name
        return None

    def _hit_rect(self, rect, vx, vy, names=core.HANDLES):
        return core.handle_at(self._view_rect(rect), vx, vy, HIT, names)

    def _colour(self, button):
        return self.s["primary"] if button == 1 else self.s["secondary"]

    def begin(self, who, vx, vy, button, pressure, shift, eraser=False, event=None):
        if self.fill_job:
            return                      # a fill is still being worked out
        if self.op:
            self.end(self.op.get("who"), vx, vy, shift)
        ix, iy = self.to_image(vx, vy)
        handle = self._hit_canvas_handle(vx, vy)
        if handle and not eraser:
            self.commit_pending()
            self.op = {"kind": "canvas", "who": who, "handle": handle, "start": (ix, iy),
                       "size": (self.width, self.height)}
            return
        tool = "eraser" if eraser else self.tool
        if tool in ("pencil", "brush", "eraser"):
            self.commit_pending()
            if self.region:
                self.region = None
                self.notify("selection")
                self.area.queue_draw()
            kind = self.s["brush"] if tool == "brush" else tool
            colour = self.s["secondary"] if tool == "eraser" else self._colour(button)
            size = self.s["sizes"][core.size_tool(tool) or "brush"]
            name = {"pencil": "Pencil", "eraser": "Eraser"}.get(tool, core.BRUSH_NAMES.get(kind, "Brush"))
            self.history.begin(name, self.surface)
            self.stroke = raster.Stroke(self.surface, kind, colour, size, before=self._before)
            self.damage_image(self.stroke.begin(ix, iy, pressure), pad=int(self.zoom) + 2)
            self.op = {"kind": "stroke", "who": who}
            if kind == "airbrush":
                self.airbrush_source = GLib.timeout_add(core.AIRBRUSH_MS, self._spray)
            return
        if tool == "fill":
            self.commit_pending()
            self.start_fill(ix, iy, self._colour(button))
            self.op = {"kind": "none", "who": who}
            return
        if tool == "picker":
            picked = raster.pick(self.surface, ix, iy)
            if picked:
                self.s["primary" if button == 1 else "secondary"] = picked[0]
                self.notify("colours")
                self.restyle()
            self.op = {"kind": "none", "who": who}
            self.set_tool(self.previous_tool if self.previous_tool != "picker" else "pencil")
            self.notify("tool")
            return
        if tool == "magnifier":
            (self.zoom_in if button == 1 else self.zoom_out)((vx, vy))
            self.op = {"kind": "none", "who": who}
            return
        if tool == "text":
            self._text_press(who, vx, vy, ix, iy)
            return
        if tool == "select":
            self._select_press(who, vx, vy, ix, iy, button, event)
            return
        if tool == "shape":
            self._shape_press(who, vx, vy, ix, iy, shift)
            return

    def move(self, who, vx, vy, pressure, shift):
        op = self.op
        if not op or op.get("who") != who:
            return
        ix, iy = self.to_image(vx, vy)
        kind = op["kind"]
        if kind == "pan":
            self.scroll_by(op["x"] - vx, op["y"] - vy)
            op["x"], op["y"] = vx, vy
        elif kind == "stroke" and self.stroke:
            self.damage_image(self.stroke.move(ix, iy, pressure), pad=int(self.zoom) + 2)
        elif kind == "canvas":
            old = op["size"]
            op["size"] = core.canvas_drag(self.width, self.height, op["handle"], ix - op["start"][0],
                                          iy - op["start"][1])
            for w, h in (old, op["size"]):
                self.damage_image((0, 0, max(w, self.width), max(h, self.height)), pad=4)
            self.notify("position")
        elif kind == "select-new":
            old = core.normalise_rect(*op["start"], *op["now"])
            op["now"] = self._boundary(ix, iy)
            self.damage_image(core.union_rect(old, core.normalise_rect(*op["start"], *op["now"])), pad=3)
            self.notify("selection")
        elif kind == "lasso":
            p = (max(0, min(self.width, ix)), max(0, min(self.height, iy)))
            last = op["points"][-1]
            if abs(p[0] - last[0]) * self.zoom + abs(p[1] - last[1]) * self.zoom >= 2:
                op["points"].append(p)
                self.damage_image(core.normalise_rect(last[0], last[1], p[0], p[1]), pad=3)
        elif kind == "float":
            fl = self.floating
            old = fl.rect
            dx, dy = ix - op["start"][0], iy - op["start"][1]
            new = core.drag_rect(op["rect"], op["handle"], round(dx), round(dy), 1,
                                 keep_ratio=shift and len(op["handle"]) == 2)
            if core.fits(math.ceil(new[2]), math.ceil(new[3])):
                fl.rect = new           # a stretch stops at the pixel limit (Copy and Crop make it real)
            self.damage_image(core.union_rect(core.grow_rect(old, 2 / self.zoom), fl.rect), pad=HIT)
            self.notify("selection")
        elif kind == "shape-new":
            sh = self.shape
            old = sh.box()
            sh.p1 = core.constrain(sh.kind, sh.p0[0], sh.p0[1], ix, iy) if shift else (ix, iy)
            sh.c1, sh.c2 = core.curve_controls(sh.p0, sh.p1)
            if sh.kind == "polygon":
                sh.points[-1] = sh.p1
            self.damage_image(core.union_rect(old, sh.box()), pad=HIT)
        elif kind == "shape-edit":
            sh = self.shape
            old = sh.box()
            dx, dy = ix - op["start"][0], iy - op["start"][1]
            if op["handle"] == "point":
                sh.set_control(op["index"], (op["orig"][0] + dx, op["orig"][1] + dy))
            elif op["handle"] == "move":
                sh.move_by(dx - op.get("moved", (0, 0))[0], dy - op.get("moved", (0, 0))[1])
                op["moved"] = (dx, dy)
            else:
                sh.set_rect(core.drag_rect(op["rect"], op["handle"], dx, dy, 1,
                                           keep_ratio=shift and len(op["handle"]) == 2))
            self.damage_image(core.union_rect(old, sh.box()), pad=HIT)
        elif kind == "polygon-point":
            sh = self.shape
            old = sh.box()
            sh.points[-1] = (ix, iy)
            self.damage_image(core.union_rect(old, sh.box()), pad=HIT)
        elif kind == "text-new":
            old = op["rect"]
            op["rect"] = core.normalise_rect(op["start"][0], op["start"][1], ix, iy)
            self.text = {"rect": op["rect"]}
            self.damage_image(core.union_rect(old, op["rect"]), pad=HIT)
        elif kind == "text-edit":
            old = self.text["rect"]
            dx, dy = ix - op["start"][0], iy - op["start"][1]
            self.text["rect"] = core.drag_rect(op["rect"], op["handle"], dx, dy, 8)
            self.damage_image(core.union_rect(old, self.text["rect"]), pad=HIT + 4)
            self.queue_resize()

    def end(self, who, vx, vy, shift):
        op = self.op
        if not op or op.get("who") != who:
            return
        self.op = None
        kind = op["kind"]
        ix, iy = self.to_image(vx, vy)
        if kind == "stroke":
            self._stop_airbrush()
            st, self.stroke = self.stroke, None
            if st:
                box = st.end()
                self.history.end(self.surface)
                if box:
                    self.damage_image(box)
                self.notify("picture")
        elif kind == "canvas":
            w, h = op["size"]
            if (w, h) != (self.width, self.height):
                self._whole("Canvas size", raster.canvas_size(self.surface, w, h, self.s["secondary"]))
            self.area.queue_draw()
        elif kind == "select-new":
            rect = core.clamp_rect(core.normalise_rect(*op["start"], *op["now"]), self.width, self.height)
            self.region = raster.Region(rect) if rect[2] >= 1 and rect[3] >= 1 else None
            self.area.queue_draw()
            self.notify("selection")
        elif kind == "lasso":
            pts = op["points"]
            box = core.clamp_rect(core.points_box(pts), self.width, self.height) if len(pts) >= 3 else None
            self.region = raster.Region(points=pts) if box and box[2] >= 1 and box[3] >= 1 else None
            self.area.queue_draw()
            self.notify("selection")
        elif kind == "float":
            self.notify("selection")
        elif kind == "shape-new":
            sh = self.shape
            if sh.kind == "polygon":
                return          # the next presses add corners
            if math.hypot(sh.p1[0] - sh.p0[0], sh.p1[1] - sh.p0[1]) * self.zoom < 3:
                self.shape = None           # a click, not a drag: nothing
                self.area.queue_draw()
        elif kind == "polygon-point":
            sh = self.shape
            if core.polygon_closes(sh.points[:-1], sh.points[-1][0], sh.points[-1][1], HIT / self.zoom):
                sh.points.pop()
                sh.closed = True
                self.commit_shape()
        elif kind == "text-new":
            rect = op["rect"]
            if rect[2] * self.zoom < 12 or rect[3] * self.zoom < 12:
                # a click: Paint's default box there
                h = max(raster.text_height("Mg", 300, self.s["font"], self.s["font_size"]) + 4, 12)
                rect = (op["start"][0], op["start"][1], max(200 / self.zoom, 120), h)
            self.text = {"rect": rect}
            self._show_text()
        elif kind == "text-edit":
            self._show_text()

    def cancel_op(self):
        """A touch the system took back, or a second finger: undo what it began."""
        op, self.op = self.op, None
        if not op:
            return
        if op["kind"] == "stroke":
            self._stop_airbrush()
            self.stroke = None
            box = self.history.abort(self.surface)
            if box:
                self.damage_image(box)
        elif op["kind"] in ("select-new", "lasso", "canvas"):
            self.area.queue_draw()
        elif op["kind"] == "shape-new":
            self.shape = None
            self.area.queue_draw()
        elif op["kind"] == "text-new":
            self.text = None
            self.area.queue_draw()

    def _spray(self):
        if self.stroke is None:
            self.airbrush_source = 0
            return False
        self.damage_image(self.stroke.spray())
        return True

    def _stop_airbrush(self):
        if self.airbrush_source:
            GLib.source_remove(self.airbrush_source)
            self.airbrush_source = 0

    # -- the fill, in pieces --
    def start_fill(self, ix, iy, colour):
        x, y = int(math.floor(ix)), int(math.floor(iy))
        if not (0 <= x < self.width and 0 <= y < self.height):
            return
        self.surface.flush()
        gen = core.flood_steps(self.surface.get_data(), self.surface.get_stride(), self.width, self.height,
                               x, y, core.tolerance_value(self.s["tolerance"]))
        self.fill_job = {"gen": gen, "colour": colour, "spans": [], "surface": self.surface}
        if not self._fill_step():
            return
        GLib.idle_add(self._fill_step)

    def _fill_step(self):
        job = self.fill_job
        if job is None or job["surface"] is not self.surface:
            self.fill_job = None
            return False
        end = time.monotonic() + FILL_BUDGET
        try:
            while time.monotonic() < end:
                job["spans"] = next(job["gen"])
        except StopIteration:
            job["gen"] = None
            GLib.idle_add(self._fill_finish)
            return False
        return True

    def _fill_finish(self):
        """The area is known: keep the tiles under it (one piece), then
        paint it and close the undo step (the next), so neither holds the
        main loop long on a 12-megapixel picture."""
        job = self.fill_job
        if job is None or job["surface"] is not self.surface:
            self.fill_job = None
            return False
        box = core.spans_box(job["spans"])
        if not box:
            self.fill_job = None
            return False
        if not job.get("kept"):
            self.history.begin("Fill", self.surface)
            self.history.touch(self.surface, box)
            job["kept"] = True
            return True
        self.fill_job = None
        raster.apply_spans(self.surface, job["spans"], job["colour"])
        self.history.end(self.surface)
        self.damage_image(box)
        self.notify("picture")
        return False

    # -- selection --
    def _select_press(self, who, vx, vy, ix, iy, button, event):
        fl = self.floating
        if fl is not None:
            hit = self._hit_rect(fl.rect, vx, vy)
            if hit and button == 1:
                self.op = {"kind": "float", "who": who, "handle": hit, "start": (ix, iy), "rect": fl.rect}
                return
            if button == 3 and hit == "move":
                self.op = {"kind": "none", "who": who}
                self.notify(("menu", event))
                return
            self.commit_floating()
        if self.region is not None:
            reg = self.region
            inside = (core.point_in_polygon(ix, iy, reg.points) if reg.points else
                      core.handle_at(reg.rect, ix, iy, 0) == "move")
            if reg.inverted:
                inside = not inside and 0 <= ix < self.width and 0 <= iy < self.height
            hit = None if reg.points or reg.inverted else self._hit_rect(reg.rect, vx, vy)
            if button == 3 and (inside or hit):
                self.op = {"kind": "none", "who": who}
                self.notify(("menu", event))
                return
            if button == 1 and (inside or hit):
                self.lift()
                fl = self.floating
                if fl is not None:
                    self.op = {"kind": "float", "who": who, "handle": hit or "move", "start": (ix, iy),
                               "rect": fl.rect}
                return
        if button == 3:
            self.op = {"kind": "none", "who": who}
            self.notify(("menu", event))
            return
        self.region = None
        p = self._boundary(ix, iy)
        if self.select_mode == "free":
            self.op = {"kind": "lasso", "who": who, "points": [p]}
        else:
            self.op = {"kind": "select-new", "who": who, "start": p, "now": p}
        self.area.queue_draw()
        self.notify("selection")

    def _boundary(self, ix, iy):
        """The pixel boundary nearest a point, inside the picture: a
        rectangle selection's corners are whole pixels, as in Paint."""
        return (max(0, min(self.width, int(math.floor(ix + 0.5)))),
                max(0, min(self.height, int(math.floor(iy + 0.5)))))

    def lift(self):
        """The selected pixels float: they can be moved, stretched, turned."""
        if self.floating is not None or self.region is None:
            return self.floating
        fl = raster.lift(self.surface, self.region)
        self.region = None
        self.floating = fl
        self.area.queue_draw()
        self.notify("selection")
        return fl

    def nudge(self, dx, dy):
        fl = self.lift()
        if fl is None:
            return
        old = fl.rect
        fl.rect = (old[0] + dx, old[1] + dy, old[2], old[3])
        self.damage_image(core.union_rect(old, fl.rect), pad=HIT)
        self.notify("selection")

    def selection_rect(self):
        """The selection's box in picture pixels, or None."""
        if self.floating is not None:
            return core.clamp_rect(self.floating.rect, 10 ** 9, 10 ** 9)
        op = self.op or {}
        if op.get("kind") == "select-new":
            return core.clamp_rect(core.normalise_rect(*op["start"], *op["now"]), self.width, self.height)
        if self.region is not None:
            return self.region.box(self.width, self.height)
        return None

    def select_all(self):
        self.set_tool("select")
        self.commit_pending()
        self.region = raster.Region((0, 0, self.width, self.height))
        self.area.queue_draw()
        self.notify("selection")

    def invert_selection(self):
        self.commit_floating()
        if self.region is None:
            return
        self.region.inverted = not self.region.inverted
        self.area.queue_draw()
        self.notify("selection")

    def clear_selection(self):
        self.commit_floating()
        if self.region is not None:
            self.region = None
            self.area.queue_draw()
            self.notify("selection")

    def delete_selection(self):
        if self.floating is not None:
            fl = self.floating
            self.floating = None
            if fl.hole is not None:
                self._step("Delete", lambda before: raster.fill_region(self.surface, fl.hole,
                                                                       self.s["secondary"], before))
            self.area.queue_draw()
            self.notify("selection")
            return True
        if self.region is None:
            return False
        reg = self.region
        self.region = None
        self._step("Delete", lambda before: raster.fill_region(self.surface, reg, self.s["secondary"], before))
        self.area.queue_draw()
        self.notify("selection")
        return True

    def selected_pixels(self):
        """What Copy puts on the clipboard: the selection's pixels (with the
        background colour see-through when Transparent selection is on), or
        None without a selection."""
        if self.floating is not None:
            fl = self.floating
            src = fl.shown(self.s["transparent_selection"], self.s["secondary"])
            w, h = max(1, int(round(fl.rect[2]))), max(1, int(round(fl.rect[3])))
            if (w, h) != (src.get_width(), src.get_height()):
                return raster.resize(src, w, h)
            return src
        if self.region is not None:
            fl = raster.lift(self.surface, self.region)
            return fl.pixels if fl else None
        return None

    def cut(self):
        pixels = self.selected_pixels()
        if pixels is not None:
            self.delete_selection()
        return pixels

    def paste(self, pixels):
        """PIXELS as a floating selection at the top left of what is in view
        (Paint's place). A picture larger than the canvas asks whether the
        canvas should grow to hold it."""
        pw, ph = pixels.get_width(), pixels.get_height()
        plan = core.paste_plan(self.width, self.height, pw, ph)
        if plan == "refuse":
            return plan                     # the window says why; nothing is made of it
        self.commit_pending()
        self.set_tool("select")
        if plan == "ask" and self.ask("enlarge"):
            w, h = max(pw, self.width), max(ph, self.height)
            self._whole("Canvas size", raster.canvas_size(self.surface, w, h, self.s["secondary"]))
        r = RULER if self.s["rulers"] else 0
        x, y = self.to_image(r, r)
        x = int(max(0, min(math.ceil(x), self.width - min(pw, self.width))))
        y = int(max(0, min(math.ceil(y), self.height - min(ph, self.height))))
        self.region = None
        self.floating = raster.Floating(pixels, (x, y, pw, ph), hole=None)
        self.area.queue_draw()
        self.notify("selection")
        return plan

    # -- image commands (on the selection when there is one, as Paint) --
    def crop(self):
        self.commit_text()
        self.commit_shape()
        if self.floating is not None:
            pixels = self.selected_pixels()
            self.floating = None
            self._whole("Crop", raster.copy_surface(pixels))
        elif self.region is not None:
            reg = self.region
            self.region = None
            self._whole("Crop", raster.crop(self.surface, reg.box(self.width, self.height), reg,
                                            self.s["secondary"]))
        else:
            return
        self.hadj.set_value(0)
        self.vadj.set_value(0)
        self.notify("selection")

    def transform(self, name, fn):
        """Turn, flip, resize or skew: the floating selection when there is
        one (lifted first from a selection), else the whole picture."""
        self.commit_text()
        self.commit_shape()
        if self.region is not None:
            self.lift()
        fl = self.floating
        if fl is not None:
            src = self.selected_pixels() if (fl.rect[2], fl.rect[3]) != (fl.pixels.get_width(),
                                                                          fl.pixels.get_height()) else fl.pixels
            out = fn(src)
            old = fl.rect
            fl.pixels = out
            fl.keyed = None
            fl.rect = (old[0], old[1], out.get_width(), out.get_height())
            self.damage_image(core.union_rect(old, fl.rect), pad=HIT)
            self.notify("selection")
            return
        self._whole(name, fn(self.surface))

    def rotate(self, degrees):
        self.transform("Rotate", lambda s: raster.rotate(s, degrees))

    def flip(self, horizontal):
        self.transform("Flip", lambda s: raster.flip(s, horizontal))

    def resize_skew(self, width, height, ax, ay):
        def fn(s):
            out = s
            if (width, height) != (s.get_width(), s.get_height()):
                out = raster.resize(out, width, height)
            if ax or ay:
                out = raster.skew(out, ax, ay, self.s["secondary"])
            return out
        self.transform("Resize", fn)

    def set_canvas_size(self, width, height):
        self.commit_pending()
        if (width, height) != (self.width, self.height):
            self._whole("Canvas size", raster.canvas_size(self.surface, width, height, self.s["secondary"]))

    def target_size(self):
        """What Resize and skew works on: the selection's size or the picture's."""
        if self.floating is not None:
            return (int(round(self.floating.rect[2])), int(round(self.floating.rect[3])))
        if self.region is not None:
            box = self.region.box(self.width, self.height)
            return (box[2], box[3])
        return (self.width, self.height)

    # -- shapes --
    def _shape_press(self, who, vx, vy, ix, iy, shift):
        sh = self.shape
        if sh is not None:
            if sh.kind == "polygon" and not sh.closed:
                if core.polygon_closes(sh.points, ix, iy, HIT / self.zoom):
                    sh.closed = True
                    self.commit_shape()
                    self.op = {"kind": "none", "who": who}
                    return
                sh.points.append((ix, iy))
                self.op = {"kind": "polygon-point", "who": who}
                self.damage_image(sh.box(), pad=HIT)
                return
            for i, p in enumerate(sh.control_points()):
                px, py = self.to_view(*p)
                if max(abs(px - vx), abs(py - vy)) <= HIT:
                    self.op = {"kind": "shape-edit", "who": who, "handle": "point", "index": i,
                               "start": (ix, iy), "orig": p}
                    return
            if sh.kind in core.BOX_SHAPES:
                hit = self._hit_rect(sh.rect(), vx, vy)
                if hit:
                    self.op = {"kind": "shape-edit", "who": who, "handle": hit, "start": (ix, iy),
                               "rect": sh.rect()}
                    return
            elif self._near_shape(sh, vx, vy):
                self.op = {"kind": "shape-edit", "who": who, "handle": "move", "start": (ix, iy)}
                return
            self.commit_shape()
        if self.region:
            self.region = None
            self.notify("selection")
        kind = self.s["shape"]
        s = self.s
        self.shape = raster.Shape(kind, (ix, iy), (ix, iy), outline=s["outline"], fill=s["fill"],
                                  width=s["sizes"]["shape"], stroke_colour=s["primary"], fill_colour=s["secondary"])
        self.op = {"kind": "shape-new", "who": who}

    def _near_shape(self, sh, vx, vy):
        pts = sh.control_points()
        if not pts:
            return False
        if sh.kind == "curve":
            pts = core.bezier_points(sh.p0, sh.c1, sh.c2, sh.p1, 24)
        pts = [self.to_view(*p) for p in pts]
        for a, b in zip(pts, pts[1:] + ([pts[0]] if sh.kind == "polygon" else [])):
            dx, dy = b[0] - a[0], b[1] - a[1]
            n = dx * dx + dy * dy
            t = 0 if n == 0 else max(0, min(1, ((vx - a[0]) * dx + (vy - a[1]) * dy) / n))
            if math.hypot(a[0] + t * dx - vx, a[1] + t * dy - vy) <= HIT + sh.width * self.zoom / 2:
                return True
        return sh.kind == "polygon" and sh.closed and core.point_in_polygon(vx, vy, pts)

    # -- text --
    def _text_press(self, who, vx, vy, ix, iy):
        if self.text is not None:
            rect = core.grow_rect(self.text["rect"], 3 / self.zoom)
            hit = self._hit_rect(rect, vx, vy)
            if hit and hit != "move":
                self.op = {"kind": "text-edit", "who": who, "handle": hit, "start": (ix, iy),
                           "rect": self.text["rect"]}
                return
            if hit == "move":
                # the border (the text itself takes presses inside): move the box
                self.op = {"kind": "text-edit", "who": who, "handle": "move", "start": (ix, iy),
                           "rect": self.text["rect"]}
                return
            self.commit_text()
        if self.region:
            self.region = None
            self.notify("selection")
        self.op = {"kind": "text-new", "who": who, "start": (ix, iy), "rect": (ix, iy, 0, 0)}

    def _child_position(self, _overlay, child, alloc):
        if child is not self.text_view or self.text is None:
            return False
        x, y, w, h = self._view_rect(self.text["rect"])
        alloc.x, alloc.y = int(x), int(y)
        alloc.width, alloc.height = max(8, int(w)), max(8, int(h))
        return True

    def _style_text(self):
        s = self.s
        size = core.points_to_pixels(s["font_size"]) * self.zoom
        r, g, b = core.hex_to_rgb(s["primary"])
        css = ("textview, textview text { background-color: transparent; color: rgb(%d,%d,%d); "
               "caret-color: rgb(%d,%d,%d); font-family: \"%s\"; font-size: %.2fpx; font-weight: %s; "
               "font-style: %s; padding: 0; } textview text selection { background-color: alpha(@kite_accent, 0.4); }"
               % (r, g, b, r, g, b, s["font"].replace('"', ""), max(1.0, size), "bold" if s["bold"] else "normal",
                  "italic" if s["italic"] else "normal"))
        try:
            self.text_css.load_from_data(css.encode("utf-8"))
        except Exception:
            pass
        buf = self.text_view.get_buffer()
        tag = buf.get_tag_table().lookup("u")
        if tag is None:
            tag = buf.create_tag("u", underline=1)
        start, end = buf.get_start_iter(), buf.get_end_iter()
        buf.remove_tag(tag, start, end)
        if s["underline"]:
            buf.apply_tag(tag, start, end)
        self.area.queue_draw()

    def _show_text(self):
        self._style_text()
        self.text_view.show()
        self.queue_resize()
        self.text_view.grab_focus()
        self.area.queue_draw()

    def _hide_text(self):
        self.text_view.hide()
        self.text_view.get_buffer().set_text("")

    def _text_changed(self):
        if self.text is None:
            return
        buf = self.text_view.get_buffer()
        text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False)
        s = self.s
        if s["underline"]:
            tag = buf.get_tag_table().lookup("u")
            if tag is not None:
                buf.apply_tag(tag, buf.get_start_iter(), buf.get_end_iter())
        x, y, w, h = self.text["rect"]
        need = raster.text_height(text or "Mg", w, s["font"], s["font_size"], s["bold"], s["italic"]) + 4
        if need > h:                   # the box grows down as the text needs, as Paint's
            self.text["rect"] = (x, y, w, need)
            self.queue_resize()
            self.area.queue_draw()

    def _text_key(self, _view, event):
        if event.keyval == Gdk.KEY_Escape:
            self.commit_text()
            return True
        return False

    # ----------------------------------------------------------------- cursor --
    def _update_cursor(self, vx=None, vy=None):
        win = self.area.get_window()
        if win is None:
            return
        name = CURSORS.get(self.tool, "default")
        if vx is not None:
            handle = self._hit_canvas_handle(vx, vy)
            if handle:
                name = HANDLE_CURSORS[handle]
            elif self.tool == "select" and self.floating is not None:
                hit = self._hit_rect(self.floating.rect, vx, vy)
                name = HANDLE_CURSORS.get(hit, name)
            elif self.tool == "select" and self.region is not None and not self.region.points \
                    and not self.region.inverted:
                hit = self._hit_rect(self.region.rect, vx, vy)
                name = HANDLE_CURSORS.get(hit, name)
            elif self.tool == "shape" and self.shape is not None and self.shape.kind in core.BOX_SHAPES:
                hit = self._hit_rect(self.shape.rect(), vx, vy)
                name = HANDLE_CURSORS.get(hit, name)
            elif self.tool == "text" and self.text is not None:
                hit = self._hit_rect(core.grow_rect(self.text["rect"], 3 / self.zoom), vx, vy)
                name = HANDLE_CURSORS.get(hit, name)
        if name == self.cursor_name:
            return
        self.cursor_name = name
        win.set_cursor(Gdk.Cursor.new_from_name(win.get_display(), name))
