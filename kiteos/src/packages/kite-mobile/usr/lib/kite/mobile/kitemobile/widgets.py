"""Rows, cards, buttons and small controls at a thumb's size.

The look is /usr/share/kite/mobile/mobile.css (class names start with "km-"),
in KiteOS's own colour names, so light, dark and the accent follow by
themselves. What takes a touch may be larger than what is drawn: a button's
transparent border counts as the button.
"""
import math
import re

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("PangoCairo", "1.0")
import kiteui  # noqa: E402
from gi.repository import Gdk, GLib, GObject, Gtk, Pango, PangoCairo  # noqa: E402

from . import curves, glass, hold, metrics  # noqa: E402
from .haptics import haptic  # noqa: E402
from .metrics import animate, text_scale  # noqa: E402
from .oskclient import enter_does  # noqa: E402
from .touch import claim, lead, when  # noqa: E402

add_class = kiteui.add_class
_DesktopCard = kiteui.Card              # the laptop's, before adapt.py puts ours in its place


MARKS = dict.fromkeys(range(0x2066, 0x206a))        # which way a part of a line is written: for the eye only


def set_name(widget, text):
    """What the screen reader says for WIDGET (every control without words)."""
    accessible = widget.get_accessible()
    if accessible is not None and text:
        accessible.set_name(text.translate(MARKS))
    return widget


def rtl(widget):
    """WIDGET's language is written from right to left: what this file places by
    numbers is mirrored, as GTK does with the rest."""
    return widget.get_direction() == Gtk.TextDirection.RTL


def mirrored(allocation, rect):
    rect.x = 2 * allocation.x + allocation.width - rect.x - rect.width
    return rect


_WAYS = (("go-previous-symbolic", "go-next-symbolic"), ("pan-start-symbolic", "pan-end-symbolic"))
_OTHER_WAY = {a: b for pair in _WAYS for a, b in (pair, pair[::-1])}


def facing(icon):
    """An arrow says "on" or "back", not "right" or "left"."""
    return _OTHER_WAY.get(icon, icon) if Gtk.Widget.get_default_direction() == Gtk.TextDirection.RTL else icon


def icon_image(icon, size=24):
    if isinstance(icon, Gtk.Widget):
        return icon
    return kiteui.icon_image(facing(icon), size)


class Label(Gtk.Label):
    """Words that wrap to LINES lines and then end with "…"; larger words get
    as many lines more, so they say as much. USE is what they are, and gives size, weight, colour and line height (metrics.WORDS):
    "title", "number", "head", "body", "value", "tab", "second", "section",
    "hint"."""

    def __init__(self, text="", *classes, lines=1, xalign=0.0, use="body"):
        super().__init__(label=text or "", xalign=xalign)
        self.set_ellipsize(Pango.EllipsizeMode.END)
        if lines > 1:
            self.set_line_wrap(True)
            self.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            self.set_lines(math.ceil(lines * max(1.0, text_scale())))
        add_class(self, "km-t-" + use, *classes)
        if "km-section" in classes:             # by these a screen reader finds its way down the page
            self.get_accessible().set_role(_role("HEADING"))
        self.set_attributes(line_height(use))
        if lines > 1:
            self.connect("notify::label", _keep_together, use)
            _keep_together(self, None, use)


class Title(Label):
    """A page's title: 28, and 18 beside a Back button or once the page has scrolled. For the second it is drawn
    smaller, by and by, and keeps its place: as a change of the font's size it laid the whole window out again in
    each of nine frames, 20 ms each with a long list, just as the list began to move (audit of 26 December 2026)."""

    def __init__(self, text="", *classes):
        super().__init__(text, "km-title", *classes, use="title")
        self.part, self.scrolled, self.stop = 0.0, False, None

    def look_as(self, big, scrolled=False):
        """BIG: of a first page; else 18 for good."""
        ctx = self.get_style_context()
        if big == ctx.has_class("km-small"):
            (ctx.remove_class if big else ctx.add_class)("km-small")
        scrolled = big and scrolled
        if scrolled == self.scrolled:
            return
        self.scrolled = scrolled
        if self.stop:
            self.stop()
        first, last = self.part, 1.0 if scrolled else 0.0

        def step(t):
            self.part = first + (last - first) * t
            self.queue_draw()
        self.stop = metrics.animate(self, metrics.QUICK if big else 0, step)

    def do_draw(self, cr):
        if self.part <= 0:
            return Gtk.Label.do_draw(self, cr)
        small, large = metrics.WORDS["small"][0], metrics.WORDS["title"][0]
        size = 1.0 + (small / float(large) - 1.0) * self.part
        width, height = self.get_allocated_width(), self.get_allocated_height()
        layout, color = self.get_layout(), self.get_style_context().get_color(self.get_state_flags())
        if layout.is_ellipsized():              # smaller, more of it can be read
            layout = layout.copy()
            layout.set_width(int(width / size * Pango.SCALE))
        cr.save()
        cr.translate(0, height / 2.0)
        cr.scale(size, size)
        right = self.get_direction() == Gtk.TextDirection.RTL
        cr.translate(width / size - layout.get_pixel_size()[0] if right else 0, -layout.get_pixel_size()[1] / 2.0)
        Gdk.cairo_set_source_rgba(cr, color)
        PangoCairo.show_layout(cr, layout)
        cr.restore()
        return False


def _keep_together(label, _what, use):
    """"Wi-Fi" is one word: no line ends after its hyphen."""
    text, attrs = label.get_text(), None
    for found in re.finditer("Wi-Fi", text):
        attrs = attrs or line_height(use).copy()
        whole = Pango.attr_allow_breaks_new(False)
        whole.start_index, whole.end_index = (len(text[:i].encode()) for i in found.span())
        attrs.insert(whole)
    if attrs is not None or getattr(label, "kite_kept", False):
        label.set_attributes(attrs or line_height(use))
    label.kite_kept = attrs is not None


_lines = {}


def line_height(use):
    """The attributes that give words of USE their line: half of the room
    more above, half below, so the words stay in the middle."""
    if use not in _lines:
        px, line = metrics.WORDS[use]
        attrs = Pango.AttrList()
        attrs.insert(Pango.attr_line_height_new(line / (px * metrics.FONT_LINE)))
        _lines[use] = attrs
    return _lines[use]


def Number(text="", *classes):          # noqa: N802
    """The one big number of a page: a clock, a timer, an amount. Its figures
    are all of one width, so nothing jumps when it counts."""
    return Label(text, *classes, use="number", xalign=0.5)


_ink = {}


def ink(name, size=metrics.ICON):
    """The empty room round what is drawn in the symbol NAME at SIZE px: (left,
    top, right, bottom). Symbols are lined up by what the eye sees, and three
    dots are far narrower than their box."""
    key = (name, size)
    if key not in _ink:
        _ink[key] = (0, 0, 0, 0)
        info = Gtk.IconTheme.get_default().lookup_icon_for_scale(name, size, 2, Gtk.IconLookupFlags.FORCE_SIZE)
        try:
            pixbuf = info.load_icon() if info is not None else None
        except GLib.Error:
            pixbuf = None
        if pixbuf is not None and pixbuf.get_has_alpha():
            w, h, stride, data = pixbuf.get_width(), pixbuf.get_height(), pixbuf.get_rowstride(), pixbuf.get_pixels()
            rows = [max(data[y * stride + 3:y * stride + w * 4:4]) > 60 for y in range(h)]
            columns = [any(data[y * stride + x * 4 + 3] > 60 for y in range(h) if rows[y]) for x in range(w)]
            if any(rows):
                part = size / float(w)
                _ink[key] = (columns.index(True) * part, rows.index(True) * part, columns[::-1].index(True) * part,
                             rows[::-1].index(True) * part)
    return _ink[key]


