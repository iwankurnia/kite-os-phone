"""The two rows under the tabs, as in Windows 11's File Explorer.

The address row: Back, Forward, Up and Refresh as one group of compact
buttons, the path bar (the place's icon, then its parts with "›" between
them; click a part to go there, click the empty end or press Ctrl+L to type
a path) taking the free width, and the search field (280 px, about a
quarter of the default window, while there is room) at its right. In a
narrow window the search field is a button, the path loses its leading
parts whole, and the command row loses its labels, then its edit buttons
(into "…").

The command row: New (a menu), Cut, Copy, Paste, Rename and Delete as icon
buttons, Select (selection mode: tick boxes, for touch), then Sort, View and
"…" menus. Sort and View are Windows 11's: every choice with its picture and
its key, the chosen one marked with a dot, and View's "Show" submenu for the
panes, tick boxes, extensions and hidden items (sort_menu, view_menu; the
right-click menu's "Sort by" and "View" are the same menus). The buttons follow the window's
actions ("win.cut" ...), so they are greyed out exactly when the action is
(nothing selected, a read-only folder)."""
import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gio, GLib, GObject, Gtk, Pango  # noqa: E402

import kiteui  # noqa: E402

SORT_LABELS = (("name", "Name"), ("date", "Date modified"), ("created", "Date created"), ("type", "Type"),
               ("size", "Size"))
VIEW_LABELS = (("xlarge", "Extra large icons"), ("large", "Large icons"), ("icons", "Medium icons"),
               ("list", "List"), ("details", "Details"), ("tiles", "Tiles"))
SORT_ICONS = {"name": "kite-files-sort-name-symbolic", "date": "document-open-recent-symbolic",
              "created": "appointment-new-symbolic", "type": "text-x-generic-symbolic",
              "size": "kite-files-sort-size-symbolic"}
# each layout's picture (also the View button's while it is chosen) and its key,
# Windows' Ctrl+Shift+1 ... 7 (4, Small icons, and 8, Content, are not here)
VIEW_ICONS = {"xlarge": "kite-files-view-xlarge-symbolic", "large": "view-grid-symbolic",
              "icons": "kite-files-view-medium-symbolic", "list": "view-list-symbolic",
              "details": "kite-files-view-details-symbolic", "tiles": "kite-files-view-tiles-symbolic"}
VIEW_KEYS = {"xlarge": "1", "large": "2", "icons": "3", "list": "5", "details": "6", "tiles": "7"}
MAX_PARTS = 6
PATH_END = 24                 # px of empty path bar kept after the last part
SEARCH_WIDTH = 280             # px, the search field while there is room
SEARCH_MIN = 96               # px, its least (in practice ~190 at COMPACT_WIDTH, below which it moves)
COMPACT_WIDTH = 560           # px, a toolbar narrower than this has a search button for the field

