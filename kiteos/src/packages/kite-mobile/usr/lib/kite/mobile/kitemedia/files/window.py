"""Files on a phone: Home, Browse and Shares (docs/design/screens/Files).

    FilesWindow     tabs, what is being carried, jobs, undo
    ListPage        things in a long list: choosing several, menus, thumbnails
    FolderPage      a folder; Browse's first page is one with chips
    HomePage, SharesPage, SearchPage, TrashPage, DetailsPage

Copy and Move are "carried": choose, go anywhere, put them down there with the
button at the foot. That is one way for every storage, with nothing to open
beside the page the person already knows.
"""
import os
import threading

import gi

gi.require_version("Gtk", "3.0")
import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

from kiteapps import common  # noqa: E402
from kitefiles import archive, attrs, engine, journal, names, sidebar, thumbs, trash, undo  # noqa: E402

from kitemobile import metrics  # noqa: E402
from kitemobile.widgets import Column  # noqa: E402

from .. import away, called, launch, look, plural, share, space  # noqa: E402
from ..longlist import PHOTOS, ROWS, TILES, Look, LongList  # noqa: E402
from ..form import snack_over_foot  # noqa: E402
from ..parts import FootPage, Note, Tile, ToolBar, grid, icon_surface  # noqa: E402
from ..pictures import Later, Pictures  # noqa: E402
from . import data, drives, jobs  # noqa: E402

SETTINGS = "files-phone.json"
SORTS = [("name", "Name"), ("date", "Date"), ("size", "Size"), ("type", "Kind")]
ORDERS = {"name": ("A to Z", "Z to A"), "date": ("Old first", "New first"), "size": ("Small first", "Large first"),
          "type": ("A to Z", "Z to A")}

FIRST_WAIT = 0.04               # s a page waits for its folder before it shows itself without


class Shared:
    """What all pages use, one for the app."""

    def __init__(self, app):
        self.app = app
        self.window = None
        scale = Gdk.Display.get_default().get_monitor(0).get_scale_factor()
        self.pics = Pictures(scale)
        self.scale = scale
        self.facts = Later(4000)                # folder -> (how many things, its own icon)
        self.drives = drives.Drives()
        self.jobs = jobs.Jobs(app, self.get_window)
        self.settings = dict({"sort": "name", "descending": False, "hidden": False, "grid": False},
                             **common.load_json(os.path.join(common.config_dir(), SETTINGS)))

    def get_window(self, make):
        if self.window is None and make:
            self.window = FilesWindow(self.app, self)
            self.window.show()
        return self.window

    def save(self, **changed):
        self.settings.update(changed)
        try:
            common.save_json(os.path.join(common.config_dir(), SETTINGS), self.settings)
        except OSError as e:
            print("kite-files: %s" % e, flush=True)


def shared(app):
    if getattr(app, "phone_shared", None) is None:
        look()
        app.phone_shared = Shared(app)
    return app.phone_shared


def open_window(app, location=None, select=None):
    """kitefiles.app: the window (there is one), at LOCATION."""
    window = shared(app).get_window(True)
    window.present()
    if location:
        window.go(location, select)
    return window


