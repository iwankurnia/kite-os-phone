"""Start: every app from A to Z, the ones used last, and one search for apps,
people, settings and files. It comes up over Home; the search and your name
are at the foot, where the thumb is.

Typing asks the apps at once (they are in memory), then people and files off
the main loop; an answer to older words is dropped."""
import os

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402

from . import arrange, cells, log, look, people  # noqa: E402
from .home import CellGrid  # noqa: E402
from .surface import Surface  # noqa: E402

FILES_WAIT = 180                # ms after the last letter


class Start(Surface):
    FADE = 40
    columns = 4
    def __init__(self, shell):
        super().__init__(shell, "kite-start", "start", keys=True)
        self.apps = shell.apps
        self.counts, self.words = {}, ""
        self.asked = 0
        self._wait = 0
        self.stale = True
        context = self.get_style_context()
        context.add_class("ms-start")
        look.backdrop().follow(self)
        over = Gtk.Overlay()
        self.kite_phone.base.pack_start(over, True, True, 0)
        self.sides = (16, 16)
        self.sheet = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.browse = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.found_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for part in (self.browse, self.found_box):
            self.sheet.pack_start(part, False, False, 0)
        for box in (self.sheet, self.browse, self.found_box):
            # They paint nothing themselves. A box that gets another height has all of it painted again else: the whole screen, twice
            # for each letter of a search, for one row that came
            box.set_redraw_on_allocate(False)
        self.column = self.browse
        self.scroller = self.glides(look.scroller(self.sheet))
        # What is found lays itself out inside the page: up to the window it had the foot painted anew for each letter, too
        self.scroller.get_child().set_resize_mode(Gtk.ResizeMode.QUEUE)
        over.add(self.scroller)
        self.veil = look.Veil(self.scroller, "start")
        over.add_overlay(self.veil)
        over.set_overlay_pass_through(self.veil, True)

        foot = self.foot = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        foot.set_valign(Gtk.Align.END)
        foot.connect("draw", self._draw_foot)
        self.entry = Gtk.SearchEntry(placeholder_text="Search")
        self.entry.get_style_context().add_class("ms-search")
        self.entry.get_accessible().set_name("Search apps, people, settings and files")
        self.entry.connect("changed", self._typed)
        self.entry.connect("activate", lambda *_a: self.open_first())
        self.entry.connect("stop-search", lambda *_a: self.back() or self.put_away())
        for side in ("start", "end"):
            getattr(self.entry, "set_margin_" + side)(16)
        foot.pack_start(self.entry, False, False, 0)
        foot.pack_start(self._account_row(), False, False, 0)
        over.add_overlay(foot)
        over.set_overlay_pass_through(foot, True)   # apps that run out under it are still for the finger, as they are for the eye
        foot.connect("size-allocate", lambda _w, a: self._room(a.height))
        self.apps.listeners.append(self._apps_changed)
        Gtk.Settings.get_default().connect("notify::gtk-xft-dpi", lambda *_a: self._apps_changed())
        self.kite_phone.on_fit.append(self._fit)
        self._fit()
        self.kite_phone.base.show_all()
        self.fill()

    def ground(self, cr):
        look.backdrop().paint(cr, 0, 0)
        look.tint(cr, "start")

    def _draw_foot(self, box, cr):
        """The apps run out softly, and are gone 8 above the search."""
        height = box.get_allocated_height()
        at = box.translate_coordinates(self, 0, 0) or (0, 0)
        look.veil(cr, "start", at, height, box.get_allocated_width(), height - self.FADE, up=False)
        return False

    def _show_face(self):
        """The person's picture, or the first letter of the name; made again only when it is another one."""
        found = people.my_picture()
        if found == self.face_shown:
            return
        self.face_shown = found
        for child in self.face.get_children():
            child.destroy()
        import kiteui
        self.face.add(kiteui.Avatar(40, found[0]) if found[0] else km.Avatar(people.my_name(), 40))
        self.face.show_all()

    def _account_row(self):
        row = Gtk.Box()
        row.set_margin_start(16)
        self.account = row
        name = people.my_name()
        person = Gtk.Button()
        person.get_style_context().add_class("ms-plain")
        person.get_style_context().add_class("ms-person")
        inside = Gtk.Box(spacing=12)
        self.face, self.face_shown = Gtk.Box(), None
        inside.pack_start(self.face, False, False, 0)
        self._show_face()
        inside.pack_start(km.Label(name.split()[0] if name.split() else name), False, False, 0)
        person.add(inside)
        person.get_accessible().set_name("Account: %s" % name)
        person.connect("clicked", lambda *_a: self.shell.settings("users"))
        row.pack_start(person, False, False, 0)
        for icon, words, call in (("system-shutdown-symbolic", "Power", lambda: self.shell.power_menu()),
                                  ("preferences-system-symbolic", "Settings", lambda: self.shell.settings(""))):
            button = km.IconButton(icon, words, call, side="end" if icon == "system-shutdown-symbolic" else None)
            button.set_size_request(64 if icon == "system-shutdown-symbolic" else 56, 64)
            row.pack_end(button, False, False, 0)
        return row

    def _fit(self):
        top, right, bottom, left = self.get_insets()
        self.entry.set_margin_top(self.FADE + 8)
        self.account.set_margin_bottom(bottom)
        self.account.set_visible(not self.kite_phone.keyboard_up and not look.turned())      # Quick settings has the same
        self.entry.set_margin_bottom(0 if self.account.get_visible() else bottom + 8)
        columns = 8 if look.output()[1] >= 640 else 4
        if columns != self.columns:
            self.columns = columns
            self._apps_changed()
        self.sheet.set_margin_top(top + 16)
        self.veil.cover(top)
        self.sides = (16 + left, 16 + right)

    def _room(self, height):
        if self.sheet.get_margin_bottom() != height:
            GLib.idle_add(lambda: self.sheet.set_margin_bottom(height) and False)

    # -- what is shown
    def _apps_changed(self):
        self.stale = True
        self.version += 1
        if self.is_open():
            self.fill()

    def set_counts(self, counts):
        if counts != self.counts:
            self.counts = counts
            for cell in list(self.cells):
                cell.set_count(counts.get(cell.item, 0))

    def cell(self, app_id, kept=False):
        cell = cells.Cell(self.apps, app_id, self.apps.all[app_id].name, "plain")
        cell.kept = kept                        # of the whole list, not of a search or the recent ones
        cell.set_count(self.counts.get(app_id, 0))
        cell.connect("clicked", lambda c: self.launch(c))
        km.on_long_press(cell, lambda: self.menu(app_id))
        self.cells.append(cell)
        return cell

    def put(self, widget):
        """Between the margins of 16; a grid of apps 4 from the sides (its
        columns are Home's)."""
        inset = 12 if isinstance(widget, CellGrid) else 0
        widget.set_margin_start(self.sides[0] - inset)
        widget.set_margin_end(self.sides[1] - inset)
        self.column.pack_start(widget, False, False, 0)

    def heading(self, words):
        label = km.Label(words)
        label.get_style_context().add_class("ms-heading")
        if self.column.get_children():
            label.set_margin_top(16)            # 24 between groups
        self.put(label)

    def fill(self):
        """What was found for the words, or every app; the apps are only
        built again when they changed (150 of them take a while)."""
        searching = bool(self.words)
        self.browse.set_visible(not searching)
        self.found_box.set_visible(searching)
        if searching:
            self._fill_found()
            return
        for box in self.shown_groups.values():
            box.destroy()
        self.shown_groups = {}
        if self._height_due:
            GLib.source_remove(self._height_due)
            self._settle_height()
        recent = self.apps.recents(self.columns)
        if self.stale:
            for child in self.browse.get_children():
                child.destroy()
            self.cells = []
            self.column = self.browse
            self.recent_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            self.browse.pack_start(self.recent_box, False, False, 0)
            self.shown_recent = None
            self.heading("All apps")
            grid = CellGrid(self.columns)
            for app in self.apps.sorted():
                grid.put(self.cell(app.id, True))
            self.put(grid)
            if not self.apps.all:
                self.browse.pack_start(km.StateView("empty", "No apps yet", "App Centre has what you need."), True, True, 0)
            self.stale = False
        if recent != self.shown_recent:
            self.shown_recent = recent
            for child in self.recent_box.get_children():
                child.destroy()
            self.cells = [c for c in self.cells if c.kept]
            if recent:
                self.column = self.recent_box
                self.heading("Recent apps")
                grid = CellGrid(self.columns)
                for app_id in recent:
                    grid.put(self.cell(app_id))
                self.put(grid)
        self.browse.show_all()

    # -- searching
    def _typed(self, entry):
        words = " ".join(entry.get_text().split())
        if words == self.words:
            return
        if not words or not self.words:
            self.found = {"people": None, "files": None}
        self.words, self.entered = words, None  # (people and files of the letters before stay until the new ones are known)
        self.kite_phone.back_changed()
        self.asked += 1
        self.answered = set()
        self.scroller.get_vadjustment().set_value(0)
        self.fill()
        if self._wait:
            GLib.source_remove(self._wait)
            self._wait = 0
        if words:
            self._wait = GLib.timeout_add(FILES_WAIT, self._ask, self.asked, words)

    def _ask(self, number, words):
        self._wait = 0

        def came(kind):
            def take(rows):
                if number == self.asked and self.words:
                    self.found[kind] = rows
                    self.answered.add(kind)
                    self.fill()
                    if self.entered == self.words:
                        self.open_first()
            return take
        kiteui.run_async(lambda: people.search(words, 4), came("people"), lambda _e: came("people")([]))
        kiteui.run_async(lambda: find_files(words, 6), came("files"), lambda _e: came("files")([]))
        return False

    def _groups(self):
        """[(name, its rows)] for the words; a row is (what it is, what makes it)."""
        apps = self.apps.search(self.words)[:8]
        settings = self.shell.settings_found(self.words)[:3]
        people_, files = self.found["people"], self.found["files"]
        groups = []
        if apps:
            groups.append(("Apps", [(a, lambda a=a: self.cell(a)) for a in apps]))
        if people_:
            groups.append(("People", [(repr(p), lambda p=p: self._person_row(p)) for p in people_]))
        if settings:
            groups.append(("Settings", [((page, words, icon), lambda s=(page, words, icon): km.Row(
                s[1], icon=s[2], on_activate=lambda: self.settings(s[0]))) for page, words, icon in settings]))
        if files:
            groups.append(("Files", [(f["path"], lambda f=f: km.Row(f["name"], f["where"], icon=f["icon"], lines=1,
                                                                   on_activate=lambda: self.open_file(f["path"]))) for f in files]))
        if groups:                              # at once, not when people and files have answered: it is there with the first picture
            groups.append(("Web", [("web", lambda: km.Row("", icon="system-search-symbolic", on_activate=self.search_web))]))
        elif len(self.answered) == 2:
            groups.append(("Nothing", [("nothing " + self.words, self._nothing)]))
        return groups

    def _nothing(self):
        from kiteshell import shellconf
        files = shellconf.get_bool("search_index", True)
        return km.StateView("empty", "Nothing found", ("No app, person, setting or file is called “%s”." if files else
                                                       "No app, person or setting is called “%s”. Files are left out: Settings, Search.") % self.words,
                            icon="system-search-symbolic", button=("Search the web", self.search_web))

    def _fill_found(self):
        """What the letter before had found and this one finds, too, stays as it is, in its place or another: GTK then styles, measures
        and paints only what is new. (All of it was built three times for each letter, then each group that had changed.)"""
        look_ = (self.columns, self.sides, self.version)
        if look_ != self.found_look:                    # other columns, another text size, an app that came or went
            for box in self.shown_groups.values():
                box.destroy()
            self.shown_groups, self.found_look = {}, look_
        self._keep_height()
        groups = self._groups()
        names = [name for name, _rows in groups]
        for name in [n for n in self.shown_groups if n not in names]:
            self.shown_groups.pop(name).destroy()
        for place, (name, rows) in enumerate(groups):
            box = self.shown_groups.get(name)
            if box is None:
                box = self.shown_groups[name] = Found(self, name)
                self.found_box.pack_start(box, False, False, 0)
            box.take(rows)
            if name == "Web":
                words = "Search the web for “%s”" % self.words
                box.rows["web"].title.set_text(words)
                km.set_name(box.rows["web"], words)
            top = 16 if place else 48 if name == "Nothing" else 0           # 24 between groups
            if box.get_margin_top() != top:
                box.set_margin_top(top)
            if self.found_box.child_get_property(box, "position") != place:
                self.found_box.reorder_child(box, place)
        apps = self.shown_groups.get("Apps")
        self.cells = [c for c in self.cells if c.kept] + (list(apps.rows.values()) if apps is not None else [])

    # GTK 3 paints a scrolled page anew, all that is in sight of it, when the page gets another height. So while somebody types
    # it does not get lower, and takes the height of what is there once nobody does.
    SETTLES = 700               # ms after the last letter
    _height_due = 0

    def _keep_height(self):
        self.found_box.set_size_request(-1, max(0, self.found_box.get_allocated_height()) if self.found_box.get_mapped() else -1)
        if self._height_due:
            GLib.source_remove(self._height_due)
        self._height_due = GLib.timeout_add(self.SETTLES, self._settle_height)

    def _settle_height(self):
        self._height_due = 0
        self.found_box.set_size_request(-1, -1)
        return False

    def _person_row(self, person):
        return km.Row(person["name"], person.get("number") or person.get("mail"), icon=km.Avatar(person["name"], 40),
                      on_activate=lambda: self.open_person(person))

    # -- doing
    def open_first(self):
        """Enter: what stands first in the list; nothing found, the web. People and files may still be on their way."""
        apps = self.apps.search(self.words) if self.words else []
        self.entered = self.words
        settings = self.shell.settings_found(self.words)
        if apps:
            self.launch(next((c for c in self.cells if c.item == apps[0]), None), apps[0])
        elif "people" in self.answered and self.found["people"]:
            self.open_person(self.found["people"][0])
        elif self.words and "people" not in self.answered:
            return                                      # _ask() comes here again with the answer
        elif settings:
            self.settings(settings[0][0])
        elif "files" in self.answered and self.found["files"]:
            self.open_file(self.found["files"][0]["path"])
        elif self.words and "files" in self.answered:
            self.search_web()
        else:
            return
        self.entered = None

    entered = None                  # Enter was pressed on these words, and not everything has answered

    def open_person(self, person):
        self.put_away()
        self.shell.open_uri(person["uri"])

    found = {"people": None, "files": None}
    answered = frozenset()

    def launch(self, cell, app_id=None):
        self.shell.launch(app_id or cell.item, cell.on_screen() if cell else None)

    def settings(self, page):
        self.shell.settings(page)

    def open_file(self, path):
        self.shell.open_uri(GLib.filename_to_uri(path, None))

    def search_web(self):
        from kiteshell.filesearch import web_search_url
        self.shell.open_uri(web_search_url(self.words))

    def menu(self, app_id):
        app = self.apps.all.get(app_id)
        if app is None:
            return
        here = arrange.where(self.shell.home.layout, app_id) is not None
        items = [("go-next-symbolic", words, lambda a=action: self.shell.launch(app_id, None, a))
                 for action, words in app.actions()[:4]]
        if items:
            items.append(None)
        items.append(("list-add-symbolic", "On Home already" if here else "Add to Home", lambda: self._to_home(app_id),
                      "off" if here else None))
        items.append(("dialog-information-symbolic", "App info", lambda: self.shell.app_info(app_id)))
        items.append(("edit-delete-symbolic", "Uninstall", lambda: self.shell.uninstall(app_id), "danger"))
        km.ActionSheet(self, app.name, items).open()

    def _to_home(self, app_id):
        home = self.shell.home
        home.change(arrange.add(home.layout, app_id, home.grid.capacity if home.grid else 16))
        self.kite_phone.snack("%s is on Home" % self.apps.all[app_id].name,
                              undo=lambda: home.change(arrange.remove(home.layout, app_id)))

    # -- in and out
    def arriving(self):
        self._show_face()
        if not self.words and (self.stale or self.apps.recents(self.columns) != self.shown_recent):
            self.fill()

    def shown(self):
        # the search waits for a tap; it only has the focus when it was asked for
        if not self.asked_for:
            self.set_focus(None)
        self.asked_for = False

    asked_for = False

    def parked(self):
        if self.words or self.entry.get_text():
            self.entry.set_text("")
        self.scroller.get_vadjustment().set_value(0)
        for sheet in list(self.kite_phone.sheets):
            sheet.dismissed("back")
        self.set_focus(None)
        if self.stale or self.apps.recents(self.columns) != self.shown_recent:
            self.fill()

    shown_recent = None
    shown_groups = {}           # name -> Found, of what was found
    found_look = None
    version = 0                 # of the apps, their names and their pictures
    cells = ()

    def back(self):
        if self.entry.get_text():
            self.entry.set_text("")
            return True
        return False

    def deeper(self):
        return bool(self.words)


