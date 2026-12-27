"""What the panel's pop-ups share (calendar, quick settings).

A pop-up is a card that opens above the bar by the button that opened it. It
closes on Escape, on a click anywhere outside it and when another pop-up
opens. Opening and closing is a fade with a small slide (120 ms).

How: one layer-shell surface (namespace `kite-popup`) covers the monitor
above the bar and is see-through; the card sits in it. A click on the
see-through part is the "click outside". Other monitors get a see-through
surface of their own for the time the pop-up is open. Clicks on the bar are
the panel's to report (`pressed_on_bar`), because the bar is not covered.

    class Calendar(popup.Popup):
        def build(self):   return a widget          (once, on first opening)
        def shown(self):   start listening, refresh
        def hidden(self):  stop listening

    popup.close_all()          close whatever is open
    popup.current()            the open pop-up or None
    popup.opened_hooks         callables run when one of these opens (so that
                               other parts, Start for one, can close theirs)
    popup.closed_hooks         callables run when one of these closes

With Reduce motion (kiteshell/motion.py) the card only fades. With taskbar
auto-hide (kiteshell/autohide.py) the card keeps the bar's height free below
it, as the bar is then shown over the screen's bottom edge.

Opened from the tablet layout's status bar by a mouse click (owner,
2026-12-13: "click will simply bring popup like in the taskbar before"; a
touch or a pull opens the shade) a card slides down from behind the bar,
its whole height, under the group that opened it (owner: "make the
animation from top, like the animation for calendar"), in a surface of its
own between the status bar and the taskbar (`from_top`, the drop surface).

A pop-up with `slide_from = "right"` (the calendar and notifications, as
Windows 11's notification centre) slides in from the screen's right edge
instead, flush right, and goes back the same way; `fill_height = True` makes
its card as tall as the room above the bar. Its card then lies in a
Gtk.Overlay and is placed by hand (`place_card`), so it can sit partly off
the screen while it slides without the window growing. It can also follow a
finger (kite-edge's swipe from the right edge, kiteshell/gestures.py):

    popup.drag_begin(distance)   open it, DISTANCE px of it showing
    popup.drag_to(distance)      the finger moved
    popup.drag_end(distance, speed)   the finger lifted (speed px/ms,
                                 inwards positive): it opens the rest of the
                                 way when it is a third out or was flicked,
                                 else it goes back and closes

Shade mode (the tablet layout, kiteshell/tabletlayout.py; owner 2026-12-13,
as on an Android tablet): while that layout is in force the same pop-ups open
as shades instead. Their card moves into a surface of its own (namespace
`kite-shade`) that covers the whole screen under the status bar, the taskbar
too, over a backdrop of Mica (kiteshell/mica.py: the screen's wallpaper,
frosted; owner, 2026-12-13: "utilize mika for top bar and shade") that fades
in, slightly darkened, as the card comes down from the top; the cards' glass
lies over it. No live blur: the picture is made once and kept. It follows a finger pulled down from the status
bar (drag_begin(..., edge="top")) and opens the rest of the way when it is a
third down or was flicked, as from the right edge; a swipe up on it, a tap on
the backdrop, Escape or Back close it. Where the card lies is the pop-up's
own (shade_geometry): Quick settings at the top right, the notifications and
calendar across the screen (kiteshell/clock.py). `arrange(shade, portrait)`
lets a pop-up lay its card out for the mode and the screen's shape before it
opens. Over a full-screen app the shade is on the OVERLAY layer.

Costs nothing while closed: the surfaces are unmapped and nothing listens.
The animation runs on the frame clock for 120 ms and stops; a drag redraws
only when the finger moves.
"""
import cairo
import gi
gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
from gi.repository import Gdk, GLib, Gtk, GtkLayerShell  # noqa: E402

from . import autohide  # noqa: E402

NAMESPACE = "kite-popup"
SHADE_NAMESPACE = "kite-shade"
BACKDROP_LEAD = 1.6     # the shade's backdrop is all there by 1 / this of the slide (redrawn only until then)
PORTRAIT_SHARE = 0.9    # a shade's content in portrait: this share of the screen's width (owner: "more wider")
SHADE_DIM = 0.16        # the darkening over the backdrop's Mica with the shade all the way down
GAP = 8                 # between the card and the bar, and the screen's edges
SLIDE = 8               # how far the card travels while it fades in
OPEN_MS = 120
CLOSE_MS = 90
SHADE_OPEN_MS = 260     # a shade's whole way down, slowing as it lands (Android's shade)
SHADE_CLOSE_MS = 220    # ... and back up, speeding up as it leaves; less when it is part way
DROP_OPEN_MS = 220      # a card from the status bar sliding down its whole height
DROP_CLOSE_MS = 160     # ... and back up behind the bar
DRAG_OPEN = 1.0 / 3     # a dragged card opens when this much of it is out ...
FLICK = 0.3             # ... or the finger was this fast inwards (px/ms)
DRAG_SLOP = 12          # px a finger moves before a swipe up on a shade lifts it

_current = None
_closed_by_press = None
opened_hooks = []
closed_hooks = []


def current():
    return _current


def fit_open_card():
    """The on-screen keyboard came or went under an open card."""
    if _current is not None:
        _current.fit_room()


autohide.taken_changed.append(fit_open_card)


def close_all():
    if _current is not None:
        _current.close()


