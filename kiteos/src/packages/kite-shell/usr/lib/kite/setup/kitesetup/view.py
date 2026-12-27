"""The setup's screen: the frosted login background, the card in the middle
(the page's picture, title and words on the left with the dots of the
pages; the page itself on the right, Back / Skip / Next under it) and the
corners (Accessibility and Keyboard bottom left; the network, the battery
and the power button bottom right), as the mock-ups (boards 10-17).

Also the small pieces the pages share: PickRow (a row of a list with a tick
for the chosen one), Chooser (a search box over such a list), field().
"""
import os
import unicodedata

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402

import kiteui as ui  # noqa: E402

CARD = (1040, 600)          # px, the card where the screen has room
SIDE = 360                  # px, the card's left part
CORNERS = 60                # px, the corners' row at the bottom
DOTS = 8
CHUNK = 40                  # rows a list adds at a time while idle
CSS = os.environ.get("KITE_SETUP_CSS", "/usr/share/kite/shell/setup.css")
_icons = None


def icon(names, size):
    """The first of NAMES the icon theme has, at SIZE px."""
    global _icons
    _icons = _icons or Gtk.IconTheme.get_default()
    for name in names:
        if _icons.has_icon(name):
            return ui.icon_image(name, size)
    return ui.icon_image(names[0] if names else "image-missing", size)


def set_icon(image, names, size):
    global _icons
    _icons = _icons or Gtk.IconTheme.get_default()
    name = next((n for n in names if _icons.has_icon(n)), names[0])
    image.set_from_icon_name(name, Gtk.IconSize.BUTTON)
    image.set_pixel_size(size)


def label(text, *classes, wrap=False, xalign=0.0, width=None):
    widget = ui.label(text, *classes, wrap=wrap, xalign=xalign)
    if wrap and width:
        widget.set_max_width_chars(width)
    return widget


def field(caption, widget):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    words = label(caption, "kite-row-title")
    words.set_mnemonic_widget(widget)
    box.pack_start(words, False, False, 0)
    box.pack_start(widget, False, False, 0)
    return box


def vbox(*children, spacing=14):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
    for child in children:
        if child is not None:
            box.pack_start(child, False, False, 0)
    return box


def scrolled(widget):
    """WIDGET, scrolling up and down where it is higher than its place."""
    scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
    scroller.add(widget)
    scroller.show_all()
    scroller.connect("size-allocate", lambda *_a: GLib.idle_add(show_focus, scroller))
    return scroller


def show_focus(scroller):
    """What has the keyboard stays in sight when the room changes (the on-screen keyboard comes, an error is said)."""
    top, inner = scroller.get_toplevel(), scroller.get_child().get_child()
    focus = top.get_focus() if isinstance(top, Gtk.Window) else None
    room = scroller.get_allocated_height()
    if focus is not None and focus.is_ancestor(inner) and room != getattr(scroller, "room", room):
        y = focus.translate_coordinates(inner, 0, 0)[1]
        scroller.get_vadjustment().clamp_page(y - 28, y + focus.get_allocated_height() + 8)     # with the words over it
    scroller.room = room
    return GLib.SOURCE_REMOVE


def fold(text):
    """Lower case without accents, for searching."""
    return unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii").casefold()