class FilesWindow(km.PhoneWindow):
    def __init__(self, app, shared_):
        super().__init__(application=app, title="Files")
        self.shared, self.app = shared_, app
        self.jobs = shared_.jobs
        self.carried = None                     # ("copy" | "move", [paths])
        self.last_undo = None
        self.status = self                      # drivetools says its words here
        self.kite_phone.steps.append((lambda: self.page() is not None and self.page().choosing, self.stop_choosing))
        self.set_tabs([("home", "Home"), ("browse", "Browse"), ("shares", "Shares")],
                      {"home": lambda: HomePage(self), "browse": lambda: BrowsePage(self),
                       "shares": lambda: SharesPage(self)}, on_change=lambda _id: self.feet())
        self.listeners = [(self.jobs.listeners, self.feet), (shared_.drives.listeners, self.drives_changed)]
        for where, callback in self.listeners:
            where.append(callback)
        snack_over_foot(self.kite_phone)
        self.connect("delete-event", self._closing)
        self.connect("destroy", self._gone)

    # -- life
    def _closing(self, *_):
        """Closed while something is being copied: the copy goes on, in the shade."""
        if not self.jobs.busy():
            return False
        self.hide()
        self.jobs.listeners.append(self._last_job)
        return True

    def _last_job(self):
        if not self.jobs.busy():
            self.jobs.listeners.remove(self._last_job)
            if not self.get_visible():
                GLib.idle_add(lambda: self.get_visible() or self.destroy())

    def _gone(self, *_):
        for where, callback in self.listeners:
            if callback in where:
                where.remove(callback)
        if self.shared.window is self:
            self.shared.window = None
        self.shared.pics.forget()

    # -- pages
    def page(self):
        page = self.stack.top_page()
        return page if isinstance(page, ListPage) else None

    def every_page(self):
        tabs = [p for p in self.kite_phone.tab_pages.values()]
        return tabs + [p for p in self.stack.pages if p not in tabs]

    def go(self, location, select=None):
        """From outside (a command line, another app, a notification)."""
        if location == "trash:":
            self.push(TrashPage(self))
        elif location in ("recent:", "computer:"):
            self.stack.pop(self.stack.pages[0])
            self.show_tab("browse" if location == "recent:" else "home")
            if location == "recent:":
                self.kite_phone.tab_pages["browse"].show_source("recent")
        else:
            self.push(FolderPage(self, location, select))

    def search_for(self, text):
        page = self.page()
        folder = page.folder if page is not None and page.folder else data.HOME
        found = SearchPage(self, folder, data.where(folder))
        self.pushed(found)
        found.field.set_text(text)
        found.on_shown = None                   # the words are there: no keyboard

    def show_details(self, path):
        self.pushed(DetailsPage(self, [data.item_of(path)]))

    def connect_to(self, uri):
        self.shared.drives.connect_to(uri, self, lambda path: self.push(FolderPage(self, path)))

    def pushed(self, page):
        if isinstance(page, FolderPage) and page.on_shown == page.reload:
            page.on_shown = None                # its folder is read now: the page comes with what is in it, not empty
            page.reload()
        self.push(page)
        self.feet()

    def drives_changed(self):
        for page in self.every_page():
            if hasattr(page, "drives_changed"):
                page.drives_changed()

    def changed(self, *folders):
        """Something was done in FOLDERS (none: anywhere): show it."""
        for page in self.every_page():
            if isinstance(page, ListPage) and (not folders or page.folder is None or page.folder in folders):
                page.reload(quiet=True)
            elif isinstance(page, HomePage):
                page.refresh()

    # -- what lies over the foot of each page
    def feet(self):
        for page in self.every_page():
            if isinstance(page, FootPage):
                self._foot(page)

    def _foot(self, page):
        job = next((j for j in self.jobs.jobs if j.shown), None)
        note = getattr(page, "job_note", None)
        if job is None:
            page.job_note = None
            page.foot_bar("job", None)
        else:
            if note is None or note.job is not job:
                note = page.job_note = Note(job.icon, job.title, buttons=[
                    km.IconButton("process-stop-symbolic", "Stop", job.cancel.set)])
                note.job = job
                page.foot_bar("job", note)
            others = len([j for j in self.jobs.jobs if j.shown]) - 1
            note.set_words(job.title, job.words() + (" · and %d more" % others if others else ""))
            note.set_part(job.fraction())
        if self.carried and isinstance(page, ListPage) and page.takes_files and not page.choosing:
            key = (self.carried[0], tuple(self.carried[1]), page.can_write())
            if getattr(page, "carry_key", None) != key:
                page.carry_key = key
                page.foot_bar("carry", self._carry_note(key[2]))
        elif getattr(page, "carry_key", None) is not None:
            page.carry_key = None
            page.foot_bar("carry", None)

    def _carry_note(self, can):
        op, paths = self.carried
        large = metrics.text_scale() > metrics.CUT_SCALE
        put = km.BigButton("Here" if large else "Move here" if op == "move" else "Copy here", self.put_down)
        put.set_valign(Gtk.Align.CENTER)
        put.set_sensitive(can)
        km.set_name(put, "Put them here")
        return Note(None, jobs.items(paths),        # the button says what: the room is for the name
                    "" if can else "Nothing can be put in this folder",
                    buttons=[put, km.IconButton("window-close-symbolic", "Do not", self.drop)])

    def carry(self, op, paths):
        self.carried = (op, list(paths))
        self.app.clipboard.put("cut" if op == "move" else "copy", paths)    # for other apps too
        self.stop_choosing()
        self.feet()

    def drop(self):
        self.carried = None
        self.feet()

    def put_down(self):
        page = self.page()
        if page is None or not self.carried or not page.folder:
            return
        (op, paths), self.carried = self.carried, None
        self.feet()
        self.transfer(op, paths, page.folder)

    # -- doing things
    def transfer(self, op, paths, dest, entry=None):
        def done(result, _error):
            if result is not None and (result.pairs or result.replaced or result.emptied):
                record = undo.Record(op, result.pairs, result.emptied)
                self.said(undo.transfer_words(op, result), record)
            elif result is not None and not result.cancelled and not result.failed:
                self.snack("Nothing to %s: it is there already" % op)
            self.changed(dest, *{os.path.dirname(p) for p in paths})
        return self.jobs.transfer(op, paths, dest, done, entry)

    def said(self, words, record=None):
        """Say WORDS, with Undo when RECORD (undo.Record) can be reversed."""
        self.last_undo = record if record else None
        self.snack(words, undo=self.undo if record else None)

    def undo(self):
        record, self.last_undo = self.last_undo, None
        if not record:
            return

        def done(result, _error):
            _back, failed = result or ([], [])
            if failed:
                km.message(self, "Some things could not be put back",
                           "\n".join("%s: %s" % (called(p), words) for p, words in failed[:6]))
            if record.stopped:                  # what is left of it can still be undone
                self.said("Stopped before the end", record)
            elif not failed:
                self.snack("Undone")
            self.changed()
        self.jobs.start(record.label(), "edit-undo-symbolic", "undo", lambda job: record.reverse(job.cancel), done=done)

    def to_trash(self, paths):
        self.stop_choosing()

        def done(result, _error):
            if result is None:
                return
            if result.no_trash:
                if away.for_good(self, result.why, jobs.items(result.no_trash)):
                    self.jobs.delete(result.no_trash, lambda _r, _e: self.changed())
            elif result.items:
                self.said("Moved %s to the trash" % jobs.items([i.original for i in result.items]),
                          undo.Record("trash", result.items))
            self.changed()
        self.jobs.trash(paths, done)

    def rename(self, item):
        new = km.ask_text(self, "Rename", value=item.name, ok="Rename", select=len(names.split_ext(item.name, item.is_dir)[0]))
        if new is None or new == item.name:
            return
        new = new.strip()
        why = names.valid_name(new)
        if why:
            km.message(self, "This name cannot be used", why)
            return
        target = os.path.join(os.path.dirname(item.path), new)
        try:
            engine.rename_item(item.path, target)
            attrs.rename_in_hidden_list(item.path, target)
        except FileExistsError:
            km.message(self, "There is already something called “%s” here" % new)
            return
        except OSError as e:
            km.message(self, "Could not rename “%s”" % item.name, engine._message(e))
            return
        self.said("Renamed to “%s”" % new, undo.Record("rename", [(item.path, target)]))
        self.changed(os.path.dirname(item.path))

    def new_folder(self, folder):
        name = km.ask_text(self, "New folder", placeholder="Name", ok="Create")
        if not name or not name.strip():
            return
        why = names.valid_name(name.strip())
        if why:
            km.message(self, "This name cannot be used", why)
            return
        path = os.path.join(folder, name.strip())
        try:
            os.mkdir(path)
        except FileExistsError:
            km.message(self, "There is already something called “%s” here" % name.strip())
            return
        except OSError as e:
            km.message(self, "Could not make the folder", engine._message(e))
            return
        self.changed(folder)
        self.push(FolderPage(self, path))

    def compress(self, paths):
        self.stop_choosing()
        name = km.ask_text(self, "Make an archive", value=names.shown(archive.default_archive_name(paths)), ok="Make")
        if not name or not name.strip():
            return
        why = names.valid_name(name.strip())
        if why:
            km.message(self, "This name cannot be used", why)
            return
        folder = os.path.dirname(os.path.abspath(paths[0]))
        name = name.strip() if name.strip().lower().endswith(".zip") else name.strip() + ".zip"

        def done(made, _error):
            if made:
                self.snack("Made “%s”" % called(made))
            self.changed(folder)
        self.jobs.start("Packing %s" % jobs.items(paths), "package-x-generic-symbolic", "make the archive",
                        lambda job: archive.compress(paths, os.path.join(folder, name), "zip", job.cancel), done=done)

    def extract(self, path, password=None):
        folder = os.path.dirname(path)

        def done(made, error):
            if isinstance(error, archive.Locked):
                told = km.ask_text(self, "“%s” is locked" % called(path),
                                   "That password is not right. Try again." if error.wrong else "Type the password it was made with.",
                                   ok="Unpack", password=True)
                if told:
                    self.extract(path, told)
                return
            if made:
                self.said("Unpacked “%s”" % called(made), undo.Record("new", [(None, made)]))
            self.changed(folder)
        leave = jobs.to_leave(folder)           # as a copy does
        self.jobs.start("Unpacking %s" % jobs.items([path]), "package-x-generic-symbolic", "extract",
                        lambda job: archive.extract(path, folder, None, job.cancel, password, leave), done=done)

    def open_item(self, item):
        if item.is_dir:
            self.pushed(FolderPage(self, item.path))
            return
        if item.kind == "application/octet-stream":        # its name says nothing: README.txt without its ending
            item._kind = launch.type_of(item.path)
        app = Gio.AppInfo.get_default_for_type(item.kind, False)
        if app is None and archive.is_archive(item.name, item.kind) and archive.available():
            self.pushed(ArchivePage(self, item))
        elif app is None:
            launch.open_with([item.path], self, item.kind)
        else:
            launch.start(app, [item.path], self)

    def stop_choosing(self):
        page = self.page()
        if page is not None and page.choosing:
            page.choose(False)

    # -- drives
    def eject(self, drive):
        busy = self.jobs.on_device(drive.path) if drive.path else []
        if busy:
            km.message(self, "Something is still being copied", "“%s” works on %s. Let it finish, or stop it first." %
                       (busy[0].title, drive.name))
            return
        self.leave_paths([drive.path] if drive.path else [])
        self.snack("Writing the last of it to %s…" % drive.name)

        def done(why):
            if why is None:
                self.snack("%s can be taken out now" % drive.name)
            elif why:
                km.message(self, "%s cannot be taken out yet" % drive.name, why)
        self.shared.drives.eject(drive, self, done)

    def _eject(self, mount):                    # drivetools' name for it
        self.eject(drives.Drive(drives.STICK, mount.get_name(), mount.get_root().get_path(), mount, ejector=mount))

    def leave_paths(self, roots):
        """Pages of a storage that goes: back to the first page."""
        roots = [r for r in roots if r]
        if any(getattr(p, "folder", None) and any(names.is_inside(p.folder, r) for r in roots) for p in self.stack.pages[1:]):
            self.stack.pop(self.stack.pages[0])

    def say(self, words):                       # as drivetools calls it
        self.snack(words)

    set_text = say                              # `window.status.set_text`


