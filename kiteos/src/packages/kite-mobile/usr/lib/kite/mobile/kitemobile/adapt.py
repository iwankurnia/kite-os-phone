"""The phone form of the app toolkit: on a phone kiteui.py calls install() as
its last act, and an app written for a laptop turns into one column with
sheets, tabs in a pill and Back, without a change of its own.

    kiteui.Window       a title row under the status bar, on Mica; its buttons
                        at touch size, those that do not fit in a "More"
                        sheet; a group of tabs in the title bar becomes the
                        tab pill
    kiteui.SideLayout   a side bar of up to five plain places: the tab pill.
                        A longer or richer one: the first page, a list; a tap
                        opens the page over it, Back returns
    Row, Card, page, pill_group, search_entry      the kit's
    confirm, message, ask_text, popup_menu         sheets
    Gtk.Menu, Gtk.MenuButton, Gtk.Popover, Gtk.ComboBox      sheets
    Gtk.FileChooserDialog, Gtk.FileChooserNative   the kit's own (chooser.py)
    Gtk.ScrolledWindow, Gtk.Scale                  the kit's touch
    Gtk.Dialog          full width, buttons 56 high; the compositor makes a
                        sheet of it (docs/MOTION-CONTRACT.md)

An app that is given its own phone screens (kitemobile.PhoneWindow) needs
none of this. What a laptop shows is not touched: nothing here is imported
there.
"""
import gi

gi.require_version("Gtk", "3.0")
import kiteui  # noqa: E402
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from . import glass, look, metrics, motion, oskclient, sheet, widgets, window  # noqa: E402
from .scroll import Kinetic, Scroller  # noqa: E402
from .touch import claim  # noqa: E402

add_class = kiteui.add_class
words_in = sheet.words_in
Desktop = {name: getattr(kiteui, name) for name in ("dialog_look", "init")}


# --------------------------------------------------------- the title row --
class _Bar(Gtk.Container):
    """Buttons, a title and buttons in one row that never gets wider than the
    screen: the title keeps SMALLEST px, and buttons that then do not fit
    are left out, the least important first (`left_out`, for "More")."""
    __gtype_name__ = "KiteMobileBar"
    SMALLEST = 104
    title = more = None
    starts = ends = ()

    def __init__(self, title, more):
        super().__init__()
        self.set_has_window(False)
        self.starts, self.ends = [], []
        self.title, self.more = title, more
        self.left_out = []
        for child in (title, more):
            child.set_parent(self)

    def put(self, child, end, first=False):
        group = self.ends if end else self.starts
        group.insert(0, child) if first else group.append(child)
        child.set_parent(self)
        self.queue_resize()

    def do_remove(self, child):
        for group in (self.starts, self.ends):
            if child in group:
                group.remove(child)
                child.unparent()
                self.queue_resize()
                return
        for name in ("title", "more"):
            if getattr(self, name) is child:
                setattr(self, name, None)
                child.unparent()

    def do_forall(self, _internals, callback, *data):
        for child in [*self.starts, self.title, *self.ends, self.more]:
            if child is not None:
                callback(child, *data)

    def do_child_type(self):
        return Gtk.Widget.__gtype__

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.CONSTANT_SIZE

    def do_get_preferred_width(self):
        return metrics.TARGET * 2, metrics.SCREEN[0]

    def do_get_preferred_height(self):
        heights = [c.get_preferred_height()[1] for c in [*self.starts, *self.ends, self.title] if c is not None]
        return max([window.BAR, *heights]), max([window.BAR, *heights])

    def _wide(self, child):
        """48 at least; 64 in the two corners."""
        corner = child in self.starts[:1] or child in self.ends[:1]
        return max(metrics.EDGE if corner else metrics.TARGET, child.get_preferred_width()[1])

    def _choose(self, width):
        """(shown at the start, shown at the end, left out)"""
        starts = [c for c in self.starts if c.get_visible()]
        ends = [c for c in self.ends if c.get_visible()]
        room = width - (self.SMALLEST if self.title.get_visible() else 0)
        # who goes first: what was packed last, but never the way back
        order = [*ends[1:][::-1], *starts[1:][::-1], *ends[:1], *starts[:1]]
        out = []

        def need():
            return sum(self._wide(c) for c in [*starts, *ends] if c not in out) + (metrics.EDGE if out else 0)
        while need() > room and order:
            out.append(order.pop(0))
        return [c for c in starts if c not in out], [c for c in ends if c not in out], out

    def do_size_allocate(self, allocation):
        self.set_allocation(allocation)
        starts, ends, out = self._choose(allocation.width)
        self.left_out = out
        left, right = allocation.x, allocation.x + allocation.width

        def place(child, x, width):
            rect = Gdk.Rectangle()
            rect.x, rect.y, rect.width, rect.height = int(x), allocation.y, max(1, int(width)), allocation.height
            child.set_child_visible(True)
            child.size_allocate(widgets.mirrored(allocation, rect) if widgets.rtl(self) else rect)
        for child in starts:
            place(child, left, self._wide(child))
            left += self._wide(child)
        if out:
            right -= metrics.EDGE
            place(self.more, right, metrics.EDGE)
        else:
            self.more.set_child_visible(False)
        for child in ends:                          # the first one packed is the outermost, as in GTK
            right -= self._wide(child)
            place(child, right, self._wide(child))
        for child in out:
            child.set_child_visible(False)
        if not starts:
            left += metrics.MARGIN
        if self.title.get_visible():
            place(self.title, left, right - left - metrics.SMALL)
        self.queue_draw()


