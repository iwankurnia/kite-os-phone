"""The Networks page: containers on one network of yours reach each other by their names. The networks
there are, the containers on each, connect and disconnect, create and delete.

Battery: the engine's /events stream (networks and containers) while the page is on screen.
"""
import ipaddress

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402

from . import containers, engine, ui_dialog, util  # noqa: E402
from .ui_containers import BulkBar, EnginePage, menu_at, state_dot, tag, toolbar  # noqa: E402
from .ui_images import DetailPage, replace  # noqa: E402
from .ui_table import Column, Item, Line, Table, name_cell, set_sub, text_cell  # noqa: E402

COLUMNS = (Column("status", "Status", 92, keep=4), Column("driver", "Kind", 80, keep=2), Column("subnet", "Addresses", 130, keep=5),
           Column("created", "Created", 118, keep=3))


def what(row):
    if row["own"]:
        return {"host": "This computer's own network", "none": "No network at all"}.get(row["name"], "The engine's own, for containers that name none")
    n = len(row["used_by"])
    return (("%s on it" % util.plural(n, "container")) if n else "Nobody is on it") + (" · project " + row["project"] if row["project"] else "") + (
        " · no way out" if row["internal"] else "")


def network_line(page, table, row):
    name = name_cell(row["name"], what(row))
    cells = {"status": tag("In use" if row["used_by"] else "Unused", *(["accent"] if row["used_by"] else [])),
             "driver": text_cell(row["driver"]), "subnet": text_cell(row["subnet"], "kite-mono"),
             "created": text_cell(util.ago(row["created"]) if row["created"] and not row["own"] else "")}
    delete = kiteui.round_button("user-trash-symbolic", "Delete")
    delete.set_sensitive(not row["own"])
    delete.connect("clicked", lambda _b: page.delete_networks([row]))
    more = kiteui.round_button("view-more-symbolic", "More")
    more.connect("clicked", lambda b: page.row_menu(b, row))
    line = Line(table, name, cells, check=table.new_check(row["name"]), lead=kiteui.icon_image("kite-machines-network-symbolic", 16),
                buttons=((delete, False), (more, True)))
    line.check.set_sensitive(not row["own"])
    line.on_activate = lambda: page.open_detail(row)
    line.on_columns = lambda shown: set_sub(name, what(row) + (" · " + row["subnet"] if "subnet" not in shown and row["subnet"] else ""))
    return line


