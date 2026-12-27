"""The on-screen keyboard's window and keys (part of kite-shell; run as the
program `kite-osk`, which osk.py starts while the Keyboard tile is on).

One layer-shell window (namespace `kite-osk`, layer OVERLAY, anchored to the
bottom, left and right, never taking the keyboard focus, so the field you are
typing in keeps it). Its exclusive zone is the keyboard's height: maximised
windows shrink above it, the taskbar moves up, and a window you have placed
yourself (floating) is not moved, it can be covered (docs/KEYBOARD.md).
The window is taller than the keyboard by one key's height of clear space
for the pop-up that magnifies the key under a finger; only the keyboard
itself takes the pointer or touch (input region), the clear space lets
clicks through.

Keys are drawn by hand in one Gtk.DrawingArea, so several fingers can type at
once and a finger can slide from one key to another before it lifts. A
character is typed when the finger lifts on it; Shift, the page keys, Hide
and Backspace act when pressed. Backspace repeats while held.

It opens with the taskbar's keyboard button (owner, 2026-12-10; SIGUSR2 from
osk.py), never by itself when a text field takes the focus; the button closes
it, and so does typing on a physical keyboard, but never a field losing the
focus. With a text field, it types
through the input method; with none, through the virtual keyboard
(oskwl.CharKeys). The lock and login screens draw the same board inside
themselves (kitelock/keyboard.py).

Colours come from the shell's style names (shell.css, shell-dark.css), so
light, dark and mixed mode and the accent colour apply as everywhere else.
The strip under the keys is Mica (owner, 2026-12-13): the screen's wallpaper,
frosted (kiteshell/mica.py), under the shell's surface colour at 85 %
(osk_glass), as the status bar and the taskbar; the picture stays still while
the board slides over it. The lock screen's board keeps its plain strip.

The floating keyboard (owner, 2026-12-13): its keys part in two halves, one at
each side of the screen, for the thumbs; the strip still spans the screen, with
Mica in the gap between (oskmodel.split_sizes, split_at). The key beside the
page key switches it and remembers it (`kite-shell osk_split` in shell.ini,
also Settings > Keyboard > Floating keyboard, followed while the board is up
through the shell's shared watch on shell.ini). The lock screen's board has
no such key and never splits.

Costs: nothing runs while it is hidden, no timer, no animation. Showing and
hiding slide for 180 ms with the frame clock (a single jump with Reduce
motion); a Backspace repeat timer exists only while the key is held. Mica:
the frosted picture is made once per wallpaper and screen size (in a thread,
or read from the shell's cache) and the strip's copy of it once per screen
size; a frame only copies it.

    kite-osk          run it (osk.py does this)
"""
import math
import os
import sys
import time

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, GLib, Gtk, Pango, PangoCairo  # noqa: E402

from . import oskmodel as M  # noqa: E402
from . import hold, symbolsize  # noqa: E402

SPLIT_GLYPH = "split"             # the round split/join button's picture (Board.glyph)
GLYPHS = {                        # what a key shows: its symbol in the icon theme, and the one while it is on
    M.SHIFT: ("kite-osk-shift-symbolic", "kite-osk-shift-lock-symbolic"),
    M.BACKSPACE: ("kite-osk-backspace-symbolic",) * 2,
    M.ENTER: ("kite-osk-enter-symbolic",) * 2,
    SPLIT_GLYPH: ("kite-osk-split-symbolic", "kite-osk-join-symbolic"),
}

NAMESPACE = "kite-osk"
SLIDE_MS = 180
# Closing is opening in reverse (owner, 2026-12-10): opening slides the board up,
# then the windows shrink; closing first gives the windows their room back (they
# grow under the still-shown board, the taskbar staying where it is), and only
# then slides the board and the taskbar down, over windows already in place.
CLOSE_WAIT_MS = 160
# Test-only hooks for the animation audit (docs/KEYBOARD.md), off unless set: KITE_OSK_SLOW=12 makes the
# slide 12 times slower, KITE_OSK_FRAMELOG=1 prints each frame's time and offset.
SLOW = float(os.environ.get("KITE_OSK_SLOW", "1") or 1)
FRAMELOG = bool(os.environ.get("KITE_OSK_FRAMELOG"))
WARM_MS = 250                     # how long the start-up mapping (Keyboard.warm) stays
STARTUP_GRACE_MS = 700            # see run(): no window before the main loop has settled
RETRY_MS, RETRY_TIMES = 400, 15      # the compositor loads the plug-in just after the tile is switched on


def log(text):
    stamp = "%.1f " % (time.monotonic() * 1000) if FRAMELOG else ""     # test-only timeline
    print("%skite-osk: %s" % (stamp, text), flush=True)


ease_out = M.ease_out


class Relay:
    """Stands in for the Wayland client while it is still connecting."""

    def __init__(self):
        self.target = None

    def commit_text(self, text):
        return self.target.commit_text(text) if self.target else False

    def tap(self, name):
        return self.target.tap(name) if self.target else False



class Press:
    """A finger (or the mouse) down on the keyboard."""

    def __init__(self, ident, cell):
        self.ident, self.cell = ident, cell
        self.repeat_delay = 0
        self.repeat = 0