# The menus' icons and keys (A4-27): the common commands carry their icon
# and every command with a key shows it at the right, as in Windows 11.
# The keys are the ones FilesWindow._key answers.
MENU_DECOR = {
    "win.open": ("document-open-symbolic", "Return"),
    "win.open-new-tab": ("tab-new-symbolic", "<Control>Return"),
    "win.open-new-window": ("window-new-symbolic", None),
    "win.cut": ("edit-cut-symbolic", "<Control>x"),
    "win.copy": ("edit-copy-symbolic", "<Control>c"),
    "win.paste": ("edit-paste-symbolic", "<Control>v"),
    "win.paste-into": ("edit-paste-symbolic", None),
    "win.duplicate": ("edit-copy-symbolic", None),
    "win.rename": ("document-edit-symbolic", "F2"),
    "win.trash": ("user-trash-symbolic", "Delete"),
    "win.remove": ("edit-delete-symbolic", "Delete"),
    "win.delete": ("edit-delete-symbolic", "<Shift>Delete"),
    "win.restore": ("edit-undo-symbolic", None),
    "win.empty-trash": ("user-trash-symbolic", None),
    "win.properties": ("document-properties-symbolic", "<Alt>Return"),
    "win.properties-here": ("document-properties-symbolic", "<Alt>Return"),
    "win.copy-path": ("insert-link-symbolic", "<Control><Shift>c"),
    "win.open-folder": ("folder-open-symbolic", None),
    "win.extract-here": ("package-x-generic-symbolic", None),
    "win.extract-to": ("package-x-generic-symbolic", None),
    "win.wallpaper": ("preferences-desktop-wallpaper-symbolic", None),
    "win.new-text-file": ("document-new-symbolic", None),
    "win.folder-with": (None, None),
    "win.select-all": ("edit-select-all-symbolic", "<Control>a"),
    "win.start-selecting": ("object-select-symbolic", None),
    "win.done-selecting": ("object-select-symbolic", None),
    "win.reload": ("view-refresh-symbolic", "F5"),
    "win.new-folder": ("folder-new-symbolic", "<Control><Shift>n"),
    "win.new-window": ("window-new-symbolic", "<Control>n"),
    "win.bookmark": ("starred-symbolic", "<Control>d"),
    "win.terminal-here": ("utilities-terminal-symbolic", None),
    "win.terminal": ("utilities-terminal-symbolic", None),
    "win.compress": ("package-x-generic-symbolic", None),
    "win.show-contents": ("package-x-generic-symbolic", None),
    "win.show-hidden": ("view-reveal-symbolic", "<Control>h"),
    "win.preview": ("kite-files-preview-pane-symbolic", "<Alt>p"),
    "win.navigation-pane": ("kite-files-navigation-pane-symbolic", None),
    "win.select-mode": ("kite-files-check-boxes-symbolic", None),
    "win.extensions": ("kite-files-extensions-symbolic", None),
    "win.compact-view": ("kite-files-compact-symbolic", None),
    "win.sort-order": (None, None),
}
for _key, _icon in SORT_ICONS.items():
    MENU_DECOR["win.sort::" + _key] = (_icon, None)
for _key, _icon in VIEW_ICONS.items():
    MENU_DECOR["win.view::" + _key] = (_icon, "<Control><Shift>" + VIEW_KEYS[_key])
MENU_DECOR["win.sort-order::ascending"] = ("view-sort-ascending-symbolic", None)
MENU_DECOR["win.sort-order::descending"] = ("view-sort-descending-symbolic", None)


def menu_item(label, action):
    """A Gio.MenuItem with its icon and key from MENU_DECOR."""
    item = Gio.MenuItem.new(label, action)
    action = action or ""
    icon, accel = MENU_DECOR.get(action, None) or MENU_DECOR.get(action.split("::")[0], (None, None))
    if icon:
        item.set_icon(Gio.ThemedIcon.new(icon))
    if accel:
        item.set_attribute_value("accel", GLib.Variant.new_string(accel))
    return item


def add(menu, label, action):
    menu.append_item(menu_item(label, action))


SUBMENU_ICONS = {"Open with": "view-app-grid-symbolic", "Sort by": "view-sort-ascending-symbolic",
                 "View": "view-grid-symbolic", "New": "document-new-symbolic", "Show": "view-reveal-symbolic"}


def submenu_item(label, submenu):
    """A submenu entry with its icon, so its words line up with the others."""
    item = Gio.MenuItem.new_submenu(label, submenu)
    if label in SUBMENU_ICONS:
        item.set_icon(Gio.ThemedIcon.new(SUBMENU_ICONS[label]))
    return item


