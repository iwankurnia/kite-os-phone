"""The files in a container or a volume: folders to go through, a file to look at and change, and to and
from this computer (Docker Desktop's Files tab). FILES is a files.ContainerFiles or files.VolumeFiles.

    FileBrowser(ctx, files, title)    .go(path) .reload()

Nothing is read until somebody goes somewhere, and nothing looks again by itself.
"""
import os
import posixpath
import urllib.parse

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402

from . import containers, engine, files as files_mod, ui_dialog, util  # noqa: E402
from .ui_containers import menu_at, short_path, tag, words  # noqa: E402
from .ui_table import Column, Item, Line, Table, name_cell, set_sub, text_cell  # noqa: E402

ICON = {"folder": "folder-symbolic", "link": "insert-link-symbolic", "file": "text-x-generic-symbolic",
        "other": "application-x-executable-symbolic"}
COLUMNS = (Column("mark", "Note", 80, keep=3), Column("size", "Size", 80, keep=6, right=True),
           Column("mtime", "Changed", containers.when_width(), keep=5), Column("mode", "Rights", 104, keep=2, shown=False),
           Column("owner", "Owner", 110, keep=1, shown=False))
SHOWN = 1500                    # lines of one folder at most: the search finds the others
MARKS = {"added": "accent", "changed": None, "deleted": "warning"}


