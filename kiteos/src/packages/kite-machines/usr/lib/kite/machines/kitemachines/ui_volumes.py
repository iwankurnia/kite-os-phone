"""The Volumes page: the engine's volumes with their size and the containers using them, and a page for
each with the files in it (looked at, changed, copied in and out through a helper container of the app's
own: files.VolumeFiles), the containers that have it, and clone, empty, export and import.

A rootless Podman volume lives in the person's home (~/.local/share/containers/storage/volumes/NAME/_data),
so Files opens it too; Docker Engine's are root's.

Battery: the engine's /events stream (volumes and containers) while the page is on screen. Sizes come from
/system/df once per refresh, in a thread. The helper runs while a volume's files are on screen.
"""
import os

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402

from . import containers, engine, files, ui_dialog, util  # noqa: E402
from .ui_containers import BulkBar, EnginePage, menu_at, tag, toolbar  # noqa: E402
from .ui_images import DetailPage, replace, users_card  # noqa: E402
from .ui_table import Column, Item, Line, Table, name_cell, set_sub, text_cell  # noqa: E402

COLUMNS = (Column("project", "Project", 110, keep=1, shown=False), Column("status", "Status", 92, keep=4),
           Column("created", "Created", 118, keep=3), Column("size", "Size", 76, keep=6, right=True))
FILTERS = [("all", "All"), ("used", "In use"), ("unused", "Unused")]
ARCHIVE = ("Archives", ("*.tar", "*.tar.gz", "*.tgz", "*.tar.xz", "*.tar.bz2"))


def users_words(row):
    used = row["used_by"]
    if not used:
        return "Not used by a container"
    return "Used by " + ", ".join(used[:3]) + (" and %d more" % (len(used) - 3) if len(used) > 3 else "")


def volume_line(page, table, row):
    name = name_cell(row["title"])
    created = containers.parse_time(row["created"])
    cells = {"project": text_cell(row["project"] or ""), "size": text_cell(util.size(row["size"]), right=True),
             "status": tag("In use" if row["used_by"] else "Unused", *(["accent"] if row["used_by"] else [])),
             "created": text_cell(util.ago(created) if created else "")}
    browse = kiteui.round_button("folder-symbolic", "Look at its files")
    browse.connect("clicked", lambda _b: page.open_detail(row))
    delete = kiteui.round_button("user-trash-symbolic", "Delete")
    delete.connect("clicked", lambda _b: page.delete_volumes([row]))
    more = kiteui.round_button("view-more-symbolic", "More")
    more.connect("clicked", lambda b: page.row_menu(b, row))
    line = Line(table, name, cells, check=table.new_check(row["title"]), lead=kiteui.icon_image("kite-machines-volume-symbolic", 16),
                buttons=((browse, True), (delete, False), (more, True)))
    line.on_activate = lambda: page.open_detail(row)

    def columns(shown):
        said = [users_words(row)]
        if "size" not in shown and row["size"] >= 0:
            said.append(util.size(row["size"]))
        if row["project"] and "project" not in shown:
            said.append("project " + row["project"])
        if row["driver"] != "local":
            said.append(row["driver"])
        set_sub(name, " · ".join(said))
    line.on_columns = columns
    columns({"size"})
    return line


