"""The KiteOS Notes window: the library of notebooks, and a notebook open
for writing (its pages in the side column, the writing surface beside it).

Saving: a page is written to disk SAVE_MS after the last change to it, every
SAVE_LATEST_MS while somebody writes on, typed words a second after the first
one that is not there yet, and at once when the notebook or the window closes.
Another thread waits for the disk, so a save never holds up a line (_write_aside).
When the notes folder is in a git repository, every save after which nobody
wrote on is a commit and the push follows 30 s after the last one (kitenotes.sync); nothing else runs in the background.
"""
import contextlib
import copy
import os
import threading

from gi.repository import Gdk, Gio, GLib, Gtk

import kitetime
import kiteui

from . import canvas as canvas_mod
from . import dialogs, edit, model, prefs as prefs_mod, render, search, sync

SAVE_MS = 1000
SAVE_LATEST_MS = 3000           # who writes on and on is saved this often meanwhile
THUMB_W = 116
COVER_W = 148

TOOLS = (("pen", "Pen", "kite-notes-pen-symbolic"),
         ("highlighter", "Highlighter", "kite-notes-highlighter-symbolic"),
         ("eraser", "Eraser", "kite-notes-eraser-symbolic"),
         ("lasso", "Lasso", "kite-notes-lasso-symbolic"),
         ("shape", "Shapes", "kite-notes-shapes-symbolic"),
         ("text", "Text", "kite-notes-text-symbolic"))
TEXT_SIZE_NAMES = (("Normal", 110), ("Large", 140), ("Heading", 200), ("Title", 280))


def _icon_button(icon, tooltip, callback, toggle=False):
    button = kiteui.round_button(icon, tooltip, toggle=toggle)
    button.connect("toggled" if toggle else "clicked", lambda *_: callback())
    return button


