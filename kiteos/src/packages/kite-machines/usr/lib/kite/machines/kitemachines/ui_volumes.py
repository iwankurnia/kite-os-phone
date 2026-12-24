"""The Volumes page: the engine's volumes with their size and the containers
using them; Create, Delete, Remove unused, Open in Files.

A rootless Podman volume lives in the person's home
(~/.local/share/containers/storage/volumes/NAME/_data), so Files opens it;
Docker Engine's are root's (/var/lib/docker/volumes) and Files says so.

Battery: the engine's /events stream (volumes and containers) while the page
is on screen. Sizes come from /system/df once per refresh, in a thread.
"""
import os

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402

from . import containers, engine, util  # noqa: E402
from .ui_containers import EnginePage, menu_at, tag, toolbar  # noqa: E402


class VolumeRow(Gtk.ListBoxRow):
    def __init__(self, page, row):
        super().__init__()
        self.set_activatable(False)
        self.set_selectable(False)
        box = Gtk.Box(spacing=12)
        kiteui.add_class(box, "kite-row")
        box.pack_start(kiteui.icon_image("kite-machines-volume-symbolic", 20), False, False, 0)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        text.set_valign(Gtk.Align.CENTER)
        line = Gtk.Box(spacing=8)
        title = kiteui.label(row["title"], "kite-row-title", ellipsize=True)
        line.pack_start(title, False, False, 0)
        if row["used_by"]:
            line.pack_start(tag("In use", "accent"), False, False, 0)
        text.pack_start(line, False, False, 0)
        bits = []
        if row["used_by"]:
            bits.append("Used by " + ", ".join(row["used_by"][:3]) +
                        (" and %d more" % (len(row["used_by"]) - 3) if len(row["used_by"]) > 3 else ""))
        else:
            bits.append("Not used by a container")
        if row["size"] is not None and row["size"] >= 0:
            bits.append(util.size(row["size"]) or "0 B")
        if row["project"]:
            bits.append("project " + row["project"])
        if row["driver"] != "local":
            bits.append(row["driver"])
        text.pack_start(kiteui.label(" · ".join(bits), "kite-row-subtitle", ellipsize=True), False, False, 0)
        actions = Gtk.Box(spacing=2)
        actions.set_valign(Gtk.Align.CENTER)
        actions.set_halign(Gtk.Align.END)
        folder = kiteui.round_button("folder-open-symbolic", "Open in Files")
        folder.set_sensitive(page.can_open(row))
        folder.connect("clicked", lambda *_: page.open_folder(row))
        delete = kiteui.round_button("user-trash-symbolic", "Delete")
        delete.connect("clicked", lambda b: page.delete_volume(row, b))
        more = kiteui.round_button("view-more-symbolic", "More")
        more.connect("clicked", lambda b: page.row_menu(b, row))
        for w in (folder, delete, more):
            actions.pack_start(w, False, False, 0)
        box.pack_start(kiteui.Reflow(text, actions, lead_room=200), True, True, 0)
        self.add(box)


