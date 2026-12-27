"""Wheels of numbers under a finger: a time of day, a duration (Clock, Calendar).

    hour, minute = Wheel("Hour", 24, 7), Wheel("Minute", 60, 30)
    page.add(wheels(hour, ":", minute))         hour.value(), minute.value()
"""
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, Gtk, Pango, PangoCairo  # noqa: E402

from . import curves, metrics  # noqa: E402
from .haptics import haptic  # noqa: E402
from .touch import claim, when  # noqa: E402
from .widgets import Label, _role, add_class, set_name  # noqa: E402


class Wheel(Gtk.DrawingArea):
    """Numbers under a finger: the chosen one in the middle, those beside it fading.
    It follows the finger, glides on and stops on a number. Arrow keys and the
    screen reader have it as a number field."""
    HIGH = 56

    def __init__(self, name, count, value=0, form="%02d", changed=None, start=0, part=1.0):
        """FORM: a format, or a function of the number. PART: how large its words are."""
        super().__init__()
        self.name, self.count, self.changed, self.start, self.part = name, count, changed, start, part
        self.form = form if callable(form) else lambda value: form % value
        self.at = float(value - start)                  # may lie between two while it moves
        self.set_size_request(88, 3 * self.HIGH)
        self.set_can_focus(True)
        self.stop = self.origin = None
        self.speed = curves.Speed()
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK | Gdk.EventMask.BUTTON_MOTION_MASK |
                        Gdk.EventMask.TOUCH_MASK | Gdk.EventMask.SMOOTH_SCROLL_MASK)
        drag = self.drag = Gtk.GestureDrag.new(self)
        drag.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        drag.connect("drag-begin", self.begin)
        drag.connect("drag-update", self.move)
        drag.connect("drag-end", self.end)
        self.kite_takes_drag = Gtk.Orientation.VERTICAL
        self.connect("draw", self.paint)
        self.connect("key-press-event", self.key)
        self.connect("scroll-event", self.scroll)
        self.get_accessible().set_role(_role("SPIN_BUTTON"))    # the arrow keys change it
        self.said()

    def value(self):
        return int(round(self.at)) % self.count + self.start

    def said(self):
        set_name(self, "%s, %s" % (self.name, self.form(self.value())))

    def begin(self, gesture, _x, _y):
        claim(gesture)
        self.grab_focus()
        if self.stop:
            self.stop()
        self.origin, self.speed = self.at, curves.Speed()
        self.speed.add(when(gesture), 0.0)

    def move(self, gesture, _dx, dy):
        self.speed.add(when(gesture), dy)
        self.go(self.origin - dy / self.HIGH)

    def go(self, at):
        before = self.value()
        self.at = at
        if self.value() != before:
            haptic("tick")
            self.said()
        self.queue_draw()

    def end(self, gesture, _dx, dy):
        if abs(dy) < metrics.SLOP:                      # a tap above or below: one step there
            y = gesture.get_start_point()[2] + dy
            target = round(self.at) + (-1 if y < self.HIGH else 1 if y > 2 * self.HIGH else 0)
        else:
            speed = self.speed.value(when(gesture))
            target = round(self.at - speed * 0.25 / self.HIGH)
        self.settle(target)

    def settle(self, target):
        start = self.at

        def done():
            self.at = float(target % self.count)
            self.queue_draw()
            if self.changed:
                self.changed()
        self.stop = metrics.animate(self, min(500, 150 + 40 * abs(target - start)), lambda t: self.go(start + (target - start) * t), done)

    def key(self, _w, event):
        step = {Gdk.KEY_Up: -1, Gdk.KEY_Down: 1, Gdk.KEY_Page_Up: -10, Gdk.KEY_Page_Down: 10}.get(event.keyval)
        if step is None:
            return False
        self.settle(round(self.at) + step)
        return True

    def scroll(self, _w, event):
        ok, _dx, dy = event.get_scroll_deltas()
        if ok and dy:
            self.settle(round(self.at) + (1 if dy > 0 else -1))
        return True

    def paint(self, _w, cr):
        context = self.get_style_context()
        ink = context.get_color(context.get_state())
        width, middle = self.get_allocated_width(), self.get_allocated_height() / 2
        font = context.get_font(context.get_state()).copy()
        for step in range(-2, 3):
            index = int(round(self.at)) + step
            away = index - self.at
            part = max(0.0, 1.0 - abs(away) * 0.62)
            if part <= 0:
                continue
            layout = self.create_pango_layout(self.form(index % self.count + self.start))
            font.set_absolute_size((28 + 28 * max(0.0, 1 - abs(away))) * self.part * Pango.SCALE)
            font.set_weight(Pango.Weight.NORMAL)
            layout.set_font_description(font)
            w, h = layout.get_pixel_size()
            cr.set_source_rgba(ink.red, ink.green, ink.blue, ink.alpha * part)
            cr.move_to((width - w) / 2, middle + away * self.HIGH - h / 2)
            PangoCairo.show_layout(cr, layout)
        if self.has_focus() and self.get_toplevel().get_focus_visible():
            cr.set_source_rgba(ink.red, ink.green, ink.blue, 0.6)
            cr.set_line_width(2)
            cr.rectangle(4, middle - self.HIGH / 2, width - 8, self.HIGH)
            cr.stroke()
        return False

def wheels(*parts):
    """Wheels side by side with ":" or their unit between, the group in the middle, the
    chosen line on one soft band."""
    over = Gtk.Overlay()
    band = add_class(Gtk.Box(), "km-band")
    band.set_size_request(-1, Wheel.HIGH)
    band.set_valign(Gtk.Align.CENTER)
    over.add(band)
    line = Gtk.Box()
    line.set_halign(Gtk.Align.CENTER)
    for part in parts:
        line.pack_start(part if isinstance(part, Gtk.Widget) else Label(part, use="head"), False, False, 0)
    over.add_overlay(line)
    over.set_size_request(-1, 3 * Wheel.HIGH)
    return over
