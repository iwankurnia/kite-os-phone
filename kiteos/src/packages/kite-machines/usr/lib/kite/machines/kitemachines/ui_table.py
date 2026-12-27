"""A list with columns: Containers, Images, Volumes, Networks, Builds and the Overview's running list
(Docker Desktop's tables, in KiteOS's card).

    Column(key, title, width, sort=None, keep=1, right=False)
        width in px at text size 100 %; KEEP: the lowest goes first where the width runs out;
        SORT(row) the value to sort by (default: the row's KEY)
    Table(columns, page=None, key="", checks=True, first="Name", actions=2, extras=1)
        .set_rows(items)      items: Item objects, in any order; rows that stay keep their widgets,
                              the keyboard's place and their tick
        .cell(id, key, text)  a live number, without anything else being laid out anew
        .checked() -> [id]    .check_all(on)     .on_checks: called when it changes
        .columns_menu(button) which columns are shown
    Item(id, sig, make, group=None, sort=None)
        MAKE(item) -> Line; made anew only when SIG changes

A Line lays its cells out by itself: every line of a table has the same width, so the columns stand
under each other, and where there is no room for a column no line shows it. Sorted by a click on a
column's title; the choice is kept per table in Machines' settings.
"""
import re

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402

PAD = 14                        # px at a line's ends, as .kite-row
GAP = 12
CHECK = 18
BUTTON = 38                     # a round button and the room beside it


def natural(text):
    """web-2 before web-10."""
    return [(0, int(part), "") if part.isdecimal() else (1, 0, part) for part in re.split(r"(\d+)", text) if part]


class Column:
    def __init__(self, key, title, width, sort=None, keep=1, right=False, shown=True):
        self.key, self.title, self.width, self.keep, self.right, self.shown = key, title, width, keep, right, shown
        self.sort = sort


class Item:
    def __init__(self, ident, sig, make, group=None, sort=None, search=True):
        self.id, self.sig, self.make, self.group, self.sort = ident, sig, make, group, sort or {}


class Line(Gtk.Container):
    """[tick] [lead] name [cells …] [buttons]; the name takes what is left."""
    __gtype_name__ = "KiteMachinesLine"
    kids = ()

    def __init__(self, table, name, cells=None, check=None, lead=None, buttons=(), indent=0, pad=None, least=None):
        super().__init__()
        self.set_has_window(False)
        self.pad = table.pad if pad is None else pad
        self.least = table.least if least is None else least
        self.table, self.name, self.cells = table, name, cells or {}
        self.check, self.lead, self.buttons, self.indent = check, lead, list(buttons), indent
        self.kids = [w for w in [check, lead, name] + list(self.cells.values()) + [b for b, _always in self.buttons] if w is not None]
        for kid in self.kids:
            kid.set_parent(self)
        self.on_columns = None                  # told which columns are shown: the name's second line says the rest
        self.columns = None

    def do_add(self, child):
        self.kids.append(child)
        child.set_parent(self)

    def do_remove(self, child):
        if child in self.kids:
            self.kids.remove(child)
            child.unparent()
            self.queue_resize()

    def do_forall(self, _internals, callback, *data):
        for kid in list(self.kids):
            callback(kid, *data)

    def do_child_type(self):
        return Gtk.Widget.__gtype__

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.CONSTANT_SIZE

    def do_get_preferred_width(self):
        for kid in self.kids:                   # GTK wants every child asked before it gets a place
            kid.get_preferred_width()
        least = 2 * PAD + (CHECK + GAP if self.table.checks else 0) + 120 + sum(BUTTON for _b, always in self.buttons if always)
        return least, max(least, 700)

    def do_get_preferred_height(self):
        tall = max([k.get_preferred_height()[1] for k in self.kids if k.get_visible()] or [0])
        tall = max(tall + 2 * self.pad, self.least)
        return tall, tall

    def do_size_allocate(self, a):
        self.set_allocation(a)
        columns, wide = self.table.fit(a.width)
        x, end = a.x + PAD, a.x + a.width - PAD

        def put(kid, left, width, tall=None):
            low, natural = kid.get_preferred_height()
            tall = min(a.height, tall or natural)
            r = Gdk.Rectangle()
            r.x, r.y, r.width, r.height = left, a.y + (a.height - tall) // 2, max(1, width), max(low, tall)
            kid.set_child_visible(True)
            kid.size_allocate(r)
        if self.table.checks:
            if self.check is not None:
                put(self.check, x, max(CHECK, self.check.get_preferred_width()[0]))
            x += CHECK + GAP
        x += self.indent
        if self.lead is not None:
            w = self.lead.get_preferred_width()[1]
            put(self.lead, x, w)
            x += w + GAP
        shown = [b for b, always in self.buttons if always or wide]
        for button, always in self.buttons:
            if button not in shown:
                button.set_child_visible(False)
        left = end - BUTTON * self.table.button_room(wide) - GAP // 2
        for i, button in enumerate(shown):      # the last button stands at the end in every line
            put(button, end - BUTTON * (len(shown) - i), BUTTON - 2)
        for column in reversed(columns):
            w = self.table.width_of(column)
            left -= w + GAP
            cell = self.cells.get(column.key)
            if cell is not None:
                put(cell, left + GAP, w)
        keys = [c.key for c in columns]
        for key, cell in self.cells.items():
            if key not in keys:
                cell.set_child_visible(False)
        put(self.name, x, left - x if columns or shown or self.table.button_room(wide) else end - x)
        if keys != self.columns:
            self.columns = keys
            if self.on_columns is not None:     # not here: new words ask for a new size
                GLib.idle_add(lambda: (self.on_columns and self.on_columns(set(keys)), False)[1])


