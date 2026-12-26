"""The emoji picker (Super+. or Super+;), as Windows 11's emoji panel.

A card above the taskbar in the middle: a search box (names and keywords,
narrowed as you type), a row of group buttons (Recent first, then Smileys,
People, Animals and nature, Food, Travel, Activities, Objects, Symbols,
Flags), the emoji in a grid, the name of the one under the pointer or the
keyboard's choice, and six skin tones. A click or Enter puts the emoji into
the window that had the focus (kiteshell/insert.py: typed, so the clipboard
is left as it was) and closes the card; the arrow keys move the choice while
the search box keeps the typing; Escape closes it.

The emoji, their names, keywords and groups are GTK 3's own (the GResource
/org/gtk/libgtk/emoji/en.data its emoji chooser uses: 1,900 or so, no data
package of ours); a 0 in a sequence marks where a skin tone goes. They are
drawn with Noto Color Emoji (fonts-noto-color-emoji).

    ~/.local/state/kite/emoji-recent   the last 24 picked, newest first, one a line
    ~/.local/state/kite/emoji-tone     the skin tone: 0 (none, yellow) to 5

Costs: nothing until the first Super+. (the action only). The first opening
reads GTK's list in a thread (about 0.06 s on a Core i5, a few tenths on the
Chromebook) and keeps it, about 1 MB; the grid draws only the rows on
screen. Nothing runs while the card is closed.
"""
import os
import re

RESOURCE = "/org/gtk/libgtk/emoji/en.data"
RECENT_MAX = 24
COMPONENT = 2               # GTK's group of skin tones and hair parts: not shown on their own
TONES = (None, 0x1F3FB, 0x1F3FC, 0x1F3FD, 0x1F3FE, 0x1F3FF)
TONE_NAMES = ("No skin tone", "Light skin tone", "Medium-light skin tone", "Medium skin tone",
              "Medium-dark skin tone", "Dark skin tone")
TONE_COLOURS = ((1.0, 0.80, 0.13), (0.97, 0.87, 0.81), (0.95, 0.82, 0.64), (0.84, 0.67, 0.53),
                (0.69, 0.49, 0.34), (0.49, 0.33, 0.24))
# (group, title, icon): Recent is -1
GROUPS = ((-1, "Recently used", "emoji-recent-symbolic"),
          (0, "Smileys and emotion", "emoji-people-symbolic"),
          (1, "People and body", "emoji-body-symbolic"),
          (3, "Animals and nature", "emoji-nature-symbolic"),
          (4, "Food and drink", "emoji-food-symbolic"),
          (5, "Travel and places", "emoji-travel-symbolic"),
          (6, "Activities", "emoji-activities-symbolic"),
          (7, "Objects", "emoji-objects-symbolic"),
          (8, "Symbols", "emoji-symbols-symbolic"),
          (9, "Flags", "emoji-flags-symbolic"))
RECENT = -1
FONT = "Noto Color Emoji 17"
CELL = 40                   # px, one emoji's square
COLUMNS = 9
ROWS_SHOWN = 6
_WORD = re.compile(r"[^\w']+", re.UNICODE)


class Emoji:
    __slots__ = ("codes", "name", "keywords", "group", "index", "words", "lower")

    def __init__(self, codes, name, keywords, group, index):
        self.codes = tuple(int(c) for c in codes)
        self.name = str(name)
        self.keywords = tuple(str(k).lower() for k in keywords)
        self.group = int(group)
        self.index = index
        self.lower = self.name.lower()
        self.words = tuple(w for w in _WORD.split(self.lower) if w)

    @property
    def toned(self):
        """Whether it takes a skin tone (GTK marks the place with a 0)."""
        return 0 in self.codes

    def text(self, tone=0):
        """The emoji as text, with skin tone TONE (0: none) where it takes one."""
        mod = TONES[tone] if 0 <= tone < len(TONES) else None
        return "".join(chr(mod) if c == 0 and mod else chr(c) for c in self.codes if c or mod)

    def __repr__(self):
        return "Emoji(%r)" % self.name


