"""The floating Back indicator for kite-edge's swipe in from the left edge
(owner, 2026-12-07, as Android's back gesture).

While a finger swipes in from the left edge of the touch screen, a small
round bubble with a back arrow comes out of the edge at the finger's height
and follows it: up and down with the finger, and out of the edge as far as
the finger goes in, up to the commit line. Past the line the arrow fills
with the accent colour and the bubble stretches a little (capped): lifting
the finger there is Back. Moved back towards the edge and lifted, nothing
happens and the bubble slides away; a second finger cancels it too.

The compositor decides, not this module: kite-edge (compositor/kite-wayfire,
kite-edge-swipe.hpp `commits()`) sends XF86Back itself on a committed lift,
so Back works without the shell (with no bubble). Here the events on
`kite-edge/watch` are only drawn (kiteshell/gestures.py passes the left
edge's on):

    {"edge": "left", "phase": "begin"|"move"|"end"|"cancel",
     "distance": px in, "x", "y": layout px, "armed": past the line,
     "threshold": the line in px, "commit": (on "end") Back was sent}

How: one layer-shell surface (layer OVERLAY, namespace `kite-back`) as a
see-through strip down the left edge of the screen the finger is on, with
an empty input region, so it never takes a touch or a click; the bubble
(CSS `.kite-back .bubble`, notify.css: the OSD pill's colours, so light,
dark and mixed mode follow) is placed in it by hand.

Reduce motion (kiteshell/motion.py): the bubble just appears at its place by
the edge at the finger's height, without sliding or stretching, and goes at
once; the armed look still changes.

Battery: nothing while idle: the surface is made on the first swipe and
unmapped between swipes. During a swipe, one move of the bubble per finger
motion (the compositor sends one message per motion). On the lift a 140 ms
slide or fade on the frame clock, then it is unmapped. No timer.

    python3 -m kiteshell.backbubble --preview OUT.png [dark] [armed]
                                     a picture of the bubble (needs a display)
"""
import os
import sys

SIZE = 40            # the bubble's diameter (px)
GAP = 12             # from the screen's left edge, all the way out
STRETCH = 16         # how much wider it grows past the commit line, at most
STRETCH_RATE = 0.25  # px of stretch per px the finger goes on past the line
ROOM = 28            # clear room right of and round it for its soft shadow
STRIP = GAP + SIZE + STRETCH + ROOM   # the surface's width
MARGIN = 6           # kept from the top and bottom of the screen
ICON_PX = 20         # the arrow's box; drawn here, in the text colour, so it
                     # looks the same in every mode (the dark-surface icon
                     # copy has no KiteOS symbolic icons and falls back to
                     # Adwaita's chevron)
LEAVE_MS = 140
NAMESPACE = "kite-back"


# ------------------------------------------------------------ pure logic --

def geometry(distance, threshold, reduced=False):
    """(left x, width) of the bubble in the strip for a finger DISTANCE px in,
    THRESHOLD px being the commit line. Below the line it comes out from
    behind the edge in step with the finger; at the line it is GAP from the
    edge; past it, it stays there and stretches, at most STRETCH. Reduced
    motion: always at its place, never stretched."""
    if reduced:
        return GAP, SIZE
    threshold = max(1.0, float(threshold))
    distance = float(distance)
    if distance < threshold:
        level = max(0.0, distance / threshold)
        return int(round(-SIZE + (GAP + SIZE) * level)), SIZE
    return GAP, SIZE + int(round(min(STRETCH, (distance - threshold) * STRETCH_RATE)))


def bubble_top(y, height):
    """The bubble's top in a strip HEIGHT px tall for a finger at Y (from the
    top of the same screen): centred on the finger, kept on the screen."""
    top = int(round(float(y) - SIZE / 2.0))
    return max(MARGIN, min(top, int(height) - SIZE - MARGIN))