class _Row(Gtk.ListBoxRow):
    item = None


class Table(Gtk.Box):
    def __init__(self, columns, page=None, key="", checks=True, first="Name", buttons=(1, 1), pad=8, least=48, head=True, sort="name"):
        """BUTTONS: (always shown, only where there is room), the most a line has of each."""
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.page, self.key, self.checks, self.first = page, key, checks, first
        self.columns, self.buttons, self.pad, self.least = columns, buttons, pad, least
        self.scale = max(1.0, kiteui.text_scale())
        saved = {}
        if page is not None and key:
            saved = (page.ctx.prefs.get("tables") or {}).get(key) or {}
        self.hidden = set(saved.get("hidden", [c.key for c in columns if not c.shown]))
        self.sort_key, self.down = saved.get("sort", sort), bool(saved.get("down", False))
        self.rows, self.ticked, self.order = {}, set(), {}
        self.on_checks = self.on_menu = self.on_delete = self.on_closed_head = None
        kiteui.add_class(self, "kite-card", "kite-machines-table")
        self.head_box = Gtk.Box()
        kiteui.add_class(self.head_box, "kite-machines-table-head")
        self.pack_start(self.head_box, False, False, 0)
        if head:
            self.make_head()
        self.list = kiteui.Card()
        kiteui.add_class(self.list, "kite-machines-table-rows")
        self.list.set_sort_func(lambda a, b: self.order.get(a.item.id, 0) - self.order.get(b.item.id, 0))
        self.list.connect("key-press-event", self.on_key)
        self.list.connect("button-press-event", self.on_press)
        self.list.connect("popup-menu", self.on_popup)
        self.pack_start(self.list, False, False, 0)

    # ---- the columns ----
    def width_of(self, column):
        return int(column.width * self.scale)

    def button_room(self, wide):
        return self.buttons[0] + (self.buttons[1] if wide else 0)

    def fit(self, width):
        """(the columns shown at WIDTH, whether the extra buttons are too)."""
        room = width - 2 * PAD - GAP // 2 - (CHECK + GAP if self.checks else 0) - 20 - BUTTON * self.buttons[0]
        name = 190 * self.scale
        wide = room - BUTTON * self.buttons[1] >= name + 90
        if wide:
            room -= BUTTON * self.buttons[1]
        chosen = []
        for column in sorted((c for c in self.columns if c.key not in self.hidden), key=lambda c: -c.keep):
            need = self.width_of(column) + GAP
            if room - need < name:
                break
            room -= need
            chosen.append(column)
        return [c for c in self.columns if c in chosen], wide

    def make_head(self):
        for child in self.head_box.get_children():
            child.destroy()
        cells = {c.key: self.title_button(c.key, c.title, c.right) for c in self.columns if c.key not in self.hidden}
        check = None
        if self.checks:
            check = self.all_check = Gtk.CheckButton()
            check.set_tooltip_text("Select all")
            check.get_accessible().set_name("Select all")
            self.all_busy = False
            check.connect("toggled", lambda b: None if self.all_busy else self.check_all(b.get_active()))
        self.head_box.pack_start(Line(self, self.title_button("name", self.first), cells, check=check, pad=2, least=36), True, True, 0)
        self.head_box.show_all()

    def title_button(self, key, title, right=False):
        button = Gtk.Button()
        kiteui.add_class(button, "flat", "kite-machines-column")
        box = Gtk.Box(spacing=4)
        words = kiteui.label(title, "kite-small", ellipsize=True)
        box.pack_start(words, False, True, 0)
        if key == self.sort_key:
            box.pack_start(kiteui.icon_image("pan-down-symbolic" if self.down else "pan-up-symbolic", 12), False, False, 0)
            button.get_accessible().set_description("Sorted, %s" % ("last first" if self.down else "first first"))
            kiteui.add_class(button, "sorted")
        box.set_halign(Gtk.Align.END if right else Gtk.Align.START)
        button.add(box)
        button.get_accessible().set_name("Sort by %s" % title.lower())
        button.connect("clicked", lambda _b: self.sort_by(key))
        return button

    def sort_by(self, key):
        self.sort_key, self.down = key, (not self.down) if key == self.sort_key else False
        focus = kiteui.focus_place(self.head_box)
        self.make_head()
        kiteui.focus_at(self.head_box, focus)
        self.keep()
        self.arrange()

    def keep(self):
        if self.page is None or not self.key:
            return
        tables = dict(self.page.ctx.prefs.get("tables") or {})
        tables[self.key] = {"sort": self.sort_key, "down": self.down, "hidden": sorted(self.hidden)}
        self.page.ctx.prefs["tables"] = tables
        self.page.ctx.save_prefs()

    def columns_menu(self, button):
        menu = Gtk.Popover(relative_to=button)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        kiteui.add_class(box, "kite-machines-popover")
        box.pack_start(kiteui.label("Columns", "kite-section"), False, False, 4)
        for column in self.columns:
            check = Gtk.CheckButton(label=column.title, active=column.key not in self.hidden)
            check.connect("toggled", self.on_column, column.key)
            box.pack_start(check, False, False, 0)
        menu.add(box)
        menu.connect("closed", lambda m: GLib.idle_add(m.destroy))
        box.show_all()
        menu.popup()

    def on_column(self, check, key):
        (self.hidden.discard if check.get_active() else self.hidden.add)(key)
        self.make_head()
        self.keep()
        for row in self.rows.values():
            row.line.queue_resize()

    # ---- the rows ----
    def set_rows(self, items):
        """ITEMS in the order of their groups; within a group they are sorted here."""
        self.items = list(items)
        wanted = {i.id for i in self.items}
        for ident in [i for i in self.rows if i not in wanted]:
            row = self.rows.pop(ident)
            had = row.get_focus_child() is not None or row.has_focus()
            self.list.remove(row)
            row.destroy()
            if had:
                GLib.idle_add(lambda: (self.focus_near(), False)[1])
        for item in self.items:
            row = self.rows.get(item.id)
            if row is None:
                row = _Row(selectable=False)
                row.item = item
                self.rows[item.id] = row
                self.fill(row, item)
                self.list.add(row)
            elif row.item.sig != item.sig:
                place = kiteui.focus_place(row)
                self.fill(row, item)
                kiteui.focus_at(row, place)
            row.item = item
        gone = self.ticked - wanted
        if gone:
            self.ticked -= gone
            self.checks_changed()
        self.arrange()
        self.show_all_state()

    def fill(self, row, item):
        old = row.get_child()
        if old is not None:
            old.destroy()
        row.line = item.make(item)
        row.on_activate = getattr(row.line, "on_activate", None)
        row.set_activatable(row.on_activate is not None)
        if row.line.check is not None:
            row.line.check.set_active(item.id in self.ticked)
            row.line.check.connect("toggled", lambda b, i=item.id: self.tick(i, b.get_active()))
        row.add(row.line)
        row.show_all()

    def focus_near(self):
        window = self.get_toplevel()
        if isinstance(window, Gtk.Window) and window.get_focus() is None:
            rows = self.list.get_children()
            if rows:
                rows[0].grab_focus()

    def arrange(self):
        """By the chosen column. A group (a project: its head, then its members) stands where its head
        belongs among the others, and is sorted within itself."""
        units, groups = [], {}
        for item in getattr(self, "items", ()):
            if item.group is None:
                units.append([item])
            elif item.group in groups:
                groups[item.group].append(item)
            else:
                groups[item.group] = [item]
                units.append(groups[item.group])

        def value(item):
            v = item.sort.get(self.sort_key, item.sort.get("name", ""))
            return (1, natural(v)) if isinstance(v, str) else (0, v)

        def name(item):
            return natural(str(item.sort.get("name", "")).lower())

        def ordered(items, of=lambda i: i):
            return sorted(sorted(items, key=lambda i: name(of(i))), key=lambda i: value(of(i)), reverse=self.down)
        n, self.order = 0, {}
        for unit in ordered(units, lambda u: next((i for i in u if i.sort.get("head")), u[0])):
            head = [i for i in unit if i.sort.get("head")]
            for item in head + ordered([i for i in unit if not i.sort.get("head")]):
                self.order[item.id] = n
                n += 1
        self.list.invalidate_sort()

    def cell(self, ident, key, text):
        row = self.rows.get(ident)
        cell = row.line.cells.get(key) if row is not None else None
        if isinstance(cell, Gtk.Label) and cell.get_text() != text:
            cell.set_text(text)

    # ---- the ticks ----
    def new_check(self, name):
        check = Gtk.CheckButton()
        check.get_accessible().set_name("Select %s" % name)
        return check

    def tick(self, ident, on):
        item = self.rows[ident].item if ident in self.rows else None
        if item is not None and item.sort.get("head"):
            members = [i.id for i in self.items if i.group == item.group and i is not item]
            if getattr(self.rows[ident].line.check, "kite_busy", False):
                return
            if members:
                self.set_ticks(members, on)
            elif on and self.on_closed_head is not None:
                self.ticked.discard(ident)
                self.on_closed_head(ident)      # its members are not in the list: shown first, then ticked
            return
        (self.ticked.add if on else self.ticked.discard)(ident)
        self.show_all_state()
        self.checks_changed()

    def checks_changed(self):
        if self.on_checks is not None:
            self.on_checks(self.checked())

    def checked(self):
        return [i.id for i in sorted(getattr(self, "items", ()), key=lambda i: self.order.get(i.id, 0))
                if i.id in self.ticked and not i.sort.get("head")]

    def set_ticks(self, idents, on):
        """Several at once (a project's containers), told once."""
        told, self.on_checks = self.on_checks, None
        for ident in idents:
            row = self.rows.get(ident)
            if row is not None and row.line.check is not None:
                row.line.check.set_active(on)
            (self.ticked.add if on else self.ticked.discard)(ident)
        self.on_checks = told
        self.show_all_state()
        self.checks_changed()

    def check_all(self, on):
        self.set_ticks([i.id for i in self.items if not i.sort.get("head")], on)

    def show_all_state(self):
        if not self.checks or not hasattr(self, "all_check"):
            return
        every = [i.id for i in getattr(self, "items", ()) if not i.sort.get("head")]
        n = sum(1 for i in every if i in self.ticked)
        self.all_busy = True
        self.all_check.set_active(bool(every) and n == len(every))
        self.all_check.set_inconsistent(0 < n < len(every))
        self.all_busy = False
        for item in getattr(self, "items", ()):         # a project's own tick
            if item.sort.get("head"):
                members = [i.id for i in self.items if i.group == item.group and i is not item]
                line = self.rows[item.id].line if item.id in self.rows else None
                if line is not None and line.check is not None and members:
                    m = sum(1 for i in members if i in self.ticked)
                    line.check.kite_busy = True
                    line.check.set_active(m == len(members))
                    line.check.set_inconsistent(0 < m < len(members))
                    line.check.kite_busy = False

    # ---- keys and the menu ----
    def focused(self):
        row = self.list.get_focus_child()
        return row.item.id if isinstance(row, _Row) else None

    def on_key(self, _list, event):
        ident, ctrl = self.focused(), event.state & Gdk.ModifierType.CONTROL_MASK
        if ctrl and event.keyval in (Gdk.KEY_a, Gdk.KEY_A) and self.checks:
            self.check_all(True)
            return True
        if event.keyval == Gdk.KEY_Delete and self.on_delete is not None:
            idents = self.checked() or ([ident] if ident else [])
            if idents:
                self.on_delete(idents)
            return True
        row = self.rows.get(ident)
        if event.keyval == Gdk.KEY_space and row is not None and row.has_focus() and row.line.check is not None:
            row.line.check.set_active(not row.line.check.get_active())
            return True
        if event.keyval == Gdk.KEY_Escape and self.ticked:
            self.check_all(False)
            return True
        return False

    def on_press(self, box, event):
        if event.button != Gdk.BUTTON_SECONDARY or event.type != Gdk.EventType.BUTTON_PRESS or self.on_menu is None:
            return False
        row = box.get_row_at_y(int(event.y))
        if row is None:
            return False
        self.on_menu(row, row.item.id)
        return True

    def on_popup(self, _list):
        ident = self.focused()
        if ident is None or self.on_menu is None:
            return False
        self.on_menu(self.rows[ident], ident)
        return True


def name_cell(title, subtitle="", tag=None):
    """The first column: a name, and what the hidden columns would say under it."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
    line = Gtk.Box(spacing=8)
    words = kiteui.label(title, "kite-row-title", ellipsize=True)
    line.pack_start(words, False, True, 0)
    if tag is not None:
        line.pack_start(tag, False, False, 0)
    box.pack_start(line, False, False, 0)
    box.sub = kiteui.label(subtitle, "kite-row-subtitle", ellipsize=True)
    box.sub.set_no_show_all(not subtitle)
    box.pack_start(box.sub, False, False, 0)
    kiteui.add_class(box, "kite-machines-name")
    return box


def set_sub(cell, text):
    if cell.sub.get_text() != text:
        cell.sub.set_text(text)
    cell.sub.set_visible(bool(text))


def text_cell(text, *classes, right=False):
    cell = kiteui.label(text, "kite-machines-cell", *classes, ellipsize=True)
    if right:
        cell.set_halign(Gtk.Align.FILL)
        cell.set_xalign(1.0)
    return cell