def parse(rows):
    """GTK's rows ((code points), name, (keywords), group) as Emoji, in its
    order; the component group (skin tones and hair parts alone) is left out."""
    out = []
    for codes, name, keywords, group in rows:
        if int(group) == COMPONENT or not any(codes):
            continue
        out.append(Emoji(codes, name, keywords, group, len(out)))
    return out


def load(lookup=None):
    """GTK's emoji list (Gtk must be imported first: it registers the
    resource). [] when it cannot be read."""
    from gi.repository import Gio, GLib
    try:
        data = (lookup or Gio.resources_lookup_data)(RESOURCE, Gio.ResourceLookupFlags.NONE)
    except GLib.Error as e:
        print("kiteshell.emoji: %s" % e.message, flush=True)
        return []
    variant = GLib.Variant.new_from_bytes(GLib.VariantType.new("a(ausasu)"), data, True)
    return parse(variant.unpack())


def score(emoji, words, query):
    """How well EMOJI matches the query (lower is better), or None. Every
    word of the query must match: a word of the name (whole, then its
    start), a keyword (whole, then its start), or part of the name. A name
    that is the whole query comes first, one that begins with it next."""
    if not words:
        return None
    if emoji.lower == query:
        return 0
    total = 1 if emoji.lower.startswith(query) else 3
    for word in words:
        if word in emoji.words:
            total += 1
        elif any(w.startswith(word) for w in emoji.words):
            total += 2
        elif word in emoji.keywords:
            total += 3
        elif any(k.startswith(word) for k in emoji.keywords):
            total += 4
        elif word in emoji.lower:
            total += 6
        else:
            return None
    return total


def search(emojis, query, limit=None):
    """The emoji matching QUERY, best first (ties in GTK's order)."""
    words = (query or "").lower().split()          # "+1" is a keyword: split on spaces only
    query = " ".join(words)
    found = []
    for emoji in emojis:
        s = score(emoji, words, query)
        if s is not None:
            found.append((s, emoji.index, emoji))
    found.sort(key=lambda f: (f[0], f[1]))
    out = [f[2] for f in found]
    return out[:limit] if limit else out


def in_group(emojis, group):
    return [e for e in emojis if e.group == group]


# ------------------------------------------------------------ remembered --
def state_dir(env=None):
    env = os.environ if env is None else env
    base = env.get("XDG_STATE_HOME") or os.path.join(env.get("HOME") or os.path.expanduser("~"),
                                                     ".local", "state")
    return os.path.join(base, "kite")


def recent_path(env=None):
    return os.path.join(state_dir(env), "emoji-recent")


def tone_path(env=None):
    return os.path.join(state_dir(env), "emoji-tone")


def read_recent(path=None):
    try:
        with open(path or recent_path(), encoding="utf-8") as f:
            lines = [ln.strip() for ln in f.read().splitlines()]
    except (OSError, UnicodeDecodeError):
        return []
    out = []
    for ln in lines:
        if ln and ln not in out and len(ln) <= 16:
            out.append(ln)
    return out[:RECENT_MAX]


def push_recent(recent, text, limit=RECENT_MAX):
    """RECENT with TEXT at the front (once), at most LIMIT."""
    return ([text] + [r for r in recent if r != text])[:limit]


def write_atomic(path, text):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(path + ".tmp", path)
        return True
    except OSError as e:
        print("kiteshell.emoji: %s" % e, flush=True)
        return False


def write_recent(recent, path=None):
    return write_atomic(path or recent_path(), "".join(r + "\n" for r in recent[:RECENT_MAX]))


def read_tone(path=None):
    try:
        with open(path or tone_path(), encoding="ascii") as f:
            tone = int(f.read().strip())
    except (OSError, ValueError, UnicodeDecodeError):
        return 0
    return tone if 0 <= tone < len(TONES) else 0


def write_tone(tone, path=None):
    return write_atomic(path or tone_path(), "%d\n" % tone)


def strip_tones(text):
    return "".join(ch for ch in text if ord(ch) not in TONES[1:])


def names_by_text(emojis):
    """{text without skin tones: name}, to name a recent pick."""
    return {e.text(0): e.name for e in emojis}


# ------------------------------------------------------------ the card --
_card = None