class FileBrowser(Gtk.Box):
    def __init__(self, ctx, files, title):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.ctx, self.files, self.title = ctx, files, title
        self.path, self.entries, self.turn = "/", [], 0
        self.up = kiteui.round_button("go-up-symbolic", "Up")
        self.up.connect("clicked", lambda _b: self.go(posixpath.dirname(self.path)))
        self.place = ui_dialog.entry("/", mono=True)
        self.place.set_hexpand(True)
        self.place.set_width_chars(12)
        self.place.get_accessible().set_name("Folder")
        self.place.connect("activate", lambda e: self.go(e.get_text()))
        again = kiteui.round_button("view-refresh-symbolic", "Read again")
        again.connect("clicked", lambda _b: (self.files.forget(), self.reload()))
        self.search = kiteui.search_entry("Search here")
        self.search.set_size_request(140, -1)
        self.search.set_width_chars(10)
        self.search.connect("search-changed", lambda _e: self.show_entries())
        self.add_button = kiteui.pill_button("Add", icon="list-add-symbolic")
        self.add_button.connect("clicked", self.on_add)
        line = Gtk.Box(spacing=6)
        line.pack_start(self.up, False, False, 0)
        line.pack_start(self.place, True, True, 0)
        line.pack_start(again, False, False, 0)
        right = Gtk.Box(spacing=6)
        right.pack_start(self.search, True, True, 0)
        right.pack_start(self.add_button, False, False, 0)
        self.pack_start(kiteui.Reflow(line, right, lead_room=300), False, False, 0)
        self.whose = kiteui.label("", "kite-muted", "kite-small", wrap=True)
        self.whose.set_no_show_all(True)
        self.pack_start(self.whose, False, False, 0)
        self.table = Table(COLUMNS, self, "files", checks=False, buttons=(1, 1), pad=2, least=38)
        self.table.on_menu = lambda widget, ident: self.menu(widget, self.of(ident))
        self.table.on_delete = lambda idents: self.delete(self.of(idents[0]))
        self.note = Gtk.Box()
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        body.pack_start(self.table, False, False, 0)
        body.pack_start(self.note, False, False, 0)
        body.set_margin_bottom(12)
        self.scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        kiteui.let_go(self.scroller).add(body)
        self.pack_start(self.scroller, True, True, 0)
        self.drag_dest_set(Gtk.DestDefaults.ALL, [Gtk.TargetEntry.new("text/uri-list", 0, 0)], Gdk.DragAction.COPY)
        self.connect("drag-data-received", self.on_drop)
        self.connect("destroy", lambda _w: self.forget())

    def forget(self):
        self.turn += 1

    # ---- going ----
    def go(self, path, focus=None):
        path = files_mod.clean(path)
        self.turn += 1
        turn = self.turn
        if self.path != path or not self.entries:
            self.say("Reading…" if getattr(self.files, "running", True) else
                     "The container does not run: reading its whole file system once…", busy=True)
        files = self.files

        def done(got):
            entries, place = got
            if turn != self.turn:
                return
            if place is not None:               # what is changed here is changed there
                self.whose.set_text("This is your folder %s on this computer: what you change here changes there." % short_path(place["path"])
                                    if place["kind"] == "bind" else "This is the volume %s: every container that has it sees what you change." % place["source"])
            self.whose.set_visible(place is not None)
            changed = path != self.path
            self.path, self.entries = path, entries
            self.place.set_text(path)
            self.up.set_sensitive(path != "/")
            if changed:
                self.search.set_text("")
                self.scroller.get_vadjustment().set_value(0)
            self.show_entries()
            wanted = self.table.rows.get(focus)
            if wanted is not None:
                wanted.grab_focus()

        def failed(error):
            if turn != self.turn:
                return
            self.place.set_text(self.path)
            if self.entries:
                self.show_entries()
                self.ctx.toast(words(error))
            else:
                self.table.set_rows([])
                self.table.hide()
                self.say(words(error), retry=True)
        self.ctx.run(lambda: (files.list(path), files.where(path)), done, failed)

    def reload(self, focus=None):
        self.go(self.path, focus)

    def say(self, text, busy=False, retry=False):
        for child in self.note.get_children():
            child.destroy()
        if text:
            box = Gtk.Box(spacing=10)
            box.set_margin_top(8)
            if busy:
                spinner = Gtk.Spinner()
                spinner.start()
                box.pack_start(spinner, False, False, 0)
            box.pack_start(kiteui.label(text, "kite-muted", wrap=True), False, False, 0)
            if retry:
                again = kiteui.pill_button("Try again")
                again.connect("clicked", lambda _b: self.reload())
                box.pack_start(again, False, False, 0)
            self.note.pack_start(box, True, True, 0)
        self.note.show_all()

    def show_entries(self):
        text = self.search.get_text().strip().lower()
        found = [e for e in self.entries if text in e["name"].lower()]
        items = [Item(e["path"], (e["kind"], e["size"], e["mtime"], e["mark"], e["mode"], e["owner"], e["target"]),
                      lambda _i, e=e: self.line(e), group=None,
                      sort={"name": (" " if e["kind"] == "folder" else "") + e["name"].lower(), "size": e["size"],
                            "mtime": e["mtime"], "mark": e["mark"] or "~", "mode": e["mode"], "owner": e["owner"]})
                 for e in found[:SHOWN]]
        self.table.set_rows(items)
        self.table.set_visible(bool(items))
        if len(found) > SHOWN:
            self.say("%d more: search for the one you want." % (len(found) - SHOWN))
        elif not found:
            self.say("Nothing here has “%s” in its name." % text if text else "This folder is empty.")
        else:
            self.say("")

    def line(self, e):
        name = name_cell(e["name"].replace("\n", "↵"))
        icon = kiteui.icon_image(ICON[e["kind"]], 16)
        gone = e["mark"] == "deleted"
        cells = {"size": text_cell("" if e["kind"] == "folder" or gone else util.size(e["size"]), right=True),
                 "mtime": text_cell(containers.when_words(e["mtime"]) if e["mtime"] else ""),
                 "mode": text_cell(e["mode"], "kite-mono"), "owner": text_cell(e["owner"]),
                 "mark": tag(e["mark"].capitalize(), *([MARKS[e["mark"]]] if MARKS[e["mark"]] else [])) if e["mark"] else Gtk.Box()}
        save = kiteui.round_button("document-save-symbolic", "Save to this computer…")
        save.set_sensitive(not gone)
        save.connect("clicked", lambda _b: self.save(e))
        more = kiteui.round_button("view-more-symbolic", "More")
        more.set_sensitive(not gone)
        more.connect("clicked", lambda b: self.menu(b, e))
        line = Line(self.table, name, cells, lead=icon, buttons=((save, False), (more, True)))
        if gone:
            kiteui.add_class(line, "kite-machines-gone")
        else:
            line.on_activate = lambda: self.open(e)

        def columns(shown):
            said = ["→ " + e["target"]] if e["target"] else []
            if "size" not in shown and e["kind"] == "file":
                said.append(util.size(e["size"]))
            if "mark" not in shown and e["mark"]:
                said.append(e["mark"])
            set_sub(name, " · ".join(said))
        line.on_columns = columns
        columns({"size", "mark"})
        return line

    def of(self, path):
        return next((e for e in self.entries if e["path"] == path), None)

    # ---- one of them ----
    def open(self, e):
        if e["kind"] == "folder":
            self.go(e["path"])
        elif e["kind"] == "link":               # to a folder or to a file: the engine knows
            target = files_mod.clean(posixpath.join(self.path, e["target"]))
            files = self.files

            def look():
                try:
                    return files.list(target) is not None
                except engine.EngineError:
                    return False
            self.ctx.run(look, lambda folder: self.go(target) if folder else self.view(e), lambda _x: self.view(e))
        elif e["kind"] == "file":
            self.view(e)
        else:
            self.ctx.toast("%s is a device or a socket: there is nothing to show." % e["name"])

    def menu(self, widget, e):
        if e is None or e["mark"] == "deleted":
            return
        menu_at(widget, [
            ("Open", lambda: self.open(e), e["kind"] != "other", ICON[e["kind"]]),
            ("Save to this computer…", lambda: self.save(e), e["kind"] != "other", "document-save-symbolic"),
            ("Copy its path", lambda: self.copy(e["path"]), True, "edit-copy-symbolic"),
            None,
            ("Delete…" if self.files.can_delete else "Delete (while it runs)", lambda: self.delete(e), self.files.can_delete,
             "user-trash-symbolic")])

    def copy(self, text):
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(text, -1)
        self.ctx.toast("Copied")

    def view(self, e):
        files = self.files
        self.ctx.run(lambda: files.read(e["path"]), lambda got: Viewer(self, e, *got).present(), lambda x: self.ctx.toast(words(x)))

    def save(self, e):
        chosen = ui_dialog.choose(self.ctx, "Save %s to a folder" % e["name"], folders=True, ok="Save here")
        if chosen:
            files = self.files
            ui_dialog.job(self.ctx, "Saving %s" % e["name"], lambda _say, box: files.save(e["path"], chosen[0], box),
                          lambda path: self.ctx.toast("Saved %s" % os.path.basename(path), "Show", lambda: self.ctx.open_uri(
                              GLib.filename_to_uri(chosen[0], None))))

    def delete(self, e):
        if e is None or e["mark"] == "deleted":
            return
        if not self.files.can_delete:
            self.ctx.toast("Start the container to delete files in it.")
            return
        files = self.files

        def ask(place):
            self.asking = False
            what = "The folder and everything in it" if e["kind"] == "folder" else "The file"
            if place is None:
                text = "%s is deleted for good, in %s." % (what, self.title)
            elif place["kind"] == "bind":
                text = "%s is deleted for good on this computer, not only in the container: it is your own %s." % (what, short_path(place["path"]))
            else:
                text = "%s is deleted for good in the volume %s, for every container that uses it." % (what, place["source"])
            if kiteui.confirm(self.ctx.window, "Delete %s?" % e["name"], text, ok="Delete", destructive=True):
                self.ctx.run(lambda: files.delete(e["path"]), lambda _r: (self.ctx.toast("Deleted %s" % e["name"]), self.reload()),
                             lambda x: (self.ctx.toast(words(x)), self.reload()))

        def look():
            files._guard(e["path"])             # refused before it is asked
            return files.where(e["path"])
        if getattr(self, "asking", False):      # pressed twice: asked once
            return
        self.asking = True
        self.ctx.run(look, ask, lambda x: (setattr(self, "asking", False), self.ctx.toast(words(x))))

    # ---- into it ----
    def on_add(self, button):
        menu_at(button, [
            ("Files from this computer…", lambda: self.put(ui_dialog.choose(self.ctx, "Copy files to %s" % self.path, many=True, ok="Copy")),
             True, "text-x-generic-symbolic"),
            ("A folder from this computer…", lambda: self.put(ui_dialog.choose(self.ctx, "Copy a folder to %s" % self.path, folders=True, ok="Copy")),
             True, "folder-symbolic"),
            None,
            ("New folder…", self.new_folder, True, "folder-new-symbolic"),
            ("New file…", self.new_file, True, "document-new-symbolic")])

    def on_drop(self, _widget, _context, _x, _y, data, _info, _time):
        self.put([urllib.parse.unquote(urllib.parse.urlsplit(u).path) for u in data.get_uris() or [] if u.startswith("file://")])

    def put(self, paths):
        if not paths:
            return
        here = {e["name"] for e in self.entries if e["mark"] != "deleted"}
        same = [os.path.basename(p) for p in paths if os.path.basename(p) in here]
        if same and not kiteui.confirm(self.ctx.window, "Replace %s?" % (same[0] if len(same) == 1 else "%d files" % len(same)),
                                       "There is one of that name in %s already." % self.path, ok="Replace", destructive=True):
            return
        files, folder = self.files, self.path
        ui_dialog.job(self.ctx, "Copying to %s" % folder, lambda _say, box: files.put(paths, folder, box),
                      lambda _r: (self.ctx.toast("Copied %s" % (os.path.basename(paths[0]) if len(paths) == 1 else util.plural(len(paths), "file"))),
                                  self.reload(posixpath.join(folder, os.path.basename(paths[0])))))

    def new_name(self, title, ok):
        name = kiteui.ask_text(self.ctx.window, title, ok=ok)
        name = (name or "").strip()
        if not name:
            return None
        if "/" in name or name in (".", ".."):
            self.ctx.toast("A name has no / in it.")
            return None
        if any(e["name"] == name and e["mark"] != "deleted" for e in self.entries):
            self.ctx.toast("There is a %s here already." % name)
            return None
        return posixpath.join(self.path, name)

    def new_folder(self):
        path = self.new_name("New folder in %s" % self.path, "Create")
        if path:
            files = self.files
            self.ctx.run(lambda: files.make_folder(path), lambda _r: self.reload(path), lambda x: self.ctx.toast(words(x)))

    def new_file(self):
        path = self.new_name("New file in %s" % self.path, "Create")
        if path:
            files = self.files
            self.ctx.run(lambda: files.write(path, b""), lambda _r: self.reload(path), lambda x: self.ctx.toast(words(x)))


