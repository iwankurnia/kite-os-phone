"""A compose project's page: the logs of all its containers as one (or of one of them), its containers with
what they take, and its file (Docker Desktop's view of a Compose app)."""
import os

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402

from . import compose, containers, util  # noqa: E402
from .ui_container_detail import LogsView, framed, text_view  # noqa: E402
from .ui_containers import PAGE_WIDTH, short_path, state_dot  # noqa: E402

TABS = (("logs", "Logs"), ("containers", "Containers"), ("file", "Compose file"))


class ProjectDetail(Gtk.Box):
    def __init__(self, ctx, client, project, on_back, page):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        kiteui.add_class(self, "kite-machines-detail")
        self.ctx, self.client, self.project, self.on_back, self.page = ctx, client, project, on_back, page
        self.ident = "project:" + project
        self.tab, self.on_screen, self.only, self.sig = "logs", False, "", None
        head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        top = Gtk.Box(spacing=12)
        back = kiteui.round_button("go-previous-symbolic", "Back to the containers")
        back.connect("clicked", lambda *_: self.on_back())
        back.set_valign(Gtk.Align.START)
        back.set_margin_top(4)
        top.pack_start(back, False, False, 0)
        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        titles.pack_start(kiteui.label(project, "kite-title", ellipsize=True), False, False, 0)
        self.subtitle = kiteui.label("", "kite-subtitle", ellipsize=True)
        titles.pack_start(self.subtitle, False, False, 0)
        actions = Gtk.Box(spacing=6)
        actions.set_halign(Gtk.Align.END)
        self.start = kiteui.pill_button("Start", icon="media-playback-start-symbolic")
        self.start.connect("clicked", lambda _b: self.do("start"))
        self.stop = kiteui.pill_button("Stop", icon="media-playback-stop-symbolic")
        self.stop.connect("clicked", lambda _b: self.do("stop"))
        self.restart = kiteui.round_button("view-refresh-symbolic", "Restart")
        self.restart.connect("clicked", lambda _b: self.do("restart"))
        delete = kiteui.round_button("user-trash-symbolic", "Delete the project (compose down)")
        delete.connect("clicked", lambda _b: self.group() and self.page.delete_project(self.group()))
        more = kiteui.round_button("view-more-symbolic", "More")
        more.connect("clicked", lambda b: self.group() and self.page.project_menu(b, self.group()))
        for w in (self.start, self.stop, self.restart, delete, more):
            actions.pack_start(w, False, False, 0)
        top.pack_start(kiteui.Reflow(titles, actions, lead_room=220), True, True, 0)
        head.pack_start(top, False, False, 0)
        self.tabs = kiteui.choice_or_list(kiteui.pill_group(TABS, on_change=self.show_tab, active="logs"), TABS)
        head.pack_start(self.tabs, False, False, 0)
        holder = kiteui.page(head, width=PAGE_WIDTH, scroll=False)
        holder.column.set_margin_bottom(12)
        self.pack_start(holder, False, False, 0)
        self.stack = Gtk.Stack(hhomogeneous=False)
        self.logs = LogsView(self)
        self.which = Gtk.ComboBoxText()
        self.which.get_accessible().set_name("Whose log")
        self.which_busy = False
        self.which.connect("changed", self.on_which)
        self.logs.bar.add(self.which)
        self.stack.add_named(self.logs, "logs")
        self.cards = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        kiteui.let_go(scroller).add(self.cards)
        self.stack.add_named(scroller, "containers")
        self.file = text_view("The project's compose file")
        self.stack.add_named(framed(self.file), "file")
        for child in self.stack.get_children():
            child.show()
        body = kiteui.page(self.stack, width=PAGE_WIDTH, scroll=False)
        body.column.set_margin_top(0)
        body.column.set_child_packing(self.stack, True, True, 0, Gtk.PackType.START)
        self.pack_start(body, True, True, 0)
        self.show_group()
        self.read_file()

    # ---- what LogsView asks ----
    def name(self):
        return self.project

    def members(self):
        group = self.group()
        return group["containers"] if group else []

    def running(self):
        return any(m["running"] for m in self.members())

    def log_sources(self):
        return [(m["id"], m["service"] or m["name"], None) for m in self.members() if not self.only or m["id"] == self.only]

    # ---- the project ----
    def group(self):
        return next((g for g in containers.group_rows(self.page.rows) if g["project"] == self.project), None)

    def do(self, action):
        self.page.do(action, self.members(), self.project)

    def on_event(self, _event):
        """The page reads its list again and calls rows_changed."""

    def rows_changed(self):
        if self.group() is None:
            self.on_back()
            return
        self.show_group()

    def show_group(self):
        group = self.group()
        if group is None:
            return
        members, running, busy = group["containers"], group["running"], [self.page.busy.get(m["id"]) for m in group["containers"]]
        words = next((b for b in busy if b), None) or "%d of %s running" % (running, util.plural(group["total"], "container"))
        self.subtitle.set_text(words + (" · " + short_path(group["working_dir"]) if group["working_dir"] else ""))
        self.start.set_sensitive(running < group["total"] and not any(busy))
        self.stop.set_sensitive(running > 0 and not any(busy))
        self.restart.set_sensitive(any(m["running"] or m["paused"] for m in members) and not any(busy))
        sig = [(m["id"], m["state"], m["status"], self.page.busy.get(m["id"])) for m in members]
        if sig == self.sig:
            return
        was, self.sig = self.sig, sig
        ids = [m["id"] for m in members]
        if was is None or [s[0] for s in was] != ids:
            self.which_busy = True
            self.which.remove_all()
            self.which.append("", "Every container")
            for m in members:
                self.which.append(m["id"], m["service"] or m["name"])
            if self.only not in ids:
                self.only = ""
            self.which.set_active_id(self.only)
            self.which_busy = False
        if was is not None and [(s[0], s[1]) for s in was] != [(s[0], s[1]) for s in sig]:
            self.logs.restart()                 # one came, went, started or stopped
        place = kiteui.focus_place(self.cards)
        for child in self.cards.get_children():
            child.destroy()
        card = kiteui.Card()
        for m in members:
            on = m["running"] or m["paused"]
            button = kiteui.round_button("media-playback-stop-symbolic" if on else "media-playback-start-symbolic", "Stop" if on else "Start")
            button.set_sensitive(m["id"] not in self.page.busy)
            button.connect("clicked", lambda _b, m=m, on=on: self.page.do("stop" if on else "start", [m]))
            details = kiteui.pill_button("Details")
            details.connect("clicked", lambda _b, m=m: self.page.open_detail(m["id"]))
            both = Gtk.Box(spacing=6)
            both.pack_start(button, False, False, 0)
            both.pack_start(details, False, False, 0)
            said = [self.page.busy.get(m["id"]) or m["status"], m["image"]] + [p["text"] for p in m["ports"][:3]]
            card.add_row(kiteui.Row(m["service"] or m["name"], " · ".join(said), icon=state_dot(m["kind"]), control=both))
        self.cards.pack_start(card, False, False, 0)
        self.cards.show_all()
        kiteui.focus_at(self.cards, place)

    def on_which(self, combo):
        if not self.which_busy:
            self.only = combo.get_active_id() or ""
            self.logs.restart()

    def read_file(self):
        group = self.group()
        if group is None:
            return

        def work():
            paths = [os.path.join(group["working_dir"] or "", f) for f in group["config_files"]]
            if not paths and group["working_dir"] and os.path.isdir(group["working_dir"]):
                paths = [os.path.join(group["working_dir"], n) for n in sorted(os.listdir(group["working_dir"])) if compose.is_compose_file(n)][:1]
            out = []
            for path in paths:
                try:
                    with open(path, encoding="utf-8", errors="replace") as f:
                        out.append(("# %s\n" % path if len(paths) > 1 else "") + f.read(1 << 20))
                except OSError as e:
                    out.append("# %s: %s" % (path, e.strerror))
            return "\n".join(out) or "# The project's file is not on this computer any more."
        self.ctx.run(work, lambda text: self.file.get_buffer().set_text(text))

    # ---- the page contract ----
    def shown(self):
        self.on_screen = True
        if self.tab == "logs":
            self.logs.start()

    def hidden(self):
        self.on_screen = False
        self.logs.stop()

    def close(self):
        self.hidden()

    def show_tab(self, tab):
        self.tab = tab
        self.stack.set_visible_child_name(tab)
        if tab == "logs" and self.on_screen:
            GLib.idle_add(lambda: (self.on_screen and self.tab == "logs" and self.logs.start(), False)[1])
        else:
            self.logs.stop()
