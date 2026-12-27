"""The Images page: the images on this computer (one row per tag), Pull an
image (with its progress), Search Docker Hub, Run…, push, tags, to and from
files, Delete and Remove unused; an image's own page has its layers, what
it runs and the containers made from it.

    pull_dialog(ctx, client, ref="")       also for the Overview and the Run dialog
    search_dialog(ctx, client)             Docker Hub, through the engine's /images/search

Battery: the engine's /events stream (images and containers) while the page
is on screen; nothing else runs.
"""
import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402

from . import containers, details, engine, ui_dialog, util  # noqa: E402
from .ui_containers import BulkBar, EnginePage, PAGE_WIDTH, menu_at, state_dot, tag, toolbar, words  # noqa: E402
from .ui_table import Column, Item, Line, Table, name_cell, set_sub, text_cell  # noqa: E402


# ------------------------------------------------------------------- pull --
def pull_dialog(ctx, client, ref="", done=None):
    dialog, box = ui_dialog.frame(ctx, "Pull an image",
                                "From Docker Hub unless the name says another registry "
                                "(ghcr.io/…, quay.io/…).")
    entry = Gtk.Entry(text=ref or "", placeholder_text="nginx:alpine")
    kiteui.add_class(entry, "kite-field")
    entry.set_width_chars(20)
    entry.set_max_width_chars(40)
    entry.connect("activate", lambda *_: dialog.response(Gtk.ResponseType.OK))
    box.pack_start(entry, False, False, 0)
    error = kiteui.label("", "kite-error-text", wrap=True)
    error.set_no_show_all(True)
    box.pack_start(error, False, False, 0)
    progress = Gtk.ProgressBar()
    progress.set_no_show_all(True)
    box.pack_start(progress, False, False, 0)
    status = kiteui.label("", "kite-muted", wrap=True)
    status.set_no_show_all(True)
    box.pack_start(status, False, False, 0)
    hub = kiteui.pill_button("Search Docker Hub…", icon="system-search-symbolic")
    hub.set_halign(Gtk.Align.START)
    hub.connect("clicked", lambda _b: (dialog.response(Gtk.ResponseType.CANCEL), search_dialog(ctx, client)))
    box.pack_start(hub, False, False, 0)
    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
    pull = dialog.add_button("Pull", Gtk.ResponseType.OK)
    kiteui.add_class(pull, "suggested-action")
    dialog.set_default_response(Gtk.ResponseType.OK)
    kiteui.dialog_look(dialog)
    state = {"stream": None, "closed": False}

    def finish(name, ok_words):
        state["closed"] = True
        dialog.destroy()
        ctx.toast(ok_words, "Run", lambda: _run(ctx, client, name))
        if done is not None:
            done(name)

    def response(_d, answer):
        if answer != Gtk.ResponseType.OK:
            state["closed"] = True
            if state["stream"] is not None:
                state["stream"].close()
            dialog.destroy()
            return
        if state["stream"] is not None:
            return
        name = entry.get_text().strip()
        try:
            containers.parse_ref(name)
        except ValueError as e:
            error.set_text(str(e))
            error.show()
            return
        error.hide()
        entry.set_sensitive(False)
        hub.hide()
        pull.set_sensitive(False)
        progress.set_fraction(0)
        progress.show()
        status.set_text("Asking the registry…")
        status.show()
        tracker = containers.PullProgress()

        def on_item(obj):
            GLib.idle_add(step, obj)

        def step(obj):
            if state["closed"]:
                return False
            tracker.feed(obj)
            fraction = tracker.fraction()
            if fraction is None:
                progress.pulse()
            else:
                progress.set_fraction(fraction)
            status.set_text(tracker.words())
            return False

        def on_end(err):
            GLib.idle_add(ended, err)

        def ended(err):
            if state["closed"]:
                return False
            state["stream"] = None
            problem = words(err) if err is not None else tracker.error
            if problem:
                problem = containers.pull_error_words(name, problem)
            if problem:
                progress.hide()
                status.hide()
                error.set_text(problem)
                error.show()
                entry.set_sensitive(True)
                hub.show()
                pull.set_sensitive(True)
                return False
            short = containers._short_image(name)
            finish(name, "Pulled %s" % short if "up to date" not in (tracker.status or "").lower()
                   else "%s is up to date" % short)
            return False
        try:
            state["stream"] = client.pull(name, on_item, on_end)
        except ValueError as e:
            ended(e)

    dialog.connect("response", response)
    dialog.show_all()
    entry.grab_focus()
    return dialog