def arrow_lines(px):
    """The back arrow in a PX box: the stroke and the two halves of its
    head, as ((x0, y0), (x1, y1)) lines."""
    mid, a, b = px / 2.0, px * 0.22, px * 0.78
    head = px * 0.28
    return (((a, mid), (b, mid)),
            ((a, mid), (a + head, mid - head)),
            ((a, mid), (a + head, mid + head)))


def leave_frame(kind, t, x, width):
    """(x, opacity) of a leaving bubble at T (0..1) of its LEAVE_MS: a
    committed Back fades where it is; a cancelled one slides back behind the
    edge as it fades."""
    t = min(1.0, max(0.0, t))
    eased = 1.0 - (1.0 - t) * (1.0 - t)
    if kind == "cancel":
        return int(round(x + (-width - x) * eased)), 1.0 - eased
    return x, 1.0 - eased


class BackState:
    """What the bubble shows, from kite-edge's left-edge events: whether it
    is out, where the finger is, whether it is armed and, after the lift or
    a cancel, how it leaves ("commit" or "cancel"). No GTK."""

    def __init__(self):
        self.shown = False
        self.leaving = None         # None, "commit" or "cancel"
        self.x = self.y = 0.0       # the finger, layout px
        self.distance = 0.0
        self.threshold = 64.0
        self.armed = False

    def feed(self, event):
        """Take one event; True when what is shown changed."""
        if not isinstance(event, dict) or event.get("edge") != "left":
            return False
        phase = event.get("phase")
        if phase == "begin":
            self.shown, self.leaving = True, None
            self._take(event)
            return True
        if not self.shown or self.leaving:
            return False            # a late move, or nothing out
        if phase == "move":
            self._take(event)
            return True
        if phase == "end":
            self._take(event)
            self.armed = bool(event.get("commit"))
            self.leaving = "commit" if self.armed else "cancel"
            return True
        if phase == "cancel":
            self.armed = False
            self.leaving = "cancel"
            return True
        return False

    def done(self):
        """The leaving bubble has gone."""
        self.shown, self.leaving, self.armed = False, None, False

    def _take(self, event):
        def num(key, default):
            try:
                return float(event.get(key, default))
            except (TypeError, ValueError):
                return default
        self.x = num("x", self.x)
        self.y = num("y", self.y)
        self.distance = num("distance", self.distance)
        threshold = num("threshold", self.threshold)
        self.threshold = threshold if threshold > 0 else self.threshold
        self.armed = bool(event.get("armed"))


# -------------------------------------------------------------------- UI --