# ----------------------------------------------------------- lists --
class ListPage(FootPage):
    """Things in a LongList. A subclass gives gather(cancel), run on a thread:
    [(title, [Item])]; EMPTY: (title, text, icon) for a page with nothing."""
    EMPTY = ("Nothing here yet", None, "folder-open-symbolic")
    takes_files = False
    kind = ROWS

    def __init__(self, window, title, subtitle=None, actions=(), top=None):
        super().__init__(title, subtitle=subtitle, actions=actions, top=top, on_refresh=self.reload)
        self.files, self.shared = window, window.shared
        self.folder = None
        self.choosing = False
        self.plain = (title, subtitle, list(actions))
        self.cancel = None
        self.sections = []
        self.loaded = False
        self.longs = None
        self.new_list()
        self.on_shown = self.reload
        self.on_left = self.left

    def new_list(self):
        """Rows, photos or tiles, as `kind` says."""
        self.clear()
        self.longs = LongList(self.scroller, self.describe, self.tapped, self.held, self.menu, kind=self.kind)
        self.add(self.longs)

    def left(self):
        if self.cancel is not None:
            self.cancel.set()

    # -- what is in it
    def gather(self, cancel):
        raise NotImplementedError

    def reload(self, quiet=False):
        """Look again. QUIET: what is there stays until the new list is ready."""
        if self.cancel is not None:
            self.cancel.set()
        cancel = self.cancel = threading.Event()
        if not self.loaded:
            self.set_state("loading")

        def work():
            try:
                return self.gather(cancel), None
            except OSError as e:
                return None, e

        def done(found):
            if cancel.is_set():
                return
            sections, error = found
            if self.scroller.refreshing:
                self.refreshed()
            if error is not None:
                self.failed(error)
                return
            self.show_sections(sections)
        if self.loaded:
            kiteui.run_async(work, done)
            return
        # A folder is mostly read within a few ms: then the page comes with what is in it, not empty for one frame.
        found, ready = [], threading.Event()

        def first():
            found.append(work())
            ready.set()
            GLib.idle_add(late)

        def late():
            if found:
                done(found.pop())
            return False
        threading.Thread(target=first, daemon=True).start()
        if ready.wait(FIRST_WAIT):
            late()

    def show_sections(self, sections):
        self.loaded = True
        kept = {i.path for i in self.longs.selected}
        self.sections = sections
        self.longs.set_sections(sections)
        if self.choosing:
            self.longs.selected = {i for i in self.longs.items() if i.path in kept}
            self._choice_words()
        if not self.longs.sections:
            title, text, icon = self.EMPTY
            self.set_state("empty", title, text, icon, self.empty_button())
        else:
            self.set_state("ready")
        self.files.feet()

    def empty_button(self):
        return None

    def failed(self, error):
        gone = isinstance(error, (FileNotFoundError, NotADirectoryError))
        self.loaded = False
        self.set_state("failed", "It is no longer there" if gone else "Could not open it",
                       "It was moved, deleted, or the storage it is on was taken out." if gone else engine._message(error),
                       button=("Go back", self.files.back) if self.files.kite_phone.depth() > 1 else ("Try again", self.reload))

    def can_write(self):
        return bool(self.folder) and os.access(self.folder, os.W_OK)

    # -- one row
    def describe(self, item):
        shared_, size = self.shared, metrics.PICTURE
        picture, full = None, False
        if item.is_picture and not item.is_dir and item.trashed is None:
            side = size if self.kind == ROWS else 112
            picture = shared_.pics.get((item.path, item.mtime, side), lambda: square(item.path, side * shared_.scale),
                                       lambda _k: self.longs.update(item), lambda _k: item in self.longs.near)
            full = picture is not None or self.kind == PHOTOS
        count = icon = None
        if item.is_dir:
            fact = shared_.facts.get((item.path, item.mtime), lambda: about(item.path),
                                     lambda _k: self.longs.update(item), lambda _k: item in self.longs.near)
            count, icon = fact if fact else (None, None)
        if picture is None and not full:
            special = self.files_icon(item)
            picture = icon_surface(icon or special or item.gicon(), size if self.kind == ROWS else metrics.TILE, shared_.scale)
        faint = item.hidden or (self.files.carried is not None and self.files.carried[0] == "move" and
                                item.path in self.files.carried[1])
        return Look(names.ltr_name(item.name), data.second_line(item, count) if self.kind == ROWS else "", picture, full,
                    faint=faint)

    _special = None

    @classmethod
    def files_icon(cls, item):
        """The person's own folders look as they do everywhere in KiteOS."""
        if not item.is_dir:
            return None
        if ListPage._special is None:
            ListPage._special = {path: Gio.ThemedIcon.new_with_default_fallbacks(data.FOLDER_ICONS[key])
                                 for key, _label, path in sidebar.user_dirs()}
            pictures = next((p for k, _l, p in sidebar.user_dirs() if k == "PICTURES"), data.HOME)
            for name, icon in (("Camera", "folder-camera"), ("Screenshots", "folder-screenshots")):
                ListPage._special[os.path.join(pictures, name)] = Gio.ThemedIcon.new(icon)
        return ListPage._special.get(item.path)

    # -- taps
    def tapped(self, item):
        if self.choosing:
            self.longs.toggle(item)
            self._choice_words()
        else:
            self.open_item(item)

    def open_item(self, item):
        self.files.open_item(item)

    def held(self, item):
        if self.choosing:
            self.tapped(item)
        else:
            self.choose(True, item)

    def paths(self):
        """The chosen ones, in the order of the page."""
        return [i.path for i in self.longs.items() if i in self.longs.selected]

    def chosen(self):
        return [i for i in self.longs.items() if i in self.longs.selected]

    def choose(self, on, *first):
        self.choosing = self.quiet_back = on
        self.longs.set_selecting(on, first)
        for child in self.actions.get_children():
            self.actions.remove(child)
        if on:
            self.add_action(km.IconButton("edit-select-all-symbolic", "Choose all", self._all))
            self.add_action(km.IconButton("window-close-symbolic", "Stop choosing", lambda: self.choose(False)))
            self._choice_words()
        else:
            for action in self.plain[2]:
                self.add_action(action)
            self.set_title(self.plain[0])
            self.set_subtitle(self.plain[1])
            self.foot_bar("choose", None)
            self.tools = None
        self.files.kite_phone.pages_changed()
        self.files.feet()

    def _all(self):
        self.longs.select_all(len(self.longs.selected) < len(self.longs.items()))
        self._choice_words()

    tools = None

    def _choice_words(self):
        chosen = self.chosen()
        self.set_title("%d chosen" % len(chosen) if chosen else "Choose files")
        size = sum(i.size for i in chosen if not i.is_dir)
        self.set_subtitle(names.format_size(size) if size and not any(i.is_dir for i in chosen) else "")
        if self.tools is None:
            self.tools = ToolBar(self.choice_tools())
            self.foot_bar("choose", self.tools)
        self.tools.set_sensitive(bool(chosen))

    def choice_tools(self):
        files = self.files
        return [("send-to-symbolic", "Share", lambda: share.files(files, self.paths())),
                ("edit-copy-symbolic", "Copy", lambda: files.carry("copy", self.paths())),
                ("folder-move-symbolic", "Move", lambda: files.carry("move", self.paths())),
                ("edit-delete-symbolic", "Delete", lambda: files.to_trash(self.paths())),
                ("view-more-symbolic", "More", self.more_choice)]

    def more_choice(self):
        chosen = self.chosen()
        if len(chosen) == 1:
            self.menu(chosen[0], several=False)
            return
        paths = [i.path for i in chosen]
        km.ActionSheet(self.files, "%d chosen" % len(chosen), [
            ("package-x-generic-symbolic", "Make an archive", lambda: self.files.compress(paths)),
            ("dialog-information-symbolic", "Details", lambda: self.files.pushed(DetailsPage(self.files, chosen)))]).open()

    # -- the menu of one thing
    def menu(self, item, several=True):
        files = self.files
        first = []
        if item.kind == "application/octet-stream":
            item._kind = launch.type_of(item.path)
        if not item.is_dir:
            first += [("document-open-symbolic", "Open with", lambda: launch.open_with([item.path], files, item.kind)),
                      ("send-to-symbolic", "Share", lambda: share.files(files, [item.path]))]
            if archive.is_archive(item.name, item.kind) and archive.available():
                first.append(("package-x-generic-symbolic", "Unpack here", lambda: files.extract(item.path)))
        else:
            kept = any(u == names.path_to_uri(item.path) for u, _n in sidebar.read_bookmarks())
            first.append(("view-pin-symbolic", "Take off Home" if kept else "Keep on Home", lambda: self.keep(item, not kept)))
        if several:
            first.append(("object-select-symbolic", "Choose", lambda: self.choose(True, item)))
        actions = [*first, None,
                   ("edit-copy-symbolic", "Copy", lambda: files.carry("copy", [item.path])),
                   ("folder-move-symbolic", "Move", lambda: files.carry("move", [item.path])),
                   ("edit-rename-symbolic", "Rename", lambda: files.rename(item)),
                   ("package-x-generic-symbolic", "Make an archive", lambda: files.compress([item.path])), None,
                   ("dialog-information-symbolic", "Details", lambda: files.pushed(DetailsPage(files, [item]))),
                   ("edit-delete-symbolic", "Move to the trash", lambda: files.to_trash([item.path]))]
        km.ActionSheet(files, item.name, actions).open()

    def keep(self, item, on):
        if on:
            sidebar.add_bookmark(item.path)
            self.files.snack("“%s” is on Home now" % item.name)
        else:
            sidebar.remove_bookmark(names.path_to_uri(item.path))
            self.files.snack("Taken off Home")
        self.files.changed("")