class Header(Gtk.EventBox):
    """What an app calls `window.header`: the calls of a Gtk.HeaderBar that
    KiteOS's apps use, on a phone's title row."""

    def __init__(self, frame, title):
        super().__init__(visible_window=False)
        self.frame = frame
        self.set_valign(Gtk.Align.START)
        add_class(self, "km-head", "km-header")
        glass.behind(self, glass.Mica(window.FADE))
        column = self.column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        column.set_margin_bottom(window.FADE)
        super().add(column)
        self.words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.words.set_valign(Gtk.Align.CENTER)
        self.title_label = widgets.Title(title, "km-small")
        self.subtitle_label = widgets.Label("", "km-over-title", use="second")
        self.subtitle_label.set_no_show_all(True)
        self.words.pack_start(self.title_label, False, False, 0)
        self.words.pack_start(self.subtitle_label, False, False, 0)
        self.more = widgets.IconButton("view-more-symbolic", "More", self._more, side="end")
        self.bar = _Bar(self.words, self.more)
        column.pack_start(self.bar, False, False, 0)
        self.under = Gtk.Box()                      # what an app put in the middle and is no title
        self.under.set_margin_start(metrics.MARGIN)
        self.under.set_margin_end(metrics.MARGIN)
        self.under.set_margin_bottom(metrics.SMALL)
        self.under.set_no_show_all(True)
        column.pack_start(self.under, False, False, 0)
        self.own_title, self.page_words = title, None
        self.show_all()
        self.bar.connect("size-allocate", lambda *_: GLib.idle_add(self._size_title))

    def pack_start(self, child, *_fill):
        self.bar.put(_touchable(child), False)

    def pack_end(self, child, *_fill):
        self.bar.put(_touchable(child), True)

    def remove(self, child):
        self.bar.remove(child)

    def child_set_property(self, *_position):
        """The order in the bar is the kit's."""

    # -- words
    def _show_words(self):
        words = self.page_words or self.own_title or ""
        self.title_label.set_text(words)
        self.words.set_visible(bool(words))

    def set_title(self, title):
        self.own_title = title
        self._show_words()

    def get_title(self):
        return self.own_title

    def set_page(self, words):
        """The page on the screen has a title of its own (None: the app's)."""
        self.page_words = words
        self._show_words()
        self._size_title()

    def _size_title(self):
        """28 on an app's first page, 18 beside a button that leads back."""
        big = self.page_words is None and not any(c.get_visible() for c in self.bar.starts)
        self.title_label.look_as(big)
        return False

    def set_subtitle(self, text):
        self.subtitle_label.set_text(text or "")
        self.subtitle_label.set_visible(bool(text))

    def set_has_subtitle(self, _has):
        """Room for a second line is made when there is one."""

    def set_show_close_button(self, _show):
        """No window buttons on a phone."""

    set_decoration_layout = set_show_close_button

    def set_custom_title(self, widget):
        for child in self.under.get_children():
            self.under.remove(child)
        self.under.set_visible(widget is not None)
        if widget is not None:
            widget.set_hexpand(True)
            widget.set_halign(Gtk.Align.FILL)
            self.under.pack_start(widget, True, True, 0)

    def get_custom_title(self):
        kids = self.under.get_children()
        return kids[0] if kids else None

    # -- what did not fit
    def _more(self):
        actions = []
        for child in self.bar.left_out:
            for button in _buttons_in(child):
                words = _words_of(button)
                if words:
                    actions.append((sheet.icon_in(button), words, lambda b=button: _press(b),
                                    None if button.is_sensitive() else "off"))
        if actions:
            sheet.ActionSheet(self.frame.window, "More", actions).open()