class PickRow(Gtk.ListBoxRow):
    """A row of a list: an optional icon, the title (and a line under it),
    a tick when it is the chosen one, an optional widget at the end."""

    def __init__(self, key, title, subtitle=None, icon_names=None, end=None, search=""):
        super().__init__()
        self.key = key
        self.search = fold("%s %s %s" % (title, subtitle or "", search))
        ui.add_class(self, "kx-pick")
        box = ui.add_class(Gtk.Box(spacing=12), "kite-row")
        self.icon = None
        if icon_names:
            self.icon = icon(icon_names, 20)
            box.pack_start(self.icon, False, False, 0)
        self.lead = Gtk.Image()             # a picture only the chosen row shows (Chooser's chosen_icon)
        self.lead.set_no_show_all(True)
        box.pack_start(self.lead, False, False, 0)
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        words.set_valign(Gtk.Align.CENTER)
        self.title = label(title, "kite-row-title", "kx-pick-title")
        self.title.set_ellipsize(Pango.EllipsizeMode.END)
        words.pack_start(self.title, False, False, 0)
        self.subtitle = label(subtitle or "", "kite-row-subtitle")
        self.subtitle.set_ellipsize(Pango.EllipsizeMode.END)
        self.subtitle.set_no_show_all(not subtitle)
        words.pack_start(self.subtitle, False, False, 0)
        box.pack_start(words, True, True, 0)
        self.tick = ui.add_class(ui.icon_image("object-select-symbolic", 16), "kx-tick")
        self.tick.set_no_show_all(True)
        box.pack_end(self.tick, False, False, 0)
        self.end = end
        if end is not None:
            end.set_valign(Gtk.Align.CENTER)
            box.pack_end(end, False, False, 0)
        self.add(box)
        self.get_accessible().set_name(title)

    def set_chosen(self, on, lead=None):
        self.tick.set_visible(on)
        if lead and on:
            set_icon(self.lead, lead, 20)
        self.lead.set_visible(bool(lead and on))

    def set_subtitle(self, text):
        self.subtitle.set_text(text or "")
        self.subtitle.set_visible(bool(text))


