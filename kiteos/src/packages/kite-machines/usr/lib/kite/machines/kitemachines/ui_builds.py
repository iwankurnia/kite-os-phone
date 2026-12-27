"""The Builds page: build an image from a Dockerfile, watch it, and every build made here with its log
(builds.py keeps them; the engine does not).

Battery: a build that runs and is on screen is looked at every half second; nothing else is.
"""
import os
import re
import time

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

import kitetime  # noqa: E402
import kiteui  # noqa: E402

from . import builds, containers, ui_dialog, util  # noqa: E402
from .ui_containers import BulkBar, EnginePage, menu_at, short_path, state_dot, tag, toolbar  # noqa: E402
from .ui_images import DetailPage  # noqa: E402
from .ui_table import Column, Item, Line, Table, name_cell, set_sub, text_cell  # noqa: E402

COLUMNS = (Column("status", "Status", 92, keep=5), Column("steps", "Steps", 150, keep=2), Column("took", "Took", 90, keep=3, right=True),
           Column("started", "Started", containers.when_width(), keep=4))
STATES = {"running": ("Building", "accent", "busy"), "done": ("Built", None, "running"), "failed": ("Failed", "warning", "failed"),
          "stopped": ("Stopped", None, "stopped")}
FILTERS = [("all", "All"), ("done", "Built"), ("failed", "Failed")]


def took(record):
    seconds = (record.get("ended") or time.time()) - record["started"]
    return "%d:%02d" % divmod(int(max(0, seconds)), 60) if record["state"] != "stopped" else ""


def title_of(record):
    return containers._short_image(record.get("tag") or "") or os.path.basename(record["folder"].rstrip("/")) or record["folder"]


def steps_of(record):
    said = record.get("summary") or {}
    if not said.get("of"):
        return ""
    return "%d of %d steps%s" % (said["steps"], said["of"], ", %d cached" % said["cached"] if said["cached"] else "")


def build_line(page, table, record):
    words, look, dot = STATES[record["state"]]
    name = name_cell(title_of(record))
    cells = {"status": tag(words, *([look] if look else [])), "steps": text_cell(steps_of(record)), "took": text_cell(took(record), right=True),
             "started": text_cell(containers.when_words(record["started"]))}
    running = record["state"] == "running"
    if running:
        first = kiteui.round_button("media-playback-stop-symbolic", "Stop")
        first.connect("clicked", lambda _b: page.stop(record))
    else:
        first = kiteui.round_button("view-refresh-symbolic", "Build again")
        first.connect("clicked", lambda _b: page.again(record))
    more = kiteui.round_button("view-more-symbolic", "More")
    more.connect("clicked", lambda b: page.row_menu(b, record))
    line = Line(table, name, cells, check=table.new_check(title_of(record)), lead=state_dot(dot), buttons=((first, True), (more, True)))
    line.on_activate = lambda: page.open_detail(record)

    def columns(shown):
        said = [short_path(os.path.join(record["folder"], record["file"]))]
        if "status" not in shown:
            said.insert(0, words)
        set_sub(name, " · ".join(said))
    line.on_columns = columns
    columns({"status"})
    return line