class VolumesPage(EnginePage):
    EVENT_TYPES = ("volume", "container")
    ICON = "kite-machines-volume-symbolic"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.rows = []
        self.signature = None
        self.subtitle = kiteui.label("", "kite-subtitle")
        self.search = kiteui.search_entry("Search volumes")
        self.search.set_size_request(260, -1)
        self.search.connect("search-changed", lambda *_: self.show_rows())
        create = kiteui.pill_button("Create a volume", icon="list-add-symbolic", suggested=True)
        create.connect("clicked", lambda b: self.create(b))
        prune = kiteui.pill_button("Remove unused", icon="kite-machines-clean-symbolic")
        prune.connect("clicked", lambda b: self.prune(b))
        self.build_frame("Volumes", self.subtitle, toolbar(self.search, prune, create))

    def open(self, action=None, **_kw):
        if action == "create" and self.client is not None:
            GLib.idle_add(lambda: (self.create(), False)[1])

    def load(self, client):
        volumes = client.volumes()
        conts = client.containers(all=True)
        try:
            raw = client.get("/system/df", timeout=120) or {}
        except engine.EngineError:
            raw = {}
        return containers.volume_rows(volumes, conts, raw)

    def show_data(self, rows):
        self.rows = rows
        total = sum(r["size"] for r in rows if r["size"] and r["size"] > 0)
        sub = util.plural(len(rows), "volume")
        if total:
            sub += " · " + util.size(total)
        self.subtitle.set_text("%s · %s" % (sub, self.client.title) if rows else self.client.title)
        self.show_rows()

    def show_rows(self):
        if self.client is None:
            return
        text = self.search.get_text().strip().lower()
        rows = [r for r in self.rows if not text or all(
            w in (r["name"] + " " + " ".join(r["used_by"]) + " " + (r["project"] or "")).lower() for w in text.split())]
        signature = (tuple((r["name"], tuple(r["used_by"]), r["size"]) for r in rows), bool(self.rows), text)
        if signature == self.signature and self.body.get_children():
            return
        self.signature = signature
        self.clear_body()
        if not self.rows:
            create = kiteui.pill_button("Create a volume", suggested=True)
            create.connect("clicked", lambda b: self.create(b))
            self.body.pack_start(kiteui.empty_state(
                self.ICON, "No volumes yet",
                "A volume keeps a container's data (a database, uploads) when the container is deleted "
                "or made again. Give one to a container when you run it.", create), True, True, 0)
        elif not rows:
            self.body.pack_start(kiteui.empty_state("edit-find-symbolic", "Nothing matches",
                                                    "No volume's name or container has “%s”." % text), False, False, 0)
        else:
            card = kiteui.Card()
            kiteui.add_class(card, "kite-machines-list")
            for row in rows:
                card.add_row(VolumeRow(self, row))
            self.body.pack_start(card, False, False, 0)
        self.body.show_all()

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

    def create(self, widget=None):
        if self.client is None:
            return
        name = kiteui.ask_text(self.ctx.window, "Create a volume",
                               "Give it to a container with NAME:/folder-in-the-container when you run it.",
                               ok="Create", placeholder="my-data")
        if name is None:
            return
        try:
            name = containers.valid_name(name)
        except ValueError as e:
            self.ctx.toast(str(e))
            return
        client = self.client
        self.act(lambda: client.create_volume(name or None),
                 lambda res: "Created %s" % ((res or {}).get("Name") or name or "a volume"), widget)

    def delete_volume(self, row, widget=None):
        if row["used_by"]:
            if not kiteui.confirm(self.ctx.window, "%s is in use" % row["title"],
                                  "%s use%s it. Delete %s first; the volume cannot go while a container has it."
                                  % (", ".join(row["used_by"]), "s" if len(row["used_by"]) == 1 else "",
                                     "that container" if len(row["used_by"]) == 1 else "those containers"),
                                  ok="Show the containers"):
                return
            self.ctx.show_page("containers")
            return
        if not kiteui.confirm(self.ctx.window, "Delete %s?" % row["title"],
                              "Everything in it is deleted for good.", ok="Delete", destructive=True):
            return
        client = self.client
        self.act(lambda: client.remove_volume(row["name"]), "Deleted %s" % row["title"], widget)

    def prune(self, widget=None):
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
        self.act(lambda: client.prune_volumes(), done_words, widget)

    def row_menu(self, button, row):
        items = [
            ("Open in Files", lambda: self.open_folder(row), self.can_open(row), "folder-open-symbolic"),
            ("Run a container with it…", lambda: self.run_with(row), True, "media-playback-start-symbolic"),
            None,
            ("Copy the name", lambda: self.copy(row["name"]), True, "edit-copy-symbolic"),
            ("Copy its folder", lambda: self.copy(self.folder(row)), bool(self.folder(row)), None),
        ]
        menu_at(button, items)

    def run_with(self, row):
        from . import ui_run
        dialog = ui_run.run_dialog(self.ctx, self.client, "")
        # the Volumes field is the third list in the form: fill one line
        for child in _walk(dialog):
            if isinstance(child, ui_run.ListField) and child.folder_button:
                child.add_line("%s:/data" % row["name"])
                break

    def copy(self, text):
        from gi.repository import Gdk
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(text, -1)
        self.ctx.toast("Copied")


def _walk(widget):
    yield widget
    if isinstance(widget, Gtk.Container):
        for child in widget.get_children():
            yield from _walk(child)