class Chooser(Gtk.Box):
    """A search box over a list of rows; choosing one calls ON_CHOOSE(key).
    ITEMS: [(key, title, subtitle, search words)]; FIRST: keys shown before
    the rest (in that order); the chosen one is ticked and shown first.

    The chosen row, FIRST and the first CHUNK rows are made at once, the
    rest CHUNK at a time while the main loop is idle: hundreds of rows at
    once took most of a second on a Celeron N4020."""

    def __init__(self, placeholder, items, chosen, on_choose, first=(), chosen_icon=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.on_choose = on_choose
        self.chosen = chosen
        self.first = list(first)
        self.chosen_icon = chosen_icon
        self.search = ui.search_entry(placeholder)
        self.search.set_hexpand(True)
        self.search.connect("search-changed", lambda _e: self.refilter())
        self.search.connect("activate", self.on_search_enter)
        self.search.connect("stop-search", lambda _e: self.search.set_text(""))
        self.pack_start(self.search, False, False, 0)
        self.list = ui.Card()
        ui.add_class(self.list, "kx-list")
        self.list.set_filter_func(self.keep)
        self.list.set_sort_func(self.order)
        self.list.connect("row-activated", lambda _l, row: self.choose(row.key))
        self.rows = {}
        self.rank = {item[0]: n for n, item in enumerate(items)}
        early = {chosen, *self.first}
        self.pending = [i for i in items if i[0] in early] + [i for i in items if i[0] not in early]
        self.filling = 0
        self.add_rows(len(early) + CHUNK)
        if self.pending:
            self.filling = GLib.idle_add(self.fill_more, priority=GLib.PRIORITY_DEFAULT_IDLE)
        scroll = ui.add_class(Gtk.ScrolledWindow(), "kx-scroll")
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_vexpand(True)
        scroll.add(self.list)
        self.scroll = scroll
        self.pack_start(scroll, True, True, 0)
        self.connect("destroy", lambda _w: self.filling and GLib.source_remove(self.filling))

    def add_rows(self, count):
        made, self.pending = self.pending[:count], self.pending[count:]
        for key, title, subtitle, words in made:
            row = PickRow(key, title, subtitle, search=words or "")
            self.rows[key] = row
            self.list.add(row)
            row.show_all()
            row.set_chosen(key == self.chosen, self.chosen_icon)

    def fill_more(self):
        self.add_rows(CHUNK)
        if self.pending:
            return GLib.SOURCE_CONTINUE
        self.filling = 0
        return GLib.SOURCE_REMOVE

    def finish_now(self):
        """Every row made (tests, and before a search picks the first match)."""
        if self.pending:
            self.add_rows(len(self.pending))
        if self.filling:
            GLib.source_remove(self.filling)
            self.filling = 0

    def keep(self, row):
        text = fold(self.search.get_text().strip())
        return not text or all(word in row.search for word in text.split())

    def order(self, a, b):
        def place(row):
            if row.key == self.chosen:
                return (0, 0)
            if row.key in self.first:
                return (1, self.first.index(row.key))
            return (2, self.rank[row.key])
        return (place(a) > place(b)) - (place(a) < place(b))

    def refilter(self):
        self.list.invalidate_filter()
        self.scroll.get_vadjustment().set_value(0)

    def on_search_enter(self, _entry):
        """Enter in the search box picks the first row shown (an empty box
        picks nothing: the page may take Enter as Next)."""
        if not self.search.get_text().strip():
            return
        self.finish_now()
        index = 0
        while True:
            row = self.list.get_row_at_index(index)
            if row is None:
                return
            if self.keep(row):
                self.choose(row.key)
                return
            index += 1

    def mark(self):
        for key, row in self.rows.items():
            row.set_chosen(key == self.chosen, self.chosen_icon)
        self.list.invalidate_sort()

    def set_chosen(self, key):
        self.chosen = key
        self.mark()
        self.scroll.get_vadjustment().set_value(0)

    def choose(self, key):
        self.set_chosen(key)
        self.on_choose(key)

    def show_all_rows(self):
        self.search.set_text("")


class Frame(Gtk.Overlay):
    """One screen of setup. BACKGROUND: the login background picture."""

    def __init__(self, background, on_back, on_skip, on_primary):
        super().__init__()
        from kitelock import ui as lockui
        self.backdrop = lockui.Backdrop(background, sharp=False)
        self.add(self.backdrop)

        self.card = ui.add_class(Gtk.Box(), "kx-card")
        # Its place comes from its margins (fit_card), so nothing that is on a page can make it larger.

        side = ui.add_class(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14), "kx-side")
        side.set_size_request(SIDE, -1)
        self.side = side
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        inner.set_margin_start(36)
        inner.set_margin_end(32)
        inner.set_margin_top(36)
        inner.set_margin_bottom(32)
        inner.pack_start(label("SET UP KITEOS", "kx-step"), False, False, 0)
        self.big = ui.add_class(Gtk.Image(), "kx-big-icon")
        self.big.set_halign(Gtk.Align.START)
        self.big.set_margin_top(48)
        self.big_size = 96
        inner.pack_start(self.big, False, False, 0)
        self.title = label("", "kx-title", wrap=True, width=15)
        inner.pack_start(self.title, False, False, 0)
        self.text = label("", "kx-text", wrap=True, width=30)
        self.text.set_no_show_all(True)
        inner.pack_start(self.text, False, False, 0)
        self.dots = Gtk.Box(spacing=6)
        self.dots.set_valign(Gtk.Align.END)
        for _n in range(DOTS):
            self.dots.pack_start(ui.add_class(Gtk.Box(), "kx-dot"), False, False, 0)
        inner.pack_end(self.dots, False, False, 0)
        side.pack_start(scrolled(inner), True, True, 0)
        self.card.pack_start(side, False, False, 0)

        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        right.set_hexpand(True)
        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(150)
        self.stack.set_margin_start(36)
        self.stack.set_margin_end(36)
        self.stack.set_margin_top(36)
        self.stack.set_margin_bottom(20)
        self.stack.set_vexpand(True)
        right.pack_start(self.stack, True, True, 0)
        bar = ui.add_class(Gtk.Box(spacing=10), "kx-bar")
        bar.set_margin_start(24)
        bar.set_margin_end(24)
        inside = self.inside = Gtk.Box(spacing=10)
        inside.set_size_request(-1, 36)         # as tall with no button as with one
        inside.set_margin_top(16)
        inside.set_margin_bottom(18)
        self.spinner = Gtk.Spinner()
        self.spinner.set_no_show_all(True)
        said = Gtk.Box(spacing=10)
        said.pack_start(self.spinner, False, False, 0)
        self.status = ui.label("", "kx-text", lines=3)
        self.status.set_no_show_all(True)
        said.pack_start(self.status, True, True, 0)
        inside.pack_start(said, True, True, 0)
        said.show()
        actions = Gtk.Box(spacing=10, halign=Gtk.Align.END, valign=Gtk.Align.CENTER)
        inside.pack_end(actions, False, False, 0)
        actions.show()
        # Left to right: Back, Skip, Next (packed from the end).
        self.primary = ui.add_class(ui.pill_button("Next", suggested=True), "kx-big-btn")
        self.primary.set_can_default(True)
        self.skip = ui.add_class(ui.pill_button("Skip"), "kx-big-btn")
        self.back = ui.add_class(ui.pill_button("Back", flat=True), "kx-big-btn")
        for button, callback in ((self.primary, on_primary), (self.skip, on_skip), (self.back, on_back)):
            button.set_no_show_all(True)
            button.connect("clicked", lambda _b, c=callback: c())
            actions.pack_end(button, False, False, 0)
        bar.pack_start(inside, True, True, 0)
        bar.set_no_show_all(True)
        inside.show()
        self.bar = bar
        right.pack_end(bar, False, False, 0)
        self.card.pack_start(right, True, True, 0)
        self.add_overlay(self.card)

        self.left = Gtk.Box(spacing=8, halign=Gtk.Align.START, valign=Gtk.Align.END)
        self.left.set_margin_start(20)
        self.left.set_margin_bottom(16)
        self.add_overlay(self.left)
        self.right = Gtk.Box(spacing=8, halign=Gtk.Align.END, valign=Gtk.Align.END)
        self.right.set_margin_end(20)
        self.right.set_margin_bottom(16)
        self.add_overlay(self.right)
        self.keyboard = None
        self.connect("size-allocate", self.on_size)
        self.size = (0, 0)
        self.keys = 0

    # ---- the card --
    def on_size(self, _widget, rect):
        if (rect.width, rect.height) == self.size:
            return
        self.size = (rect.width, rect.height)
        if self.keyboard is not None:
            self.keyboard.fit(rect.width, rect.height)
            if self.keys:                       # its keys have another height now
                self.keys = self.keyboard.keys_height()
        GLib.idle_add(lambda: (self.lift_corners(), self.fit_card(), False)[2])

    def fit_card(self):
        """The card's size and place for the screen: in the middle, above the corners' row, and above the on-screen
        keyboard while that shows. A low card has a smaller picture, or none; a narrow one has what it says above its
        buttons. What does not fit scrolls (scrolled())."""
        width, height = self.size
        if not width:
            return
        bottom = height - self.keys - CORNERS
        w = min(CARD[0], width - (48 if width > 700 else 16))
        h = min(CARD[1], height - 150 if not self.keys else bottom - 24)
        h = max(h, min(420, bottom - 24))
        top = (bottom - h) // 2 if self.keys else max(12, min((height - h) // 2, bottom - h))
        for edge, room in (("start", (width - w) // 2), ("end", width - w - (width - w) // 2), ("top", top),
                           ("bottom", height - top - h)):
            getattr(self.card, "set_margin_" + edge)(max(0, room))
        side = SIDE if w >= 900 else max(190, w * 32 // 100)
        self.side.set_size_request(side, -1)
        self.big_size = 96 if h >= 470 else 48 if h >= 330 else 0
        self.big.set_pixel_size(self.big_size or 48)
        self.big.set_margin_top(48 if h >= 470 else 0)
        self.big.set_visible(self.big_size > 0)
        low = h < 330
        self.stack.set_margin_top(12 if low else 36)
        self.stack.set_margin_bottom(6 if low else 20)
        self.inside.set_margin_top(8 if low else 16)
        self.inside.set_margin_bottom(8 if low else 18)
        narrow = w - side < 620
        self.inside.set_orientation(Gtk.Orientation.VERTICAL if narrow else Gtk.Orientation.HORIZONTAL)
        context = self.card.get_style_context()
        (context.add_class if narrow else context.remove_class)("kx-narrow")

    def show_page(self, page, widget, animate=True):
        if self.stack.get_child_by_name(page.id) is None:
            widget.show_all()
            shown = scrolled(widget)
            shown.show()
            self.stack.add_named(shown, page.id)
        kind = Gtk.StackTransitionType.CROSSFADE if animate else Gtk.StackTransitionType.NONE
        self.stack.set_visible_child_full(page.id, kind)
        self.set_side(page.icon_names(), page.title_text(), page.text_text(), page.dot)

    def set_side(self, icon_names, title, text, dot):
        set_icon(self.big, icon_names, self.big_size or 48)
        self.title.set_text(title)
        self.text.set_text(text or "")
        self.text.set_visible(bool(text))
        for n, box in enumerate(self.dots.get_children()):
            context = box.get_style_context()
            (context.add_class if n == dot else context.remove_class)("on")

    def set_buttons(self, back=True, skip=None, primary="Next", primary_ok=True):
        self.back.set_visible(bool(back))
        self.skip.set_visible(bool(skip))
        if skip:
            self.skip.set_label(skip)
        self.primary.set_visible(bool(primary))
        if primary:
            self.primary.set_label(primary)
        self.primary_ok = primary_ok
        self.primary.set_sensitive(primary_ok and not self.spinner.get_visible())
        self.show_bar()
        if primary and self.primary.get_toplevel() is not None and self.primary.get_realized():
            self.primary.grab_default()

    def show_bar(self):
        """The bar only while it has something on it (not on Getting ready)."""
        self.bar.set_visible(any(w.get_visible() for w in (self.back, self.skip, self.primary, self.status)))

    def set_busy(self, text=None):
        """Words and a spinner at the bar's left while something works
        (TEXT), or nothing (None); the buttons wait meanwhile."""
        busy = text is not None
        self.status.get_style_context().remove_class("kx-error")
        self.spinner.set_visible(busy)
        (self.spinner.start if busy else self.spinner.stop)()
        self.status.set_text(text or "")
        self.status.set_visible(bool(text))
        self.back.set_sensitive(not busy)
        self.skip.set_sensitive(not busy)
        self.primary.set_sensitive(not busy and getattr(self, "primary_ok", True))
        self.show_bar()

    def say(self, text, error=True):
        """A line at the bar's left (an error in red), or nothing."""
        self.spinner.stop()
        self.spinner.hide()
        context = self.status.get_style_context()
        (context.add_class if error else context.remove_class)("kx-error")
        self.status.set_text(text or "")
        self.status.set_visible(bool(text))
        self.show_bar()

    # ---- the corners --
    def corner_button(self, icon_names, words=None, toggle=False, menu=None):
        if menu is not None:
            button = Gtk.MenuButton()
            button.set_popover(menu)
            button.set_direction(Gtk.ArrowType.UP)
        else:
            button = Gtk.ToggleButton() if toggle else Gtk.Button()
        ui.add_class(button, "kx-corner-btn")
        box = Gtk.Box(spacing=6)
        box.pack_start(ui.add_class(icon(icon_names, 16), "kx-corner"), False, False, 0)
        if words:
            box.pack_start(label(words, "kx-corner"), False, False, 0)
            button.get_accessible().set_name(words)
        button.add(box)
        button.set_focus_on_click(False)
        return button

    def status_chip(self):
        """A corner item that shows something (the network, the battery)."""
        box = ui.add_class(Gtk.Box(spacing=6), "kx-corner-btn")
        image = ui.add_class(Gtk.Image(), "kx-corner")
        words = label("", "kx-corner")
        words.set_no_show_all(True)
        box.pack_start(image, False, False, 0)
        box.pack_start(words, False, False, 0)
        box.set_no_show_all(True)
        box.image, box.words = image, words
        return box

    def add_keyboard(self, panel):
        """The on-screen keyboard at the very bottom; the card and the
        corners move up above it while it shows."""
        self.keyboard = panel
        self.add_overlay(panel)
        panel.show()

    def lift_corners(self):
        """The corners' row above the on-screen keyboard."""
        for box in (self.left, self.right):
            box.set_margin_bottom(16 + self.keys)

    def place_keyboard(self, up):
        self.keys = self.keyboard.keys_height() if (self.keyboard is not None and up) else 0
        self.lift_corners()
        self.fit_card()
        if self.keyboard is not None:
            self.keyboard.set_reveal_child(bool(up))


def load_css():
    """kite-ui.css (kiteui.init), the login screen's accent, then ours."""
    screen = Gdk.Screen.get_default()
    if screen is None:
        return
    for step, p in enumerate((os.environ.get("KITE_SETUP_ACCENT", "/var/lib/kite/login-accent.css"), CSS)):
        if not p or not os.path.isfile(p):
            continue
        provider = Gtk.CssProvider()
        try:
            provider.load_from_path(p)
        except GLib.Error as e:
            print("kite-setup: %s: %s" % (p, e.message))
            continue
        Gtk.StyleContext.add_provider_for_screen(screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 2 + step)