def _make_card(app):
    import threading

    import gi
    gi.require_version("Gdk", "3.0")
    gi.require_version("Gtk", "3.0")
    gi.require_version("PangoCairo", "1.0")
    from gi.repository import Gdk, GLib, Gtk, Pango, PangoCairo
    from . import insert, popup

    class Grid(Gtk.DrawingArea):
        """The emoji, drawn by hand: only the rows on screen, so a group of
        hundreds costs what one screenful does."""

        def __init__(self, on_pick, on_choice):
            super().__init__()
            self.on_pick, self.on_choice = on_pick, on_choice
            self.cells = []                  # [(text, name)]
            self.chosen = 0
            self.hover = -1
            self.layouts = {}
            self.font = Pango.FontDescription.from_string(FONT)
            self.set_has_tooltip(True)
            self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK |
                            Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
            self.connect("draw", self.on_draw)
            self.connect("motion-notify-event", self.on_motion)
            self.connect("leave-notify-event", self.on_leave)
            self.connect("button-release-event", self.on_release)
            self.connect("query-tooltip", self.on_tooltip)
            self.get_style_context().add_class("emoji-grid")

        def set_cells(self, cells):
            self.cells = list(cells)
            self.chosen = 0 if self.cells else -1
            self.hover = -1
            rows = (len(self.cells) + COLUMNS - 1) // COLUMNS
            self.set_size_request(COLUMNS * CELL, max(1, rows) * CELL)
            self.queue_resize()
            self.queue_draw()
            self.tell()

        def tell(self):
            index = self.hover if self.hover >= 0 else self.chosen
            self.on_choice(self.cells[index][1] if 0 <= index < len(self.cells) else "")

        def index_at(self, x, y):
            col, row = int(x // CELL), int(y // CELL)
            if not (0 <= col < COLUMNS) or row < 0:
                return -1
            index = row * COLUMNS + col
            return index if index < len(self.cells) else -1

        def layout(self, text):
            lay = self.layouts.get(text)
            if lay is None:
                lay = self.create_pango_layout(text)
                lay.set_font_description(self.font)
                self.layouts[text] = lay
            return lay

        def on_draw(self, _widget, cr):
            ok, clip = Gdk.cairo_get_clip_rectangle(cr)
            first, last = 0, len(self.cells)
            if ok:
                first = max(0, int(clip.y // CELL) * COLUMNS)
                last = min(len(self.cells), (int((clip.y + clip.height) // CELL) + 1) * COLUMNS)
            ctx = self.get_style_context()
            fill = ctx.lookup_color("shell_fill_hover")
            accent = ctx.lookup_color("shell_fill_active")
            for i in range(first, last):
                x, y = (i % COLUMNS) * CELL, (i // COLUMNS) * CELL
                if i == self.chosen or i == self.hover:
                    found, colour = accent if i == self.chosen else fill
                    if found:
                        rounded(cr, x + 2, y + 2, CELL - 4, CELL - 4, 4)
                        cr.set_source_rgba(colour.red, colour.green, colour.blue, colour.alpha)
                        cr.fill()
                lay = self.layout(self.cells[i][0])
                w, h = lay.get_pixel_size()
                cr.move_to(x + (CELL - w) / 2.0, y + (CELL - h) / 2.0)
                PangoCairo.show_layout(cr, lay)
            return False

        def on_motion(self, _w, event):
            index = self.index_at(event.x, event.y)
            if index != self.hover:
                self.hover = index
                self.queue_draw()
                self.tell()
            return False

        def on_leave(self, *_a):
            if self.hover != -1:
                self.hover = -1
                self.queue_draw()
                self.tell()
            return False

        def on_release(self, _w, event):
            if event.button != 1:
                return False
            index = self.index_at(event.x, event.y)
            if index >= 0:
                self.on_pick(self.cells[index][0])
            return True

        def on_tooltip(self, _w, x, y, _keyboard, tooltip):
            index = self.index_at(x, y)
            if index < 0:
                return False
            tooltip.set_text(self.cells[index][1])
            return True

        def move(self, step):
            """Move the keyboard's choice by STEP cells (kept in range)."""
            if not self.cells:
                return
            self.chosen = max(0, min(len(self.cells) - 1, self.chosen + step))
            self.hover = -1
            self.queue_draw()
            self.tell()
            self.show_chosen()

        def show_chosen(self):
            scroller = self.get_parent()
            while scroller is not None and not isinstance(scroller, Gtk.ScrolledWindow):
                scroller = scroller.get_parent()
            if scroller is None:
                return
            adj = scroller.get_vadjustment()
            top = (self.chosen // COLUMNS) * CELL
            if top < adj.get_value():
                adj.set_value(top)
            elif top + CELL > adj.get_value() + adj.get_page_size():
                adj.set_value(top + CELL - adj.get_page_size())

        def chosen_text(self):
            return self.cells[self.chosen][0] if 0 <= self.chosen < len(self.cells) else None

    def rounded(cr, x, y, w, h, r):
        import math
        cr.new_sub_path()
        cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
        cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
        cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
        cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
        cr.close_path()

    class Picker(popup.Popup):
        name = "emoji"
        centred = True

        def __init__(self, app):
            super().__init__(app)
            self.emojis = None               # GTK's list, read once (in a thread)
            self.names = {}
            self.group = RECENT
            self.tone = 0
            self.recent = []
            self.tabs = {}

        def build(self):
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            self.entry = Gtk.SearchEntry()
            self.entry.set_placeholder_text("Search emoji")
            self.entry.get_style_context().add_class("search")
            self.entry.connect("search-changed", lambda *_a: self.fill())
            self.entry.connect("key-press-event", self.on_entry_key)
            self.entry.connect("activate", lambda *_a: self.pick_chosen())
            box.pack_start(self.entry, False, False, 0)
            tabs = Gtk.Box(spacing=2)
            tabs.get_style_context().add_class("emoji-tabs")
            for group, title, icon in GROUPS:
                button = Gtk.Button()
                button.get_style_context().add_class("round")
                button.get_style_context().add_class("flat-round")
                button.add(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.MENU))
                button.set_tooltip_text(title)
                button.set_can_focus(False)
                button.connect("clicked", lambda _b, g=group: self.show_group(g))
                tabs.pack_start(button, True, True, 0)
                self.tabs[group] = button
            box.pack_start(tabs, False, False, 0)
            self.grid = Grid(self.pick, self.show_name)
            self.scroller = Gtk.ScrolledWindow()
            self.scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            self.scroller.set_size_request(COLUMNS * CELL + 12, ROWS_SHOWN * CELL)
            self.scroller.add(self.grid)
            box.pack_start(self.scroller, True, True, 0)
            self.empty = Gtk.Label(xalign=0.5)
            self.empty.get_style_context().add_class("emoji-empty")
            self.empty.set_no_show_all(True)
            box.pack_start(self.empty, False, False, 0)
            foot = Gtk.Box(spacing=4)
            self.name_label = Gtk.Label(xalign=0)
            self.name_label.set_ellipsize(Pango.EllipsizeMode.END)
            self.name_label.set_max_width_chars(1)      # a long name made the card wider
            self.name_label.get_style_context().add_class("emoji-name")
            foot.pack_start(self.name_label, True, True, 0)
            self.tone_buttons = []
            for tone, colour in enumerate(TONE_COLOURS):
                button = Gtk.Button()
                button.get_style_context().add_class("emoji-tone")
                button.set_tooltip_text(TONE_NAMES[tone])
                button.set_can_focus(False)
                dot = Gtk.DrawingArea()
                dot.set_size_request(16, 16)
                dot.connect("draw", self.draw_dot, colour)
                button.add(dot)
                button.connect("clicked", lambda _b, t=tone: self.set_tone(t))
                foot.pack_start(button, False, False, 0)
                self.tone_buttons.append(button)
            box.pack_start(foot, False, False, 0)
            box.show_all()
            return box

        @staticmethod
        def draw_dot(widget, cr, colour):
            import math
            w, h = widget.get_allocated_width(), widget.get_allocated_height()
            cr.arc(w / 2.0, h / 2.0, min(w, h) / 2.0 - 1, 0, 2 * math.pi)
            cr.set_source_rgb(*colour)
            cr.fill_preserve()
            cr.set_source_rgba(0, 0, 0, 0.18)
            cr.set_line_width(1)
            cr.stroke()
            return False

        # ---- opening ----
        def shown(self):
            self.recent = read_recent()
            self.tone = read_tone()
            self.mark_tone()
            self.entry.set_text("")
            self.group = RECENT if self.recent else 0
            self.entry.grab_focus()
            if self.emojis is None:
                self.name_label.set_text("")
                self.grid.set_cells([(r, "") for r in self.recent])
                self.mark_tab()
                threading.Thread(target=self.load, daemon=True).start()
                return
            self.fill()

        def load(self):
            found = load()
            GLib.idle_add(self.loaded, found)

        def loaded(self, found):
            self.emojis = found
            self.names = names_by_text(found)
            if self.is_open:
                self.fill()
            return False

        # ---- what the grid shows ----
        def fill(self):
            query = self.entry.get_text().strip() if self.entry else ""
            emojis = self.emojis or []
            if query:
                cells = [(e.text(self.tone), e.name) for e in search(emojis, query)]
                words = "No emoji match “%s”" % query
            elif self.group == RECENT:
                cells = [(r, self.names.get(strip_tones(r), "")) for r in self.recent]
                words = "The emoji you pick show here"
            else:
                cells = [(e.text(self.tone), e.name) for e in in_group(emojis, self.group)]
                words = ""
            self.mark_tab(query)
            self.grid.set_cells(cells)
            self.scroller.get_vadjustment().set_value(0)
            self.empty.set_text(words)
            self.empty.set_visible(not cells and bool(words) and self.emojis is not None)

        def mark_tab(self, query=""):
            for group, button in self.tabs.items():
                ctx = button.get_style_context()
                if group == self.group and not query:
                    ctx.add_class("current")
                else:
                    ctx.remove_class("current")

        def show_group(self, group):
            self.group = group
            if self.entry.get_text():
                self.entry.set_text("")          # search-changed fills it
            else:
                self.fill()
            self.entry.grab_focus()

        def show_name(self, name):
            self.name_label.set_text(name or "")

        def set_tone(self, tone):
            self.tone = tone
            write_tone(tone)
            self.mark_tone()
            if self.group != RECENT or self.entry.get_text():
                chosen = self.grid.chosen
                self.fill()
                self.grid.chosen = min(chosen, len(self.grid.cells) - 1)
                self.grid.queue_draw()
            self.entry.grab_focus()

        def mark_tone(self):
            for tone, button in enumerate(self.tone_buttons):
                ctx = button.get_style_context()
                (ctx.add_class if tone == self.tone else ctx.remove_class)("current")

        # ---- keys ----
        def on_entry_key(self, _entry, event):
            key = event.keyval
            empty = not self.entry.get_text()
            steps = {Gdk.KEY_Up: -COLUMNS, Gdk.KEY_Down: COLUMNS,
                     Gdk.KEY_Page_Up: -COLUMNS * ROWS_SHOWN, Gdk.KEY_Page_Down: COLUMNS * ROWS_SHOWN}
            if empty:
                steps.update({Gdk.KEY_Left: -1, Gdk.KEY_Right: 1})
            if key in steps:
                self.grid.move(steps[key])
                return True
            if key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
                self.pick_chosen()
                return True
            return False

        # ---- picking ----
        def pick_chosen(self):
            text = self.grid.chosen_text()
            if text:
                self.pick(text)

        def pick(self, text):
            self.recent = push_recent(self.recent, text)
            write_recent(self.recent)
            self.close(animate=False)
            insert.when_focus_returns(lambda: insert.type_text(text))

    return Picker(app)


def card(app):
    global _card
    if _card is None:
        _card = _make_card(app)
    return _card


def toggle(app):
    picker = card(app)
    if picker.is_open:
        picker.close()
    else:
        picker.open(None, shade=False)


def start(app):
    """The shell's action `emoji` (Super+. and Super+;). Nothing else runs."""
    from gi.repository import Gio
    action = Gio.SimpleAction.new("emoji", None)

    def activate(*_a):
        try:
            toggle(app)
        except Exception as e:
            print("kiteshell.emoji: %s: %s" % (type(e).__name__, e), flush=True)
    action.connect("activate", activate)
    app.add_action(action)
    return action


if __name__ == "__main__":
    import sys
    from kiteshell import app as _shell
    sys.exit(_shell.run_alone("emoji"))