def _run(ctx, client, ref):
    from . import ui_run
    ui_run.run_dialog(ctx, client, ref)


# ----------------------------------------------------------------- search --
def search_dialog(ctx, client):
    dialog, box = ui_dialog.frame(ctx, "Search Docker Hub",
                                "Images other people made. Official images are kept by Docker and the projects.")
    dialog.set_default_size(*kiteui.fit_to_screen(620, 560, ctx.window))
    entry = kiteui.search_entry("Search, for example postgres")
    box.pack_start(entry, False, False, 0)
    status = kiteui.label("", "kite-muted", wrap=True)
    box.pack_start(status, False, False, 0)
    results = kiteui.Card()
    scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
    kiteui.let_go(scroller).add(results)
    scroller.set_vexpand(True)
    box.pack_start(scroller, True, True, 0)
    close = dialog.add_button("Close", Gtk.ResponseType.CLOSE)
    close.set_can_default(False)
    kiteui.dialog_look(dialog)
    state = {"asked": 0, "closed": False, "source": 0}

    def show(rows, term, asked):
        if state["closed"] or asked != state["asked"]:
            return
        results.clear()
        if not rows:
            status.set_text("Nothing on Docker Hub is called “%s”." % term)
            return
        status.set_text("%s for “%s”" % (util.plural(len(rows), "image"), term))
        for r in rows:
            line = Gtk.Box(spacing=8)
            if r["official"]:
                line.pack_start(tag("Official", "accent"), False, False, 0)
            if r["stars"]:
                line.pack_start(kiteui.label("%s stars" % _count(r["stars"]), "kite-muted", "kite-small"),
                                False, False, 0)
            text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            title = kiteui.label(r["name"], "kite-row-title", ellipsize=True)
            text.pack_start(title, False, False, 0)
            if r["description"]:
                text.pack_start(kiteui.label(r["description"], "kite-row-subtitle", wrap=True), False, False, 0)
            text.pack_start(line, False, False, 0)
            buttons = Gtk.Box(spacing=4)
            get = kiteui.pill_button("Pull", compact=True)
            get.connect("clicked", lambda _b, n=r["name"]: (dialog.destroy(), pull_dialog(ctx, client, n + ":latest")))
            run = kiteui.round_button("media-playback-start-symbolic", "Run it")
            run.connect("clicked", lambda _b, n=r["name"]: (dialog.destroy(), _run(ctx, client, n)))
            buttons.pack_start(run, False, False, 0)
            buttons.pack_start(get, False, False, 0)
            row = Gtk.ListBoxRow(activatable=False, selectable=False)
            holder = Gtk.Box(spacing=12)
            kiteui.add_class(holder, "kite-row")
            holder.pack_start(kiteui.icon_image("kite-machines-image-symbolic", 20), False, False, 0)
            holder.pack_start(kiteui.Reflow(text, buttons, lead_room=220), True, True, 0)
            row.add(holder)
            results.add_row(row)
        results.show_all()

    def ask():
        state["source"] = 0
        term = entry.get_text().strip()
        state["asked"] += 1
        asked = state["asked"]
        if len(term) < 2:
            results.clear()
            status.set_text("")
            return False
        status.set_text("Searching…")

        def failed(e):
            if not state["closed"] and asked == state["asked"]:
                status.set_text(words(e))
            return False
        ctx.run(lambda: client.search(term, 25), lambda rows: show(rows, term, asked), failed)
        return False

    def changed(_e):
        # one search 0.4 s after the last key, not one per key
        if state["source"]:
            GLib.source_remove(state["source"])
        state["source"] = GLib.timeout_add(400, ask)

    def response(d, _a):
        state["closed"] = True
        if state["source"]:
            GLib.source_remove(state["source"])
        d.destroy()
    entry.connect("search-changed", changed)
    entry.connect("activate", lambda *_: ask())
    dialog.connect("response", response)
    dialog.show_all()
    entry.grab_focus()
    return dialog