def show_submenu_icons(menu):
    """GTK 3 draws a model's icon on ordinary items only, never on an item
    that opens a submenu ("Open with", "Sort by", "View", "New"), whose words
    then start left of the others' (A4-27). Give those items the icon here,
    through the menu item's own "icon" property, in MENU and its submenus."""
    for child in menu.get_children():
        sub = child.get_submenu() if isinstance(child, Gtk.MenuItem) else None
        if sub is None:
            continue
        try:
            text = child.get_property("text")
        except TypeError:                    # not a model item: leave it
            text = None
        if text in SUBMENU_ICONS:
            child.set_property("icon", Gio.ThemedIcon.new(SUBMENU_ICONS[text]))
        show_submenu_icons(sub)
    return menu


def windows_keys(menu):
    """Keys written as Windows writes them: GTK 3 puts Shift first
    ("Shift+Ctrl+1"), Windows Ctrl ("Ctrl+Shift+1"). Each such key in MENU
    and its submenus moves from the item's GtkAccelLabel to a plain label at
    its right (class kite-files-key, files-menus.css)."""
    both = Gdk.ModifierType.SHIFT_MASK | Gdk.ModifierType.CONTROL_MASK
    for child in menu.get_children():
        if not isinstance(child, Gtk.MenuItem):
            continue
        sub = child.get_submenu()
        if sub is not None:
            windows_keys(sub)
        box = child.get_child()
        if not isinstance(box, Gtk.Box):
            continue
        for label in box.get_children():
            if not isinstance(label, Gtk.AccelLabel):
                continue
            key, mods = label.get_accel()
            if not key or (mods & both) != both:
                continue
            text = "Ctrl+Shift+" + Gtk.accelerator_get_label(key, mods & ~both)
            label.set_accel(0, 0)
            # GtkModelMenuItem packs its label at the box's end: the name
            # keeps the room on the left, the key goes after it
            for part in box.get_children():
                box.child_set_property(part, "pack-type", Gtk.PackType.START)
                if isinstance(part, Gtk.Image):
                    box.reorder_child(part, 0)
            box.child_set_property(label, "expand", True)
            label.set_xalign(0.0)
            shown = Gtk.Label(label=text, xalign=1.0)
            kiteui.add_class(shown, "kite-files-key")
            box.pack_end(shown, False, False, 0)
            shown.show()
    return menu


def menu_look(menu):
    """Files' look on a menu made from a model: the submenus' pictures
    (show_submenu_icons), Windows' key order (windows_keys) and the class
    kite-files-menu on it and on its submenus (files.css, files-menus.css)."""
    show_submenu_icons(menu)
    windows_keys(menu)

    def mark(m):
        kiteui.add_class(m, "kite-files-menu")
        for child in m.get_children():
            sub = child.get_submenu() if isinstance(child, Gtk.MenuItem) else None
            if sub is not None:
                mark(sub)
    mark(menu)
    return menu


def _icon_button(icon, tooltip, action=None):
    b = kiteui.round_button(icon, tooltip, compact=True)
    kiteui.add_class(b, "kite-files-tool")
    b.set_focus_on_click(False)       # Tab reaches it; a click leaves the keys with the files
    if action:
        b.set_action_name(action)
    return b


def menu_button(label, icon, model, tooltip=None, chevron=True):
    """A command-row menu button: icon, label, a small arrow; MODEL opens as
    an ordinary menu (the same as the right-click menus). TOOLTIP only for
    one without a LABEL (its words are on screen otherwise)."""
    b = Gtk.MenuButton()
    b.set_use_popover(False)
    b.set_focus_on_click(False)       # Tab reaches it; a click leaves the keys with the files
    kiteui.add_class(b, "kite-round", "flat", "compact", "kite-files-tool",
                     "labelled" if label else None)
    box = Gtk.Box(spacing=6)
    box.pack_start(kiteui.icon_image(icon, 16), False, False, 0)
    if label:
        box.pack_start(Gtk.Label(label=label), False, False, 0)
    if chevron:
        arrow = kiteui.icon_image("pan-down-symbolic", 16)
        kiteui.add_class(arrow, "kite-files-chevron")
        box.pack_start(arrow, False, False, 0)
    box.set_halign(Gtk.Align.CENTER)
    b.add(box)
    b.set_valign(Gtk.Align.CENTER)
    b.set_menu_model(model)
    menu = b.get_popup()
    if menu is not None:
        menu_look(menu)
    if tooltip and not label:
        b.set_tooltip_text(tooltip)
    return b