class NetworksPage(EnginePage):
    EVENT_TYPES = ("network", "container")
    ICON = "kite-machines-network-symbolic"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.rows, self.detail, self.want_network = [], None, None
        self.view = Gtk.Stack(hhomogeneous=False)
        self.view.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.view.set_transition_duration(100)
        list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.view.add_named(list_box, "list")
        self.main.pack_start(self.view, True, True, 0)
        self.subtitle = kiteui.label("", "kite-subtitle", wrap=True)
        self.search = kiteui.search_entry("Search networks")
        self.search.set_size_request(220, -1)
        self.search.connect("search-changed", lambda *_: self.show_rows())
        self.table = Table(COLUMNS, self, "networks", buttons=(1, 1))
        self.table.on_menu = lambda widget, ident: self.row_menu(widget, self.row_of(ident))
        self.table.on_delete = lambda idents: self.delete_networks([self.row_of(i) for i in idents])
        self.table.on_checks = lambda idents: self.bulk.show_for(len(idents), {"delete": any(self.free(self.row_of(i)) for i in idents)})
        columns = kiteui.round_button("kite-machines-columns-symbolic", "Columns", flat=False)
        columns.connect("clicked", self.table.columns_menu)
        create = kiteui.pill_button("Create a network", icon="list-add-symbolic", suggested=True)
        create.connect("clicked", lambda _b: self.create())
        prune = kiteui.pill_button("Remove unused", icon="kite-machines-clean-symbolic")
        prune.connect("clicked", lambda _b: self.prune())
        main, self.main = self.main, list_box
        self.build_frame("Networks", self.subtitle, toolbar(self.search, columns, prune, create))
        self.main = main
        self.body.set_spacing(12)
        self.bulk = BulkBar(self, (("delete", "Delete", "user-trash-symbolic"),))
        self.note = Gtk.Box()
        for w in (self.bulk, self.table, self.note):
            self.body.pack_start(w, False, False, 0)

    def open(self, network=None, **_kw):
        self.want_network = network
        if network and self.client is not None and self.rows:
            self.open_wanted()

    def open_wanted(self):
        wanted, self.want_network = self.want_network, None
        row = next((r for r in self.rows if r["name"] == wanted), None)
        if row is not None:
            self.open_detail(row)

    @staticmethod
    def free(row):
        return row is not None and not row["own"] and not row["used_by"]

    def load(self, client):
        self.containers = client.containers(all=True)
        return containers.network_rows(client.networks(), self.containers)

    def show_data(self, rows):
        self.rows = rows
        self.subtitle.set_text("Containers on one network of yours reach each other by their names")
        self.show_rows()
        self.tell_containers(self.containers)
        if self.want_network:
            self.open_wanted()
        if self.detail is not None:
            row = self.row_of(self.detail.row["id"])
            if row is None:
                self.close_detail()
            else:
                self.detail.show_row(row)

    def show_rows(self):
        if self.client is None:
            return
        text = self.search.get_text().strip().lower()
        rows = [r for r in self.rows if all(w in (r["name"] + " " + r["subnet"] + " " + (r["project"] or "")).lower() for w in text.split())]
        for child in self.note.get_children():
            child.destroy()
        if not rows:
            self.note.pack_start(kiteui.empty_state("edit-find-symbolic", "Nothing matches", "No network has “%s”." % text), True, True, 0)
        elif all(r["own"] for r in self.rows) and not text:
            from . import ui_examples
            self.note.pack_start(ui_examples.explain(
                self.ICON, "No network of your own yet",
                "Put containers that work together, such as an app and its database, on one network: each then finds the other "
                "by its name (postgres://my-postgres:5432). Compose makes one for every project by itself.",
                (("Create a network", self.create, True),)), True, True, 0)
        self.note.show_all()
        self.table.set_visible(bool(rows))
        self.table.set_rows([Item(r["id"], (what(r), r["subnet"], bool(r["used_by"]), util.ago(r["created"])), lambda _i, r=r: network_line(self, self.table, r),
                                  sort=dict(r, name=(" " if r["own"] else "") + r["name"].lower(), status=not r["used_by"])) for r in rows])

    def row_of(self, ident):
        return next((r for r in self.rows if r["id"] == ident), None)

    def on_bulk(self, _action):
        self.delete_networks([self.row_of(i) for i in self.table.checked()])

    def open_detail(self, row):
        self.close_detail()
        self.detail = NetworkDetail(self, row)
        self.view.add_named(self.detail, "detail")
        self.detail.show_all()
        self.view.set_visible_child(self.detail)

    def close_detail(self):
        detail, self.detail = self.detail, None
        if detail is not None:
            self.view.set_visible_child_name("list")
            detail.destroy()

    # ---- actions ----
    def create(self):
        if self.client is None:
            return
        dialog, box = ui_dialog.frame(self.ctx, "Create a network", "Choose it in the Run dialog (More options), or connect containers to it later.")
        name = ui_dialog.entry("", "my-network")
        ui_dialog.field(box, "Name", name)
        subnet = ui_dialog.entry("", "Chosen by the engine when empty", mono=True)
        ui_dialog.field(box, "Addresses", subnet, "Such as 10.89.5.0/24.")
        inside = Gtk.CheckButton()
        inside.add(kiteui.label("No way out: its containers reach each other only", wrap=True))
        box.pack_start(inside, False, False, 0)
        error = kiteui.label("", "kite-error-text", wrap=True)
        error.set_no_show_all(True)
        box.pack_start(error, False, False, 0)
        for e in (name, subnet):
            e.connect("activate", lambda _e: dialog.response(Gtk.ResponseType.OK))
        got = None
        ok = ui_dialog.ask(dialog, "Create")
        while ok:
            try:
                got = containers.valid_name(name.get_text())
                if not got:
                    raise ValueError("Give it a name.")
                if any(r["name"] == got for r in self.rows):
                    raise ValueError("There is a network %s already." % got)
                addresses = subnet.get_text().strip()
                if addresses:
                    try:
                        ipaddress.ip_network(addresses)
                    except ValueError:
                        raise ValueError("%s is not a range of addresses, such as 10.89.5.0/24." % addresses) from None
                break
            except ValueError as e:
                got = None
                error.set_text(str(e))
                error.show()
                ok = dialog.run() == Gtk.ResponseType.OK
        no_way_out = inside.get_active()
        dialog.destroy()
        if got:
            client = self.client
            self.act(lambda: client.create_network(got, addresses, no_way_out), "Created %s" % got)

    def delete_networks(self, rows):
        rows = [r for r in rows if r and not r["own"]]
        used, free = [r for r in rows if r["used_by"]], [r for r in rows if not r["used_by"]]
        if not free:
            if used:
                self.ctx.toast("%s is used by %s. Disconnect or delete them first." % (
                    used[0]["name"], ", ".join(c["name"] for c in used[0]["used_by"][:4])))
            return
        if not kiteui.confirm(self.ctx.window, "Delete %s?" % (free[0]["name"] if len(free) == 1 else "%d networks" % len(free)),
                              ("" if len(free) == 1 else ", ".join(r["name"] for r in free[:6]) + ". ") + "No container is on %s." % (
                                  "it" if len(free) == 1 else "them"), ok="Delete", destructive=True):
            return
        client = self.client

        def work():
            for r in free:
                client.remove_network(r["name"])
        self.act(work, "Deleted %s" % (free[0]["name"] if len(free) == 1 else "%d networks" % len(free)))

    def prune(self):
        if self.client is None:
            return
        unused = [r for r in self.rows if self.free(r)]
        if not unused:
            self.ctx.toast("Every network of yours has containers on it")
        else:
            self.delete_networks(unused)

    def connect_one(self, row, ident, name):
        client = self.client

        def work():
            try:
                client.connect_network(row["name"], ident)
            except engine.EngineError as e:
                if "invalid network mode" in str(e) or "not supported" in str(e):
                    raise engine.EngineError("%s was made without a network of the engine's kind, which cannot be changed later. "
                                             "Run it again with %s chosen under More options." % (name, row["name"])) from None
                raise
        self.act(work, "Connected %s to %s" % (name, row["name"]))

    def disconnect_one(self, row, c):
        client = self.client
        self.act(lambda: client.disconnect_network(row["name"], c["id"]), "Disconnected %s" % c["name"])

    def row_menu(self, button, row, here=False):
        if row is None:
            return
        items = [] if here else [("View details", lambda: self.open_detail(row), True, "text-x-generic-symbolic"), None]
        items += [("Run a container on it…", lambda: self.run_on(row), row["name"] != "bridge", "media-playback-start-symbolic"),
                  ("Copy the name", lambda: self.copy(row["name"]), True, "edit-copy-symbolic")]
        if not here:
            items += [None, ("Delete…", lambda: self.delete_networks([row]), not row["own"], "user-trash-symbolic")]
        menu_at(button, items)

    def run_on(self, row):
        from . import ui_run
        ui_run.run_dialog(self.ctx, self.client, preset={"network": row["name"]})

    def copy(self, text):
        from gi.repository import Gdk
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(text, -1)
        self.ctx.toast("Copied")