def _buttons_in(widget):
    if isinstance(widget, Gtk.Button):
        return [widget] if widget.get_visible() else []
    found = []
    if isinstance(widget, Gtk.Container):
        widget.forall(lambda child: found.extend(_buttons_in(child)))
    return found


def _words_of(button):
    name = button.get_accessible().get_name() or button.get_tooltip_text() or words_in(button)
    return (name or "").split(" (")[0]              # without the key ("Undo (Ctrl+Z)")


def _press(button):
    if not (isinstance(button, Gtk.MenuButton) and _open_menu_button(button)):
        button.clicked()


def _touchable(widget):
    """A laptop's small header button at a finger's size, with a name."""
    widget.set_valign(Gtk.Align.FILL)
    for button in _buttons_in(widget):
        add_class(button, "km-bar-button")
        button.set_valign(Gtk.Align.FILL)
    return widget


class _Body(Gtk.Container):
    """An app's content, never wider than the screen: what cannot be made that
    narrow keeps its width and is moved sideways under the finger, as the wide
    apps of other people (docs/design/screens/TooWide.dc.html)."""
    __gtype_name__ = "KiteMobileBody"
    child = None

    def __init__(self):
        super().__init__()
        self.set_has_window(False)
        self.offset = self.over = 0
        drag = self.drag = Gtk.GestureDrag.new(self)
        drag.set_touch_only(True)
        drag.connect("drag-begin", lambda *_: setattr(self, "start", self.offset))
        drag.connect("drag-update", self._moved)

    def _moved(self, gesture, dx, dy):
        if not self.over or max(abs(dx), abs(dy)) < metrics.SLOP:
            return
        if abs(dx) > abs(dy):
            claim(gesture)
            offset = int(max(0, min(self.over, self.start - dx)))
            if offset != self.offset:
                self.offset = offset
                self.queue_allocate()

    def do_add(self, child):
        if self.child is not None:
            self.remove(self.child)
        self.child = child
        child.set_parent(self)
        self.queue_resize()

    def do_remove(self, child):
        if child is self.child:
            self.child = None
            child.unparent()

    def do_forall(self, _internals, callback, *data):
        if self.child is not None:
            callback(self.child, *data)

    def do_child_type(self):
        return Gtk.Widget.__gtype__

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_get_preferred_width(self):
        wide = self.child.get_preferred_width() if self.child is not None else (0, 0)
        return min(wide[0], 200), max(min(wide[0], 200), wide[1])

    def do_get_preferred_height(self):
        return self.child.get_preferred_height() if self.child is not None else (0, 0)

    def do_get_preferred_height_for_width(self, width):
        if self.child is None:
            return 0, 0
        return self.child.get_preferred_height_for_width(max(width, self.child.get_preferred_width()[0]))

    def do_size_allocate(self, allocation):
        self.set_allocation(allocation)
        if self.child is None or not self.child.get_visible():
            return
        width = max(allocation.width, self.child.get_preferred_width()[0])
        self.over = width - allocation.width
        self.offset = min(self.offset, self.over)
        rect = Gdk.Rectangle()
        rect.x, rect.y, rect.width, rect.height = allocation.x - self.offset, allocation.y, width, allocation.height
        self.child.size_allocate(rect)


