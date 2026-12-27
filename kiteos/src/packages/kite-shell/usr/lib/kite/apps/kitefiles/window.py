"""A KiteOS Files window, laid out like Windows 11's File Explorer:

    title bar   tabs (one per folder) and the caption buttons
    address     Back, Forward, Up, Refresh | the path bar | Search
    commands    New, Cut, Copy, Paste, Rename, Delete | Select | Sort, View | …
    select bar  in selection mode (Select): "N selected", Select all, Done
    body        side bar | the tab's folder view | preview pane (optional)
                job cards and the status line at the bottom

The window can be made as small as kiteui.SMALLEST (360 x 400) and stays
usable: the side bar hides behind a menu button in the title bar, the search
field becomes a button, the command row goes to icons and then to "…",
Details shows fewer columns and the preview pane steps aside.

Each tab is a `Page`: its own folder view (so its own selection and scroll
position), history, layout, search and banner. Every command is a window
GAction ("win.NAME"), used by the buttons, the menus and the keys alike, and
always works on the chosen tab."""
import json
import os
import shutil
import subprocess
import threading

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402
from kiteapps import common  # noqa: E402

from . import archive, dialogs, dragging, drivetools, engine, jobs, journal, names, openwith, places, properties, selectmode, tabs, trash, udisks, undo  # noqa: E402,E501
from .computer import ComputerView, home_and_folders  # noqa: E402
from .preview import PreviewPane, PreviewRow  # noqa: E402
from .sidebar import DIR_ICONS, Sidebar, add_bookmark, user_dirs  # noqa: E402
from .toolbar import (Toolbar, menu_item, menu_look, menus, sort_menu, submenu_item,  # noqa: E402
                      view_menu)
from .view import Entry, FolderView, mode_from_setting  # noqa: E402

SETTINGS = os.path.expanduser("~/.config/kite/files.json")
DESKTOP_JSON = os.path.expanduser("~/.config/kite/desktop.json")
HOME = os.path.expanduser("~")
SAID_MS = 5000              # how long the foot of the window says what was done
CHOOSE_APP_ICON = "system-search-symbolic"      # "Choose another app…" in Open with


def load_settings():
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(data):
    try:
        os.makedirs(os.path.dirname(SETTINGS), exist_ok=True)
        tmp = SETTINGS + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
        os.replace(tmp, SETTINGS)
    except OSError:
        pass


def saved_layout(settings):
    """The layout new tabs start in ("layout"; round one saved "view")."""
    if settings.get("layout"):
        return mode_from_setting(settings["layout"], legacy_list=None)
    return mode_from_setting(settings.get("view", "icons"), legacy_list="details")


class Page:
    """One tab's content: its folder view, its banner, its search, and what
    follows the Trash or Recent while it shows them."""

    def __init__(self, tab, mode, sort_key, sort_desc, hidden):
        self.tab = tab
        tab.page = self
        self.view = FolderView(mode)
        self.view.sort_key, self.view.sort_desc, self.view.show_hidden = sort_key, sort_desc, hidden
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.banner_revealer = Gtk.Revealer(transition_duration=120)
        self.banner_label = kiteui.label("", wrap=True)
        # GTK asks how tall the narrowest window would have to be, and makes this one that tall: with
        # room for two letters beside the buttons, the Trash's words made it taller than the screen
        self.banner_label.set_width_chars(24)
        self.banner_buttons = Gtk.Box(spacing=8)
        banner = Gtk.Box()                  # draws the note's colour, which a Reflow does not
        kiteui.add_class(banner, "kite-banner", "kite-files-banner")
        banner.pack_start(kiteui.Reflow(self.banner_label, self.banner_buttons), True, True, 0)
        self.banner_revealer.add(banner)
        self.box.pack_start(self.banner_revealer, False, False, 0)
        self.box.pack_start(self.view, True, True, 0)
        self.search_mode = False          # True while showing results from the folders below
        self.search_root = None
        self.search_text = ""
        self.trash_items = {}
        self.recent_handler = 0
        self.trash_monitor = None
        self.trash_timer = 0
        self.computer = None              # Computer's tiles (computer.py), made the first time

    def show_computer(self, on, open_path=None, menu=None):
        """Computer shows tiles in place of the file list (A4-29)."""
        if on and self.computer is None:
            self.computer = ComputerView(open_path, menu)
            self.box.pack_start(self.computer, True, True, 0)
        if self.computer is not None:
            self.computer.set_no_show_all(not on)       # a later show_all() keeps the hidden one hidden
            self.computer.set_visible(on)
            if not on:
                self.computer.stop()
        self.view.set_no_show_all(on)
        self.view.set_visible(not on)

    def banner(self, text=None, buttons=()):
        for child in self.banner_buttons.get_children():
            self.banner_buttons.remove(child)
        if not text:
            self.banner_revealer.set_reveal_child(False)
            return
        self.banner_label.set_text(text)
        for b in buttons:
            self.banner_buttons.pack_start(b, False, False, 0)
        self.banner_buttons.show_all()
        self.banner_buttons.set_visible(bool(buttons))
        self.banner_revealer.set_reveal_child(True)

    def stop_special(self):
        if self.recent_handler:
            Gtk.RecentManager.get_default().disconnect(self.recent_handler)
            self.recent_handler = 0
        if self.trash_monitor is not None:
            self.trash_monitor.cancel()
            self.trash_monitor = None
        if self.trash_timer:
            GLib.source_remove(self.trash_timer)
            self.trash_timer = 0

    def destroy(self):
        self.stop_special()
        self.view.stop()
        self.box.destroy()