_weights = {}
FULL = 0.62                     # the part of its square a KiteOS icon covers on the whole (Petal, seen over the set)


def visual(name, size=metrics.TILE):
    """How the coloured icon NAME has to be drawn to look as large as its
    neighbours and to stand in the middle: (scale, dx, dy). Icons differ in
    outline (a round clock, a flat folder, a narrow phone): of one size they
    look large and small. The scale brings each to the same area, within
    12 %; DX and DY (px at SIZE) bring its weight to the middle, within 4 %.
    Worked out once for a name."""
    if name not in _weights:
        _weights[name] = (1.0, 0.0, 0.0)
        info = Gtk.IconTheme.get_default().lookup_icon(name, metrics.TILE, Gtk.IconLookupFlags.FORCE_SIZE)
        try:
            pixbuf = info.load_icon() if info is not None else None
        except GLib.Error:
            pixbuf = None
        if pixbuf is not None and pixbuf.get_has_alpha():
            w, h, stride, data = pixbuf.get_width(), pixbuf.get_height(), pixbuf.get_rowstride(), pixbuf.get_pixels()
            alpha = b"".join(data[y * stride + 3:y * stride + w * 4:4] for y in range(h))
            total = sum(alpha)
            if total:
                rows = [sum(alpha[y * w:(y + 1) * w]) for y in range(h)]
                columns = [sum(alpha[x::w]) for x in range(w)]
                cx = sum((x + 0.5) * v for x, v in enumerate(columns)) / total / w
                cy = sum((y + 0.5) * v for y, v in enumerate(rows)) / total / h
                scale = (FULL * 255.0 * w * h / total) ** 0.5

                def near(v):
                    return max(-0.04, min(0.04, v))
                _weights[name] = (max(0.88, min(1.12, scale)), near(0.5 - cx), near(0.5 - cy))
    scale, dx, dy = _weights[name]
    return scale, dx * size, dy * size


class AppIcon(Gtk.DrawingArea):
    """The coloured icon NAME in a square of SIZE, as large to the eye as the
    others beside it (visual()). For a dock, Home, Start, Task view, sharing."""

    def __init__(self, name, size=metrics.TILE):
        super().__init__()
        self.icon, self.size, self.surface = name, size, None
        self.set_size_request(size, size)
        self.set_valign(Gtk.Align.CENTER)
        self.set_halign(Gtk.Align.CENTER)
        self.connect("draw", self._draw)

    def _draw(self, _widget, cr):
        scale, dx, dy = visual(self.icon, self.size)
        side, factor = max(1, int(round(self.size * scale))), self.get_scale_factor()
        if self.surface is None:
            info = Gtk.IconTheme.get_default().lookup_icon_for_scale(self.icon, side, factor, Gtk.IconLookupFlags.FORCE_SIZE)
            if info is None:
                return False
            try:
                self.surface = info.load_surface(self.get_window())
            except GLib.Error:
                return False
        step = 1.0 / factor                     # on whole pixels, or the icon is soft
        x = round(((self.size - side) / 2.0 + dx) / step) * step
        y = round(((self.size - side) / 2.0 + dy) / step) * step
        cr.set_source_surface(self.surface, x, y)
        cr.paint()
        return False


class Column(Gtk.Box):
    """Widgets one under the other with the grid's distances: 8 under a
    section's name, 24 above one, 12 between cards; 16 to both edges (MARGIN),
    except for what runs out at the side (Chips)."""

    def __init__(self, *children, margin=metrics.MARGIN):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.margin, self.last = margin, None
        self.put(*children)

    def put(self, *children, expand=False):
        for child in children:
            section = isinstance(child, _SectionName)
            if self.last is None:
                above = 0
            elif isinstance(self.last, _SectionName):
                above = metrics.SMALL
            elif section:
                above = metrics.WIDE
            else:                               # a field has its name over it: more room round it than in it
                above = metrics.MARGIN if isinstance(child, Field) or isinstance(self.last, Field) else metrics.GAP
            child.set_margin_top(child.get_margin_top() + above)
            if not getattr(child, "kite_bleeds", False):
                child.set_margin_start(child.get_margin_start() + self.margin)
                child.set_margin_end(child.get_margin_end() + self.margin)
            self.pack_start(child, expand, expand, 0)
            self.last = child
        return self

    def clear(self):
        for child in self.get_children():
            child.destroy()
        self.last = None


def Panel(child):                       # noqa: N802
    """A card round one widget that is no list of rows."""
    box = Gtk.Box()
    add_class(box, "kite-card", "km-panel")
    box.pack_start(child, True, True, 0)
    return box


def pill_text(label, use="tab"):
    """The words in something that keeps its size (a pill, a key, the status
    bar): they grow with the text size to 130 % and no further."""
    label.kite_px = metrics.WORDS[use][0] * min(text_scale(), metrics.CUT_SCALE)
    label.set_attributes(tab_words(label.kite_px, use))
    return label


def tab_words(px, use="tab"):
    """Pango attributes for words at PX, with the line height of USE."""
    size, line = metrics.WORDS[use]
    attrs = Pango.AttrList()
    attrs.insert(Pango.attr_size_new_absolute(int(px * Pango.SCALE)))
    attrs.insert(Pango.attr_line_height_new(line / (size * metrics.FONT_LINE)))
    return attrs


# ---------------------------------------------------------------- touch --
def on_long_press(widget, callback):
    """CALLBACK() after a finger (or the mouse) rested on WIDGET; the tap
    that would follow on the lift is left out."""
    gesture = Gtk.GestureLongPress.new(widget)
    gesture.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)

    def pressed(_x, _y):
        claim(gesture)
        haptic("long-press")
        callback()
    hold.long_press(gesture, pressed)
    widget.kite_long_press = gesture    # GTK holds no reference to a gesture
    return widget