# --------------------------------------------------------------- window --
class Window(Gtk.ApplicationWindow):
    """kiteui.Window on a phone: the whole screen, `header` as a title row,
    what is added under it. The names an app may use for its own things are
    left free: ours are in `kite_phone` (window.Frame)."""

    def __init__(self, title="", default_size=(900, 600), **kwargs):
        super().__init__(**kwargs)
        self._group = Gtk.WindowGroup()         # its questions hold up this window alone (kitemobile/window.py, PhoneWindow)
        self._group.add_window(self)
        frame = window.Frame(self)
        self._kite_body = _Body()
        self._kite_body.show()
        frame.base.pack_start(self._kite_body, True, True, 0)
        frame.base.connect("draw", self._kite_mica)
        self.header = Header(frame, title)
        frame.layers.add_overlay(self.header)
        frame.head_height = lambda: self.header.get_allocated_height() - window.FADE if self.header.get_visible() else 0
        self.header.connect("size-allocate", lambda *_: GLib.idle_add(self._kite_fit))
        for signal in ("show", "hide"):
            self.header.connect(signal, lambda *_: GLib.idle_add(self._kite_fit))
        self.set_title(title)
        self._mica_follow, self._mica_sides = None, []
        frame.on_fit.append(self._kite_fit)
        self._kite_fit()

    def _kite_fit(self):
        top, _right, bottom, _left = self.kite_phone.get_insets()
        header, body = self.header, self._kite_body
        header.bar.set_margin_top(top)
        low = self.kite_phone.low()             # room for the field alone
        header.bar.set_no_show_all(low)
        header.bar.set_visible(not low)
        header.column.set_margin_top(top if low else 0)
        room = header.get_preferred_height()[1] - window.FADE if header.get_visible() else 0
        for side, px in (("top", room + (metrics.SMALL if room else 0)), ("bottom", bottom + self.kite_phone.under())):
            if getattr(body, "get_margin_" + side)() != px:
                getattr(body, "set_margin_" + side)(px)
        return False

    def _kite_mica(self, base, cr):
        if self.header.get_visible():
            glass.paint(base, cr, window._UNDER, height=self.header.get_allocated_height() - window.FADE + window.GLOW)
        return False

    do_show = window.PhoneWindow.do_show

    # -- one child, under the header
    def add(self, child):
        self._kite_body.add(child)

    def remove(self, child):
        if child.get_parent() is self._kite_body:
            self._kite_body.remove(child)

    def get_child(self):
        return self._kite_body.child

    def set_titlebar(self, _bar):
        """There is one already."""

    # -- the title bar's middle
    def set_centre(self, widget):
        frame = self.kite_phone
        group = getattr(widget, "group", widget)
        if isinstance(group, _Group) and len(group.items) <= 5:
            items = group.items if len(group.items) < 4 else [item[:2] for item in group.items]
            group.pill = frame.set_tabs(items, active=group.get_active_id(),
                                        on_change=lambda item: group.buttons[item].set_active(True))
            self.header.set_custom_title(None)
            return
        if frame.tabs is not None:
            frame.set_tabs([])
        self.header.set_custom_title(widget)
        if widget is not None:
            widget.show_all()

    def set_title_tabs(self, tabs):
        self.set_centre(tabs)
        add_class(self, "kite-title-tabbed")

    # -- the kit's own Mica does not depend on where the window is
    def mica_now(self):
        return False

    def mica_moved(self):
        """A phone's windows do not move."""


# ------------------------------------------------------------ side bar --
def _all(widget, kinds):
    found = []

    def walk(w):
        if isinstance(w, kinds):
            found.append(w)
        if isinstance(w, Gtk.Container):
            w.forall(walk)
    walk(widget)
    return found


