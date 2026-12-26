"""KiteOS Start as it opens (owner's pictures, 2026-12-25; docs/audit/start.md):
the pinned apps as cards, an open folder over them, the four apps used last,
and All Apps by the alphabet.

Everything here is built while Start is closed and kept. `Home.update` looks at
what the arrangement and the apps say now and makes only the part again that
says something else.
"""
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, GLib, Gtk, Pango, PangoCairo  # noqa: E402

from . import motion, startdata, tips  # noqa: E402
from .startkit import Cells, Columns, Item, clear, label, mark, style, symbol, two_lines  # noqa: E402

APP_ICON = 42
ROW_ICON = 24           # Recent and All Apps, as Windows 11 (owner, 2026-12-26: "slightly bigger icon", "refer to windows"; it was 20)
HEAD_ICON = 20          # the folder beside an open folder's name
FOLDER_ICON = 36        # app icons in an open folder
FOLDER_PREVIEW = 4      # a folder's card always shows a 2x2 grid, empty cells included
MINI, MINI_GAP = 18, 8  # px of each icon in that grid, and between them (owner, 2026-12-26: "little bit more space")
GAP = 12                # px between the cards
CARD_WORDS = 94         # px a name has on a card, and in an open folder
CELL_WORDS = 104
SIDE = 6                # px at both sides of the cards and rows, from the list's own margin
CELL_HIGH, HEAD_HIGH = 88, 62       # px: an app in an open folder with the gap under it, and the folder's own head and edges
RADIUS = 8              # the open folder's corners
UNFOLD_MS = 160
SMALL = 0.90            # it grows out of its card from this part of its size
BEHIND = 0.45           # how much of Start is seen beside an open folder
FROST = 14              # what lies under an open folder is drawn this many times smaller, and so blurred
ASK_FROM = 9            # Launch All asks once more from this many apps
INDEX_STEP = 11.2       # px between the letters of the index, at 100 % text