class _Slide(Gtk.Container):
    """FRONT over BACK, FRONT moved sideways by `offset`; nothing leaves the
    box. One row's area is all that is drawn when it moves."""
    __gtype_name__ = "KiteMobileSlide"
    front = back = None

    def __init__(self, front, back):
        super().__init__()
        self.set_has_window(False)
        self.offset = 0
        for name, child in (("back", back), ("front", front)):
            setattr(self, name, child)
            child.set_parent(self)

    def do_forall(self, _internals, callback, *data):
        for child in (self.back, self.front):
            if child is not None:
                callback(child, *data)

    def do_add(self, _child):
        raise ValueError("a slide has its two children already")

    def do_remove(self, child):
        for name in ("front", "back"):
            if getattr(self, name) is child:
                setattr(self, name, None)
                child.unparent()

    def do_child_type(self):
        return Gtk.Widget.__gtype__

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_get_preferred_width(self):
        return self.front.get_preferred_width() if self.front else (0, 0)

    def do_get_preferred_height_for_width(self, width):
        return self.front.get_preferred_height_for_width(width) if self.front else (0, 0)

    def do_get_preferred_height(self):
        return self.front.get_preferred_height() if self.front else (0, 0)

    def do_get_preferred_width_for_height(self, _height):
        return self.do_get_preferred_width()

    def move(self, offset):
        offset = int(round(offset))
        if offset != self.offset:
            self.offset = offset
            self.back.set_child_visible(offset != 0)
            ctx = self.front.get_style_context()
            (ctx.add_class if offset else ctx.remove_class)("km-moving")
            self.queue_allocate()

    def do_size_allocate(self, allocation):
        self.set_allocation(allocation)
        if self.back is not None:
            self.back.set_child_visible(self.offset != 0)
            self.back.size_allocate(allocation)
        if self.front is not None:
            rect = Gdk.Rectangle()
            rect.x, rect.y = allocation.x + self.offset, allocation.y
            rect.width, rect.height = allocation.width, allocation.height
            self.front.size_allocate(rect)
        self.queue_draw()

    def _outline(self, cr, width, height, radius=11):
        """The row's part of its card: round where the card is."""
        row = self.get_ancestor(Gtk.ListBoxRow)
        rows = [r for r in row.get_parent().get_children() if r.get_visible()] if row is not None and \
            row.get_parent() is not None else [row]
        top = radius if row is rows[0] else 0
        foot = radius if row is rows[-1] else 0
        cr.new_sub_path()
        cr.arc(top, top, top, 3.1416, 4.7124)
        cr.arc(width - top, top, top, 4.7124, 6.2832)
        cr.arc(width - foot, height - foot, foot, 0, 1.5708)
        cr.arc(foot, height - foot, foot, 1.5708, 3.1416)
        cr.close_path()

    def do_draw(self, cr):
        cr.save()
        self._outline(cr, self.get_allocated_width(), self.get_allocated_height())
        cr.clip()
        if self.offset and self.back is not None:       # only where the row has gone: its margins are clear
            width = self.get_allocated_width()
            cr.save()
            cr.rectangle(0 if self.offset > 0 else width + self.offset, 0, abs(self.offset), self.get_allocated_height())
            cr.clip()
            self.propagate_draw(self.back, cr)
            cr.restore()
        if self.front is not None:
            self.propagate_draw(self.front, cr)
        cr.restore()
        return False


class SwipeRow(Gtk.ListBoxRow):
    """A row whose content moves aside under the finger and shows what a
    swipe does. LEFT and RIGHT are (icon, words, callback[, destructive]):
    LEFT is done by a swipe to the left. Past a third of the row (or thrown
    that way) it is done; else the row comes back. A swipe is never the only
    way: the same action is in the row's menu. Do it at once and offer Undo
    (window.snack), never ask. LEAD is the width of the picture its words come
    after, for the line between rows."""

    def __init__(self, content, left=None, right=None, lead=0):
        super().__init__()
        self.lead_size = lead
        self.actions = {-1: left, 1: right}
        back = Gtk.Box()
        back.set_direction(Gtk.TextDirection.LTR)       # a swipe to the left uncovers the right side in every language
        self.sides = {}
        for sign, action in self.actions.items():
            if action is None:
                continue
            side = Gtk.Box(spacing=metrics.MARGIN)
            side.set_direction(Gtk.TextDirection.LTR)
            side.pack_start(icon_image(action[0]), False, False, 0)
            side.pack_start(Label(action[1], "km-swipe-words"), False, False, 0)
            side.set_margin_start(metrics.MARGIN)
            side.set_margin_end(metrics.MARGIN)
            (back.pack_start if sign > 0 else back.pack_end)(side, False, False, 0)
            self.sides[sign] = side
        add_class(content, "km-swipe-front")
        self.back = back
        self.slide = _Slide(content, back)
        back.show_all()
        holder = Gtk.EventBox(visible_window=False)     # a list row has no window to feel a finger with
        holder.add(self.slide)
        super().add(holder)
        add_class(self, "km-swipe-row")
        self.set_selectable(False)
        self._stop = None
        self.sign = 0
        self.speed = curves.Speed()
        drag = self.drag = Gtk.GestureDrag.new(holder)
        drag.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        drag.connect("drag-begin", self._begin)
        drag.connect("drag-update", self._update)
        drag.connect("drag-end", self._end)
        drag.connect("cancel", lambda *_: self._settle(0))
        self.slide.kite_takes_drag = Gtk.Orientation.HORIZONTAL

    def set_lead(self, _size):
        """What is in the row is the app's."""

    def _begin(self, gesture, *_):
        if self._stop:
            self._stop()
        self.sign, self.speed = 0, curves.Speed()
        self.speed.add(when(gesture), 0.0)

    def _update(self, gesture, dx, dy):
        if not self.sign:
            if max(abs(dx), abs(dy)) < metrics.SLOP:
                return
            sign = 1 if dx > 0 else -1
            if abs(dy) >= abs(dx) or not self.actions[sign]:
                gesture.set_state(Gtk.EventSequenceState.DENIED)
                return
            claim(gesture)
            self._side(sign)
            self.origin, self.passed = lead(dx), False
        shift = dx - self.origin
        if shift and not self.actions[1 if shift > 0 else -1]:
            shift = 0
        elif shift and (shift > 0) != (self.sign > 0):
            self._side(1 if shift > 0 else -1)
        self.speed.add(when(gesture), dx)
        passed = abs(shift) > self.get_allocated_width() / 3.0
        if passed != self.passed:
            self.passed = passed
            haptic("tick")
        self.slide.move(shift)

    def _side(self, sign):
        self.sign = sign
        ctx = self.back.get_style_context()
        ctx.remove_class("km-danger")
        ctx.add_class("km-swipe-back")
        if len(self.actions[sign]) > 3 and self.actions[sign][3]:
            ctx.add_class("km-danger")
        for key, side in self.sides.items():
            side.set_visible(key == sign)

    def _end(self, gesture, *_):
        if not self.sign:
            return
        width = self.get_allocated_width()
        end = curves.projected(self.slide.offset, self.speed.value(when(gesture)))
        if self.slide.offset and abs(end) > width / 3.0 and end * self.sign > 0:
            self._settle(self.sign * width, lambda c=self.actions[self.sign][2]: self._done(c))
        else:
            self._settle(0)

    def _settle(self, target, done=None):
        start = self.slide.offset
        self._stop = animate(self, 180, lambda t: self.slide.move(start + (target - start) * t), done)

    def _done(self, callback):
        """What the swipe was for. The row goes, most of the time: the list closes the gap in one soft step."""
        frame = getattr(self.get_toplevel(), "kite_phone", None)
        if frame is not None:
            frame.motion.page("replace")
        callback()

    def reset(self):
        """Back in place (the action was undone, or did nothing)."""
        self.slide.move(0)


# ----------------------------------------------------------------- rows --
_BESIDE = (Gtk.Switch, Gtk.CheckButton, Gtk.Image, Gtk.Label, Gtk.Spinner)
LINE = 1                        # px, a card's line; what is in a card counts from its outside