class BuildsPage(EnginePage):
    EVENT_TYPES = ("image",)
    ICON = "kite-machines-build-symbolic"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.summaries = {}                     # of the builds that have ended
        self.rows, self.detail, self.ticker, self.processes, self.want_new = [], None, 0, {}, None
        self.view = Gtk.Stack(hhomogeneous=False)
        self.view.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.view.set_transition_duration(100)
        list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.view.add_named(list_box, "list")
        self.main.pack_start(self.view, True, True, 0)
        self.subtitle = kiteui.label("Images made here from a Dockerfile, and what each build said", "kite-subtitle", wrap=True)
        self.search = kiteui.search_entry("Search builds")
        self.search.set_size_request(220, -1)
        self.search.connect("search-changed", lambda *_: self.show_rows())
        self.filter = kiteui.choice_or_list(kiteui.pill_group(FILTERS, on_change=lambda *_: self.show_rows()), FILTERS)
        self.table = Table(COLUMNS, self, "builds", buttons=(2, 0), sort="started")
        if "builds" not in (ctx.prefs.get("tables") or {}):
            self.table.down = True
            self.table.make_head()
        self.table.on_menu = lambda widget, ident: self.row_menu(widget, self.row_of(ident))
        self.table.on_delete = self.forget
        self.table.on_checks = lambda idents: self.bulk.show_for(len(idents), {})
        new = kiteui.pill_button("Build an image", icon="list-add-symbolic", suggested=True)
        new.connect("clicked", lambda _b: self.new())
        main, self.main = self.main, list_box
        self.build_frame("Builds", self.subtitle, toolbar(self.search, self.filter, new))
        self.main = main
        self.body.set_spacing(12)
        self.bulk = BulkBar(self, (("delete", "Delete from the list", "user-trash-symbolic"),))
        self.note = Gtk.Box()
        for w in (self.bulk, self.table, self.note):
            self.body.pack_start(w, False, False, 0)

    def open(self, action=None, folder=None, **_kw):
        if action == "new":
            if self.client is not None:
                GLib.idle_add(lambda: (self.new(folder), False)[1])
            else:
                self.want_new = (folder,)

    def hidden(self):
        super().hidden()
        self.stop_ticker()

    def load(self, _client):
        for ident, build in list(self.processes.items()):
            if not build.running():             # (and it is reaped)
                del self.processes[ident]
        rows = builds.records()
        for r in rows:                          # (twice a second while something builds: a log that has ended is read once)
            if r["id"] not in self.summaries or r["state"] == "running":
                self.summaries[r["id"]] = builds.summary(builds.read_log(r["id"])[0])
                if r["state"] == "running":
                    r["summary"] = self.summaries.pop(r["id"])
                    continue
            r["summary"] = self.summaries[r["id"]]
        self.summaries = {r["id"]: self.summaries[r["id"]] for r in rows if r["id"] in self.summaries}
        return rows

    def show_data(self, rows):
        was = {r["id"]: r["state"] for r in self.rows}
        self.rows = rows
        self.show_rows()
        for r in rows:
            if was.get(r["id"]) == "running" and r["state"] in ("done", "failed"):
                if r["state"] == "done":
                    self.ctx.toast("Built %s" % title_of(r), "Run", lambda r=r: self.run(r))
                else:
                    self.ctx.toast("Building %s failed" % title_of(r), "Show", lambda r=r: self.open_detail(r))
        if self.detail is not None:
            row = self.row_of(self.detail.record["id"])
            if row is None:
                self.close_detail()
            else:
                self.detail.show_record(row)
        if any(r["state"] == "running" for r in rows) and self.on_screen:
            if not self.ticker:
                self.ticker = GLib.timeout_add(500, self.tick)
        else:
            self.stop_ticker()
        if self.want_new:
            folder, self.want_new = self.want_new[0], None
            GLib.idle_add(lambda: (self.new(folder), False)[1])

    def stop_ticker(self):
        if self.ticker:
            GLib.source_remove(self.ticker)
            self.ticker = 0

    def tick(self):
        self.ctx.sampled()
        self.refresh()
        return True

    def show_rows(self):
        text, which = self.search.get_text().strip().lower(), self.filter.get_active_id()
        rows = [r for r in self.rows if (which == "all" or r["state"] == which) and all(
            w in (title_of(r) + " " + r["folder"] + " " + r["file"]).lower() for w in text.split())]
        for child in self.note.get_children():
            child.destroy()
        if not self.rows:
            from . import ui_examples
            self.note.pack_start(ui_examples.explain(
                self.ICON, "Build your own image",
                "A Dockerfile says step by step how an image is made: from which image it begins, which files are copied in, what is "
                "installed. Choose the folder it is in; the steps, and what went wrong, are kept here.",
                (("Choose a folder…", self.new, True), ("Try a small example", self.example))), True, True, 0)
        elif not rows:
            self.note.pack_start(kiteui.empty_state("edit-find-symbolic", "Nothing matches", "No build is like that."), True, True, 0)
        self.note.show_all()
        self.table.set_visible(bool(rows))
        self.table.set_rows([Item(r["id"], (r["state"], steps_of(r), took(r), containers.when_words(r["started"])), lambda _i, r=r: build_line(self, self.table, r),
                                  sort={"name": title_of(r).lower(), "status": r["state"], "steps": (r["summary"] or {}).get("of") or 0,
                                        "took": (r.get("ended") or time.time()) - r["started"], "started": r["started"]}) for r in rows])

    def row_of(self, ident):
        return next((r for r in self.rows if r["id"] == ident), None)

    # ---- its page ----
    def open_detail(self, record):
        self.close_detail()
        self.detail = BuildDetail(self, record)
        self.view.add_named(self.detail, "detail")
        self.detail.show_all()
        self.view.set_visible_child(self.detail)

    def close_detail(self):
        detail, self.detail = self.detail, None
        if detail is not None:
            self.view.set_visible_child_name("list")
            detail.destroy()

    # ---- actions ----
    def example(self):
        """A folder with a small Dockerfile of the person's own to play with, then the dialog."""
        path = os.path.join(os.path.expanduser("~"), "Machines example")
        try:
            os.makedirs(path, exist_ok=True)
            for name, text in (("Dockerfile", "# A web server with a page of your own\nFROM nginx:alpine\nCOPY index.html /usr/share/nginx/html/\n"),
                               ("index.html", "<!doctype html>\n<title>Hello</title>\n<h1>Hello from KiteOS Machines</h1>\n")):
                if not os.path.exists(os.path.join(path, name)):
                    with open(os.path.join(path, name), "w", encoding="utf-8") as f:
                        f.write(text)
        except OSError as e:
            self.ctx.toast("Could not write %s: %s" % (short_path(path), e.strerror))
            return
        self.new(path, tag_="my-first-image:latest")

    def new(self, folder=None, record=None, tag_=""):
        if self.client is None:
            return
        if not folder and record is None:
            chosen = ui_dialog.choose(self.ctx, "The folder with the Dockerfile", folders=True)
            if not chosen:
                return
            folder = chosen[0]
        record = dict(record or {"folder": folder, "file": "", "tag": tag_})
        dialog, box = ui_dialog.frame(self.ctx, "Build an image", "From %s. The whole folder is sent to the engine; a .dockerignore file "
                                      "leaves things out." % short_path(record["folder"]))
        found = builds.find_files(record["folder"])
        if record["file"] and record["file"] not in found:
            found.insert(0, record["file"])
        which = Gtk.ComboBoxText.new_with_entry()
        for name in found:
            which.append_text(name)
        which.get_child().set_text(record["file"] or (found[0] if found else ""))
        kiteui.add_class(which.get_child(), "kite-mono")
        ui_dialog.field(box, "Dockerfile", which, None if found else "There is none in that folder: name one, or choose another folder.")
        guess = re.sub(r"[^a-z0-9._-]+", "-", os.path.basename(record["folder"].rstrip("/")).lower()).strip("-._") or "my-image"
        name = ui_dialog.entry(record.get("tag") or guess + ":latest")
        ui_dialog.field(box, "Name of the image", name)
        from .ui_run import ListField
        args = ListField("NAME=value", "Add a build argument")
        for pair in record.get("args") or ():
            args.add_line(pair)
        ui_dialog.field(box, "Build arguments", args)
        target = ui_dialog.entry(record.get("target"), "The last one when empty")
        ui_dialog.field(box, "Stage", target)
        checks = []
        for key, text in (("fresh", "Do every step again, also those that did not change"), ("pull", "Get newer versions of the images it begins from")):
            check = Gtk.CheckButton(active=bool(record.get(key)))
            check.add(kiteui.label(text, wrap=True))
            box.pack_start(check, False, False, 0)
            checks.append((key, check))
        error = kiteui.label("", "kite-error-text", wrap=True)
        error.set_no_show_all(True)
        box.pack_start(error, False, False, 0)
        ok = ui_dialog.ask(dialog, "Build")
        while ok:
            try:
                file = which.get_child().get_text().strip()
                if not file or not os.path.isfile(os.path.join(record["folder"], file)):
                    raise ValueError("There is no file %s in the folder." % (file or "with that name"))
                text = name.get_text().strip()
                if text:
                    ref, version, digest = containers.parse_ref(text)
                    if digest or ref != ref.lower():
                        raise ValueError("An image's name is written in small letters, without a digest.")
                    text = "%s:%s" % (ref, version)
                pairs = ["%s=%s" % containers.parse_env(v) for _e, v in args.values()]
                record.update(file=file, tag=text, args=pairs, target=target.get_text().strip(), **{k: c.get_active() for k, c in checks})
                break
            except ValueError as e:
                error.set_text(str(e))
                error.show()
                ok = dialog.run() == Gtk.ResponseType.OK
        dialog.destroy()
        if ok:
            self.begin(record)

    def begin(self, record):
        client = self.client
        record = {k: record.get(k) for k in ("folder", "file", "tag", "args", "target", "fresh", "pull")}

        def done(build):
            self.processes[build.id] = build
            self.close_detail()
            rows = builds.records()
            for r in rows:
                r["summary"] = {}
            self.show_data(rows)
            row = self.row_of(build.id)
            if row is not None:
                self.open_detail(row)
        self.ctx.run(lambda: builds.start(client, record), done, lambda e: self.ctx.toast("Could not start the build: %s" % e))

    def again(self, record):
        self.begin(record)

    def stop(self, record):
        builds.stop(record["pid"])
        self.queue_refresh(300)

    def run(self, record):
        from . import ui_run
        ui_run.run_dialog(self.ctx, self.client, (record.get("summary") or {}).get("image") if not record.get("tag") else containers._short_image(record["tag"]))

    def forget(self, idents):
        rows = [r for r in map(self.row_of, idents) if r and r["state"] != "running"]
        if rows and kiteui.confirm(self.ctx.window, "Delete %s from the list?" % (title_of(rows[0]) if len(rows) == 1 else "%d builds" % len(rows)),
                                   "The record and its log go; the image stays.", ok="Delete", destructive=True):
            for r in rows:
                builds.forget(r["id"])
            self.refresh()

    def on_bulk(self, _action):
        self.forget(self.table.checked())

    def row_menu(self, button, record, here=False):
        if record is None:
            return
        running = record["state"] == "running"
        items = [] if here else [("View details", lambda: self.open_detail(record), True, "text-x-generic-symbolic")]
        items += [
            ("Build again", lambda: self.again(record), not running, "view-refresh-symbolic"),
            ("Build again with changes…", lambda: self.new(record=record), not running, None),
            ("Run the image…", lambda: self.run(record), record["state"] == "done", "media-playback-start-symbolic"),
            ("View the image", lambda: self.ctx.show_page("images", image=record["summary"]["image"] or record["tag"]), record["state"] == "done", None),
            None,
            ("Open its folder", lambda: self.ctx.open_uri(GLib.filename_to_uri(record["folder"], None)), os.path.isdir(record["folder"]), "folder-open-symbolic"),
            ("Copy the command", lambda: self.copy_command(record), True, "edit-copy-symbolic"),
            None,
            ("Delete from the list…", lambda: self.forget([record["id"]]), not running, "user-trash-symbolic")]
        menu_at(button, items)

    def copy_command(self, record):
        import shlex
        from gi.repository import Gdk

        class Docker:
            host_uri = ""

            @staticmethod
            def cli():
                return "docker"
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(" ".join(shlex.quote(a) for a in builds.argv(Docker, record)), -1)
        self.ctx.toast("Copied the docker build command")