def on_keyboard_button(gesture):
    """The press is on the bar's keyboard button: a card or Start stays open,
    the on-screen keyboard is wanted for its search box or password."""
    event = gesture.get_last_event(gesture.get_current_sequence())
    target = Gtk.get_event_widget(event) if event is not None else None
    while target is not None:
        context = target.get_style_context()
        if context.has_class("hide-keyboard") or context.has_class("key-float"):
            return True
        target = target.get_parent()
    return False


def pressed_on_bar():
    """The panel calls this for every press on the bar: an open pop-up
    closes. The button that opened it then sees `toggle` and must not open
    it again; `press_done` forgets that once the click is over."""
    global _closed_by_press
    if _current is not None:
        _closed_by_press = _current
        _current.close()


def press_done():
    global _closed_by_press
    _closed_by_press = None


def place(centre, card_width, monitor_width, gap=GAP):
    """Left edge of a card of CARD_WIDTH centred on CENTRE (or flush right
    when CENTRE is None), kept GAP away from the monitor's edges."""
    if centre is None:
        x = monitor_width - card_width - gap
    else:
        x = int(round(centre - card_width / 2.0))
    x = min(x, monitor_width - card_width - gap)
    return max(gap, x)


def slide_x(monitor_width, card_width, level, slide=True, gap=GAP):
    """Left edge of a card that slides in from the right: flush right (GAP
    from the edge) when LEVEL is 1, just off the screen at 0."""
    x = monitor_width - card_width - gap
    if slide:
        x += int(round((1.0 - min(1.0, max(0.0, level))) * (card_width + gap)))
    return x


def drag_level(distance, card_width, gap=GAP):
    """How far (0..1) a card dragged in by DISTANCE px is out."""
    return min(1.0, max(0.0, float(distance) / max(1.0, card_width + gap)))


def drag_opens(level, speed):
    """A dragged card that the finger let go opens the rest of the way (True)
    or goes back: a quick flick decides by its direction, else how far."""
    if speed >= FLICK:
        return True
    if speed <= -FLICK:
        return False
    return level >= DRAG_OPEN


def shade_y(card_height, level, slide=True, gap=GAP):
    """Top of a shade's card: GAP under the status bar when LEVEL is 1, just
    above the screen at 0 (it comes down from the top)."""
    y = gap
    if slide:
        y -= int(round((1.0 - min(1.0, max(0.0, level))) * (card_height + gap)))
    return y


def drop_y(card_height, level, slide=True, gap=GAP):
    """Top of a card sliding down from the status bar: GAP under it at
    LEVEL 1, its whole height above (behind the bar) at 0."""
    return shade_y(card_height, level, slide, gap)