class SideLayout(Gtk.Stack):
    """kiteui.SideLayout on a phone. `narrow` is always True; open() shows the
    list of places, close() the page."""

    def __init__(self, win, side, page, room=0, tooltip="Menu"):
        super().__init__(transition_type=Gtk.StackTransitionType.NONE, homogeneous=False)
        self.window, self.side, self.page, self.room = win, side, page, room
        self.frame = getattr(win, "kite_phone", None)
        self.header = getattr(win, "header", None)
        self.narrow, self.drawer = True, self
        self.button = widgets.IconButton("go-previous-symbolic", "Back", self._back, side="start")
        self.button.get_child().show()
        self.button.set_no_show_all(True)
        self.slot = Gtk.Overlay()
        self.slot.add(side)
        add_class(self.slot, "km-places")
        fade = add_class(Gtk.Box(valign=Gtk.Align.END), "km-fade")
        fade.set_size_request(-1, metrics.MARGIN)
        fade.show()
        self.slot.add_overlay(fade)
        self.slot.set_overlay_pass_through(fade, True)
        for child in (self.slot, page):
            child.show()
            self.add(child)
        if isinstance(self.header, Header):
            self.header.bar.put(self.button, False, first=True)
        self.as_tabs, self.tab_items = False, None
        for field in _all(side, Gtk.Entry):         # 12 in a laptop's side bar; here it stands over the list's cards
            if field.get_margin_start() == field.get_margin_end() == metrics.GAP:
                field.set_margin_start(metrics.MARGIN)
                field.set_margin_end(metrics.MARGIN)
        self.lists = _all(side, Gtk.ListBox)
        self.looking = 0
        for box in self.lists:
            box.connect("row-activated", lambda _b, row: GLib.idle_add(self._picked, row))
            box.connect("add", self._look_soon)
            box.connect("remove", self._look_soon)
        if self.frame is not None:
            self.frame.steps.append((self._deep, self.open))
        add_class(win, "kite-narrow")
        self._look()
        self.open(first=True)

    def connect_narrow(self, callback):
        GLib.idle_add(lambda: callback(True) and False)

    def set_narrow(self, _want):
        """A phone is always narrow."""

    def _deep(self):
        return not self.as_tabs and self.get_visible_child() is not self.slot

    # -- few and plain places are tabs
    def _look_soon(self, *_):
        if not self.looking:
            self.looking = GLib.idle_add(self._look)

    def _look(self):
        self.looking = 0
        rows = [r for box in self.lists for r in box.get_children()
                if r.get_visible() and r.get_activatable() and words_in(r)]
        rich = [w for w in _all(self.side, (Gtk.Entry, Gtk.Button)) if w.get_visible()]
        want = self.frame is not None and 2 <= len(rows) <= 5 and not rich
        if want:
            items = [(i, words_in(r)) for i, r in enumerate(rows)]
            if self.tab_items != items:
                self.tab_items = items
                self.frame.set_tabs(items, active=next((i for i, r in enumerate(rows) if r.is_selected()), 0),
                                    on_change=lambda i: self._tab(rows[i]))
        elif self.as_tabs:
            self.frame.set_tabs([])
            self.tab_items = None
        if want != self.as_tabs:
            self.as_tabs = want
            if want:
                self._show(self.page)
        return False

    @staticmethod
    def _tab(row):
        box = row.get_parent()
        box.select_row(row)
        box.emit("row-activated", row)

    # -- list and page
    def _title(self, words):
        if isinstance(self.header, Header):
            self.header.set_page(words)

    def _picked(self, row):
        if not self.as_tabs and row.get_parent() is not None:
            self._title(words_in(row))
            self.close()
        return False

    def _show(self, child, kind=None):
        if self.get_visible_child() is child:
            return
        if kind and self.frame is not None and self.get_mapped():
            self.frame.motion.page(kind)
        self.set_visible_child(child)
        self.button.set_visible(child is self.page and not self.as_tabs)
        if self.frame is not None:
            self.frame.pages_changed()

    def is_open(self):
        return False                                # nothing lies over the page

    def open(self, first=False):
        if not self.as_tabs:
            self._title(None)
            self._show(self.slot, None if first else "pop")

    def close(self, at_once=False):
        if not self.as_tabs:
            self._show(self.page, "push")

    def _back(self):
        if self.frame is None or not self.frame.back():
            self.open()