def square(path, side):
    """A thumbnail of at least SIDE pixels both ways, from the shared cache."""
    pix = thumbs.load(path, min(512, side * 4 // 3 if side < 200 else side))
    return pix


def about(folder):
    """(how many things are in FOLDER, the icon it was given or None)."""
    icon = None
    if "/gvfs/" not in folder:
        try:
            info = Gio.File.new_for_path(folder).query_info("metadata::custom-icon,metadata::custom-icon-name",
                                                            Gio.FileQueryInfoFlags.NONE, None)
            icon = kiteui.custom_folder_icon(info)
        except GLib.Error:
            pass
    return data.count_in(folder), icon


class FolderPage(ListPage):
    takes_files = True
    EMPTY = ("This folder is empty", "Move or copy something here, or make a folder in it.", "folder-open-symbolic")

    def __init__(self, window, folder, select=None, title=None, subtitle=None, top=None):
        self.kind = TILES if window.shared.settings["grid"] else ROWS
        where = window.shared.drives.names()
        parent = os.path.dirname(folder.rstrip("/"))
        inside = folder.rstrip("/") not in [p.rstrip("/") for p, _n in where] and folder != data.HOME
        super().__init__(window, title or data.where(folder, where),
                         subtitle or (data.where(parent, where) if inside and parent else None),
                         [km.IconButton("edit-find-symbolic", "Search", self.search),
                          km.IconButton("view-more-symbolic", "More", self.more)], top)
        self.folder = folder
        self.select = select
        self.monitor = None
        self.timer = 0
        self.connect("map", lambda *_: self.stale and self.reload(quiet=True))

    def gather(self, cancel):
        s = self.shared.settings
        folders, files = data.arrange(data.scan(self.folder, cancel), s["sort"], s["descending"], s["hidden"])
        return [(None, folders), ("Files" if folders else None, files)]

    def show_sections(self, sections):
        super().show_sections(sections)
        self.stale = False
        if self.monitor is None:
            try:
                self.monitor = Gio.File.new_for_path(self.folder).monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, None)
                self.monitor.connect("changed", self._seen)
            except GLib.Error:
                self.monitor = False            # a network folder that tells nothing: pull down to look again
        if self.select:
            wanted, self.select = set(self.select), None
            item = next((i for i in self.longs.items() if i.path in wanted), None)
            if item is not None:
                GLib.idle_add(lambda: self.longs.reveal(item) and self.choose(True, item) and False)

    def _seen(self, *_):
        if not self.timer:                      # a copy of 1,000 files here: once, when it is quiet
            self.timer = GLib.timeout_add(400, self._look)

    def _look(self):
        self.timer = 0
        if self.get_mapped():
            self.reload(quiet=True)
        else:
            self.stale = True
        return False

    stale = False

    def left(self):
        super().left()
        if self.monitor:
            self.monitor.cancel()
        if self.timer:
            GLib.source_remove(self.timer)

    def empty_button(self):
        return ("New folder", lambda: self.files.new_folder(self.folder)) if self.can_write() else None

    def search(self):
        self.files.pushed(SearchPage(self.files, self.folder, self.plain[0]))

    # -- the page's own menu
    def more(self):
        self.files.app.clipboard.read(self._more)

    def _more(self, op, paths):
        s = self.shared.settings
        sheet = km.Sheet(self.files, self.plain[0])

        def do(callback):
            sheet.close()
            GLib.idle_add(lambda: callback() and False)

        def row(icon, words, callback, on=True):
            made = km.Row(words, icon=icon, chevron=False, on_activate=lambda: do(callback))
            made.set_sensitive(on)
            return made
        can = self.can_write()
        card = km.Card(row("folder-new-symbolic", "New folder", lambda: self.files.new_folder(self.folder), can))
        if paths and self.files.carried is None:
            card.add_row(row("edit-paste-symbolic", "Paste %s" % jobs.items(paths),
                             lambda: self.files.transfer("move" if op == "cut" else "copy", paths, self.folder), can))
        card.add_row(row("object-select-symbolic", "Choose files", lambda: self.choose(True), bool(self.longs.sections)))
        card.add_row(row("dialog-information-symbolic", "Details",
                         lambda: self.files.pushed(DetailsPage(self.files, [data.item_of(self.folder)]))))
        card.add_row(row("utilities-terminal-symbolic", "Open in Terminal", lambda: launch.terminal_in(self.folder, self.files)))
        sheet.add(card, km.Section("Sort by"))
        order = [None]

        def sort(key):
            self.set_view(sort=key, descending=key in ("date", "size"))
            order[0].destroy()
            order[0] = direction()
        by = km.Segmented(SORTS, sort, s["sort"], name="Sort by")

        def direction():
            made = km.Segmented([(False, ORDERS[s["sort"]][0]), (True, ORDERS[s["sort"]][1])],
                                lambda down: self.set_view(descending=down), s["descending"], name="Order")
            both.pack_start(made, False, False, 0)
            made.show_all()
            return made
        both = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=space.HEAD_GAP)
        both.pack_start(by, False, False, 0)
        sheet.add(both)
        order[0] = direction()
        sheet.add(km.Section("Show as"),
                  km.Segmented([(False, "List"), (True, "Pictures")], lambda on: self.set_view(grid=on), s["grid"], name="Show as"),
                  km.Card(km.SwitchRow("Hidden files", active=s["hidden"], on_change=lambda on: self.set_view(hidden=on))))
        sheet.open()

    def set_view(self, **changed):
        self.shared.save(**changed)
        if "grid" in changed:
            self.kind = self.longs.kind = TILES if changed["grid"] else ROWS
            self.new_list()
        for page in self.files.every_page():
            if isinstance(page, FolderPage):
                page.reload(quiet=True)