class Board(Gtk.DrawingArea):
    def __init__(self, send, click=None):
        """SEND is the Wayland side (oskwl.ImeClient or a stand-in): the
        board calls send.commit_text(str) and send.tap(name)/press/release.
        CLICK plays the key sound (oskclick.Click; one is made when not given)."""
        super().__init__()
        from . import oskclick
        self.send = send
        self.click = click if click is not None else oskclick.Click()
        self.get_style_context().add_class("kite-osk-board")
        self.page = M.LETTERS
        self.shift = M.Shift()
        self.middle = 0                     # px between the two halves (the floating keyboard), 0 = one piece
        self.on_split = None                # () called by the round split/join button; None: no button
        self.tablet = False                 # the shell's tablet layout (where the button goes: oskmodel.split_button)
        self.rows = M.layout(self.page)
        self.sizes = M.board_size(1366, 768)
        self.ppmm_x = None                  # px per mm across, when the output reports its size
        self.symbols = {}            # (name, px, scale, colour): its picture
        self.offset = 0.0
        self.headroom = 70
        self.presses = []
        self.colours = {}
        self.mica = None                    # () -> (Gdk.Monitor, the strip's top on it) or None: see paint_mica
        self.mica_failed = False
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK
                        | Gdk.EventMask.BUTTON1_MOTION_MASK | Gdk.EventMask.TOUCH_MASK)
        self.connect("draw", self.on_draw)
        self.connect("button-press-event", self.on_button, True)
        self.connect("button-release-event", self.on_button, False)
        self.connect("motion-notify-event", self.on_motion)
        self.connect("touch-event", self.on_touch)
        self.connect("style-updated", lambda *_a: self.colours.clear())

    # ---- state ----
    def set_page(self, page):
        self.page = page
        self.rows = M.layout(page, self.middle > 0)
        self.presses.clear()
        self.queue_draw()

    def reset(self, page=M.LETTERS):
        self.cancel_presses()
        self.shift.reset()
        self.set_page(page)

    def set_sizes(self, sizes, ppmm_x=None, middle=0):
        """SIZES as oskmodel.board_size(); MIDDLE the gap between the halves
        of the floating keyboard (oskmodel.split_sizes()), 0 for one piece."""
        self.sizes = sizes
        self.ppmm_x = ppmm_x
        if middle != self.middle:
            self.middle = middle
            self.cancel_presses()
            self.rows = M.layout(self.page, middle > 0)
        key_h, _gap, _w, board_h = sizes
        self.headroom = int(key_h * 1.5)
        self.set_size_request(-1, self.headroom + board_h)
        self.queue_draw()

    # ---- geometry ----
    def geometry(self, width):
        """(x0, y0, rows_rects): the keyboard's left edge, its top (below
        the clear space) and [(y, h, [(x, w)])] relative to them."""
        key_h, gap, board_w, _h = self.sizes
        side = M.side_margin(gap)
        x0 = max(0, (width - board_w - self.middle) // 2) + side
        y0 = self.headroom + gap
        out = []
        for i, row in enumerate(self.rows):
            out.append((i * (key_h + gap), key_h, M.row_rects(row, board_w - 2 * side, gap, self.middle)))
        return x0, y0, out

    def cell_at(self, x, y):
        """(row, column) of the key under the point, or None."""
        x0, y0, rects = self.geometry(self.get_allocated_width())
        return M.key_at(rects, x - x0, y - y0)

    # ---- drawing ----
    def colour(self, name, fallback):
        c = self.colours.get(name)
        if c is None:
            found, rgba = self.get_style_context().lookup_color(name)
            c = rgba if found else Gdk.RGBA(*fallback)
            self.colours[name] = c
        return c

    @staticmethod
    def rounded(cr, x, y, w, h, r):
        r = min(r, w / 2, h / 2)
        cr.new_sub_path()
        cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
        cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
        cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
        cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
        cr.close_path()

    @staticmethod
    def paint(cr, rgba):
        cr.set_source_rgba(rgba.red, rgba.green, rgba.blue, rgba.alpha)

    def text(self, cr, label, x, y, w, h, size, rgba, bold=False):
        layout = PangoCairo.create_layout(cr)
        font = Pango.FontDescription(self.get_style_context().get_font(self.get_state_flags()).to_string())
        font.set_absolute_size(size * Pango.SCALE)
        if bold:
            font.set_weight(Pango.Weight.SEMIBOLD)
        layout.set_font_description(font)
        layout.set_text(label, -1)
        tw, th = layout.get_pixel_size()
        cr.move_to(x + (w - tw) / 2, y + (h - th) / 2)
        self.paint(cr, rgba)
        PangoCairo.show_layout(cr, layout)

    def glyph(self, cr, kind, x, y, w, h, rgba, filled=False):
        """The symbol on Shift, Backspace, Enter and the round split/join
        button, from the icon theme (Windows' own: Fluent). FILLED: Caps Lock
        on Shift; on the button, the keyboard is split now (the picture is
        then one piece: tap to join)."""
        px = symbolsize.nearest(min(w, h) * 0.5)
        picture = self.symbol(GLYPHS[kind][1 if filled else 0], px, rgba)
        if picture is None:
            return
        cr.set_source_surface(picture, int(round(x + (w - px) / 2)), int(round(y + (h - px) / 2)))
        cr.paint()

    def symbol(self, name, px, rgba):
        """The theme's symbol NAME in the colour RGBA as a surface, kept: a key is drawn again at every press."""
        key = (name, px, self.get_scale_factor(), rgba.to_string())
        if key not in self.symbols:
            if len(self.symbols) > 40:       # another accent, another size
                self.symbols.clear()
            info = Gtk.IconTheme.get_default().lookup_icon_for_scale(name, px, key[2], Gtk.IconLookupFlags.FORCE_SIZE)
            try:
                pixbuf = info.load_symbolic(rgba, None, None, None)[0] if info is not None else None
            except GLib.Error as e:
                log("%s: %s" % (name, e.message))
                pixbuf = None
            self.symbols[key] = Gdk.cairo_surface_create_from_pixbuf(pixbuf, key[2], None) if pixbuf is not None else None
        return self.symbols[key]

    def paint_mica(self, cr, width, top, board_h):
        """The strip's glass (owner, 2026-12-13: "put mica effect on on screen
        keyboard"): the screen's wallpaper, frosted (kiteshell/mica.py), under
        the shell's surface colour at 85 % (osk_glass), as the status bar's and
        the taskbar's. The picture stays where it is on the screen while the
        board slides up and down over it, as Windows 11's Mica. Made once per
        wallpaper and screen, then only copied (mica.screen_surface). False
        when there is none (the lock screen's board sets no MICA, the picture
        is still being made): the plain shell_surface strip is drawn instead."""
        where = self.mica() if self.mica is not None else None
        if where is None or self.mica_failed:
            return False
        monitor, screen_top = where
        try:
            import cairo
            from . import mica
            surface = mica.screen_surface(monitor, width, board_h, screen_top,
                                          ready=self.queue_draw, scale=self.get_scale_factor())
        except Exception as e:
            self.mica_failed = True          # once: the plain strip from now on
            log("Mica: %s" % e)
            return False
        if surface is None:
            return False
        cr.save()
        cr.rectangle(0, top, width, board_h)
        cr.clip()
        # The surface's top row is the screen's row SCREEN_TOP; the board is
        # drawn OFFSET lower while it slides, the wallpaper is not: undoing the
        # offset puts it back on whole pixels, so it is a copy, never a resample.
        cr.set_source_surface(surface, 0, top - self.offset)
        cr.get_source().set_filter(cairo.FILTER_FAST)
        cr.paint()
        cr.restore()
        self.paint(cr, self.colour("osk_glass", (0.95, 0.95, 0.96, 0.85)))
        cr.rectangle(0, top, width, board_h)
        cr.fill()
        return True

    def on_draw(self, _w, cr):
        width = self.get_allocated_width()
        key_h, gap, board_w, board_h = self.sizes
        x0, y0, rects = self.geometry(width)
        bar = self.colour("shell_surface", (0.95, 0.95, 0.96, 1))
        key = self.colour("osk_key", (1, 1, 1, 1))
        special = self.colour("osk_key_special", (0.82, 0.83, 0.85, 1))
        down = self.colour("osk_key_down", (0.7, 0.75, 0.9, 1))
        ink = self.colour("theme_fg_color", (0.1, 0.1, 0.1, 1))
        accent = self.colour("shell_accent", (0.15, 0.4, 0.95, 1))
        on_accent = self.colour("shell_on_accent", (1, 1, 1, 1))
        edge = self.colour("osk_edge", (0, 0, 0, 0.12))

        cr.translate(0, self.offset)
        top = self.headroom
        if not self.paint_mica(cr, width, top, board_h):
            self.paint(cr, bar)
            cr.rectangle(0, top, width, board_h)
            cr.fill()
        self.paint(cr, edge)
        cr.rectangle(0, top, width, 1)
        cr.fill()

        held = {p.cell for p in self.presses}
        popup = None
        for r, (ry, rh, cells) in enumerate(rects):
            for c, (cx, cw) in enumerate(cells):
                k = self.rows[r][c]
                x, y = x0 + cx, y0 + ry
                is_down = (r, c) in held
                plain = k.kind in (M.CHAR, M.SPACE)
                if k.kind == M.ENTER:
                    fill = accent
                elif k.kind == M.SHIFT and self.shift.on:
                    fill = accent
                else:
                    fill = key if plain else special
                if is_down and not (k.kind == M.CHAR):
                    fill = down
                self.paint(cr, Gdk.RGBA(0, 0, 0, 0.10))
                self.rounded(cr, x, y + 1.2, cw, rh, 8)
                cr.fill()
                self.paint(cr, down if (is_down and k.kind == M.CHAR) else fill)
                self.rounded(cr, x, y, cw, rh, 8)
                cr.fill()
                on_fill = on_accent if fill is accent else ink
                if k.kind == M.CHAR:
                    self.text(cr, k.shown(self.shift.on), x, y, cw, rh, rh * 0.42, ink)
                    if is_down and M.popup_wanted(cw, rh, self.ppmm_x):
                        popup = (x, y, cw, rh, k.shown(self.shift.on))
                elif k.kind == M.SPACE:
                    pass
                elif k.kind in (M.SHIFT, M.BACKSPACE, M.ENTER):
                    self.glyph(cr, k.kind, x, y, cw, rh, on_fill, filled=(self.shift.state == M.CAPS))
                    if k.kind == M.SHIFT and self.shift.state == M.CAPS:
                        self.paint(cr, on_accent)
                        cr.rectangle(x + cw / 2 - rh * 0.14, y + rh * 0.78, rh * 0.28, 2.2)
                        cr.fill()
                else:
                    self.text(cr, k.shown(), x, y, cw, rh, rh * 0.30, on_fill, bold=True)
        if popup is not None:
            x, y, cw, rh, label = popup
            pw, ph = cw * 1.35, rh * 1.35
            px = min(max(0, x + cw / 2 - pw / 2), width - pw)
            py = y - ph - 6
            self.paint(cr, Gdk.RGBA(0, 0, 0, 0.18))
            self.rounded(cr, px, py + 2, pw, ph, 12)
            cr.fill()
            self.paint(cr, key)
            self.rounded(cr, px, py, pw, ph, 12)
            cr.fill()
            self.text(cr, label, px, py, pw, ph, rh * 0.62, ink)
        if self.on_split is not None:
            self.draw_split_button(cr, width, ink, edge)
        return False

    # ---- the floating keyboard's switch (owner, 2026-12-13) ----
    def split_button(self, width):
        key_h, gap, board_w, _h = self.sizes
        return M.split_button(width, self.headroom, key_h, gap, self.tablet, board_w, self.middle)

    def draw_split_button(self, cr, width, ink, edge):
        """A small round glass button above the board's top-right corner (tablet
        layout) or in the strip beside the top row (desktop layout, clear of
        the taskbar's right end): the screen's frosted wallpaper under the
        keyboard's glass tint, as the strip,
        with a soft shadow and a keyboard picture (two halves: tap to split;
        whole: tap to join)."""
        import math
        cx, cy, r = self.split_button(width)
        self.paint(cr, Gdk.RGBA(0, 0, 0, 0.14))
        cr.arc(cx, cy + 1.5, r + 0.5, 0, 2 * math.pi)
        cr.fill()
        cr.save()
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.clip()
        where = self.mica() if self.mica is not None else None
        drawn = False
        if where is not None and not self.mica_failed:
            try:
                from . import mica
                monitor, screen_top = where
                # this widget's corner on the screen: the strip's top less the clear space, moved by the slide
                drawn = mica.paint_at(cr, self, monitor, 0, screen_top - self.headroom + self.offset)
            except Exception as e:
                log("Mica: %s" % e)
        glass = self.colour("osk_glass", (0.95, 0.95, 0.96, 0.85)) if drawn else \
            self.colour("shell_surface", (0.95, 0.95, 0.96, 1))
        self.paint(cr, glass)
        cr.paint()
        cr.restore()
        self.paint(cr, edge)
        cr.set_line_width(1)
        cr.arc(cx, cy, r - 0.5, 0, 2 * math.pi)
        cr.stroke()
        size = r * 1.5
        self.glyph(cr, SPLIT_GLYPH, cx - size / 2, cy - size / 2, size, size, ink, filled=self.middle > 0)

    def on_split_button(self, x, y):
        """A finger or click at X, Y (widget coordinates) is on the switch."""
        if self.on_split is None:
            return False
        key_h, gap, board_w, _h = self.sizes
        return M.split_button_hit(self.get_allocated_width(), self.headroom, key_h, gap, x, y - self.offset,
                                  self.tablet, board_w, self.middle)

    # ---- fingers ----
    def now(self):
        return time.monotonic()

    def begin(self, ident, x, y):
        if self.on_split_button(x, y):
            self.click.play()
            self.on_split()                  # its picture changes at once: the feedback (no timer)
            return
        cell = self.cell_at(x, y)
        if cell is None:
            return
        press = Press(ident, cell)
        self.presses.append(press)
        key = self.rows[cell[0]][cell[1]]
        self.click.play()                    # the key sound, as the finger goes down (oskclick)
        self.act_on_press(press, key)
        self.queue_draw()

    def act_on_press(self, press, key):
        if key.kind == M.SHIFT:
            self.shift.tap(self.now())
        elif key.kind == M.PAGE:
            self.presses.remove(press)
            self.set_page(key.page)
        elif key.kind == M.BACKSPACE:
            self.send.tap("BackSpace")
            press.repeat_delay = GLib.timeout_add(M.REPEAT_DELAY_MS, self.start_repeat, press)

    def start_repeat(self, press):
        press.repeat_delay = 0
        press.repeat = GLib.timeout_add(M.REPEAT_MS, self.repeat_tick, press)
        return GLib.SOURCE_REMOVE

    def repeat_tick(self, press):
        """One more, while the finger is known to be down: on a busy computer
        the lift comes late, and Backspace took more than was asked."""
        press.repeat = 0
        hold.still_down(lambda: press in self.presses, lambda: (self.send.tap("BackSpace"), self.start_repeat(press)))
        return GLib.SOURCE_REMOVE

    def stop_timers(self, press):
        for attr in ("repeat_delay", "repeat"):
            source = getattr(press, attr)
            if source:
                GLib.source_remove(source)
                setattr(press, attr, 0)

    def cancel_presses(self):
        for p in self.presses:
            self.stop_timers(p)
        self.presses = []

    def move(self, ident, x, y):
        for p in self.presses:
            if p.ident == ident:
                key = self.rows[p.cell[0]][p.cell[1]]
                if key.kind not in (M.CHAR, M.SPACE, M.ENTER):
                    return
                cell = self.cell_at(x, y)
                if cell is not None and cell != p.cell:
                    other = self.rows[cell[0]][cell[1]]
                    if other.kind in (M.CHAR, M.SPACE, M.ENTER):
                        p.cell = cell
                        self.queue_draw()
                return

    def end(self, ident, cancelled=False):
        for p in list(self.presses):
            if p.ident == ident:
                self.stop_timers(p)
                self.presses.remove(p)
                key = self.rows[p.cell[0]][p.cell[1]]
                if not cancelled:
                    self.act_on_release(key)
                self.queue_draw()
                return

    def act_on_release(self, key):
        text = key.types(self.shift.on)
        if text is not None:
            self.send.commit_text(text)
            if key.kind == M.CHAR and self.shift.typed():
                self.queue_draw()
        elif key.kind == M.ENTER:
            self.send.tap("Enter")

    # ---- events: the mouse and touch (touch events replace the pointer's) ----
    def on_button(self, _w, event, down):
        if event.button != 1:
            return False
        device = event.get_source_device()
        if device is not None and device.get_source() == Gdk.InputSource.TOUCHSCREEN:
            return True                     # the touch handler has it
        if down:
            self.begin("pointer", event.x, event.y)
        else:
            self.end("pointer")
        return True

    def on_motion(self, _w, event):
        device = event.get_source_device()
        if device is not None and device.get_source() == Gdk.InputSource.TOUCHSCREEN:
            return True
        self.move("pointer", event.x, event.y)
        return True

    def on_touch(self, _w, event):
        seq = event.sequence
        kind = event.type
        ident = ("touch", id(seq) if seq is None else self.seq_id(seq))
        if kind == Gdk.EventType.TOUCH_BEGIN:
            self.begin(ident, event.x, event.y)
        elif kind == Gdk.EventType.TOUCH_UPDATE:
            self.move(ident, event.x, event.y)
        elif kind == Gdk.EventType.TOUCH_END:
            self.end(ident)
            self.forget_seq(seq)
        elif kind == Gdk.EventType.TOUCH_CANCEL:
            self.end(ident, cancelled=True)
            self.forget_seq(seq)
        return True

    # Gdk.EventSequence wrappers differ per event: number them as they begin.
    # A finger keeps its number until it lifts (2026-12-10: numbering by the
    # place in the list renumbered the fingers after one that lifted, so
    # their lifts did not find their presses and those keys stayed down).
    seqs = None
    next_seq = 0

    def seq_id(self, seq):
        if self.seqs is None:
            self.seqs = []
        for s, n in self.seqs:
            if s == seq:
                return n
        n = self.next_seq
        self.next_seq += 1
        self.seqs.append((seq, n))
        return n

    def forget_seq(self, seq):
        if self.seqs:
            self.seqs = [(s, n) for s, n in self.seqs if s != seq]
        if not self.seqs:
            self.drop_touches()

    def drop_touches(self):
        """No finger is down: a touch press still held (an end that never came)
        is let go without typing."""
        for p in [p for p in self.presses if isinstance(p.ident, tuple) and p.ident[0] == "touch"]:
            self.stop_timers(p)
            self.presses.remove(p)
            self.queue_draw()


class Keyboard:
    """The window, the slide and the show/hide decisions."""

    def __init__(self, send):
        self.send = send
        self.vis = M.Visibility()
        self.win = None
        self.board = None
        self.shown = False
        self.purpose = 0             # the last text field's kind (its page when the board opens)
        self.tick = 0
        self.leaving = False
        self.close_wait = 0          # the pause before the closing slide (CLOSE_WAIT_MS)
        self.split = self.split_wanted()      # the floating keyboard (oskmodel SPLIT_KEY)
        self.watching = False
        self.tablet = self.layout_now()       # the shell's tablet layout (oskmodel.layout_path)
        self.layout_watch = None
        self.told_button = None               # the line last written for the dock (oskmodel.split_button_path)

    # ---- called by the Wayland side ----
    # Owner, 2026-12-10: "since text area focus a bit problematic, dont automate
    # open and close on screen keyboard". A text field's focus no longer opens or
    # closes the board; only the taskbar's keyboard button does (toggle()). A
    # field that takes the focus while the board is up still picks its page
    # (numbers for a number field).
    def activate(self, purpose=0):
        if FRAMELOG:
            log("activate shown=%s leaving=%s win=%s" % (self.shown, self.leaving, self.win is not None))
        self.vis.activate()
        self.field_page(purpose)

    # The page stays as you left it (owner, 2026-12-13: "make 123/symbol mode
    # sticky, dont change to abc mode directly after a key"). A text field
    # tells the input method its kind again after every change it commits;
    # that used to put the board back on the field's first page (letters)
    # after each number or symbol. Now only a field taking the focus
    # (activate) or a field whose kind really changes picks the page.
    def content(self, purpose):
        if purpose != self.purpose:
            self.field_page(purpose)

    def field_page(self, purpose):
        self.purpose = purpose
        if self.board is not None and self.shown and not self.board.presses:
            self.board.set_page(M.page_for(purpose))

    def deactivate(self):
        if FRAMELOG:
            log("deactivate shown=%s" % self.shown)
        self.vis.deactivate()

    def hide_key(self):
        self.vis.hide_key()
        self.hide()

    def toggle(self):
        """The taskbar's keyboard button (SIGUSR2), the only way the board opens
        and closes: close it when it is up, else open it, with or without a text
        field (with none, letters go through the virtual keyboard, oskwl.CharKeys)."""
        if self.shown and not self.leaving:
            self.hide()
            return
        if self.board is not None and not self.shown:
            self.board.reset(M.page_for(self.purpose))
        self.show(self.purpose)

    # ---- window ----
    def to_main_screen(self):
        """The screen it is measured for and the taskbar makes room on; without
        being told, the compositor puts it where the last window was used."""
        from . import screens
        monitor = screens.main_monitor()
        if self.L is not None and monitor is not None and monitor != self.monitor:
            self.monitor = monitor
            self.L.set_monitor(self.win, monitor)

    def monitor_size(self):
        display = Gdk.Display.get_default()
        monitor = None
        try:
            from . import screens
            monitor = screens.main_monitor()
        except Exception:
            monitor = None
        if monitor is None and display is not None:
            monitor = display.get_primary_monitor() or (display.get_monitor(0) if display.get_n_monitors() else None)
        if monitor is None:
            return 1366, 768, 0, 0
        g = monitor.get_geometry()
        mm_w, mm_h = monitor.get_width_mm(), monitor.get_height_mm()
        override = os.environ.get("KITE_OSK_MM", "")          # test hook: "70x150" = the output's size in mm
        if "x" in override:
            try:
                mm_w, mm_h = (int(v) for v in override.split("x", 1))
            except ValueError:
                pass
        return g.width, g.height, mm_w, mm_h

    def plan(self):
        """(sizes, px per mm across or None, middle) for the main screen as it
        is now: one piece, or the floating keyboard's halves with MIDDLE px
        between (oskmodel.split_sizes)."""
        sw, sh, mm_w, mm_h = self.monitor_size()
        ppmm = M.physical(sw, sh, mm_w, mm_h)
        ppmm_x = ppmm[0] if ppmm else None
        if self.split:
            key_h, gap, board_w, board_h, middle = M.split_sizes(sw, sh, mm_w, mm_h)
            return (key_h, gap, board_w, board_h), ppmm_x, middle
        key_h, gap, board_w, board_h = M.board_size(sw, sh, mm_w, mm_h)
        if not self.tablet:
            # the switch sits right of the keys (the taskbar covers the space above):
            # a screen too narrow for that margin gets a slightly narrower board
            room = M.button_room(key_h, gap) - M.side_margin(gap)
            board_w = min(board_w, max(320, sw - 2 * room))
        return (key_h, gap, board_w, board_h), ppmm_x, 0

    # ---- the shell's layout: where the switch goes ----
    @staticmethod
    def layout_now():
        try:
            with open(M.layout_path(os.environ), encoding="utf-8") as f:
                return M.parse_layout(f.read()) == M.TABLET
        except OSError:
            return False

    def follow_layout(self):
        """Watch the file the shell writes (inotify, no timer)."""
        if self.layout_watch is not None:
            return
        try:
            from gi.repository import Gio
            path = M.layout_path(os.environ)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            self.layout_watch = Gio.File.new_for_path(path).monitor_file(Gio.FileMonitorFlags.NONE, None)
            self.layout_watch.connect("changed", lambda *_a: self.set_tablet(self.layout_now()))
        except Exception as e:
            log("layout: %s" % e)

    def tell_button(self):
        """Tell the tablet layout's dock where the switch is (oskmodel.
        split_button_path), so its keyboard button lines up with it: while the
        board is up (or opening) in the tablet layout; removed as it starts to
        close and in the desktop layout. Written only when it changes."""
        line = None
        if self.board is not None and self.shown and not self.leaving and self.tablet \
                and self.board.on_split is not None:
            key_h, gap, _w, _h = self.board.sizes
            line = M.format_split_button(key_h, gap)
        if line == self.told_button:
            return
        self.told_button = line
        path = M.split_button_path(os.environ)
        try:
            if line is None:
                if os.path.exists(path):
                    os.remove(path)
                return
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                f.write(line + "\n")
            os.replace(path + ".tmp", path)
        except OSError as e:
            log("split button: %s" % e)

    def set_tablet(self, on):
        if on == self.tablet:
            return
        self.tablet = on
        if self.board is None:
            return
        self.board.tablet = on
        if self.shown:
            self.apply_sizes(self.plan())
            self.input_region()
        self.board.queue_draw()
        self.tell_button()

    # ---- the floating keyboard (owner, 2026-12-13) ----
    @staticmethod
    def split_wanted():
        try:
            from . import shellconf
            return shellconf.get_bool(M.SPLIT_KEY, False)
        except Exception:
            return False

    def follow_settings(self):
        """Settings > Keyboard > Floating keyboard switches it while the board
        is up too: the shell's shared watch on shell.ini (an inotify watch, no
        timer)."""
        if self.watching:
            return
        try:
            from . import shellconf
            shellconf.watch(self.settings_changed)
            self.watching = True
        except Exception as e:
            log("shell.ini: %s" % e)

    def settings_changed(self, keys):
        if M.SPLIT_KEY in keys:
            self.set_split(self.split_wanted(), save=False)

    def toggle_split(self):
        """The round split/join button above the board: switch, and remember
        it in shell.ini (kite-shell-config, without waiting for it)."""
        self.set_split(not self.split, save=True)

    def set_split(self, on, save=False):
        if on == self.split:
            return
        self.split = on
        if save:
            self.save_split(on)
        if self.board is None:
            return
        plan = self.plan()
        old_h = self.board.sizes[3]
        self.apply_sizes(plan)
        self.prepare_mica()
        self.board.queue_draw()
        self.tell_button()
        if self.shown and not self.leaving and plan[0][3] != old_h:
            self.publish(M.format_line(M.SHOWN, plan[0][3]))     # the taskbar's space follows

    @staticmethod
    def save_split(on):
        from gi.repository import Gio
        try:
            from . import osk
            program = osk.SHELL_CONFIG
        except Exception:
            program = "kite-shell-config"
        try:
            proc = Gio.Subprocess.new([program, "set", "kite-shell", M.SPLIT_KEY, "true" if on else "false"],
                                      Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_SILENCE)
            proc.wait_async(None, None)
        except GLib.Error as e:
            log("%s: %s" % (M.SPLIT_KEY, e.message))

    def build(self):
        gi.require_version("GtkLayerShell", "0.1")
        from gi.repository import GtkLayerShell as L
        win = Gtk.Window(type=Gtk.WindowType.TOPLEVEL, decorated=False, resizable=False,
                         accept_focus=False, focus_on_map=False)
        win.set_title("KiteOS on-screen keyboard")
        win.get_style_context().add_class("kite-osk")
        if L.is_supported():
            L.init_for_window(win)
            L.set_namespace(win, NAMESPACE)
            L.set_layer(win, L.Layer.OVERLAY)
            for edge in (L.Edge.BOTTOM, L.Edge.LEFT, L.Edge.RIGHT):
                L.set_anchor(win, edge, True)
            L.set_keyboard_mode(win, L.KeyboardMode.NONE)
        win.set_app_paintable(True)
        visual = win.get_screen().get_rgba_visual()
        if visual is not None:
            win.set_visual(visual)
        win.connect("delete-event", lambda *_: True)
        self.board = Board(self.send)
        self.board.mica = self.mica_where
        self.board.on_split = self.toggle_split
        self.board.tablet = self.tablet
        self.follow_settings()
        self.follow_layout()
        win.add(self.board)
        self.win = win
        self.L = L if L.is_supported() else None
        if self.L is not None:
            self.L.set_exclusive_zone(win, -1)     # never reserves space: the taskbar carries it (oskmodel)
        self.monitor = None
        win.connect("size-allocate", self.on_size)

    def mica_where(self):
        """(Gdk.Monitor, the strip's top on it) for the board's Mica: the
        screen the window is on (else the main one) and the strip's place
        when the board is all the way up, against the screen's bottom edge."""
        monitor = None
        gdk = self.win.get_window() if self.win is not None else None
        display = Gdk.Display.get_default()
        if gdk is not None and display is not None:
            monitor = display.get_monitor_at_window(gdk)
        if monitor is None:
            try:
                from . import screens
                monitor = screens.main_monitor()
            except Exception:
                monitor = None
        if monitor is None:
            return None
        return monitor, monitor.get_geometry().height - self.board.sizes[3]

    def prepare_mica(self):
        """Work the strip's Mica out before the slide, so its first frame is
        only a copy (the frosted picture itself is made in a thread, once per
        wallpaper and screen size, and shared with the shell's cache)."""
        where = self.mica_where()
        if where is None:
            return
        try:
            from . import mica
            monitor, top = where
            mica.screen_surface(monitor, monitor.get_geometry().width, self.board.sizes[3], top,
                                ready=self.board.queue_draw, scale=self.win.get_scale_factor())
        except Exception as e:
            log("Mica: %s" % e)

    def apply_sizes(self, plan):
        sizes, ppmm_x, middle = plan
        self.board.set_sizes(sizes, ppmm_x, middle)
        self.win.set_size_request(-1, self.board.headroom + sizes[3])

    def settled(self):
        """The slide up has finished: tell the shell, whose taskbar then takes the
        keyboard's space (the keyboard itself never reserves any: zone -1)."""
        if self.shown and not self.leaving:
            self.publish(M.format_line(M.SHOWN, self.board.sizes[3]))

    def publish(self, state):
        """Tell the shell (state file, see oskmodel) that the keyboard is on screen or gone."""
        if FRAMELOG:
            log("state %s" % state)
        path = M.state_path(os.environ)
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(state + "\n")
        except OSError as e:
            log("state file: %s" % e)

    def on_size(self, _w, alloc):
        if self.shown and not self.leaving:
            # the screen turned (portrait, landscape) or changed size while shown:
            # the window's width is the output's width now
            plan = self.plan()
            if plan[0] != self.board.sizes or plan[2] != self.board.middle:
                self.apply_sizes(plan)
                self.publish(M.format_line(M.SHOWN, self.board.sizes[3]))     # the taskbar's space follows
                self.tell_button()
        self.input_region(alloc.width)

    def input_region(self, width=None):
        """Only the board takes touches, and the floating keyboard's round
        switch when it is above it (tablet layout); the rest of the clear space
        lets them through."""
        import cairo
        width = width or self.win.get_allocated_width()
        _k, _g, _bw, board_h = self.board.sizes
        region = cairo.Region(cairo.RectangleInt(0, self.board.headroom, width, board_h))
        bx, by, br = self.board.split_button(width)
        reach = int(br + self.board.sizes[1]) + 1
        region.union(cairo.RectangleInt(int(bx) - reach, max(0, int(by) - reach), 2 * reach, 2 * reach))
        gdk = self.win.get_window()
        if gdk is not None:
            gdk.input_shape_combine_region(region, 0, 0)

    def reduce_motion(self):
        try:
            from . import shellconf
            return shellconf.get_bool("reduce_motion")
        except Exception:
            return False

    def show(self, purpose, fresh=True):
        if self.win is None:
            self.build()
        if self.shown and not self.leaving:
            return
        self.cancel_close_wait()             # opened again before the closing slide began
        self.tablet = self.layout_now()
        self.board.tablet = self.tablet
        self.to_main_screen()
        plan = self.plan()
        sizes = plan[0]
        self.apply_sizes(plan)
        self.prepare_mica()
        self.board.set_page(M.page_for(purpose))
        total = self.board.headroom + sizes[3]
        self.leaving = False
        if not self.shown:
            self.board.offset = 0 if self.reduce_motion() else float(total)
            self.shown = True
            self.board.click.prepare()           # wake the sound path for the key sound (oskclick)
            self.win.show_all()
        self.tell_button()
        self.slide(0.0, then=self.settled, phase=M.OPENING)

    def warm(self):
        """Map the window once, invisibly (the board is drawn off-screen), a moment after
        start-up and unmap it again. A layer-shell window that is mapped for the first
        time by a text field's focus does not always get its first frame; one that has
        been mapped before does."""
        if self.win is not None:
            return
        self.build()
        self.to_main_screen()
        plan = self.plan()
        self.apply_sizes(plan)
        self.board.offset = float(self.board.headroom + plan[0][3])
        self.win.show_all()
        self.prepare_mica()
        GLib.timeout_add(WARM_MS, self.unwarm)

    def unwarm(self):
        if not self.shown:
            self.win.hide()
        return GLib.SOURCE_REMOVE

    def hide(self):
        if not self.shown or self.leaving:
            return
        self.board.cancel_presses()
        total = float(self.board.headroom + self.board.sizes[3])
        self.leaving = True
        self.tell_button()                   # the dock's button goes back to its own line
        if self.reduce_motion():
            self.slide(total, then=self.unmap, phase=M.CLOSING)
            return
        # The windows first: CLOSING now gives the taskbar's room back (oskmodel.
        # taskbar_zone), with the slide starting CLOSE_WAIT_MS from now, so the
        # taskbar holds its place until then; the board slides when the wait is over.
        start = GLib.get_monotonic_time() + CLOSE_WAIT_MS * 1000
        self.announce_slide(M.CLOSING, self.board.offset, total, start)

        def go():
            self.close_wait = 0
            self.slide(total, then=self.unmap, phase=M.CLOSING)
            return GLib.SOURCE_REMOVE
        self.close_wait = GLib.timeout_add(CLOSE_WAIT_MS, go)

    def cancel_close_wait(self):
        if self.close_wait:
            GLib.source_remove(self.close_wait)
            self.close_wait = 0

    def unmap(self):
        self.board.click.close()             # the key sound's player goes with the board
        self.publish(M.HIDDEN)
        self.win.hide()
        self.shown = False
        self.leaving = False
        self.tell_button()
        self.board.offset = 0.0

    def announce_slide(self, phase, start, target, t0):
        """Tell the shell how the slide runs, so that its taskbar moves with it (oskmodel)."""
        ms = 0 if self.reduce_motion() else SLIDE_MS * SLOW
        self.publish(M.format_line(phase, self.board.sizes[3], start, target, ms, t0))

    def slide(self, target, then=None, phase=None):
        if self.tick:
            self.board.remove_tick_callback(self.tick)
            self.tick = 0
        start = self.board.offset
        if self.reduce_motion() or start == target:
            self.board.offset = target
            self.board.queue_draw()
            if phase:
                self.announce_slide(phase, target, target, GLib.get_monotonic_time())
            if then:
                then()
            return
        t0 = [None]

        def step(widget, clock):
            now = clock.get_frame_time()
            if t0[0] is None:
                t0[0] = now
                if phase:
                    self.announce_slide(phase, start, target, GLib.get_monotonic_time())
            t = (now - t0[0]) / 1000.0 / (SLIDE_MS * SLOW)
            self.board.offset = start + (target - start) * ease_out(t)
            if FRAMELOG:
                log("frame %.1f ms offset %.1f" % ((now - t0[0]) / 1000.0, self.board.offset))
            widget.queue_draw()
            if t >= 1.0:
                self.board.offset = target
                self.tick = 0
                if then:
                    then()
                return GLib.SOURCE_REMOVE
            return GLib.SOURCE_CONTINUE
        self.tick = self.board.add_tick_callback(step)


def load_styles():
    """shell.css (the colour names), osk.css and the mode's dark sheets."""
    from . import app
    app.load_styles(("shell.css", "osk.css"))
    app.follow_theme()


def run():
    """Connect to the compositor (waiting a few seconds for the input-method
    plug-in to be loaded), then serve until the connection or SIGTERM ends it."""
    from . import oskwl
    load_styles()
    loop = GLib.MainLoop()
    waiting = []                         # events that came before the grace period ended
    ready = [False]

    def later(call):
        if ready[0]:
            GLib.idle_add(lambda: call() and False)
        else:
            waiting.append(call)

    def grace_over():
        keyboard.warm()                  # the window is mapped once, invisibly; events wait for that
        GLib.timeout_add(WARM_MS + 100, flush)
        return GLib.SOURCE_REMOVE

    def flush():
        ready[0] = True
        for call in waiting:
            call()
        del waiting[:]
        return GLib.SOURCE_REMOVE
    GLib.timeout_add(STARTUP_GRACE_MS, grace_over)
    relay = Relay()
    keyboard = Keyboard(relay)           # made first: a field that is already focused activates while connecting
    client = None
    for attempt in range(RETRY_TIMES):
        try:
            # A field that is already focused activates while connecting. Showing the window
            # that early leaves it unmapped for good (the first frame never comes), so events
            # wait until the main loop has run for STARTUP_GRACE_MS, in their order.
            client = oskwl.ImeClient(
                lambda h, p: later(lambda: keyboard.activate(p)),
                lambda: later(keyboard.deactivate))
            break
        except oskwl.Unavailable as e:
            if attempt == RETRY_TIMES - 1:
                log("cannot start: %s" % e)
                return 3
            time.sleep(RETRY_MS / 1000.0)
    relay.target = client
    client.on_content = lambda hint, purpose: keyboard.content(purpose)
    # A key on a physical keyboard (seen through the keyboard grab) hides the board
    # (owner, 2026-12-10: "type on physical keyboard will automatically close the osk").
    client.on_physical_key = keyboard.hide_key

    def readable(_fd, _cond):
        if not client.dispatch():
            log("the compositor went away")
            loop.quit()
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE
    GLib.unix_fd_add_full(GLib.PRIORITY_DEFAULT, client.fd, GLib.IOCondition.IN | GLib.IOCondition.HUP
                          | GLib.IOCondition.ERR, readable)
    import signal
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        GLib.unix_signal_add(GLib.PRIORITY_HIGH, sig, lambda: loop.quit() or GLib.SOURCE_REMOVE)
    # The taskbar's Hide button (kiteshell/panel.py) sends SIGUSR1: an event, nothing polls.
    # Both go through later() (an idle call once the start-up grace is over),
    # never straight from the signal's callback: mapping the layer-shell window
    # (show_all) from inside it blocked kite-osk for good (2026-12-10: the
    # taskbar's button then did nothing, and the next shell restart could not
    # bind the input method beside the stuck one).
    GLib.unix_signal_add(GLib.PRIORITY_HIGH, signal.SIGUSR1,
                         lambda: (later(keyboard.hide_key), GLib.SOURCE_CONTINUE)[1])
    # Its keyboard button (open or close, 2026-12-10) sends SIGUSR2.
    GLib.unix_signal_add(GLib.PRIORITY_HIGH, signal.SIGUSR2,
                         lambda: (later(keyboard.toggle), GLib.SOURCE_CONTINUE)[1])
    type_watch = watch_type_requests(client)           # the emoji picker's text (kiteshell/insert.py)
    log("ready")
    loop.run()
    keyboard.publish(M.HIDDEN)
    keyboard.shown = False
    keyboard.tell_button()                   # nothing left for the dock to line up with
    if type_watch is not None:
        type_watch.cancel()
    client.close()
    return 0


def watch_type_requests(client):
    """Type what the shell writes to oskmodel.type_path (the emoji picker,
    2026-12-19): this process holds the input method, so the text goes into
    the field with the focus through commit_string (or as keys where there is
    no field). One inotify watch on the runtime folder kite-osk already
    watches (osk-layout); woken only by a write there."""
    from gi.repository import Gio
    path = M.type_path(os.environ)
    try:
        os.unlink(path)                       # a request from before this start is not typed
    except OSError:
        pass

    def changed(_m, _f, _o, event):
        if event not in (Gio.FileMonitorEvent.CHANGES_DONE_HINT, Gio.FileMonitorEvent.CREATED,
                         Gio.FileMonitorEvent.MOVED_IN, Gio.FileMonitorEvent.RENAMED):
            return
        try:
            with open(path, encoding="utf-8") as f:
                text = M.parse_type_request(f.read(), time.time())
            os.unlink(path)
        except (OSError, UnicodeDecodeError):
            return
        if text:
            client.commit_text(text)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        watch = Gio.File.new_for_path(path).monitor_file(Gio.FileMonitorFlags.NONE, None)
    except Exception as e:
        log("typing requests: %s" % e)
        return None
    watch.connect("changed", changed)
    return watch


def main(argv):
    if any(a in ("-h", "--help") for a in argv[1:]):
        print(__doc__.strip())
        return 0
    return run()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