class FilesWindow(kiteui.Window):
    def __init__(self, app, location=None, select=None):
        self.settings = load_settings()
        w, h = self._default_size()
        super().__init__(application=app, title="Files", default_size=(w, h))
        kiteui.add_class(self, "kite-files")
        self.app = app
        self.model = tabs.Tabs()
        self._close_after_jobs = False
        self._special_icons = {}
        self._places, self._known = {}, None
        self._computer_client = None        # the UDisks client Computer listens to while the window lives
        self._computer_source = 0

        self._build_actions()
        self._build_header()
        self._build_body()
        self.jobs = jobs.JobManager(self, self.dock)
        self.app.clipboard.listeners.append(self._clipboard_changed)
        self.connect("key-press-event", self._key)
        self.connect("button-press-event", self._mouse_buttons)
        self.connect("delete-event", self._closing)
        self.connect("destroy", self._destroyed)
        self.show_all()
        self.dock.hide()
        self.preview.set_visible(self.lookup_action("preview").get_state().get_boolean())
        self.side_layout.slot.set_visible(self._state("navigation-pane").get_boolean())
        self.new_tab(location or HOME, select=select)

    def _default_size(self):
        """Fits the screen it opens on (1366 x 768 with a 40 px taskbar
        leaves about 1366 x 728): never more than the work area."""
        w, h = self.settings.get("width", 1180), self.settings.get("height", 680)
        display = Gdk.Display.get_default()
        mon = display.get_primary_monitor() or (display.get_monitor(0) if display.get_n_monitors() else None)
        if mon is not None:
            area = mon.get_workarea()
            w = min(w, max(640, area.width - 80))
            h = min(h, max(420, area.height - 88))     # Wayland: no work area, so leave the 40 px bar
        # a window made small reopens small (kiteui.Window cuts it to the screen)
        return max(kiteui.SMALLEST[0], w), max(kiteui.SMALLEST[1], h)

    # ------------------------------------------------- the chosen tab --
    @property
    def tab(self):
        return self.model.active

    @property
    def page(self):
        t = self.model.active
        return t.page if t is not None else None

    @property
    def view(self):
        return self.page.view

    @property
    def location(self):
        t = self.model.active
        return t.location if t is not None else None

    @property
    def search_mode(self):
        p = self.page
        return bool(p and p.search_mode)

    # ------------------------------------------------------------ header --
    def _build_header(self):
        self.strip = kiteui.TitleTabs(accept_files=True)
        self.strip.on_select = lambda tab: self.select_tab(tab)
        self.strip.on_close = lambda tab: self.close_tab(tab)
        self.strip.on_new = lambda: self.new_tab(HOME)
        self.strip.on_reorder = self._tab_reordered
        self.strip.on_drop, self.strip.drop_action = self._tab_dropped, self._tab_drop_action
        self.strip.on_take = self._tab_taken
        self.strip.on_tear_out = self._tab_torn_out
        self.strip.on_menu = self._tab_menu
        self.set_title_tabs(self.strip)

    def _build_body(self):
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        kiteui.add_class(outer, "kite-files-body")
        self.add(outer)
        new, sort, view, more = menus()
        self.toolbar = Toolbar(new, sort, view, more)
        tb = self.toolbar
        tb.path.connect("go", lambda _p, loc: self.go(loc) if loc != self.location else None)
        tb.path.connect("edit", lambda *_: self.edit_path())
        tb.path.connect("typed", lambda _p, text: self._path_typed(text))
        tb.path.connect("cancelled", lambda *_: self.view.widget.grab_focus())
        tb.search.connect("search-changed", self._search_changed)
        tb.search.connect("stop-search", lambda *_: self._search_stopped())
        outer.pack_start(tb, False, False, 0)

        self.sidebar = Sidebar()
        self.sidebar.connect("open", lambda _s, loc: self._side_close() or self.go(loc))
        self.sidebar.connect("open-tab", lambda _s, loc: self._side_close() or self.open_in_new_tab(loc))
        self.sidebar.connect("failed", lambda _s, msg: kiteui.message(self, "Could not open", msg, error=True))
        self.sidebar.connect("dropped", self._sidebar_dropped)
        self.sidebar.connect("bookmarked", self._sidebar_bookmarked)
        self.sidebar.connect("eject", lambda _s, obj: drivetools.eject(self, obj))
        self.sidebar.connect("drive", lambda _s, action, where: drivetools.act(self, action, where))

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        kiteui.add_class(content, "kite-files-content")
        # The side bar beside the files while the window is wide enough for
        # both; narrower, it hides behind a menu button at the left of the
        # title bar and slides over the files from there (kiteui.SideLayout).
        # Picking a place closes it again (a row through the list box itself,
        # Open / Open in new tab from its menu through _side_close).
        self.side_layout = kiteui.SideLayout(self, self.sidebar, content, tooltip="Places")
        outer.pack_start(self.side_layout, True, True, 0)
        content.pack_start(self._build_select_bar(), False, False, 0)
        content.pack_start(self._build_interrupted(), False, False, 0)
        self.pages = Gtk.Stack(transition_type=Gtk.StackTransitionType.NONE)
        self.preview = PreviewPane()
        # the preview pane steps aside while the files have no room for it
        middle = PreviewRow(self.pages, self.preview)
        content.pack_start(middle, True, True, 0)

        self.dock = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        kiteui.add_class(self.dock, "kite-files-dock")
        content.pack_start(self.dock, False, False, 0)

        status = Gtk.Box(spacing=8)
        kiteui.add_class(status, "kite-files-status")
        self.status = kiteui.label("", "kite-muted", "kite-small", ellipsize=True)
        self._said, self._count = 0, ""
        self.free = kiteui.label("", "kite-muted", "kite-small")
        status.pack_start(self.status, True, True, 0)
        switch = Gtk.Box(spacing=2)
        for mode, icon, tip in (("details", "view-list-symbolic", "Details (Ctrl+Shift+6)"),
                                ("large", "view-grid-symbolic", "Large icons (Ctrl+Shift+2)")):
            b = Gtk.ToggleButton()
            b.add(kiteui.icon_image(icon, 16))
            b.set_relief(Gtk.ReliefStyle.NONE)
            b.set_can_focus(False)
            b.set_tooltip_text(tip)
            b.set_action_name("win.view")
            b.set_action_target_value(GLib.Variant.new_string(mode))
            kiteui.add_class(b, "kite-files-status-view")
            switch.pack_start(b, False, False, 0)
        status.pack_end(switch, False, False, 0)
        status.pack_end(self.free, False, False, 0)
        content.pack_start(status, False, False, 0)

    def _side_close(self):
        """A place was picked in the side bar: a drawer over the files closes."""
        layout = getattr(self, "side_layout", None)
        if layout is not None:
            layout.close()

    def _build_select_bar(self):
        """Selection mode's bar over the files: how many are ticked, Select
        all and Done (kitefiles/selectmode.py)."""
        self.select_bar = Gtk.Revealer(transition_duration=120)
        bar = Gtk.Box(spacing=8)
        kiteui.add_class(bar, "kite-files-selectbar")
        self.select_count = kiteui.label(selectmode.HINT, "kite-files-selectbar-count", ellipsize=True)
        bar.pack_start(self.select_count, True, True, 0)
        everything = kiteui.pill_button("Select all", compact=True)
        everything.set_action_name("win.select-all")
        done = kiteui.pill_button("Done", suggested=True, compact=True)
        done.connect("clicked", lambda *_: self.set_select_mode(False))
        bar.pack_end(done, False, False, 0)
        bar.pack_end(everything, False, False, 0)
        self.select_bar.add(bar)
        return self.select_bar

    # --------------------------------------- a copy that was cut short --
    def _build_interrupted(self):
        """The note over the files: "Copying 12 items to STICK was interrupted"
        with Continue and Leave it (kitefiles/journal.py)."""
        self.interrupted = None
        self.interrupted_bar = Gtk.Revealer(transition_duration=120)
        self.interrupted_words = kiteui.label("", wrap=True)
        self.interrupted_words.set_width_chars(24)
        buttons = Gtk.Box(spacing=8)
        leave = kiteui.pill_button("Leave it", compact=True)
        leave.set_tooltip_text("Keep what was copied")
        leave.connect("clicked", lambda *_: self._leave_interrupted())
        go_on = kiteui.pill_button("Continue", suggested=True, compact=True)
        go_on.connect("clicked", lambda *_: self._continue_interrupted())
        buttons.pack_start(leave, False, False, 0)
        buttons.pack_start(go_on, False, False, 0)
        banner = Gtk.Box()
        kiteui.add_class(banner, "kite-banner", "kite-files-banner")
        banner.pack_start(kiteui.Reflow(self.interrupted_words, buttons), True, True, 0)
        self.interrupted_bar.add(banner)
        return self.interrupted_bar

    def show_interrupted(self, entry):
        self.interrupted = entry
        if entry is not None:
            self.interrupted_words.set_text(journal.words(entry))
        self.interrupted_bar.set_reveal_child(entry is not None)

    def _take_interrupted(self):
        """The one on show, unless another window has answered it."""
        entry, self.interrupted = self.interrupted, None
        self.interrupted_bar.set_reveal_child(False)
        if entry is not None and journal.take(entry):
            return entry
        self.app.look_for_interrupted()
        return None

    def _continue_interrupted(self):
        entry = self._take_interrupted()
        if entry is None:
            return
        for w in self.app.get_windows():            # never twice
            if hasattr(w, "show_interrupted"):
                w.show_interrupted(None)

        def done(result, error):
            self._after_transfer(result, error, op=entry.op)
            self.app.look_for_interrupted()         # the next one, if there is one
        if not self.jobs.transfer(entry.op, journal.left(entry), entry.dest, done, instead=entry):
            journal.give_back(entry)

    def _leave_interrupted(self):
        entry = self._take_interrupted()
        if entry is None:
            return

        def work():
            journal.clean(entry)
            journal.end(entry.path)
            GLib.idle_add(lambda: (self.app.look_for_interrupted(), False)[1])
        threading.Thread(target=work, name="files-leave", daemon=True).start()

    def set_select_mode(self, on):
        action = self.lookup_action("select-mode")
        if action is not None and action.get_state().get_boolean() != bool(on):
            action.change_state(GLib.Variant.new_boolean(bool(on)))

    def _select_mode_changed(self, action, value):
        action.set_state(value)
        on = value.get_boolean()
        self.select_bar.set_reveal_child(on)
        if self.page is not None:
            self.page.view.set_select_mode(on)
            self._selection_changed()

    # ----------------------------------------------------------- actions --
    def _build_actions(self):
        simple = {
            "back": self.go_back, "forward": self.go_forward, "up": self.go_up, "home": self.go_home,
            "reload": self.reload, "new-window": self.new_window, "new-folder": self.new_folder,
            "new-text-file": self.new_text_file, "new-tab": lambda: self.new_tab(HOME),
            "close-tab": lambda: self.close_tab(self.tab),
            "open": self.open_selection, "open-with": self.open_with, "open-new-window": self.open_in_new_window,
            "open-new-tab": self.open_selection_in_tabs,
            "rename": self.rename, "copy": lambda: self.to_clipboard("copy"),
            "cut": lambda: self.to_clipboard("cut"), "paste": self.paste, "paste-into": self.paste_into,
            "duplicate": self.duplicate, "trash": self.move_to_trash, "remove": self.move_to_trash,
            "delete": self.delete_forever,
            "restore": self.restore, "empty-trash": self.empty_trash, "select-all": self.select_all,
            "select-none": lambda: self.view.unselect_all(), "invert-selection": lambda: self.view.invert_selection(),
            "properties": self.properties, "properties-here": self.properties_here,
            "copy-path": self.copy_path, "terminal": self.terminal, "terminal-here": self.terminal_here,
            "wallpaper": self.set_wallpaper, "extract-here": self.extract_here, "extract-to": self.extract_to,
            "compress": self.compress, "bookmark": self.bookmark, "search": self.start_search,
            "location": self.edit_path, "show-contents": self.archive_contents,
            "open-folder": self.open_containing_folder,
            "close": lambda: self.close(),      # not the method itself: PyGObject hides it from the collector, for good
            "start-selecting": lambda: self.set_select_mode(True),
            "done-selecting": lambda: self.set_select_mode(False),
        }
        self.actions = {}
        for name, fn in simple.items():
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda _a, _p, fn=fn: fn())
            self.add_action(action)
            self.actions[name] = action
        layout = saved_layout(self.settings)
        stateful = (
            ("show-hidden", None, GLib.Variant.new_boolean(bool(self.settings.get("hidden", False))),
             self._hidden_changed),
            ("sort", "s", GLib.Variant.new_string(self.settings.get("sort", "name")), self._sort_changed),
            ("sort-order", "s", GLib.Variant.new_string("descending" if self.settings.get("descending")
                                                        else "ascending"), self._order_changed),
            ("view", "s", GLib.Variant.new_string(layout), self._view_changed),
            ("preview", None, GLib.Variant.new_boolean(bool(self.settings.get("preview", False))),
             self._preview_changed),
            ("select-mode", None, GLib.Variant.new_boolean(False), self._select_mode_changed),
            ("navigation-pane", None, GLib.Variant.new_boolean(bool(self.settings.get("navigation", True))),
             self._navigation_changed),
            ("compact-view", None, GLib.Variant.new_boolean(bool(self.settings.get("compact", False))),
             self._compact_changed),
            ("extensions", None, GLib.Variant.new_boolean(bool(self.settings.get("extensions", True))),
             self._extensions_changed),
        )
        for name, ptype, state, handler in stateful:
            action = Gio.SimpleAction.new_stateful(name, GLib.VariantType.new(ptype) if ptype else None, state)
            action.connect("change-state", handler)
            self.add_action(action)
        for name, ptype, handler in (("open-app", "s", lambda v: self._open_app(v.get_string())),
                                     ("folder-with", "(sss)", lambda v: self._folder_with(*v.unpack()))):
            action = Gio.SimpleAction.new(name, GLib.VariantType.new(ptype))
            action.connect("activate", lambda _a, v, h=handler: h(v))
            self.add_action(action)

    def _enable(self, name, on):
        if name in self.actions:
            self.actions[name].set_enabled(on)

    def _state(self, name):
        return self.lookup_action(name).get_state()

    # --------------------------------------------------------------- tabs --
    def new_tab(self, location=None, select=None, background=False, beside=False):
        """Open LOCATION in a tab: at the end (Ctrl+T, +) or BESIDE the chosen
        one; chosen at once unless BACKGROUND."""
        if beside:
            tab = self.model.open_beside(None, select=not background)
        else:
            tab = self.model.new(None, select=not background)
        page = Page(tab, self._state("view").get_string(), self._state("sort").get_string(),
                    self._state("sort-order").get_string() == "descending",
                    self._state("show-hidden").get_boolean())
        page.view.set_dense(self._state("compact-view").get_boolean())
        page.view.set_show_extensions(self._state("extensions").get_boolean())
        self._hook_page(page)
        self.pages.add(page.box)
        page.box.show_all()
        page.banner_revealer.set_reveal_child(False)
        if not self._go_in(tab, location or HOME, select=select, remember=False):
            if len(self.model) > 1:
                self._drop_tab(tab)
                return None
            self._go_in(tab, HOME, remember=False)
        if tab is self.tab:
            self._show_tab()
        else:
            self._sync_strip()
        return tab

    def _hook_page(self, page):
        v = page.view
        mine = lambda fn: (lambda *a: fn(*a) if page is self.page else None)  # noqa: E731
        v.on_sort_changed = mine(self._sort_from_header)
        v.on_middle_click = lambda path: self.open_in_new_tab(path)
        v.connect("activated", mine(lambda _v, path: self.open_paths([path])))
        v.connect("selection-changed", mine(lambda *_: self._selection_changed()))
        v.connect("menu", mine(self._context_menu))
        v.connect("loaded", mine(lambda *_: self._selection_changed()))
        v.connect("dropped", lambda _v, paths, folder, op: self._drop_transfer(op, paths, folder))
        v.connect("failed", mine(lambda _v, msg: self._load_failed(msg)))
        v.connect("gone", lambda _v, folder: self._folder_gone(page, folder))

    def select_tab(self, tab):
        if tab is None or tab is self.tab:
            return
        self.model.select(self.model.index(tab))
        self._show_tab()

    def _show_tab(self):
        page = self.page
        if page is None:
            return
        self.pages.set_visible_child(page.box)
        tb = self.toolbar
        tb.path.show_parts()
        tb.search.handler_block_by_func(self._search_changed)
        tb.search.set_text(page.search_text)
        tb.search.handler_unblock_by_func(self._search_changed)
        for name, value in (("view", GLib.Variant.new_string(page.view.mode)),
                            ("sort", GLib.Variant.new_string(page.view.sort_key)),
                            ("sort-order", GLib.Variant.new_string("descending" if page.view.sort_desc
                                                                   else "ascending"))):
            self.lookup_action(name).set_state(value)
        tb.set_view_icon(page.view.mode)
        tb.set_sort_icon(page.view.sort_desc)
        page.view.set_select_mode(self._state("select-mode").get_boolean())   # the mode is the window's
        self._update_header()
        self._update_free(self.location)
        self._selection_changed()
        self.sidebar.select_location(self.location)
        GLib.idle_add(self._focus_files)

    def _sync_strip(self):
        self.strip.sync(self.model, lambda t: self._tab_title(t.location), lambda t: self._tab_icon(t.location))

    def _tab_title(self, location):
        return tabs.title_for(location, HOME, {**self._known_names(), **self._places})

    def _known_names(self):
        if self._known is None:
            self._known = {path: label for _key, label, path in user_dirs()}
        return self._known

    def _tab_icon(self, location):
        if not self._special_icons:
            self._special_icons = {path: DIR_ICONS.get(key, "folder-symbolic") for key, _l, path in user_dirs()}
        return tabs.icon_for(location, HOME, self._special_icons)

    def close_tab(self, tab):
        if tab is None:
            return
        if len(self.model) <= 1:
            self.close()
            return
        self._drop_tab(tab)
        self._show_tab()

    def _drop_tab(self, tab):
        self.model.close(self.model.index(tab))
        tab.page.destroy()
        tab.page = None
        self._sync_strip()

    def _tab_reordered(self, tab_id, onto):
        for i, t in enumerate(self.model):
            if t.id == tab_id:
                self.model.move(i, self.model.index(onto))
                self._sync_strip()
                return

    def _tab_drop_action(self, tab, context, widget):
        """What files from a Files window would be on TAB (another program's list is not known before the drop)."""
        dragged = getattr(Gtk.drag_get_source_widget(context), "kite_dragged", None)
        if dragged is None or not tab.location:
            return None
        if tab.location == "trash:":
            return Gdk.DragAction.MOVE
        return dragging.action(widget, context, tab.location, 0) if tab.location.startswith("/") else None

    def _tab_dropped(self, tab, uris, widget):
        paths = [p for p in (names.uri_to_path(u) for u in uris) if p]
        loc = tab.location
        if not paths or not loc:
            return
        if loc == "trash:":
            self._sidebar_dropped(None, paths, "trash:", "trash")
            return
        if not loc.startswith("/"):
            return
        widget.kite_drag = None
        op = dragging.operation(paths, loc, dragging.mods_now(widget))
        if op == "move" and all(os.path.dirname(p) == loc for p in paths):
            return
        self._drop_transfer(op, paths, loc)

    def _drop_transfer(self, op, paths, folder):
        """A drop: the undo record and the status line say what it did
        (a move is undone by moving back, not by trashing the moved file)."""
        self.jobs.transfer(op, paths, folder, lambda res, err: self._after_transfer(res, err, op=op))

    def _tab_menu(self, tab, event):
        menu = Gio.Menu()
        first = Gio.Menu()
        first.append("New tab", "win.new-tab")
        menu.append_section(None, first)
        self._menu_tab = tab
        for name, fn in (("tab-duplicate", lambda: self.new_tab(self._menu_tab.location, beside=True)),
                         ("tab-close", lambda: self.close_tab(self._menu_tab)),
                         ("tab-close-others", self._close_other_tabs),
                         ("tab-window", self._tab_to_window)):
            if not self.lookup_action(name):
                a = Gio.SimpleAction.new(name, None)
                a.connect("activate", lambda _a, _p, fn=fn: fn())
                self.add_action(a)
        second = Gio.Menu()
        second.append("Duplicate tab", "win.tab-duplicate")
        second.append("Move to new window", "win.tab-window")
        menu.append_section(None, second)
        third = Gio.Menu()
        third.append("Close tab", "win.tab-close")
        third.append("Close other tabs", "win.tab-close-others")
        menu.append_section(None, third)
        self.lookup_action("tab-close-others").set_enabled(len(self.model) > 1)
        self.lookup_action("tab-window").set_enabled(len(self.model) > 1)
        self._popup(menu, event)

    def _close_other_tabs(self):
        keep = self._menu_tab
        for t in list(self.model):
            if t is not keep:
                self._drop_tab(t)
        self.model.select(self.model.index(keep))
        self._show_tab()

    def _tab_to_window(self):
        self._tab_torn_out(self._menu_tab)

    def _tab_torn_out(self, tab):
        """TAB moves to a window of its own (dragged out of the strip, or
        "Move to new window"), with its Back and Forward."""
        if tab is None or tab not in self.model.tabs or len(self.model) < 2:
            return
        loc = tab.location
        self.close_tab(tab)
        win = self.app.open_window(loc if loc and loc.startswith("/") else None)
        if win is not None and win.tab is not None and win.location == loc:
            win.tab.history.back = list(tab.history.back)
            win.tab.history.forward = list(tab.history.forward)
            win._update_header()

    def _tab_taken(self, src_strip, tab_id, onto):
        """A tab of another Files window dropped on this window's tabs (before
        ONTO, or at the end): it moves here, with its Back and Forward; a
        window left without tabs closes, as in File Explorer."""
        src = src_strip.get_toplevel()
        tab = src.model.find(tab_id) if isinstance(src, FilesWindow) and src is not self else None
        if tab is None:
            return
        new = self.new_tab(tab.location)
        if new is None:
            return
        new.history.back = list(tab.history.back)
        new.history.forward = list(tab.history.forward)
        if onto is not None and onto in self.model.tabs:
            self.model.move(self.model.index(new), self.model.index(onto))
        self._sync_strip()
        self._update_header()
        if len(src.model) > 1:
            src.close_tab(tab)
        else:
            src.close()
        self.present()

    def open_in_new_tab(self, path, background=True):
        if path:
            self.new_tab(path, background=background, beside=True)

    def open_selection_in_tabs(self):
        for e in self.view.selected_entries():
            if e.is_dir:
                self.open_in_new_tab(e.path)

    # ----------------------------------------------------------- moving ---
    def go(self, location, select=None, remember=True):
        self._go_in(self.tab, location, select, remember)

    def _go_in(self, tab, location, select=None, remember=True):
        """Show LOCATION in TAB; False (and a message) when it cannot be shown."""
        if location is None or tab is None:
            return False
        page = tab.page
        if location not in places.SPECIAL:
            location = os.path.normpath(location)
            if not os.path.isdir(location):
                if os.path.lexists(location):
                    select = [location]
                    location = os.path.dirname(location)
                else:
                    kiteui.message(self, "Could not open", "“%s” is not there." % names.shown(location), error=True)
                    return False
            if not os.access(location, os.R_OK | os.X_OK):
                kiteui.message(self, "Could not open “%s”" % names.base(location),
                               "You do not have permission to see what is in this folder.", error=True)
                return False
        current = tab is self.tab
        if page.search_mode or page.search_text:
            self._end_search_in(page, reload=False)
        if remember and tab.location is not None:
            tab.history.visit(location)
        else:
            tab.history.location = location
        page.stop_special()
        page.show_computer(location == "computer:", self._computer_open, self._computer_menu)
        page.view.columns["date"].set_title("Deleted" if location == "trash:" else
                                            "Opened" if location == "recent:" else "Modified")
        # The third column says what it holds here (A4-7): a file's type in a
        # folder, where it came from in Trash, its folder in Recent, the
        # space on a drive in Computer.
        page.view.columns["type"].set_title({"trash:": "Original location", "recent:": "Folder",
                                             "computer:": "Space"}.get(location, "Type"))
        page.banner(None)
        page.view.set_empty_text("This folder is empty", "Drop files here, or paste with Ctrl+V.")
        if location == "trash:":
            self._show_trash(page)
        elif location == "computer:":
            self._show_computer(page)
        elif location == "recent:":
            self._show_recent(page)
        else:
            page.view.load(location, select)
        if current:
            self._update_free(location)
            self._update_header()
            self.sidebar.select_location(location)
            GLib.idle_add(self._focus_files)
        else:
            self._sync_strip()
        return True

    def _focus_files(self):
        """After a click in the side bar or the path bar the keys belong to the
        files again (arrows, type-ahead), unless a text field is in use."""
        if self.page is not None and not isinstance(self.get_focus(), Gtk.Entry):
            self.view.widget.grab_focus()
        return False

    def _folder_gone(self, page, folder):
        """What a tab shows was deleted, renamed or went with its drive: the
        tab goes to what is left of the way there, or Home."""
        if page.tab.page is not page or page.tab.location != folder:
            return
        up = places.nearest(folder) or HOME
        if self._go_in(page.tab, up):
            page.banner("“%s” is no longer there." % names.base(folder))

    def _load_failed(self, message):
        kiteui.message(self, "Could not open this folder", message, error=True)

    def go_back(self):
        h = self.tab.history
        if h.can_go_back:
            here = h.location
            loc = h.go_back()
            self.go(loc, select=self._child_of(loc, here), remember=False)

    def go_forward(self):
        h = self.tab.history
        if h.can_go_forward:
            self.go(h.go_forward(), remember=False)

    def go_up(self):
        if self.location and self.location.startswith("/") and self.location != "/":
            self.go(os.path.dirname(self.location), select=[self.location])

    def go_home(self):
        self.go(HOME)

    @staticmethod
    def _child_of(parent, child):
        if parent and child and parent.startswith("/") and child.startswith("/") \
                and os.path.dirname(child) == parent:
            return [child]
        return None

    def reload(self):
        if self.search_mode:
            self._search_deep()
            return
        keep = self.view.selected_paths()
        self.go(self.location, select=keep, remember=False)

    def new_window(self):
        self.app.open_window(self.location if self.is_folder() else None)

    def is_folder(self):
        return bool(self.location) and self.location.startswith("/") and not self.search_mode

    def _update_header(self):
        tab = self.tab
        self._enable("back", tab.history.can_go_back)
        self._enable("forward", tab.history.can_go_forward)
        self._enable("up", bool(self.location) and self.location.startswith("/") and self.location != "/")
        writable = self.is_folder() and os.access(self.location, os.W_OK)
        for name in ("new-folder", "new-text-file", "paste"):
            self._enable(name, writable)
        self.toolbar.set_new_sensitive(writable)       # its menu would offer nothing
        for name in ("terminal-here", "bookmark", "properties-here"):
            self._enable(name, self.is_folder())
        self._enable("empty-trash", not trash.is_empty())
        self._places = self._mount_names()
        self._render_crumbs()
        title = self._tab_title(self.location)
        self.set_title("%s — Files" % title)
        self.toolbar.search.set_placeholder_text("Search %s" % title)
        self._sync_strip()

    @staticmethod
    def _mount_names():
        places = {}
        for mount in Gio.VolumeMonitor.get().get_mounts():
            root = mount.get_root().get_path()
            if root and root != "/":
                places[root] = mount.get_name()
        return places

    def _render_crumbs(self):
        if self.location in places.SPECIAL:
            parts = [(self._tab_title(self.location), self.location)]
        else:
            parts = names.crumbs(self.location, places=self._places, known=self._known_names())
            if parts and parts[0][1] != HOME:
                # Outside Home the path starts at Computer, as Explorer's at This PC.
                if parts[0][0] == "/":
                    parts[0] = ("File system", "/")
                parts.insert(0, ("Computer", "computer:"))
        self.toolbar.path.set_parts(parts, self._tab_icon(self.location))

    def edit_path(self):
        if self.search_mode:
            self.end_search()
        self.toolbar.path.edit(self.location if self.is_folder() else "")

    def _path_typed(self, text):
        tb = self.toolbar
        target = names.parse_typed_path(text, self.location if self.is_folder() else HOME)
        tb.path.show_parts()
        if "://" in target:
            gfile = Gio.File.new_for_uri(target)
            if gfile.get_path():
                target = gfile.get_path()
            else:
                self.sidebar._mount_uri(target)
                return
        self.go(target)
        self.view.widget.grab_focus()

    # ------------------------------------------------------ trash, recent --
    def _show_trash(self, page):
        view = page.view
        view.stop()
        view.folder = None
        view.set_empty_text("Trash is empty", "Things you delete wait here until you empty it.",
                            "user-trash-symbolic")
        page.trash_items = {}
        entries = []
        for item in trash.list_all():
            e = Entry(item.path)
            e.name = names.shown(item.display_name)
            folder = names.shown(os.path.dirname(item.original))
            e.subtitle = folder.replace(HOME, "Home", 1) if folder else "/"
            e.mtime = item.deleted
            e.trash_item = item
            page.trash_items[item.path] = item
            entries.append(e)
        view._reset()
        view.folder = None
        view.loading = False
        view.set_entries(entries)
        if entries:
            empty = kiteui.pill_button("Empty Trash", destructive=True, compact=True)
            empty.connect("clicked", lambda *_: self.empty_trash())
            restore = kiteui.pill_button("Restore all", compact=True)
            restore.connect("clicked", lambda *_: self.restore(all_items=True))
            page.banner("Items stay in the Trash until you empty it. Restore puts an item back where it was.",
                        (restore, empty))
        try:
            th = trash.home_trash()
            th.ensure()
            mon = Gio.File.new_for_path(th.files).monitor_directory(Gio.FileMonitorFlags.NONE, None)
            mon.connect("changed", lambda *_: self._trash_changed(page))
            page.trash_monitor = mon
        except (GLib.Error, OSError):
            page.trash_monitor = None

    def _trash_changed(self, page=None):
        pages = [page] if page is not None else [t.page for t in self.model if t.location == "trash:"]
        for p in pages:
            if p.tab.location != "trash:" or p.trash_timer:
                continue

            def again(p=p):
                p.trash_timer = 0
                if p.tab.page is p and p.tab.location == "trash:":
                    keep = p.view.selected_paths()
                    p.stop_special()
                    self._show_trash(p)
                    p.view.select_paths(keep, scroll=False)
                    if p is self.page:
                        self._update_header()
                return False
            p.trash_timer = GLib.timeout_add(300, again)

    def _show_computer(self, page):
        """Explorer's This PC: the person's folders, then the drives with how
        much room is left (asked off the main loop, so a slow drive cannot
        hold the window)."""
        view = page.view
        view.set_empty_text("Nothing here", "No folders or drives were found.", "computer-symbolic")
        entries = []
        for key, label, path in user_dirs():
            e = Entry(path)
            e.name = label
            entries.append(e)
        drives = [("File system", "/")]
        for mount in Gio.VolumeMonitor.get().get_mounts():
            root = mount.get_root().get_path()
            if root and root != "/" and not mount.is_shadowed():
                drives.append((mount.get_name(), root))
        for label, path in drives:
            e = Entry(path)
            e.name = label
            e.type_name = "Storage drive"         # sorts after "Folder"
            e.subtitle = "Drive"
            e.gicon = Gio.ThemedIcon.new("drive-harddisk")
            entries.append(e)
        view._reset()
        view.folder = None
        view.loading = False
        saved = view.sort_key, view.sort_desc
        view.sort_key, view.sort_desc = "type", False
        view.set_entries(entries)
        view.sort_key, view.sort_desc = saved
        for e in entries[-len(drives):]:
            self._drive_space(page, e)
        if page.computer is not None:
            folder_icons = {"DESKTOP": "user-desktop", "DOCUMENTS": "folder-documents",
                            "DOWNLOAD": "folder-download", "MUSIC": "folder-music",
                            "PICTURES": "folder-pictures", "VIDEOS": "folder-videos",
                            "TEMPLATES": "folder-templates", "PUBLICSHARE": "folder-publicshare"}
            keys = {path: key for key, _label, path in user_dirs()}
            folders = [(label, path, Gio.ThemedIcon.new("user-home" if label == "Home" else
                                                        folder_icons.get(keys.get(path), "folder")))
                       for label, path in home_and_folders(user_dirs())]
            tiles = [("File system", "/", Gio.ThemedIcon.new("drive-harddisk-system"))]
            monitor = Gio.VolumeMonitor.get()
            mounts = [m for m in monitor.get_mounts() if not m.is_shadowed()]
            client = udisks.Client.current()
            objs = client.snapshot() if client is not None else None
            if client is not None and self._computer_client is None:
                self._computer_client = client            # drives coming and going: Computer is shown again
                client.listen(self._computer_changed)
            groups = []
            if objs:
                found, mounts, _volumes = drivetools.pair(objs, mounts, monitor.get_volumes(),
                                                          udisks.system_device_numbers())
                for node, items, _gdrive in found:
                    these = []
                    for it in items:
                        icon = (it.mount.get_icon() if it.mount is not None else None) or \
                            Gio.ThemedIcon.new(it.icon.replace("-symbolic", ""))
                        these.append((it.title, it.path, icon) if it.path else (it.title, it, icon, it.reason))
                    if node.single:
                        tiles += these
                    else:
                        groups.append((node.title, these))
            for mount in mounts:
                root = mount.get_root().get_path()
                if root and root != "/":
                    tiles.append((mount.get_name(), root, mount.get_icon() or Gio.ThemedIcon.new("drive-harddisk")))
            page.computer.show_places(folders, tiles, groups)

    def _drive_space(self, page, e):
        def done(f, result):
            try:
                info = f.query_filesystem_info_finish(result)
            except GLib.Error:
                return
            if page.tab.page is not page or page.tab.location != "computer:":
                return
            free = info.get_attribute_uint64("filesystem::free")
            size = info.get_attribute_uint64("filesystem::size")
            e.subtitle = "%s free of %s" % (names.format_size(free), names.format_size(size)) if size else "Drive"
            page.view.update_entry(e)
        Gio.File.new_for_path(e.path).query_filesystem_info_async("filesystem::free,filesystem::size",
                                                                  GLib.PRIORITY_LOW, None, done)

    def _show_recent(self, page):
        view = page.view
        view.set_empty_text("Nothing recent", "Files you open in your apps show up here.",
                            "document-open-recent-symbolic")
        manager = Gtk.RecentManager.get_default()
        entries = []
        seen = set()
        for info in sorted(manager.get_items(), key=lambda i: -i.get_modified())[:200]:
            path = names.uri_to_path(info.get_uri())
            if not path or path in seen or not os.path.exists(path):
                continue
            seen.add(path)
            e = Entry(path)
            e.subtitle = os.path.dirname(path).replace(HOME, "Home", 1)
            e.mtime = info.get_modified()
            entries.append(e)
        view._reset()
        view.folder = None
        view.loading = False
        saved = view.sort_key, view.sort_desc
        view.sort_key, view.sort_desc = "date", True
        view.set_entries(entries)
        view.sort_key, view.sort_desc = saved
        page.recent_handler = manager.connect("changed", lambda *_: self._recent_changed(page))

    def _recent_changed(self, page):
        if page.tab.page is page and page.tab.location == "recent:":
            page.stop_special()
            self._show_recent(page)

    def _update_free(self, folder):
        if not folder or not folder.startswith("/"):
            self.free.set_text("")
            return
        gfile = Gio.File.new_for_path(folder)

        def done(f, result):
            try:
                info = f.query_filesystem_info_finish(result)
            except GLib.Error:
                return
            if self.location != folder:
                return
            free = info.get_attribute_uint64("filesystem::free")
            self.free.set_text("%s free" % names.format_size(free))
        gfile.query_filesystem_info_async("filesystem::free", GLib.PRIORITY_LOW, None, done)

    # -------------------------------------------------------- selection ---
    def selection(self):
        return self.view.selected_paths()

    def say(self, text):
        """TEXT at the foot of the window for SAID_MS, then the number of things again. What was done makes the list
        read anew, and the new number took the words away before anybody could read them."""
        if self._said:
            GLib.source_remove(self._said)
        self.status.set_text(text)
        self._said = GLib.timeout_add(SAID_MS, self._said_enough)

    def _said_enough(self):
        self._said = 0
        self.status.set_text(self._count)
        return False

    def _show_count(self, text):
        self._count = text
        if self._said and Gtk.get_current_event() is not None:      # a click or a key: the person has gone on
            GLib.source_remove(self._said)
            self._said = 0
        if not self._said:
            self.status.set_text(text)

    def _selection_changed(self):
        page = self.page
        if page is None:
            return
        view = page.view
        paths = self.selection()
        entries = [view.entries[p] for p in paths if p in view.entries]
        total = view.count()
        if view.loading and not total:
            text = "Loading…"
        elif not entries:
            text = "%d item%s" % (total, "" if total == 1 else "s")
            if view.loading:
                text += " · searching…" if page.search_mode else " · loading…"
        else:
            text = "%d item%s   %d selected" % (total, "" if total == 1 else "s", len(entries))
            size = sum(e.size for e in entries if not e.is_dir)
            if any(not e.is_dir for e in entries):
                text += " · %s" % names.format_size(size)
        self._show_count(text)
        self.select_count.set_text(selectmode.count_text(len(entries)))
        has = bool(paths)
        in_trash = self.location == "trash:"
        for name in ("open", "copy", "cut", "copy-path", "properties", "delete", "remove"):
            self._enable(name, has)
        for name in ("trash", "duplicate", "compress"):
            self._enable(name, has and not in_trash)
        self._enable("restore", has and in_trash)
        self._enable("rename", len(paths) == 1 and not in_trash)
        self._enable("open-new-tab", any(e.is_dir for e in entries))
        if self.location == "computer:":     # places and drives, not files: nothing to cut or delete
            for name in ("cut", "trash", "remove", "delete", "rename", "duplicate", "compress"):
                self._enable(name, False)
        self._enable("select-none", has)
        if self.preview.get_visible():
            folder = None
            if not entries:
                where = page.search_root if page.search_mode else self.location
                folder = Entry(where) if where and where.startswith("/") else None
                if folder is not None:
                    folder.name = ("Results in %s" if page.search_mode else "%s") % self._tab_title(where)
            self.preview.show_items(entries, folder, total)

    def select_all(self):
        self.view.select_all()

    # ------------------------------------------------------------ menus ---
    def _installed_apps(self):
        infos = {}
        apps = []
        for a in Gio.AppInfo.get_all():
            if not isinstance(a, Gio.DesktopAppInfo) or not a.get_id():
                continue
            infos[a.get_id()] = a
            apps.append(openwith.App(a.get_id(), a.get_display_name() or a.get_name(),
                                     a.get_commandline() or "", a.get_supported_types() or [],
                                     [c for c in (a.get_categories() or "").split(";") if c],
                                     hidden=not a.should_show()))
        return apps, infos

    def _folder_open_with(self, folder):
        apps, _infos = self._installed_apps()
        has_terminal = openwith.pick_terminal(shutil.which) is not None
        sub = Gio.Menu()
        for section in openwith.folder_menu(apps, has_terminal=has_terminal):
            s = Gio.Menu()
            for kind, app_id, label in section:
                item = Gio.MenuItem.new(label, None)
                item.set_action_and_target_value("win.folder-with",
                                                 GLib.Variant("(sss)", (kind, app_id or "", folder)))
                icon = None
                if kind == "app" and app_id:
                    info = Gio.DesktopAppInfo.new(app_id)
                    icon = info.get_icon() if info is not None else None
                elif kind == "terminal":
                    icon = Gio.ThemedIcon.new("utilities-terminal-symbolic")
                elif kind == "choose":
                    icon = Gio.ThemedIcon.new(CHOOSE_APP_ICON)
                if icon is not None:
                    item.set_icon(icon)
                s.append_item(item)
            sub.append_section(None, s)
        return sub

    def _file_open_with(self, e):
        sub = Gio.Menu()
        apps = Gio.Menu()
        if e.content_type:
            for app in Gio.AppInfo.get_recommended_for_type(e.content_type)[:6]:
                item = Gio.MenuItem.new(app.get_display_name(), None)
                item.set_action_and_target_value("win.open-app", GLib.Variant.new_string(app.get_id() or ""))
                if app.get_icon() is not None:
                    item.set_icon(app.get_icon())
                apps.append_item(item)
        if apps.get_n_items():
            sub.append_section(None, apps)
        choose = Gio.Menu()
        item = Gio.MenuItem.new("Choose another app…", "win.open-with")
        item.set_icon(Gio.ThemedIcon.new(CHOOSE_APP_ICON))
        choose.append_item(item)
        sub.append_section(None, choose)
        return sub

    def _folder_with(self, kind, app_id, folder):
        if kind == "terminal":
            self._terminal(folder)
        elif kind == "app":
            app = Gio.DesktopAppInfo.new(app_id) if app_id else None
            if app is not None:
                self._launch(app, [folder])
        elif kind == "choose":
            self._choose_folder_app(folder)

    def _choose_folder_app(self, folder):
        apps, infos = self._installed_apps()
        name = self._tab_title(folder) if folder.startswith("/") else folder

        def choices(show_all):
            return [(kind, infos[a.id]) for kind, a in openwith.folder_choices(apps, show_all=show_all)
                    if a.id in infos]
        answer = dialogs.choose_folder_app(self, name, choices)
        if not answer:
            return
        kind, app, always = answer
        if kind == "terminal":
            exe = app.get_executable()
            self._terminal(folder, exe if exe and shutil.which(exe) else None)
            return
        if always:
            try:
                app.set_as_default_for_type(openwith.FOLDER_TYPE)
            except GLib.Error as e:
                kiteui.message(self, "Could not make it the default", e.message, error=True)
        self._launch(app, [folder])

    def _context_menu(self, _view, path, event):
        menu = Gio.Menu()

        def section(*items, submenus=()):
            s = Gio.Menu()
            for label, action in items:
                if label:
                    s.append_item(menu_item(label, action))      # with its icon and key (A4-27)
            for label, sub in submenus:
                s.append_item(submenu_item(label, sub))
            if s.get_n_items():
                menu.append_section(None, s)

        if self.location == "trash:":
            if path is None:
                section(("Empty Trash", "win.empty-trash"))
            else:
                section(("Restore", "win.restore"))
                section(("Delete for ever…", "win.delete"))
                section(("Properties", "win.properties"))
        elif self.location == "computer:":
            if path is None:
                section(submenus=[("View", self._view_submenu())])
                section(("Refresh", "win.reload"))
            else:
                e = self.view.selected_entries()[0] if self.view.selected_entries() else None
                if e is not None and e.is_dir:
                    section(("Open", "win.open"), ("Open in new tab", "win.open-new-tab"),
                            ("Open in new window", "win.open-new-window"),
                            submenus=[("Open with", self._folder_open_with(e.path))])
                section(("Copy path", "win.copy-path"), ("Properties", "win.properties"))
        elif path is None:
            subs = [("Sort by", self._sort_submenu()), ("View", self._view_submenu())]
            section(submenus=subs)
            section(("Refresh", "win.reload"))
            new = Gio.Menu()
            new.append("Folder", "win.new-folder")
            new.append("Text file", "win.new-text-file")
            section(("Paste", "win.paste"), submenus=[("New", new)])
            if self.is_folder():
                # "Open in Terminal", as Windows 11 and Thunar have (A4-22)
                section(("Open in Terminal", "win.terminal-here"),
                        submenus=[("Open with", self._folder_open_with(self.location))])
            section(self._select_entry(), ("Select all", "win.select-all"),
                    ("Add to bookmarks", "win.bookmark"), ("Properties", "win.properties-here"))
        else:
            entries = self.view.selected_entries()
            one = len(entries) == 1
            e = entries[0] if entries else None
            if one and e.is_dir:
                section(("Open", "win.open"), ("Open in new tab", "win.open-new-tab"),
                        ("Open in new window", "win.open-new-window"),
                        submenus=[("Open with", self._folder_open_with(e.path))])
            elif one:
                section(("Open", "win.open"), submenus=[("Open with", self._file_open_with(e))])
            else:
                section(("Open", "win.open"),
                        ("Open in new tabs", "win.open-new-tab") if any(x.is_dir for x in entries)
                        else (None, None))
            if self.search_mode or self.location == "recent:":
                section(("Open folder it is in", "win.open-folder"))
            if one and e.is_dir:
                section(("Open in Terminal", "win.terminal"))
            section(("Cut", "win.cut"), ("Copy", "win.copy"),
                    ("Paste into folder", "win.paste-into") if one and e.is_dir else (None, None),
                    ("Duplicate", "win.duplicate"))
            section(("Rename…", "win.rename") if one else (None, None),
                    ("Move to Trash", "win.trash"), ("Delete for ever…", "win.delete"))
            extra = []
            if one and not e.is_dir and archive.is_archive(e.name, e.content_type):
                extra += [("Extract here", "win.extract-here"), ("Extract to…", "win.extract-to"),
                          ("Show contents", "win.show-contents")]
            else:
                extra.append(("Compress…", "win.compress"))
            if one and e.is_picture:
                extra.append(("Set as wallpaper", "win.wallpaper"))
            section(*extra)
            # a long press with a finger opens this menu: Select starts
            # selection mode with this item ticked, and in the mode the item
            # has joined the ticked ones, so it reads Done selecting
            # (selectmode.py)
            section(self._select_entry(), ("Copy path", "win.copy-path"),
                    ("Properties", "win.properties"))
        self._popup(menu, event)

    def _select_entry(self):
        """The context menus' selection entry: Select, or Done selecting in
        selection mode (selectmode.menu_entry); never a check item."""
        label, turn_on = selectmode.menu_entry(self._state("select-mode").get_boolean())
        return label, ("win.start-selecting" if turn_on else "win.done-selecting")

    @staticmethod
    def _sort_submenu():
        return sort_menu()

    @staticmethod
    def _view_submenu():
        return view_menu()

    def _open_app(self, app_id):
        app = Gio.DesktopAppInfo.new(app_id) if app_id else None
        if app is not None:
            self._launch(app, self.selection())

    def _popup(self, model, event):
        menu = Gtk.Menu.new_from_model(model)
        menu_look(menu)
        menu.attach_to_widget(self, None)
        menu.connect("deactivate", lambda m: GLib.idle_add(m.destroy))
        menu.show_all()
        menu.popup_at_pointer(event)

    def _mouse_buttons(self, _w, event):
        if event.type == Gdk.EventType.BUTTON_PRESS:
            if event.button == 8:
                self.go_back()
                return True
            if event.button == 9:
                self.go_forward()
                return True
        return False

    # ------------------------------------------------------------- keys ---
    def _key(self, _w, event):
        key = event.keyval
        mods = event.state & Gtk.accelerator_get_default_mod_mask()
        ctrl = Gdk.ModifierType.CONTROL_MASK
        shift = Gdk.ModifierType.SHIFT_MASK
        alt = Gdk.ModifierType.MOD1_MASK
        focus = self.get_focus()
        in_entry = isinstance(focus, Gtk.Entry)
        K = Gdk
        if key == K.KEY_Escape:
            if self.toolbar.path.editing():
                self.toolbar.path.show_parts()
                self.view.widget.grab_focus()
                return True
            if self._state("select-mode").get_boolean():
                self.set_select_mode(False)
                return True
            if self.search_mode or self.page.search_text:
                self.end_search()
                return True
            if self.app.clipboard.cut_paths():
                self.app.clipboard.clear()
                return True
            return False
        # Tabs.
        if mods == ctrl and key in (K.KEY_Tab, K.KEY_Page_Down):
            self._switch(1)
            return True
        if (mods == ctrl | shift and key in (K.KEY_ISO_Left_Tab, K.KEY_Tab)) or \
                (mods == ctrl and key == K.KEY_Page_Up):
            self._switch(-1)
            return True
        base = self._base_keyval(event)
        if mods == ctrl and K.KEY_1 <= base <= K.KEY_9:
            tab = self.model.select_number(base - K.KEY_0)
            if tab is not None:
                self._show_tab()
            return True
        layouts = {K.KEY_1: "xlarge", K.KEY_2: "large", K.KEY_3: "icons", K.KEY_5: "list", K.KEY_6: "details",
                   K.KEY_7: "tiles"}
        if mods == ctrl | shift and base in layouts:
            mode = layouts[base]
            self.activate_action("view", GLib.Variant.new_string(mode))
            return True
        if mods & (ctrl | alt):
            key = Gdk.keyval_to_lower(key)          # Caps Lock makes Ctrl+L a "L"
        # Keys that always work.
        table = {
            (K.KEY_l, ctrl): self.edit_path, (K.KEY_d, alt): self.edit_path, (K.KEY_F4, 0): self.edit_path,
            (K.KEY_f, ctrl): self.start_search, (K.KEY_e, ctrl): self.start_search, (K.KEY_F3, 0): self.start_search,
            (K.KEY_t, ctrl): lambda: self.new_tab(HOME), (K.KEY_w, ctrl): lambda: self.close_tab(self.tab),
            (K.KEY_n, ctrl): self.new_window, (K.KEY_N, ctrl | shift): self.new_folder,
            (K.KEY_n, ctrl | shift): self.new_folder,
            (K.KEY_F5, 0): self.reload, (K.KEY_r, ctrl): self.reload,
            (K.KEY_Left, alt): self.go_back, (K.KEY_Right, alt): self.go_forward,
            # XF86Back / XF86Forward: the left-edge swipe (kite-edge) and keyboards' Back keys
            (K.KEY_Back, 0): self.go_back, (K.KEY_Forward, 0): self.go_forward,
            (K.KEY_Up, alt): self.go_up, (K.KEY_Home, alt): self.go_home,
            (K.KEY_h, ctrl): lambda: self._toggle("show-hidden"),
            (K.KEY_p, alt): lambda: self._toggle("preview"),
        }
        fn = table.get((key, mods))
        if fn is not None:
            fn()
            return True
        # Enter in the two fields (also where an input method keeps the entry
        # from emitting "activate").
        if in_entry and key in (K.KEY_Return, K.KEY_KP_Enter) and not mods:
            if focus is self.toolbar.path.entry:
                self._path_typed(focus.get_text())
                return True
            if focus is self.toolbar.search:
                self._search_deep()
                return True
        if in_entry:
            return False
        table = {
            (K.KEY_BackSpace, 0): self.go_back, (K.KEY_Return, 0): self.open_selection,
            (K.KEY_KP_Enter, 0): self.open_selection, (K.KEY_F2, 0): self.rename,
            (K.KEY_Delete, 0): self.move_to_trash, (K.KEY_KP_Delete, 0): self.move_to_trash,
            (K.KEY_Delete, shift): self.delete_forever, (K.KEY_KP_Delete, shift): self.delete_forever,
            (K.KEY_c, ctrl): lambda: self.to_clipboard("copy"), (K.KEY_x, ctrl): lambda: self.to_clipboard("cut"),
            (K.KEY_v, ctrl): self.paste, (K.KEY_a, ctrl): self.select_all, (K.KEY_d, ctrl): self.bookmark,
            (K.KEY_Return, alt): self.properties, (K.KEY_Return, ctrl): self.open_selection_in_tabs,
            (K.KEY_C, ctrl | shift): self.copy_path, (K.KEY_c, ctrl | shift): self.copy_path,
            (K.KEY_Menu, 0): self._keyboard_menu, (K.KEY_F10, shift): self._keyboard_menu,
            (K.KEY_z, ctrl): self.undo, (K.KEY_y, ctrl): self.redo,
            (K.KEY_z, ctrl | shift): self.redo, (K.KEY_Z, ctrl | shift): self.redo,
        }
        if self.location == "trash:":
            table[(K.KEY_Delete, 0)] = self.delete_forever
        fn = table.get((key, mods))
        if fn is not None:
            fn()
            return True
        # Type-ahead wherever the focus is (a button, the side bar), not only
        # when the files have it.
        if focus is not self.view.widget:
            return self.view._key(self.view.widget, event)
        return False

    def _toggle(self, name):
        action = self.lookup_action(name)
        action.change_state(GLib.Variant.new_boolean(not action.get_state().get_boolean()))

    @staticmethod
    def _base_keyval(event):
        """The key's own symbol without Shift (Ctrl+Shift+2 is "2", not "@"),
        whatever the keyboard layout."""
        keymap = Gdk.Keymap.get_for_display(Gdk.Display.get_default())
        ok, keyval, _g, _l, _c = keymap.translate_keyboard_state(event.hardware_keycode,
                                                                  Gdk.ModifierType(0), event.group)
        return keyval if ok else event.keyval

    def _switch(self, step):
        if len(self.model) > 1:
            self.model.select_next(step)
            self._show_tab()

    def _keyboard_menu(self):
        paths = self.selection()
        event = Gtk.get_current_event()
        self._context_menu(None, paths[0] if paths else None, event)

    # ------------------------------------------------------------ search ---
    def start_search(self):
        self.toolbar.path.show_parts()
        self.toolbar.open_search()          # a narrow window shows its search field first
        self.toolbar.search.grab_focus()
        self.toolbar.search.select_region(0, -1)

    def _search_stopped(self):
        """Escape in the search field: the search ends; a narrow window's
        field then gives its place back to the path (the keys to the files)."""
        self.end_search()
        if self.toolbar.compact and self.page is not None:
            self.view.widget.grab_focus()

    def _search_changed(self, entry):
        page = self.page
        text = entry.get_text()
        if page.search_mode and not text:
            page.search_mode = False
            page.search_text = ""
            root, page.search_root = page.search_root, None
            self.go(root or self.location, remember=False)
            return
        if page.search_mode:
            page.search_text = text
            return            # deep results stay until Enter is pressed again
        if text and page.search_root is None:
            page.search_root = self.location
        page.search_text = text
        if text:
            page.view.set_empty_text("No names here match “%s”" % text,
                                     "Press Enter to look in the folders inside this one too.",
                                     "system-search-symbolic")
        else:
            page.search_root = None
            page.view.set_empty_text("This folder is empty", "Drop files here, or paste with Ctrl+V.")
        page.view.set_filter(text)
        self._selection_changed()

    def _search_deep(self, *_):
        page = self.page
        text = self.toolbar.search.get_text().strip()
        root = page.search_root or self.location
        if not text or not root or not root.startswith("/"):
            return
        page.search_root = root
        page.search_mode = True
        page.view.set_empty_text("Nothing found", "No names below this folder match “%s”." % text,
                                 "system-search-symbolic")
        where = self._tab_title(root)

        def done(count):
            if page.search_mode:
                page.banner("Found %s for “%s” in %s and the folders inside it." % (
                    "nothing" if not count else "1 item" if count == 1 else "%d items" % count, text, where))
            if page is self.page:
                self._selection_changed()
        page.view.columns["type"].set_title("Folder")
        page.view.search(root, text, done)
        page.banner("Searching for “%s” in %s and the folders inside it…" % (text, where))
        self._update_header()
        self._selection_changed()

    def end_search(self, reload=True):
        self._end_search_in(self.page, reload)
        self.view.widget.grab_focus()

    def _end_search_in(self, page, reload=True):
        was_deep = page.search_mode
        root = page.search_root
        page.search_mode = False
        page.search_text = ""
        page.search_root = None
        if page is self.page:
            tb = self.toolbar.search
            tb.handler_block_by_func(self._search_changed)
            tb.set_text("")
            tb.handler_unblock_by_func(self._search_changed)
        page.view.set_filter("")
        if was_deep and reload:
            page.banner(None)
            self._go_in(page.tab, root or page.tab.location, remember=False)

    # ------------------------------------------------------------ view ---
    def _view_changed(self, action, value):
        mode = value.get_string()
        action.set_state(value)
        if self.page is not None:
            self.view.set_mode(mode)
        self.toolbar.set_view_icon(mode)
        self.settings["layout"] = mode
        save_settings(self.settings)

    def _hidden_changed(self, action, value):
        action.set_state(value)
        for t in self.model:                     # one choice for every tab, as in Explorer
            t.page.view.set_show_hidden(value.get_boolean())
        self.settings["hidden"] = value.get_boolean()
        save_settings(self.settings)

    def _sort_changed(self, action, value):
        action.set_state(value)
        key = value.get_string()
        self.view.set_sort(key, self.view.sort_desc)
        self.settings["sort"] = key
        save_settings(self.settings)

    def _order_changed(self, action, value):
        action.set_state(value)
        desc = value.get_string() == "descending"
        self.view.set_sort(self.view.sort_key, desc)
        self.toolbar.set_sort_icon(desc)
        self.settings["descending"] = desc
        save_settings(self.settings)

    def _sort_from_header(self, key, desc):
        self.lookup_action("sort").set_state(GLib.Variant.new_string(key))
        self.lookup_action("sort-order").set_state(GLib.Variant.new_string("descending" if desc else "ascending"))
        self.toolbar.set_sort_icon(desc)
        self.settings["sort"], self.settings["descending"] = key, desc
        save_settings(self.settings)

    def _navigation_changed(self, action, value):
        """View > Show > Navigation pane: the side bar beside the files (a
        narrow window keeps its Places button either way)."""
        action.set_state(value)
        self.side_layout.slot.set_visible(value.get_boolean())
        self.settings["navigation"] = value.get_boolean()
        save_settings(self.settings)

    def _compact_changed(self, action, value):
        action.set_state(value)
        for t in self.model:                     # one choice for every tab, as in Explorer
            t.page.view.set_dense(value.get_boolean())
        self.settings["compact"] = value.get_boolean()
        save_settings(self.settings)

    def _extensions_changed(self, action, value):
        action.set_state(value)
        for t in self.model:
            t.page.view.set_show_extensions(value.get_boolean())
        self.settings["extensions"] = value.get_boolean()
        save_settings(self.settings)

    def _preview_changed(self, action, value):
        action.set_state(value)
        on = value.get_boolean()
        self.preview.set_visible(on)
        if on:
            self._selection_changed()
        self.settings["preview"] = on
        save_settings(self.settings)

    # ------------------------------------------------------------ opening --
    def open_selection(self):
        self.open_paths(self.selection())

    def open_paths(self, paths):
        if not paths:
            return
        if self.location == "trash:":
            kiteui.message(self, "Restore it to open it",
                           "Items in the Trash cannot be opened. Restore puts the item back where it was.")
            return
        entries = [self.view.entries.get(p) or Entry(p) for p in paths]
        folders = [e for e in entries if e.is_dir]
        files = [e for e in entries if not e.is_dir]
        if folders and not files and len(folders) == 1:
            self.go(folders[0].path)
            return
        # Several folders: the first here, the others in new tabs beside it.
        for extra in folders[1:] if not files else folders:
            self.open_in_new_tab(extra.path)
        if folders and not files:
            self.go(folders[0].path)
        by_app = {}
        for e in files:
            app = Gio.AppInfo.get_default_for_type(e.content_type, False) if e.content_type else None
            if app is None:
                if archive.is_archive(e.name, e.content_type) and archive.available():
                    self._show_archive(e.path)
                else:
                    dialogs.open_with(self, e, lambda a, e=e: self._launch(a, [e.path]))
                continue
            by_app.setdefault(app.get_id() or id(app), (app, []))[1].append(e.path)
        for app, plist in by_app.values():
            self._launch(app, plist)

    def _launch(self, app, paths):
        files = [Gio.File.new_for_path(p) for p in paths]
        ctx = common.launch_context(self)
        try:
            if app.supports_files() or not app.supports_uris():
                app.launch(files, ctx)
            else:
                app.launch_uris([f.get_uri() for f in files], ctx)
            for p in paths:
                if not os.path.isdir(p):
                    Gtk.RecentManager.get_default().add_item(names.path_to_uri(p))
        except GLib.Error as e:
            kiteui.message(self, "Could not open with %s" % app.get_display_name(), e.message, error=True)

    def open_with(self):
        entries = self.view.selected_entries()
        if len(entries) != 1:
            return
        if entries[0].is_dir:
            self._choose_folder_app(entries[0].path)
            return
        dialogs.open_with(self, entries[0], lambda a: self._launch(a, [entries[0].path]))

    def open_in_new_window(self):
        for e in self.view.selected_entries():
            if e.is_dir:
                self.app.open_window(e.path)

    def open_containing_folder(self):
        paths = self.selection()
        if paths:
            self.go(os.path.dirname(paths[0]), select=[paths[0]])

    # --------------------------------------------------------- file actions --
    def new_folder(self):
        if not self.is_folder():
            return
        name = dialogs.new_folder(self, self.location)
        if not name:
            return
        path = os.path.join(self.location, name)
        try:
            os.mkdir(path)
        except OSError as e:
            kiteui.message(self, "Could not make the folder", engine._message(e), error=True)
            return
        self._show_new(path)
        self.remember(undo.Record("new", [(None, path)]), "Made “%s”" % names.base(path), banner=False)

    def new_text_file(self):
        if not self.is_folder():
            return
        name = dialogs.new_folder(self, self.location, title="New text file", default="New text file.txt",
                                  is_dir=False)
        if not name:
            return
        path = os.path.join(self.location, name)
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)
            os.close(fd)
        except OSError as e:
            kiteui.message(self, "Could not make the file", engine._message(e), error=True)
            return
        self._show_new(path)
        self.remember(undo.Record("new", [(None, path)]), "Made “%s”" % names.base(path), banner=False)

    def _show_new(self, path):
        self.view.update_entry(Entry(path))
        self.view.select_paths([path])
        self.view._show_page()

    def rename(self):
        paths = self.selection()
        if len(paths) != 1 or self.location == "trash:":
            return
        old = paths[0]
        new = dialogs.rename(self, old)
        if not new:
            return
        target = os.path.join(os.path.dirname(old), new)
        try:
            engine.rename_item(old, target)
        except OSError as e:
            kiteui.message(self, "Could not rename", engine._message(e), error=True)
            return
        self.renamed(old, target)

    def renamed(self, old, target):
        """After OLD became TARGET (here or in Properties): undo, the view."""
        self.remember(undo.Record("rename", [(old, target)]), "Renamed “%s”" % names.base(old),
                      banner=False)
        if self.view.folder == os.path.dirname(old):
            self.view.remove_entries([old])
            self.view.update_entry(Entry(target))
            self.view.select_paths([target])

    def to_clipboard(self, op):
        paths = self.selection()
        if not paths or self.location == "trash:":
            return              # restore first: the Trash is not a place to copy from
        self.app.clipboard.put(op, paths)
        n = len(paths)
        self.say("%s %s · paste with Ctrl+V" % (
            "Cut" if op == "cut" else "Copied", "“%s”" % names.base(paths[0]) if n == 1
            else "%d items" % n))

    def _clipboard_changed(self):
        for t in self.model:
            t.page.view.set_cut(self.app.clipboard.cut_paths())

    def paste(self, into=None):
        dest = into or (self.location if self.is_folder() else None)
        if not dest:
            return
        if not os.access(dest, os.W_OK):
            kiteui.message(self, "This folder is read-only",
                           "You cannot add files to “%s”." % (names.base(dest) or dest), error=True)
            return

        def got(op, paths):
            if not paths:
                self.say("Nothing to paste: the clipboard holds no files.")
                return
            move = op == "cut"
            self.jobs.transfer("move" if move else "copy", paths, dest,
                               lambda res, err: self._after_transfer(res, err, clear_cut=move,
                                                                     op="move" if move else "copy"))
        self.app.clipboard.read(got)

    def paste_into(self):
        entries = self.view.selected_entries()
        if len(entries) == 1 and entries[0].is_dir:
            self.paste(into=entries[0].path)

    def _after_transfer(self, result, error, clear_cut=False, op="copy"):
        if clear_cut and result is not None and not result.cancelled and not result.trouble:
            self.app.clipboard.clear()
        if result is not None and (result.pairs or result.replaced or result.emptied):
            self.remember(undo.Record(op, result.pairs, result.emptied), undo.transfer_words(op, result),
                          banner=False)
        if result is None or self.page is None or not self.is_folder():
            return
        made = [p for p in result.created if os.path.dirname(p) == self.location]
        for p in made:
            if os.path.lexists(p):
                self.view.update_entry(Entry(p))
        if made:
            self.view._show_page()
            self.view.select_paths(made)

    def duplicate(self):
        paths = self.selection()
        if paths and self.location != "trash:":
            self.jobs.transfer("copy", paths, None, self._after_transfer)

    def move_to_trash(self, paths=None):
        paths = paths or self.selection()
        if not paths:
            return
        if self.location == "trash:":
            self.delete_forever()
            return
        view = self.view

        def done(res, err):
            if res is None:
                return
            view.remove_entries([p for p in paths if not os.path.lexists(p)])
            view._show_page()
            if self.page is not None:
                self._update_header()
            if getattr(res, "no_trash", None):
                n = len(res.no_trash)
                if kiteui.confirm(self, "Delete for ever?",
                                  "%s %s cannot be moved there. Delete %s for ever? This cannot be undone." % (
                                      res.why_no_trash,
                                      "“%s”" % names.base(res.no_trash[0]) if n == 1
                                      else "%d items" % n, "it" if n == 1 else "them"),
                                  ok="Delete for ever", destructive=True):
                    self.jobs.delete(res.no_trash, lambda r, e: self.reload())
            elif res.created:
                n = len(res.created)
                self.remember(undo.Record("trash", getattr(res, "items", [])), "Moved %s to the Trash" % (
                    "“%s”" % names.base(paths[0]) if n == 1 else "%d items" % n))
            self._trash_changed()
        self.jobs.trash(paths, done)

    # --------------------------------------------------------------- undo --
    def remember(self, record, text, banner=True):
        """Keep RECORD as the next thing Ctrl+Z reverses (A4-8) and say what was
        done; after a move to the Trash a notice offers Undo, as Windows'
        does."""
        if record:
            older = self.app.undos
            if record.kind in ("copy", "move"):         # one that was cut short and gone on with is one step
                mine = set(record.pairs)
                older = [r for r in older if r.kind != record.kind or not r.pairs or not mine.issuperset(r.pairs)]
            self.app.undos = older[1 - undo.STEPS:] + [record]
            self.app.redos.clear()
        else:
            self.say(text)
            return
        self.say("%s · Ctrl+Z to undo" % text)
        if banner and self.page is not None and self.is_folder():
            button = kiteui.pill_button("Undo", compact=True)
            button.connect("clicked", lambda *_: self.undo(record))     # this one, whatever came after it
            self.page.banner(text, [button])

    def undo(self, record=None):
        """Reverse RECORD, or the last thing that was done."""
        self._step(record)

    def redo(self):
        """Do once more what was undone last."""
        self._step(None, again=True)

    def _step(self, record, again=False):
        """One at a time: the one before may need what this one puts back."""
        if self.app.undoing:
            self.app.undo_next.append((self, record, again))
            return
        mine, other = (self.app.redos, self.app.undos) if again else (self.app.undos, self.app.redos)
        if record is not None and record not in mine:
            return                      # done already
        if not mine:
            self.say("Nothing to redo" if again else "Nothing to undo")
            return
        if record is None:
            record = mine[-1]
        elif record is not mine[-1]:
            other.clear()               # from the middle: what was undone before it no longer follows on it
        mine.remove(record)
        self.app.undoing = True
        if self.page is not None:
            self.page.banner(None)

        def done(result, err):
            self.app.undoing = False
            back, failed = result if result else ([], [])
            following, self.app.undo_next = self.app.undo_next, []
            if record.stopped:
                mine.append(record)
            elif not failed and following:
                (window, wanted, way), self.app.undo_next = following[0], following[1:]
                GLib.idle_add(lambda: (window._step(wanted, way), False)[1])
            if failed:
                # the others count on this one: alone they would take the wrong things
                mine.clear()
                other.clear()
            if record.again:
                other.append(record.again)
            if failed:
                kiteui.message(self, "Some things could not be done again" if again else "Some things could not be put back",
                               "\n".join("%s: %s" % (names.base(p), m) for p, m in failed[:6]), error=True)
            elif record.stopped:
                self.say("Stopped. Ctrl+Y does the rest." if again else "Stopped. Ctrl+Z undoes the rest.")
            elif result and again:
                self.say("Done again: %s%s" % (record.label()[5:], " · Ctrl+Y for the next one"
                                                           if self.app.redos else " · Ctrl+Z to undo"))
            elif result:
                self.say("Undone: %s · Ctrl+Y to redo%s" % (record.label()[5:], ", Ctrl+Z for the one before"
                                                                        if self.app.undos else ""))
            if self.page is not None and self.is_folder():
                self.reload()
                if back:
                    self.view._select_after = [p for p in back if os.path.dirname(p) == self.location]
            self._trash_changed()

        self.jobs.run(record.label(), "edit-redo-symbolic" if again else "edit-undo-symbolic", "undo", record.reverse, done)

    def delete_forever(self):
        paths = self.selection()
        if not paths:
            return
        n = len(paths)
        what = "“%s”" % (self.view.entries[paths[0]].name if paths[0] in self.view.entries
                                   else names.base(paths[0])) if n == 1 else "%d items" % n
        if not kiteui.confirm(self, "Delete %s for ever?" % what,
                              "It will not go to the Trash and cannot be brought back.",
                              ok="Delete for ever", destructive=True):
            return
        items = [self.page.trash_items[p] for p in paths if p in self.page.trash_items] \
            if self.location == "trash:" else []
        view = self.view

        def done(res, err):
            for item in items:
                if os.path.lexists(item.path):      # stopped, or it could not go: still in the Trash,
                    continue                        # with where it came from
                try:
                    os.unlink(item.info)
                except OSError:
                    pass
            view.remove_entries([p for p in paths if not os.path.lexists(p)])
            view._show_page()
            if self.page is not None:
                self._update_header()
            self.sidebar.rebuild()
        self.jobs.delete(paths, done)

    def restore(self, all_items=False):
        if self.location != "trash:":
            return
        page = self.page
        paths = list(page.trash_items) if all_items else self.selection()
        items = [page.trash_items[p] for p in paths if p in page.trash_items]
        if not items:
            return

        def work(cancel):
            res = engine.Result()
            for item in items:
                if cancel.is_set():
                    res.cancelled = True
                    break
                try:
                    res.created.append(trash.restore(item))
                except OSError as e:
                    res.failed.append((item.original, engine._message(e)))
            return res

        def done(res, err):
            if res is not None and res.created:
                n = len(res.created)
                self.say("Restored %s" % ("“%s”" % names.base(res.created[0])
                                                     if n == 1 else "%d items" % n))
            self._trash_changed()
        self.jobs.run("Restoring %d item%s" % (len(items), "" if len(items) == 1 else "s"),
                      "edit-undo-symbolic", "restore", work, done)

    def empty_trash(self):
        if trash.is_empty():
            return
        n = len(trash.list_all())
        if not kiteui.confirm(self, "Empty the Trash?",
                              "%s will be deleted for ever. This cannot be undone." % (
                                  "1 item" if n == 1 else "%d items" % n),
                              ok="Empty Trash", destructive=True):
            return

        def done(res, err):
            if self.page is not None:
                self._update_header()
            self.sidebar.rebuild()
            self._trash_changed()
        self.jobs.run("Emptying the Trash", "user-trash-symbolic", "empty the Trash",
                      lambda cancel: trash.empty(cancel=cancel), done)

    def properties(self):
        entries = self.view.selected_entries()
        if entries:
            properties.Properties(self, entries, renamed=self.renamed)

    def properties_here(self):
        if self.is_folder():
            properties.Properties(self, [Entry(self.location)])

    def copy_path(self):
        paths = self.selection() or ([self.location] if self.is_folder() else [])
        if not paths:
            return
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text("\n".join(paths), -1)
        self.say("Path copied")

    def terminal(self):
        entries = self.view.selected_entries()
        folder = entries[0].path if len(entries) == 1 and entries[0].is_dir else self.location
        self._terminal(folder)

    def terminal_here(self):
        if self.is_folder():
            self._terminal(self.location)

    def _terminal(self, folder, exe=None):
        if not folder or not folder.startswith("/"):
            return
        full = exe or openwith.pick_terminal(shutil.which)
        if full:
            try:
                proc = subprocess.Popen(openwith.terminal_argv(full, folder), cwd=folder, start_new_session=True,
                                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL)
                common.own_scope(proc.pid, os.path.basename(full))
                return
            except OSError:
                pass
        kiteui.message(self, "No terminal found", "Install KiteOS Terminal or another terminal app.", error=True)

    def set_wallpaper(self):
        entries = self.view.selected_entries()
        if len(entries) != 1 or not entries[0].is_picture:
            return
        data = {}
        try:
            with open(DESKTOP_JSON, encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                data = {}
        except (OSError, ValueError):
            data = {}
        data["wallpaper"] = entries[0].path
        try:
            os.makedirs(os.path.dirname(DESKTOP_JSON), exist_ok=True)
            tmp = DESKTOP_JSON + ".kite-files"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=1)
            os.replace(tmp, DESKTOP_JSON)
        except OSError as e:
            kiteui.message(self, "Could not set the wallpaper", engine._message(e), error=True)
            return
        self.say("Wallpaper set")

    def bookmark(self):
        if self.is_folder():
            add_bookmark(self.location)
            self.say("Added “%s” to the bookmarks" % (names.base(self.location) or "/"))

    # ---------------------------------------------------------- archives --
    def _archive_entry(self):
        entries = self.view.selected_entries()
        if len(entries) == 1 and not entries[0].is_dir and archive.is_archive(entries[0].name,
                                                                             entries[0].content_type):
            return entries[0]
        return None

    def _need_bsdtar(self):
        if archive.available():
            return True
        kiteui.message(self, "Archives need bsdtar", "Install the package libarchive-tools.", error=True)
        return False

    def extract_here(self, path=None, folder=None, password=None):
        e = None if path else self._archive_entry()
        path = path or (e.path if e else None)
        if not path or not self._need_bsdtar():
            return
        folder = folder or os.path.dirname(path)

        def done(made, err):
            if isinstance(err, archive.Locked):
                told = kiteui.ask_text(self, "“%s” is locked" % names.base(path),
                                       "That password is not right. Try again." if err.wrong else "Type the password it was made with.",
                                       ok="Extract", password=True)
                if told:
                    self.extract_here(path, folder, told)
                return
            if made and os.path.dirname(made) == self.location:
                self._show_new(made)
            if made:
                self.remember(undo.Record("new", [(None, made)]), "Extracted “%s”" % names.base(path), banner=False)
        self.jobs.run("Extracting “%s”" % names.base(path), "package-x-generic-symbolic",
                      "extract", lambda cancel: archive.extract(path, folder, None, cancel, password), done)

    def extract_to(self, path=None):
        e = None if path else self._archive_entry()
        path = path or (e.path if e else None)
        if not path or not self._need_bsdtar():
            return
        chooser = Gtk.FileChooserDialog(title="Extract to", transient_for=self,
                                        action=Gtk.FileChooserAction.SELECT_FOLDER)
        chooser.add_button("Cancel", Gtk.ResponseType.CANCEL)
        kiteui.add_class(chooser.add_button("Extract here", Gtk.ResponseType.OK), "suggested-action")
        chooser.set_current_folder(os.path.dirname(path))
        r = chooser.run()
        folder = chooser.get_filename()
        chooser.destroy()
        if r == Gtk.ResponseType.OK and folder:
            self.extract_here(path, folder)

    def archive_contents(self):
        e = self._archive_entry()
        if e is not None:
            self._show_archive(e.path)

    def _show_archive(self, path):
        if not self._need_bsdtar():
            return

        def shown(entries):
            dialogs.archive_contents(self, path, entries, lambda: self.extract_here(path),
                                     lambda: self.extract_to(path))
        kiteui.run_async(lambda: archive.list_details(path), shown,
                         lambda err: kiteui.message(self, "Could not read the archive", str(err), error=True))

    def compress(self):
        paths = self.selection()
        if not paths or not self._need_bsdtar():
            return
        answer = dialogs.compress(self, paths)
        if not answer:
            return
        out, fmt = answer

        def done(made, err):
            if made and os.path.dirname(made) == self.location:
                self._show_new(made)
        self.jobs.run("Compressing to “%s”" % names.base(out), "package-x-generic-symbolic",
                      "compress", lambda cancel: archive.compress(paths, out, fmt, cancel), done)

    # ------------------------------------------------------ devices, drops --
    def leave_paths(self, roots):
        """Tabs showing a folder on ROOTS (mount points about to go) go Home."""
        for root in roots:
            root = root.rstrip("/")
            if not root:
                continue
            for t in list(self.model):
                if t.location and (t.location == root or t.location.startswith(root + "/")):
                    self._go_in(t, HOME)

    def _computer_changed(self):
        if not self._computer_source:
            self._computer_source = GLib.timeout_add(300, self._computer_again)

    def _computer_again(self):
        self._computer_source = 0
        page = self.page
        if page is not None and self.location == "computer:" and page.computer is not None:
            self._show_computer(page)
        return False

    def _computer_open(self, target):
        """A tile in Computer was opened: a folder or open drive (its path),
        else a drivetools.Item (mount it, or say why it cannot be opened)."""
        if isinstance(target, str):
            self.go(target)
        elif target.gvolume is not None:
            self.sidebar._mount_volume(target.gvolume)
        elif target.info.state == "closed":
            drivetools.open_block(self, target.info.fs, self.go)
        else:
            kiteui.message(self, "“%s”: %s" % (target.title, target.info.reason or "Files cannot open it"),
                           "Right-click it for what can be done. Format… makes it usable, and deletes what is on it.")

    def _computer_menu(self, target, event):
        """Right-click on a drive tile in Computer: open it, and the drive
        tools (drivetools.py) when the drive is one UDisks knows."""
        if not isinstance(target, str):
            self._computer_item_menu(target, event)
            return
        path = target
        mount = None
        for m in Gio.VolumeMonitor.get().get_mounts():
            if m.get_root().get_path() == path and not m.is_shadowed():
                mount = m
        menu = Gtk.Menu()
        kiteui.add_class(menu, "kite-files-menu")

        def item(text, cb):
            mi = Gtk.MenuItem(label=text)
            mi.connect("activate", lambda *_: cb())
            menu.append(mi)
        item("Open", lambda: self.go(path))
        item("Open in new tab", lambda: self.open_in_new_tab(path, background=False))
        if mount is not None and (mount.can_eject() or mount.can_unmount()):
            item("Eject" if mount.can_eject() else "Unmount", lambda: self._eject(mount))
        where = drivetools.locate(mount) if mount is not None else (path, None)
        tools = drivetools.actions_for(where)
        if tools:
            menu.append(Gtk.SeparatorMenuItem())
        for label, action in tools:
            item(label, lambda a=action: drivetools.act(self, a, where))
        if "properties" not in [a for _l, a in tools]:
            item("Properties", lambda: properties.Properties(self, [Entry(path)]))
        menu.attach_to_widget(self, None)
        menu.connect("deactivate", lambda m: GLib.idle_add(m.destroy))
        menu.show_all()
        menu.popup_at_pointer(event)

    def _computer_item_menu(self, it, event):
        menu = Gtk.Menu()
        kiteui.add_class(menu, "kite-files-menu")

        def item(text, cb):
            mi = Gtk.MenuItem(label=text)
            mi.connect("activate", lambda *_: cb())
            menu.append(mi)
        if it.gvolume is not None or it.info.state == "closed":
            item("Open", lambda: self._computer_open(it))
        tools = drivetools.actions_for(it.where)
        if tools and menu.get_children():
            menu.append(Gtk.SeparatorMenuItem())
        for label, action in tools:
            item(label, lambda a=action: drivetools.act(self, a, it.where))
        if not menu.get_children():
            return
        menu.attach_to_widget(self, None)
        menu.connect("deactivate", lambda m: GLib.idle_add(m.destroy))
        menu.show_all()
        menu.popup_at_pointer(event)

    def _eject(self, mount):
        root = mount.get_root().get_path()
        if root:
            self.leave_paths([root])
        op = Gtk.MountOperation(parent=self)

        def done(m, result, eject):
            try:
                (m.eject_with_operation_finish if eject else m.unmount_with_operation_finish)(result)
                self.say("“%s” can be removed now" % m.get_name())
            except GLib.Error as e:
                kiteui.message(self, "Could not eject “%s”" % m.get_name(), e.message, error=True)
        if mount.can_eject():
            mount.eject_with_operation(Gio.MountUnmountFlags.NONE, op, None, done, True)
        else:
            mount.unmount_with_operation(Gio.MountUnmountFlags.NONE, op, None, done, False)

    def _sidebar_dropped(self, _s, paths, location, op):
        if op == "trash":
            if self.location == "trash:":
                return
            self.move_to_trash(paths)
            return
        self._drop_transfer(op, paths, location)

    def _sidebar_bookmarked(self, _s, added, dropped):
        if len(added) == 1:
            self.say("Added “%s” to the bookmarks" % (names.base(added[0].rstrip("/")) or "/"))
        elif added:
            self.say("Added %d folders to the bookmarks" % len(added))
        elif any(os.path.isdir(p) for p in dropped):
            self.say("Already in the bookmarks")
        else:
            self.say("Only folders can go in the bookmarks")

    # ------------------------------------------------------------ closing --
    def _closing(self, *_):
        if not self.jobs.busy():
            return False
        if kiteui.confirm(self, "Stop what is running?",
                          "Copies that are not finished are stopped; nothing half-written is left behind.",
                          ok="Stop and close", destructive=True):
            self.jobs.cancel_all()
            self.hide()
            self._close_after_jobs = True
            GLib.timeout_add(200, self._close_when_idle)
        return True

    def _close_when_idle(self):
        if self.jobs.busy():
            return True
        self.destroy()
        return False

    def _destroyed(self, *_):
        if self._said:
            GLib.source_remove(self._said)
            self._said = 0
        if self._computer_client is not None:
            self._computer_client.unlisten(self._computer_changed)
            self._computer_client = None
        if self._computer_source:
            GLib.source_remove(self._computer_source)
            self._computer_source = 0
        for t in self.model:
            if t.page is not None:
                t.page.stop_special()
                t.page.view.stop()
        if self._clipboard_changed in self.app.clipboard.listeners:
            self.app.clipboard.listeners.remove(self._clipboard_changed)
        w, h = self.get_size()
        if not self.is_maximized() and w > 0:
            s = load_settings()
            s["width"], s["height"] = w, h
            save_settings(s)