class BrowsePage(FolderPage):
    """Browse's first page: everything on the phone, with short ways to what
    people look for most."""
    turning = False                         # the list that is there is of the place before

    def __init__(self, window):
        self.source = "all"
        self.chips = None
        self.holder = Gtk.Box()
        self.holder.kite_bleeds = True          # the chips bring their own margins
        super().__init__(window, data.HOME, title="Phone storage", top=self.holder)
        self._make_chips()

    def _make_chips(self):
        items = [("all", "All"), ("recent", "Recent"), ("photos", "Photos"), ("downloads", "Downloads")]
        self.cards = {}
        for n, drive in enumerate(d for d in self.shared.drives.storage() if d.kind != drives.PHONE):
            self.cards["card%d" % n] = drive
            items.append(("card%d" % n, drive.name))
        if self.chips is not None:
            self.chips.destroy()
        if self.source not in [i for i, _w in items]:
            self.source = "all"
            GLib.idle_add(lambda: self.reload() and False)
        self.chips = km.Chips(items, self.show_source, self.source, name="Places")
        self.holder.pack_start(self.chips, True, True, 0)
        self.chips.show()

    def drives_changed(self):
        self._make_chips()

    def show_source(self, source):
        if source in self.cards:                # a card is a storage of its own: its page
            drive = self.cards[source]
            self.chips.set_active_id(self.source)
            self.shared.drives.open(drive, self.files, lambda path: self.files.pushed(FolderPage(self.files, path)))
            return
        self.source = source
        self.chips.set_active_id(source)
        if self.choosing:
            self.choose(False)
        kind = PHOTOS if source == "photos" else TILES if self.shared.settings["grid"] and source != "recent" else ROWS
        self.folder = {"all": data.HOME, "downloads": self._dir("DOWNLOAD"), "photos": None, "recent": None}[source]
        self.takes_files = self.folder is not None
        self.EMPTY = {"recent": ("Nothing recent", "Files you open in your apps show up here.", "document-open-recent-symbolic"),
                      "photos": ("No photos yet", "What you take with Camera shows up here.", "camera-photo-symbolic"),
                      "downloads": ("No downloads yet", "What you save from the browser goes here.",
                                    "folder-download-symbolic")}.get(source, FolderPage.EMPTY)
        self.kind = kind
        # What is there stays until the other place has been read: the page was empty for a moment each time
        self.turning = self.loaded and self.state is None and bool(self.longs.sections)
        if self.turning:
            GLib.timeout_add(400, self._slow, source)
        else:
            self._turn()
        if self.monitor:
            self.monitor.cancel()
        self.monitor = False if self.folder is None else None
        self.reload()

    def _turn(self):
        self.turning = self.loaded = False
        self.new_list()
        self.to_top()

    def _slow(self, source):
        if self.turning and self.source == source:
            self._turn()
            self.set_state("loading")
        return False

    def show_sections(self, sections):
        if self.turning:
            self.files.kite_phone.motion.page("replace")
            self._turn()
        super().show_sections(sections)

    @staticmethod
    def _dir(key):
        return next((p for k, _l, p in sidebar.user_dirs() if k == key), data.HOME)

    def gather(self, cancel):
        if self.source == "recent":
            manager = Gtk.RecentManager.get_default()
            return [(None, data.recent([(i.get_uri(), i.get_modified()) for i in manager.get_items()]))]
        if self.source == "photos":
            return data.by_month(data.pictures_below(self._dir("PICTURES"), cancel))
        return super().gather(cancel)

    def more(self):
        if self.folder is None:
            km.ActionSheet(self.files, "Recent" if self.source == "recent" else "Photos", [
                ("object-select-symbolic", "Choose files", lambda: self.choose(True),
                 None if self.longs.sections else "off")]).open()
        else:
            super().more()

    def search(self):
        self.files.pushed(SearchPage(self.files, data.HOME, "Phone storage"))

    def failed(self, error):
        self.turning = False
        super().failed(error)
        self.set_state("failed", "Could not open it", engine._message(error), button=("Try again", self.reload))


