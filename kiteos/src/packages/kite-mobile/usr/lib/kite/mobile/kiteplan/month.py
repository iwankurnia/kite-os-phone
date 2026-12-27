"""A month under a finger: its days, small dots for what they hold, one chosen. A finger to the side goes to the month
beside it. It is drawn once for each month and then only moved. The arrow keys go from day to day."""
import datetime as dt

import kitemobile as km
import kitedate  # noqa: I001  (kitemobile says where it is)

km.PhoneWindow                                              # loads GTK and the toolkit
import cairo  # noqa: E402
import kiteui  # noqa: E402
from gi.repository import Gdk, Gtk, Pango, PangoCairo  # noqa: E402
from kitemobile import curves, metrics  # noqa: E402
from kitemobile.touch import claim, when  # noqa: E402

HEAD, ROW, DOT = 24, 48, 2.5
COLOURS = {"mine": "kite_accent", "other": "kite_accent", "holiday": "kite_danger", "leave": "km_second", "birthday": "km_second"}


def first_of(day):
    return day.replace(day=1)


def step(day, months):
    """The same day MONTHS later, or the last one that month has."""
    year, month = divmod(day.year * 12 + day.month - 1 + months, 12)
    if not 1 <= year <= 9998:
        return day
    last = (dt.date(year + month // 11, (month + 1) % 12 + 1, 1) - dt.timedelta(days=1)).day
    return dt.date(year, month + 1, min(day.day, last))


def week_begins():
    """0 Monday, 6 Sunday: as the shade's calendar has it."""
    kiteui._mica_lib()                                      # puts the shell's folder on the path
    try:
        from kiteshell import clock
        return clock.first_weekday()
    except (ImportError, AttributeError):
        return 0


class Month(Gtk.DrawingArea):
    """MARKS(first, last) -> {date: [kind]}; ON_CHOSEN(date) for every new one, ON_TAP(date) for a finger on it;
    ON_MONTH(first day) when another month shows."""
    kite_bleeds = True                                      # seven of them want 48 each: it keeps 8 to the edges, not 16

    def __init__(self, day, marks=None, on_chosen=None, on_month=None, on_tap=None):
        super().__init__()
        self.day, self.shown = day, first_of(day)
        self.marks, self.on_chosen, self.on_month = marks or (lambda _a, _b: {}), on_chosen, on_month
        self.on_tap = on_tap
        self.starts = week_begins()
        self.pictures, self.stamp = {}, None
        self.offset, self.stop, self.speed = 0.0, None, None
        self.set_can_focus(True)
        self.set_margin_start(metrics.SMALL)
        self.set_margin_end(metrics.SMALL)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK | Gdk.EventMask.BUTTON_MOTION_MASK |
                        Gdk.EventMask.TOUCH_MASK)
        drag = self.drag = Gtk.GestureDrag.new(self)
        drag.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        drag.connect("drag-begin", self._begin)
        drag.connect("drag-update", self._move)
        drag.connect("drag-end", self._end)
        self.kite_takes_drag = Gtk.Orientation.HORIZONTAL
        self.moving = False
        self.connect("draw", self._draw)
        self.connect("key-press-event", self._key)
        self.connect("style-updated", lambda *_: self.forget())
        from kitemobile.widgets import _role
        self.get_accessible().set_role(_role("CALENDAR"))
        self._size()
        self._say()

    # -- what it shows
    def begin(self, first=None):
        """The day in the first corner."""
        first = first or self.shown
        return first - dt.timedelta(days=(first.weekday() - self.starts) % 7)

    def weeks(self, first=None):
        first = first or self.shown
        days = (step(first, 1) - self.begin(first)).days
        return (days + 6) // 7

    def _size(self):
        self.set_size_request(-1, HEAD + ROW * self.weeks())

    def _say(self):
        km.set_name(self, "%s, %s chosen" % (kitedate.month(self.shown.year, self.shown.month), kitedate.date(self.day, year=False)))

    def forget(self):
        """What the days hold has changed."""
        self.pictures = {}
        self.queue_draw()

    def go(self, day, tell=True):
        """Choose DAY, and show its month."""
        self.day = day
        other = first_of(day) != self.shown
        if other:
            self.shown = first_of(day)
            self._size()
        self._say()
        self.forget()
        if tell and other and self.on_month:
            self.on_month(self.shown)
        if tell and self.on_chosen:
            self.on_chosen(day)

    # -- drawing
    def _colour(self, name):
        found, c = self.get_style_context().lookup_color(name)
        if not found:
            context = self.get_style_context()
            c = context.get_color(context.get_state())
        return c.red, c.green, c.blue, c.alpha

    def _words(self, cr, text, x, y, w, h, px, colour, weight=Pango.Weight.NORMAL):
        layout = self.create_pango_layout(text)
        font = Pango.FontDescription("Inter")
        font.set_absolute_size(px * Pango.SCALE)
        font.set_weight(weight)
        layout.set_font_description(font)
        width, height = layout.get_pixel_size()
        cr.set_source_rgba(*colour)
        cr.move_to(x + (w - width) / 2, y + (h - height) / 2)
        PangoCairo.show_layout(cr, layout)

    def _picture(self, first, width):
        if first in self.pictures:
            return self.pictures[first]
        scale, weeks = self.get_scale_factor(), self.weeks(first)
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, width * scale, (HEAD + ROW * weeks) * scale)
        surface.set_device_scale(scale, scale)
        cr = cairo.Context(surface)
        ink, second = self._colour("theme_fg_color"), self._colour("km_second")
        accent, on = self._colour("kite_accent"), self._colour("kite_on_accent")
        larger = min(1.25, km.text_scale())
        each, begin, today = width / 7.0, self.begin(first), dt.date.today()
        marks = self.marks(begin, begin + dt.timedelta(days=7 * weeks - 1))
        for i in range(7):
            name = (begin + dt.timedelta(days=i)).strftime("%a")
            self._words(cr, name if larger < 1.2 else name[:1], i * each, 0, each, HEAD - 4, 13 * larger, second, Pango.Weight.MEDIUM)
        for n in range(7 * weeks):
            day = begin + dt.timedelta(days=n)
            x, y = n % 7 * each, HEAD + n // 7 * ROW
            here, kinds = day.month == first.month, marks.get(day, [])
            colour = self._colour("kite_danger_text") if "holiday" in kinds or day.weekday() == 6 else ink
            middle, up = x + each / 2, y + 19
            if day == self.day:
                cr.arc(middle, up, 17, 0, 6.2832)
                cr.set_source_rgba(*(accent if day == today else self._colour("kite_accent_soft")))
                cr.fill()
            if day == today:
                colour = on if day == self.day else self._colour("km_accent_words")
            if not here:
                colour = (*colour[:3], 0.45)
            self._words(cr, str(day.day), x, y, each, 38, 16 * larger, colour, Pango.Weight.SEMIBOLD if day == today else Pango.Weight.NORMAL)
            dots = [k for k in ("mine", "holiday", "birthday", "leave") if k in kinds]
            for i, kind in enumerate(dots):
                c = self._colour(COLOURS[kind])
                cr.set_source_rgba(*c[:3], c[3] * (1 if here else 0.45))
                cr.arc(middle + (i - (len(dots) - 1) / 2.0) * 8, y + 42, DOT, 0, 6.2832)
                cr.fill()
        surface.flush()
        self.pictures[first] = surface
        return surface

    def _draw(self, _w, cr):
        width = self.get_allocated_width()
        stamp = width, self.get_scale_factor(), dt.date.today()
        if stamp != self.stamp:
            self.stamp, self.pictures = stamp, {}
        cr.rectangle(0, 0, width, self.get_allocated_height())
        cr.clip()
        gap = width + 2 * metrics.SMALL
        for by in ((0,) if not self.offset else (0, -1 if self.offset > 0 else 1)):
            cr.set_source_surface(self._picture(step(self.shown, by), width), round(self.offset + by * gap), 0)
            cr.paint()
        if self.has_focus() and self.get_toplevel().get_focus_visible():
            n = (self.day - self.begin()).days
            if 0 <= n < 7 * self.weeks():
                each = width / 7.0
                cr.set_source_rgba(*self._colour("kite_accent"))
                cr.set_line_width(2)
                cr.arc(n % 7 * each + each / 2, HEAD + n // 7 * ROW + 19, 20, 0, 6.2832)
                cr.stroke()
        return False

    # -- a finger
    def _begin(self, _gesture, _x, _y):
        if self.stop:
            self.stop()
            self.stop = None
        self.moving, self.speed, self.from_ = False, curves.Speed(), self.offset

    def _move(self, gesture, dx, dy):
        if not self.moving:
            if abs(dx) < metrics.SLOP or abs(dx) < 1.2 * abs(dy):
                return
            claim(gesture)
            self.moving = True
            for by in (-1, 1):                              # both are ready before the first one shows
                self._picture(step(self.shown, by), self.get_allocated_width())
        self.speed.add(when(gesture), dx)
        self.offset = self.from_ + dx
        self.queue_draw()

    def _end(self, gesture, dx, dy):
        if not self.moving:
            if abs(dx) < metrics.SLOP and abs(dy) < metrics.SLOP:
                _ok, x, y = gesture.get_start_point()
                self._tap(x, y)
            return
        self.moving = False
        width = self.get_allocated_width() + 2 * metrics.SMALL
        lands = self.offset + self.speed.value(when(gesture)) * 0.15
        by = -1 if lands > width / 2 else 1 if lands < -width / 2 else 0
        start, end = self.offset, -by * width

        def done():
            self.stop, self.offset = None, 0.0
            if by:
                today = dt.date.today()
                there = step(self.shown, by)
                km.haptic("tick")
                self.go(today if first_of(today) == there else there)
            self.queue_draw()

        def move(t):
            self.offset = start + (end - start) * t
            self.queue_draw()
        self.stop = metrics.animate(self, 220, move, done)

    def _tap(self, x, y):
        row = int((y - HEAD) // ROW)
        if y < HEAD or not 0 <= row < self.weeks():
            return
        column = max(0, min(6, int(x // (self.get_allocated_width() / 7.0))))
        self.grab_focus()
        self.go(self.begin() + dt.timedelta(days=7 * row + column))
        if self.on_tap:
            self.on_tap(self.day)

    def _key(self, _w, event):
        days = {Gdk.KEY_Left: -1, Gdk.KEY_Right: 1, Gdk.KEY_Up: -7, Gdk.KEY_Down: 7}.get(event.keyval)
        if days:
            self.go(self.day + dt.timedelta(days=days))
        elif event.keyval in (Gdk.KEY_Page_Up, Gdk.KEY_Page_Down):
            self.go(step(self.day, -1 if event.keyval == Gdk.KEY_Page_Up else 1))
        return bool(days) or event.keyval in (Gdk.KEY_Page_Up, Gdk.KEY_Page_Down)


class Dot(Gtk.DrawingArea):
    """What the dots of the month mean, before a row's words."""

    def __init__(self, kind):
        super().__init__()
        self.kind = kind
        self.set_size_request(metrics.ICON, metrics.ICON)
        self.connect("draw", self._draw)

    def _draw(self, _w, cr):
        found, c = self.get_style_context().lookup_color(COLOURS.get(self.kind, "kite_accent"))
        cr.set_source_rgba(c.red, c.green, c.blue, c.alpha)
        cr.arc(self.get_allocated_width() / 2, self.get_allocated_height() / 2, 5, 0, 6.2832)
        cr.fill()
        return False