class Row(Gtk.ListBoxRow):
    """A card's row: 56 high, 64 with a second line, 72 with a picture, more
    when words wrap.

    TITLE, SUBTITLE   words; both may wrap to two lines
    ICON              a symbol's name (24), a coloured one with ICON_SIZE=PICTURE,
                      or a widget (an Avatar, a picture of 40)
    VALUE             a word or two at the end ("Home Wi-Fi")
    CONTROL           a switch (the whole row turns it), a slider or a field
                      (goes under the words), a drop-down (becomes a value
                      and opens a sheet), or a button
    ON_ACTIVATE       a tap on the row; shows an arrow unless CHEVRON=False
    MENU              called for a long press and for the "…" at the end

    The words of all rows of a card start on one line (Card), what stands at
    the end ends 16 from the card's edge. The arguments and attributes of
    kiteui.Row all work the same."""

    def __init__(self, title, subtitle=None, icon=None, control=None, on_activate=None, icon_size=metrics.ICON,
                 value=None, chevron=None, destructive=False, menu=None, lines=2):
        super().__init__()
        self.set_selectable(False)
        self.on_activate = on_activate
        self.control = control
        box = self.line = Gtk.Box()
        add_class(box, "km-row", "km-destructive" if destructive else None)
        self.lead, self.lead_size = Gtk.Box(halign=Gtk.Align.START), 0
        if icon is not None:
            image = icon_image(icon, max(icon_size, metrics.ICON)) if isinstance(icon, str) else icon
            image.set_valign(Gtk.Align.CENTER)
            image.set_halign(Gtk.Align.CENTER)
            image.show()                        # a hidden widget says it is 0 wide
            self.lead_size = max(image.get_preferred_width()[1], metrics.ICON)
            self.lead.pack_start(image, True, True, 0)
            if self.lead_size >= metrics.PICTURE:
                add_class(self, "km-picture")
        box.pack_start(self.lead, False, False, 0)
        self.set_lead(self.lead_size)
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        words.set_valign(Gtk.Align.CENTER)
        self.title = Label(title, "km-row-title", "kite-row-title", lines=lines)
        words.pack_start(self.title, False, False, 0)
        self.subtitle = Label(subtitle or "", "km-row-second", "kite-row-subtitle", lines=max(lines, 3), use="second")
        self.subtitle.set_no_show_all(not subtitle)
        words.pack_start(self.subtitle, False, False, 0)
        self.value = None
        self._two_lines(bool(subtitle))

        choice = control if isinstance(control, Gtk.ComboBox) and not control.get_has_entry() else None
        if choice is not None:
            value = ""
            self.on_activate = on_activate or (lambda: open_combo(self, choice))
        elif isinstance(control, Gtk.Switch) and on_activate is None:
            self.on_activate = lambda: control.get_sensitive() and control.set_active(not control.get_active())
            control.connect("notify::active", lambda *_: haptic("switch"))
            set_name(control, title)
        acts = self.on_activate is not None
        if value is not None:
            self.value = Label(value, "km-row-value", xalign=1.0, use="value")
            self.value.set_valign(Gtk.Align.CENTER)
        middle = words
        if self.value is not None:
            middle = _Shared(words, self.value)
        elif control is not None and not isinstance(control, (*_BESIDE, IconButton)):
            control.set_valign(Gtk.Align.CENTER)
            if isinstance(control, (Gtk.Scale, Gtk.Entry)) or control.get_hexpand():
                middle = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
                middle.pack_start(words, False, False, 0)
                middle.pack_start(control, False, False, 0)
                add_class(box, "km-row-tall")
            else:
                middle = kiteui.Reflow(words, control, spacing=metrics.MARGIN, lead_room=150)
        box.pack_start(middle, True, True, 0)
        if choice is not None:
            _follow_combo(self, choice)
        end = None
        if menu is not None:
            end = IconButton("view-more-symbolic", "More for %s" % title, menu, side="end")
            if isinstance(control, (Gtk.Switch, Gtk.Spinner)):      # what it does or is doing stays in sight beside the menu
                control.set_valign(Gtk.Align.CENTER)
                control.set_margin_start(metrics.MARGIN)
        elif isinstance(control, IconButton):
            end = control
            end.at_side("end")
        elif isinstance(control, _BESIDE):
            control.set_valign(Gtk.Align.CENTER)
            control.set_margin_start(metrics.MARGIN)
            control.set_margin_end(metrics.MARGIN - LINE)
            box.pack_end(control, False, False, 0)
        elif (chevron is None and acts and (control is None or choice is not None)) or chevron:
            arrow = add_class(icon_image("pan-end-symbolic", metrics.MINOR), "km-chevron")
            room = ink("pan-end-symbolic", metrics.MINOR)
            arrow.set_margin_start(max(0, int(round(metrics.SMALL - room[0]))))
            arrow.set_margin_end(int(round(metrics.MARGIN - LINE - room[2])))
            box.pack_end(arrow, False, False, 0)
        else:
            middle.set_margin_end(metrics.MARGIN - LINE)
        if end is not None:
            end.set_margin_end(0)
            side = end.image.get_margin_end()
            end.image.set_margin_end(max(0, side - LINE))       # the card's line counts
            add_class(end, "km-row-more")
            end.set_valign(Gtk.Align.FILL)
            box.pack_end(end, False, False, 0)
            if menu is not None and isinstance(control, (Gtk.Switch, Gtk.Spinner)):
                box.pack_end(control, False, False, 0)
        self.set_activatable(acts)
        self.set_can_focus(acts)
        set_name(self, ", ".join(t for t in (title, value or None, subtitle) if t))
        if menu is not None:                    # a list row has no window of its own to feel a finger with
            holder = Gtk.EventBox(visible_window=False)
            holder.add(box)
            on_long_press(holder, menu)
            self.add(holder)
        else:
            self.add(box)

    def set_lead(self, size):
        """Room for symbols SIZE wide before the words (0: none in this card)."""
        self.lead.set_size_request(size or -1, -1)
        self.lead.set_margin_start(metrics.MARGIN - LINE)
        self.lead.set_margin_end(metrics.MARGIN if size else 0)

    def _two_lines(self, two):
        ctx = self.get_style_context()
        (ctx.add_class if two else ctx.remove_class)("km-two")

    def set_subtitle(self, text):
        self.subtitle.set_text(text or "")
        self.subtitle.set_visible(bool(text))
        self._two_lines(bool(text))

    def set_value(self, text):
        self.value.set_text(text or "")


class _Shared(Gtk.Box):
    """Words and a value side by side: the words get what they need up to
    two thirds, the value the rest. A value too long for that goes under the
    words, so large text and long names need no "…"."""

    def __init__(self, words, value):
        super().__init__(spacing=metrics.GAP)
        self.words, self.value = words, value
        self.pack_start(words, True, True, 0)
        self.pack_end(value, False, False, 0)

    def _under(self, room):
        want, value = self.words.get_preferred_width()[1], self.value.get_preferred_width()[1]
        return self.value.get_visible() and want + value > room and value > room * 0.4

    def do_size_allocate(self, allocation):
        Gtk.Box.do_size_allocate(self, allocation)
        gap = self.get_spacing()
        under = self._under(allocation.width - gap)
        if self.value.get_xalign() != (0.0 if under else 1.0):
            self.value.set_xalign(0.0 if under else 1.0)
        if under:
            high = self.value.get_preferred_height()[1]
            a, b = Gdk.Rectangle(), Gdk.Rectangle()
            a.x, a.y, a.width, a.height = allocation.x, allocation.y, allocation.width, max(1, allocation.height - high)
            b.x, b.y, b.width, b.height = allocation.x, allocation.y + allocation.height - high, allocation.width, high
            self.words.size_allocate(a)
            self.value.size_allocate(b)
            return
        want, value = self.words.get_preferred_width()[1], self.value.get_preferred_width()[1]
        room = allocation.width - gap
        if want + value > room:
            words = max(min(want, int(room * 0.6)), room - value)
        else:
            words = room - value
        a, b = Gdk.Rectangle(), Gdk.Rectangle()
        a.x, a.y, a.width, a.height = allocation.x, allocation.y, max(1, words), allocation.height
        b.x, b.y, b.width, b.height = allocation.x + words + gap, allocation.y, max(1, room - words), allocation.height
        if rtl(self):
            a, b = mirrored(allocation, a), mirrored(allocation, b)
        self.words.size_allocate(a)
        self.value.size_allocate(b)

    def do_get_preferred_height_for_width(self, width):
        # as allocated: the words may have to wrap in what the value leaves
        gap = self.get_spacing()
        if self._under(width - gap):
            a, b = self.words.get_preferred_height_for_width(max(1, width)), self.value.get_preferred_height()
            return a[0] + b[0], a[1] + b[1]
        want, value = self.words.get_preferred_width()[1], self.value.get_preferred_width()[1]
        room = width - gap
        words = max(min(want, int(room * 0.6)), room - value) if want + value > room else room - value
        a = self.words.get_preferred_height_for_width(max(1, words))
        b = self.value.get_preferred_height()
        return max(a[0], b[0]), max(a[1], b[1])

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH


def combo_text(combo):
    """What the drop-down COMBO shows now."""
    item = combo.get_active_iter()
    if item is None:
        return ""
    return _combo_words(combo, item)


def _combo_words(combo, item):
    model = combo.get_model()
    if isinstance(combo, Gtk.ComboBoxText):
        return model.get_value(item, max(0, combo.get_entry_text_column())) or ""
    for column in range(model.get_n_columns()):
        if model.get_column_type(column) == GObject.TYPE_STRING:
            return model.get_value(item, column) or ""
    return ""


def _follow_combo(row, combo):
    row.combo = combo                   # not in the window, but it must live as long as the row

    def sync(*_):
        row.value.set_text(combo_text(combo))
        row.set_sensitive(combo.get_sensitive())
        set_name(row, "%s, %s" % (row.title.get_text(), combo_text(combo)))
    combo.connect("changed", sync)
    combo.connect("notify::sensitive", sync)
    sync()


def open_combo(widget, combo):
    from .sheet import choose
    model = combo.get_model()
    items, item = [], model.get_iter_first()
    while item is not None:
        items.append((model.get_path(item).to_string(), _combo_words(combo, item)))
        item = model.iter_next(item)
    active = combo.get_active_iter()
    title = widget.title.get_text() if isinstance(widget, Row) else (combo.get_accessible().get_name() or "Choose")
    choose(widget, title, items, model.get_path(active).to_string() if active is not None else None,
           lambda path: combo.set_active_iter(model.get_iter(Gtk.TreePath.new_from_string(path))))


class SwitchRow(Row):
    """A row that turns something on and off: ON_CHANGE(active)."""

    def __init__(self, title, subtitle=None, active=False, on_change=None, icon=None, **how):
        self.switch = Switch(active)
        super().__init__(title, subtitle, icon=icon, control=self.switch, **how)
        if on_change:
            self.switch.connect("notify::active", lambda s, _p: on_change(s.get_active()))


class SliderRow(Row):
    """A row with a slider under its words: ON_CHANGE(value)."""

    def __init__(self, title, value=0.0, low=0.0, high=100.0, step=1.0, on_change=None, icon=None, **how):
        self.slider = Slider(value, low, high, step, on_change, title)
        super().__init__(title, icon=icon, control=self.slider, **how)


def _line_over(row, before):
    """The line above ROW. No method: GTK holds a list's function until the list is gone, and a method
    holds its list, so neither would ever go."""
    line = row.get_header()
    if before is None:
        row.set_header(None)
        return
    if line is None:
        line = add_class(Gtk.Box(), "km-line")
        line.show()
        row.set_header(line)
    lead = getattr(row.get_parent(), "lead", 0)
    line.set_margin_start(metrics.MARGIN - LINE + (lead + metrics.MARGIN if lead else 0))


class Card(_DesktopCard):
    """A rounded box of rows: Card(Row(...), Row(...)). The words of all its
    rows start on one line, whether they have a symbol or not, and the lines
    between rows start there too."""

    def __init__(self, *rows):
        super().__init__()
        add_class(self, "km-card")
        self.lead, self.ends = 0, (None, None)
        self.connect("add", self._came)
        self.connect("size-allocate", self._round)
        self.set_header_func(_line_over)
        for row in rows:
            self.add_row(row)

    def insert(self, row, position):
        """GTK says "add" of a row that is added, and nothing of one that is put in between."""
        super().insert(row, position)
        self._came(self, row)

    def _came(self, _card, row):
        size = getattr(row, "lead_size", None)
        if size is None:
            return
        if size > self.lead:
            self.lead = size
            for other in self.get_children():
                if hasattr(other, "set_lead"):
                    other.set_lead(size)
            self.invalidate_headers()
        else:
            row.set_lead(self.lead)

    def _round(self, *_):
        """The first and the last row in sight are round as the card is. (The style sheet's
        :last-child does not find it: the lines between the rows count as children too.)"""
        rows = [r for r in self.get_children() if r.get_visible() and r.get_child_visible()]
        ends = (rows[0], rows[-1]) if rows else (None, None)
        if ends != self.ends:
            for row, name in zip(self.ends, ("km-first", "km-last")):
                if row is not None:
                    row.get_style_context().remove_class(name)
            for row, name in zip(ends, ("km-first", "km-last")):
                if row is not None:
                    row.get_style_context().add_class(name)
            self.ends = ends


class _SectionName(Label):
    """A Label that Column gives more room above than below."""


def Section(text):                      # noqa: N802
    """The words over a card."""
    return _SectionName(text, "km-section", lines=2, use="section")


# -------------------------------------------------------------- buttons --
class BigButton(Gtk.Button):
    """A page's main button: 56 high, as wide as it is let. KIND: "main" (the
    accent, one on a page), "plain" or "danger"."""

    def __init__(self, text, on_click=None, icon=None, kind="main"):
        super().__init__()
        box = Gtk.Box(spacing=metrics.SMALL, halign=Gtk.Align.CENTER)
        if icon:
            box.pack_start(icon_image(icon), False, False, 0)
        self.words = Label(text, xalign=0.5)
        box.pack_start(self.words, False, False, 0)
        self.add(box)
        add_class(self, "km-big", {"main": "suggested-action", "danger": "destructive-action"}.get(kind))
        if on_click:
            self.connect("clicked", lambda *_: on_click())

    def set_text(self, text):
        self.words.set_text(text)


class TextButton(Gtk.Button):
    """Words that do something, in a bar or a snackbar: 48 high."""

    def __init__(self, text, on_click=None, kind=None):
        super().__init__()
        self.add(Label(text, xalign=0.5))
        add_class(self, "km-text", {"main": "km-accent", "danger": "km-danger-words"}.get(kind))
        self.set_valign(Gtk.Align.CENTER)
        if on_click:
            self.connect("clicked", lambda *_: on_click())