# ---------------------------------------------------- pages and controls --
class _PageTitle(Gtk.Box):
    """A page's title goes up into the title row; its second line stays."""

    def __init__(self, text, subtitle=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.first = kiteui.label(text, "kite-title")
        self.first.set_no_show_all(True)
        self.pack_start(self.first, False, False, 0)
        if subtitle:
            self.pack_start(widgets.Label(subtitle, lines=6, use="second"), False, False, 0)
        self.connect("map", self._mapped)

    def _mapped(self, *_):
        header = getattr(self.get_toplevel(), "header", None)
        if isinstance(header, Header):
            header.set_page(self.first.get_text())
        else:
            self.first.show()


def page(*children, width=720, margin=24, spacing=16, scroll=True):
    """kiteui.page: a column with the phone's margins and distances."""
    column = widgets.Column(*children, margin=metrics.MARGIN if margin else 0)
    column.set_margin_bottom(metrics.WIDE)
    if not scroll:
        holder = Gtk.Box()
        holder.pack_start(column, True, True, 0)
        holder.column = column
        return holder
    scroller = Scroller(column)
    scroller.column = column
    return scroller


class _Group(widgets.Segmented):
    """kiteui.pill_group; a pill at the foot follows it when a window shows it
    there (Window.set_centre)."""
    pill = None

    def set_active_id(self, item_id):
        super().set_active_id(item_id)
        if self.pill is not None and self.pill.get_active_id() != item_id:
            self.pill.set_active_id(item_id)


def pill_group(items, on_change=None, active=None):
    group = _Group(items, on_change, active)
    group.group, group.combo, group.shown_child = group, None, group
    return group


def choice_or_list(group, _items):
    return group


def popup_menu(widget, _event, items):
    actions = [None if item is None else
               (item[3] if len(item) > 3 else None, item[0], item[1], None if item[2] else "off") for item in items]
    return sheet.ActionSheet(widget, sheet.menu_title(widget) or "Actions", actions).open()


def confirm(parent, title, text=None, ok="OK", cancel="Cancel", destructive=False, careful=False):
    return sheet.confirm(parent, title, text, ok=ok, cancel=cancel, danger=destructive)


def message(parent, title, text=None, error=False):
    sheet.message(parent, title, text, error)


def ask_text(parent, title, text=None, value="", ok="OK", placeholder=None, password=False, multiline=False):
    return sheet.ask_text(parent, title, text, value, ok, placeholder, password, multiline)


def dialog_look(dialog):
    """A dialog of an app's own: as wide as the screen, big buttons side by
    side; the compositor brings it up as a sheet."""
    Desktop["dialog_look"](dialog)
    if not dialog.get_realized():
        dialog.set_default_size(metrics.SCREEN[0], -1)
    area = dialog.get_action_area() if hasattr(dialog, "get_action_area") else None
    if isinstance(area, Gtk.ButtonBox):
        area.set_layout(Gtk.ButtonBoxStyle.EXPAND if len(area.get_children()) < 3 else Gtk.ButtonBoxStyle.END)
        area.set_homogeneous(True)
        area.set_spacing(metrics.GAP)
    dialog.connect("show", _dialog_fits)
    window.never_pale(dialog)
    return dialog


def _dialog_fits(dialog):
    """As wide as the screen, and no higher than a sheet may be."""
    width, height = metrics.SCREEN
    parent = dialog.get_transient_for()
    if parent is not None and parent.get_allocated_width() > 1:
        width, height = parent.get_allocated_width(), parent.get_allocated_height()
    dialog.set_resizable(True)                  # one that is not takes the width it would like
    dialog.set_size_request(width, -1)
    dialog.set_default_size(width, min(dialog.get_preferred_height_for_width(width)[1], height - sheet.KEEP))
    dialog.resize(width, min(dialog.get_preferred_height_for_width(width)[1], height - sheet.KEEP))


# -------------------------------------------------- GTK's own pop-ups --
def popover_sheet(popover, parent, title=None):
    """The content of the Gtk.Popover POPOVER in a sheet; it goes back when
    the sheet closes, and popover.popdown() closes the sheet."""
    child = popover.get_child()
    if child is None:
        return None
    one = sheet.Sheet(parent, title or sheet.menu_title(parent))
    for label in _all(child, Gtk.Label):            # a pop-up is as wide as its words, a sheet as the screen
        if not label.get_ellipsize() and label.get_ancestor(Gtk.Button) is None:
            label.set_line_wrap(True)
    popover.remove(child)
    one.add(child)
    popover.kite_sheet = one
    gone = one._gone

    def put_back():
        popover.kite_sheet = None
        if child.get_parent() is one.column:
            one.column.remove(child)
            if popover.get_child() is None:
                popover.add(child)
        popover.emit("closed")
        gone()
    one._gone = put_back
    for button in _all(child, Gtk.ModelButton):
        button.connect("clicked", lambda *_: one.close())
    child.show()
    return one.open()


def _open_menu_button(button):
    menu, popover = button.get_popup(), button.get_popover()
    if menu is not None:
        sheet.menu_sheet(menu, button)
    elif popover is not None:
        popover_sheet(popover, button)
    else:
        return False
    return True


def _tap_opens(widget, opens):
    """A tap on WIDGET runs OPENS() instead of what GTK does with the press."""
    gesture = Gtk.GestureMultiPress.new(widget)
    gesture.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)

    def released(_g, _count, x, y):
        if 0 <= x <= widget.get_allocated_width() and 0 <= y <= widget.get_allocated_height() and widget.is_sensitive():
            GLib.idle_add(lambda: opens() and False)
    gesture.connect("pressed", lambda g, *_: g.set_state(Gtk.EventSequenceState.CLAIMED))
    gesture.connect("released", released)
    widget.kite_tap = gesture


def _wrap(kind, after):
    """Run AFTER(widget) at the end of every KIND(...) made in Python."""
    made = kind.__init__

    def init(self, *args, **kwargs):
        made(self, *args, **kwargs)
        after(self)
    init.__doc__ = made.__doc__
    kind.__init__ = init