class NetworkDetail(DetailPage):
    def __init__(self, page, row):
        from .ui_container_detail import GroupsView
        self.page, self.row, self.sig = page, row, None
        self.join = kiteui.pill_button("Connect a container", icon="list-add-symbolic")
        self.join.connect("clicked", self.on_join)
        delete = kiteui.round_button("user-trash-symbolic", "Delete")
        delete.set_sensitive(not row["own"])
        delete.connect("clicked", lambda _b: page.delete_networks([self.row]))
        more = kiteui.round_button("view-more-symbolic", "More")
        more.connect("clicked", lambda b: page.row_menu(b, self.row, here=True))
        super().__init__(row["name"], "", page.close_detail, "Back to the networks", [("containers", "Containers"), ("info", "Info")],
                         (self.join, delete, more))
        self.join.set_sensitive(not row["own"])
        self.used = Gtk.Box()
        self.info = GroupsView(page.ctx, "Everything the engine knows of the network")
        self.add_tab("containers", self.used, scroll=True)
        self.add_tab("info", self.info)
        self.show_row(row)

    def show_row(self, row):
        self.row = row
        self.subtitle.set_text(" · ".join(x for x in (what(row), row["subnet"]) if x))
        sig = [(c["id"], c["state"]) for c in row["used_by"]]
        if sig == self.sig:
            return
        self.sig = sig
        client, page = self.page.client, self.page

        def show(info):
            if page.detail is not self:
                return
            found = {i: (c or {}).get("IPv4Address", "").split("/")[0] for i, c in (info.get("Containers") or {}).items()}
            self.info.set_info(info, [("General", [(k, v) for k, v in (
                ("Name", row["name"]), ("ID", row["id"]), ("Kind", row["driver"]), ("Addresses", row["subnet"]), ("Gateway", row["gateway"]),
                ("Way out", "No" if row["internal"] else "Yes"), ("Project", row["project"] or "")) if v]),
                ("Labels", sorted((k, str(v)) for k, v in (info.get("Labels") or {}).items()))][:2 if info.get("Labels") else 1])
            if not row["used_by"]:
                replace(self.used, kiteui.empty_state(page.ICON, "Nobody is on it", "Connect a container that runs, or run one on it."
                                                      if not row["own"] else "Containers that name no network are on it."))
                return
            card = kiteui.Card()
            for c in row["used_by"]:
                leave = kiteui.pill_button("Disconnect")
                leave.set_sensitive(not row["own"])
                leave.connect("clicked", lambda _b, c=c: page.disconnect_one(self.row, c))
                show_it = kiteui.pill_button("Details")
                show_it.connect("clicked", lambda _b, c=c: page.ctx.show_page("containers", container=c["id"]))
                both = Gtk.Box(spacing=6)
                both.pack_start(leave, False, False, 0)
                both.pack_start(show_it, False, False, 0)
                card.add_row(kiteui.Row(c["name"], " · ".join(x for x in (c["status"], found.get(c["id"])) if x), icon=state_dot(c["kind"]), control=both))
            replace(self.used, card)
        page.ctx.run(lambda: client.network(row["name"]), show, lambda e: page.ctx.toast(str(e)))

    def on_join(self, button):
        there = {c["id"] for c in self.row["used_by"]}
        rows = sorted((r for r in map(containers.container_row, getattr(self.page, "containers", ())) if r["id"] not in there),
                      key=lambda r: (not r["running"], r["name"].lower()))
        if not rows:
            self.page.ctx.toast("There is no other container.")
            return
        menu_at(button, [(r["name"], lambda r=r: self.page.connect_one(self.row, r["id"], r["name"]), True, None) for r in rows[:30]])