def toggle_button(label, icon, action, tooltip=None):
    """A command-row button that stays pressed while its window action's
    boolean state is on (Select: selection mode). TOOLTIP only for one
    without a LABEL (its words are on screen otherwise)."""
    b = Gtk.ToggleButton()
    b.set_focus_on_click(False)
    kiteui.add_class(b, "kite-round", "flat", "compact", "kite-files-tool", "labelled" if label else None)
    box = Gtk.Box(spacing=6)
    box.pack_start(kiteui.icon_image(icon, 16), False, False, 0)
    if label:
        box.pack_start(Gtk.Label(label=label), False, False, 0)
    elif tooltip:
        b.set_tooltip_text(tooltip)
    box.set_halign(Gtk.Align.CENTER)
    b.add(box)
    b.set_valign(Gtk.Align.CENTER)
    b.set_action_name(action)
    return b


def separator():
    sep = Gtk.Box()
    kiteui.add_class(sep, "kite-files-tool-sep")
    sep.set_valign(Gtk.Align.CENTER)
    return sep


class Crumbs(Gtk.Container):
    """The path's parts, "›" then the part, left to right. Given less than
    their width, the leading parts are left out whole (a separator and its
    part together), the last one stays and is ellipsized if it must be."""
    __gtype_name__ = "KiteFilesCrumbs"
    kids = ()

    def __init__(self):
        super().__init__()
        self.set_has_window(False)
        self.kids = []

    def do_add(self, child):
        self.kids.append(child)
        child.set_parent(self)
        self.queue_resize()

    def do_remove(self, child):
        if child in self.kids:
            self.kids.remove(child)
            child.unparent()
            self.queue_resize()

    def do_forall(self, _include_internals, callback, *data):
        for child in list(self.kids):
            callback(child, *data)

    def do_child_type(self):
        return Gtk.Widget.__gtype__

    def pack_start(self, child, *_):
        self.add(child)

    def get_children(self):
        return list(self.kids)

    def _shown(self):
        return [c for c in self.kids if c.get_visible()]

    def do_get_preferred_width(self):
        shown = self._shown()
        if not shown:
            return 0, 0
        last = shown[-2:]                    # the last "›" and part
        return (sum(c.get_preferred_width()[0] for c in last),
                sum(c.get_preferred_width()[1] for c in shown))

    def do_get_preferred_height(self):
        heights = [c.get_preferred_height() for c in self._shown()] or [(0, 0)]
        return max(h[0] for h in heights), max(h[1] for h in heights)

    def layout(self, width):
        """[(child, width)] of the children shown in WIDTH, left to right."""
        shown = self._shown()
        pairs = [shown[max(0, i - 1):i + 1] for i in range(len(shown) - 1, -1, -2)]
        placed, room = [], width
        for n, pair in enumerate(pairs):            # from the end
            natural = sum(c.get_preferred_width()[1] for c in pair)
            if natural <= room:
                placed = [(c, c.get_preferred_width()[1]) for c in pair] + placed
                room -= natural
            elif n == 0:                            # the last part: what there is
                sep = pair[:-1]
                sep_w = sum(c.get_preferred_width()[1] for c in sep)
                placed = [(c, sep_w) for c in sep] + [(pair[-1], max(pair[-1].get_preferred_width()[0],
                                                                       room - sep_w))]
                room = 0
            else:
                break
        return placed

    def do_size_allocate(self, allocation):
        self.set_allocation(allocation)
        placed = self.layout(allocation.width)
        chosen = {c for c, _w in placed}
        for child in self.kids:
            child.set_child_visible(child in chosen)
        x = allocation.x
        for child, w in placed:
            rect = Gdk.Rectangle()
            h = min(allocation.height, child.get_preferred_height()[1])
            rect.x, rect.y, rect.width, rect.height = x, allocation.y + (allocation.height - h) // 2, w, h
            child.size_allocate(rect)
            x += w