class VolumesPage(EnginePage):
    EVENT_TYPES = ("volume", "container")
    ICON = "kite-machines-volume-symbolic"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.rows = []
        self.want_volume = self.detail = None
        self.want_create = False
        self.view = Gtk.Stack(hhomogeneous=False)
        self.view.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.view.set_transition_duration(100)
        list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.view.add_named(list_box, "list")
        self.main.pack_start(self.view, True, True, 0)
        self.subtitle = kiteui.label("", "kite-subtitle", wrap=True)
        self.search = kiteui.search_entry("Search volumes")
        self.search.set_size_request(220, -1)
        self.search.connect("search-changed", lambda *_: self.show_rows())
        self.filter = kiteui.choice_or_list(kiteui.pill_group(FILTERS, on_change=lambda *_: self.show_rows()), FILTERS)
        self.table = Table(COLUMNS, self, "volumes", buttons=(2, 1))
        self.table.on_menu = lambda widget, ident: self.row_menu(widget, self.row_of(ident))
        self.table.on_delete = lambda idents: self.delete_volumes([self.row_of(i) for i in idents])
        self.table.on_checks = self.on_checks
        columns = kiteui.round_button("kite-machines-columns-symbolic", "Columns", flat=False)
        columns.connect("clicked", self.table.columns_menu)
        create = kiteui.pill_button("Create a volume", icon="list-add-symbolic", suggested=True)
        create.connect("clicked", lambda _b: self.create())
        prune = kiteui.pill_button("Remove unused", icon="kite-machines-clean-symbolic")
        prune.connect("clicked", lambda _b: self.prune())
        main, self.main = self.main, list_box
        self.build_frame("Volumes", self.subtitle, toolbar(self.search, self.filter, columns, prune, create))
        self.main = main
        self.body.set_spacing(12)
        self.bulk = BulkBar(self, (("delete", "Delete", "user-trash-symbolic"),))
        self.note = Gtk.Box()
        for w in (self.bulk, self.table, self.note):
            self.body.pack_start(w, False, False, 0)

    def open(self, action=None, volume=None, **_kw):
        """volume=NAME: its page; action="create": the Create dialog."""
        if volume:
            self.want_volume = volume
            if self.client is not None and self.rows:
                self.open_wanted()
        if action == "create":
            if self.client is not None:
                GLib.idle_add(lambda: (self.create(), False)[1])
            else:
                self.want_create = True

    def open_wanted(self):
        wanted, self.want_volume = self.want_volume, None
        row = self.row_of(wanted)
        if row is not None:
            self.open_detail(row)
        else:
            self.ctx.toast("There is no volume %s any more." % wanted)

    def shown(self):
        super().shown()
        if self.detail is not None and self.client is not None:
            self.detail.browser.reload()

    def hidden(self):
        super().hidden()
        if self.detail is not None:
            self.detail.let_go()                # the helper ends; it comes back with the page

    def load(self, client):
        volumes = client.volumes()
        conts = client.containers(all=True)
        try:
            raw = client.get("/system/df", timeout=120) or {}
        except engine.EngineError:
            raw = {}
        self.containers = conts
        return containers.volume_rows(volumes, conts, raw)

    def show_data(self, rows):
        self.rows = rows
        total = sum(r["size"] for r in rows if r["size"] and r["size"] > 0)
        sub = util.plural(len(rows), "volume")
        if total:
            sub += " · " + util.size(total)
        self.subtitle.set_text("%s · %s" % (sub, self.client.title) if rows else self.client.title)
        self.show_rows()
        self.tell_containers(self.containers)
        if self.want_volume:
            self.open_wanted()
        if self.want_create:
            self.want_create = False
            GLib.idle_add(lambda: (self.create(), False)[1])
        if self.detail is not None:
            row = self.row_of(self.detail.row["name"])
            if row is None:
                self.close_detail()
            else:
                self.detail.show_row(row)

    def show_rows(self):
        if self.client is None:
            return
        text, which = self.search.get_text().strip().lower(), self.filter.get_active_id()
        rows = [r for r in self.rows if (which == "all" or bool(r["used_by"]) == (which == "used")) and all(
            w in (r["name"] + " " + " ".join(r["used_by"]) + " " + (r["project"] or "")).lower() for w in text.split())]
        for child in self.note.get_children():
            child.destroy()
        if not self.rows:
            from . import ui_examples
            self.note.pack_start(ui_examples.explain(
                self.ICON, "No volumes yet",
                "A volume keeps a container's data (a database, uploads) when the container is deleted or made again. "
                "Create one, or run an example that brings its own.",
                (("Create a volume", self.create, True),
                 ("Try PostgreSQL with a volume", lambda: self.ctx.show_page("containers", action="run", example="postgres")))), True, True, 0)
        elif not rows:
            self.note.pack_start(kiteui.empty_state(
                "edit-find-symbolic", "Nothing matches", "No volume's name or container has “%s”." % text if text else
                "No volume is %s." % ("in use" if which == "used" else "unused")), True, True, 0)
        self.note.show_all()
        self.table.set_visible(bool(rows))
        self.table.set_rows([Item(r["name"], (tuple(r["used_by"]), r["size"], r["project"], util.ago(containers.parse_time(r["created"]) or 0)),
                                  lambda _i, r=r: volume_line(self, self.table, r),
                                  sort=dict(r, name=("~" if r["anonymous"] else "") + r["name"].lower(), status=not r["used_by"],
                                            created=containers.parse_time(r["created"]) or 0, project=r["project"] or "")) for r in rows])

    def row_of(self, name):
        return next((r for r in self.rows if r["name"] == name), None)

    def on_checks(self, idents):
        rows = [r for r in map(self.row_of, idents) if r]
        size = sum(max(0, r["size"]) for r in rows)
        self.bulk.show_for(len(rows), {"delete": any(not r["used_by"] for r in rows)}, " · %s" % util.size(size) if size else "")

    def on_bulk(self, _action):
        self.delete_volumes([self.row_of(i) for i in self.table.checked()])

    # ---- its page ----
    def open_detail(self, row):
        self.close_detail()
        self.detail = VolumeDetail(self, row)
        self.view.add_named(self.detail, "detail")
        self.detail.show_all()
        self.view.set_visible_child(self.detail)
        self.detail.browser.go("/")

    def close_detail(self):
        detail, self.detail = self.detail, None
        if detail is not None:
            detail.let_go()
            self.view.set_visible_child_name("list")
            detail.destroy()

    # ---- actions ----
    def folder(self, row):
        path = row["mountpoint"]
        if not path and self.client is not None and self.client.name == "podman":
            base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
            path = os.path.join(base, "containers", "storage", "volumes", row["name"], "_data")
        return path

    def can_open(self, row):
        path = self.folder(row)
        return bool(path) and os.path.isdir(path) and os.access(path, os.R_OK | os.X_OK)

    def open_folder(self, row):
        path = self.folder(row)
        if not self.can_open(row):
            self.ctx.toast("%s is the engine's own folder; you cannot open it." % path)
            return
        self.ctx.open_uri(GLib.filename_to_uri(path, None))

    def ask_name(self, title, text, ok, value=""):
        name = kiteui.ask_text(self.ctx.window, title, text, ok=ok, placeholder="my-data", value=value)
        if name is None:
            return None
        try:
            name = containers.valid_name(name)
        except ValueError as e:
            self.ctx.toast(str(e))
            return None
        if name and self.row_of(name) is not None:
            self.ctx.toast("There is a volume %s already." % name)
            return None
        return name

    def create(self):
        if self.client is None:
            return
        name = self.ask_name("Create a volume", "Give it to a container with NAME:/folder-in-the-container when you run it.", "Create")
        if name is None:
            return
        client = self.client
        self.act(lambda: client.create_volume(name or None),
                 lambda res: "Created %s" % ((res or {}).get("Name") or name or "a volume"))

    def delete_volumes(self, rows):
        rows = [r for r in rows if r]
        if not rows:
            return
        used, free = [r for r in rows if r["used_by"]], [r for r in rows if not r["used_by"]]
        if not free:
            row, users = used[0], sorted({u for r in used for u in r["used_by"]})
            if kiteui.confirm(self.ctx.window, "%s is in use" % row["title"] if len(used) == 1 else "They are in use",
                              "%s use%s %s. Delete %s first; a volume cannot go while a container has it."
                              % (", ".join(users), "s" if len(users) == 1 else "", "it" if len(used) == 1 else "them",
                                 "that container" if len(users) == 1 else "those containers"), ok="Show the containers"):
                self.ctx.show_page("containers", search=users[0] if len(users) == 1 else None)
            return
        one = len(free) == 1
        text = "Everything in %s is deleted for good." % ("it" if one else "them")
        if not one:
            text = ", ".join(r["title"] for r in free[:6]) + (" and %d more" % (len(free) - 6) if len(free) > 6 else "") + ". " + text
        if used:
            text += " %s in use and kept." % ("%s is" % used[0]["title"] if len(used) == 1 else "%d are" % len(used))
        if not kiteui.confirm(self.ctx.window, "Delete %s?" % (free[0]["title"] if one else "%d volumes" % len(free)), text, ok="Delete", destructive=True):
            return
        client = self.client
        open_files = self.detail.files if self.detail is not None and self.detail.row["name"] in [r["name"] for r in free] else None

        def work():
            if open_files is not None:
                open_files.close(gone=True)     # its page's helper has the volume too
            try:
                files.clear_helpers(client, live=True)
                for r in free:
                    client.remove_volume(r["name"])
            except engine.EngineError:
                if open_files is not None:
                    open_files.gone = False
                raise
        self.act(work, "Deleted %s" % (free[0]["title"] if one else "%d volumes" % len(free)))

    def prune(self):
        if self.client is None:
            return
        unused = [r for r in self.rows if not r["used_by"]]
        if not unused:
            self.ctx.toast("Every volume is used by a container")
            return
        size = sum(r["size"] for r in unused if r["size"] and r["size"] > 0)
        names = ", ".join(r["title"] for r in unused[:4]) + (" and %d more" % (len(unused) - 4)
                                                             if len(unused) > 4 else "")
        if not kiteui.confirm(self.ctx.window, "Delete %s no container uses?" % util.plural(len(unused), "volume"),
                              "%s%s. Everything in %s is deleted for good." % (
                                  names, " (%s)" % util.size(size) if size else "",
                                  "it" if len(unused) == 1 else "them"),
                              ok="Delete", destructive=True):
            return
        client = self.client

        def done_words(res):
            if not res["count"]:
                return "Nothing to remove"
            freed = ", %s freed" % util.size(res["freed"]) if res["freed"] else ""
            return "Deleted %s%s" % (util.plural(res["count"], "volume"), freed)

        def work():
            files.clear_helpers(client, live=True)
            return client.prune_volumes()
        self.act(work, done_words)

    def stops(self, row):
        """Words for a dialog when containers that run have the volume."""
        on = [(c.get("Names") or ["?"])[0].lstrip("/") for c in getattr(self, "containers", ()) if (c.get("State") or "").lower() in ("running", "paused")
              and any(m.get("Type") == "volume" and m.get("Name") == row["name"] for m in c.get("Mounts") or [])]
        return " %s stopped meanwhile, and started again." % ("%s is" % on[0] if len(on) == 1 else "%s are" % ", ".join(on[:5])) if on else ""

    def job(self, title, work, done):
        ui_dialog.job(self.ctx, title, work, lambda r: (done(r), self.queue_refresh(50), self.detail and self.detail.browser.reload()))

    def clone(self, row):
        name = self.ask_name("Clone %s" % row["title"], "A new volume with a copy of everything in it.%s" % self.stops(row), "Clone",
                             value="%s-copy" % (row["name"] if not row["anonymous"] else "volume"))
        if name:
            client = self.client
            self.job("Cloning %s" % row["title"], lambda say, box: files.volume_clone(client, row["name"], name, say, box),
                     lambda _r: self.ctx.toast("Cloned to %s" % name))

    def empty(self, row):
        if kiteui.confirm(self.ctx.window, "Empty %s?" % row["title"],
                          "Everything in it is deleted for good; the volume stays.%s" % self.stops(row), ok="Empty", destructive=True):
            client = self.client
            self.job("Emptying %s" % row["title"], lambda say, box: files.volume_empty(client, row["name"], say, box),
                     lambda _r: self.ctx.toast("Emptied %s" % row["title"]))

    def export(self, row):
        path = ui_dialog.save_as(self.ctx, "Export %s" % row["title"], "%s.tar.gz" % row["name"][:60])
        if path:
            client = self.client
            self.job("Exporting %s" % row["title"], lambda say, box: files.volume_export(client, row["name"], path, say, box),
                     lambda _r: self.ctx.toast("Exported to %s" % os.path.basename(path), "Show", lambda: self.ctx.open_uri(
                         GLib.filename_to_uri(os.path.dirname(path), None))))

    def import_(self, row):
        paths = ui_dialog.choose(self.ctx, "Import into %s" % row["title"], pattern=ARCHIVE, ok="Import")
        if paths and kiteui.confirm(self.ctx.window, "Replace what is in %s?" % row["title"],
                                    "Everything in it now is deleted, and what is in %s takes its place.%s"
                                    % (os.path.basename(paths[0]), self.stops(row)), ok="Replace", destructive=True):
            client = self.client
            self.job("Importing into %s" % row["title"], lambda say, box: files.volume_import(client, row["name"], paths[0], say, box),
                     lambda _r: self.ctx.toast("Imported %s" % os.path.basename(paths[0])))

    def row_menu(self, button, row, here=False):
        if row is None:
            return
        items = [] if here else [("Look at its files", lambda: self.open_detail(row), True, "folder-symbolic")]
        items += [
            ("Open in Files", lambda: self.open_folder(row), self.can_open(row), "folder-open-symbolic"),
            ("Run a container with it…", lambda: self.run_with(row), True, "media-playback-start-symbolic"),
            None,
            ("Export to a file…", lambda: self.export(row), True, "document-save-symbolic"),
            ("Import from a file…", lambda: self.import_(row), True, "document-open-symbolic"),
            ("Clone…", lambda: self.clone(row), True, "edit-copy-symbolic"),
            ("Empty…", lambda: self.empty(row), True, "kite-machines-clean-symbolic"),
            None,
            ("Copy the name", lambda: self.copy(row["name"]), True, None),
            ("Copy its folder", lambda: self.copy(self.folder(row)), bool(self.folder(row)), None)]
        if not here:
            items += [None, ("Delete…", lambda: self.delete_volumes([row]), True, "user-trash-symbolic")]
        menu_at(button, items)

    def run_with(self, row):
        from . import ui_run
        ui_run.run_dialog(self.ctx, self.client, preset={"volumes": ["%s:/data" % row["name"]]})

    def copy(self, text):
        from gi.repository import Gdk
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(text, -1)
        self.ctx.toast("Copied")