KEEP_ABOVE = sheet.KEEP          # what a dialog leaves of the page above it


def _all(widget, kind):
    if isinstance(widget, kind):
        yield widget
    if isinstance(widget, Gtk.Container):
        for child in widget.get_children():
            yield from _all(child, kind)


def _roomy(dialog):
    """A laptop's form on a phone. It may be higher than the screen, or than what the keyboard leaves of it: its title lay
    under the status bar and its buttons under the edge. What is in it scrolls between them. And it may grow while it is
    open (the files to send, a sentence about what went wrong): the compositor gave the window its size, and GTK keeps to
    that; what came was there and could not be seen."""
    if getattr(dialog, "kite_roomy", None) is not None or isinstance(dialog, Gtk.MessageDialog):
        return
    area, actions = dialog.get_content_area(), dialog.get_action_area()
    inside = [c for c in area.get_children() if c is not actions and not actions.is_ancestor(c)]
    dialog.kite_roomy = False
    if not inside or any(isinstance(c, Gtk.ScrolledWindow) for c in inside):
        return                                  # one with a list that scrolls: that is what gives way
    for button in _all(area, Gtk.CheckButton):          # radio buttons are some, too
        for label in _all(button, Gtk.Label):
            label.set_line_wrap(True)
            label.set_xalign(0)
    column = Gtk.Box(orientation=area.get_orientation(), spacing=area.get_spacing())
    for child in inside:
        how = {name: area.child_get_property(child, name) for name in ("expand", "fill", "padding", "pack-type")}
        area.remove(child)
        column.add(child)
        for name, value in how.items():
            column.child_set_property(child, name, value)
    # the space around it was the area's: it moves along, so that what scrolls goes to the edges
    column.set_border_width(area.get_border_width())
    area.set_border_width(0)
    scroller = dialog.kite_roomy = Scroller(column)
    scroller.set_propagate_natural_height(True)
    area.pack_start(scroller, True, True, 0)
    column.show()
    scroller.show()
    parent, state = dialog.get_transient_for(), {"timer": 0, "seen": None}
    own = None
    if parent is not None and not dialog.get_realized() and dialog.get_titlebar() is None:
        # a sheet of the kit's says itself how high it is, also later (sheet._OwnWindow)
        dialog.set_decorated(False)
        if not dialog.get_app_paintable():
            def ground(widget, cr):             # GTK itself takes a window without a frame for one with square corners
                Gtk.render_background(widget.get_style_context(), cr, 0, 0, widget.get_allocated_width(), widget.get_allocated_height())
            dialog.set_app_paintable(True)
            dialog.connect("draw", ground)
        visual = dialog.get_screen().get_rgba_visual()
        if visual is not None:
            dialog.set_visual(visual)
        own = motion.Motion(dialog)
        own.role("sheet")
        own.dismiss("all")
        own.on_dismissed = lambda _reason: dialog.close()

    def fit():
        state["timer"] = 0
        width = dialog.get_allocated_width() if dialog.get_mapped() else metrics.SCREEN[0]
        # with the keyboard up the window under it is as much lower
        height = parent.get_allocated_height() if parent is not None and parent.get_allocated_height() > 1 else metrics.SCREEN[1]
        foot = actions.get_preferred_height_for_width(width)[1] if actions.get_children() else 0
        room = max(96, height - KEEP_ABOVE - foot)
        wish = column.get_preferred_height_for_width(width)[1]
        if (room, wish, foot) != state["seen"]:
            state["seen"] = room, wish, foot
            scroller.set_max_content_height(room)
            if own is not None and dialog.get_mapped():
                dialog.set_size_request(width, -1)
                dialog.resize(width, min(room, wish) + foot)
        return False

    def soon(*_):
        if not state["timer"]:
            state["timer"] = GLib.idle_add(fit)
    column.connect("size-allocate", soon)
    if parent is not None:
        link = parent.connect("size-allocate", soon)
        dialog.connect("destroy", lambda *_: parent.handler_is_connected(link) and parent.disconnect(link))
    dialog.connect("destroy", lambda *_: state["timer"] and GLib.source_remove(state["timer"]))
    fit()


def _scrolled(sw):
    if getattr(sw, "kite_kinetic", None) is None:
        Kinetic(sw)