class PathBar(Gtk.Stack):
    """The address field. Signals: go(location) when a part is clicked,
    edit() when the empty part is clicked, typed(text) when a typed path is
    confirmed with Enter, cancelled() on Escape."""

    __gsignals__ = {
        "go": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "edit": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "typed": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "cancelled": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self):
        super().__init__(transition_type=Gtk.StackTransitionType.NONE)
        self.set_hexpand(True)
        self.location = None
        # the field: the place's icon, then the parts
        self.parts = Gtk.Box(spacing=0)
        kiteui.add_class(self.parts, "kite-files-address")
        self.place_image = kiteui.icon_image("folder-symbolic", 16)
        kiteui.add_class(self.place_image, "kite-files-address-place")
        self.parts.pack_start(self.place_image, False, False, 0)
        # Parts wider than the field (a deep folder, a narrow window) lose
        # whole parts from the left: the folder shown and its nearest
        # parents stay in view (Crumbs)
        self.crumbs = Crumbs()
        self.parts.pack_start(self.crumbs, True, True, 0)
        # a little empty end to click (to type a path) even when the parts fill the field
        end = Gtk.Box()
        end.set_size_request(PATH_END, -1)
        self.parts.pack_end(end, False, False, 0)
        event = Gtk.EventBox()
        event.add(self.parts)
        event.connect("button-press-event", self._pressed)
        self.add_named(event, "parts")
        self.entry = Gtk.Entry()
        self.entry.set_width_chars(6)          # as narrow as the bar gets; it fills the bar's width
        kiteui.add_class(self.entry, "kite-files-address-entry")
        self.entry.connect("focus-out-event", lambda *_: (self.show_parts(), False)[1])
        self.entry.connect("key-press-event", self._entry_key)
        self.add_named(self.entry, "entry")

    def set_parts(self, parts, icon):
        """PARTS: [(label, location)] from the root to here; ICON: the place's."""
        for child in self.crumbs.get_children():
            child.destroy()
        self.place_image.set_from_icon_name(icon, Gtk.IconSize.BUTTON)
        self.place_image.set_pixel_size(16)
        shown = parts
        if len(parts) > MAX_PARTS:
            shown = parts[:1] + [("…", parts[-MAX_PARTS + 1][1])] + parts[-MAX_PARTS + 2:]
        for i, (label, loc) in enumerate(shown):
            sep = Gtk.Label(label="›")
            kiteui.add_class(sep, "kite-files-address-sep")
            self.crumbs.pack_start(sep, False, False, 0)
            b = Gtk.Button()
            text = Gtk.Label(label=label)
            text.set_ellipsize(Pango.EllipsizeMode.END)
            text.set_max_width_chars(22)
            b.add(text)
            b.set_relief(Gtk.ReliefStyle.NONE)
            b.set_can_focus(False)            # Ctrl+L / Alt+D edits the path from the keyboard
            kiteui.add_class(b, "kite-files-crumb", "current" if i == len(shown) - 1 else None)
            if label == "…":                 # the folders left out: say which
                b.set_tooltip_text(loc if loc.startswith("/") else None)
            else:
                kiteui.tooltip_when_cut(text)   # a long name, only while it is cut short
            b.connect("clicked", lambda _b, loc=loc: self.emit("go", loc))
            self.crumbs.pack_start(b, False, False, 0)
        self.crumbs.show_all()

    def edit(self, text):
        self.entry.set_text(text)
        self.set_visible_child_name("entry")
        self.entry.grab_focus()
        self.entry.select_region(0, -1)

    def editing(self):
        return self.get_visible_child_name() == "entry"

    def show_parts(self):
        if self.editing():
            self.set_visible_child_name("parts")

    def _pressed(self, _w, event):
        """A click beside the parts (not on one) asks to type a path."""
        if event.button == 1:
            self.emit("edit")
            return True
        return False

    def _entry_key(self, _w, event):
        if event.keyval == Gdk.KEY_Escape:
            self.show_parts()
            self.emit("cancelled")
            return True
        return False