class Found(Gtk.Box):
    """A group of what was found, under its name: apps in their grid, the rest in a card."""

    def __init__(self, start, name):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.set_redraw_on_allocate(False)
        self.rows = {}                          # what it is -> its widget, in their order
        before, start.column = start.column, self
        if name not in ("Web", "Nothing"):
            start.heading(name)
        self.holder = CellGrid(start.columns) if name == "Apps" else Gtk.Box() if name == "Nothing" else km.Card()
        if name == "Apps":
            self.holder.set_redraw_on_allocate(False)
        start.put(self.holder)
        start.column = before
        self.show_all()

    def take(self, rows):
        """ROWS: [(what it is, what makes it)]."""
        wanted = dict(rows)
        gone = [w for w in self.rows if w not in wanted]
        for what in gone:
            self.rows.pop(what).destroy()
        kept = list(self.rows)
        self.rows = {what: self.rows.get(what) or make() for what, make in wanted.items()}
        if list(self.rows) == kept and not gone:        # (what is left of a grid moves up into the gap)
            return
        for place, (what, widget) in enumerate(self.rows.items()):
            if isinstance(self.holder, CellGrid):
                self.holder.put_at(widget, place)
            elif isinstance(self.holder, Gtk.ListBox):
                if widget.get_parent() is None or widget.get_index() != place:
                    if widget.get_parent() is not None:
                        self.holder.remove(widget)
                    self.holder.insert(widget, place)
                    if what not in kept:
                        self.holder._came(self.holder, widget)      # (GTK says "add" only of what is put last): its words on the others' line
            elif widget.get_parent() is None:
                self.holder.pack_start(widget, True, True, 0)
            if what not in kept:
                widget.show_all()


def find_files(words, count):
    """Files called WORDS from KiteOS's own index; [] when it does not run."""
    from kiteshell import filesearch
    backend = _Backend.get()
    if backend is None:
        return []
    rows = backend(words)
    home = os.path.expanduser("~")
    out = []
    for row in (rows or [])[:count]:
        path = row.get("path") if isinstance(row, dict) else None
        if path:
            out.append({"name": os.path.basename(path), "path": path, "icon": icon_of(path),
                        "where": filesearch.folder_label(os.path.dirname(path), home)})
    return out


class _Backend:
    one = None

    @classmethod
    def get(cls):
        if cls.one is None:
            from kiteshell import filesearch
            try:
                cls.one = filesearch.TrackerBackend()
            except Exception as e:
                log("file search: %s" % e)
                cls.one = False
        return cls.one or None


def icon_of(path):
    """The file's picture from the theme, as an image of 32."""
    from gi.repository import Gio
    image = Gtk.Image()
    kind, _sure = Gio.content_type_guess(path, None)
    image.set_from_gicon(Gio.content_type_get_icon(kind), Gtk.IconSize.DND)
    image.set_pixel_size(32)
    return image