class NotesWindow(kiteui.Window):
    def __init__(self, app):
        super().__init__(application=app, title="Notes", default_size=kiteui.fit_to_screen(1240, 820))
        self.set_icon_name("kite-notes")
        kiteui.add_class(self, "kite-notes")
        self.prefs = prefs_mod.load()
        self.folder = prefs_mod.folder(self.prefs)
        self.folder_gone = self._folder_ready()
        self.nb = None
        self.notebooks = []
        self.dirty = set()              # page ids waiting to be written
        self.save_error = ""            # why the last save failed
        self.dirty_nb = False
        self.save_source = 0
        self.unsaved_since = 0          # when the first change came that is not on the disk
        self.writing = None             # what another thread writes just now (_write_aside)
        self.asking, self.news_waiting = False, []      # for a password changed elsewhere; what a pull brought meanwhile
        self.uncommitted = False        # it was saved while somebody wrote on
        self.saved_nb = None
        self.thumbs = {}                # page id -> (version, surface)
        self.cover_pictures = {}        # notebook folder -> (stamp, picture of its first page): drawn once, not at each scroll
        self.cover_queue = []           # the ones still to draw
        self.thumb_stale = set()        # pages whose side-column picture waits for the next save
        self.clip = []                  # copied page items
        self.keys = {}                  # notebook id -> key of an encrypted notebook opened this session (memory only)
        self.filter = "all"
        self.syncer = None
        self.sync_status = {"state": "local"}
        self._build()
        self.canvas.on_kept = self._write_aside
        self.connect("delete-event", self._closing)
        self._show_mode()
        self._watch_devices()
        self._build_toolbar()
        self._start_sync()
        self.show_library()
        last = self.prefs.get("last")
        if last and os.path.isfile(os.path.join(self.folder, last, "notebook.json")):
            try:
                last_nb = model.open_notebook(os.path.join(self.folder, last))
                if not last_nb.encrypted:       # an encrypted one waits in the library for its password
                    self.open_notebook(last_nb)
            except (OSError, ValueError):
                pass
        if self.folder_gone:
            GLib.idle_add(self._tell_folder_gone)

    def _build(self):
        """What is on the screen (a phone builds its own: kitemedia/notes.py)."""
        # ---- side column ----
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        kiteui.add_class(side, "kite-notes-side")
        kiteui.mica_side(side)
        side.set_size_request(232, -1)
        self.side_stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=120)
        self.side_stack.add_named(self._library_side(), "library")
        self.side_stack.add_named(self._pages_side(), "pages")
        side.pack_start(self.side_stack, True, True, 0)
        side.pack_end(self._sync_row(), False, False, 0)

        # ---- main area ----
        self.main_stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=120)
        self.main_stack.add_named(self._library_page(), "library")
        self.canvas = canvas_mod.Canvas(self.prefs, on_changed=self._page_edited, on_page=self._page_in_view,
                                        on_state=self._update_state, on_menu=self._canvas_menu,
                                        on_pen=self._pen_found)
        self.toolbar = Gtk.Box(spacing=4)
        kiteui.add_class(self.toolbar, "kite-notes-toolbar")
        # on a narrow window the options scroll sideways (a finger or the wheel)
        room = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                                  vscrollbar_policy=Gtk.PolicyType.NEVER)
        room.set_propagate_natural_width(True)
        room.set_propagate_natural_height(True)
        kiteui.add_class(room, "kite-notes-toolbar-room")
        room.add(self.toolbar)
        room.set_halign(Gtk.Align.CENTER)
        room.set_valign(Gtk.Align.START)
        room.set_margin_top(8)
        self.canvas.add_overlay(room)
        self.canvas.set_selbar(self._selection_bar())
        self.canvas.add_overlay(self._pen_note())
        self.main_stack.add_named(self.canvas, "notebook")
        # the strip of tools down the left of the page on a narrow window
        self.rail = self._icon_group(TOOLS, self._tool_chosen, self.prefs["tool"])
        self.rail.set_orientation(Gtk.Orientation.VERTICAL)
        kiteui.add_class(self.rail, "kite-notes-rail")
        self.rail.set_halign(Gtk.Align.START)
        self.rail.set_valign(Gtk.Align.CENTER)
        self.rail.set_margin_start(8)
        self.rail.show_all()
        self.rail.set_no_show_all(True)
        self.rail.hide()
        self.canvas.add_overlay(self.rail)
        self.layout = kiteui.SideLayout(self, side, self.main_stack, tooltip="Notebooks and pages")
        self.layout.connect_narrow(self._narrow)
        self.add(self.layout)

        # ---- title bar ----
        self.undo_button = _icon_button("edit-undo-symbolic", "Undo (Ctrl+Z)", lambda: self.canvas.undo())
        self.redo_button = _icon_button("edit-redo-symbolic", "Redo (Ctrl+Shift+Z)", lambda: self.canvas.redo())
        self.header.pack_start(self.undo_button)
        self.header.pack_start(self.redo_button)
        # the tools in the title bar: names and icons, icons only, or (a narrow
        # window, owner 2026-12-19) nothing there and a vertical strip down the
        # left of the page instead. A Squeezer shows the first that fits; its
        # smallest (nothing) sets the window's minimum, so the window can narrow.
        self.tools = kiteui.pill_group(TOOLS, on_change=self._tool_chosen, active=self.prefs["tool"])
        self.tools_icons = self._icon_group(TOOLS, self._tool_chosen, self.prefs["tool"])
        for group in (self.tools, self.tools_icons):
            kiteui.add_class(group, "kite-notes-tools")
        self.tools_none = Gtk.Box()
        tools_box = kiteui.Squeezer(self.tools, self.tools_icons, self.tools_none)
        self.tools_squeezer = tools_box
        self.search = kiteui.search_entry("Search notes")
        self.search.set_width_chars(5)          # 28 where there is room
        self.search.set_max_width_chars(28)
        self.search.connect("search-changed", lambda *_: self._search_changed())
        self.search.connect("stop-search", lambda entry: entry.set_text(""))        # Escape
        self.centre = Gtk.Stack()
        self.centre.set_hhomogeneous(False)
        self.centre.add_named(self.search, "library")
        self.centre.add_named(tools_box, "notebook")
        self.set_centre(self.centre)

        self.more_button = _icon_button("view-more-symbolic", "More", self._more_menu)
        self.header.pack_end(self.more_button)
        # Pen only: one round toggle with the pen icon, lit while only the pen
        # writes (owner, 2026-12-19: "pen active or not", "icon only is ok");
        # its tooltip says what it does; greyed out on a computer without a touch
        # screen or without a pen
        self.mode_icons = Gtk.ToggleButton()
        self.mode_icons.add(kiteui.icon_image("kite-notes-pen-symbolic"))
        kiteui.add_class(self.mode_icons, "kite-notes-mode", "kite-notes-mode-icon", "kite-pill")
        self.mode_icons.set_valign(Gtk.Align.CENTER)
        self.mode_icons.set_active(self.prefs["mode"] == "pen")
        self.mode_icons.connect("toggled", self._pen_toggled)
        self.mode_full = self.mode_icons            # (one button: the names the rest of the code uses)
        self.mode_button = self.mode_icons
        self.mode_button.set_valign(Gtk.Align.CENTER)
        self.header.pack_end(self.mode_button)
        self.image_button = _icon_button("insert-image-symbolic", "Insert a picture", self.insert_picture)
        self.header.pack_end(self.image_button)
        self.new_button = kiteui.pill_button("New notebook", icon="list-add-symbolic", suggested=True)
        self.new_button.connect("clicked", lambda *_: self.new_notebook())
        self.header.pack_end(self.new_button)
        for widget in (self.undo_button, self.redo_button, self.mode_button, self.image_button, self.new_button):
            widget.show_all()
            widget.set_no_show_all(True)

        self.connect("key-press-event", self._key)
        self.connect("size-allocate", lambda *_: self._fit_header())
        self.tools_squeezer.connect("size-allocate", lambda *_: GLib.idle_add(self._rail_check))
        self.layout.show_all()
        self.header.show_all()

    def _folder_ready(self):
        """Make the notes folder where there is none yet. When that cannot be (it
        is on a disk that is not connected), Notes opens with the folder on this
        computer, for this time; returns the folder that is gone then."""
        try:
            os.makedirs(self.folder, exist_ok=True)
            return None
        except OSError:
            gone, self.folder = self.folder, prefs_mod.default_folder()
            try:
                os.makedirs(self.folder, exist_ok=True)
            except OSError:
                pass                    # (the library is empty then, and a new notebook says why)
            return gone

    def _tell_folder_gone(self):
        kiteui.message(self, "Your notes folder can't be opened",
                       "%s\n\nIf it is on another disk, connect it and open Notes again. Until then Notes shows the "
                       "folder %s. Another folder can be chosen in More > Settings."
                       % (self._short(self.folder_gone), self._short(self.folder)), error=True)
        return False

    def _try(self, words, work):
        """WORK() writes to the notes folder: a full or missing disk is told, not
        lost in the log. Returns (done, what WORK returned)."""
        self._written()
        nb = self.nb
        try:
            with self._files():
                if nb is not None and not self._news_first():
                    return False, None  # its password was changed on another computer, and nobody knows the new one
                return True, work()
        except (OSError, ValueError) as e:
            kiteui.message(self, words, getattr(e, "strerror", None) or str(e), error=True)
            return False, None

    def _files(self):
        """Held while files of a notebook are looked at and written: no merge of git's comes in between (sync.Files)."""
        return self.syncer.git.files if self.syncer else contextlib.nullcontext()

    # ================================================================ library
    def _library_side(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.filters = kiteui.SideList()
        self.filters.set_margin_top(12)
        for key, title, icon in (("all", "All notebooks", "kite-notes-notebook-symbolic"),
                                 ("recent", "Recent", "document-open-recent-symbolic"),
                                 ("pdf", "Imported PDFs", "x-office-document-symbolic")):
            row = Gtk.ListBoxRow()
            row.key = key
            line = Gtk.Box(spacing=12)
            line.pack_start(kiteui.icon_image(icon, 16), False, False, 0)
            line.pack_start(kiteui.label(title, ellipsize=True), True, True, 0)
            row.add(line)
            self.filters.add(row)
        self.filters.select_row(self.filters.get_row_at_index(0))
        self.filters.connect("row-selected", self._filter_chosen)
        box.pack_start(self.filters, False, False, 0)
        return box

    def _filter_chosen(self, _box, row):
        if row is None:
            return
        self.filter = row.key
        if self.search.get_text():
            self.search.set_text("")
        self.fill_library()
        self.layout.close() if getattr(self.layout, "narrow", False) else None

    def _library_page(self):
        self.library_stack = Gtk.Stack()
        self.covers = Gtk.FlowBox()
        self.covers.set_valign(Gtk.Align.START)
        self.covers.set_selection_mode(Gtk.SelectionMode.NONE)
        self.covers.set_activate_on_single_click(True)
        self.covers.set_homogeneous(True)
        self.covers.set_max_children_per_line(12)
        self.covers.set_column_spacing(20)
        self.covers.set_row_spacing(22)
        for m in ("start", "end"):
            getattr(self.covers, "set_margin_" + m)(28)
        self.covers.set_margin_top(24)
        self.covers.set_margin_bottom(28)
        self.covers.connect("child-activated", lambda _f, child: self.open_notebook(child.nb))
        # a right click (or a finger held still: the compositor makes it one) on a cover
        self.covers.connect("button-press-event", self._covers_press)
        self.covers.connect("popup-menu", self._covers_menu_key)
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroll.add(self.covers)
        kiteui.add_class(scroll, "kite-notes-library")
        self.library_stack.add_named(scroll, "covers")

        self.empty_box = Gtk.Box()
        kiteui.add_class(self.empty_box, "kite-notes-library")
        self.library_stack.add_named(self.empty_box, "empty")

        self.results = kiteui.Card()
        results_page = kiteui.page(self.results, width=760)
        kiteui.add_class(results_page, "kite-notes-library")
        self.results_title = None
        self.library_stack.add_named(results_page, "results")
        return self.library_stack

    def fill_library(self):
        self.notebooks = model.list_notebooks(self.folder)
        for nb in self.notebooks:
            if nb.encrypted and nb.id in self.keys:
                self._use_kept_key(nb)
        shown = self.notebooks
        if self.filter == "recent":
            shown = shown[:12]
        elif self.filter == "pdf":
            shown = [nb for nb in shown if nb.data.get("pdf")]
        for child in self.covers.get_children():
            self.covers.remove(child)
        for nb in shown:
            self.covers.add(self._cover(nb))
        self.covers.show_all()
        for child in self.empty_box.get_children():
            self.empty_box.remove(child)
        if not shown:
            if self.filter == "pdf":
                state = kiteui.empty_state("x-office-document-symbolic", "No imported PDFs",
                                           "Import a PDF to write on its pages.",
                                           self._button("Import a PDF…", self.import_pdf))
            else:
                buttons = Gtk.Box(spacing=8)
                buttons.pack_start(self._button("New notebook", self.new_notebook, suggested=True), False, False, 0)
                buttons.pack_start(self._button("Import a PDF…", self.import_pdf), False, False, 0)
                state = kiteui.empty_state("kite-notes", "No notebooks yet",
                                           "Notebooks are kept in %s." % self._short(self.folder), buttons)
            state.set_hexpand(True)
            self.empty_box.pack_start(state, True, True, 0)
            self.empty_box.show_all()
            self.library_stack.set_visible_child_name("empty")
        else:
            self.library_stack.set_visible_child_name("covers")

    def _button(self, text, callback, suggested=False):
        button = kiteui.pill_button(text, suggested=suggested)
        button.connect("clicked", lambda *_: callback())
        return button

    @staticmethod
    def _short(path):
        home = os.path.expanduser("~")
        return "~" + path[len(home):] if path.startswith(home + os.sep) else path

    def _cover(self, nb):
        child = Gtk.FlowBoxChild()
        child.nb = nb
        kiteui.add_class(child, "kite-notes-cover")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        first = nb.page_ids[0] if nb.page_ids else None
        w_mm, h_mm = nb.size_mm(first) if first else (210, 297)
        width = COVER_W
        height = int(min(COVER_W * 1.5, max(COVER_W * 0.6, COVER_W * h_mm / w_mm)))
        area = Gtk.DrawingArea()
        area.set_size_request(width + 8, 196)
        area.connect("draw", self._draw_cover, nb, first, width, height)
        box.pack_start(area, False, False, 0)
        title = kiteui.label(nb.title, "kite-notes-cover-title", ellipsize=True)
        title.set_max_width_chars(16)
        box.pack_start(title, False, False, 0)
        pages = len(nb.page_ids)
        paper = nb.data.get("paper", {})
        kind = "PDF" if nb.data.get("pdf") else paper.get("size", "A4") if paper.get("size") != "custom" else "Custom"
        box.pack_start(kiteui.label("%d page%s · %s" % (pages, "" if pages == 1 else "s", kind), "kite-muted"),
                       False, False, 0)
        child.add(box)
        return child

    def _draw_cover(self, area, cr, nb, first, width, height):
        top = 196 - height - 2
        x = 4
        cr.save()
        cr.set_source_rgba(0, 0, 0, 0.12)
        cr.rectangle(x - 1, top - 1, width + 2, height + 3)
        cr.fill()
        if nb.locked:                   # nothing of a locked notebook is shown: its cover colour and a lock
            cr.set_source_rgb(*render.hex_rgb(nb.data.get("cover", model.COVERS[0])))
            cr.rectangle(x, top, width, height)
            cr.fill()
            theme = Gtk.IconTheme.get_default()
            info = theme.lookup_icon("kite-notes-lock-symbolic", 40, 0)
            if info is not None:
                pb, _sym = info.load_symbolic(Gdk.RGBA(1, 1, 1, 0.95), None, None, None)
                Gdk.cairo_set_source_pixbuf(cr, pb, x + (width - pb.get_width()) / 2,
                                            top + (height - pb.get_height()) / 2)
                cr.paint()
            cr.restore()
            return False
        if first:
            cr.translate(x, top)
            cr.rectangle(0, 0, width, height)
            cr.clip()
            picture = self._cover_picture(area, nb, first, width, height)
            if picture is not None:
                cr.set_source_surface(picture, 0, 0)
            else:
                cr.set_source_rgb(*render.hex_rgb((nb.data.get("paper") or {}).get("colour", "#ffffff"), (1, 1, 1)))
            cr.paint()
            cr.set_source_rgb(*render.hex_rgb(nb.data.get("cover", model.COVERS[0])))
            cr.rectangle(0, 0, 6, height)
            cr.fill()
        cr.restore()
        return False

    def _cover_picture(self, area, nb, first, width, height):
        """The first page of NB, small, or None while it is being drawn: beside
        the main loop, one after another (a page full of writing takes a tenth
        of a second, and a library shows twenty at once)."""
        factor = area.get_scale_factor()
        stamp = [factor]
        for path in (nb.page_path(first), os.path.join(nb.path, "notebook.json")):
            try:
                stamp.append(os.stat(path).st_mtime_ns)
            except OSError:
                stamp.append(0)
        kept = self.cover_pictures.get(nb.path)
        if kept is not None and kept[0] == stamp:
            return kept[1]
        self.cover_pictures[nb.path] = (stamp, None)
        self.cover_queue.append((nb, first, width, height, stamp))
        if len(self.cover_queue) == 1:
            self._next_cover()
        return None

    def _next_cover(self):
        import cairo
        nb, first, width, height, stamp = self.cover_queue[0]
        own = model.Notebook(nb.path, copy.deepcopy(nb.data))       # the thread's own: "Lock now" may come meanwhile
        own.codec, own.moved, own.damaged = nb.codec, dict(nb.moved), dict(nb.damaged)
        own.pages = {first: nb.page(first)}

        def work():
            surface = cairo.ImageSurface(cairo.FORMAT_RGB24, width * stamp[0], height * stamp[0])
            surface.set_device_scale(stamp[0], stamp[0])
            render.draw_page(cairo.Context(surface), own, first, width / own.size_mm(first)[0])
            return surface

        def done(surface):
            self.cover_queue.pop(0)
            if self.cover_pictures.get(nb.path, (None,))[0] == stamp:
                self.cover_pictures[nb.path] = (stamp, surface)
                self.covers.queue_draw()        # (the cover may have been made again meanwhile)
            if self.cover_queue:
                self._next_cover()
        kiteui.run_async(work, done, lambda _e: done(None))         # (a damaged page: its paper only)

    def _covers_press(self, flow, event):
        child = flow.get_child_at_pos(int(event.x), int(event.y))
        if child is None or not hasattr(child, "nb"):
            return False
        return self._cover_press(child, event, child.nb)

    def _covers_menu_key(self, flow):
        """The menu key or Shift+F10 on a cover."""
        child = flow.get_focus_child()
        if child is None or not hasattr(child, "nb"):
            return False
        self._cover_menu(child, None, child.nb)
        return True

    def _cover_press(self, child, event, nb):
        if event.type == Gdk.EventType.BUTTON_PRESS and event.button == 3:
            self._cover_menu(child, event, nb)
            return True
        return False

    def _cover_menu(self, widget, event, nb):
        kiteui.popup_menu(widget, event, self._cover_items(nb))

    def _cover_items(self, nb):
        return [("Open", lambda: self.open_notebook(nb), True, "document-open-symbolic"),
                ("Rename…", lambda: self.rename_notebook(nb), True, "document-edit-symbolic"),
                ("Paper and cover…", lambda: self.notebook_settings(nb), True, "kite-notes-paper-symbolic"),
                ("Export…", lambda: self.export(nb), True, "document-export-symbolic"),
                ("Print…", lambda: self.print_notebook(nb), True, "document-print-symbolic"),
                None] + self._encryption_items(nb) + [
                None,
                ("Delete…", lambda: self.delete_notebook(nb), True, "user-trash-symbolic")]

    def _encryption_items(self, nb):
        if not nb.encrypted:
            return [("Encrypt with a password…", lambda: self.encryption(nb, "encrypt"), True,
                     "kite-notes-lock-symbolic")]
        items = [("Change password…", lambda: self.encryption(nb, "change"), True, "kite-notes-lock-symbolic"),
                 ("Remove password…", lambda: self.encryption(nb, "remove"), True, None)]
        if nb.id in self.keys:
            items.append(("Lock now", lambda: self.lock_notebook(nb), True, "kite-notes-lock-symbolic"))
        return items

    def _search_changed(self):
        query = self.search.get_text().strip()
        if not query:
            self.fill_library()
            return
        folder = self.folder

        def done(found):
            if self.search.get_text().strip() != query:
                return
            self.results.clear()
            if not found:
                self.results.add_row(kiteui.Row("Nothing found", "No notebook title or typed text matches “%s”."
                                                % query, icon="system-search-symbolic"))
            for hit in found:
                subtitle = hit.get("snippet") or ""
                if hit.get("page_number"):
                    subtitle = "Page %d · %s" % (hit["page_number"], subtitle)
                self.results.add_row(kiteui.Row(hit.get("title") or "Untitled", subtitle,
                                                icon="kite-notes-notebook-symbolic",
                                                on_activate=lambda h=hit: self._open_hit(h)))
            self.results.show_all()
            self.library_stack.set_visible_child_name("results")
        keys = dict(self.keys)
        kiteui.run_async(lambda: search.search(folder, query, keys=keys), done)

    def _open_hit(self, hit):
        try:
            nb = model.open_notebook(hit["path"])
        except (OSError, ValueError):
            return
        self.open_notebook(nb, hit.get("page_id"))

    def show_library(self):
        """Back to the library; False when the open notebook stays (it could
        not be saved and is not to be given up)."""
        was_open = self.nb is not None
        if not self.close_notebook():
            return False
        if was_open:
            self.prefs["last"] = None           # back in the library: the next start opens here too
        self.side_stack.set_visible_child_name("library")
        self.main_stack.set_visible_child_name("library")
        self.centre.set_visible_child_name("library")
        self.set_title("Notes")
        self.fill_library()
        self._show_mode()
        return True

    # ================================================================ notebook
    def _pages_side(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        top = Gtk.Box(spacing=6)
        for m, v in (("start", 8), ("end", 8), ("top", 10)):
            getattr(top, "set_margin_" + m)(v)
        back = _icon_button("go-previous-symbolic", "All notebooks", self.show_library)
        top.pack_start(back, False, False, 0)
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.nb_title = kiteui.label("", "kite-notes-nb-title", ellipsize=True)
        self.nb_info = kiteui.label("", "kite-muted", ellipsize=True)
        words.pack_start(self.nb_title, False, False, 0)
        words.pack_start(self.nb_info, False, False, 0)
        top.pack_start(words, True, True, 0)
        box.pack_start(top, False, False, 0)
        self.thumb_list = kiteui.SideList()     # one stop for Tab, however many pages
        self.thumb_list.get_style_context().remove_class("kite-sidebar")
        kiteui.add_class(self.thumb_list, "kite-notes-thumbs")
        self.thumb_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.thumb_list.connect("row-activated", lambda _l, row: self._thumb_activated(row))
        self.thumb_list.connect("button-press-event", self._thumbs_press)
        self.thumb_list.connect("popup-menu", self._thumbs_menu_key)
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroll.add(self.thumb_list)
        self.thumb_scroll = scroll
        box.pack_start(scroll, True, True, 0)
        add = kiteui.pill_button("Add page", icon="list-add-symbolic")
        add.set_halign(Gtk.Align.CENTER)
        add.set_margin_top(4)
        add.set_margin_bottom(4)
        add.connect("clicked", lambda *_: self.add_page())
        box.pack_start(add, False, False, 0)
        return box

    def unlocked(self, nb):
        """True once NB can be read: not encrypted, opened this session, or
        its password typed now (asked here)."""
        if not nb.encrypted:
            return True
        if nb.codec is not None:
            return True
        if nb.id in self.keys and self._use_kept_key(nb):
            return True
        from . import crypt
        if not crypt.available():
            kiteui.message(self, "This notebook is encrypted",
                           "Opening it needs the python3-cryptography package.", error=True)
            return False
        error = None
        while True:
            password = dialogs.ask_password(self, "Open the encrypted notebook", error=error)
            if password is None:
                return False
            try:
                self.keys[nb.id] = nb.unlock(password)
                return True
            except crypt.WrongPassword:
                error = "That password doesn't open this notebook."

    def _use_kept_key(self, nb):
        """The key kept for NB this session, if it still fits (a password
        changed on another computer makes it stop fitting: then forgotten)."""
        from . import crypt
        try:
            nb.use_key(self.keys[nb.id])
            return True
        except (crypt.WrongPassword, KeyError):
            self.keys.pop(nb.id, None)
            return False

    def lock_notebook(self, nb=None):
        """Forget the key: the notebook needs its password again."""
        nb = nb or self.nb
        if nb is None:
            return
        if nb is self.nb and not self.show_library():
            return
        self.keys.pop(nb.id, None)
        nb.lock()
        render.forget_caches()          # no decoded picture or PDF of it stays in memory
        self.thumbs.clear()
        self.cover_pictures.pop(nb.path, None)
        self.clip = []
        self.fill_library()

    def _message_for(self, nb, what):
        """A commit message that names an encrypted notebook by its id only
        (its title must not reach the repository in clear)."""
        name = "encrypted notebook %s" % nb.id[:6] if nb.encrypted else nb.title
        return "Notes: %s%s" % (name, (", " + what) if what else "")

    def open_notebook(self, nb, page_id=None):
        if not self.unlocked(nb):
            return
        if not self.close_notebook():
            return
        try:
            nb.reload()
        except (OSError, ValueError):
            self.fill_library()
            return
        self.nb = nb
        nb.guard = self._files()
        self.saved_nb = copy.deepcopy(nb.data)
        self.thumbs = {}
        self.prefs["last"] = nb.id
        self._save_prefs()
        self.side_stack.set_visible_child_name("pages")
        self.main_stack.set_visible_child_name("notebook")
        self.centre.set_visible_child_name("notebook")
        self.set_title(nb.title)
        self._fill_pages()
        if page_id is None:
            page_id = (nb.data.get("last_page") if nb.data.get("last_page") in nb.page_ids else None)
        self.canvas.set_notebook(nb, page_id, (self.prefs.get("zoom") or {}).get(nb.id))
        self._show_mode()
        self._update_state()
        if self.syncer:
            self.syncer.pull()
        self.canvas.area.grab_focus()
        self._tell_damaged(nb)
        self._look_through(nb)

    @property
    def saved_items(self):
        """Page id -> its items as last read or written (the base of an in-memory merge)."""
        return self.nb.saved if self.nb is not None else {}

    def _look_through(self, nb):
        """The pages that nobody has looked at yet: is one of them left with
        the marks of a merge by hand? Only their bytes are read, aside."""
        paths = [(pid, nb.page_path(pid)) for pid in nb.page_ids if pid not in nb.pages]

        def done(found):
            if self.nb is not nb or not found:
                return
            for pid in found:
                if pid in nb.page_ids:
                    nb.page(pid)
            if any(pid in nb.damaged for pid in found):
                self._tell_damaged(nb)
        if paths:
            kiteui.run_async(lambda: [pid for pid, path in paths if model.in_conflict(path)], done)

    def _tell_damaged(self, nb):
        numbers = [str(n) for n, pid in enumerate(nb.page_ids, 1) if pid in nb.damaged]
        if not numbers:
            return
        one = len(numbers) == 1
        reasons = sorted({nb.damaged[pid] for pid in nb.page_ids if pid in nb.damaged})
        why = "" if one else "They are pages %s and %s. " % (", ".join(numbers[:-1]), numbers[-1])
        why += "; ".join(reasons) + "."
        kiteui.message(self, "Page %s can't be read" % numbers[0] if one else
                       "%d pages can't be read" % len(numbers),
                       "%s Nothing is written over %s. An older version may be in your backups, or in the history "
                       "of your repository." % (why, "it" if one else "them"), error=True)

    def close_notebook(self, push=True):
        """Save and close the open notebook; False when it stays open because
        it could not be saved."""
        if not self.nb:
            return True
        self.canvas.finish_text()
        if not self.save_now(tell=False):
            if not kiteui.confirm(self, "“%s” couldn't be saved" % self.nb.title,
                                  "%s\n\nIf you close it now, what you wrote since it was last saved is lost."
                                  % self.save_error, ok="Close without saving", cancel="Keep it open",
                                  destructive=True):
                return False
            self.dirty.clear()
            self.dirty_nb = False
        self.prefs.setdefault("zoom", {})[self.nb.id] = round(self.canvas.zoom, 3)
        self._save_prefs()
        if self.syncer and push:
            self.syncer.push_now()
        self.nb = None
        self.canvas.set_notebook(None)
        self._clear_thumbs()
        return True

    def _notebook_info(self):
        nb = self.nb
        paper = nb.data.get("paper", {})
        if nb.data.get("pdf"):
            kind = "PDF"
        elif paper.get("size") == "custom":
            w, h = model.paper_size_mm(paper)
            kind = "%d × %d mm" % (round(w), round(h))
        else:
            kind = paper.get("size", "A4")
        pages = len(nb.page_ids)
        return "%s · %s · %d page%s" % (kind, paper.get("pattern", "lined").capitalize(), pages,
                                        "" if pages == 1 else "s")

    def _clear_thumbs(self):
        for row in self.thumb_list.get_children():
            self.thumb_list.remove(row)

    def _fill_pages(self):
        self._clear_thumbs()
        nb = self.nb
        self.nb_title.set_text(nb.title)
        self.nb_info.set_text(self._notebook_info())
        for number, pid in enumerate(nb.page_ids, 1):
            row = Gtk.ListBoxRow()
            row.page_id = pid
            kiteui.add_class(row, "kite-notes-thumb")
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            w_mm, h_mm = nb.size_mm(pid)
            height = int(THUMB_W * h_mm / w_mm)
            area = Gtk.DrawingArea()
            area.set_size_request(THUMB_W + 4, min(height, THUMB_W * 2) + 4)
            area.set_halign(Gtk.Align.CENTER)
            area.connect("draw", self._draw_thumb, pid)
            row.area = area
            box.pack_start(area, False, False, 0)
            box.pack_start(kiteui.label(str(number), "kite-muted", xalign=0.5), False, False, 0)
            row.add(box)
            self.thumb_list.add(row)
        self.thumb_list.show_all()
        self._mark_current(self.canvas.current)

    def _draw_thumb(self, area, cr, pid):
        nb = self.nb
        if nb is None or pid not in nb.page_ids:
            return False
        w_mm, _h = nb.size_mm(pid)
        k = THUMB_W / w_mm
        version = self.canvas.versions.get(pid, 0)
        cached = self.thumbs.get(pid)
        factor = area.get_scale_factor()
        if not cached or cached[0] != version:
            w, h = area.get_allocated_width() - 4, area.get_allocated_height() - 4
            import cairo
            surface = cr.get_target().create_similar_image(cairo.FORMAT_RGB24, int(w * factor), int(h * factor))
            surface.set_device_scale(factor, factor)
            scr = cairo.Context(surface)
            big = self.canvas.cached_page(pid)
            if big is not None:
                # the page as the canvas shows it, made small: one paint, however
                # much is written on it (drawing it again grew with every stroke)
                picture, big_scale = big
                scr.scale(k / big_scale, k / big_scale)
                scr.set_source_surface(picture, 0, 0)
                scr.get_source().set_filter(cairo.FILTER_GOOD)
                scr.paint()
            else:
                try:
                    render.draw_page(scr, nb, pid, k)
                except Exception:           # noqa: BLE001
                    scr.set_source_rgb(1, 1, 1)
                    scr.paint()
            cached = (version, surface)
            self.thumbs[pid] = cached
        cr.set_source_rgba(0, 0, 0, 0.12)
        cr.rectangle(1, 1, area.get_allocated_width() - 2, area.get_allocated_height() - 1)
        cr.fill()
        cr.set_source_surface(cached[1], 2, 2)
        cr.paint()
        return False

    def _thumb_activated(self, row):
        self.canvas.show_page(row.page_id)
        if getattr(self.layout, "narrow", False):
            self.layout.close()

    def _thumbs_press(self, listbox, event):
        if event.type != Gdk.EventType.BUTTON_PRESS or event.button != 3:
            return False
        row = listbox.get_row_at_y(int(event.y))
        if row is None or not hasattr(row, "page_id"):
            return False
        self._page_menu(event, row.page_id)
        return True

    def _thumbs_menu_key(self, listbox):
        """The menu key or Shift+F10 on a page's picture."""
        row = listbox.get_focus_child()
        if row is None:
            return False
        self._page_menu(None, row.page_id, row)
        return True

    def _page_menu(self, event, pid, widget=None):
        items = self._page_items(pid)
        if items:
            kiteui.popup_menu(widget or self, event, items)

    def _page_items(self, pid):
        nb = self.nb
        if not nb or pid not in nb.page_ids:
            return []
        index = nb.page_ids.index(pid)
        last = len(nb.page_ids) - 1
        own = nb.page(pid).get("pattern")
        whole = pid not in nb.damaged
        patterns = [("Paper: as the notebook%s" % (" ✓" if not own else ""),
                     lambda: self.set_page_pattern(pid, None), whole, None)]
        for name in model.PATTERNS:
            patterns.append(("Paper: %s%s" % (name.capitalize(), " ✓" if own == name else ""),
                             lambda n=name: self.set_page_pattern(pid, n),
                             whole and not nb.page(pid).get("background"),
                             None))
        return [
            ("Add a page after this", lambda: self.add_page(after=pid), True, "list-add-symbolic"),
            ("Duplicate", lambda: self.duplicate_page(pid), whole, "edit-copy-symbolic"),
            ("Move up", lambda: self.move_page(pid, index - 1), index > 0, "go-up-symbolic"),
            ("Move down", lambda: self.move_page(pid, index + 1), index < last, "go-down-symbolic"),
            None] + patterns + [None,
            ("Export this page…", lambda: self.export(nb, [pid]), True, "document-export-symbolic"),
            ("Print this page…", lambda: self.print_notebook(nb, [pid]), True, "document-print-symbolic"),
            ("Delete page…", lambda: self.delete_page(pid), last > 0, "user-trash-symbolic"),
        ]

    def _canvas_menu(self, event, pid):
        if not self.nb:
            return
        has_sel = bool(self.canvas.selection)
        items = []
        if has_sel:
            items += [("Cut", self.cut, True, "edit-cut-symbolic", "Ctrl+X"),
                      ("Copy", self.copy, True, "edit-copy-symbolic", "Ctrl+C"),
                      ("Delete", self.delete_selection, True, "edit-delete-symbolic", "Del"), None]
        items += [("Paste", self.paste, True, "edit-paste-symbolic", "Ctrl+V"),
                  ("Select all on this page", self.canvas.select_all, True, "edit-select-all-symbolic", "Ctrl+A")]
        if pid:                         # the page's own entries, in the same menu (one menu per click)
            items += [None] + self._page_items(pid)
        kiteui.popup_menu(self, event, items)

    def _mark_current(self, pid):
        for row in self.thumb_list.get_children():
            if getattr(row, "page_id", None) == pid:
                if self.thumb_list.get_selected_row() is not row:
                    self.thumb_list.select_row(row)
                    GLib.idle_add(self._scroll_thumb_into_view, row)
                break

    def _scroll_thumb_into_view(self, row):
        alloc = row.get_allocation()
        adj = self.thumb_scroll.get_vadjustment()
        if alloc.y < adj.get_value() or alloc.y + alloc.height > adj.get_value() + adj.get_page_size():
            adj.set_value(max(0, alloc.y - 20))
        return False

    def _page_in_view(self, pid):
        if self.nb and pid:
            self.nb.data["last_page"] = pid
            self._mark_current(pid)

    # ---- page changes ----
    def _page_edited(self, pid):
        self.dirty.add(pid)
        if self.writing is not None:
            self.writing["again"].add(pid)
        self._schedule_save()
        # the page's picture in the side column follows at the save (1.5 s after
        # the last change), not after every stroke: drawing it is the whole page
        self.thumb_stale.add(pid)

    def _refresh_thumbs(self):
        stale, self.thumb_stale = self.thumb_stale, set()
        for row in self.thumb_list.get_children():
            if getattr(row, "page_id", None) in stale:
                row.area.queue_draw()

    def _pages_changed(self, current=None):
        self.dirty_nb = False           # Notebook methods write notebook.json themselves
        self._fill_pages()
        self.canvas.pages_changed()
        if current:
            self.canvas.show_page(current)
        self._committed([self.nb.path])

    def add_page(self, after=None):
        if not self.nb:
            return
        self.save_now()
        after = after or self.canvas.current or (self.nb.page_ids[-1] if self.nb.page_ids else None)
        pattern = self.nb.page(after).get("pattern") if after else None
        done, pid = self._try("Couldn't add a page", lambda: self.nb.add_page(after=after, pattern=pattern))
        if not done:
            return
        self.saved_items[pid] = []
        self._pages_changed(pid)

    def duplicate_page(self, pid):
        self.save_now()
        done, new = self._try("Couldn't duplicate the page", lambda: self.nb.duplicate_page(pid))
        if not done:
            return
        self.saved_items[new] = list(self.nb.page(new)["items"])
        self._pages_changed(new)

    def move_page(self, pid, index):
        self._try("Couldn't save the new order", lambda: self.nb.move_page(pid, index))
        self._pages_changed(pid)

    def delete_page(self, pid):
        number = self.nb.page_ids.index(pid) + 1
        if not kiteui.confirm(self, "Delete page %d?" % number, "Everything on it goes too. "
                              "This can't be undone.", ok="Delete", destructive=True):
            return
        self.dirty.discard(pid)
        self._try("Couldn't save the notebook without that page", lambda: self.nb.delete_page(pid))
        self.canvas.forget_history(pid)
        self.thumbs.pop(pid, None)
        self._pages_changed()

    def set_page_pattern(self, pid, pattern):
        def save():
            page = self.nb.page(pid)    # (now, and not before: a pull may have changed it)
            if pattern:
                page["pattern"] = pattern
            else:
                page.pop("pattern", None)
            self.nb.save_page(pid)
        self._try("Couldn't save the page's paper", save)
        if self.nb is None:
            return
        page = self.nb.page(pid)
        self.saved_items[pid] = list(page["items"])
        self.canvas.page_changed(pid)
        self.thumbs.pop(pid, None)
        self._pages_changed(pid)

    # ---- saving ----
    def _schedule_save(self):
        now = GLib.get_monotonic_time() // 1000
        if self.save_source:
            GLib.source_remove(self.save_source)
        else:
            self.unsaved_since = now
        self.save_source = GLib.timeout_add(max(1, min(SAVE_MS, self.unsaved_since + SAVE_LATEST_MS - now)), self._save_due)

    def _save_due(self):
        self.save_source = 0
        self._write_aside()
        return False

    def _write_aside(self):
        """Save without a stop: the words are made here, and another thread
        writes them and waits for the disk. Who needs them there asks
        _written() (save_now, everything that changes the notebook's files)."""
        self._written()
        if self.asking:                 # the key is about to be another: after the answer
            return
        self._news_first()
        nb = self.nb
        self._refresh_thumbs()
        if not nb:
            return
        if not (self.dirty or self.dirty_nb):
            self._all_saved()
            return
        files, items = [], {}
        try:
            for pid in [pid for pid in self.dirty if pid in nb.page_ids]:
                self._merge_disk_first(pid)
                files.append((nb.page_path(pid), nb.page_text(pid), model.mark(nb.page_path(pid))))
                items[pid] = list(nb.page(pid)["items"])
            nb.data["modified"] = model.now_ms()
            files.append((nb.own_path, model.dumps_notebook(nb.data), nb.own_mark))
        except (OSError, ValueError) as e:
            self._save_failed(e)
            return
        job = {"nb": nb, "items": items, "data": copy.deepcopy(nb.data), "again": set(), "error": None, "marks": {}}

        def work():
            try:
                for path, text, seen in files:
                    model.write_text(path, text, seen, nb.guard)
                    job["marks"][path] = model.mark(path)
            except Exception as e:      # noqa: BLE001  (whatever it is: without a word here it would count as saved)
                job["error"] = e
            GLib.idle_add(lambda: bool(self._written(job)))
        job["thread"] = threading.Thread(target=work)       # (no daemon: Notes ends when it is written)
        self.dirty_nb = False
        self.writing = job
        job["thread"].start()

    def _written(self, job=None, tell=True):
        """Wait for what _write_aside() began (JOB: only for that one) and note
        that it is on the disk."""
        mine = self.writing
        if mine is None or (job is not None and job is not mine):
            return
        mine["thread"].join()
        self.writing, nb = None, mine["nb"]
        for pid, items in mine["items"].items():
            seen = mine["marks"].get(nb.page_path(pid))
            if seen is not None and pid in nb.pages:
                nb.saved[pid], nb.marks[pid] = items, seen
        nb.own_mark = mine["marks"].get(nb.own_path, nb.own_mark)
        if self.nb is not nb:
            return
        if isinstance(mine["error"], model.Changed):    # a pull came in between: merged with it, and written again
            self.dirty_nb = True
            self._schedule_save()
            return
        if mine["error"] is not None:
            self.dirty_nb = True
            self._save_failed(mine["error"], tell)
            return
        self.dirty -= set(mine["items"]) - mine["again"]
        self.saved_nb = mine["data"]
        self.uncommitted = self.uncommitted or bool(mine["items"])
        self._all_saved()

    def _all_saved(self):
        """What was written is on the disk. The commit waits until nobody writes on."""
        if self.uncommitted and not self.save_source:
            self.uncommitted = False
            self._committed([self.nb.path])

    def save_now(self, tell=True, tries=3):
        """Write what is waiting; False when that failed (self.save_error
        says why, and with TELL a message does)."""
        if self.save_source:
            GLib.source_remove(self.save_source)
            self.save_source = 0
        self._written(tell=False)       # (what failed there is written again here)
        if self.save_source:            # (a pull came in between)
            GLib.source_remove(self.save_source)
            self.save_source = 0
        self._news_first()
        nb = self.nb
        self._refresh_thumbs()
        if not nb:
            return True
        if not (self.dirty or self.dirty_nb):
            self._all_saved()
            return True
        written = self.uncommitted
        self.uncommitted = False
        for pid in list(self.dirty):
            if pid in nb.page_ids:
                try:
                    self._merge_disk_first(pid)
                    nb.save_page(pid, model.mark(nb.page_path(pid)))
                    written = True
                except model.Changed as e:
                    return self.save_now(tell, tries - 1) if tries else self._save_failed(e, tell)
                except (OSError, ValueError) as e:
                    return self._save_failed(e, tell)
        self.dirty.clear()
        try:
            nb.save_notebook(nb.own_mark)
            self.saved_nb = copy.deepcopy(nb.data)
        except (OSError, ValueError) as e:
            self.dirty_nb = True
            self.uncommitted = written
            return self.save_now(tell, tries - 1) if tries and isinstance(e, model.Changed) else self._save_failed(e, tell)
        self.dirty_nb = False
        if written:
            self._committed([nb.path])
        return True

    def _news_first(self):
        """Before notebook.json or whole pages are written: a pull may have changed
        them, and its news is still on its way. Written over, the other computer's
        new pages and strokes would be gone, or the password it has put on, without
        which nobody opens what it has encrypted. False when the notebook was closed for it."""
        nb = self.nb
        if nb is None:
            return True
        seen = model.mark(nb.own_path)
        news = [nb.own_path] if seen is not None and seen != nb.own_mark else []
        for pid in nb.pages:
            there = model.mark(nb.page_path(pid))
            if there is not None and there != nb.marks.get(pid):
                news.append(nb.page_path(pid))
        if news:
            self._files_changed(news)
            if seen is not None:
                nb.own_mark = seen      # also one that cannot be read: what is here is whole, and written
        return self.nb is nb

    def _merge_disk_first(self, pid):
        """Before a page is written: if the file changed since this window
        last wrote or read it (a pull merged the other computer's strokes in
        and its news has not reached the window yet), merge it with what is
        in memory instead of writing over it."""
        nb = self.nb
        base = self.saved_items.get(pid)
        seen = model.mark(nb.page_path(pid))
        if base is None or seen is None or seen == nb.marks.get(pid):
            return
        try:
            disk = nb.read_page(pid)
        except model.DamagedPage:
            print("kite-notes: %s was damaged; it is kept as %s" % (nb.page_path(pid), nb.set_aside(pid)))
            return                      # the page is whole here: it is written anew
        if [i.get("id") for i in disk["items"]] == [i.get("id") for i in base] and disk["items"] == base:
            nb.marks[pid] = seen
            return
        merged = model.merge_page({"id": pid, "items": base}, nb.page(pid), disk)
        nb.pages[pid], nb.marks[pid] = merged, seen
        self.saved_items[pid] = list(disk["items"])
        self.canvas.page_changed(pid)
        self.canvas.forget_history(pid)

    def _save_failed(self, error, tell=True):
        self.save_error = getattr(error, "strerror", None) or str(error)
        if tell:
            kiteui.message(self, "Couldn't save this notebook", self.save_error, error=True)
        return False

    def _committed(self, paths):
        if self.syncer and self.nb:
            self.syncer.saved(paths, self._message_for(self.nb, None))

    # ================================================================ tools
    @staticmethod
    def _icon_group(items, on_change, active):
        """A pill group of icons only, the names as tooltips."""
        group = kiteui.pill_group([(k, "", i) for k, _n, i in items], on_change=on_change, active=active)
        for button in group.get_children():
            inner = button.get_child()
            if isinstance(inner, Gtk.Box):
                inner.get_children()[1].destroy()          # the empty label
                inner.set_halign(Gtk.Align.CENTER)         # also down the narrow window's strip
            button.set_tooltip_text(next(n for k, n, _i in items if k == button.kite_item))
        return group

    def _tool_chosen(self, tool):
        self.canvas.finish_text()
        if tool != "lasso":
            self.canvas.clear_selection()
        self.prefs["tool"] = tool
        self._save_prefs()
        for group in (self.tools, self.tools_icons, self.rail):
            if group.get_active_id() != tool:
                group.set_active_id(tool)
        self._build_toolbar()

    def _build_toolbar(self):
        focused = self.toolbar.get_focus_child()        # the keyboard stays where it was: Space on a colour
        place = self.toolbar.get_children().index(focused) if focused is not None else None
        self._fill_toolbar()
        children = self.toolbar.get_children()
        if place is not None and place < len(children):
            children[place].child_focus(Gtk.DirectionType.TAB_FORWARD)

    def _fill_toolbar(self):
        for child in self.toolbar.get_children():
            self.toolbar.remove(child)
        tool = self.prefs["tool"]
        conf = self.prefs.get(tool) if tool in ("pen", "highlighter", "eraser", "text", "shape") else None
        if tool in ("pen", "shape"):    # which pen, or which shape, first
            if tool == "pen":
                kinds, key, chosen = prefs_mod.PEN_STYLES, "style", conf.get("style", "ballpoint")
            else:
                kinds, key, chosen = prefs_mod.SHAPE_KINDS, "kind", conf.get("kind", "rectangle")
            for kind, name, icon in kinds:
                button = Gtk.ToggleButton()
                button.add(kiteui.icon_image(icon))
                kiteui.add_class(button, "kite-round", "flat", "kite-notes-kind")
                button.set_tooltip_text(name)
                button.set_active(kind == chosen)
                button.connect("clicked", lambda _b, k=kind, t=tool, f=key: self._choose_kind(t, f, k))
                self.toolbar.pack_start(button, False, False, 0)
            self.toolbar.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 2)
        if tool in ("pen", "highlighter", "shape"):
            colours = prefs_mod.HIGHLIGHTER_COLOURS if tool == "highlighter" else prefs_mod.PEN_COLOURS
            for colour in colours:
                self.toolbar.pack_start(dialogs.colour_dot(colour, colour == conf["colour"],
                                                           lambda c=colour: self._set_conf(tool, colour=c)),
                                        False, False, 0)
            self.toolbar.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 2)
            self.toolbar.pack_start(self._width_slider(tool, "width"), False, False, 0)
        elif tool == "eraser":
            modes = kiteui.pill_group([("stroke", "Whole strokes"), ("partial", "Part of a stroke")],
                                      on_change=lambda m: self._set_conf("eraser", mode=m), active=conf["mode"])
            self.toolbar.pack_start(modes, False, False, 0)
            self.toolbar.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 2)
            self.toolbar.pack_start(self._width_slider("eraser", "size"), False, False, 0)
        elif tool == "text":
            for colour in prefs_mod.TEXT_COLOURS:
                self.toolbar.pack_start(dialogs.colour_dot(colour, colour == conf["colour"],
                                                           lambda c=colour: self._set_text(colour=c)),
                                        False, False, 0)
            self.toolbar.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 2)
            sizes = kiteui.pill_group([(str(v), n) for n, v in TEXT_SIZE_NAMES],
                                      on_change=lambda v: self._set_text(size=int(v)), active=str(conf["size"]))
            self.toolbar.pack_start(sizes, False, False, 0)
            bold = Gtk.ToggleButton()
            bold.add(kiteui.icon_image("format-text-bold-symbolic"))
            kiteui.add_class(bold, "kite-round", "flat")
            bold.set_tooltip_text("Bold")
            bold.set_active(bool(conf["bold"]))
            bold.connect("toggled", lambda b: self._set_text(bold=b.get_active()))
            self.toolbar.pack_start(bold, False, False, 0)
        elif tool == "lasso":
            self.toolbar.pack_start(kiteui.label("Draw round what you want to move, resize or recolour",
                                                 "kite-muted"), False, False, 6)
        self.toolbar.show_all()

    def _width_slider(self, tool, key):
        """A slider for the width (the eraser's size), with a dot beside it
        showing how wide that is on the page at the current zoom, in the
        tool's colour. The setting changes at once; it is written to disk
        when the slider has been still for a moment."""
        conf = self.prefs[tool]
        lo, hi = prefs_mod.width_range(tool, conf)
        box = Gtk.Box(spacing=4)
        # logarithmic: the fine end (a hairline to half a millimetre) gets as much
        # of the slider as the broad end
        import math as _math
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, _math.log(lo), _math.log(hi), 0.01)
        scale.set_draw_value(False)
        scale.get_accessible().set_name("Size" if tool == "eraser" else "Width")
        scale.set_size_request(130, -1)
        scale.set_value(_math.log(max(lo, conf.get(key, lo))))
        kiteui.add_class(scale, "kite-notes-width")
        dot = Gtk.DrawingArea()
        dot.set_size_request(30, 30)
        name = "Size" if tool == "eraser" else "Width"

        def tip():
            mm = conf.get(key, lo) / model.UNIT * (2 if tool == "eraser" else 1)
            scale.set_tooltip_text("%s: %s mm" % (name, ("%.2f" % mm).rstrip("0").rstrip(".")))

        def draw(widget, cr):
            w = widget.get_allocated_width()
            h = widget.get_allocated_height()
            px = conf.get(key, lo) / model.UNIT * self.canvas.scale * (2 if tool == "eraser" else 1)
            r = max(1.5, min(13.0, px / 2))
            if tool == "eraser":
                fg = widget.get_style_context().get_color(widget.get_state_flags())
                cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.8)
                cr.set_line_width(1.2)
                cr.arc(w / 2, h / 2, r, 0, 2 * 3.14159)
                cr.stroke()
            else:
                rgb = render.hex_rgb(conf.get("colour", "#1b1b1f"))
                cr.set_source_rgba(rgb[0], rgb[1], rgb[2], render.HIGHLIGHTER_ALPHA if tool == "highlighter" else 1)
                cr.arc(w / 2, h / 2, r, 0, 2 * 3.14159)
                cr.fill()
            return False
        dot.connect("draw", draw)

        def changed(widget):
            conf[key] = int(round(_math.exp(widget.get_value())))
            tip()
            dot.queue_draw()
            self._save_prefs_soon()
        scale.connect("value-changed", changed)
        tip()
        box.pack_start(scale, False, False, 0)
        box.pack_start(dot, False, False, 0)
        return box

    def _save_prefs_soon(self):
        if getattr(self, "_prefs_source", 0):
            GLib.source_remove(self._prefs_source)
        self._prefs_source = GLib.timeout_add(600, self._prefs_due)

    def _prefs_due(self):
        self._prefs_source = 0
        self._save_prefs()
        return False

    def _choose_kind(self, tool, key, kind):
        """A pen (ballpoint, fountain pen, pencil, marker) or a shape. A pen
        keeps its place along the width slider of the new pen."""
        conf = self.prefs[tool]
        if tool == "pen":
            lo, hi = prefs_mod.width_range("pen", conf)
            place = (conf.get("width", lo) - lo) / max(1, hi - lo)
            nlo, nhi = prefs_mod.WIDTH_RANGES[kind]
            conf["width"] = int(round(nlo + min(1.0, max(0.0, place)) * (nhi - nlo)))
        conf[key] = kind
        self._save_prefs()
        self._build_toolbar()

    def _set_conf(self, tool, **changes):
        self.prefs[tool].update(changes)
        self._save_prefs()
        self._build_toolbar()

    def _set_text(self, **changes):
        self.prefs["text"].update(changes)
        self._save_prefs()
        self.canvas.set_text_style(**changes)
        if "colour" in changes and self.canvas.selection:
            self.canvas.change_selection(lambda items: edit.recolour(items, changes["colour"]))
        self._build_toolbar()

    def _mode_chosen(self, mode):
        if mode != self.prefs["mode"]:
            self._toggle_mode()

    def _pen_toggled(self, button):
        if getattr(self, "_syncing_mode", False):
            return
        self._mode_chosen("pen" if button.get_active() else "touch")

    def _toggle_mode(self):
        self.prefs["mode"] = "pen" if self.prefs["mode"] == "touch" else "touch"
        self._save_prefs()
        self._hide_pen_note()
        self._show_mode()

    # -- automatic Pen only: the first pen stroke --
    def _pen_note(self):
        self.pen_revealer = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.CROSSFADE,
                                         transition_duration=150)
        self.pen_revealer.set_halign(Gtk.Align.CENTER)
        self.pen_revealer.set_valign(Gtk.Align.END)
        self.pen_revealer.set_margin_bottom(24)
        box = Gtk.Box(spacing=12)
        kiteui.add_class(box, "kite-notes-toolbar", "kite-notes-pen-note")
        box.pack_start(kiteui.icon_image("kite-notes-pen-symbolic", 16), False, False, 0)
        words = kiteui.label("Pen found: a finger now moves the page", wrap=True)
        words.set_max_width_chars(28)           # two lines on a narrow window
        box.pack_start(words, False, False, 0)
        undo = kiteui.pill_button("Undo", flat=True, compact=True)
        undo.connect("clicked", lambda *_: self._toggle_mode())
        box.pack_start(undo, False, False, 0)
        self.pen_revealer.add(box)
        self.pen_revealer.show_all()
        self.pen_revealer.set_reveal_child(False)
        # hidden, it must not be there at all: a crossfading revealer keeps its
        # size, and over the page it swallowed the pen's presses at the foot
        # of the page (owner, 2026-12-19: "I cannot start stroke from there")
        self.pen_revealer.hide()
        self.pen_revealer.set_no_show_all(True)
        self.pen_revealer.connect("notify::child-revealed", self._pen_note_settled)
        self.pen_note_source = 0
        return self.pen_revealer

    def _pen_note_settled(self, revealer, _param):
        if not revealer.get_reveal_child() and not revealer.get_child_revealed():
            revealer.hide()

    def _pen_found(self):
        """The pen wrote while Touch was chosen: Pen only, at once. The note says
        so the first time in a session only (after that the switch shows it)."""
        self.prefs["mode"] = "pen"
        self._save_prefs()
        self._show_mode()
        if getattr(self, "_pen_note_shown", False):
            return
        self._pen_note_shown = True
        self.pen_revealer.show()
        self.pen_revealer.set_reveal_child(True)
        if self.pen_note_source:
            GLib.source_remove(self.pen_note_source)
        self.pen_note_source = GLib.timeout_add_seconds(8, self._hide_pen_note)   # once, then nothing runs

    def _hide_pen_note(self):
        if getattr(self, "pen_note_source", 0):
            GLib.source_remove(self.pen_note_source)
        self.pen_note_source = 0
        if getattr(self, "pen_revealer", None):
            self.pen_revealer.set_reveal_child(False)
        return False

    def _show_mode(self):
        in_nb = self.nb is not None
        pen = self.prefs["mode"] == "pen"
        self._syncing_mode = True
        if self.mode_icons.get_active() != pen:
            self.mode_icons.set_active(pen)
        self._syncing_mode = False
        self._devices_changed()
        self.mode_button.set_visible(in_nb)
        self.new_button.set_visible(not in_nb)
        self._header_width = None
        self._apply_header(self.get_allocated_width())

    # -- which computer is this: touch screen, pen --
    def _watch_devices(self):
        """Follow the touch screens and pens of this computer (plugged in, out):
        GdkSeat's signals, no polling."""
        seat = Gdk.Display.get_default().get_default_seat() if Gdk.Display.get_default() else None
        if seat is not None:
            seat.connect("device-added", lambda *_: self._devices_changed())
            seat.connect("device-removed", lambda *_: self._devices_changed())
        self._devices_changed()

    @staticmethod
    def input_kinds():
        """(has a touch screen, has a pen). KITE_NOTES_INPUTS ("touch,pen",
        "", ...) stands in for the hardware in tests."""
        forced = os.environ.get("KITE_NOTES_INPUTS")
        if forced is not None:
            kinds = {k.strip() for k in forced.split(",")}
            return "touch" in kinds, "pen" in kinds
        display = Gdk.Display.get_default()
        seat = display.get_default_seat() if display else None
        if seat is None:
            return False, False
        touch = bool(seat.get_capabilities() & Gdk.SeatCapabilities.TOUCH)
        pen = False
        for device in seat.get_slaves(Gdk.SeatCapabilities.ALL_POINTING):
            if device.get_source() in (Gdk.InputSource.PEN, Gdk.InputSource.ERASER, Gdk.InputSource.TOUCHSCREEN):
                if device.get_source() == Gdk.InputSource.TOUCHSCREEN:
                    touch = True
                else:
                    pen = True
        if not pen:
            pen = bool(seat.get_slaves(Gdk.SeatCapabilities.TABLET_STYLUS))
        return touch, pen

    def _devices_changed(self):
        if not hasattr(self, "mode_full"):
            return
        touch, pen = self.input_kinds()
        self.canvas.pen_available = pen
        both = touch and pen
        if both:
            tip = ("Pen only: only the pen writes and a finger moves the page. Off: a finger writes too, "
                   "two fingers move the page. The pen turns it on when it writes.")
        elif not pen and not touch:
            tip = "This computer has no touch screen or pen: the mouse writes."
        elif not pen:
            tip = "This computer has no pen: a finger writes."
        else:
            tip = "This computer has no touch screen: the pen writes."
        self._syncing_mode = True
        self.mode_icons.set_sensitive(both)
        self.mode_icons.set_tooltip_text(tip)
        # greyed out it shows what is in force (a finger writes), not the saved choice
        self.mode_icons.set_active(both and self.prefs["mode"] == "pen")
        self._syncing_mode = False

    def _narrow(self, narrow):
        """On a narrow window "New notebook" is its "+" only."""
        self.new_button.get_child().get_children()[-1].set_visible(not narrow)
        self.new_button.set_tooltip_text("New notebook" if narrow else None)

    def _fit_header(self):
        """Insert picture (it stays in More) and Redo leave the title bar on a
        narrow window; the tools and the Touch/Pen button fit themselves
        (Squeezers). Changed on the next idle, never inside a size allocation."""
        width = self.get_allocated_width()
        if width == getattr(self, "_header_width", None):
            return
        self._header_width = width
        GLib.idle_add(self._apply_header, width)

    def _apply_header(self, width):
        in_nb = self.nb is not None
        self.redo_button.set_visible(in_nb and width >= 480)
        # the strip down the page while the title bar has no room for the tools
        GLib.idle_add(self._rail_check)
        self.undo_button.set_visible(in_nb)
        self.image_button.set_visible(in_nb and width >= 700)
        return False

    def _rail_check(self):
        squeezed = self.tools_squeezer.shown_child is self.tools_none
        self.rail.set_visible(self.nb is not None and squeezed)
        return False

    def _update_state(self):
        self.undo_button.set_sensitive(self.canvas.can_undo())
        self.redo_button.set_sensitive(self.canvas.can_redo())

    # ================================================================ selection
    def _selection_bar(self):
        bar = Gtk.Box(spacing=2)
        kiteui.add_class(bar, "kite-notes-selbar")
        self.recolour_button = Gtk.MenuButton()
        self.recolour_button.add(kiteui.icon_image("kite-notes-colour-symbolic"))
        self.recolour_button.set_tooltip_text("Colour")
        kiteui.add_class(self.recolour_button, "kite-round", "flat")
        pop = Gtk.Popover()
        dots = Gtk.Box(spacing=6)
        for m in ("start", "end", "top", "bottom"):
            getattr(dots, "set_margin_" + m)(8)
        for colour in prefs_mod.PEN_COLOURS + prefs_mod.HIGHLIGHTER_COLOURS[:3]:
            dots.pack_start(dialogs.colour_dot(colour, False, lambda c=colour: self._recolour(c, pop)),
                            False, False, 0)
        dots.show_all()
        pop.add(dots)
        self.recolour_button.set_popover(pop)
        bar.pack_start(self.recolour_button, False, False, 0)
        for icon, tip, callback in (("edit-copy-symbolic", "Duplicate", self.duplicate_selection),
                                    ("edit-cut-symbolic", "Cut", self.cut),
                                    ("edit-delete-symbolic", "Delete", self.delete_selection)):
            bar.pack_start(_icon_button(icon, tip, callback), False, False, 0)
        return bar

    def _recolour(self, colour, pop):
        pop.popdown()
        self.canvas.change_selection(lambda items: edit.recolour(items, colour))

    def duplicate_selection(self):
        """Copies a little down and to the right of the originals, on top of
        everything; the copies become the selection (one undo step)."""
        if not self.canvas.selection:
            return
        pid = self.canvas.selection["page"]
        copies = edit.duplicate(self.canvas.selected_items(), 500, 500)
        self.canvas.clear_selection()
        self.canvas.add_items(pid, copies)

    def delete_selection(self):
        self.canvas.change_selection(lambda items: None)

    def copy(self):
        self.clip = [copy.deepcopy(i) for i in self.canvas.selected_items()]
        words = "\n".join(i.get("text", "") for i in self.clip if i.get("type") == "text")
        if words:
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(words, -1)

    def cut(self):
        self.copy()
        self.delete_selection()

    def paste(self):
        if not self.nb or not self.canvas.current:
            return
        pid = self.canvas.current
        if self.clip:
            self.canvas.clear_selection()
            self.canvas.add_items(pid, edit.duplicate(self.clip, 500, 500))
            self.clip = [copy.deepcopy(i) for i in self.canvas.selected_items()]
            return
        clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        image = clipboard.wait_for_image()
        if image is not None:
            ok, data = image.save_to_bufferv("png", [], [])
            if ok:
                self._place_picture(data, "png", image.get_width(), image.get_height())
                return
        words = clipboard.wait_for_text()
        if words:
            ux, uy = self._visible_point(pid)
            conf = self.prefs["text"]
            item = {"id": model.new_id(), "type": "text", "x": int(ux), "y": int(uy), "w": 12000,
                    "text": words, "size": int(conf["size"]), "bold": bool(conf["bold"]),
                    "colour": conf["colour"], "t": model.now_ms()}
            self.canvas.add_items(pid, [item])

    def _visible_point(self, pid):
        """A point on page PID near the top of what is in view (model units)."""
        vw, vh = self.canvas._view_size()
        x, y, w, h = self.canvas.page_rect(pid)
        k = model.UNIT / self.canvas.scale
        top = max(y, 0) + min(vh, h) * 0.2
        return ((min(max(vw * 0.3, x + 20), x + w * 0.5) - x) * k, (top - y) * k)

    # ================================================================ pictures and PDFs
    def insert_picture(self):
        if not self.nb:
            return
        chooser = Gtk.FileChooserNative.new("Insert a picture", self, Gtk.FileChooserAction.OPEN, "Insert", "Cancel")
        pictures = Gtk.FileFilter()
        pictures.set_name("Pictures")
        for mime in ("image/png", "image/jpeg", "image/webp", "image/gif", "image/bmp"):
            pictures.add_mime_type(mime)
        chooser.add_filter(pictures)
        if chooser.run() != Gtk.ResponseType.ACCEPT:
            chooser.destroy()
            return
        path = chooser.get_filename()
        chooser.destroy()
        try:
            from gi.repository import GdkPixbuf
            fmt, width, height = GdkPixbuf.Pixbuf.get_file_info(path)
            with open(path, "rb") as f:
                data = f.read()
        except (OSError, TypeError, GLib.Error):
            kiteui.message(self, "Couldn't open that picture", path, error=True)
            return
        if fmt is None or not width or not height:
            kiteui.message(self, "Couldn't open that picture", "Notes can insert PNG, JPEG, WebP, GIF and BMP "
                           "pictures.", error=True)
            return
        ext = os.path.splitext(path)[1].lstrip(".") or (fmt.get_extensions()[0] if fmt else "png")
        self._place_picture(data, ext, width, height)

    def _place_picture(self, data, ext, width, height):
        pid = self.canvas.current
        if not pid or not width or not height:
            return
        done, asset = self._try("Couldn't save the picture", lambda: self.nb.add_asset(data, ext))
        if not done:
            return
        w_mm, h_mm = self.nb.size_mm(pid)
        fit = min(w_mm * 0.6 * model.UNIT / width, h_mm * 0.5 * model.UNIT / height)
        w, h = int(width * fit), int(height * fit)
        ux, uy = self._visible_point(pid)
        x = int(min(max(10 * model.UNIT, ux), w_mm * model.UNIT - w - 10 * model.UNIT))
        y = int(min(max(10 * model.UNIT, uy), h_mm * model.UNIT - h - 10 * model.UNIT))
        item = {"id": model.new_id(), "type": "image", "asset": asset, "x": max(0, x), "y": max(0, y),
                "w": w, "h": h, "t": model.now_ms()}
        self._tool_chosen("lasso")
        self.canvas.add_items(pid, [item])

    def import_pdf(self):
        chooser = Gtk.FileChooserNative.new("Import a PDF", self, Gtk.FileChooserAction.OPEN, "Import", "Cancel")
        pdfs = Gtk.FileFilter()
        pdfs.set_name("PDF documents")
        pdfs.add_mime_type("application/pdf")
        chooser.add_filter(pdfs)
        if chooser.run() != Gtk.ResponseType.ACCEPT:
            chooser.destroy()
            return
        path = chooser.get_filename()
        chooser.destroy()
        self.import_pdf_file(path)

    def import_pdf_file(self, path):
        from . import pdfimport
        folder = self.folder
        self._say_working("Importing %s…" % os.path.basename(path))

        def done(nb):
            self._show_sync()
            if pdfimport.is_large(nb) and self.syncer and self.syncer.status.get("state") != "local":
                kiteui.message(self, "This PDF is large", "GitHub warns about files over 50 MB and refuses "
                               "files over 100 MB, so it may not reach your other computers. "
                               "Your writing on its pages still syncs.")
            if self.syncer:
                self.syncer.saved([nb.path], self._message_for(nb, "imported"))
            if self.nb is None:
                self.open_notebook(nb)
            else:                       # somebody is writing in another one by now
                kiteui.message(self, "“%s” is imported" % nb.title, "It is with your notebooks.")

        def failed(error):
            self._show_sync()
            kiteui.message(self, "Couldn't import that PDF", str(error), error=True)
        kiteui.run_async(lambda: pdfimport.import_pdf(folder, path), done, failed)

    # ================================================================ notebooks
    def new_notebook(self):
        answer = dialogs.notebook_dialog(self, None)
        if not answer:
            return
        done, nb = self._try("Couldn't make the notebook", lambda: model.create(
            self.folder, answer["title"], paper=answer["paper"], cover=answer["cover"], password=answer.get("password")))
        if not done:
            return
        if nb.encrypted:
            self.keys[nb.id] = nb.codec.key
        if self.syncer:
            self.syncer.saved([nb.path], self._message_for(nb, "new"))
        self.open_notebook(nb)

    def notebook_settings(self, nb=None):
        nb = nb or self.nb
        if nb is None or not self.unlocked(nb):
            return
        answer = dialogs.notebook_dialog(self, nb)
        if not answer:
            return
        if nb is self.nb:
            if not self.save_now():
                return
        else:
            # a pull may have landed while the dialog was open
            if not self._try("Couldn't read the notebook", nb.reload)[0]:
                return

        def save():                     # (what is changed before it, a pull's news may take away)
            nb.set_title(answer["title"])
            nb.data["paper"] = answer["paper"]
            nb.data["cover"] = answer["cover"]
            nb.save_notebook()
        if not self._try("Couldn't save the notebook", save)[0]:
            return
        if self.syncer:
            self.syncer.saved([nb.path], self._message_for(nb, "paper"))
        if nb is self.nb:
            self.saved_nb = copy.deepcopy(nb.data)
            self.set_title(nb.title)
            self.thumbs.clear()
            self.canvas.cache.clear()
            self._fill_pages()
            self.canvas.pages_changed()
        else:
            self.fill_library()

    def rename_notebook(self, nb):
        if not self.unlocked(nb):
            return
        name = kiteui.ask_text(self, "Rename notebook", value=nb.title, ok="Rename")
        if name is None or not name.strip():
            return
        if nb is self.nb and not self.save_now():
            return
        if not self._try("Couldn't rename the notebook",
                         lambda: (nb.reload(), nb.set_title(name), nb.save_notebook()))[0]:
            return
        if self.syncer:
            self.syncer.saved([nb.path], self._message_for(nb, "renamed"))
        if nb is self.nb:
            self.saved_nb = copy.deepcopy(nb.data)
            self.set_title(nb.title)
            self.nb_title.set_text(nb.title)
            self.canvas.cache.clear()
            self.canvas.pages_changed()
        else:
            self.fill_library()

    def delete_notebook(self, nb):
        if not kiteui.confirm(self, "Delete “%s”?" % nb.title,
                              "%s to the Bin%s." % ("Its page goes" if len(nb.page_ids) == 1 else
                                                    "Its %d pages go" % len(nb.page_ids), (
                                  " and it is removed from the repository on your other computers"
                                  if self.syncer and self.sync_status.get("state") != "local" else "")),
                              ok="Delete", destructive=True):
            return
        if nb is self.nb:
            self.canvas.finish_text()
            self.save_now(tell=False)       # it may be taken out of the Bin again
            self.dirty.clear()
            self.dirty_nb = False
            self.show_library()
        try:
            Gio.File.new_for_path(nb.path).trash(None)
        except GLib.Error as e:
            if not kiteui.confirm(self, "Delete “%s” for good?" % nb.title,
                                  "It can't be moved to the Bin: %s.\n\nDeleting it for good can't be undone."
                                  % e.message.rstrip("."), ok="Delete for good", destructive=True):
                self.fill_library()
                return
            import shutil
            try:
                shutil.rmtree(nb.path)
            except OSError as problem:
                kiteui.message(self, "Couldn't delete all of “%s”" % nb.title, str(problem), error=True)
        if self.syncer:
            self.syncer.saved([nb.path], self._message_for(nb, "deleted"))
        self.fill_library()

    def export(self, nb=None, pages=None):
        nb = nb or self.nb
        if not self._read_for_paper(nb):
            return
        current = self.canvas.current if nb is self.nb else None
        dialogs.export_dialog(self, nb, pages or ([current] if current else None))

    def _read_for_paper(self, nb):
        """NB as it is now, unlocked and saved: True when its pages can be exported or printed."""
        if nb is None or not self.unlocked(nb):
            return False
        if nb is self.nb:
            self.save_now()
            return True
        return bool(self._try("Couldn't read the notebook", nb.reload)[0])

    def print_notebook(self, nb=None, pages=None, target=None, ended=None):
        """All pages, or PAGES. TARGET, ENDED: a PDF without a dialog, for the tests."""
        nb = nb or self.nb
        if not self._read_for_paper(nb):
            return
        from . import printing
        printing.print_pages(self, nb, pages or nb.page_ids, self.canvas.current if nb is self.nb else None, target,
                             ended=ended)

    def encryption(self, nb=None, action="encrypt"):
        """Put a password on a notebook, change it, or take it off."""
        nb = nb or self.nb
        if nb is None or not self.unlocked(nb):
            return
        from . import crypt
        if not crypt.available():
            kiteui.message(self, "Encryption isn't available", "It needs the python3-cryptography package.",
                           error=True)
            return
        synced = bool(self.syncer) and self.sync_status.get("state") not in ("local", None)
        if action == "remove":
            if not kiteui.confirm(self, "Remove the password from “%s”?" % nb.title,
                                  "Its pages are saved unencrypted again%s." % (
                                      " and reach your repository that way" if synced else ""),
                                  ok="Remove password", destructive=True):
                return
        else:
            password = dialogs.new_password(self, nb.title, change=(action == "change"), synced=synced)
            if password is None:
                return
        if nb is self.nb:
            self.canvas.finish_text()
            if not self.save_now():
                return
        try:
            with self._files():
                # a pull may have landed while the dialog was open
                if nb is not self.nb:
                    nb.reload()
                elif not self._news_first():
                    return
                if action == "remove":
                    nb.decrypt()
                    self.keys.pop(nb.id, None)
                elif action == "change":
                    self.keys[nb.id] = nb.change_password(password)
                else:
                    self.keys[nb.id] = nb.encrypt(password)
        except (OSError, ValueError) as e:
            # the notebook stays openable (see model.encrypt/change_password); read it again as it is now
            try:
                nb.reload()
                if nb.encrypted and nb.id in self.keys:
                    self._use_kept_key(nb)
            except (OSError, ValueError):
                pass
            kiteui.message(self, "Couldn't change the encryption", str(e), error=True)
            if nb is self.nb:
                self.show_library()
            return
        render.forget_caches()
        if self.syncer:
            self.syncer.saved([nb.path], self._message_for(nb, {"encrypt": "encrypted", "change": "new password",
                                                                 "remove": "password removed"}[action]))
        if nb is self.nb:
            self.saved_nb = copy.deepcopy(nb.data)
            nb.saved, nb.marks = {pid: list(page["items"]) for pid, page in nb.pages.items()}, {}
            self.canvas.forget_history()
            self.canvas.cache.clear()
            self.thumbs.clear()
            self._fill_pages()
            self.canvas.pages_changed()
        else:
            self.fill_library()

    def settings(self):
        result = dialogs.settings_dialog(self, self.folder, self.prefs.get("sync", True), self.sync_status)
        if not result:
            return
        self.use_folder(*result)

    def use_folder(self, folder, sync_on):
        changed = folder != self.folder or sync_on != self.prefs.get("sync", True)
        if not changed or not self.show_library():
            return
        if self.syncer:
            self.syncer.close()
            self.syncer = None
        self.prefs["folder"] = folder if folder != prefs_mod.default_folder() else None
        self.prefs["sync"] = sync_on
        self.folder = folder
        self._save_prefs()
        self._start_sync()
        self.fill_library()

    def _more_menu(self):
        event = Gtk.get_current_event()
        if self.nb:
            items = [("Insert a picture…", self.insert_picture, True, "insert-image-symbolic"),
                     ("Redo", self.canvas.redo, self.canvas.can_redo(), "edit-redo-symbolic", "Ctrl+Shift+Z"),
                     None,
                     ("Export…", lambda: self.export(), True, "document-export-symbolic", "Ctrl+E"),
                     ("Print…", lambda: self.print_notebook(), True, "document-print-symbolic", "Ctrl+P"),
                     ("Paper and cover…", lambda: self.notebook_settings(), True, "kite-notes-paper-symbolic"),
                     ("Add page", lambda: self.add_page(), True, "list-add-symbolic"),
                     ("Rename…", lambda: self.rename_notebook(self.nb), True, "document-edit-symbolic"),
                     None] + self._encryption_items(self.nb) + [
                     None,
                     ("Fit the page width", self.canvas.fit_width, True, "zoom-fit-best-symbolic"),
                     ("Actual size", lambda: self.canvas.set_zoom(1.0), True, "zoom-original-symbolic", "Ctrl+0"),
                     None,
                     ("Sync now", self.sync_now, self.syncer is not None and
                      self.sync_status.get("state") not in ("local", "no-remote"), "view-refresh-symbolic"),
                     ("Settings…", self.settings, True, "preferences-system-symbolic"),
                     None,
                     ("Delete notebook…", lambda: self.delete_notebook(self.nb), True, "user-trash-symbolic")]
        else:
            items = [("Import a PDF…", self.import_pdf, True, "x-office-document-symbolic"),
                     ("Sync now", self.sync_now, self.syncer is not None and
                      self.sync_status.get("state") not in ("local", "no-remote"), "view-refresh-symbolic"),
                     None,
                     ("Settings…", self.settings, True, "preferences-system-symbolic")]
        if event is not None:
            kiteui.popup_menu(self.more_button, event, items)

    # ================================================================ sync
    def _sync_row(self):
        box = Gtk.Box(spacing=8)
        kiteui.add_class(box, "kite-notes-sync")
        for m, v in (("start", 14), ("end", 8), ("bottom", 10), ("top", 6)):
            getattr(box, "set_margin_" + m)(v)
        self.sync_icon = kiteui.icon_image("kite-notes-local-symbolic", 16)
        box.pack_start(self.sync_icon, False, False, 0)
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.sync_line = kiteui.label("", "kite-notes-sync-line", ellipsize=True)
        self.sync_where = kiteui.label("", "kite-muted", "kite-notes-sync-where", ellipsize=True)
        words.pack_start(self.sync_line, False, False, 0)
        words.pack_start(self.sync_where, False, False, 0)
        box.pack_start(words, True, True, 0)
        self.sync_button = _icon_button("view-refresh-symbolic", "Sync now", self.sync_now)
        self.sync_button.set_no_show_all(True)
        box.pack_end(self.sync_button, False, False, 0)
        return box

    def _start_sync(self):
        self.syncer = None
        if self.prefs.get("sync", True):
            try:
                self.syncer = sync.Syncer(self.folder, self._sync_notify)
            except Exception as e:      # noqa: BLE001  (sync never stops the app from working)
                print("kite-notes: sync is off: %s" % e)
                self.syncer = None
        if self.nb is not None:
            self.nb.guard = self._files()
        status = dict(self.syncer.status) if self.syncer else {"state": "local"}
        self._sync_notify(status)
        if self.syncer:
            self.syncer.pull()                   # once at start: the library shows what other computers wrote

    def sync_now(self):
        self.canvas.finish_text()
        self.save_now()
        if self.syncer:
            self.syncer.sync_now()

    def _say_working(self, words):
        """A job of some seconds: said where the sync's state stands until it is done."""
        self.sync_line.set_text(words)
        self.sync_line.set_tooltip_text(words)
        self.sync_icon.set_from_icon_name("content-loading-symbolic", Gtk.IconSize.MENU)

    def _sync_notify(self, status):
        self.sync_status = status or {"state": "local"}
        self._show_sync()
        changed = self.sync_status.get("changed")
        if changed:
            self._files_changed(changed)

    def _show_sync(self):
        state = self.sync_status.get("state", "local")
        when = self.sync_status.get("when")
        at = kitetime.clock(when) if when else None
        lines = {
            "local": ("Saved on this computer", "kite-notes-local-symbolic"),
            "idle": ("Up to date%s" % (" at %s" % at if at else ""), "kite-notes-synced-symbolic"),
            "committed": ("Saved, sending soon", "kite-notes-pending-symbolic"),
            "pulling": ("Getting changes…", "kite-notes-pending-symbolic"),
            "pushing": ("Sending…", "kite-notes-pending-symbolic"),
            "pushed": ("Synced at %s" % at if at else "Synced", "kite-notes-synced-symbolic"),
            "no-remote": ("Saved in git on this computer", "kite-notes-local-symbolic"),
            "error": (self.sync_status.get("error") or "Couldn't sync", "kite-notes-error-symbolic"),
        }
        text, icon = lines.get(state, lines["local"])
        if not self.prefs.get("sync", True):
            text, icon = "Saved on this computer (sync is off)", "kite-notes-local-symbolic"
        self.sync_line.set_text(text)
        self.sync_line.set_tooltip_text(text)
        self.sync_icon.set_from_icon_name(icon, Gtk.IconSize.MENU)
        where = self.sync_status.get("remote") or self._short(self.folder)
        self.sync_where.set_text(where)
        self.sync_where.set_tooltip_text(self.folder)
        self.sync_button.set_visible(state not in ("local", "no-remote"))

    def _key_after_pull(self, nb):
        """After a pull: the password may have been put on, changed or taken
        off on another computer. Taken off: nothing is encrypted any more.
        Put on or changed: the new password is asked for at once, so what is
        written here goes on under the right key (cancelled: the notebook
        closes; what was written since the last save is not kept, because it
        could only be written readable)."""
        from . import crypt
        if not nb.encrypted:
            nb.codec = None
            self.keys.pop(nb.id, None)
            return True
        if nb.codec is not None and nb.key_fits(nb.codec.key):
            nb.use_key(nb.codec.key, keep_pages=True)       # a "previous" key may have come with it
            return True
        error = None
        while True:
            self.asking = True
            try:
                password = dialogs.ask_password(self, "The password of “%s” was changed on another computer" % (
                    self.nb_title.get_text() or "this notebook"), error=error)
            finally:
                self.asking = False
            if password is None:
                self.dirty.clear()
                self.dirty_nb, self.news_waiting = False, []
                nb.lock()
                self.keys.pop(nb.id, None)
                self.show_library()
                return False
            try:
                key = crypt.unlock(password, nb.data["encryption"], nb.id)
            except crypt.WrongPassword:
                error = "That password doesn't open this notebook."
                continue
            nb.use_key(key, keep_pages=True)
            self.keys[nb.id] = key
            return True

    def _files_changed(self, paths):
        """A pull brought changes in: the library, or the open notebook, takes
        them; what was written here since the last save is merged with them."""
        nb = self.nb
        if nb is None:
            if self.main_stack.get_visible_child_name() == "library" and not self.search.get_text():
                self.fill_library()
            return
        prefix = nb.path.rstrip(os.sep) + os.sep
        mine = [p for p in paths if p.startswith(prefix) or p == nb.path]
        if not mine:
            return
        if self.asking:                 # for the password: this comes after the answer
            self.news_waiting += mine
            return
        self.canvas.finish_text()
        self._written(tell=False)
        seen = model.mark(nb.own_path)
        try:
            disk = model.clean_notebook(model.read_json(nb.own_path))
        except (OSError, ValueError):
            return                      # the notebook was deleted on the other computer: keep what is open
        nb.own_mark = seen
        if self.dirty_nb and self.saved_nb:
            nb.data = model.merge_notebook(self.saved_nb, nb.data, disk)
        else:
            last_page = nb.data.get("last_page")
            nb.data = disk
            if last_page:
                nb.data["last_page"] = last_page
        self.saved_nb = copy.deepcopy(disk)
        if not self._key_after_pull(nb):
            return
        nb.heads.clear()
        for pid in list(nb.pages):
            path = nb.page_path(pid)
            if path not in mine:
                continue
            seen = model.mark(path)
            try:
                theirs = nb.read_page(pid)
            except (OSError, ValueError):
                continue                # what is open is whole: it stays, and a save writes it anew
            nb.damaged.pop(pid, None)
            if pid in self.dirty:
                base = {"id": pid, "items": self.saved_items.get(pid, [])}
                nb.pages[pid] = model.merge_page(base, nb.pages[pid], theirs)
            else:
                nb.pages[pid] = theirs
            self.saved_items[pid], nb.marks[pid] = list(theirs["items"]), seen
            self.canvas.page_changed(pid)
            self.thumbs.pop(pid, None)
        self.canvas.forget_history()
        self.canvas.clear_selection()
        self.set_title(nb.title)
        self._fill_pages()
        self.canvas.pages_changed()
        waiting, self.news_waiting = self.news_waiting, []
        if waiting:
            self._files_changed(waiting)
        if self.dirty and not self.save_source:
            self._schedule_save()

    # ================================================================ keys and closing
    def _key(self, _w, event):
        ctrl = event.state & Gdk.ModifierType.CONTROL_MASK
        shift = event.state & Gdk.ModifierType.SHIFT_MASK
        key = Gdk.keyval_to_lower(event.keyval)
        if self.canvas.editing or isinstance(self.get_focus(), Gtk.Entry):
            return False
        if ctrl and key == Gdk.KEY_f:
            if self.nb:
                self.show_library()
            self.search.grab_focus()
            return True
        if not self.nb:
            if ctrl and key == Gdk.KEY_n:
                self.new_notebook()
                return True
            return False
        if ctrl and key == Gdk.KEY_z:
            (self.canvas.redo if shift else self.canvas.undo)()
        elif ctrl and key == Gdk.KEY_y:
            self.canvas.redo()
        elif ctrl and key == Gdk.KEY_c:
            self.copy()
        elif ctrl and key == Gdk.KEY_x:
            self.cut()
        elif ctrl and key == Gdk.KEY_v:
            self.paste()
        elif ctrl and key == Gdk.KEY_a:
            self._tool_chosen("lasso")
            self.canvas.select_all()
        elif ctrl and key == Gdk.KEY_e:
            self.export()
        elif ctrl and key == Gdk.KEY_p:
            self.print_notebook()
        elif ctrl and key in (Gdk.KEY_plus, Gdk.KEY_equal, Gdk.KEY_KP_Add):
            self.canvas.set_zoom(self.canvas.zoom * 1.2)
        elif ctrl and key in (Gdk.KEY_minus, Gdk.KEY_KP_Subtract):
            self.canvas.set_zoom(self.canvas.zoom / 1.2)
        elif ctrl and key == Gdk.KEY_0:
            self.canvas.set_zoom(1.0)
        elif key in (Gdk.KEY_Delete, Gdk.KEY_BackSpace) and self.canvas.selection:
            self.delete_selection()
        elif key == Gdk.KEY_Escape:
            if self.canvas.selection:
                self.canvas.clear_selection()
            else:
                return False
        elif key in (Gdk.KEY_Page_Down, Gdk.KEY_Page_Up):
            self.canvas.scroll_by(0, (1 if key == Gdk.KEY_Page_Down else -1) * self.canvas._view_size()[1] * 0.9)
        else:
            return False
        return True

    def save_for_good(self):
        """Notes is ended (signing out): what was written last goes to the disk now, and nothing asks."""
        self.canvas.finish_text()
        self.save_now(tell=False)

    def _closing(self, *_args):
        if not self.close_notebook(push=False):  # close() below hands the push to a process of its own
            return True
        if self.syncer:
            self.syncer.close()
        self._save_prefs()
        return False

    def _save_prefs(self):
        try:
            prefs_mod.save(self.prefs)
        except OSError:
            pass