class IconButton(Gtk.Button):
    """A symbol that does something. NAME is what it does, for the screen
    reader. The touch area is 48 square; with SIDE "start" or "end" it stands
    at that side of a page or card: 64 wide (56 in a row), and what is drawn of
    the symbol ends exactly 16 from the edge."""

    def __init__(self, icon, name, on_click=None, side=None, size=metrics.ICON):
        super().__init__()
        self.icon, self.size, self.side = facing(icon) if isinstance(icon, str) else icon, size, None
        self.image = icon if isinstance(icon, Gtk.Widget) else kiteui.icon_image(self.icon, size)
        self.image.set_valign(Gtk.Align.CENTER)
        self.image.set_halign(Gtk.Align.CENTER)
        self.add(self.image)
        add_class(self, "km-icon")
        self.set_valign(Gtk.Align.CENTER)
        if not name:
            metrics.misuse("the button %r has no name for the screen reader" % (icon,))
        set_name(self, name)
        self.at_side(side)
        if on_click:
            self.connect("clicked", lambda *_: on_click())

    def at_side(self, side):
        if side == self.side:
            return
        self.side = side
        ctx = self.get_style_context()
        for name in ("km-edge", "km-narrow"):
            ctx.remove_class(name)
        for name in ("start", "end"):
            getattr(self.image, "set_margin_" + name)(0)
        self.image.set_halign(Gtk.Align.CENTER)
        if side is None:
            return
        ctx.add_class("km-edge")
        room = ink(self.icon, self.size) if isinstance(self.icon, str) else (0, 0, 0, 0)
        empty = room[0] if (side == "start") != rtl(self) else room[2]
        self.image.set_halign(Gtk.Align.START if side == "start" else Gtk.Align.END)
        # the round that shows a press is 8 larger than the symbol all round, 4 for a narrow one
        round_ = metrics.SMALL
        if empty > metrics.SMALL:
            round_ = metrics.HAIR
            ctx.add_class("km-narrow")
        getattr(self.image, "set_margin_" + side)(max(0, int(round(metrics.MARGIN - empty - round_))))


class Tile(Gtk.Button):
    """A picture with its name under it: a person, an app to share with. PICTURE
    is a widget (an Avatar of 56) or a coloured icon's name (48)."""

    def __init__(self, picture, name, on_click=None, size=metrics.TILE):
        super().__init__()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=metrics.SMALL)
        image = icon_image(picture, size)
        image.set_halign(Gtk.Align.CENTER)
        box.pack_start(image, False, False, 0)
        box.pack_start(Label(name, xalign=0.5, use="second"), False, False, 0)
        self.add(box)
        add_class(self, "km-tile")
        set_name(self, name)
        if on_click:
            self.connect("clicked", lambda *_: on_click())


class Tiles(Gtk.Grid):
    """Tiles in COLUMNS of one width with equal gaps."""

    def __init__(self, *tiles, columns=4):
        super().__init__(column_homogeneous=True, column_spacing=metrics.GAP, row_spacing=metrics.MARGIN)
        self.columns, self.count = columns, 0
        for tile in tiles:
            self.put(tile)

    def put(self, tile):
        self.attach(tile, self.count % self.columns, self.count // self.columns, 1, 1)
        self.count += 1


class Fab(IconButton):
    """The one round button over a page's lower right corner (add, dial): 56 in
    the accent with glass's thin edge; it takes touches in 64."""

    def __init__(self, icon, name, on_click=None):
        super().__init__(icon, name, on_click)
        self.get_style_context().remove_class("km-icon")
        add_class(self, "km-fab")


# ------------------------------------------------------ switch, slider --
class Switch(Gtk.Switch):
    def __init__(self, active=False, name=None):
        super().__init__(active=active)
        self.set_valign(Gtk.Align.CENTER)
        self.set_halign(Gtk.Align.END)
        if name:
            set_name(self, name)


def tame_slider(scale):
    """A finger moves the slider SCALE by how far it goes, from anywhere on
    it, after 8 px sideways: scrolling a page over a slider changes nothing,
    and the thumb never jumps under the finger. A tap goes to that place."""
    if getattr(scale, "kite_tamed", None) is not None:
        return scale
    drag = Gtk.GestureDrag.new(scale)
    drag.set_touch_only(True)
    drag.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
    state = {"start": None, "origin": 0.0}
    across = scale.get_orientation() == Gtk.Orientation.HORIZONTAL

    def place(value):
        adj = scale.get_adjustment()
        value = min(adj.get_upper() - adj.get_page_size(), max(adj.get_lower(), value))
        digits = scale.get_digits() if scale.get_draw_value() else -1
        scale.set_value(round(value, digits) if digits >= 0 else value)

    def span():
        rect = scale.get_range_rect()
        return max(1, (rect.width if across else rect.height) - 24), (rect.x if across else rect.y) + 12

    def turned():
        return scale.get_inverted() != (across and rtl(scale) and scale.get_flippable())

    def ratio():
        adj = scale.get_adjustment()
        full = adj.get_upper() - adj.get_page_size() - adj.get_lower()
        return -full if turned() else full

    def begin(gesture, _x, _y):
        state["start"] = None
        claim(gesture)
        scale.set_state_flags(Gtk.StateFlags.ACTIVE, False)

    def update(_gesture, dx, dy):
        along = dx if across else dy
        if state["start"] is None:
            if abs(along) < metrics.SLOP:
                return
            state["start"], state["origin"] = scale.get_value(), lead(along)
        place(state["start"] + (along - state["origin"]) / span()[0] * ratio())

    def end(gesture, dx, dy):
        scale.unset_state_flags(Gtk.StateFlags.ACTIVE)
        if state["start"] is None and max(abs(dx), abs(dy)) < metrics.SLOP:
            _ok, x, y = gesture.get_start_point()
            length, first = span()
            adj = scale.get_adjustment()
            part = ((x if across else y) - first) / length
            if turned():
                part = 1.0 - part
            place(adj.get_lower() + part * abs(ratio()))
    drag.connect("drag-begin", begin)
    drag.connect("drag-update", update)
    drag.connect("drag-end", end)
    drag.connect("cancel", lambda *_: scale.unset_state_flags(Gtk.StateFlags.ACTIVE))
    scale.kite_tamed = drag
    scale.kite_takes_drag = scale.get_orientation()
    return scale


class Slider(Gtk.Scale):
    """A slider 48 high over its whole width. ON_CHANGE(value) as it moves."""

    def __init__(self, value=0.0, low=0.0, high=100.0, step=1.0, on_change=None, name=None):
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL,
                         adjustment=Gtk.Adjustment(value=value, lower=low, upper=high, step_increment=step,
                                                   page_increment=step * 10))
        self.set_draw_value(False)
        self.set_hexpand(True)
        add_class(self, "km-slider")
        tame_slider(self)
        if name:
            set_name(self, name)
        if on_change:
            self.connect("value-changed", lambda s: on_change(s.get_value()))


def Meter(part, name=None):             # noqa: N802
    """A thin bar filled to PART (0 to 1): storage, a download."""
    bar = Gtk.ProgressBar(fraction=min(1.0, max(0.0, part)))
    add_class(bar, "km-meter")
    return set_name(bar, name) if name else bar


# --------------------------------------------------------------- choices --
class _Choice:
    """One of several buttons is chosen: shared by tabs, chips, segments."""

    def _setup(self, items, active, on_change):
        self.items = [tuple(i) if isinstance(i, (tuple, list)) else (i, i) for i in items]
        self.on_change = on_change
        self.active = active if active is not None else (self.items[0][0] if self.items else None)
        self.buttons, self.labels = {}, {}
        self._busy = False

    def _button(self, item, *classes, whole=False):
        button = Gtk.ToggleButton()
        label = Label(item[1], xalign=0.5, use="tab")
        if whole:
            label.set_ellipsize(Pango.EllipsizeMode.NONE)
        if len(item) > 2 and item[2]:
            box = Gtk.Box(spacing=metrics.SMALL, halign=Gtk.Align.CENTER)
            box.pack_start(icon_image(item[2], metrics.MINOR), False, False, 0)
            box.pack_start(label, True, True, 0)
            button.add(box)
        else:
            button.add(label)
        add_class(button, *classes)
        set_name(button, item[1])
        button.kite_item = item[0]
        button.connect("toggled", self._toggled)
        self.buttons[item[0]], self.labels[item[0]] = button, label
        return button

    def _toggled(self, button):
        if self._busy:
            return
        changed = button.kite_item != self.active
        self.set_active_id(button.kite_item)
        if changed and self.on_change:
            self.on_change(button.kite_item)
        elif not changed:
            self.chosen_again()

    def chosen_again(self):
        """A tap on what is chosen already."""

    def get_active_id(self):
        return self.active

    def set_active_id(self, item_id):
        if item_id is not None and item_id not in self.buttons:
            metrics.misuse("there is no choice %r" % (item_id,))
            return
        self.active = item_id
        self._busy = True
        for key, button in self.buttons.items():
            button.set_active(key == item_id)
        self._busy = False