class SearchPage(ListPage):
    EMPTY = ("Nothing found", "No file or folder here has these words in its name.", "edit-find-symbolic")

    def __init__(self, window, folder, name):
        self.query = ""
        self.field = km.SearchField("Search %s" % name, self._typed)
        super().__init__(window, "Search", top=self.field)
        self.root = folder
        self.set_state("empty", "Search %s" % name, "In this folder and all folders inside it.", "edit-find-symbolic")
        self.field.connect("stop-search", lambda *_: window.back())
        self.on_shown = lambda: self.field.grab_focus()         # the page is for typing: the keyboard comes with it

    def _typed(self, text):
        text = text.strip()
        if text != self.query:
            self.query = text
            if text:
                self.loaded = False
                self.reload()

    def gather(self, cancel):
        from kitefiles import places, search
        found = []
        for paths in search.walk(self.root, self.query, cancel, skip=places.system_pseudo(), limit=2000):
            for path in paths:
                item = data.item_of(path)
                if item is not None:
                    parent = os.path.relpath(os.path.dirname(path), self.root)
                    item.note = " · ".join(p for p in ("" if parent == "." else parent.replace("/", " › "),
                                                       data.day(item.mtime)) if p)
                    found.append(item)
        folders = [i for i in found if i.is_dir]
        files = [i for i in found if not i.is_dir]
        return [("Folders" if files else None, folders), ("Files" if folders else None, files)]


class TrashPage(ListPage):
    EMPTY = ("The trash is empty", "What you delete stays here until you empty it.", "user-trash-symbolic")

    def __init__(self, window):
        self.all_gone = km.TextButton("Empty", self.empty)
        self.all_gone.set_size_request(metrics.EDGE, metrics.EDGE)      # it stands in a corner
        super().__init__(window, "Trash", actions=[self.all_gone])
        self.all_gone.set_no_show_all(True)
        self.longs.on_more = self.menu

    def gather(self, cancel):
        return [(None, data.trash_items())]

    def show_sections(self, sections):
        super().show_sections(sections)
        self.all_gone.set_visible(bool(self.longs.sections))

    def open_item(self, item):
        self.menu(item)

    def menu(self, item, several=True):
        km.ActionSheet(self.files, item.name, [
            ("edit-undo-symbolic", "Put back", lambda: self.restore([item])),
            ("object-select-symbolic", "Choose", lambda: self.choose(True, item)), None,
            ("edit-delete-symbolic", "Delete for good", lambda: self.delete([item]), "danger")],
            text="Was in %s" % data.where(os.path.dirname(item.trashed.original), self.shared.drives.names())).open()

    def choice_tools(self):
        return [("edit-undo-symbolic", "Put back", lambda: self.restore(self.chosen())),
                ("edit-delete-symbolic", "Delete", lambda: self.delete(self.chosen()))]

    def restore(self, items):
        self.files.stop_choosing()

        def work(job):
            result = engine.Result()
            for item in items:
                if job.cancel.is_set():
                    result.cancelled = True
                    break
                try:
                    result.created.append(trash.restore(item.trashed))
                except OSError as e:
                    result.failed.append((item.name, engine._message(e)))
            return result

        def done(result, _error):
            if result is not None and result.created:
                self.files.snack("Put back %s" % jobs.items(result.created))
            self.files.changed()
        self.files.jobs.start("Putting back %s" % jobs.items([i.name for i in items]), "edit-undo-symbolic", "restore",
                              work, done=done)

    def delete(self, items):
        if not km.confirm(self.files, "Delete %s for good?" % jobs.items([i.name for i in items]),
                          "This cannot be undone.", ok="Delete", danger=True):
            return
        self.files.stop_choosing()

        def work(job):
            for item in items:
                if job.cancel.is_set():
                    break
                trash.delete(item.trashed, job.cancel)
        self.files.jobs.start("Deleting %s" % jobs.items([i.name for i in items]), "edit-delete-symbolic", "delete", work,
                              done=lambda _r, _e: self.files.changed())

    def empty(self):
        if not self.longs.sections:
            return
        n = len(self.longs.items())
        if km.confirm(self.files, "Empty the trash?", "%s will be deleted for good. This cannot be undone." %
                      plural(n, "item"), ok="Empty", danger=True):
            self.files.jobs.start("Emptying the trash", "user-trash-symbolic", "empty the trash",
                                  lambda job: trash.empty(cancel=job.cancel), done=lambda _r, _e: self.files.changed())


class ArchivePage(km.Page):
    """What is in an archive, before it is unpacked."""

    def __init__(self, window, item):
        super().__init__(item.name, subtitle="Archive", foot=km.BigButton("Unpack here", lambda: self.unpack()))
        self.files, self.item = window, item
        self.on_shown = self.look
        self.set_state("loading")

    def unpack(self):
        self.files.pop()
        self.files.extract(self.item.path)

    def look(self):
        def done(details):
            files, folders, size = archive.summary(details)
            self.add(km.Card(km.Row("Inside", attrs.contains_words(files, folders)),
                             km.Row("Needs", names.format_size(size))))
            shown = archive.build_tree(details)
            card = km.Card()
            for node in shown[:200]:
                card.add_row(km.Row(node["name"], names.format_size(node["size"]), icon_size=32,
                                    icon=Gtk.Image.new_from_surface(icon_surface(
                                        Gio.ThemedIcon.new("folder") if node["dir"] else Gio.content_type_get_icon(
                                            Gio.content_type_guess(node["name"], None)[0]), 32))))
            self.add(card)
            self.set_state("ready")
        kiteui.run_async(lambda: archive.list_details(self.item.path), done,
                         lambda e: self.set_state("failed", "This archive cannot be read", str(e)))


