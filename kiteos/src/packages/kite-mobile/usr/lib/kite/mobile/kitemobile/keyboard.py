"""The phone's keyboard, drawn once for every place that needs it.

    Keys(send)                  the board: a widget for one screen's width. SEND
                                takes what is typed: commit_text(text),
                                tap("BackSpace" | "Enter" | "Left" | "Right" | ...)
    EntryKeyboard(entry)        the board on the lock screen and at first start,
                                which run outside the session's input method: it
                                slides up inside the window and types into ENTRY
    kite-mobile-keyboard        the session's: osk.py

Keys: a touch means the nearest, likeliest key (keymodel.py); the letter goes
out when the finger lifts, or as soon as a second finger comes down, so fast
typing with two thumbs loses nothing; a finger may slide to another key
first. The pressed key shows above the finger. Held: a digit, accents. A
slide along the space bar moves the cursor; Backspace repeats, faster after
a while. The strip over the keys has Paste, the arrows and Away, and while one
writes the words of typist.py; pulled down, the board goes.

Cost: the board is drawn into one picture when its page, Shift or the colours
change; a press copies that and draws one key and its picture above. Nothing
runs while no finger is down.
"""
import math
import os
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("PangoCairo", "1.0")
import cairo  # noqa: E402
import kiteui  # noqa: E402
from gi.repository import Gdk, GLib, Gtk, Pango, PangoCairo  # noqa: E402

from . import glass, hold, keymodel as K, metrics  # noqa: E402

TELL = bool(os.environ.get("KITE_KEYBOARD_LOG"))        # for tests; never what is typed
HOLD_MS, REPEAT_AFTER_MS, REPEAT_MS, FAST_MS = 380, 420, 60, 30
AWAY_PX = 40                    # pulled down this far from a key it is no key any more
CURSOR_PX = 10                  # along the space bar for one step of the cursor
SYMBOLS = {K.SHIFT: "kite-osk-shift-symbolic", "locked": "kite-osk-shift-lock-symbolic", K.BACK: "kite-osk-backspace-symbolic",
           K.ENTER: "kite-osk-enter-symbolic"}
TOOLS = (("paste", "edit-paste-symbolic", "Paste"), ("Left", "go-previous-symbolic", "Cursor left"),
         ("Right", "go-next-symbolic", "Cursor right"), ("away", "pan-down-symbolic", "Put the keyboard away"))


def chosen_layouts():
    """"de,us": Settings > Keyboard's list for whoever is signed in, else the phone's own (as kite-shell-config takes it)."""
    config = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    for path, section, key in ((os.path.join(config, "kite", "shell.ini"), "[input]", "xkb_layout"), ("/etc/default/keyboard", "", "XKBLAYOUT")):
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                inside = not section
                for line in f:
                    line = line.strip()
                    if section and line.startswith("["):
                        inside = line == section
                    name, sign, value = line.partition("=")
                    if inside and sign and name.strip() == key:
                        return value.strip().strip("\"'")
        except OSError:
            continue
    return ""


class _Finger:
    def __init__(self, spot, x, y):
        self.spot = spot                        # (row, column), or a tool's name
        self.x, self.y, self.x0, self.y0 = x, y, x, y
        self.timer = 0
        self.word = None                        # the word of the strip it came down on
        self.more = None                        # the row of other letters: (letters, chosen)
        self.steps = 0                          # the cursor's, along the space bar
        self.done = False
        self.pulled = False                     # down, with the whole keyboard