def _count(n):
    if n >= 1000000:
        return "%.1fM" % (n / 1e6)
    if n >= 1000:
        return "%.1fk" % (n / 1e3) if n < 10000 else "%dk" % (n // 1000)
    return str(n)


# ------------------------------------------------------------ remove unused --
def prune_dialog(ctx):
    """Ask what Remove unused takes: None (cancelled), False (untagged
    images only) or True (every image no container uses)."""
    dialog, box = ui_dialog.frame(ctx, "Remove unused images",
                                "Containers keep the images they use. What came from a registry can be pulled again; what was made on this "
                                "computer only built again.")
    explain = kiteui.label("", "kite-muted", wrap=True)

    def say(key):
        explain.set_text("Images with no name left, made by pulls and builds of a newer version."
                         if key == "dangling" else
                         "Also every named image that no container (running or stopped) uses, those made on this computer too.")
    choice = kiteui.pill_group([("dangling", "Untagged images"), ("all", "Every image not in use")],
                               on_change=say, active="dangling")
    choice.set_halign(Gtk.Align.START)
    box.pack_start(choice, False, False, 0)
    box.pack_start(explain, False, False, 0)
    say("dangling")
    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
    ok = dialog.add_button("Remove", Gtk.ResponseType.OK)
    kiteui.add_class(ok, "destructive-action")
    kiteui.dialog_look(dialog)
    dialog.show_all()
    answer = dialog.run()
    result = None if answer != Gtk.ResponseType.OK else (choice.get_active_id() == "all")
    dialog.destroy()
    return result


# ------------------------------------------------------------------- page --
COLUMNS = (Column("short_id", "Image ID", 104, keep=1, shown=False), Column("status", "Status", 92, keep=4),
           Column("created", "Created", 118, keep=3), Column("size", "Size", 76, keep=6, right=True))
FILTERS = [("all", "All"), ("used", "In use"), ("unused", "Unused"), ("dangling", "Untagged")]
TAR = ("Archives of images", ("*.tar", "*.tar.gz", "*.tgz", "*.tar.xz"))


def status_of(row):
    return "In use" if row["in_use"] else "Untagged" if row["dangling"] else "Unused"


def image_line(page, table, row):
    name = name_cell(row["title"])
    cells = {"short_id": text_cell(row["short_id"], "kite-mono"),
             "status": tag(status_of(row), *(["accent"] if row["in_use"] else [])),
             "created": text_cell(util.ago(row["created"]) if row["created"] else ""),
             "size": text_cell(util.size(row["size"]), right=True)}
    if row["used_by"]:
        cells["status"].set_tooltip_text("Used by " + ", ".join(row["used_by"]))
    run = kiteui.round_button("media-playback-start-symbolic", "Run a container from it")
    run.connect("clicked", lambda *_: page.run(row))
    delete = kiteui.round_button("user-trash-symbolic", "Delete")
    delete.connect("clicked", lambda _b: page.delete_images([row]))
    more = kiteui.round_button("view-more-symbolic", "More")
    more.connect("clicked", lambda b: page.row_menu(b, row))
    line = Line(table, name, cells, check=table.new_check(row["title"]), lead=kiteui.icon_image("kite-machines-image-symbolic", 16),
                buttons=((run, True), (delete, False), (more, True)))
    line.on_activate = lambda: page.open_detail(row)

    def columns(shown):
        said = ["was " + row["repo"]] if row["dangling"] and row["repo"] else []
        for key, text in (("status", status_of(row) if row["in_use"] else ""), ("size", util.size(row["size"])),
                          ("created", util.ago(row["created"]))):
            if key not in shown and text:
                said.append(text)
        set_sub(name, " · ".join(said) or row["short_id"])
    line.on_columns = columns
    columns({"status", "size", "created"})
    return line


class ImagesPage(EnginePage):
    EVENT_TYPES = ("image", "container")
    ICON = "kite-machines-image-symbolic"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.rows = []
        self.want_action = self.want_image = self.detail = None
        self.view = Gtk.Stack(hhomogeneous=False)
        self.view.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.view.set_transition_duration(100)
        list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.view.add_named(list_box, "list")
        self.main.pack_start(self.view, True, True, 0)
        self.subtitle = kiteui.label("", "kite-subtitle", wrap=True)
        self.search = kiteui.search_entry("Search images")
        self.search.set_size_request(200, -1)
        self.search.connect("search-changed", lambda *_: self.show_rows())
        self.filter = kiteui.choice_or_list(kiteui.pill_group(FILTERS, on_change=lambda *_: self.show_rows()), FILTERS)
        self.table = Table(COLUMNS, self, "images", buttons=(2, 1))
        self.table.on_menu = lambda widget, ident: self.row_menu(widget, self.row_of(ident))
        self.table.on_delete = lambda idents: self.delete_images([self.row_of(i) for i in idents])
        self.table.on_checks = self.on_checks
        columns = kiteui.round_button("kite-machines-columns-symbolic", "Columns", flat=False)
        columns.connect("clicked", self.table.columns_menu)
        pull = kiteui.pill_button("Pull an image", icon="kite-machines-pull-symbolic", suggested=True)
        pull.connect("clicked", lambda *_: self.pull())
        more = kiteui.round_button("view-more-symbolic", "More", flat=False)
        more.connect("clicked", lambda b: menu_at(b, [
            ("Search Docker Hub…", self.hub, True, "system-search-symbolic"),
            ("Build an image…", lambda: self.ctx.show_page("builds", action="new"), True, "kite-machines-build-symbolic"),
            ("Import from a file…", self.load_file, True, "document-open-symbolic"),
            None,
            ("Remove unused…", self.prune, True, "kite-machines-clean-symbolic")]))
        main, self.main = self.main, list_box
        self.build_frame("Images", self.subtitle, toolbar(self.search, self.filter, columns, more, pull))
        self.main = main
        self.body.set_spacing(12)
        self.bulk = BulkBar(self, (("save", "Save to a file", "document-save-symbolic"), ("delete", "Delete", "user-trash-symbolic")))
        self.note = Gtk.Box()
        for w in (self.bulk, self.table, self.note):
            self.body.pack_start(w, False, False, 0)

    # ---- the page contract ----
    def open(self, action=None, image=None, **_kw):
        """action="pull": the Pull dialog; "search": Docker Hub; image=ID or name: its page."""
        if image:
            self.want_image = image
            if self.client is not None and self.rows:
                self.open_wanted()
        if action in ("pull", "search"):
            if self.client is None:
                self.want_action = action
            else:
                GLib.idle_add(lambda: (self.do_action(action), False)[1])

    def do_action(self, action):
        if action == "pull":
            self.pull()
        elif action == "search":
            self.hub()

    def open_wanted(self):
        wanted, self.want_image = self.want_image, None
        bare = containers._bare(wanted)
        row = next((r for r in self.rows if containers._bare(r["id"]) == bare or wanted in (r["ref"], r["title"])
                    or (len(bare) >= 12 and containers._bare(r["id"]).startswith(bare))), None)
        if row is not None:
            self.open_detail(row)
        else:
            self.ctx.toast("That image is not on this computer any more.")

    def load(self, client):
        self.containers = client.containers(all=True)
        return containers.image_rows(client.images(), self.containers)

    def show_data(self, rows):
        self.rows = rows
        total = sum({r["id"]: r["size"] for r in rows}.values())
        count = len({r["id"] for r in rows})
        self.subtitle.set_text("%s · %s · %s" % (util.plural(count, "image"), util.size(total) or "0 B",
                                                 self.client.title) if rows else self.client.title)
        self.show_rows()
        self.tell_containers(self.containers)
        if self.want_image:
            self.open_wanted()
        if self.want_action:
            action, self.want_action = self.want_action, None
            GLib.idle_add(lambda: (self.do_action(action), False)[1])
        if self.detail is not None:
            if not any(r["id"] == self.detail.ident for r in rows):
                self.close_detail()
            else:
                self.detail.load()

    def show_rows(self):
        if self.client is None:
            return
        text, which = self.search.get_text().strip().lower(), self.filter.get_active_id()
        fits = {"all": lambda r: True, "used": lambda r: r["in_use"], "unused": lambda r: not r["in_use"], "dangling": lambda r: r["dangling"]}
        rows = [r for r in self.rows if fits[which](r) and all(w in (r["title"] + " " + r["short_id"]).lower() for w in text.split())]
        for child in self.note.get_children():
            child.destroy()
        if not self.rows:
            from . import ui_examples
            self.note.pack_start(ui_examples.explain(
                self.ICON, "No images yet",
                "An image is what a container is made from: a small system with one app in it. Pull one from Docker Hub, "
                "such as nginx or postgres, build your own from a Dockerfile, or bring one from another computer in a file.",
                (("Pull an image", self.pull, True), ("Search Docker Hub", self.hub),
                 ("Build an image…", lambda: self.ctx.show_page("builds", action="new")), ("Import from a file…", self.load_file))), True, True, 0)
        elif not rows:
            self.note.pack_start(kiteui.empty_state(
                "edit-find-symbolic", "Nothing matches", "No image's name or ID has “%s”." % text if text else
                {"used": "No container uses an image.", "unused": "Every image is used by a container.",
                 "dangling": "Every image has a name."}[which]), True, True, 0)
        self.note.show_all()
        self.table.set_visible(bool(rows))
        self.table.set_rows([Item(r["id"] + " " + r["ref"], (r["title"], r["in_use"], tuple(r["used_by"]), r["size"], util.ago(r["created"])),
                                  lambda _i, r=r: image_line(self, self.table, r),
                                  sort=dict(r, name=r["title"].lower(), status=status_of(r))) for r in rows])

    def row_of(self, ident):
        return next((r for r in self.rows if r["id"] + " " + r["ref"] == ident), None)

    def on_checks(self, idents):
        rows = [self.row_of(i) for i in idents]
        size = sum({r["id"]: r["size"] for r in rows if r}.values())
        self.bulk.show_for(len(rows), {}, " · %s" % util.size(size) if size else "")

    def on_bulk(self, action):
        rows = [r for r in (self.row_of(i) for i in self.table.checked()) if r]
        if action == "delete":
            self.delete_images(rows)
        else:
            self.save_file(rows)

    # ---- its page ----
    def open_detail(self, row):
        self.close_detail()
        self.detail = ImageDetail(self, row)
        self.view.add_named(self.detail, "detail")
        self.detail.show_all()
        self.view.set_visible_child(self.detail)

    def close_detail(self):
        detail, self.detail = self.detail, None
        if detail is not None:
            self.view.set_visible_child_name("list")
            detail.destroy()

    # ---- actions ----
    def run(self, row):
        _run(self.ctx, self.client, row["title"] if not row["dangling"] else row["id"])

    def pull(self, ref=""):
        if self.client is not None:
            pull_dialog(self.ctx, self.client, ref, done=lambda _n: self.queue_refresh(100))

    def hub(self):
        if self.client is not None:
            search_dialog(self.ctx, self.client)

    def push(self, row):
        text = kiteui.ask_text(self.ctx.window, "Push an image", "To which name? The part before the first / says the registry; "
                               "without one it is Docker Hub, where it begins with your account's name.", ok="Push", value=row["title"])
        if not text:
            return
        client, target = self.client, text.strip()
        try:
            name, version, digest = containers.parse_ref(target)
            if digest:
                raise ValueError("A name to push to has no digest.")
        except ValueError as e:
            self.ctx.toast(str(e))
            return

        def work(say, box):
            tagged = target not in (row["title"], row["ref"]) and not any(r["title"] == target or r["ref"] == target for r in self.rows)
            if tagged:
                client.tag_image(row["id"], name, version)
            tracker = containers.PullProgress()

            def step(obj):
                tracker.feed(obj)
                say(tracker.words())
            try:
                client.push_sync("%s:%s" % (name, version), step, box)
            except engine.EngineError as e:
                if tagged:                      # the name was for this push only
                    try:
                        client.remove_image("%s:%s" % (name, version))
                    except engine.EngineError:
                        pass
                raise engine.EngineError(containers.push_error_words(target, str(e))) from None
        ui_dialog.job(self.ctx, "Pushing %s" % target, work, lambda _r: self.ctx.toast("Pushed %s" % target), "Asking the registry…")

    def save_file(self, rows):
        rows = [r for r in rows if r]
        if not rows or self.client is None:
            return
        name = rows[0]["title"].replace("/", "-").replace(":", "-") if len(rows) == 1 else "images"
        path = ui_dialog.save_as(self.ctx, "Save %s to a file" % (rows[0]["title"] if len(rows) == 1 else "%d images" % len(rows)),
                                 "%s.tar" % name)
        if path:
            client = self.client
            refs = [r["ref"] if not r["dangling"] else r["id"] for r in rows]
            ui_dialog.job(self.ctx, "Saving to %s" % path.rsplit("/", 1)[-1], lambda _say, box: client.save_image(refs, path, box),
                          lambda _r: self.ctx.toast("Saved. Import from a file, or docker load, brings it to another computer."))

    def load_file(self):
        if self.client is None:
            return
        paths = ui_dialog.choose(self.ctx, "Import images from a file", pattern=TAR, ok="Import")
        if paths:
            client = self.client
            ui_dialog.job(self.ctx, "Importing %s" % paths[0].rsplit("/", 1)[-1], lambda _say, box: client.load_image(paths[0], box),
                          lambda names: (self.ctx.toast("Imported %s" % (", ".join(containers._short_image(n) for n in names[:3]) or "it")),
                                         self.queue_refresh(50)))

    def delete_images(self, rows):
        rows = [r for r in rows if r]
        if not rows:
            return
        rows, kept = containers.images_to_delete(rows, self.rows)

        def called(r):
            return r["title"] if not r["dangling"] else "the untagged image %s" % r["short_id"]
        users = sorted({u for r in kept for u in r["used_by"]})
        by = ", ".join(users[:6]) + (" and %d more" % (len(users) - 6) if len(users) > 6 else "") if users else "a container of another program"
        if not rows:
            if not users:
                self.ctx.toast("%s is used by %s and stays." % (called(kept[0]), by))
            elif kiteui.confirm(self.ctx.window, "%s is in use" % called(kept[0]).capitalize() if kept[0]["dangling"] and len(kept) == 1 else
                                "%s is in use" % called(kept[0]) if len(kept) == 1 else "They are in use",
                                "Delete %s first: the image of a container stays while the container is there, also when it is stopped." % by,
                                ok="Show the containers"):
                self.ctx.show_page("containers", search=users[0] if len(users) == 1 else kept[0]["title"] if len(kept) == 1 and not kept[0]["dangling"] else "")
            return
        one = len(rows) == 1
        text = containers.again_words(rows, self.rows)
        if not one:
            text = ", ".join(r["title"] if not r["dangling"] else r["short_id"] for r in rows[:6]) + (" and %d more" % (len(rows) - 6) if len(rows) > 6 else "") + ". " + text
        if kept:
            text += (" %s is used by %s and stays." % (called(kept[0]), by) if len(kept) == 1 else
                     " %d of those you chose are used by %s and stay." % (len(kept), by))
        if not kiteui.confirm(self.ctx.window, "Delete %s?" % (called(rows[0]) if one else "%d images" % len(rows)), text, ok="Delete", destructive=True):
            return
        client = self.client

        def work():
            problems = []
            for r in rows:
                try:
                    client.remove_image(r["ref"])       # never by force: Podman then deletes the containers made from it
                except engine.EngineError as e:
                    if e.status != 404:
                        problems.append("%s: %s" % (r["title"], e))
            return problems
        self.act(work, lambda problems: "; ".join(problems[:2]) if problems else
                 "Deleted %s" % (rows[0]["title"] if one and not rows[0]["dangling"] else util.plural(len(rows), "image")))

    def prune(self):
        if self.client is None:
            return
        everything = prune_dialog(self.ctx)
        if everything is None:
            return
        client = self.client

        def done_words(res):
            if not res["count"]:
                return "Nothing to remove"
            return "Removed %s, %s freed" % (util.plural(res["count"], "image"), util.size(res["freed"]) or "0 B")
        self.act(lambda: client.prune_images(all=everything), done_words)

    def row_menu(self, button, row, here=False):
        if row is None:
            return
        named = not row["dangling"]
        items = [] if here else [
            ("View details", lambda: self.open_detail(row), True, "text-x-generic-symbolic"),
            ("Run…", lambda: self.run(row), True, "media-playback-start-symbolic")]
        items += [
            ("Show its containers", lambda: self.ctx.show_page("containers", search=row["title"]), row["in_use"] and named, None),
            None,
            ("Pull again (newer version)", lambda: self.pull(row["ref"]), named, "kite-machines-pull-symbolic"),
            ("Push…", lambda: self.push(row), named, "document-send-symbolic"),
            ("Add a tag…", lambda: self.add_tag(row), True, None),
            ("Save to a file…", lambda: self.save_file([row]), True, "document-save-symbolic"),
            None,
            ("Copy the name", lambda: self.copy(row["title"]), named, "edit-copy-symbolic"),
            ("Copy the ID", lambda: self.copy(row["id"]), True, None),
            ("See it on Docker Hub", lambda: self.ctx.open_uri(hub_page(row["ref"])), hub_page(row["ref"]) is not None and named, None)]
        if not here:
            items += [None, ("Delete…", lambda: self.delete_images([row]), True, "user-trash-symbolic")]
        menu_at(button, items)

    def add_tag(self, row):
        text = kiteui.ask_text(self.ctx.window, "Add a tag to %s" % row["title"],
                               "The same image under another name, for example myapp:1.0.", ok="Add",
                               placeholder="myapp:1.0")
        if not text:
            return
        try:
            name, version, digest = containers.parse_ref(text.strip())
            if digest:
                raise ValueError("A tag cannot have a digest.")
        except ValueError as e:
            self.ctx.toast(str(e))
            return
        client = self.client
        self.act(lambda: client.tag_image(row["id"], name, version), "Tagged %s:%s" % (name, version))

    def copy(self, text):
        from gi.repository import Gdk
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(text, -1)
        self.ctx.toast("Copied")


def hub_page(ref):
    """The image's page on Docker Hub, or None when it is not from there."""
    name = containers.parse_ref(ref)[0] if ref and not ref.startswith("sha256:") else ""
    if name.startswith("docker.io/"):
        name = name[len("docker.io/"):]
    elif "/" in name and ("." in name.split("/")[0] or ":" in name.split("/")[0]):
        return None
    if name.startswith("library/"):
        name = name[len("library/"):]
    return "https://hub.docker.com/%s%s" % ("_/" if "/" not in name else "r/", name) if name else None


class DetailPage(Gtk.Box):
    """The page of one image, volume or network: Back, its name, what can be done with it, and tabs."""

    def __init__(self, title, subtitle, back, back_words, tabs, buttons):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        kiteui.add_class(self, "kite-machines-detail")
        head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        top = Gtk.Box(spacing=12)
        arrow = kiteui.round_button("go-previous-symbolic", back_words)
        arrow.connect("clicked", lambda *_: back())
        arrow.set_valign(Gtk.Align.START)
        arrow.set_margin_top(4)
        top.pack_start(arrow, False, False, 0)
        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.title = kiteui.label(title, "kite-title", ellipsize=True)
        self.subtitle = kiteui.label(subtitle, "kite-subtitle", ellipsize=True)
        titles.pack_start(self.title, False, False, 0)
        titles.pack_start(self.subtitle, False, False, 0)
        actions = Gtk.Box(spacing=6)
        actions.set_halign(Gtk.Align.END)
        for button in buttons:
            actions.pack_start(button, False, False, 0)
        top.pack_start(kiteui.Reflow(titles, actions, lead_room=220), True, True, 0)
        head.pack_start(top, False, False, 0)
        self.tabs = kiteui.choice_or_list(kiteui.pill_group(tabs, on_change=self.show_tab, active=tabs[0][0]), tabs)
        head.pack_start(self.tabs, False, False, 0)
        holder = kiteui.page(head, width=PAGE_WIDTH, scroll=False)
        holder.column.set_margin_bottom(12)
        self.pack_start(holder, False, False, 0)
        self.stack = Gtk.Stack(hhomogeneous=False)
        body = kiteui.page(self.stack, width=PAGE_WIDTH, scroll=False)
        body.column.set_margin_top(0)
        body.column.set_child_packing(self.stack, True, True, 0, Gtk.PackType.START)
        self.pack_start(body, True, True, 0)
        self.connect("key-press-event", lambda _w, e: e.state & Gdk.ModifierType.MOD1_MASK and e.keyval == Gdk.KEY_Left and (back(), True)[1])

    def add_tab(self, key, widget, scroll=False):
        if scroll:
            scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
            widget.set_margin_bottom(12)
            kiteui.let_go(scroller).add(widget)
            widget = scroller
        widget.show()
        self.stack.add_named(widget, key)

    def show_tab(self, key):
        self.stack.set_visible_child_name(key)


def users_card(ctx, used, empty_words):
    """The containers in USED, [(row, words)], each with a way to it."""
    if not used:
        return kiteui.empty_state("kite-machines-container-symbolic", "No container uses it", empty_words)
    card = kiteui.Card()
    for row, more in used:
        button = kiteui.pill_button("Details")
        button.connect("clicked", lambda _b, i=row["id"]: ctx.show_page("containers", container=i))
        card.add_row(kiteui.Row(row["name"], " · ".join(x for x in (row["status"], more) if x), icon=state_dot(row["kind"]), control=button))
    return card


def replace(box, widget):
    """What BOX holds becomes WIDGET, and the keyboard stays where it was."""
    place = kiteui.focus_place(box)
    for child in box.get_children():
        child.destroy()
    if isinstance(widget, Gtk.ListBox):
        widget.set_valign(Gtk.Align.START)      # as tall as its rows
    box.pack_start(widget, True, True, 0)
    box.show_all()
    kiteui.focus_at(box, place)


class ImageDetail(DetailPage):
    def __init__(self, page, row):
        from .ui_container_detail import GroupsView
        self.page, self.row, self.ident, self.shown = page, row, row["id"], None
        run = kiteui.pill_button("Run", icon="media-playback-start-symbolic", suggested=True)
        run.connect("clicked", lambda _b: page.run(self.row))
        delete = kiteui.round_button("user-trash-symbolic", "Delete")
        delete.connect("clicked", lambda _b: page.delete_images([self.row]))
        more = kiteui.round_button("view-more-symbolic", "More")
        more.connect("clicked", lambda b: page.row_menu(b, self.row, here=True))
        super().__init__(row["title"], "", page.close_detail, "Back to the images",
                         [("layers", "Layers"), ("info", "Info"), ("used", "Used by")], (run, delete, more))
        self.layers = Table((Column("created", "Made", 118, keep=1), Column("size", "Size", 80, keep=2, right=True)), checks=False,
                            first="Step, the last one first", buttons=(1, 0), pad=4, least=38, sort="n")
        self.used = Gtk.Box()
        self.info = GroupsView(page.ctx, "Everything the engine knows of the image")
        self.add_tab("layers", self.layers, scroll=True)
        self.add_tab("info", self.info)
        self.add_tab("used", self.used, scroll=True)
        self.load()

    def load(self):
        page, ident = self.page, self.ident
        self.row = next((r for r in page.rows if r["id"] == ident and r["ref"] == self.row["ref"]),
                        next((r for r in page.rows if r["id"] == ident), self.row))
        row, client = self.row, page.client
        self.title.set_text(row["title"])
        self.subtitle.set_text(" · ".join(x for x in (row["short_id"], util.size(row["size"]), "made " + util.ago(row["created"]), status_of(row)) if x))

        def work():
            users = [containers.container_row(c) for c in client.containers() if containers._bare(c.get("ImageID") or "") == containers._bare(ident)]
            return client.image(ident), client.history(ident), users
        page.ctx.run(work, lambda got: self.page.detail is self and self.fill(*got), lambda e: page.ctx.toast(words(e)))

    def fill(self, info, history, users):
        self.info.set_info(info, details.image_groups(info))
        if self.shown is None:
            self.shown = details.layer_rows(history)
            self.layers.set_rows([Item(str(n), 0, lambda i, l=l: self.layer(l), sort={"n": n, "name": l["words"].lower(), "size": l["size"],
                                                                                    "created": l["created"]}) for n, l in enumerate(self.shown)])
        replace(self.used, users_card(self.page.ctx, [(u, "") for u in users], "Run starts one from it."))

    def layer(self, layer):
        words_ = kiteui.label(layer["words"], "kite-mono", "kite-machines-cell", ellipsize=True)
        copy = kiteui.round_button("edit-copy-symbolic", "Copy the step")
        copy.connect("clicked", lambda _b: self.page.copy(layer["words"]))
        return Line(self.layers, words_, {"size": text_cell(util.size(layer["size"]) if not layer["empty"] else "–", right=True),
                                          "created": text_cell(util.ago(layer["created"]) if layer["created"] else "")}, buttons=((copy, True),))