class TabPill(Gtk.Box, _Choice):
    """An app's places, up to five, in a pill floating over the page's foot,
    centred on the screen: TabPill([("alarms", "Alarms"), ...], on_change).
    A window puts it in place: window.set_tabs(...).

    The chosen tab is a pill in the pill: 4 from the edge all round with a
    parallel corner, as KiteOS's segmented controls on the laptop, and 12
    beside its words; the gaps between tabs are equal. When the names need more
    than the pill's room, it takes the page's whole width (margins 16), then
    the gaps close, then the words get smaller by the sizes of the type table,
    12 at least. The same rule for large text: the words grow with it to 130 %,
    but only as far as all of them stay whole, because "World ..." in 18 says
    less than "World clock" in 13, and the page's title repeats the chosen one
    large. Only when 12 is still too wide do names shorten, the chosen one
    last. The screen reader has them whole."""

    def __init__(self, items, on_change=None, active=None, on_again=None):
        super().__init__()
        self._setup(items, active, on_change)
        self.on_again = on_again
        add_class(self, "km-tabs")
        self.set_halign(Gtk.Align.CENTER)
        self.set_valign(Gtk.Align.END)
        for item in self.items:
            self.pack_start(self._button(item, "km-tab"), False, False, 0)
        self.set_active_id(self.active)
        glass.behind(self, glass.Glass(metrics.OFTEN // 2))
        self.screen = metrics.SCREEN[0]
        self.fit()
        settings = Gtk.Settings.get_default()
        handler = settings.connect("notify::gtk-xft-dpi", lambda *_: self.fit())
        self.connect("destroy", lambda *_: settings.disconnect(handler))
        self.get_accessible().set_role(_role("PAGE_TAB_LIST"))
        for button in self.buttons.values():
            button.get_accessible().set_role(_role("PAGE_TAB"))
        self.show_all()

    def fit(self, screen=None):
        """Choose the size of the words for a SCREEN so wide."""
        self.screen = screen or self.screen
        biggest = metrics.WORDS["tab"][0] * min(metrics.text_scale(), metrics.CUT_SCALE)
        sizes = [biggest] + [px for px in (18, 16, 14, 13, 12) if px < biggest]
        beside = [metrics.MINOR + metrics.SMALL if len(i) > 2 and i[2] else 0 for i in self.items]

        def measure(px):
            found = []
            for (key, words, *_icon), more in zip(self.items, beside):
                layout = self.labels[key].create_pango_layout(words)
                layout.set_attributes(tab_words(px))
                found.append(layout.get_pixel_size()[0] + 1 + more)
            return found
        px = curves.pill_size(sizes, measure, self.screen - 2 * metrics.MARGIN - 2)
        for label in self.labels.values():
            label.set_attributes(tab_words(px))
            label.kite_px = px                  # what the tests read

    def chosen_again(self):
        if self.on_again:
            self.on_again()

    def _pad(self):
        ctx = self.get_style_context()
        state = ctx.get_state()
        p, b = ctx.get_padding(state), ctx.get_border(state)
        return p.left + b.left, p.right + b.right, p.top + b.top, p.bottom + b.bottom

    def _words(self):
        """What the names need. (A tab's button has them between 12 of room, and
        4 clear all round, which lie over its neighbour's.)"""
        around = 2 * (curves.PILL_BESIDE + curves.PILL_EDGE)
        return [max(metrics.TARGET, k.get_preferred_width()[1]) - around for k in self.get_children()]

    def do_get_preferred_width(self):
        left, right, _t, _b = self._pad()
        words = self._words()
        wish = sum(words) + 2 * curves.PILL_BESIDE * len(words) + curves.PILL_EDGE * (len(words) + 1)
        return len(words) * metrics.TARGET + left + right, wish + left + right

    def do_size_allocate(self, allocation):
        Gtk.Box.do_size_allocate(self, allocation)          # the pill itself
        left, right, top, bottom = self._pad()
        kids = self.get_children()
        first = next((i for i, k in enumerate(kids) if k.kite_item == self.active), None)
        places = curves.pill_places(self._words(), allocation.width - left - right, first)
        for kid, (x, width) in zip(kids, places):
            rect = Gdk.Rectangle()
            rect.x, rect.y = int(allocation.x + left + x - curves.PILL_EDGE), allocation.y + top
            rect.width, rect.height = max(1, int(width) + 2 * curves.PILL_EDGE), max(1, allocation.height - top - bottom)
            kid.size_allocate(mirrored(allocation, rect) if rtl(self) else rect)


def _role(name):
    gi.require_version("Atk", "1.0")
    from gi.repository import Atk
    return getattr(Atk.Role, name)


class Segmented(Gtk.Box, _Choice):
    """Two to four choices side by side in one track, 48 high."""

    def __init__(self, items, on_change=None, active=None, name=None):
        super().__init__(homogeneous=True)
        self._setup(items, active, on_change)
        add_class(self, "km-segments")
        for item in self.items:
            button = self._button(item, "km-segment")
            button.get_accessible().set_role(_role("RADIO_BUTTON"))     # one of them, not on or off for itself
            self.pack_start(button, True, True, 0)
        self.set_active_id(self.active)
        if name:
            set_name(self, name)
        self.show_all()


class Chips(Gtk.ScrolledWindow, _Choice):
    """A line of filters that goes on sideways, from edge to edge: one is chosen."""
    kite_bleeds = True

    def __init__(self, items, on_change=None, active=None, name=None):
        super().__init__(hscrollbar_policy=Gtk.PolicyType.EXTERNAL, vscrollbar_policy=Gtk.PolicyType.NEVER)
        from .scroll import Kinetic
        if getattr(self, "kite_kinetic", None) is None:
            Kinetic(self)
        self._setup(items, active, on_change)
        add_class(self, "km-chips")
        line = Gtk.Box(spacing=metrics.SMALL)
        line.set_margin_start(metrics.MARGIN)       # the first begins at the margin, the row runs out at the side
        line.set_margin_end(metrics.MARGIN)
        for item in self.items:
            button = self._button(item, "km-chip", whole=True)
            button.get_accessible().set_role(_role("RADIO_BUTTON"))
            line.pack_start(button, False, False, 0)
        self.add(line)
        self.set_active_id(self.active)
        if name:
            set_name(self, name)
        self.show_all()


# ---------------------------------------------------------------- fields --
class SearchField(Gtk.SearchEntry):
    """A page's search: 48 high. ON_CHANGE(text) a moment after typing."""

    def __init__(self, placeholder="Search", on_change=None):
        super().__init__(placeholder_text=placeholder)
        add_class(self, "km-search")
        set_name(self, placeholder)
        self.set_input_hints(Gtk.InputHints.NO_SPELLCHECK)
        enter_does(self, "Search")
        if on_change:
            self.connect("search-changed", lambda e: on_change(e.get_text()))


class Field(Gtk.Box):
    """One line of text with its name over it, and what is wrong with it
    under it. PURPOSE is the keyboard's: "name", "number", "digits", "phone",
    "email", "url", "password", "pin"; None is ordinary text, which begins with
    a capital. ENTER is what the keyboard's Enter says: "Next" goes to the next
    field by itself, "Done" is the word when ON_DONE is given."""

    def __init__(self, name, text="", placeholder=None, purpose=None, on_change=None, on_done=None,
                 enter=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=metrics.SMALL)
        self.entry = Gtk.Entry(text=text)
        add_class(self.entry, "km-field")
        if placeholder:
            self.entry.set_placeholder_text(placeholder)
        if purpose:
            self.entry.set_input_purpose(getattr(Gtk.InputPurpose, purpose.upper()))
            if purpose in ("password", "pin"):
                self.entry.set_visibility(False)
                self._eye()
        else:
            self.entry.set_input_hints(Gtk.InputHints.UPPERCASE_SENTENCES)
        self.name_label = Label(name, "km-field-name", lines=2, use="section")
        self.name_label.set_mnemonic_widget(self.entry)
        set_name(self.entry, name)
        self.problem = Label("", "km-problem", lines=3, use="second")
        self.problem.set_no_show_all(True)
        for part in (self.name_label, self.entry, self.problem):
            self.pack_start(part, False, False, 0)
        if on_change:
            self.entry.connect("changed", lambda e: on_change(e.get_text()))
        if on_done:
            self.entry.connect("activate", lambda e: on_done(e.get_text()))
        elif enter is None:
            enter = "Next"
        if enter == "Next":
            self.entry.connect("activate", lambda e: e.get_toplevel().child_focus(Gtk.DirectionType.TAB_FORWARD))
        enter_does(self.entry, enter or "Done")

    def _eye(self):
        end = Gtk.EntryIconPosition.SECONDARY

        def show():
            seen = self.entry.get_visibility()
            self.entry.set_icon_from_icon_name(end, "view-conceal-symbolic" if seen else "view-reveal-symbolic")
            self.entry.set_icon_tooltip_text(end, "Hide the password" if seen else "Show the password")

        def pressed(entry, _pos, _event):
            entry.set_visibility(not entry.get_visibility())
            show()
        self.entry.connect("icon-press", pressed)
        show()

    def get_text(self):
        return self.entry.get_text()

    def set_problem(self, text):
        """Say what is wrong ("" when nothing is)."""
        self.problem.set_text(text or "")
        self.problem.set_visible(bool(text))
        ctx = self.entry.get_style_context()
        (ctx.add_class if text else ctx.remove_class)("error")


# ------------------------------------------------------------- pictures --
AVATAR_COLOURS = (("#E36FA9", "#8C49CE"), ("#27B9A4", "#13759F"), ("#F79D43", "#DC5733"), ("#3F97E6", "#2C5CD0"),
                  ("#45BF74", "#128577"), ("#8e9bb0", "#5c6880"))


class Avatar(Gtk.DrawingArea):
    """A person's first letter on a round of colour (always the same for the
    same name), SIZE px across."""

    def __init__(self, name, size=metrics.PICTURE):
        super().__init__()
        self.set_has_window(False)              # or the row it is in would not feel a finger on it: no long press, no swipe
        self.words, self.size = (name or "?").strip() or "?", size
        self.set_size_request(size, size)
        self.set_valign(Gtk.Align.CENTER)
        self.set_halign(Gtk.Align.CENTER)
        self.connect("draw", self._draw)

    def _draw(self, _widget, cr):
        import cairo
        size = self.size
        known = self.words[0].isalpha()
        pair = AVATAR_COLOURS[sum(map(ord, self.words)) % 5 if known else 5]
        ends = [kiteui_colour(c) for c in pair]
        fill = cairo.LinearGradient(0, 0, size, size)
        fill.add_color_stop_rgb(0, *ends[0])
        fill.add_color_stop_rgb(1, *ends[1])
        cr.arc(size / 2, size / 2, size / 2, 0, 6.2832)
        cr.set_source(fill)
        cr.fill()
        layout = self.create_pango_layout(self.words[0].upper() if known else "?")
        font = self.get_style_context().get_font(self.get_state_flags()).copy()
        font.set_weight(Pango.Weight.SEMIBOLD)
        font.set_absolute_size(size * 0.42 * Pango.SCALE)
        layout.set_font_description(font)
        width, height = layout.get_pixel_size()
        cr.set_source_rgb(1, 1, 1)
        cr.move_to((size - width) / 2, (size - height) / 2)
        PangoCairo.show_layout(cr, layout)
        return False


def kiteui_colour(text):
    return tuple(int(text[i:i + 2], 16) / 255.0 for i in (1, 3, 5))


# ------------------------------------------------------------- snackbar --
SHADOW = 24                     # as far as the style sheets' shadows reach, and more


def takes_its_shadow(widget):
    """For what floats over a page and goes again: GTK repaints the place of a child of an overlay when it goes, and not what
    its shadow has painted around it. The shadow stayed on the page, around nothing, until something else was drawn there."""
    place = []

    def stands(*_):
        # (an overlay gives each of its children a window of its own, and that is gone already when the child is unmapped)
        parent, size = widget.get_parent(), widget.get_allocation()
        at = widget.translate_coordinates(parent, 0, 0) if parent is not None and widget.get_realized() else None
        if at:
            of = parent.get_allocation() if not parent.get_has_window() else Gdk.Rectangle()
            place[:] = (of.x + at[0] - SHADOW, of.y + at[1] - SHADOW, size.width + 2 * SHADOW, size.height + 2 * SHADOW)

    def gone(_widget):
        if place and widget.get_parent() is not None:
            widget.get_parent().queue_draw_area(*place)
    widget.connect_after("size-allocate", stands)
    widget.connect_after("map", stands)
    widget.connect("unmap", gone)
    return widget


class Snackbar(Gtk.EventBox):
    """A short word over the foot of a page, with Undo (or one other action)
    in it; gone after a while. A window shows it: window.snack(...)."""

    def __init__(self, text, action=None, on_action=None, on_gone=None):
        super().__init__()
        self.on_gone = on_gone
        self.set_valign(Gtk.Align.END)
        self.set_halign(Gtk.Align.FILL)
        self.set_visible_window(False)
        box = Gtk.Box()
        add_class(box, "km-snack")
        glass.behind(box, glass.Glass(metrics.ROUND, light=0.86, dark=0.80, colour="km_snack", edge=False))
        box.pack_start(Label(text, "km-snack-words", lines=3), True, True, 0)
        if action:
            box.pack_end(TextButton(action, lambda: (on_action and on_action(), self.gone(False))), False, False, 0)
        self.add(box)
        self.get_accessible().set_role(_role("ALERT"))
        set_name(self, text)
        # long enough to read and reach: 4 s, 7 s with something to press
        self.timer = GLib.timeout_add(7000 if action else 4000, self._time)
        takes_its_shadow(self)
        self.show_all()

    def _time(self):
        self.timer = 0
        self.gone()
        return False

    def gone(self, finished=True):
        """Take it away; ON_GONE(FINISHED) runs once: True when the time ran
        out (what could be undone is final), False when Undo was pressed."""
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        callback, self.on_gone = self.on_gone, None
        self.destroy()
        if callback:
            callback(finished)