class Keys(Gtk.DrawingArea):
    """See above. ON_AWAY() when the person puts it away with the strip's
    button, ON_PULL() when a finger pulls it down (None: ON_AWAY)."""

    def __init__(self, send, on_away=None, on_pull=None, ground=True):
        super().__init__()
        self.send, self.on_away, self.on_pull, self.ground = send, on_away, on_pull, ground
        self.on_height = None                   # told when the board gets lower or higher
        self.purpose, self.hints, self.action = K.NORMAL, 0, ""
        self.page = K.LETTERS
        self.letters = K.letters_for(chosen_layouts())
        self.shift = K.Shift()
        self.last = ""                          # the letter before, for the likelier key
        self.fingers = {}
        self.board, self.wide = None, 0
        self.picture, self.stamp = None, None
        self.symbols = {}
        self.words, self.offers, self.thinking = None, [], 0        # typist.Typist, what the strip says, its turn
        self.pictures, self.group, self.sheet, self.used = {}, "", 0, []
        self.keep_used = None                   # told of a picture that was typed
        self.low = False                        # the screen lies on its side
        self.column = K.SIDE                    # how wide what stands at the keys' right is then
        self.set_size_request(-1, K.height())
        self.connect("realize", lambda *_: self.turned())
        self.connect("size-allocate", lambda *_: self.turned())
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK |
                        Gdk.EventMask.BUTTON1_MOTION_MASK | Gdk.EventMask.TOUCH_MASK)
        self.connect("draw", self._draw)
        self.connect("touch-event", self._touch)
        self.connect("button-press-event", self._button)
        self.connect("button-release-event", self._button)
        self.connect("motion-notify-event", self._moved_mouse)
        self.connect("style-updated", lambda *_: self._changed())
        self.connect("unmap", lambda *_: self.let_go())
        self.get_accessible().set_name("Keyboard")

    def turned(self):
        """Lower rows on a screen that lies on its side."""
        window = self.get_window()
        if window is None:
            return
        low = self.get_display().get_monitor_at_window(window).get_geometry().height < K.LOW_SCREEN
        if low != self.low:
            self.low = low
            self._changed()
            if self.words is not None:
                self.words.field(self.purpose, self.hints, False, self.action == "Search")
            GLib.idle_add(self._as_high)

    def _as_high(self):
        self.set_size_request(-1, K.height(self.low))
        if self.on_height:
            self.on_height(K.height(self.low))
        return False

    # -- what the field wants
    def set_field(self, purpose=K.NORMAL, hints=0, action="", fresh=True, since=None):
        """The field's PURPOSE and HINTS; ACTION is what Enter does ("Search",
        "Next", "" for a sign). FRESH: another field, so its first page. SINCE: when it got the focus."""
        same = (purpose, action) == (self.purpose, self.action)
        self.purpose, self.hints, self.action = purpose, hints, action
        if fresh:
            self.last = ""
            self.shift = K.Shift()
            letters = K.letters_for(chosen_layouts())       # Settings may have another one by now
            same, self.letters = same and letters == self.letters, letters
        if K.secret(purpose, hints):
            self.last = None
        elif self.last is None:
            self.last = ""
        if fresh or not same:
            self.page = K.first_page(purpose)
            self._changed()
        if self.words is not None:
            self.words.field(purpose, hints, fresh, action == "Search", since)
            if self.low and self.column != self._side():        # the column at the keys' right has words now, or none any more
                self._changed()
            self._think()

    def set_before(self, text, behind="", marked=False):
        """The text before the cursor (None: the app does not say), BEHIND it, and whether something is MARKED."""
        if self.words is not None:
            self.words.said(text, behind, marked)
            self._think()
        was = self.shift.on
        self.shift.suggest(K.starts_sentence(text, self.purpose, self.hints))
        if self.last is not None:
            self.last = text[-1] if text else ""
        if was != self.shift.on:
            self._changed()

    def _changed(self):
        self.board = None
        self.queue_draw()

    # -- the words over the keys
    def _side(self):
        """How wide the column at the right is, on a screen that lies on its side. It stays so for the whole field: no key moves
        because a word is offered, nor while nobody has said yet what the field is for."""
        return K.WORDS_SIDE if self.words is not None and (self.words.on or self.words.unsure) else K.SIDE

    def _think(self):
        """After the letter is out: what the strip offers."""
        if self.words is not None and not self.thinking:
            self.thinking = GLib.idle_add(self._thought)

    def _thought(self):
        self.thinking = 0
        offers = [] if self.page == K.EMOJI else self.words.offers()
        if offers != self.offers and not any(f.word for f in self.fingers.values()):    # not under a finger
            self.offers = offers
            self._redraw_strip()
        return False

    def _moves(self):
        """The cursor goes somewhere, or the words go to somebody."""
        if self.words is not None:
            self.words.moved()
            self._think()

    def _backspace(self):
        answer = self.words.backspace() if self.words is not None else None
        if answer is None:
            self.send.tap("BackSpace")
        else:
            self.send.replace(*answer)
        self._think()

    # -- the page of pictures
    def set_pictures(self, pictures, used, keep_used):
        """PICTURES: {group: [emoji]}; USED: those used last; KEEP_USED(list) keeps them."""
        self.pictures, self.used, self.keep_used = pictures, list(used), keep_used

    def _groups(self):
        return [(K.RECENT, "document-open-recent-symbolic"), *((name, many[0]) for name, many in self.pictures.items())]

    def _picture_rows(self):
        many = self.used if self.group == K.RECENT else self.pictures.get(self.group, [])
        self.sheet = max(0, min(self.sheet, K.emoji_pages(many) - 1))
        return K.emoji_layout(list(many), self.sheet, self._groups())

    def _turn(self, by):
        """Another page; past the last one of a group the next group."""
        names = [name for name, _label in self._groups()]
        many = self.used if self.group == K.RECENT else self.pictures.get(self.group, [])
        sheet = self.sheet + by
        if 0 <= sheet < K.emoji_pages(many):
            self.sheet = sheet
        else:
            at = names.index(self.group) + by
            if not 0 <= at < len(names):
                return
            self.group = names[at]
            self.sheet = 0 if by > 0 else K.emoji_pages(self.used if self.group == K.RECENT else self.pictures[self.group]) - 1
        self._changed()

    # -- colours, symbols, words
    def _colour(self, name, light, dark):
        found, c = self.get_style_context().lookup_color(name)
        return (c.red, c.green, c.blue, c.alpha) if found else (dark if self._dark() else light)

    @staticmethod
    def _dark():
        import kitetheme
        return kitetheme.is_dark()

    def _symbol(self, name, size, colour, scale):
        key = (name, size, colour, scale)
        if key not in self.symbols:
            info = Gtk.IconTheme.get_default().lookup_icon_for_scale(name, size, scale, Gtk.IconLookupFlags.FORCE_SIZE)
            picture = None
            if info is not None:
                try:
                    pixbuf = info.load_symbolic(Gdk.RGBA(*colour), None, None, None)[0]
                    picture = Gdk.cairo_surface_create_from_pixbuf(pixbuf, scale, None)
                except GLib.Error as e:
                    print("kitemobile: %s: %s" % (name, e.message), flush=True)
            self.symbols[key] = picture
        return self.symbols[key]

    def _words(self, cr, text, box, px, colour, weight=Pango.Weight.NORMAL, at=(0.5, 0.5), room=None):
        """Draws TEXT in BOX; nothing, and False, when it is wider than ROOM."""
        layout = self.create_pango_layout(text)
        layout.set_font_description(self._font(px, weight))
        width, height = layout.get_pixel_size()
        if room is not None and width > room:
            return False
        x, y, w, h = box
        cr.set_source_rgba(*colour)
        cr.move_to(x + (w - width) * at[0], y + (h - height) * at[1])
        PangoCairo.show_layout(cr, layout)
        return True

    def _icon(self, cr, name, box, size, colour):
        picture = self._symbol(name, size, colour, self.get_scale_factor())
        if picture is not None:
            x, y, w, h = box
            cr.set_source_surface(picture, round(x + (w - size) / 2.0), round(y + (h - size) / 2.0))
            cr.paint()

    # -- the picture of the whole board
    def _lay(self, width):
        self.wide = width
        if self.page == K.EMOJI and not self.pictures:
            self.page = K.LETTERS
        rows = self._picture_rows() if self.page == K.EMOJI else K.layout(self.page, self.purpose, self.letters)
        if not self.pictures:                       # no pictures here (the lock screen, a first start): the space bar has their place
            rows = K.without_pictures(rows)
        self.column = self._side()                  # as the keys lie now, for all that is asked about them
        self.board = K.places(rows, width, self.low, self.column)
        self.picture = None
        if self.words is not None:
            self.words.keys_at({k.text: (x + w / 2.0, y + h / 2.0) for line in self.board for k, x, y, w, h in line
                                if k.kind == K.CHAR and k.text.isalpha()} if self.page == K.LETTERS else {})

    def _tool_boxes(self):
        """(name, icon, words, box) of all in the strip; a word's name is "offer 0" and so on, and it has no icon."""
        tools = list(zip(TOOLS, K.tool_places(len(TOOLS), self.wide, self.low, self.column)))
        if self.page == K.EMOJI and not self.low:
            tools = tools[-1:]
        elif self.offers and self.low:                      # one under the other in the order of the strip
            for i, (_tool, box) in enumerate(tools[:min(len(self.offers), len(tools) - 1)]):
                yield "offer %d" % i, None, self.offers[i][0], box
            tools = tools[-1:]
        elif self.offers:
            paste = not self.words.word                     # between two words something may be pasted
            tools = [*(tools[:1] if paste else []), tools[-1]]
            left = K.GAP + 48 if paste else K.GAP
            for i, box in enumerate(K.offer_places([self._wide(w, k) for w, k in self.offers], self.wide, left)):
                yield "offer %d" % i, None, self.offers[i][0], box
        for (name, icon, words), box in tools:
            yield name, icon, words, box

    @staticmethod
    def _said(word, kind):
        return "“%s”" % word if kind == "typed" else word

    def _wide(self, word, kind):
        layout = self.create_pango_layout(self._said(word, kind))
        layout.set_font_description(self._font(16, Pango.Weight.MEDIUM if kind == "sure" else Pango.Weight.NORMAL))
        return layout.get_pixel_size()[0]

    @staticmethod
    def _font(px, weight):
        font = Pango.FontDescription("Inter")
        font.set_absolute_size(px * Pango.SCALE)
        font.set_weight(weight)
        return font

    def _ground(self, box):
        """What lies under a word: as high as a key beside it, in the strip with some room round it."""
        x, y, w, h = box
        return box if self.low else (x + 4, y + 6, w - 8, h - 8)

    def _paint_strip(self, cr):
        ink = self._colour("theme_fg_color", (0, 0, 0, 0.87), (1, 1, 1, 1))
        line = None
        for name, icon, words, box in self._tool_boxes():
            if icon:
                self._icon(cr, icon, box, metrics.MINOR, (*ink[:3], 0.75))
                continue
            x, y, w, h = box
            kind = self.offers[int(name[6:])][1]
            if kind == "sure":                      # what the space will put there lies on a key's ground
                glass.outline(cr, *self._ground(box), metrics.ROUND_INNER, metrics.ROUND_INNER)
                cr.set_source_rgba(*((1, 1, 1, 0.14) if self._dark() else self._colour("kite_surface", (1, 1, 1, 1), (0.17, 0.17, 0.17, 1))))
                cr.fill()
            elif line == "word" and not self.low:
                cr.rectangle(round(x), y + 16, 1, h - 28)
                cr.set_source_rgba(*ink[:3], 0.18)
                cr.fill()
            line = kind if kind == "word" else None
            size = min(16, 16 * (w - 24) / max(1.0, self._wide(words, kind)))       # a long one in the column is written smaller
            self._words(cr, self._said(words, kind), (x, y + (0 if self.low else 2), w, h), size, ink, Pango.Weight.MEDIUM if kind == "sure" else Pango.Weight.NORMAL)
        if self.page == K.EMOJI and not self.low:
            many = K.emoji_pages(self.used if self.group == K.RECENT else self.pictures.get(self.group, []))
            if self.group == K.RECENT and not self.used:
                self._words(cr, "What you use will be here", (0, 0, self.wide, K.STRIP), 13, (*ink[:3], 0.75))
            for i in range(many if many > 1 else 0):
                cr.arc(self.wide / 2.0 + (i - (many - 1) / 2.0) * 12, K.STRIP / 2.0, 3, 0, 2 * math.pi)
                cr.set_source_rgba(*ink[:3], 0.8 if i == self.sheet else 0.25)
                cr.fill()

    def _paint_key(self, cr, key, x, y, w, h, down=False):
        dark = self._dark()
        if key.kind == K.GAP_KEY:
            return
        if self.page == K.EMOJI and key.kind == K.CHAR or key.kind == K.PAGE and key.page == K.EMOJI and self.page == K.EMOJI:
            self._paint_picture(cr, key, x, y, w, h, down)
            return
        ink = self._colour("theme_fg_color", (0, 0, 0, 0.87), (1, 1, 1, 1))
        fill = self._colour("kite_surface", (1, 1, 1, 1), (0.17, 0.17, 0.17, 1))
        words = ink
        if key.kind == K.ENTER or (key.kind == K.SHIFT and self.shift.on):
            fill = self._colour("kite_accent", (0.16, 0.44, 0.92, 1), (0.45, 0.64, 0.97, 1))
            words = self._colour("kite_on_accent", (1, 1, 1, 1), (0, 0, 0, 1))
        elif key.kind not in (K.CHAR, K.SPACE):
            fill = (1, 1, 1, 0.06) if dark else (*[v * 0.80 for v in fill[:3]], 0.55)
        elif dark:
            fill = (1, 1, 1, 0.14)
        round_ = metrics.ROUND_INNER if self.page != K.PAD else metrics.ROUND
        glass.outline(cr, x, y, w, h, round_, round_)
        cr.set_source_rgba(*fill)
        cr.fill()
        if down:
            glass.outline(cr, x, y, w, h, round_, round_)
            cr.set_source_rgba(*ink[:3], 0.14)
            cr.fill()
        box = (x, y, w, h)
        if key.kind == K.CHAR:
            big = 24 if self.page == K.PAD else 22
            digit = bool(key.more) and key.more[0].isdigit()
            self._words(cr, key.types(self.shift.on), (x, y + (metrics.HAIR if digit else 0), w, h), big, words)
            if digit:                               # over the letter, in the corner
                self._words(cr, key.more[0], (x, y, w - 3, h), 12, (*ink[:3], 0.62), at=(1.0, 0.0))
        elif key.kind in (K.SHIFT, K.BACK):
            name = SYMBOLS["locked"] if key.kind == K.SHIFT and self.shift.state == K.Shift.LOCKED else SYMBOLS[key.kind]
            self._icon(cr, name, box, metrics.ICON, words)
        elif key.kind == K.ENTER:
            if self.action == "Search":
                self._icon(cr, "edit-find-symbolic", box, metrics.ICON, words)
            elif self.action:                   # a word that does not fit ("Rename") is Done
                fits = self._words(cr, self.action, box, 14, words, Pango.Weight.MEDIUM, room=w - metrics.SMALL)
                if not fits:
                    self._words(cr, "Done", box, 14, words, Pango.Weight.MEDIUM)
            else:
                self._icon(cr, SYMBOLS[K.ENTER], box, metrics.ICON, words)
        elif key.kind == K.PAGE and key.page == K.EMOJI:
            self._icon(cr, "face-smile-symbolic", box, metrics.ICON, words)
        elif key.kind != K.SPACE:
            self._words(cr, key.label, box, 14, words, Pango.Weight.MEDIUM)

    def _paint_picture(self, cr, key, x, y, w, h, down):
        """A picture stands on the board itself, without a key; the group that shows has a ground."""
        ink = self._colour("theme_fg_color", (0, 0, 0, 0.87), (1, 1, 1, 1))
        if down or key.kind == K.PAGE and key.text == self.group:
            glass.outline(cr, x, y, w, h, metrics.ROUND_INNER, metrics.ROUND_INNER)
            cr.set_source_rgba(*ink[:3], 0.14)
            cr.fill()
        if key.kind == K.CHAR:
            self._words(cr, key.text, (x, y, w, h), 28, ink)
        elif key.text == K.RECENT:
            self._icon(cr, key.label, (x, y, w, h), metrics.MINOR, (*ink[:3], 0.75))
        else:
            self._words(cr, key.label, (x, y, w, h), 18, ink)

    def _make(self, height):
        began = time.monotonic()
        scale = self.get_scale_factor()
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, self.wide * scale, height * scale)
        surface.set_device_scale(scale, scale)
        cr = cairo.Context(surface)
        if self.ground:
            glass.paint(self, cr, _GROUND)
        for line in self.board:
            for key, x, y, w, h in line:
                self._paint_key(cr, key, x, y, w, h)
        surface.flush()
        self.picture = surface
        if TELL:
            print("kite-mobile-keyboard: drawn in %d ms" % ((time.monotonic() - began) * 1000), flush=True)

    def _draw(self, _widget, cr):
        width, height = self.get_allocated_width(), self.get_allocated_height()
        stamp = (glass._state["stamp"], self._dark(), self.get_scale_factor())
        if self.board is None or width != self.wide:
            self._lay(width)
        if self.picture is None or stamp != self.stamp:
            self.stamp = stamp
            self._make(height)
        cr.set_source_surface(self.picture, 0, 0)
        cr.paint()
        clipped, clip = Gdk.cairo_get_clip_rectangle(cr)
        if self.low or not clipped or clip.y < K.STRIP:
            self._paint_strip(cr)
        for finger in self.fingers.values():
            if finger.done or finger.spot is None:
                continue
            if isinstance(finger.spot, str):
                box = next((b for n, _i, _w, b in self._tool_boxes() if n == finger.spot), None)
                if box is None:                 # the strip has changed meanwhile
                    continue
                if finger.word:
                    glass.outline(cr, *self._ground(box), metrics.ROUND_INNER, metrics.ROUND_INNER)
                    cr.set_source_rgba(*self._colour("theme_fg_color", (0, 0, 0, 1), (1, 1, 1, 1))[:3], 0.12)
                    cr.fill()
                    continue
                cr.arc(box[0] + box[2] / 2, box[1] + box[3] / 2, min(20, box[3] / 2), 0, 2 * math.pi)
                cr.set_source_rgba(*self._colour("theme_fg_color", (0, 0, 0, 1), (1, 1, 1, 1))[:3], 0.12)
                cr.fill()
                continue
            key, x, y, w, h = self.board[finger.spot[0]][finger.spot[1]]
            self._paint_key(cr, key, x, y, w, h, down=True)
        for finger in self.fingers.values():
            if not finger.done and isinstance(finger.spot, tuple):
                self._draw_above(cr, finger)
        return False

    def _draw_above(self, cr, finger):
        """The pressed key's picture over the finger, or the other letters."""
        key, x, y, w, _h = self.board[finger.spot[0]][finger.spot[1]]
        if finger.more is None:
            if key.kind != K.CHAR or self.page == K.PAD:
                return
            self._bubble(cr, self._above(x, y, w, metrics.TARGET), [key.types(self.shift.on)], None)
            return
        letters, chosen = finger.more
        self._bubble(cr, self._more_box(finger), letters, chosen)

    def _above(self, x, y, w, wide):
        left = min(max(K.GAP / 2, x + w / 2 - wide / 2), self.wide - wide - K.GAP / 2)
        return left, max(2, y - metrics.TARGET - 2), wide, metrics.TARGET

    def _more_box(self, finger):
        _key, x, y, w, _h = self.board[finger.spot[0]][finger.spot[1]]
        return self._above(x, y, w, max(metrics.TARGET, 36 * len(finger.more[0]) + 8))

    def _bubble(self, cr, box, letters, chosen):
        x, y, w, h = box
        ink = self._colour("theme_fg_color", (0, 0, 0, 0.87), (1, 1, 1, 1))
        fill = (0.27, 0.27, 0.27, 1) if self._dark() else self._colour("kite_surface", (1, 1, 1, 1), (1, 1, 1, 1))
        for grow, alpha in ((3, 0.05), (2, 0.07), (1, 0.10)):
            glass.outline(cr, x - grow, y - grow + 1, w + 2 * grow, h + 2 * grow, metrics.ROUND + grow, metrics.ROUND + grow)
            cr.set_source_rgba(0, 0, 0, alpha)
            cr.fill()
        glass.outline(cr, x, y, w, h, metrics.ROUND, metrics.ROUND)
        cr.set_source_rgba(*fill)
        cr.fill()
        each = (w - 8) / len(letters)
        for i, letter in enumerate(letters):
            cell = (x + 4 + i * each, y, each, h)
            colour = ink
            if i == chosen:
                glass.outline(cr, cell[0], y + 4, each, h - 8, metrics.ROUND_INNER, metrics.ROUND_INNER)
                cr.set_source_rgba(*self._colour("kite_accent", (0.16, 0.44, 0.92, 1), (0.45, 0.64, 0.97, 1)))
                cr.fill()
                colour = self._colour("kite_on_accent", (1, 1, 1, 1), (0, 0, 0, 1))
            self._words(cr, letter, cell, 28 if chosen is None else 22, colour)

    def _redraw(self, finger):
        """Only the row of the key and the one over it."""
        if self.board is None:                  # another page or Shift: all of it is drawn anew
            self.queue_draw()
        elif isinstance(finger.spot, tuple):
            _key, _x, y, _w, h = self.board[finger.spot[0]][finger.spot[1]]
            self.queue_draw_area(0, max(0, int(y) - metrics.TARGET - 6), self.wide, int(h) + metrics.TARGET + 10)
        else:
            self._redraw_strip()

    def _redraw_strip(self):
        if self.low:
            self.queue_draw_area(max(0, self.wide - self.column), 0, max(self.wide, 1), K.height(True))
        else:
            self.queue_draw_area(0, 0, max(self.wide, 1), K.STRIP)

    # -- fingers
    def _touch(self, _widget, event):
        kind, ident = event.type, self._ident(event.get_event_sequence())
        if kind == Gdk.EventType.TOUCH_BEGIN:
            self.down(ident, event.x, event.y)
        elif kind == Gdk.EventType.TOUCH_UPDATE:
            self.move(ident, event.x, event.y)
        elif kind == Gdk.EventType.TOUCH_END:
            self.up(ident)
        else:
            self.drop(ident)
        return True

    @staticmethod
    def _ident(sequence):
        """A number that stays the same for one finger (PyGObject wraps the
        sequence anew for each event; its text has the pointer)."""
        return hash(sequence) if sequence is not None else 0

    def _button(self, _widget, event):
        if event.get_source_device() is not None and event.get_source_device().get_source() == Gdk.InputSource.TOUCHSCREEN:
            return True
        if event.type == Gdk.EventType.BUTTON_PRESS and event.button == 1:
            self.down("mouse", event.x, event.y)
        elif event.type == Gdk.EventType.BUTTON_RELEASE:
            self.up("mouse")
        return True

    def _moved_mouse(self, _widget, event):
        self.move("mouse", event.x, event.y)
        return True

    def _key(self, finger):
        return self.board[finger.spot[0]][finger.spot[1]][0] if isinstance(finger.spot, tuple) else None

    def down(self, ident, x, y):
        if self.board is None:
            self._lay(self.get_allocated_width())
        for other in list(self.fingers.values()):       # a second thumb finishes the first one's letter
            key = self._key(other)
            if key is not None and key.kind in (K.CHAR, K.SPACE, K.WORD) and not other.done and other.more is None:
                self._type(other)
        spot = K.key_at(self.board, x, y, self.last)
        if spot is None:
            boxes = list(self._tool_boxes())
            which = K.tool_at([b for *_what, b in boxes], x, y)
            spot = boxes[which][0] if which is not None else None
        finger = self.fingers[ident] = _Finger(spot, x, y)
        if isinstance(spot, str) and spot.startswith("offer"):
            finger.word = self.offers[int(spot[6:])][0]
        key = self._key(finger)
        if key is not None:
            if key.kind == K.SHIFT:
                self.shift.tap(time.monotonic())
                self._changed()
            elif key.kind == K.BACK:
                self._backspace()
                finger.timer = GLib.timeout_add(REPEAT_AFTER_MS, self._repeat, finger)
            elif key.kind == K.CHAR and key.more:
                finger.timer = GLib.timeout_add(HOLD_MS, self._held, finger)
        elif spot in ("Left", "Right"):
            self._moves()
            self.send.tap(spot)
            finger.timer = GLib.timeout_add(REPEAT_AFTER_MS, self._repeat, finger)
        self._redraw(finger)

    def _repeat(self, finger):
        """Backspace and the arrows while they are held: not one more than that, also when the lift is heard late."""
        finger.timer = 0
        hold.still_down(self, lambda: self._down(finger), lambda: self._again(finger))
        return False

    def _down(self, finger):
        return not finger.done and not finger.timer and any(f is finger for f in self.fingers.values())

    def _again(self, finger):
        finger.steps += 1
        if isinstance(finger.spot, str):
            self.send.tap(finger.spot)
        else:
            self._backspace()
        finger.timer = GLib.timeout_add(FAST_MS if finger.steps > 18 else REPEAT_MS, self._repeat, finger)
        return False

    def _held(self, finger):
        finger.timer = 0
        hold.still_down(self, lambda: self._down(finger) and self._key(finger) is not None, lambda: self._more(finger))
        return False

    def _more(self, finger):
        from .haptics import haptic
        key = self._key(finger)
        letters = [c.upper() if self.shift.on and c.isalpha() else c for c in key.more]
        finger.more = (letters, 0)
        haptic("long-press")
        self.queue_draw_area(0, 0, self.wide, int(self.board[-1][0][2]))
        return False

    def move(self, ident, x, y):
        finger = self.fingers.get(ident)
        if finger is None:
            return
        finger.x, finger.y = x, y
        if finger.done:
            return
        dx, dy = x - finger.x0, y - finger.y0
        key = self._key(finger)
        if finger.more is not None:
            bx, _by, bw, _bh = self._more_box(finger)
            chosen = int(max(0, min(len(finger.more[0]) - 1, (x - bx - 4) / ((bw - 8) / len(finger.more[0])))))
            if chosen != finger.more[1] and abs(dx) > metrics.SLOP:
                finger.more = (finger.more[0], chosen)
                self.queue_draw()
            return
        if dy > (metrics.SLOP if key is None else AWAY_PX) and dy > abs(dx):
            self._stop(finger)
            finger.done = finger.pulled = True
            self._redraw(finger)
            (self.on_pull or self.on_away or (lambda: None))()
            return
        if key is None:
            return
        if key.kind == K.SPACE and (finger.steps or abs(dx) > 2 * CURSOR_PX):
            steps = int(dx / CURSOR_PX)
            if finger.steps != steps:
                self._moves()
            while finger.steps != steps:
                self.send.tap("Right" if steps > finger.steps else "Left")
                finger.steps += 1 if steps > finger.steps else -1
            finger.steps = finger.steps or 1
            return
        if self.page == K.EMOJI and key.kind in (K.CHAR, K.GAP_KEY):
            if abs(dx) > metrics.WIDE and abs(dx) > abs(dy):        # to the page beside it
                finger.done = True
                self._turn(-1 if dx > 0 else 1)
                self.queue_draw()
            return
        if key.kind in (K.CHAR, K.WORD):
            spot = K.key_at(self.board, x, y, self.last)
            other = self.board[spot[0]][spot[1]][0] if spot is not None else None
            if spot != finger.spot and other is not None and other.kind in (K.CHAR, K.WORD) and max(abs(dx), abs(dy)) > metrics.SLOP:
                self._redraw(finger)
                self._stop(finger)
                finger.spot = spot
                if other.more:
                    finger.timer = GLib.timeout_add(HOLD_MS, self._held, finger)
                self._redraw(finger)

    def _stop(self, finger):
        if finger.timer:
            GLib.source_remove(finger.timer)
            finger.timer = 0

    def _type(self, finger):
        """The finger's key is typed; it does nothing more."""
        self._stop(finger)
        finger.done = True
        key = self._key(finger)
        if finger.more is not None:
            text = finger.more[0][finger.more[1]]
        elif key.kind == K.SPACE and finger.steps:
            return                                  # it moved the cursor
        else:
            text = key.types(self.shift.on)
        if text:
            answer = None
            if self.words is not None:
                aimed = self.page == K.LETTERS and key.kind == K.CHAR and finger.more is None
                x, y = (finger.x, finger.y) if abs(finger.x - finger.x0) > metrics.SLOP else (finger.x0, finger.y0)
                answer = self.words.typed(text, x if aimed else None, y - K.LOWER_BY if aimed else None, self.shift.on and self.shift.own)
                self._think()
            if answer is None:
                self.send.commit_text(text)
            else:
                self.send.replace(*answer)
            if self.page == K.EMOJI and key.kind == K.CHAR:
                self._used(text)
            if self.last is not None:
                self.last = text[-1]
            if key.kind == K.CHAR and self.shift.state == K.Shift.ONCE:
                self.shift.typed()
                self._changed()

    def _used(self, picture):
        """The ones used last come first, and not under the finger: when their page is opened the next time."""
        if self.last is not None and (self.words is None or self.words.learns()):       # not in a private field or tab
            used = [picture, *(p for p in self.used if p != picture)][:K.EMOJI_ROWS * K.EMOJI_COLUMNS]
            if self.group != K.RECENT:
                self.used = used
            if self.keep_used is not None:
                self.keep_used(used)

    def up(self, ident):
        finger = self.fingers.pop(ident, None)
        if finger is None:
            return
        self._stop(finger)
        if finger.pulled and self.on_pull and self.on_away and finger.y - finger.y0 > self.get_allocated_height() / 2:
            self.on_away()                          # lifted before the compositor could take it (drop() says that it has)
        if not finger.done:
            key = self._key(finger)
            if key is None:
                if finger.word:
                    answer = self.words.choose(finger.word)
                    if answer is not None:
                        self.send.replace(*answer)
                        self.last = " " if self.last is not None else None
                        if self.shift.state == K.Shift.ONCE:
                            self.shift.typed()
                            self._changed()
                    self._think()
                elif finger.spot == "paste":
                    self.paste()
                elif finger.spot == "away" and self.on_away:
                    self.on_away()
            elif key.kind in (K.CHAR, K.SPACE, K.WORD):
                self._type(finger)
            elif key.kind == K.ENTER:
                self._moves()
                self.send.tap("Enter")
            elif key.kind == K.PAGE:
                if key.page == K.EMOJI:
                    self.group = key.text or self.group or (K.RECENT if self.used else next(iter(self.pictures), K.RECENT))
                    self.sheet = 0
                self.page = key.page
                self._changed()
                self._think()
        if finger.more is not None:
            self.queue_draw()
        self._redraw(finger)

    def drop(self, ident):
        """The system took the finger: nothing is typed."""
        finger = self.fingers.pop(ident, None)
        if finger is not None:
            self._stop(finger)
            self.queue_draw()

    def let_go(self):
        for ident in list(self.fingers):
            self.drop(ident)

    def paste(self):
        def got(_clipboard, text):
            if text:
                self._moves()
                self.send.commit_text(text)
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).request_text(got)