class DetailsPage(km.Page):
    """What a file is, where, how large; and the few things to change there."""

    def __init__(self, window, items):
        items = [i for i in items if i is not None]
        super().__init__("Details")
        self.files, self.items = window, items
        self.cancel = threading.Event()
        self.on_left = self.cancel.set
        self.on_shown = self.look
        if len(items) != 1:
            self.size_row = km.Row("Size", "Counting…")
            self.add(km.Card(km.Row("Chosen", plural(len(items), "item")), self.size_row))
            return
        item = items[0]
        special = ListPage.files_icon(item)
        head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=space.CARD_GAP)
        head.pack_start(Gtk.Image.new_from_surface(icon_surface(special or item.gicon(), metrics.TILE)), False, False, 0)
        words = km.Label(item.name, lines=4, xalign=0.5, use="head")
        words.set_justify(Gtk.Justification.CENTER)
        head.pack_start(words, False, False, 0)
        self.add(head)
        self.size_row = km.Row("Size", "Counting…" if item.is_dir else names.format_bytes_exact(item.size))
        where = os.path.dirname(item.path.rstrip("/")) or "/"
        card = km.Card(km.Row("Kind", "Folder" if item.is_dir else item.type_name or "File"), self.size_row,
                       km.Row("Place", where.replace(data.HOME, "Phone storage", 1).replace("/", " › ").strip(" ›") or "/",
                              lines=3),
                       km.Row("Changed", names.format_date_long(item.mtime)))
        self.add(card)
        self.more = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.add(self.more)
        try:
            mode = os.stat(item.path).st_mode
        except OSError:
            return
        mine = os.access(where, os.W_OK)
        self.guard = km.SwitchRow("Protected", "It cannot be changed until this is off", active=attrs.read_only(mode),
                                  on_change=self.protect)
        self.hide = km.SwitchRow("Hidden", active=attrs.is_hidden(item.path), on_change=self.set_hidden)
        self.hide.set_sensitive(mine and not attrs.hidden_by_name(os.path.basename(item.path)))
        self.add(km.Card(self.guard, self.hide) if not item.is_dir else km.Card(self.hide))

    def look(self):
        paths = [i.path for i in self.items]
        if len(paths) != 1 or self.items[0].is_dir:
            def counted(found):
                files, folders, size, _disk = found
                if not self.cancel.is_set():
                    self.size_row.set_subtitle("%s, %s" % (names.format_size(size), attrs.contains_words(
                        files, max(0, folders - (1 if len(paths) == 1 else 0)))))
            kiteui.run_async(lambda: attrs.tree_stats(paths, self.cancel), counted)
            return
        from kitefiles import mediainfo

        def found(sections):
            if self.cancel.is_set():
                return
            column = Column(margin=0)
            for title, rows in sections:
                if any(label == "Dimensions" for label, _text in rows):         # it says both of these
                    rows = [r for r in rows if r[0] not in ("Width", "Height")]
                column.put(km.Section(title), km.Card(*(km.Row(label, value=str(text)) for label, text in rows[:12])))
            self.more.pack_start(column, False, False, 0)
            self.more.show_all()
        kiteui.run_async(lambda: mediainfo.read(paths[0], self.items[0].kind), found)

    refused = False

    def protect(self, on):
        if self.refused:                        # the switch goes back to what is true
            return
        failed = attrs.change_modes(self.items[0].path, lambda mode, _dir: attrs.set_read_only(mode, on))
        try:                                    # (a card says yes and keeps nothing)
            failed = failed or attrs.read_only(os.stat(self.items[0].path).st_mode) != on
        except OSError:
            failed = True
        if failed:
            self._back(self.guard, not on)
            km.message(self.files, "This cannot be changed here", "The storage it is on does not keep such marks, or the "
                                                                 "file belongs to somebody else.")

    def _back(self, row, state):
        self.refused = True
        row.switch.set_active(state)
        self.refused = False

    def set_hidden(self, on):
        if self.refused:
            return
        try:
            attrs.set_hidden(self.items[0].path, on)
        except OSError as e:
            self._back(self.hide, not on)
            km.message(self.files, "Could not hide it", engine._message(e))
        self.files.changed(os.path.dirname(self.items[0].path))


# ------------------------------------------------------- Home, Shares --
class HomePage(FootPage):
    def __init__(self, window):
        super().__init__("Files", actions=[km.IconButton("edit-find-symbolic", "Search", self.search)])
        self.files, self.shared = window, window.shared
        self.on_shown = self.refresh
        self.refresh()

    def search(self):
        self.files.pushed(SearchPage(self.files, data.HOME, "Phone storage"))

    def drives_changed(self):
        self.refresh()

    def refresh(self):
        self.clear()
        for entry in journal.interrupted(away=True):
            self.add(self._unfinished(entry))
        card = km.Card()
        for drive in self.shared.drives.storage():
            card.add_row(self._drive(drive))
        self.add(card, km.Section("Folders"))
        tiles = []
        for key, label, path in sidebar.user_dirs():
            if key != "DESKTOP":
                tiles.append(Tile(data.FOLDER_ICONS[key], label, lambda p=path: self.open(p)))
        for uri, label in sidebar.read_bookmarks():
            path = names.uri_to_path(uri)
            if path and os.path.isdir(path):
                tiles.append(Tile(ListPage.files_icon(data.Item(path, is_dir=True)) or "folder", label,
                                  lambda p=path: self.open(p)))
        if tiles:
            self.add(grid(tiles))
        manager = Gtk.RecentManager.get_default()
        recent = data.recent([(i.get_uri(), i.get_modified()) for i in manager.get_items()], limit=4)
        if recent:
            card = km.Card()
            for item in recent:
                card.add_row(km.Row(item.name, item.note, icon=Gtk.Image.new_from_surface(icon_surface(item.gicon(), metrics.PICTURE)),
                                    icon_size=metrics.PICTURE, chevron=False, on_activate=lambda i=item: self.files.open_item(i)))
            card.add_row(km.Row("All recent files", on_activate=self.all_recent))
            self.add(km.Section("Recent"), card)
        thrown = data.trash_count()
        self.add(km.Card(km.Row("Trash", plural(thrown, "item") if thrown else "Empty", icon_size=metrics.PICTURE,
                                icon=Gtk.Image.new_from_surface(icon_surface("user-trash-full" if thrown else "user-trash", metrics.PICTURE)),
                                on_activate=lambda: self.files.pushed(TrashPage(self.files)))))
        self.files.feet() if self.files.shared.window is self.files else None

    def all_recent(self):
        self.files.show_tab("browse")
        self.files.kite_phone.tab_pages["browse"].show_source("recent")

    def open(self, path):
        self.files.pushed(FolderPage(self.files, path))

    def _drive(self, drive):
        room = data.space(drive.path) if drive.path else None
        second = "%s of %s used" % (names.format_size(room[1] - room[0]), names.format_size(room[1])) if room else \
            drive.why or "Not open"
        picture = Gtk.Image.new_from_surface(icon_surface(drive.icon, metrics.PICTURE))

        def go():
            if drive.kind == drives.PHONE:
                self.files.show_tab("browse")
            else:
                self.shared.drives.open(drive, self.files, self.open)
        menu = None if drive.kind == drives.PHONE else lambda: self._drive_menu(drive)
        row = km.Row(drive.name, second, icon=picture, icon_size=metrics.PICTURE, on_activate=go, menu=menu,
                     control=meter(1.0 - room[0] / float(room[1])) if room else None, chevron=False)
        return row

    def _drive_menu(self, drive):
        from kitefiles import drivetools
        actions = [("folder-open-symbolic", "Open", lambda: self.shared.drives.open(drive, self.files, self.open))]
        if drive.ejector is not None:
            actions.append(("media-eject-symbolic", "Take out safely", lambda: self.files.eject(drive)))
        where = getattr(drive.obj, "where", None)
        icons = {"format": "edit-clear-all-symbolic", "format-partition": "edit-clear-all-symbolic",
                 "check": "emblem-default-symbolic", "partitions": "view-list-symbolic", "properties": "document-properties-symbolic"}
        tools = drivetools.actions_for(where) if where else []
        if tools:
            actions.append(None)
        for label, action in tools:
            if action in ("partitions", "properties"):          # for a large screen; the card says what matters here
                continue
            actions.append((icons.get(action), label, lambda a=action: drivetools.act(self.files, a, where),
                            "danger" if action.startswith("format") else None))
        km.ActionSheet(self.files, drive.name, actions).open()

    def _unfinished(self, entry):
        missing = journal.missing(entry)
        verb = "Moving" if entry.op == "move" else "Copying"
        text = "It was interrupted. Everything that was not finished is still where it was."
        if missing:
            text = "%s not there now. Put the card or stick back in to go on." % (
                "“%s” is" % called(entry.dest) if missing == "dest" else "What was being %s is" % jobs.past(entry.op))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=space.HEAD_GAP)
        kiteui.add_class(box, "kite-card", "km-panel")
        box.pack_start(km.Label("%s %s to %s was not finished" % (
            verb, jobs.items(entry.sources), called(entry.dest)), lines=4),
            False, False, 0)
        box.pack_start(km.Label(text, use="second", lines=6), False, False, 0)
        line = Gtk.Box(spacing=space.CARD_GAP, homogeneous=True)

        def leave():
            if journal.take(entry):
                def work():                     # a card with many folders takes its time
                    journal.clean(entry)
                    journal.end(entry.path)
                threading.Thread(target=work, name="files-leave", daemon=True).start()
            self.refresh()

        def go_on():
            if journal.take(entry) and not self.files.transfer(entry.op, journal.left(entry), entry.dest, entry):
                journal.give_back(entry)
            self.refresh()
        line.pack_start(km.BigButton("Leave it", leave, kind="plain"), True, True, 0)
        if not missing:
            line.pack_start(km.BigButton("Go on", go_on), True, True, 0)
        box.pack_start(line, False, False, 0)
        return box