class BuildDetail(DetailPage):
    def __init__(self, page, record):
        from .ui_container_detail import ERROR_LINE, Finder, GroupsView, framed, search_bar, text_view, theme_colour
        self.page, self.record, self.offset, self.state = page, record, 0, None
        self.error_line = ERROR_LINE
        self.first = kiteui.pill_button("Build again", icon="view-refresh-symbolic")
        self.first.connect("clicked", lambda _b: page.again(self.record))
        self.halt = kiteui.pill_button("Stop", icon="media-playback-stop-symbolic")
        self.halt.connect("clicked", lambda _b: page.stop(self.record))
        self.run = kiteui.pill_button("Run", icon="media-playback-start-symbolic", suggested=True)
        self.run.connect("clicked", lambda _b: page.run(self.record))
        more = kiteui.round_button("view-more-symbolic", "More")
        more.connect("clicked", lambda b: page.row_menu(b, self.record, here=True))
        super().__init__(title_of(record), "", page.close_detail, "Back to the builds", [("log", "Log"), ("source", "Dockerfile"), ("info", "Info")],
                         (self.halt, self.first, self.run, more))
        for b in (self.halt, self.run, self.first):
            b.set_no_show_all(True)
            b.get_child().show_all()
        self.bar = Gtk.ProgressBar()
        self.bar.set_no_show_all(True)
        self.problem = kiteui.banner("", "error")
        self.problem.set_no_show_all(True)
        self.log = text_view("What the build said")
        self.log.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        buf = self.log.get_buffer()
        self.step_tag = buf.create_tag("step", weight=600)
        self.err_tag = buf.create_tag("error", foreground_rgba=theme_colour(self.log, "kite_danger_text", "#c42b1c"))
        entry, count = search_bar("Search the log")
        self.finder = Finder(self.log, entry, count)
        copy = kiteui.round_button("edit-copy-symbolic", "Copy the log")
        copy.connect("clicked", lambda _b: self.copy())
        log_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        log_box.pack_start(toolbar(entry, count, copy), False, False, 0)
        log_box.pack_start(self.bar, False, False, 0)
        log_box.pack_start(self.problem, False, False, 0)
        self.scroller = framed(self.log)
        log_box.pack_start(self.scroller, True, True, 0)
        self.source = text_view("The Dockerfile as it is now")
        self.info = GroupsView(page.ctx, "The record of the build")
        self.add_tab("log", log_box)
        self.add_tab("source", framed(self.source))
        self.add_tab("info", self.info)
        self.show_record(record)

    def copy(self):
        from gi.repository import Gdk
        buf = self.log.get_buffer()
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False), -1)
        self.page.ctx.toast("Copied the log")

    def show_record(self, record):
        self.record = record
        state, said = record["state"], record.get("summary") or {}
        self.subtitle.set_text(" · ".join(x for x in (
            STATES[state][0], "%s ago" % util.duration(time.time() - record["ended"]) if state in ("done", "failed") else "",
            "took " + took(record) if state in ("done", "failed") else took(record), steps_of(record), short_path(record["folder"])) if x))
        self.halt.set_visible(state == "running")
        self.first.set_visible(state != "running")
        self.run.set_visible(state == "done")
        self.bar.set_visible(state == "running")
        if state == "running":
            if said.get("of"):
                self.bar.set_fraction((said["steps"] - 1) / float(said["of"]))
            else:
                self.bar.pulse()
        self.read_more()
        if state != self.state:
            self.state = state
            words = self.problem.get_children()[0]
            if state == "failed":
                words.set_text(said.get("error") or "It failed (exit code %s). The end of the log says why." % record.get("code"))
                words.show()
            elif state == "stopped":
                words.set_text("It was stopped.")
                words.show()
            self.problem.set_visible(state in ("failed", "stopped"))
            try:
                with open(os.path.join(record["folder"], record["file"]), encoding="utf-8", errors="replace") as f:
                    text = f.read(1 << 20)
            except OSError as e:
                text = "# %s: %s" % (record["file"], e.strerror)
            self.source.get_buffer().set_text(text)
            facts = [("Image", record.get("tag")), ("Image ID", said.get("image")), ("Folder", record["folder"]), ("Dockerfile", record["file"]),
                     ("Stage", record.get("target")), ("Started", kitetime.at("%-d %b %Y, ", record["started"], seconds=True)),
                     ("Took", took(record)), ("Steps", steps_of(record)), ("Cache", "Not used" if record.get("fresh") else "Used"),
                     ("Engine", record.get("engine"))]
            groups = [("General", [(k, str(v)) for k, v in facts if v])]
            if record.get("args"):
                groups.append(("Build arguments", [tuple(a.partition("=")[::2]) for a in record["args"]]))
            self.info.set_info({k: v for k, v in record.items() if k not in ("ticks", "pid")}, groups)

    def read_more(self):
        text, self.offset = builds.read_log(self.record["id"], self.offset)
        if not text:
            return
        adj, buf = self.scroller.get_vadjustment(), self.log.get_buffer()
        at_end = adj.get_value() >= adj.get_upper() - adj.get_page_size() - 24
        start = buf.get_end_iter().get_offset()
        buf.insert(buf.get_end_iter(), text)
        for pattern, look in ((re.compile(r"^(\[\d+/\d+\] )?(STEP|Step) \d+/\d+.*$|^#\d+ \[.*$", re.MULTILINE), self.step_tag), (self.error_line, self.err_tag)):
            for match in pattern.finditer(text):
                buf.apply_tag(look, buf.get_iter_at_offset(start + match.start()), buf.get_iter_at_offset(start + match.end()))
        if at_end:
            GLib.idle_add(lambda: (adj.set_value(adj.get_upper()), False)[1], priority=GLib.PRIORITY_LOW)