_GROUND = glass.Glass(0, light=0.80, dark=0.80, colour="kite_page", edge=False)


class EntryKeyboard(Gtk.Revealer):
    """The board at the foot of a screen that has no input method (the lock
    screen, first start), typing into the Gtk.Entry ENTRY. An overlay child:
    screen.add_overlay(board); board.set_reveal_child(True). Its calls are
    those of kitelock.keyboard.Panel."""

    def __init__(self, entry, person=True, on_away=None, purpose=None):
        super().__init__(transition_type=Gtk.RevealerTransitionType.SLIDE_UP, valign=Gtk.Align.END)
        self.set_transition_duration(0 if metrics.reduced_motion() else 180)
        self.person = person
        self.keys = Keys(_send_to(entry), on_away or (lambda: self.set_reveal_child(False)))
        self.add(self.keys)
        self.keys.show()
        self.type_into(entry, purpose)

    def type_into(self, entry, purpose=None):
        """Another field, or another purpose of this one (K.PIN, K.PASSWORD ...)."""
        self.keys.send = _send_to(entry)
        if purpose is None:
            purpose = {Gtk.InputPurpose.DIGITS: K.DIGITS, Gtk.InputPurpose.NUMBER: K.NUMBER, Gtk.InputPurpose.PHONE: K.PHONE,
                       Gtk.InputPurpose.URL: K.URL, Gtk.InputPurpose.EMAIL: K.EMAIL, Gtk.InputPurpose.NAME: K.NAME,
                       Gtk.InputPurpose.PASSWORD: K.PASSWORD, Gtk.InputPurpose.PIN: K.PIN}.get(entry.get_input_purpose(), K.NORMAL)
        self.keys.set_field(purpose, 0 if entry.get_visibility() else K.HINT_HIDDEN)

    def fit(self, _width=0, _height=0):
        """The board is as wide as what it lies in, and as high as the screen allows (Keys.turned)."""

    def keys_height(self):
        return K.height(self.keys.low)


def _send_to(entry):
    kiteui._mica_lib()                          # puts the shell's folder on the path
    from kitelock.keyboard import EntrySend
    return EntrySend(entry)