def shade_box(width, height, card_width, card_height, gap=GAP):
    """(x, width, height) of a shade card: at its own width at the top right
    in landscape; in the middle in portrait, PORTRAIT_SHARE of the screen's
    width (or its own when wider); never taller than the room."""
    if width > height:
        w = max(1, min(card_width, width - 2 * gap))
        x = width - w - gap
    else:
        w = max(1, min(max(card_width, portrait_width(width)), width - 2 * gap))
        x = max(gap, (width - w) // 2)
    return x, w, max(1, min(card_height, height - 2 * gap))


def backdrop_level(level, lead=BACKDROP_LEAD):
    """How far a shade's backdrop has faded in when its card is LEVEL (0..1)
    down: ahead of the card, all there before it lands, so the last part of
    the slide only moves the card."""
    return min(1.0, max(0.0, float(level) * lead))


def portrait_width(width, share=PORTRAIT_SHARE):
    """How wide a shade's content is in portrait on a screen WIDTH px wide."""
    return int(round(width * share))


def shade_active():
    """Do the pop-ups open as full-screen shades (the tablet layout)?"""
    try:
        from . import tabletlayout
        return tabletlayout.active()
    except Exception:
        return False


def ease_in(t):
    """Speeding up: a shade going away (Android's accelerate for exits)."""
    t = min(1.0, max(0.0, t))
    return t * t


def shade_ms(full, distance):
    """A shade's slide over DISTANCE (0..1) of its way: its share of FULL ms,
    never under a third (a short way still reads as a movement)."""
    return int(round(full * max(1.0 / 3, min(1.0, abs(distance)))))


def ease_out(t):
    t = min(1.0, max(0.0, t))
    return 1.0 - (1.0 - t) * (1.0 - t)


def layer_window(monitor=None, keyboard=False, namespace=NAMESPACE):
    """A see-through layer surface over a whole monitor (above the bar)."""
    win = Gtk.Window()
    win.set_decorated(False)
    win.get_style_context().add_class("kite-popup-window")
    visual = win.get_screen().get_rgba_visual()
    if visual is not None:
        win.set_visual(visual)
    GtkLayerShell.init_for_window(win)
    GtkLayerShell.set_namespace(win, namespace)
    GtkLayerShell.set_layer(win, GtkLayerShell.Layer.TOP)
    for edge in (GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT,
                 GtkLayerShell.Edge.TOP, GtkLayerShell.Edge.BOTTOM):
        GtkLayerShell.set_anchor(win, edge, True)
    GtkLayerShell.set_exclusive_zone(win, 0)
    if monitor is not None:
        GtkLayerShell.set_monitor(win, monitor)
    mode = GtkLayerShell.KeyboardMode.EXCLUSIVE if keyboard else GtkLayerShell.KeyboardMode.NONE
    GtkLayerShell.set_keyboard_mode(win, mode)
    win.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
    # every redraw starts from clear: GTK keeps the last picture of a
    # see-through window, so a card sliding over it would leave a trail
    win.set_app_paintable(True)
    win.connect("draw", _clear)
    return win


def _clear(_widget, cr):
    import cairo
    cr.save()
    cr.set_operator(cairo.OPERATOR_CLEAR)
    cr.paint()
    cr.restore()
    return False


def toasts(show):
    """Notification pop-ups (kiteshell.notify's cards) stay in front while
    one of these cards is open (owner, 2026-12-08); their time stops, so
    they are still there to read when it closes."""
    try:
        from . import notify
        server = notify.server()
    except Exception:
        return
    if server is None:
        return
    try:
        server.suppress(not show)
    except Exception as e:
        print("kiteshell.popup: notification pop-ups: %s" % e)


def toasts_aside(room):
    """The cards stand ROOM px from the right edge: beside a card that is open there, an alarm's lay over its sliders."""
    try:
        from . import notify
        server = notify.server()
        if server is not None:
            server.step_aside(room)
    except Exception as e:
        print("kiteshell.popup: notification pop-ups: %s" % e)


def shade_toasts(open_):
    """A shade or a card under the status bar opened (OPEN_) or closed: the notification cards step away
    while it is open (kiteshell.notify, shade())."""
    try:
        from . import notify
        server = notify.server()
        if server is not None:
            server.shade(open_)
    except Exception as e:
        print("kiteshell.popup: notification pop-ups: %s" % e)


def set_tip(button, text):
    """A bar button's tooltip, kept aside while its card is open."""
    from .tips import wrap
    text = wrap(text)
    if text:
        button.get_accessible().set_name(text)
    if button.get_style_context().has_class("open"):
        button.kite_tip = text
    else:
        button.set_tooltip_text(text)


class Popup:
    name = "popup"
    slide_from = None       # "right": slides in from the screen's right edge
    fill_height = False     # the card is as tall as the room above the bar
    centred = False         # opened without a button: in the middle above the bar, not flush right

    def mark_anchor(self, anchor):
        """The button that opened the card shows its hover pill while the
        card is open."""
        old = getattr(self, "anchor", None)
        if old is not None and old is not anchor:
            old.get_style_context().remove_class("open")
            set_tip(old, getattr(old, "kite_tip", None))
        self.anchor = anchor
        if anchor is not None and old is not anchor:
            # No tooltip over its own open card (A1-14): kept aside, back
            # when the card closes.
            anchor.kite_tip = anchor.get_tooltip_text()
            if anchor.kite_tip:
                anchor.get_accessible().set_name(anchor.kite_tip)      # the button's only words
            anchor.get_style_context().add_class("open")
            anchor.set_tooltip_text(None)
            anchor.trigger_tooltip_query()

    def __init__(self, app):
        self.app = app
        self.window = None
        self.card = None
        self.catchers = []
        self.is_open = False
        self.tick = 0
        self.anim = None            # (start time, duration, from, to)
        self.level = 0.0            # 0 hidden .. 1 shown
        self.room = 600             # height a card may fill, set on opening
        self.slide = SLIDE          # px it travels (0 with Reduce motion), set on opening
        self.below = 0              # px kept free under it (the bar's, with auto-hide)
        self.overlay = None         # slide_from: the Gtk.Overlay the card lies in
        self.card_rect = (0, 0, 0, 0)   # slide_from: where place_card put it (window px)
        self.dragging = False       # a finger is sliding it (drag_*)
        self.shade = False          # this opening is a shade (the tablet layout)
        self.shade_win = None       # the shade's surface, its overlay and backdrop (made when first needed)
        self.shade_overlay = None
        self.shade_back = None
        self.shade_size = (0, 0)    # the shade surface's size when last laid out
        self.card_home = None       # where the card lives when it is not in the shade
        self.lift = None            # a swipe up on an open shade: (level when it began)
        self.dropping = False       # this opening slides down from the status bar (from_top)
        self.drop_win = None        # its surface and overlay (made when first needed)
        self.drop_overlay = None

    # ---- for the pop-up itself ----
    def build(self):
        raise NotImplementedError

    def shown(self):
        pass

    def hidden(self):
        pass

    def arrange(self, shade, portrait):
        """Lay the card out for SHADE mode (or not) on a PORTRAIT (or
        landscape) screen, before it opens. Nothing to do by default."""

    def shade_geometry(self, width, height):
        """(x, width, height) of the card in a shade WIDTH x HEIGHT px:
        at the top right, as tall as it wants (shade_box)."""
        w = max(self.card.get_preferred_width()[1], 1)
        _x, w2, _h = shade_box(width, height, w, 1)
        h = self.card.get_preferred_height_for_width(w2)[1]
        return shade_box(width, height, w, h)

    def shade_solid(self):
        """The parts of the card a tap on does not close the shade."""
        return [self.card]

    # ---- the surface in use ----
    def surface(self):
        if self.dropping:
            return self.drop_win
        return self.shade_win if self.shade else self.window

    # ---- opening and closing ----
    def toggle(self, anchor=None):
        if self.is_open:
            self.close()
        elif _closed_by_press is self:
            pass                     # this very click closed it
        else:
            self.open(anchor)

    def open(self, anchor=None, dragging=False, shade=None):
        """Open by ANCHOR (a bar button, or None). SHADE: True or False to
        open as a full-screen shade or a card whatever the layout; None:
        a shade in the tablet layout."""
        global _current
        if self.is_open:
            return
        if _current is not None and _current is not self:
            _current.close(animate=False)
        display = Gdk.Display.get_default()
        monitor = None
        centre = None
        if anchor is not None and anchor.get_window() is not None:
            monitor = display.get_monitor_at_window(anchor.get_window())
            top = anchor.get_toplevel()
            spot = anchor.translate_coordinates(top, 0, 0)
            if spot is not None:
                centre = spot[0] + anchor.get_allocated_width() / 2.0
        if monitor is None:
            from . import screens
            monitor = screens.main_monitor()
        if self.window is None:
            self.make_window()
        want_shade = shade_active() if shade is None else shade
        # under the status bar when its click opened it (the card slides down)
        self.from_top = bool(not want_shade and anchor is not None and
                             getattr(anchor.get_toplevel(), "kite_statusbar", False))
        self.drop_part = getattr(anchor, "kite_part", None) if self.from_top else None   # one part of the card
        self.centre = centre
        self.use_drop(False)
        self.use_shade(want_shade)
        # the part of a shade the status bar asked for (one opening only)
        self.shade_part = getattr(self, "next_part", None) if self.shade else None
        self.next_part = None
        for hook in list(opened_hooks):
            try:
                hook(self)
            except Exception as e:
                print("kiteshell.popup: %s" % e)
        if self.shade:
            self.open_shade(display, monitor, dragging)
            return
        if self.from_top:
            self.use_drop(True)
            self.open_drop(display, monitor, anchor)
            return
        if monitor is not None:
            GtkLayerShell.set_monitor(self.window, monitor)
            area = monitor.get_geometry()
            width, self.screen_height = area.width, area.height
        else:
            width, self.screen_height = self.window.get_screen().get_width(), self.window.get_screen().get_height()
        from . import motion
        self.slide = motion.slide(SLIDE)
        self.below = autohide.room()
        self.measure_room()
        try:
            self.arrange(False, False)
        except Exception as e:
            print("kiteshell.%s: %s" % (self.name, e))
        self.card.show_all()
        self.is_open = True
        _current = self
        self.mark_anchor(anchor)
        toasts(False)
        for soon in (60, 300):                    # (and when it has slid in)
            GLib.timeout_add(soon, self.move_toasts)
        try:
            self.shown()
        except Exception as e:
            print("kiteshell.%s: %s" % (self.name, e))
        if self.overlay is None:
            # The preferred width counts the margins: measure without the old one.
            self.card.set_margin_start(0)
            card_width = max(self.card.get_preferred_width()[1], 1)
            if centre is None and self.centred:
                centre = width / 2.0
            self.card.set_margin_start(place(centre, card_width, width))
        self.level = 0.0
        self.apply_level()
        self.window.show()
        self.window.present()
        self.cover_other_monitors(display, monitor)
        if not dragging:
            self.animate(1.0, OPEN_MS)

    def close(self, animate=True):
        global _current
        if not self.is_open:
            return
        self.is_open = False
        self.dragging = False
        if _current is self:
            _current = None
        for win in self.catchers:
            win.destroy()
        self.catchers = []
        self.mark_anchor(None)
        if _current is None:
            toasts(True)
            toasts_aside(0)
            if self.shade or self.dropping:
                shade_toasts(False)
                autohide.hold("field", False)
        try:
            self.hidden()
        except Exception as e:
            print("kiteshell.%s: %s" % (self.name, e))
        for hook in list(closed_hooks):
            try:
                hook(self)
            except Exception as e:
                print("kiteshell.popup: %s" % e)
        self.lift = None
        surface = self.surface()
        if animate and surface is not None and surface.get_mapped():
            if self.shade:
                self.animate(0.0, shade_ms(SHADE_CLOSE_MS, self.level), ease_in)
            elif self.dropping:
                self.animate(0.0, DROP_CLOSE_MS, ease_in)
            else:
                self.animate(0.0, CLOSE_MS)
        else:
            self.stop_animation()
            self.level = 0.0
            if surface is not None:
                surface.hide()
            self.shade_gone()

    # ---- the surfaces ----
    def make_window(self):
        self.window = layer_window(keyboard=True)
        self.window.connect("key-press-event", self.on_key)
        self.window.connect("button-press-event", self.on_press)
        self.window.connect("delete-event", lambda *_a: True)
        self.card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.card.get_style_context().add_class("kite-popup-card")
        self.card.get_style_context().add_class("kite-" + self.name)
        content = self.build()
        if content is not None:
            self.card.pack_start(content, True, True, 0)
        if self.slide_from == "right":
            # Placed by hand (place_card): it may lie partly off the screen.
            self.overlay = Gtk.Overlay()
            self.overlay.add(Gtk.Box())
            self.overlay.add_overlay(self.card)
            self.overlay.connect("get-child-position", self.place_card)
            self.overlay.show_all()
            self.window.add(self.overlay)
            return
        holder = Gtk.Box()
        self.card.set_halign(Gtk.Align.START)
        self.card.set_valign(Gtk.Align.END)
        self.card.set_margin_bottom(GAP)
        holder.pack_start(self.card, True, True, 0)
        holder.show()
        self.window.add(holder)

    def measure_room(self):
        """What a card may fill: the screen above the bar, less the gaps."""
        if self.shade:
            from . import statusbar                # over the dock, but not over the keyboard
            self.shade_room = self.screen_height - statusbar.HEIGHT - autohide.KEYBOARD - 2 * GAP
        else:
            self.room = max(200, self.screen_height - autohide.taken() - 2 * GAP)

    def fit_room(self):
        """The room changed while the card is open; a card that has something
        to fold or scroll sooner does so here."""
        self.measure_room()
        if self.shade:
            self.shade_overlay.queue_resize()

    def place_card(self, overlay, widget, rect):
        """Where a sliding card lies (Gtk.Overlay's get-child-position)."""
        if widget is not self.card:
            return False
        width, height = overlay.get_allocated_width(), overlay.get_allocated_height()
        w = max(1, min(self.card.get_preferred_width()[1], width - 2 * GAP))
        room = max(1, height - 2 * GAP - self.below)
        if self.fill_height:
            h = room
        else:
            h = max(1, min(self.card.get_preferred_height_for_width(w)[1], room))
        x = slide_x(width, w, self.level, self.slide > 0)
        y = height - GAP - self.below - h
        rect.x, rect.y, rect.width, rect.height = x, y, w, h
        self.card_rect = (x, y, w, h)
        return True

    def move_toasts(self):
        """Once the card has its size (a taskbar's, at the right)."""
        if not self.is_open or self.shade or self.dropping or self.window is None:
            return False
        area = self.card.get_allocation()
        x, _y, w, _h = self.card_rect if self.overlay is not None else (area.x, area.y, area.width, area.height)
        width = self.window.get_allocated_width()
        if w > 1 and x + w / 2.0 > width / 2.0:
            toasts_aside(width - x)
        return False

    def cover_other_monitors(self, display, mine):
        for i in range(display.get_n_monitors()):
            monitor = display.get_monitor(i)
            if monitor is None or monitor == mine:
                continue
            win = layer_window(monitor)
            win.connect("button-press-event", lambda *_a: self.close() or True)
            win.show()
            self.catchers.append(win)

    def on_key(self, _window, event):
        if event.keyval == Gdk.KEY_Escape:
            self.close()
            return True
        return False

    def on_press(self, _window, event):
        """A press nobody in the card took: outside the card it closes."""
        if not self.is_open:
            return True
        if self.dropping:
            x, y, w, h = self.card_rect
            if not (x <= event.x_root < x + w and y <= event.y_root < y + h):
                self.close()
            return True
        if self.shade:
            return False                # the lift gesture decides: a tap closes on the lift
        if self.overlay is not None:
            x, y, w, h = self.card_rect
        else:
            area = self.card.get_allocation()
            x, y, w, h = area.x, area.y, area.width, area.height
        inside = (x <= event.x_root < x + w and y <= event.y_root < y + h)
        if not inside:
            self.close()
        return True

    # ---- the fade and slide ----
    def apply_level(self):
        if self.dropping:
            # slides down from behind the status bar; with Reduce motion it fades
            self.card.set_opacity(1.0 if self.slide > 0 else self.level)
            if self.drop_overlay is not None:
                self.drop_overlay.queue_allocate()
            return
        if self.shade:
            # Comes down from the top; with Reduce motion it fades.
            self.card.set_opacity(1.0 if self.slide > 0 else self.level)
            moving = 0.0 < self.level < 1.0
            ctx = self.card.get_style_context()
            if moving != ctx.has_class("sliding"):
                # no soft shadows while it moves: redrawing their blur every
                # frame halved the frame rate (shell.css .sliding)
                (ctx.add_class if moving else ctx.remove_class)("sliding")
            if self.shade_overlay is not None:
                self.shade_overlay.queue_allocate()
            back = backdrop_level(self.level)
            if self.shade_back is not None and back != getattr(self, "back_drawn", None):
                self.back_drawn = back
                self.shade_back.queue_draw()
            return
        if self.overlay is not None:
            # Slides fully drawn; with Reduce motion (no slide) it fades.
            self.card.set_opacity(1.0 if self.slide > 0 else self.level)
            self.overlay.queue_allocate()
            return
        self.card.set_opacity(self.level)
        self.card.set_margin_bottom(GAP + self.below - self.slide + int(round(self.slide * self.level)))

    # ---- following a finger (slide_from only) ----
    def card_height(self):
        h = self.card_rect[3]
        if h <= 1 and self.card is not None:
            h = self.card.get_preferred_height()[1]
        return max(1, h)

    def card_width(self):
        w = self.card_rect[2]
        if w <= 1 and self.card is not None:
            w = self.card.get_preferred_width()[1]
        return max(1, w)

    def drag_begin(self, distance=0, edge="right"):
        """A finger swiped in from the edge (or pulled the status bar down,
        EDGE "top"): open it under the finger."""
        if edge == "top" or (self.is_open and self.shade):
            if not shade_active() and not self.is_open:
                self.open(self.default_anchor())
                return
            if self.is_open and not self.shade:
                return
            if self.is_open and not self.dragging:
                return
            if not self.is_open:
                self.open(None, dragging=True)
            self.stop_animation()
            self.dragging = True
            self.drag_to(distance)
            return
        if shade_active():
            return                          # the shades come from the top in the tablet layout
        if self.slide_from != "right":
            self.open(self.default_anchor())
            return
        if self.is_open and not self.dragging:
            return                          # already out: a swipe changes nothing
        if not self.is_open:
            self.open(self.default_anchor(), dragging=True)
        self.stop_animation()
        self.dragging = True
        self.drag_to(distance)

    def drag_to(self, distance):
        if not self.dragging or not self.is_open:
            return
        size = self.card_height() if self.shade else self.card_width()
        level = drag_level(distance, size)
        if self.slide <= 0:
            level = 1.0 if level > 0 else 0.0     # Reduce motion: no following, it is just there
        self.level = level
        self.apply_level()

    def drag_end(self, distance, speed=0.0):
        if not self.dragging or not self.is_open:
            return
        self.dragging = False
        size = self.card_height() if self.shade else self.card_width()
        level = drag_level(distance, size) if distance > 0 else 0.0
        if drag_opens(level, speed):
            if self.shade:
                self.animate(1.0, shade_ms(SHADE_OPEN_MS, 1.0 - self.level))
            else:
                self.animate(1.0, max(40, int(OPEN_MS * (1.0 - self.level))))
        else:
            self.close()

    def default_anchor(self):
        """The button a drag-opened card belongs to (None: no button)."""
        return None

    def animate(self, target, duration, ease=None):
        self.stop_animation()
        if not Gtk.Settings.get_default().get_property("gtk-enable-animations"):
            self.finish(target)
            return
        self.anim_ease = ease or ease_out
        self.anim = (None, duration * 1000.0, self.level, target)
        self.tick_on = self.surface()
        self.tick = self.tick_on.add_tick_callback(self.on_tick)

    def stop_animation(self):
        on = getattr(self, "tick_on", None) or self.surface()
        if self.tick and on is not None:
            on.remove_tick_callback(self.tick)
        self.tick = 0
        self.anim = None

    def finish(self, target):
        self.level = target
        self.apply_level()
        if target <= 0.0 and not self.is_open:
            self.surface().hide()
            self.shade_gone()

    def on_tick(self, _widget, clock):
        start, duration, begin, target = self.anim
        now = clock.get_frame_time()
        if start is None:
            start = now
            self.anim = (start, duration, begin, target)
        progress = min(1.0, (now - start) / duration)
        t = getattr(self, "anim_ease", ease_out)(progress)
        self.level = begin + (target - begin) * t
        if progress >= 1.0:
            self.tick = 0
            self.anim = None
            self.finish(target)
            return False
        self.apply_level()
        return True

    # ---- shade mode (the tablet layout) ----
    def use_shade(self, on):
        """Move the card into the shade's surface (ON) or back home."""
        on = bool(on)
        if on == self.shade and (not on or self.card.get_parent() is self.shade_overlay):
            return
        if on and self.shade_win is None:
            self.make_shade()
        parent = self.card.get_parent()
        card = self.card
        if on:
            if parent is not None and parent is not self.shade_overlay:
                self.card_home = parent
                # how it sat at home (a card opened by its button is placed
                # with its alignment and margins; the shade places it itself)
                self.home_look = (card.get_halign(), card.get_valign(), card.get_margin_start(),
                                  card.get_margin_bottom())
                parent.remove(card)
            card.set_halign(Gtk.Align.FILL)
            card.set_valign(Gtk.Align.FILL)
            card.set_margin_start(0)
            card.set_margin_bottom(0)
            if card.get_parent() is None:
                self.shade_overlay.add_overlay(card)
            card.get_style_context().add_class("shade")
        else:
            if parent is self.shade_overlay:
                parent.remove(card)
            look = getattr(self, "home_look", None)
            if look is not None:
                card.set_halign(look[0])
                card.set_valign(look[1])
                card.set_margin_start(look[2])
                card.set_margin_bottom(look[3])
            if self.card_home is not None and card.get_parent() is None:
                if isinstance(self.card_home, Gtk.Overlay):
                    self.card_home.add_overlay(card)
                else:
                    self.card_home.pack_start(card, True, True, 0)
            card.get_style_context().remove_class("shade")
        self.shade = on

    def make_shade(self):
        from . import statusbar
        win = layer_window(keyboard=True, namespace=SHADE_NAMESPACE)
        GtkLayerShell.set_exclusive_zone(win, -1)            # over the taskbar too
        GtkLayerShell.set_margin(win, GtkLayerShell.Edge.TOP, statusbar.HEIGHT)   # the status bar stays above
        win.get_style_context().add_class("kite-shade-window")
        win.set_app_paintable(True)
        win.connect("key-press-event", self.on_key)
        win.connect("button-press-event", self.on_press)
        win.connect("delete-event", lambda *_a: True)
        win.connect("set-focus", self.on_shade_focus)
        overlay = Gtk.Overlay()
        back = Gtk.DrawingArea()
        back.connect("draw", self.draw_backdrop)
        overlay.add(back)
        overlay.connect("get-child-position", self.place_shade)
        overlay.connect("size-allocate", lambda w, a: setattr(self, "shade_size", (a.width, a.height)))
        overlay.show_all()
        win.add(overlay)
        # A swipe up on the shade lifts it away, following the finger
        # (on_lift_*: CAPTURE, claimed only once it goes up, so taps, sliders
        # and a notification's sideways swipe keep their own touch).
        lift = Gtk.GestureDrag.new(win)
        lift.set_button(0)
        lift.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        lift.connect("drag-begin", self.on_lift_begin)
        lift.connect("drag-update", self.on_lift_update)
        lift.connect("drag-end", self.on_lift_end)
        self.shade_lift = lift
        self.shade_win, self.shade_overlay, self.shade_back = win, overlay, back

    def on_shade_focus(self, _win, widget):
        """While a text field of the shade is typed in, the floating keyboard
        button (panel.py) is over the shade."""
        autohide.hold("field", self.is_open and isinstance(widget, Gtk.Entry))

    def open_shade(self, display, monitor, dragging):
        from . import motion
        if autohide.KEYBOARD:
            # the keyboard lies over a shade and hid its lower half: it goes, as
            # on a phone, and comes back with its button for a password
            from . import osk
            if osk.hide_keyboard():
                autohide.set_keyboard(0)
        self.shade_monitor = monitor
        if monitor is not None:
            GtkLayerShell.set_monitor(self.shade_win, monitor)
            geo = monitor.get_geometry()
            portrait = geo.height > geo.width
        else:
            portrait = False
        try:
            from . import notify
            over_app = notify.fullscreen_in_front()
        except Exception:
            over_app = False
        GtkLayerShell.set_layer(self.shade_win, GtkLayerShell.Layer.OVERLAY if over_app
                                else GtkLayerShell.Layer.TOP)
        self.slide = motion.slide(SLIDE)
        self.below = 0
        from . import statusbar
        self.screen_height = monitor.get_geometry().height if monitor is not None else 800
        self.measure_room()
        try:
            self.arrange(True, portrait)
        except Exception as e:
            print("kiteshell.%s: %s" % (self.name, e))
        self.card.show_all()
        self.is_open = True
        global _current
        _current = self
        toasts(False)
        shade_toasts(True)
        try:
            self.shown()
        except Exception as e:
            print("kiteshell.%s: %s" % (self.name, e))
        self.level = 0.0
        self.card_rect = (0, 0, 0, 0)
        self.apply_level()
        self.shade_win.show()
        self.shade_win.present()
        self.cover_other_monitors(display, monitor)
        if monitor is not None:
            try:
                from . import mica
                geo = monitor.get_geometry()
                mica.screen_surface(monitor, geo.width, geo.height - statusbar.HEIGHT, statusbar.HEIGHT,
                                    SHADE_DIM, ready=self.shade_back.queue_draw,
                                    scale=self.shade_win.get_scale_factor())
            except Exception as e:
                print("kiteshell.popup: Mica: %s" % e)
        if not dragging:
            self.animate(1.0, SHADE_OPEN_MS)

    def shade_gone(self):
        """The shade is off the screen: the status bar may go back under a
        full-screen app (statusbar.reveal)."""
        try:
            panel = getattr(self.app, "parts", {}).get("panel")
            bar = getattr(panel, "statusbar", None)
            if bar is not None:
                bar.shade_closed()
        except Exception:
            pass

    def place_shade(self, overlay, widget, rect):
        if widget is not self.card:
            return False
        width, height = overlay.get_allocated_width(), overlay.get_allocated_height()
        x, w, h = self.shade_geometry(width, max(1, height - autohide.KEYBOARD))
        y = shade_y(h, self.level, self.slide > 0)
        rect.x, rect.y, rect.width, rect.height = x, y, w, h
        self.card_rect = (x, y, w, h)
        return True

    def draw_backdrop(self, widget, cr):
        level = backdrop_level(self.level)
        if level <= 0:
            return False
        surface = None
        try:
            from . import mica, statusbar
            # worked out once per wallpaper and screen, then only blended in
            surface = mica.screen_surface(getattr(self, "shade_monitor", None), widget.get_allocated_width(),
                                          widget.get_allocated_height(), statusbar.HEIGHT, SHADE_DIM,
                                          ready=widget.queue_draw, scale=widget.get_scale_factor())
        except Exception as e:
            print("kiteshell.popup: Mica: %s" % e)
        if surface is not None:
            cr.set_source_surface(surface, 0, 0)
            cr.get_source().set_filter(cairo.FILTER_FAST)       # 1:1, nothing to smooth
            cr.paint_with_alpha(level)
        else:
            cr.set_source_rgba(0, 0, 0, SHADE_DIM * level)
            cr.paint()
        # The status bar's soft shadow lies under the shade's surface: drawn
        # again along its top, over the backdrop (owner: "I dont see the
        # shadow in notification shade").
        try:
            from . import statusbar
            gradient = cairo.LinearGradient(0, 0, 0, statusbar.SHADOW)
            for offset, alpha in statusbar.shadow_stops(alpha=statusbar.SHADOW_ALPHA * level):
                gradient.add_color_stop_rgba(offset, 0, 0, 0, alpha)
            cr.rectangle(0, 0, widget.get_allocated_width(), statusbar.SHADOW)
            cr.set_source(gradient)
            cr.fill()
        except Exception as e:
            print("kiteshell.popup: shadow: %s" % e)
        return False

    def inside(self, widgets, x, y):
        """Is the shade window's point (X, Y) on one of WIDGETS?"""
        for part in widgets:
            if part is None or not part.get_mapped():
                continue
            spot = part.translate_coordinates(self.shade_win, 0, 0)
            if spot is None:
                continue
            if spot[0] <= x < spot[0] + part.get_allocated_width() and \
                    spot[1] <= y < spot[1] + part.get_allocated_height():
                return True
        return False

    def shade_own_swipes(self):
        """Parts of the card whose vertical swipes are their own (the
        calendar's month pages with one): a swipe up there does not lift it."""
        return []

    # A finger on the shade (owner, 2026-12-13: "swipe up on notification
    # shade should follow finger while swipe"): watched from the touch-down
    # (CAPTURE: on a card, a notification or the backdrop alike), claimed
    # once it goes up, and the card goes with it; let go a third of the way
    # up or flicked, it closes, else it comes back. A tap on the backdrop
    # closes it on the lift (a press there no longer closes it at once, or
    # no swipe could start there).
    def on_lift_begin(self, gesture, x, y):
        self.lift = None
        self.lift_tap = False
        self.lift_claimed = False
        if not (self.is_open and self.shade and not self.dragging):
            return
        self.lift = self.level
        self.lift_tap = not self.inside(self.shade_solid(), x, y)
        self.lift_own = self.inside(self.shade_own_swipes(), x, y)
        self.lift_last = (0.0, GLib.get_monotonic_time() // 1000)
        self.lift_speed = 0.0

    def on_lift_update(self, gesture, dx, dy):
        if self.lift is None or not self.is_open:
            return
        if abs(dx) > DRAG_SLOP or abs(dy) > DRAG_SLOP:
            self.lift_tap = False
        if not getattr(self, "lift_claimed", False):
            if dy > -DRAG_SLOP or abs(dx) > abs(dy) or self.lift_own:
                if abs(dx) > DRAG_SLOP and abs(dx) > abs(dy):
                    self.lift = None                    # sideways: a notification's own swipe
                return
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            self.lift_claimed = True
            self.stop_animation()                       # caught while still coming down: it stays with the finger
            self.lift, self.lift_dy0 = self.level, dy
        now = GLib.get_monotonic_time() // 1000
        last_d, last_t = self.lift_last
        if now > last_t:
            self.lift_speed = (dy - last_d) / float(now - last_t)
        self.lift_last = (dy, now)
        if self.slide <= 0:
            return                                      # Reduce motion: no following, it just closes
        moved = dy - getattr(self, "lift_dy0", 0.0)
        self.level = max(0.0, min(self.lift, self.lift + moved / float(self.card_height() + GAP)))
        self.apply_level()

    def on_lift_end(self, _gesture, _dx, dy):
        start, self.lift = self.lift, None
        claimed, self.lift_claimed = getattr(self, "lift_claimed", False), False
        if start is None or not self.is_open:
            return
        if not claimed:
            if getattr(self, "lift_tap", False):
                self.close()                            # a tap on the backdrop
            return
        up = start - self.level                         # how far it went up (0..1)
        if self.slide <= 0 or self.lift_speed <= -FLICK or (up >= DRAG_OPEN and self.lift_speed < FLICK):
            self.close()
        else:
            self.animate(start, shade_ms(SHADE_OPEN_MS, up))     # back down

    # ---- dropped from the status bar (a click on it, the tablet layout) ----
    def use_drop(self, on):
        """Move the card into the drop surface (ON) or back home."""
        on = bool(on)
        if not on and not self.dropping and (self.drop_overlay is None or
                                             self.card.get_parent() is not self.drop_overlay):
            return
        if on and self.drop_win is None:
            self.make_drop()
        card = self.card
        parent = card.get_parent()
        if on:
            if parent is not None and parent is not self.drop_overlay:
                self.card_home = parent
                self.home_look = (card.get_halign(), card.get_valign(), card.get_margin_start(),
                                  card.get_margin_bottom())
                parent.remove(card)
            card.set_halign(Gtk.Align.FILL)
            card.set_valign(Gtk.Align.FILL)
            card.set_margin_start(0)
            card.set_margin_bottom(0)
            if card.get_parent() is None:
                self.drop_overlay.add_overlay(card)
        else:
            if parent is self.drop_overlay:
                parent.remove(card)
            look = getattr(self, "home_look", None)
            if look is not None:
                card.set_halign(look[0])
                card.set_valign(look[1])
                card.set_margin_start(look[2])
                card.set_margin_bottom(look[3])
            if self.card_home is not None and card.get_parent() is None:
                if isinstance(self.card_home, Gtk.Overlay):
                    self.card_home.add_overlay(card)
                else:
                    self.card_home.pack_start(card, True, True, 0)
        self.dropping = on

    def make_drop(self):
        win = layer_window(keyboard=True)       # between the status bar and the taskbar
        win.connect("key-press-event", self.on_key)
        win.connect("button-press-event", self.on_press)
        win.connect("delete-event", lambda *_a: True)
        overlay = Gtk.Overlay()
        overlay.add(Gtk.Box())
        overlay.connect("get-child-position", self.place_drop)
        overlay.show_all()
        win.add(overlay)
        self.drop_win, self.drop_overlay = win, overlay

    def open_drop(self, display, monitor, anchor):
        from . import motion, statusbar
        global _current
        if monitor is not None:
            GtkLayerShell.set_monitor(self.drop_win, monitor)
            self.screen_height = monitor.get_geometry().height
        else:
            self.screen_height = self.drop_win.get_screen().get_height()
        self.slide = motion.slide(SLIDE)
        self.below = 0
        self.measure_room()
        try:
            self.arrange(False, False)
        except Exception as e:
            print("kiteshell.%s: %s" % (self.name, e))
        self.card.show_all()
        self.is_open = True
        _current = self
        self.mark_anchor(anchor)
        toasts(False)
        shade_toasts(True)                # they come where the calendar drops, and hid it
        try:
            self.shown()
        except Exception as e:
            print("kiteshell.%s: %s" % (self.name, e))
        self.level = 0.0
        self.card_rect = (0, 0, 0, 0)
        self.apply_level()
        self.drop_win.show()
        self.drop_win.present()
        self.cover_other_monitors(display, monitor)
        self.animate(1.0, DROP_OPEN_MS)

    def place_drop(self, overlay, widget, rect):
        """Under the button clicked, as tall as it is, its whole height above
        the top when LEVEL is 0 (behind the status bar)."""
        if widget is not self.card:
            return False
        width, height = overlay.get_allocated_width(), overlay.get_allocated_height()
        w = max(1, min(self.card.get_preferred_width()[1], width - 2 * GAP))
        h = max(1, min(self.card.get_preferred_height_for_width(w)[1], height - 2 * GAP))
        x = place(getattr(self, "centre", None), w, width)
        y = drop_y(h, self.level, self.slide > 0)
        rect.x, rect.y, rect.width, rect.height = x, y, w, h
        self.card_rect = (x, y, w, h)
        return True