def meter(part):
    bar = km.Meter(part, "%d %% full" % round(part * 100))
    bar.set_hexpand(True)
    bar.set_margin_top(space.HEAD_GAP)
    bar.set_margin_bottom(space.HEAD_GAP)
    return bar


class SharesPage(FootPage):
    """Folders on other computers."""

    def __init__(self, window):
        super().__init__("Shares", actions=[km.IconButton("list-add-symbolic", "Add a network folder", self.add_one)])
        self.files, self.shared = window, window.shared
        self.on_shown = self.refresh
        self.refresh()

    def drives_changed(self):
        self.refresh()

    def refresh(self):
        self.clear()
        found = self.shared.drives.network()
        if not found:
            self.set_state("empty", "No network folders yet",
                           "Open folders that a computer, a NAS or a server at home shares with this phone.",
                           "folder-remote-symbolic", ("Add a folder", self.add_one))
            return
        self.set_state("ready")
        card = km.Card()
        for drive in found:
            card.add_row(km.Row(drive.name, drives.host_of(drive.uri) + (" · Connected" if drive.path else ""),
                                icon=Gtk.Image.new_from_surface(icon_surface(drive.icon, metrics.PICTURE)), icon_size=metrics.PICTURE,
                                on_activate=lambda d=drive: self.shared.drives.open(d, self.files, self.open),
                                menu=lambda d=drive: self.menu(d)))
        self.add(card)

    def open(self, path):
        self.files.pushed(FolderPage(self.files, path))

    def menu(self, drive):
        actions = [("folder-open-symbolic", "Open", lambda: self.shared.drives.open(drive, self.files, self.open))]
        if drive.path:
            actions.append(("network-offline-symbolic", "Disconnect", lambda: self.files.eject(drive)))
        if drive.kept:
            actions += [None, ("list-remove-symbolic", "Take off this list", lambda: self.forget(drive))]
        elif drive.uri:
            actions.append(("view-pin-symbolic", "Keep on this list", lambda: (sidebar.add_network_bookmark(drive.uri),
                                                                              self.refresh())))
        km.ActionSheet(self.files, drive.name, actions).open()

    def forget(self, drive):
        kept = sidebar.read_bookmarks()
        sidebar.remove_bookmark(drive.uri)

        def back():
            sidebar.write_bookmarks(kept)
            self.refresh()
        self.refresh()
        self.files.snack("“%s” is off the list" % drive.name, undo=back)

    def add_one(self):
        self.files.pushed(ConnectPage(self.files))


class ConnectPage(km.Page):
    def __init__(self, window):
        self.button = km.BigButton("Connect", self.go)
        super().__init__("Add a network folder", foot=self.button)
        self.files = window
        self.running = None
        self.field = km.Field("Address", placeholder="\\\\computer\\folder", purpose="url", on_change=self._typed,
                              on_done=lambda _t: self.go())
        self.add(self.field, km.Label("Shared by a Windows computer or a NAS:\n\\\\computer\\folder\n\nOn a server with SSH:\n"
                                      "sftp://computer/folder\n\nIt must be in the same network as this phone.",
                                      use="second", lines=12))
        self.on_shown = self.field.entry.grab_focus
        self.on_left = lambda: self.running and self.running.cancel()
        self.button.set_sensitive(False)

    def _typed(self, text):
        self.field.set_problem("")
        self.button.set_sensitive(bool(text.strip()))

    def go(self):
        text = self.field.get_text().strip()
        if not text or self.running is not None:
            return
        uri = names.network_uri(text)
        if uri is None:
            self.field.set_problem("This is not the address of a network folder. It looks like \\\\computer\\folder.")
            return
        self.button.set_text("Connecting…")
        self.button.set_sensitive(False)

        def over():
            self.running = None
            self.button.set_text("Connect")
            self.button.set_sensitive(True)

        def done(path):
            over()
            self.files.pop()
            self.files.pushed(FolderPage(self.files, path))

        def failed(words):
            over()
            if words:
                self.field.set_problem("Could not connect: %s" % words)
        self.running = self.shared_connect(uri, done, failed)

    def shared_connect(self, uri, done, failed):
        return self.files.shared.drives.connect_to(uri, self.files, done, keep=True, failed=failed)