class Home(Gtk.Box):
    def __init__(self, start):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.start = start
        self.drawn = {}                 # part -> what it was made for
        self.pane = None                # the open folder
        self.letters = {}               # letter -> its line in All Apps
        self.first_heading = self.add_heading("Pinned")
        self.cards = Cells(startdata.COLUMNS, GAP, GAP, CARD_WORDS)
        self.cards.set_margin_start(SIDE)
        self.cards.set_margin_end(SIDE)
        start.target(self.cards, "cards")       # between the cards, and the empty rest of a line
        self.pack_start(self.cards, False, False, 0)
        self.none = style(Gtk.Label(label="Drag an app here to pin it"), "nothing-pinned")
        self.none.set_margin_start(SIDE)
        self.none.set_margin_end(SIDE)
        self.none.set_no_show_all(True)
        start.target(self.none, "none")
        self.pack_start(self.none, False, False, 0)
        self.recent_heading = self.add_heading("Recent", True)
        self.recent = self.add_columns(self)
        self.all_heading = self.add_heading("All Apps", True)
        self.list = self.add_columns(self)
        self.phones = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.pack_start(self.phones, False, False, 0)
        self.index = Index(self)

    @staticmethod
    def add_columns(box):
        columns = Columns(44)
        columns.set_margin_start(SIDE)
        columns.set_margin_end(SIDE)
        box.pack_start(columns, False, False, 0)
        return columns

    def add_heading(self, text, after=False):
        lab = self.start.heading(text, after)
        self.pack_start(lab, False, False, 0)
        return lab

    # ------------------------------------------------------- what is shown --
    def update(self):
        s = self.start
        cfg, have = s.cfg, {a["id"] for a in s.shown}
        base = (s.generation, s.window.get_scale_factor() if s.window is not None else 1, s.text_scale())
        opened = self.pane.name if self.pane is not None and not self.pane.folding else None
        cards = startdata.shown_pins(cfg, have)
        members = [cfg["folders"][k[7:]] for k in cards if k.startswith("folder:")]
        recent = startdata.recent(cfg, have)
        rows = startdata.alphabet(cfg, s.shown)
        phones = startdata.phone_sections(s.shown)
        wanted = {"cards": (base, cards, members), "recent": (base, recent), "rows": (base, rows), "phones": (base, phones)}
        if wanted == self.drawn and opened is None:
            return
        page, place = self.pane.page if self.pane is not None else 0, s.scroll.get_vadjustment().get_value()
        under = self.pane.under if self.pane is not None else None
        if self.pane is not None:
            self.drop_pane()
        if wanted["cards"] != self.drawn.get("cards"):
            self.cards.fill([self.card(key) for key in cards])
            self.cards.set_visible(bool(cards))
            self.none.set_visible(not cards)
        if wanted["recent"] != self.drawn.get("recent"):
            self.recent.fill(*[[self.row("app", i, s.by_id[i]["name"], "recent") for i in recent[side::2]] for side in (0, 1)])
            self.recent.set_visible(bool(recent))
            self.recent_heading.set_visible(bool(recent))
        if wanted["rows"] != self.drawn.get("rows"):
            self.fill_rows(rows)
        if wanted["phones"] != self.drawn.get("phones"):
            self.fill_phones(phones)
        self.drawn = wanted
        if opened is not None and opened in cfg["folders"]:
            self.open_folder(opened, animate=False, under=under)
            if self.pane is not None and page:
                self.pane.show_page(page)
            s.keep_place(place)

    def fill_rows(self, groups):
        self.letters = {}
        self.list.fill(*[[self.line(*what) for what in side] for side in startdata.columns(groups)])
        self.index.set_letters({g[0] for g in groups})

    def fill_phones(self, sections):
        clear(self.phones)
        for title, ids in sections:
            self.phones.pack_start(self.start.heading(title, True), False, False, 0)
            block = self.add_columns(self.phones)
            block.fill(*[[self.row("app", i, self.start.by_id[i]["name"], "phone") for i in half]
                         for half in startdata.halves(ids)])
        self.phones.show_all()

    def say(self, words="", recent=False):
        """While something is dragged over the lists: what letting go does, in
        the title of the one it is over."""
        self.recent_heading.set_text("Recent" + (words if recent else ""))
        self.all_heading.set_text("All Apps" + ("" if recent else words))

    def headings(self):
        """The titles that are pinned at the top while their rows scroll. Not
        that of the cards: it would cover one."""
        return [w for box in (self, self.phones) for w in box.get_children()
                if isinstance(w, Gtk.Label) and w is not self.first_heading and w.get_style_context().has_class("heading")]

    # ------------------------------------------------------------- the parts --
    def card(self, pin, ghost=False):
        s = self.start
        kind, key = ("folder", pin[7:]) if pin.startswith("folder:") else ("app", pin)
        name = key if kind == "folder" else s.by_id[key]["name"]
        members = s.cfg["folders"].get(key, []) if kind == "folder" else [key]
        item = Item(s, (kind, key), "card", name if kind == "app" else "%s, folder with %d apps" % (name, len(members)),
                    "card")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        if kind == "folder":
            face = Gtk.Grid(row_spacing=MINI_GAP, column_spacing=MINI_GAP, halign=Gtk.Align.CENTER)
            for i in range(FOLDER_PREVIEW):
                small = s.icon(members[i], MINI) if i < len(members) and members[i] in s.by_id else Gtk.Box()
                small.set_size_request(MINI, MINI)
                face.attach(small, i % 2, i // 2, 1, 1)
            style(item, "folder-card")
        else:
            face = s.icon(key, APP_ICON)
        box.pack_start(s.badged(face, members), False, False, 0)
        words = item.words = two_lines(name)
        box.pack_start(words, False, False, 0)
        item.add(box)
        tips.when_cut(item, words)
        if ghost:
            style(item, "ghost")
        else:
            s.draggable(item)
        s.target(item, "card")
        return item

    def line(self, kind, key, name=None):
        if kind == "letter":
            lab = style(Gtk.Label(label=key, xalign=0), "letter")
            self.letters.setdefault(key, lab)
            return lab
        return self.row(kind, key, name)

    def row(self, kind, key, name, where="row"):
        s = self.start
        item = Item(s, (kind, key), where, name if kind == "app" else "%s, folder" % name, "app-row")
        box = Gtk.Box(spacing=10)
        if kind == "folder":
            image = Gtk.Image.new_from_icon_name("folder", Gtk.IconSize.MENU)
            image.set_pixel_size(ROW_ICON)
        else:
            image = s.icon(key, ROW_ICON)
        box.pack_start(image, False, False, 0)
        words = label(name)
        box.pack_start(words, True, True, 0)
        tips.when_cut(item, words)
        members = s.cfg["folders"].get(key, []) if kind == "folder" else [key]
        badge = s.badge(members)
        badge.set_valign(Gtk.Align.CENTER)
        box.pack_end(badge, False, False, 0)
        item.add(box)
        if where != "phone":
            s.draggable(item)
            s.target(item, "row")
        return item

    # ---------------------------------------------------------------- folders --
    def open_folder(self, name, animate=True, under=None):
        """The folder NAME over Start, as Windows 11 opens one (owner, 2026-12-26: "we
        need to follow windows about expand a folder"); the same again closes it.
        UNDER: the glass of the one it is made for again."""
        if self.pane is not None:
            same = self.pane.name == name and not self.pane.folding
            if same:
                self.close_folder()
                return
            self.drop_pane()
        key = startdata.fkey(name)
        holder = self.cards.items.get(key) or next(
            (w for side in self.list.sides for w in side if isinstance(w, Item) and w.key == key), None)
        if holder is None:
            return
        self.pane = Pane(self, name, holder)
        self.start.lay_over(self.pane)
        self.pane.unfold(animate, under)

    def close_folder(self, animate=True):
        if self.pane is not None:
            self.pane.fold(animate)

    def drop_pane(self):
        """The pane goes at once (folded, or to be made again)."""
        pane, self.pane = self.pane, None
        if pane is None:
            return
        pane.leave()
        drag = self.start.drag
        if drag is not None:
            drag["was"].pop(pane.cells, None)
            if drag["item"].is_ancestor(pane):
                drag["item"].get_parent().remove(drag["item"])   # GTK tells the end of a drag only to a widget that lives
        pane.get_parent().remove(pane)
        pane.destroy()

    # ------------------------------------------------------------------ index --
    def jump(self, letter):
        line = self.letters.get(letter)
        if line is not None:
            self.start.scroll_to(line)

    def first_of(self, letter):
        """The first app under LETTER."""
        line = self.letters.get(letter)
        for side in self.list.sides:
            if line in side:
                return side[side.index(line) + 1]
        return None


class Pane(Gtk.EventBox):
    """An open folder: a panel over Start that grows out of its card, with its
    name (a click on it changes it), Launch All and its apps in a grid as square as it goes. The
    rest of Start stays where it is, pale; a press beside the panel closes it."""
    __gtype_name__ = "KiteStartFolder"
    ground = None                       # GTK may ask before __init__ ends

    def __init__(self, home, name, holder):
        super().__init__(visible_window=False)
        self.home, self.start, self.name, self.holder = home, home.start, name, holder
        self.folding = self.naming = False
        self.level, self.tick, self.origin, self.under = 0.0, 0, (0, 0), None
        self.page, self.wheel = 0, {"total": 0.0, "locked": False, "time": 0}
        self.edge = [0, 0]              # the timer that turns the page under a held app, and the way
        s = self.start
        self.members = [i for i in s.cfg["folders"].get(name, []) if i in s.by_id]
        room = s.scroll.get_allocated_height() - 16 - HEAD_HIGH
        self.columns, rows, _pages = startdata.folder_shape(len(self.members), max(1, int(room / (CELL_HIGH * s.text_scale()))))
        self.per = self.columns * rows
        self.add_events(Gdk.EventMask.SCROLL_MASK | Gdk.EventMask.SMOOTH_SCROLL_MASK | Gdk.EventMask.BUTTON_PRESS_MASK)
        self.connect("button-press-event", lambda *_: home.close_folder() or True)
        self.connect("scroll-event", lambda *_: True)       # what lies under it stays
        self.connect("draw", self.on_draw)
        s.target(self, "beside-folder")
        card = style(Gtk.Box(orientation=Gtk.Orientation.VERTICAL), "folder")
        self.card = card
        ground = Gtk.EventBox(visible_window=False)      # drop on empty space: the folder's end
        ground.add_events(Gdk.EventMask.SCROLL_MASK | Gdk.EventMask.SMOOTH_SCROLL_MASK | Gdk.EventMask.TOUCH_MASK)
        ground.connect("scroll-event", self.on_scroll)
        ground.connect("button-press-event", self.on_ground)
        ground.add(card)
        s.target(ground, "pane")
        s.follow_finger(ground)
        # The second press of a double click on the card would start the app that came up under the pointer.
        self.fresh = 0 if s.keyed or s.drag is not None else GLib.get_monotonic_time()
        self.first = Gtk.GestureMultiPress(widget=self)
        self.first.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self.first.connect("pressed", self.on_first_press)
        self.ground = ground
        self.add(ground)
        card.pack_start(self.head(), False, False, 0)
        self.cells = Cells(self.columns, 8, 6, CELL_WORDS)
        self.cells.most = self.per
        self.cells.set_valign(Gtk.Align.START)
        self.high = None                # px of a page, once there are several
        self.cells.fill([self.cell(i) for i in self.members])
        card.pack_start(self.cells, False, False, 0)
        self.dots = style(Gtk.Box(halign=Gtk.Align.CENTER), "page-dots")
        self.dots.set_no_show_all(True)
        card.pack_start(self.dots, False, False, 0)
        self.show_page(0)

    def on_first_press(self, gesture, *_a):
        twice = Gtk.Settings.get_default().get_property("gtk-double-click-time") * 1000
        if GLib.get_monotonic_time() - self.fresh < twice:
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)

    # ---- where it stands ----
    def wide(self, room):
        wanted = self.columns * int(CELL_WORDS * self.start.text_scale()) + (self.columns - 1) * 8 + 28
        return min(wanted, room - 2 * (SIDE + 14))

    def do_size_allocate(self, area):
        """The panel over its card or row, all of it in Start's list."""
        Gtk.EventBox.do_size_allocate(self, area)
        if self.ground is None:
            return
        width = self.wide(area.width)
        height = min(self.ground.get_preferred_height_for_width(width)[1], area.height - 16)
        spot = self.holder.translate_coordinates(self, 0, 0) if self.holder.get_realized() and self.holder.get_mapped() else None
        x, y, w, h = (area.width // 2, 0, 0, 0) if spot is None else spot + (
            self.holder.get_allocated_width() if self.holder.where == "card" else 38, self.holder.get_allocated_height())
        self.origin = (area.x + x + w // 2, area.y + max(0, min(y + h // 2, area.height)))
        rect = Gdk.Rectangle()
        rect.x = area.x + max(14 + SIDE, min(x + w // 2 - width // 2, area.width - width - 14 - SIDE))
        rect.y = area.y + max(8, min(y, area.height - height - 8))
        rect.width, rect.height = width, height
        self.ground.size_allocate(rect)

    def head(self):
        head = style(Gtk.Box(spacing=8), "folder-head")
        self.title = style(Gtk.Label(label=self.name, xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=30), "folder-title")
        self.name_button = style(Gtk.Button(focus_on_click=False, valign=Gtk.Align.CENTER), "folder-name")
        self.name_button.add(self.title)
        self.name_button.set_tooltip_text("Rename")
        self.name_button.get_accessible().set_name("Folder %s, rename" % self.name)
        self.name_button.connect("clicked", lambda _b: self.edit())
        head.pack_start(self.name_button, False, False, 0)
        self.entry = Gtk.Entry(has_frame=False, text=self.name, width_chars=20, max_length=60)
        self.entry.get_accessible().set_name("Folder name")
        self.entry.set_no_show_all(True)
        style(self.entry, "folder-title")
        self.entry.connect("activate", lambda _e: self.rename(True))
        self.entry.connect("focus-out-event", lambda *_: self.rename(True) and False)
        head.pack_start(self.entry, False, False, 0)
        self.launch_words = Gtk.Label(label="Launch All")
        self.launch = self.button("Launch all the apps in this folder", self.on_launch_all,
                                  symbol("media-playback-start-symbolic", 12), self.launch_words)
        self.launch.connect("focus-out-event", lambda *_: self.ask(False) and False)
        self.launch.connect("leave-notify-event", lambda *_: self.ask(False) and False)
        self.asked = None               # the question of on_launch_all while it stands there
        head.pack_end(self.launch, False, False, 0)
        return head

    def on_ground(self, _ground, event):
        """A press on the panel itself: its menu, or nothing, but never "beside"."""
        if event.button == 3:
            self.start.show_entries(self.start.folder_menu(self.name), self.ground, event)
        elif self.naming:
            self.start.window.set_focus(None)
        return True

    def button(self, name, do, *parts):
        b = style(Gtk.Button(focus_on_click=False, valign=Gtk.Align.CENTER), "chip-button")
        box = Gtk.Box(spacing=6)
        for part in parts:
            box.pack_start(part, False, False, 0)
        b.add(box)
        b.get_accessible().set_name(name)
        if len(parts) == 1:
            style(b, "only")
            b.set_tooltip_text(name)
        b.connect("clicked", do)
        return b

    def cell(self, key, ghost=False):
        s = self.start
        name = s.by_id[key]["name"]
        item = Item(s, ("app", key), "cell", name, "cell")
        item.folder = self.name
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.pack_start(s.badged(s.icon(key, FOLDER_ICON), [key]), False, False, 0)
        words = item.words = two_lines(name)
        box.pack_start(words, False, False, 0)
        item.add(box)
        tips.when_cut(item, words)
        if ghost:
            style(item, "ghost")
        else:
            s.draggable(item)
        s.target(item, "cell")
        return item

    # ---- its looks ----
    def on_draw(self, _w, cr):
        """The panel at its size of the moment (GTK 3 has no such move of its
        own): frosted glass, what lies under it drawn small and stretched."""
        area, me = self.ground.get_allocation(), self.get_allocation()
        left, top = area.x - me.x, area.y - me.y
        if self.level <= 0 or area.width < 2:
            return True
        size = 1.0 if motion.reduced() else SMALL + (1 - SMALL) * self.level
        x, y = self.origin[0] - me.x, self.origin[1] - me.y
        moving = self.level < 1
        cr.save()
        cr.translate(x, y)
        cr.scale(size, size)
        cr.translate(-x, -y)
        if moving:
            cr.push_group()
        self.draw_panel(cr, left, top, area.width, area.height)
        self.propagate_draw(self.ground, cr)
        if moving:
            cr.pop_group_to_source()
            cr.paint_with_alpha(self.level)
        cr.restore()
        return True

    def draw_panel(self, cr, left, top, width, height):
        import cairo
        ctx = self.card.get_style_context()
        solid = self.start.card.get_style_context().has_class("solid")

        def outline(out=0.0):
            x1, y1, x2, y2, r = left + 0.5 - out, top + 0.5 - out, left + width - 0.5 + out, top + height - 0.5 + out, RADIUS + out
            cr.new_path()
            cr.arc(x2 - r, y1 + r, r, -1.5708, 0)
            cr.arc(x2 - r, y2 - r, r, 0, 1.5708)
            cr.arc(x1 + r, y2 - r, r, 1.5708, 3.14159)
            cr.arc(x1 + r, y1 + r, r, 3.14159, 4.71239)
            cr.close_path()

        def colour(name, part=1.0):
            found, c = ctx.lookup_color(name)
            cr.set_source_rgba(c.red, c.green, c.blue, c.alpha * part) if found else cr.set_source_rgba(0.5, 0.5, 0.5, 0.1)
        cr.save()                               # its shadow, only outside it
        cr.rectangle(left - 30, top - 30, width + 60, height + 60)
        cr.new_sub_path()
        cr.set_fill_rule(1)
        cr.append_path(self.path_of(cr, outline))
        cr.clip()
        for out in range(1, 15, 2):
            outline(out)
            colour("shell_shadow_near", 0.16)
            cr.fill()
        cr.restore()
        outline()
        if self.under is not None and not solid:
            cr.save()
            cr.clip()
            at = self.start.card.translate_coordinates(self, 0, 0) or (0, 0)
            cr.translate(*at)
            cr.scale(FROST, FROST)
            cr.set_source_surface(self.under, 0, 0)
            cr.get_source().set_filter(cairo.FILTER_BILINEAR)       # stretched, it is the blur
            cr.paint()
            cr.restore()
            outline()
        colour("theme_base_color" if solid else "start_folder")
        cr.fill()
        outline()
        colour("theme_fg_color" if solid else "start_line_strong")
        cr.set_line_width(1)
        cr.stroke()

    @staticmethod
    def path_of(cr, outline):
        cr.save()
        kept = cr.copy_path()
        outline()
        path = cr.copy_path()
        cr.new_path()
        cr.append_path(kept)
        cr.restore()
        return path

    def look_under(self):
        """Start as it is now, small: the ground of the frosted panel."""
        import cairo
        card = self.start.card
        width, height = card.get_allocated_width(), card.get_allocated_height()
        self.under = cairo.ImageSurface(cairo.FORMAT_ARGB32, width // FROST + 1, height // FROST + 1)
        cr = cairo.Context(self.under)
        cr.scale(1 / FROST, 1 / FROST)
        level, self.level = self.level, 0.0     # without the panel itself
        card.draw(cr)
        self.level = level
        self.queue_draw()

    # ---- opening and closing ----
    def unfold(self, animate, under=None):
        mark(self.holder, "open", True)
        self.under = under
        if not animate:
            self.fresh = 0              # it was open already
        if under is None:
            if animate:
                self.look_under()
            else:                       # the lists were made again just now and are not laid out yet
                GLib.idle_add(lambda: self.home.pane is self and self.look_under() and False, priority=GLib.PRIORITY_LOW)
        self.show_all()
        self.cells.fit()
        if self.start.keyed and self.cells.shown_items() and self.start.drag is None:
            self.cells.shown_items()[0].grab_focus()
        self.go(1.0, animate)

    def go(self, to, animate=True):
        """To LEVEL 0 (away) or 1 (open) in UNFOLD_MS."""
        self.stop_going()
        if not animate or not self.start.is_open:
            self.arrive(to)
            return
        begun, first = GLib.get_monotonic_time(), self.level

        def step(_w, _clock):
            part = min(1.0, (GLib.get_monotonic_time() - begun) / 1000.0 / motion.duration(UNFOLD_MS))
            if part >= 1:
                self.tick = 0
                self.arrive(to)
                return False
            self.level = first + (to - first) * (1 - (1 - part) ** 3)
            self.start.pale(1 - (1 - BEHIND) * self.level)
            self.queue_draw()
            return True
        self.tick = self.add_tick_callback(step)

    def stop_going(self):
        if self.tick:
            self.remove_tick_callback(self.tick)
            self.tick = 0

    def arrive(self, to):
        self.level = to
        self.start.pale(1 - (1 - BEHIND) * to)
        self.queue_draw()
        if to == 0 and self.home.pane is self:
            GLib.idle_add(lambda: self.home.pane is self and self.home.drop_pane() and False)

    def fold(self, animate=True):
        if self.folding:
            if not animate:             # Start itself goes: half folded it would lie over it, unseen, and take every press
                self.home.drop_pane()
            return
        self.rename(True)
        self.folding = True
        mark(self.holder, "open", False)
        focus = self.start.window.get_focus()
        if focus is not None and focus.is_ancestor(self):
            self.start.window.set_focus(self.holder if self.start.keyed else None)
        if not animate or not self.get_mapped():
            self.home.drop_pane()
            return
        self.go(0.0)

    def leave(self):
        self.stop_edge()
        self.stop_going()
        self.start.pale(1.0)
        mark(self.holder, "open", False)

    # ---- its name ----
    def edit(self):
        self.name_button.hide()
        self.launch.hide()              # (a small folder has room for one of them)
        self.naming = True
        self.entry.show()
        self.entry.set_text(self.name)
        self.entry.grab_focus()

    def rename(self, keep):
        """The name in the field is taken (KEEP) or left as it was."""
        if not self.naming:
            return False
        self.naming = False             # first: hiding the field takes its focus, which asks here again, to keep it
        self.entry.hide()
        self.name_button.show()
        self.launch.show()
        s = self.start
        wanted = self.entry.get_text().strip()
        if keep and wanted != self.name:        # a name another folder has: "Work 2", not silently the old one
            wanted = startdata.free_name(s.cfg, wanted)
        cfg = startdata.rename_folder(s.cfg, self.name, wanted) if keep else s.cfg
        if cfg is not s.cfg:
            self.name = wanted
            s.cfg = cfg
            s.save()
            GLib.idle_add(lambda: s.is_open and s.home.update() and False)
        return True

    # ---- all of them at once ----
    def ask(self, on):
        if bool(self.asked) != on:
            self.asked = startdata.Ask() if on else None
            self.launch_words.set_text("Launch %d apps?" % len(self.members) if on else "Launch All")
        return False

    def on_launch_all(self, _button):
        if len(self.members) >= ASK_FROM:
            self.ask(True)
            if not self.asked.press():
                return
        self.start.launch_all(self.members)

    # ---- pages ----
    @property
    def pages(self):
        return max(1, -(-len(self.cells.keys) // self.per))

    def show_page(self, page):
        blank = self.pages > 1
        if blank and self.high is None:
            # the last page is as high as the first: nothing under the folder jumps
            self.cells.first = 0
            self.cells.arrange()
            width = max(200, self.wide(max(500, self.start.scroll.get_allocated_width())) - 28)     # less its padding
            self.high = self.cells.get_preferred_height_for_width(width)[1]
        self.cells.set_size_request(-1, self.high if blank else -1)
        self.page = max(0, min(page, self.pages - 1))
        self.cells.first = self.page * self.per
        self.cells.arrange()
        clear(self.dots)
        self.dots.set_visible(blank)
        for p in range(self.pages if blank else 0):
            b = style(Gtk.Button(relief=Gtk.ReliefStyle.NONE, can_focus=False), "page-dot")
            b.add(style(Gtk.Box(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER), "dot"))
            b.set_tooltip_text("Page %d of %d" % (p + 1, self.pages))
            b.get_accessible().set_name("Page %d of %d" % (p + 1, self.pages))
            mark(b, "current", p == self.page)
            b.connect("clicked", lambda _b, p=p: GLib.idle_add(lambda: self.show_page(p) and False))
            self.dots.pack_start(b, False, False, 0)
            b.show_all()

    def turn(self, by):
        """The page after or before; the keyboard goes along. False at the end."""
        if not 0 <= self.page + by < self.pages:
            return False
        self.show_page(self.page + by)
        items = self.cells.shown_items()
        items[0 if by > 0 else -1].grab_focus()
        return True

    def on_scroll(self, _w, event):
        """A page a gesture, down or sideways."""
        if self.pages < 2:
            return True
        w = self.wheel
        ok, dx, dy = event.get_scroll_deltas()
        if not ok:                      # a plain wheel: a page a notch
            D = Gdk.ScrollDirection
            self.show_page(self.page + {D.DOWN: 1, D.RIGHT: 1, D.UP: -1, D.LEFT: -1}.get(event.direction, 0))
            return True
        if event.is_scroll_stop_event() or event.time - w["time"] > 250:
            w["total"], w["locked"] = 0.0, False
        w["time"] = event.time
        w["total"], flip, w["locked"] = startdata.wheel_flip(w["total"], dx if abs(dx) > abs(dy) else dy, w["locked"], 1.0)
        if flip:
            self.show_page(self.page + flip)
        return True

    def drag_edge(self, x):
        """An app held at the folder's left or right edge turns the page there."""
        width = self.ground.get_allocated_width()
        way = -1 if x < 28 else (1 if x > width - 28 else 0)
        if way != self.edge[1] or not 0 <= self.page + way < self.pages:
            self.stop_edge()
        if way and 0 <= self.page + way < self.pages and not self.edge[0]:
            self.edge = [GLib.timeout_add(500, self.edge_turn), way]

    def edge_turn(self):
        way, self.edge = self.edge[1], [0, 0]
        if self.start.drag is not None:
            self.show_page(self.page + way)
        return False

    def stop_edge(self):
        if self.edge[0]:
            GLib.source_remove(self.edge[0])
        self.edge = [0, 0]


class Index(Gtk.DrawingArea):
    """A to Z at Start's right edge: a click, a drag or the arrow keys go to a
    letter of All Apps. Letters without apps are pale. They stand beside All
    Apps and scroll with it until it is at the top, where they stay (owner,
    2026-12-26: "this index should follow the all apps container"): the widget
    is as high as the list, and draws them from TOP on."""

    def __init__(self, home):
        super().__init__(halign=Gtk.Align.END, valign=Gtk.Align.FILL, can_focus=True)
        self.home, self.have, self.at = home, set(), None
        self.set_size_request(16, -1)
        style(self, "index")
        self.get_accessible().set_name("Letters of All Apps")
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_MOTION_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK
                        | Gdk.EventMask.SCROLL_MASK | Gdk.EventMask.SMOOTH_SCROLL_MASK)
        self.connect("draw", self.on_draw)
        self.connect("button-press-event", self.on_pointer)
        self.connect("motion-notify-event", self.on_pointer)
        self.connect("button-release-event", lambda *_: self.point(None))
        self.connect("focus-out-event", lambda *_: self.point(None))

    def set_letters(self, have):
        self.have = set(have)
        self.queue_draw()

    top, gap = 0, INDEX_STEP            # px: where A begins, and from letter to letter

    def place(self, top, gap):
        if (top, gap) != (self.top, self.gap):
            self.top, self.gap = top, gap
            self.queue_draw()

    def point(self, letter):
        self.at = letter
        self.queue_draw()
        return False

    def nearest(self, y):
        """The letter with apps nearest to Y."""
        n = int((y - self.top) / self.gap)
        some = [i for i, c in enumerate(startdata.INDEX) if c in self.have]
        return startdata.INDEX[min(some, key=lambda i: (abs(i - n), i))] if some else None

    def on_pointer(self, _w, event):
        if event.type == Gdk.EventType.BUTTON_PRESS and event.button != 1:
            return False
        if self.at is None and not self.top <= event.y <= self.top + self.gap * len(startdata.INDEX):
            return False                # above All Apps
        letter = self.nearest(event.y)
        if letter is not None and letter != self.at:
            self.point(letter)
            self.home.jump(letter)
        return True

    def step(self, by):
        """The next letter with apps, for the arrow keys."""
        some = [c for c in startdata.INDEX if c in self.have]
        if some:
            at = some.index(self.at) + by if self.at in some else 0
            self.point(some[max(0, min(at, len(some) - 1))])
            self.home.jump(self.at)

    def on_draw(self, _w, cr):
        width, step = self.get_allocated_width(), self.gap
        ctx = self.get_style_context()
        ink = ctx.get_color(self.get_state_flags())
        found, accent = ctx.lookup_color("theme_selected_bg_color")
        layout = self.create_pango_layout("")
        font = self.get_pango_context().get_font_description().copy()
        size = min(font.get_size(), int(step * 0.80 * 0.75 * Pango.SCALE))     # px of a step -> pt
        font.set_size(size)
        layout.set_font_description(font)
        every = 1 if step >= 9 else (2 if step >= 5 else 3)     # too low a screen for all: every second letter
        for n, c in enumerate(startdata.INDEX):
            y = self.top + n * step + step / 2.0
            on = c == self.at
            if on and found:
                cr.set_source_rgba(accent.red, accent.green, accent.blue, 1)
                cr.arc(width / 2.0, y, 7.5, 0, 6.2832)
                cr.fill()
            if n % every and not on:
                continue
            layout.set_text(c, -1)
            w, h = layout.get_pixel_size()
            if on:
                cr.set_source_rgba(*_on(accent))
            else:
                cr.set_source_rgba(ink.red, ink.green, ink.blue, ink.alpha * (1.0 if c in self.have else 0.38))
            cr.move_to((width - w) / 2.0, y - h / 2.0)
            PangoCairo.show_layout(cr, layout)
        return False


def _on(colour):
    """Black or white, whichever reads better on COLOUR."""
    light = 0.299 * colour.red + 0.587 * colour.green + 0.114 * colour.blue
    return (0, 0, 0, 1) if light > 0.6 else (1, 1, 1, 1)