class VolumeDetail(DetailPage):
    def __init__(self, page, row):
        from . import ui_files
        self.page, self.row, self.sig = page, row, None
        delete = kiteui.round_button("user-trash-symbolic", "Delete")
        delete.connect("clicked", lambda _b: page.delete_volumes([self.row]))
        export = kiteui.pill_button("Export…", icon="document-save-symbolic")
        export.connect("clicked", lambda _b: page.export(self.row))
        more = kiteui.round_button("view-more-symbolic", "More")
        more.connect("clicked", lambda b: page.row_menu(b, self.row, here=True))
        super().__init__(row["title"], "", page.close_detail, "Back to the volumes", [("files", "Files"), ("used", "Used by")],
                         (export, delete, more))
        self.files = files.VolumeFiles(page.client, row["name"], lambda text: GLib.idle_add(lambda: (self.browser.say(text, busy=True), False)[1]))
        self.browser = ui_files.FileBrowser(page.ctx, self.files, row["title"])
        self.used = Gtk.Box()
        self.add_tab("files", self.browser)
        self.add_tab("used", self.used, scroll=True)
        self.show_row(row)

    def let_go(self):
        """The helper container ends (in a thread: it asks the engine)."""
        self.page.ctx.run(self.files.close)

    def show_row(self, row):
        self.row = row
        created = containers.parse_time(row["created"])
        self.subtitle.set_text(" · ".join(x for x in (util.size(row["size"]), "In use" if row["used_by"] else "Unused",
                                                      "made " + util.ago(created) if created else "", row["driver"] if row["driver"] != "local" else "") if x))
        used = []
        for c in getattr(self.page, "containers", ()):
            for m in c.get("Mounts") or []:
                if m.get("Type") == "volume" and m.get("Name") == row["name"]:
                    used.append((containers.container_row(c), "at %s%s" % (m.get("Destination"), "" if m.get("RW", True) else ", read only")))
        sig = [(u["id"], u["state"], w) for u, w in used]
        if sig != self.sig:
            self.sig = sig
            replace(self.used, users_card(self.page.ctx, used, "“Run a container with it” in the menu starts one."))
