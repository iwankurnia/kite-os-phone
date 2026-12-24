"""The Images page: the images on this computer (one row per tag), Pull an
image (with its progress), Search Docker Hub, Run…, Delete and Remove
unused.

    pull_dialog(ctx, client, ref="")       also for the Overview and the Run dialog
    search_dialog(ctx, client)             Docker Hub, through the engine's /images/search

Battery: the engine's /events stream (images and containers) while the page
is on screen; nothing else runs.
"""
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402

from . import containers, engine, util  # noqa: E402
from .ui_containers import EnginePage, load_css, menu_at, tag, toolbar, words  # noqa: E402


def _dialog_frame(ctx, title, text=None):
    load_css()
    dialog = Gtk.Dialog(transient_for=ctx.window, modal=True, destroy_with_parent=True)
    area = dialog.get_content_area()
    area.set_border_width(0)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    box.set_margin_top(18)
    box.set_margin_bottom(12)
    box.set_margin_start(22)
    box.set_margin_end(22)
    head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    head.pack_start(kiteui.label(title, "kite-dialog-title"), False, False, 0)
    if text:
        head.pack_start(kiteui.label(text, "kite-muted", wrap=True), False, False, 0)
    box.pack_start(head, False, False, 0)
    area.pack_start(box, True, True, 0)
    return dialog, box


# ------------------------------------------------------------------- pull --
def pull_dialog(ctx, client, ref="", done=None):
    dialog, box = _dialog_frame(ctx, "Pull an image",
                                "From Docker Hub unless the name says another registry "
                                "(ghcr.io/…, quay.io/…).")
    entry = Gtk.Entry(text=ref or "", placeholder_text="nginx:alpine")
    kiteui.add_class(entry, "kite-field")
    entry.set_width_chars(40)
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
    dialog, box = _dialog_frame(ctx, "Search Docker Hub",
                                "Images other people made. Official images are kept by Docker and the projects.")
    dialog.set_default_size(*kiteui.fit_to_screen(620, 560, ctx.window))
    entry = kiteui.search_entry("Search, for example postgres")
    box.pack_start(entry, False, False, 0)
    status = kiteui.label("", "kite-muted", wrap=True)
    box.pack_start(status, False, False, 0)
    results = kiteui.Card()
    scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
    scroller.add(results)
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
    dialog, box = _dialog_frame(ctx, "Remove unused images",
                                "Containers keep the images they use. Images removed here can be pulled again.")
    explain = kiteui.label("", "kite-muted", wrap=True)

    def say(key):
        explain.set_text("Images with no name left, made by pulls and builds of a newer version."
                         if key == "dangling" else
                         "Also every named image that no container (running or stopped) uses.")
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
class ImageRow(Gtk.ListBoxRow):
    def __init__(self, page, row):
        super().__init__()
        self.set_activatable(False)
        self.set_selectable(False)
        box = Gtk.Box(spacing=12)
        kiteui.add_class(box, "kite-row")
        box.pack_start(kiteui.icon_image("kite-machines-image-symbolic", 20), False, False, 0)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        text.set_valign(Gtk.Align.CENTER)
        line = Gtk.Box(spacing=8)
        title = kiteui.label(row["title"], "kite-row-title", ellipsize=True)
        line.pack_start(title, False, False, 0)
        if row["in_use"]:
            use = tag("In use", "accent")
            if row["used_by"]:
                use.set_tooltip_text("Used by " + ", ".join(row["used_by"]))
            line.pack_start(use, False, False, 0)
        text.pack_start(line, False, False, 0)
        bits = [row["short_id"], util.size(row["size"]) or "", util.ago(row["created"])]
        if row["dangling"] and row["repo"]:
            bits.insert(0, "was " + row["repo"])
        text.pack_start(kiteui.label(" · ".join(b for b in bits if b), "kite-row-subtitle", ellipsize=True),
                        False, False, 0)
        actions = Gtk.Box(spacing=2)
        actions.set_valign(Gtk.Align.CENTER)
        actions.set_halign(Gtk.Align.END)
        run = kiteui.round_button("media-playback-start-symbolic", "Run a container from it")
        run.connect("clicked", lambda *_: _run(page.ctx, page.client, row["title"] if not row["dangling"] else row["id"]))
        delete = kiteui.round_button("user-trash-symbolic", "Delete")
        delete.connect("clicked", lambda b: page.delete_image(row, b))
        more = kiteui.round_button("view-more-symbolic", "More")
        more.connect("clicked", lambda b: page.row_menu(b, row))
        for w in (run, delete, more):
            actions.pack_start(w, False, False, 0)
        box.pack_start(kiteui.Reflow(text, actions, lead_room=200), True, True, 0)
        self.add(box)