class SearchField(Gtk.SearchEntry):
    """The search field: SEARCH_WIDTH wide while there is room, down to
    SEARCH_MIN in a narrower window. Fixed numbers, so its width never
    follows the row's and feeds back into it."""
    __gtype_name__ = "KiteFilesSearchField"

    def do_get_preferred_width(self):
        return SEARCH_MIN, SEARCH_WIDTH


class Toolbar(Gtk.Box):
    """Both rows. `path`, `search`, and the menu models to fill come from the
    window.

    In a narrow window (less than COMPACT_WIDTH) the search field leaves the
    address row for a search button; pressing it (or Ctrl+F) puts the field
    in the path bar's place until the search is ended or left empty. The
    command row drops its labels first, then moves Cut, Copy, Paste, Rename,
    Delete and Select into its "…" menu (a kiteui.Squeezer of the three)."""

    def __init__(self, new_menu, sort_menu, view_menu, more_menu):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        kiteui.add_class(self, "kite-files-toolbar")
        self.compact = False
        self.searching = False
        self._compact_source = 0

        # Address row.
        row = Gtk.Box(spacing=4)
        kiteui.add_class(row, "kite-files-address-row")
        nav = Gtk.Box(spacing=2)
        self.back = _icon_button("go-previous-symbolic", "Back (Alt+Left)", "win.back")
        self.forward = _icon_button("go-next-symbolic", "Forward (Alt+Right)", "win.forward")
        self.up = _icon_button("go-up-symbolic", "Up (Alt+Up)", "win.up")
        self.refresh = _icon_button("view-refresh-symbolic", "Refresh (F5)", "win.reload")
        for b in (self.back, self.forward, self.up, self.refresh):
            nav.pack_start(b, False, False, 0)
        row.pack_start(nav, False, False, 0)
        self.path = PathBar()
        row.pack_start(self.path, True, True, 0)
        self.search = SearchField(placeholder_text="Search")
        kiteui.add_class(self.search, "kite-files-search")
        self.search.set_valign(Gtk.Align.CENTER)
        row.pack_start(self.search, False, False, 0)
        # a narrow window's search button: it shows the field in the path's place
        self.search_button = _icon_button("system-search-symbolic", "Search (Ctrl+F)")
        self.search_button.get_child().show()         # the button itself waits for a narrow window
        self.search_button.set_no_show_all(True)
        self.search_button.connect("clicked", lambda *_: self.open_search(focus=True))
        row.pack_start(self.search_button, False, False, 0)
        self.search.connect("changed", lambda *_: self._search_moved())
        self.search.connect("focus-out-event", lambda *_: self._search_moved() or False)
        self.search.connect("stop-search", lambda *_: GLib.idle_add(self._search_moved))
        self.address_row = row
        self.pack_start(row, False, False, 0)

        # Command row, three ways: as wide as there is room for.
        self.new_buttons, self.sort_buttons, self.view_buttons = [], [], []
        compact_more = Gio.Menu()
        edit = Gio.Menu()
        for label, action in (("Cut", "win.cut"), ("Copy", "win.copy"), ("Paste", "win.paste"),
                              ("Rename", "win.rename"), ("Delete", "win.remove")):
            add(edit, label, action)
        compact_more.append_section(None, edit)
        pick = Gio.Menu()
        add(pick, "Select", "win.select-mode")
        compact_more.append_section(None, pick)
        compact_more.append_section(None, more_menu)
        self.commands = kiteui.Squeezer(
            self._command_row(new_menu, sort_menu, view_menu, more_menu, labels=True),
            self._command_row(new_menu, sort_menu, view_menu, more_menu, labels=False),
            self._command_row(new_menu, sort_menu, view_menu, compact_more, labels=False, edit=False))
        self.new, self.sort, self.view = self.new_buttons[0], self.sort_buttons[0], self.view_buttons[0]
        self.pack_start(self.commands, False, False, 0)
        self.connect("size-allocate", self._allocated)
        self.connect("destroy", lambda *_: self._compact_source and GLib.source_remove(self._compact_source))

    def _command_row(self, new_menu, sort_menu, view_menu, more_menu, labels, edit=True):
        """One command row: with LABELS on New, Select, Sort and View (icons
        only, with tooltips, without); with EDIT the five edit buttons and
        Select (else they are in MORE_MENU)."""
        cmd = Gtk.Box(spacing=2)
        kiteui.add_class(cmd, "kite-files-command-row")
        if labels:
            new = menu_button("New", "list-add-symbolic", new_menu)
        else:
            new = menu_button(None, "list-add-symbolic", new_menu, "New", chevron=False)
        self.new_buttons.append(new)
        cmd.pack_start(new, False, False, 0)
        if edit:
            cmd.pack_start(separator(), False, False, 0)
            for icon, tip, action in (("edit-cut-symbolic", "Cut (Ctrl+X)", "win.cut"),
                                      ("edit-copy-symbolic", "Copy (Ctrl+C)", "win.copy"),
                                      ("edit-paste-symbolic", "Paste (Ctrl+V)", "win.paste"),
                                      ("edit-rename-symbolic", "Rename (F2)", "win.rename"),
                                      ("edit-delete-symbolic", "Delete (Delete)", "win.remove")):
                cmd.pack_start(_icon_button(icon, tip, action), False, False, 0)
            cmd.pack_start(separator(), False, False, 0)
            # Selection mode, for a touch screen: each item shows a tick box and a
            # tap ticks it (no Ctrl or Shift on a finger)
            if labels:
                select = toggle_button("Select", "object-select-symbolic", "win.select-mode")
                self.select = select
            else:
                select = toggle_button(None, "object-select-symbolic", "win.select-mode", "Select")
            cmd.pack_start(select, False, False, 0)
        cmd.pack_start(separator(), False, False, 0)
        if labels:
            sort = menu_button("Sort", "view-sort-ascending-symbolic", sort_menu)
            view = menu_button("View", "view-grid-symbolic", view_menu)
        else:
            sort = menu_button(None, "view-sort-ascending-symbolic", sort_menu, "Sort", chevron=False)
            view = menu_button(None, "view-grid-symbolic", view_menu, "View", chevron=False)
        self.sort_buttons.append(sort)
        self.view_buttons.append(view)
        cmd.pack_start(sort, False, False, 0)
        cmd.pack_start(view, False, False, 0)
        cmd.pack_start(separator(), False, False, 0)
        cmd.pack_start(menu_button(None, "view-more-horizontal-symbolic", more_menu, "More", chevron=False),
                       False, False, 0)
        return cmd

    # ------------------------------------------------ a narrow window --
    def _allocated(self, _w, allocation):
        if (allocation.width < COMPACT_WIDTH) != self.compact and not self._compact_source:
            self._compact_source = GLib.idle_add(self._compact_now)     # never inside a layout pass

    def _compact_now(self):
        self._compact_source = 0
        self.set_compact(self.get_allocated_width() < COMPACT_WIDTH)
        return False

    def set_compact(self, on):
        """A narrow window's address row: a search button for the field."""
        if on == self.compact:
            return
        self.compact = on
        self._search_moved()

    def open_search(self, focus=False):
        """Make the search field shown (a narrow window: in the path's place)."""
        if self.compact and not self.searching:
            self._show_search(True)
        if focus:
            self.search.grab_focus()

    def _search_moved(self):
        """The narrow window's field stays while it has words or the keys."""
        if not self.compact:
            self._show_search(False)
            return False
        self._show_search(bool(self.search.get_text()) or self.search.has_focus())
        return False

    def _show_search(self, searching):
        """Lay the address row out: wide, both; narrow, the path and the
        search button, or (SEARCHING) the search field in the path's place."""
        self.searching = bool(searching) and self.compact
        row = self.address_row
        if not self.compact:
            self.path.show()
            self.search.show()
            self.search_button.hide()
            row.child_set_property(self.search, "expand", False)
            return
        self.path.set_visible(not self.searching)
        self.search.set_visible(self.searching)
        self.search_button.set_visible(not self.searching)
        row.child_set_property(self.search, "expand", self.searching)

    # ------------------------------------------------------ the buttons --
    def set_new_sensitive(self, on):
        for b in self.new_buttons:
            b.set_sensitive(on)

    def set_view_icon(self, mode):
        icon = VIEW_ICONS.get(mode, "view-grid-symbolic")
        for button in self.view_buttons:
            image = button.get_child().get_children()[0]
            image.set_from_icon_name(icon, Gtk.IconSize.BUTTON)
            image.set_pixel_size(16)

    def set_sort_icon(self, descending):
        icon = "view-sort-descending-symbolic" if descending else "view-sort-ascending-symbolic"
        for button in self.sort_buttons:
            image = button.get_child().get_children()[0]
            image.set_from_icon_name(icon, Gtk.IconSize.BUTTON)
            image.set_pixel_size(16)