class Viewer(Gtk.Dialog):
    """A file's text, to read and to change. What is not text is said to be so."""

    def __init__(self, browser, e, data, info):
        ctx = browser.ctx
        super().__init__(transient_for=ctx.window, modal=True, destroy_with_parent=True)
        self.browser, self.e, self.info, self.ctx = browser, e, info, ctx
        self.set_default_size(*kiteui.fit_to_screen(760, 560, ctx.window))
        area = self.get_content_area()
        area.set_border_width(0)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for side, room in (("top", 18), ("bottom", 12), ("start", 20), ("end", 20)):
            getattr(box, "set_margin_" + side)(room)
        box.pack_start(kiteui.label(e["name"], "kite-dialog-title", ellipsize=True), False, False, 0)
        box.pack_start(kiteui.label("%s · %s" % (e["path"], util.size(len(data)) or "0 B"), "kite-muted", ellipsize=True), False, False, 0)
        self.view = Gtk.TextView(monospace=True, accepts_tab=True)
        kiteui.add_class(self.view, "kite-mono", "kite-machines-log")
        for side in ("left", "right", "top", "bottom"):
            getattr(self.view, "set_%s_margin" % side)(10)
        text = None
        if b"\0" not in data[:8192]:
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError:
                pass
        self.first = text
        buf = self.view.get_buffer()
        buf.set_text(text if text is not None else "This is not a text file. Save it to this computer to open it.")
        buf.place_cursor(buf.get_start_iter())
        self.view.set_editable(text is not None)
        self.view.get_accessible().set_name(e["name"])
        scroller = Gtk.ScrolledWindow()
        kiteui.lines_field(scroller, self.view)
        scroller.add(self.view)
        box.pack_start(scroller, True, True, 0)
        area.pack_start(box, True, True, 0)
        self.add_button("Close", Gtk.ResponseType.CLOSE)
        self.keep = self.add_button("Save", Gtk.ResponseType.APPLY)
        kiteui.add_class(self.keep, "suggested-action")
        self.keep.set_sensitive(False)
        buf.connect("changed", lambda _b: self.keep.set_sensitive(self.first is not None and self.text() != self.first))
        self.view.connect("key-press-event", self.on_key)
        self.connect("response", self.on_response)
        self.connect("delete-event", lambda *_: True)      # (the response asks first)
        kiteui.dialog_look(self)
        self.show_all()
        self.view.grab_focus()

    def text(self):
        buf = self.view.get_buffer()
        return buf.get_text(buf.get_start_iter(), buf.get_end_iter(), True)

    def on_key(self, _view, event):
        if event.state & Gdk.ModifierType.CONTROL_MASK and Gdk.keyval_to_lower(event.keyval) == Gdk.KEY_s:
            if self.keep.get_sensitive():
                self.response(Gtk.ResponseType.APPLY)
            return True
        return False

    def on_response(self, _dialog, answer):
        if answer != Gtk.ResponseType.APPLY:
            if self.keep.get_sensitive() and not kiteui.confirm(self, "Close without saving?", "What you changed in %s is lost." % self.e["name"],
                                                                ok="Close", destructive=True):
                return
            self.destroy()
            return
        text, files = self.text(), self.browser.files
        self.keep.set_sensitive(False)

        def done(owner_changed):
            self.first = text
            self.keep.set_sensitive(self.text() != text)
            self.ctx.toast("Saved %s%s" % (self.e["name"], ". It belongs to root now: the container was not running."
                                           if owner_changed and not getattr(files, "running", True) else ""))
            self.browser.reload()

        def failed(error):
            self.keep.set_sensitive(True)
            kiteui.message(self, "Could not save %s" % self.e["name"], words(error), error=True)
        self.ctx.run(lambda: files.write(self.e["path"], text.encode("utf-8"), like=self.info), done, failed)