def build_content():
    """The strip's content: a Gtk.Fixed holding the bubble (a Gtk.Box with
    the arrow). Returns (fixed, bubble)."""
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk
    fixed = Gtk.Fixed()
    bubble = Gtk.Box(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
    bubble.get_style_context().add_class("bubble")
    bubble.set_size_request(SIZE, SIZE)
    arrow = Gtk.DrawingArea(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, hexpand=True)
    arrow.get_style_context().add_class("arrow")
    arrow.set_size_request(ICON_PX, ICON_PX)
    arrow.connect("draw", draw_arrow)
    bubble.pack_start(arrow, True, True, 0)
    fixed.put(bubble, -SIZE, MARGIN)
    fixed.show_all()
    return fixed, bubble


def draw_arrow(widget, cr):
    """The arrow, in the bubble's text colour (the accent's text when armed)."""
    ctx = widget.get_style_context()
    colour = ctx.get_color(widget.get_state_flags())
    cr.set_source_rgba(colour.red, colour.green, colour.blue, colour.alpha)
    cr.set_line_width(1.75)
    import cairo
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    cr.set_line_join(cairo.LINE_JOIN_ROUND)
    w, h = widget.get_allocated_width(), widget.get_allocated_height()
    cr.translate((w - ICON_PX) / 2.0, (h - ICON_PX) / 2.0)
    for (x0, y0), (x1, y1) in arrow_lines(ICON_PX):
        cr.move_to(x0, y0)
        cr.line_to(x1, y1)
    cr.stroke()
    return False


def show(fixed, bubble, x, top, width, armed, opacity=1.0):
    """Put the bubble at (X, TOP), WIDTH wide, armed or not."""
    bubble.set_size_request(width, SIZE)
    fixed.move(bubble, x, top)
    ctx = bubble.get_style_context()
    (ctx.add_class if armed else ctx.remove_class)("armed")
    bubble.set_opacity(opacity)


class Bubble:
    def __init__(self):
        self.state = BackState()
        self.win = None
        self.fixed = self.bubble = None
        self.height = 0             # the strip's screen's height
        self.top_y = 0              # that screen's top in the layout
        self.tick = 0
        self.leave = None           # (start µs or None, kind, x, width)
        self.place_x, self.place_w, self.place_top = -SIZE, SIZE, MARGIN

    @staticmethod
    def reduced():
        try:
            from . import motion
            return motion.reduced()
        except Exception:
            return False

    def on_event(self, event):
        if not self.state.feed(event):
            return
        if self.state.leaving:
            self.go(self.state.leaving)
            return
        if event.get("phase") == "begin":
            self.stop_leaving()
            if not self.open():
                return
        self.update()

    # ---- the surface ----
    def build(self):
        import cairo
        import gi
        gi.require_version("Gtk", "3.0")
        gi.require_version("GtkLayerShell", "0.1")
        from gi.repository import Gtk, GtkLayerShell
        win = Gtk.Window(type=Gtk.WindowType.TOPLEVEL, decorated=False, resizable=False,
                         accept_focus=False, focus_on_map=False)
        win.set_title("KiteOS Back")
        if GtkLayerShell.is_supported():
            GtkLayerShell.init_for_window(win)
            GtkLayerShell.set_namespace(win, NAMESPACE)
            GtkLayerShell.set_layer(win, GtkLayerShell.Layer.OVERLAY)
            for edge in (GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.TOP, GtkLayerShell.Edge.BOTTOM):
                GtkLayerShell.set_anchor(win, edge, True)
            GtkLayerShell.set_exclusive_zone(win, -1)     # over the taskbar too: the whole edge
            GtkLayerShell.set_keyboard_mode(win, GtkLayerShell.KeyboardMode.NONE)
        win.set_app_paintable(True)
        visual = win.get_screen().get_rgba_visual()
        if visual is not None:
            win.set_visual(visual)
        win.set_size_request(STRIP, -1)
        win.get_style_context().add_class("kite-back")
        # Nothing of it takes a touch or the pointer: they land on what is under it.
        win.connect("realize", lambda w: w.input_shape_combine_region(cairo.Region()))
        win.connect("delete-event", lambda *_: True)
        self.fixed, self.bubble = build_content()
        win.add(self.fixed)
        self.win = win

    def open(self):
        """Map the strip on the screen under the finger. False without a display."""
        import gi
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gdk
        display = Gdk.Display.get_default()
        if display is None:
            return False
        if self.win is None:
            self.build()
        monitor = display.get_monitor_at_point(int(self.state.x), int(self.state.y))
        if monitor is not None:
            geo = monitor.get_geometry()
            self.height, self.top_y = geo.height, geo.y
            try:
                gi.require_version("GtkLayerShell", "0.1")
                from gi.repository import GtkLayerShell
                if GtkLayerShell.is_supported():
                    GtkLayerShell.set_monitor(self.win, monitor)
            except (ImportError, ValueError):
                pass
        self.update()                    # in place before it is mapped
        if not self.win.get_visible():
            self.win.show()
        return True

    def update(self):
        if self.bubble is None:
            return
        s = self.state
        x, width = geometry(s.distance, s.threshold, self.reduced())
        top = bubble_top(s.y - self.top_y, self.height or 768)
        self.place_x, self.place_w, self.place_top = x, width, top
        show(self.fixed, self.bubble, x, top, width, s.armed)

    # ---- leaving ----
    def go(self, kind):
        """Slide away (cancel) or fade (commit), then unmap."""
        if self.win is None or not self.win.get_visible():
            self.state.done()
            return
        if self.state.armed:
            self.update()                # show it filled for its last frames
        from gi.repository import Gtk
        settings = Gtk.Settings.get_default()
        animate = settings is None or settings.get_property("gtk-enable-animations")
        self.stop_leaving()
        if self.reduced() or not animate:
            self.gone()
            return
        self.leave = (None, kind, self.place_x, self.place_w)
        self.tick = self.win.add_tick_callback(self.on_tick)

    def on_tick(self, _widget, clock):
        start, kind, x0, width = self.leave
        now = clock.get_frame_time()
        if start is None:
            start = now
            self.leave = (start, kind, x0, width)
        t = (now - start) / (LEAVE_MS * 1000.0)
        x, opacity = leave_frame(kind, t, x0, width)
        if t >= 1.0:
            self.tick = 0
            self.leave = None
            self.gone()
            return False
        self.fixed.move(self.bubble, x, self.place_top)
        self.bubble.set_opacity(opacity)
        return True

    def stop_leaving(self):
        if self.tick and self.win is not None:
            self.win.remove_tick_callback(self.tick)
        self.tick = 0
        self.leave = None
        if self.bubble is not None:
            self.bubble.set_opacity(1.0)

    def gone(self):
        self.state.done()
        if self.win is not None:
            self.win.hide()
        if self.bubble is not None:
            self.bubble.set_opacity(1.0)


_bubble = None


def get():
    """The shell's one Back indicator, made on first use."""
    global _bubble
    if _bubble is None:
        _bubble = Bubble()
    return _bubble


# --------------------------------------------------------------- preview --

def preview(out, dark=False, armed=False):
    """Draw the bubble over a plain page into OUT (a PNG) as it looks
    resting by the edge (or ARMED, past the commit line), light or DARK."""
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GLib, Gtk
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.abspath(os.path.join(here, "..", "..", "..", "..", ".."))
    share = os.environ.setdefault("KITE_SHELL_SHARE", os.path.join(root, "usr", "share", "kite", "shell"))
    os.environ.setdefault("KITE_UI_SHARE", os.path.join(root, "usr", "share", "kite", "ui"))
    screen = Gdk.Screen.get_default()
    for name in ("shell.css", "notify.css"):
        provider = Gtk.CssProvider()
        provider.load_from_path(os.path.join(share, name))
        Gtk.StyleContext.add_provider_for_screen(screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    lib = os.environ.get("KITE_UI_LIB", os.path.join(root, "usr", "lib", "kite", "ui"))
    sys.path.append(lib)
    import kitetheme
    mode = "dark" if dark else "light"
    kitetheme.follow("shell", getter=lambda: {"theme_mode": mode, "theme_shell": mode})

    win = Gtk.OffscreenWindow()
    overlay = Gtk.Overlay()
    page = Gtk.Label(label="")
    page.set_size_request(240, 160)
    page.get_style_context().add_class("kite-back-preview-page")
    css = Gtk.CssProvider()
    css.load_from_data(b".kite-back-preview-page { background-color: %s; }"
                       % (b"#202020" if dark else b"#f3f3f3"))
    page.get_style_context().add_provider(css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 10)
    overlay.add(page)
    strip = Gtk.Box()
    strip.get_style_context().add_class("kite-back")
    strip.set_size_request(STRIP, 160)
    strip.set_halign(Gtk.Align.START)
    fixed, bubble = build_content()
    strip.add(fixed)
    overlay.add_overlay(strip)
    threshold = 64.0
    distance = threshold + 40 if armed else threshold
    x, width = geometry(distance, threshold)
    show(fixed, bubble, x, bubble_top(80, 160), width, armed)
    win.add(overlay)
    win.show_all()
    loop = GLib.MainLoop()
    GLib.timeout_add(400, loop.quit)
    loop.run()
    win.get_pixbuf().savev(out, "png", [], [])
    return out


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--preview":
        preview(sys.argv[2], dark="dark" in sys.argv[3:], armed="armed" in sys.argv[3:])
    else:
        print(__doc__.strip())