class ImagesPage(EnginePage):
    EVENT_TYPES = ("image", "container")
    ICON = "kite-machines-image-symbolic"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.rows = []
        self.signature = None
        self.want_action = None
        self.subtitle = kiteui.label("", "kite-subtitle")
        self.search = kiteui.search_entry("Search images")
        self.search.set_size_request(260, -1)
        self.search.connect("search-changed", lambda *_: self.show_rows())
        pull = kiteui.pill_button("Pull an image", icon="kite-machines-pull-symbolic", suggested=True)
        pull.connect("clicked", lambda *_: self.pull())
        hub = kiteui.pill_button("Search Docker Hub", icon="system-search-symbolic")
        hub.connect("clicked", lambda *_: self.hub())
        prune = kiteui.pill_button("Remove unused", icon="kite-machines-clean-symbolic")
        prune.connect("clicked", lambda b: self.prune(b))
        self.build_frame("Images", self.subtitle, toolbar(self.search, prune, hub, pull))

    def open(self, action=None, **_kw):
        """action="pull": the Pull dialog; action="search": Docker Hub."""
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

    def load(self, client):
        return containers.image_rows(client.images(), client.containers(all=True))

    def show_data(self, rows):
        self.rows = rows
        total = sum({r["id"]: r["size"] for r in rows}.values())
        count = len({r["id"] for r in rows})
        self.subtitle.set_text("%s · %s · %s" % (util.plural(count, "image"), util.size(total) or "0 B",
                                                 self.client.title) if rows else self.client.title)
        self.show_rows()
        if self.want_action:
            action, self.want_action = self.want_action, None
            GLib.idle_add(lambda: (self.do_action(action), False)[1])

    def show_rows(self):
        if self.client is None:
            return
        text = self.search.get_text().strip().lower()
        rows = [r for r in self.rows if not text or all(w in (r["title"] + " " + r["short_id"]).lower()
                                                        for w in text.split())]
        signature = (tuple((r["ref"], r["in_use"], r["size"]) for r in rows), bool(self.rows), text)
        if signature == self.signature and self.body.get_children():
            return
        self.signature = signature
        self.clear_body()
        if not self.rows:
            buttons = Gtk.Box(spacing=8)
            buttons.set_halign(Gtk.Align.CENTER)
            pull = kiteui.pill_button("Pull an image", suggested=True)
            pull.connect("clicked", lambda *_: self.pull())
            hub = kiteui.pill_button("Search Docker Hub")
            hub.connect("clicked", lambda *_: self.hub())
            buttons.pack_start(pull, False, False, 0)
            buttons.pack_start(hub, False, False, 0)
            self.body.pack_start(kiteui.empty_state(
                self.ICON, "No images yet",
                "An image is what a container is made from: a small system with one app in it. "
                "Pull one from Docker Hub, such as nginx or postgres.", buttons), True, True, 0)
        elif not rows:
            self.body.pack_start(kiteui.empty_state("edit-find-symbolic", "Nothing matches",
                                                    "No image's name or ID has “%s”." % text), False, False, 0)
        else:
            card = kiteui.Card()
            kiteui.add_class(card, "kite-machines-list")
            for row in rows:
                card.add_row(ImageRow(self, row))
            self.body.pack_start(card, False, False, 0)
        self.body.show_all()

    # ---- actions ----
    def pull(self, ref=""):
        if self.client is not None:
            pull_dialog(self.ctx, self.client, ref, done=lambda _n: self.queue_refresh(100))

    def hub(self):
        if self.client is not None:
            search_dialog(self.ctx, self.client)

    def delete_image(self, row, widget=None):
        title = row["title"] if not row["dangling"] else "the untagged image %s" % row["short_id"]
        if row["in_use"]:
            users = ", ".join(row["used_by"]) or "a container"
            if not kiteui.confirm(self.ctx.window, "Delete %s?" % title,
                                  "It is used by %s. Delete that container first, or delete the image anyway: "
                                  "the container keeps working but cannot be made again without pulling it."
                                  % users, ok="Delete anyway", destructive=True):
                return
            force = True
        else:
            if not kiteui.confirm(self.ctx.window, "Delete %s?" % title,
                                  "It can be pulled again later.", ok="Delete", destructive=True):
                return
            force = False
        client = self.client
        ref = row["ref"]

        def work():
            try:
                client.remove_image(ref, force=force)
            except engine.EngineError as e:
                if e.status == 409 and not force:
                    raise engine.EngineError("%s It has another tag or a container uses it." % e) from None
                raise
        self.act(work, "Deleted %s" % (row["title"] if not row["dangling"] else "the image"), widget)

    def prune(self, widget=None):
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
        self.act(lambda: client.prune_images(all=everything), done_words, widget)

    def row_menu(self, button, row):
        items = [
            ("Run…", lambda: _run(self.ctx, self.client, row["title"] if not row["dangling"] else row["id"]), True,
             "media-playback-start-symbolic"),
            ("Pull again (newer version)", lambda: self.pull(row["ref"]), not row["dangling"], None),
            ("Add a tag…", lambda: self.add_tag(row), True, None),
            None,
            ("Copy the name", lambda: self.copy(row["title"]), not row["dangling"], "edit-copy-symbolic"),
            ("Copy the ID", lambda: self.copy(row["id"]), True, None),
        ]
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