def sort_menu():
    """Sort (the toolbar's, and "Sort by" in the right-click menu): the keys,
    then the order, as in Windows 11. Group by is not here."""
    sort = Gio.Menu()
    keys = Gio.Menu()
    for key, label in SORT_LABELS:
        add(keys, label, "win.sort::" + key)
    sort.append_section(None, keys)
    order = Gio.Menu()
    add(order, "Ascending", "win.sort-order::ascending")
    add(order, "Descending", "win.sort-order::descending")
    sort.append_section(None, order)
    return sort


def view_menu():
    """View (the toolbar's, and the right-click menu's): the layouts with
    their keys, Compact view, and Show ▸ the panes, item tick boxes, file
    name extensions and hidden items, as in Windows 11."""
    view = Gio.Menu()
    layouts = Gio.Menu()
    for key, label in VIEW_LABELS:
        add(layouts, label, "win.view::" + key)
    view.append_section(None, layouts)
    dense = Gio.Menu()
    add(dense, "Compact view", "win.compact-view")
    view.append_section(None, dense)
    show = Gio.Menu()
    for label, action in (("Navigation pane", "win.navigation-pane"), ("Preview pane", "win.preview"),
                          ("Item check boxes", "win.select-mode"), ("File name extensions", "win.extensions"),
                          ("Hidden items", "win.show-hidden")):
        add(show, label, action)
    more = Gio.Menu()
    more.append_item(submenu_item("Show", show))
    view.append_section(None, more)
    return view


def menus():
    """The command row's menus (Gio.Menu models on the window's actions)."""
    new = Gio.Menu()
    add(new, "Folder", "win.new-folder")
    add(new, "Text file", "win.new-text-file")

    sort = sort_menu()
    view = view_menu()

    more = Gio.Menu()
    sel = Gio.Menu()
    add(sel, "Select all", "win.select-all")
    add(sel, "Select none", "win.select-none")
    add(sel, "Invert selection", "win.invert-selection")
    more.append_section(None, sel)
    here = Gio.Menu()
    add(here, "Open in Terminal", "win.terminal-here")
    add(here, "Copy path", "win.copy-path")
    add(here, "Add to bookmarks", "win.bookmark")
    add(here, "New window", "win.new-window")
    more.append_section(None, here)
    last = Gio.Menu()
    add(last, "Empty Trash", "win.empty-trash")
    add(last, "Properties", "win.properties-here")
    more.append_section(None, last)
    return new, sort, view, more