def _combo(combo):
    if getattr(combo, "kite_tap", None) is None and not combo.get_has_entry():
        _tap_opens(combo, lambda: widgets.open_combo(combo, combo))


def _menu_button(button):
    if getattr(button, "kite_tap", None) is None:
        _tap_opens(button, lambda: _open_menu_button(button))


_done = [False]


def _switches():
    """A switch says that it was turned from inside the frame that ends its slide. Whoever asks something first ("The SIM card's PIN")
    and waits for the answer there never lets that frame end: the window draws nothing any more, and the question is not to be seen.
    So a switch turned by a finger or a key is told of right after that frame; one that the program sets says so at once, as ever."""
    setting = [0]

    def set_active(switch, on, _own=Gtk.Switch.set_active):
        setting[0] += 1
        try:
            _own(switch, on)
        finally:
            setting[0] -= 1

    def connect(switch, signal, handler, *data, _own=Gtk.Switch.connect):
        if signal != "notify::active":
            return _own(switch, signal, handler, *data)

        def heard(*args):
            source = GLib.main_current_source()
            if setting[0] or source is None or "frame_clock" not in (source.get_name() or ""):
                handler(*args)
            else:
                GLib.idle_add(lambda: handler(*args) and False, priority=GLib.PRIORITY_HIGH)
        return _own(switch, signal, heard, *data)
    Gtk.Switch.set_active, Gtk.Switch.connect = set_active, connect


def install(ui):
    """Give the module UI (kiteui) its phone form. Once."""
    if _done[0]:
        return
    _done[0] = True
    look.own_contrast()
    for name, new in (("Window", Window), ("SideLayout", SideLayout), ("Row", widgets.Row), ("Card", widgets.Card),
                      ("page", page), ("page_title", _PageTitle), ("pill_group", pill_group),
                      ("choice_or_list", choice_or_list), ("popup_menu", popup_menu), ("confirm", confirm),
                      ("message", message), ("ask_text", ask_text), ("dialog_look", dialog_look), ("tap_types", oskclient.opens_for)):
        setattr(ui, name, new)
    ui.section_label = widgets.Section
    ui.card_box = lambda child, padding=0: widgets.Panel(child)

    def init(name=None, extra_css=None):
        Desktop["init"](name, extra_css)
        look.load()
    ui.init = init
    ui.fit_to_screen = lambda width, height, widget=None: (width, height)

    _wrap(Gtk.ScrolledWindow, _scrolled)
    Gtk.ScrolledWindow.set_overlay_scrolling = lambda _sw, _on: None        # scroll.Bar draws it
    _switches()
    _wrap(Gtk.Scale, widgets.tame_slider)
    _wrap(Gtk.ComboBox, _combo)
    _wrap(Gtk.ComboBoxText, _combo)
    _wrap(Gtk.MenuButton, _menu_button)
    _wrap(Gtk.Dialog, lambda dialog: add_class(dialog, "km-window", "km-dialog"))
    for name in ("show", "show_all", "present", "run"):
        def shown(dialog, *args, _own=getattr(Gtk.Dialog, name)):
            _roomy(dialog)
            return _own(dialog, *args)
        setattr(Gtk.Dialog, name, shown)
    _wrap(Gtk.MessageDialog, lambda dialog: add_class(dialog, "km-window", "km-dialog"))
    Gtk.Menu.popup_at_pointer = lambda menu, _event=None: sheet.menu_sheet(menu) and None
    Gtk.Menu.popup_at_widget = lambda menu, widget, *_how: sheet.menu_sheet(menu, widget) and None
    Gtk.Menu.popup_at_rect = lambda menu, *_how: sheet.menu_sheet(menu) and None
    Gtk.Popover.popup = lambda popover: popover_sheet(popover, popover.get_relative_to()) and None

    def popdown(popover, _own=Gtk.Popover.popdown):
        one = getattr(popover, "kite_sheet", None)
        if one is not None:
            one.close()
        else:
            _own(popover)
    Gtk.Popover.popdown = popdown

    def set_tooltip_text(widget, text, _own=Gtk.Widget.set_tooltip_text):
        _own(widget, text)
        if text and isinstance(widget, (Gtk.Button, Gtk.Scale, Gtk.Entry)) and not words_in(widget):
            widgets.set_name(widget, text.split(" (")[0])       # without its key
    Gtk.Widget.set_tooltip_text = set_tooltip_text
    from . import chooser
    chooser.install()
