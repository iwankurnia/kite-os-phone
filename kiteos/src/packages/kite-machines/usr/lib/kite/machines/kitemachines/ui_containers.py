"""The Containers page: every container in a table (ui_table), grouped by
compose project, with what each takes now, and a detail page per container
(ui_container_detail) and per project (ui_project). Also the pieces the
Images and Volumes pages share: EnginePage (connect off the main loop, the
engine's state in words, one /events stream while shown), the compose
output dialog and small row helpers.

Battery: one /events stream while the page is on screen (the engine tells
us what changed: no timer polls); a change is shown 0.3 s after the last
event of a burst (a one-shot timeout, only after an event). Hidden, the
stream closes, and Podman's API service leaves 5 s later. The numbers (CPU,
memory) are a second stream of the engine's, one answer every 2 s (5 s in
Battery saver), while the list is on screen and something runs.
"""
import os
import time

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk, Pango  # noqa: E402

import kiteui  # noqa: E402

from . import compose, containers, details, engine, live, util  # noqa: E402
from .ui_table import Column, Item, Line, Table, name_cell, set_sub, text_cell  # noqa: E402

CSS = os.path.join(os.path.dirname(os.environ.get("KITE_MACHINES_CSS", "/usr/share/kite/machines/machines.css")),
                   "containers.css")
PAGE_WIDTH = 1180
QUIET_ACTIONS = ("exec_create", "exec_start", "exec_die", "exec_detach", "attach", "detach", "resize",
                 "top", "export", "copy", "archive-path", "extract-to-dir", "commit", "checkpoint", "sync",
                 "mount", "unmount", "cleanup")


def load_css():
    """containers.css beside machines.css (once per screen; kiteui keeps track)."""
    kiteui.init(None, extra_css=CSS)


def words(error):
    """An exception in words for the person, never a traceback."""
    if isinstance(error, (engine.EngineError, engine.Unavailable, ValueError)):
        return str(error)
    if isinstance(error, GLib.Error):
        return error.message
    if isinstance(error, OSError):
        return error.strerror or str(error)
    return str(error) or type(error).__name__


def menu_at(widget, items):
    """kiteui.popup_menu for a button press (the current event, or none)."""
    return kiteui.popup_menu(widget, Gtk.get_current_event(), items)


def toolbar(*children):
    """A row of controls that wraps under itself in a narrow window."""
    wrap = kiteui.Wrap(spacing=8, line_spacing=8)
    for child in children:
        if child is not None:
            wrap.add(child)
    return wrap


def state_dot(kind):
    dot = Gtk.Box()
    dot.set_valign(Gtk.Align.CENTER)
    dot.set_halign(Gtk.Align.CENTER)
    kiteui.add_class(dot, "kite-machines-dot", kind)
    return dot


def tag(text, *classes):
    widget = kiteui.label(text, "kite-tag", *classes)
    widget.set_valign(Gtk.Align.CENTER)
    return widget


class EnginePage(Gtk.Box):
    """A page that needs the container engine. Subclasses fill self.main
    and implement load() (in a thread: returns the data), show_data(data)
    (main loop) and EVENT_TYPES."""

    EVENT_TYPES = ("container",)
    TITLE = ""
    ICON = "kite-machines-container-symbolic"

    def __init__(self, ctx):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        load_css()
        kiteui.add_class(self, "kite-machines-page")
        self.ctx = ctx
        self.client = None
        self.events = None
        self.on_screen = False
        self.loading = False
        self.again = False
        self.pending = 0
        self.retry_source = 0
        self.generation = 0
        self.start_problem = None
        self.kept = []                          # the keyboard's place while an action runs (act)
        self.stack = Gtk.Stack(hhomogeneous=False)
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(100)
        busy = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        busy.set_valign(Gtk.Align.CENTER)
        busy.set_halign(Gtk.Align.CENTER)
        self.spinner = Gtk.Spinner()
        self.spinner.set_size_request(32, 32)
        busy.pack_start(self.spinner, False, False, 0)
        busy.pack_start(kiteui.label("Asking the container engine…", "kite-muted"), False, False, 0)
        self.stack.add_named(busy, "busy")
        self.state_holder = Gtk.Box()
        self.stack.add_named(self.state_holder, "state")
        self.main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.stack.add_named(self.main, "main")
        self.pack_start(self.stack, True, True, 0)

    # ---- the page contract ----
    def shown(self):
        self.on_screen = True
        if self.client is None:
            self.stack.set_visible_child_name("busy")
            self.spinner.start()
        self.connect_engine()

    def hidden(self):
        self.on_screen = False
        self.spinner.stop()
        self.stop_events()
        if self.pending:
            GLib.source_remove(self.pending)
            self.pending = 0
        if self.retry_source:
            GLib.source_remove(self.retry_source)
            self.retry_source = 0

    # ---- the engine ----
    def connect_engine(self):
        generation = self.generation = self.generation + 1

        def ok(client):
            if generation != self.generation or not self.on_screen:
                return
            self.client = client
            self.ctx.tell(on=True)
            self.listen()
            self.refresh()

        def failed(error):
            if generation != self.generation:
                return False
            self.client = None
            self.show_unavailable(error)
            problem, self.start_problem = self.start_problem, None
            if problem:
                self.ctx.toast("Could not start the engine: %s" % problem)
            return False
        self.ctx.run(self.ctx.containers, ok, failed)

    def show_unavailable(self, error):
        self.spinner.stop()
        self.ctx.tell(on=False)
        for child in self.state_holder.get_children():
            self.state_holder.remove(child)
        button = None
        if getattr(error, "fuse", False):
            # the home folder is on overlayfs (a live session): Podman needs fuse-overlayfs
            button = kiteui.Wrap(spacing=8)
            fuse = kiteui.pill_button("Use FUSE storage", suggested=True)
            fuse.set_tooltip_text("Podman then layers images with fuse-overlayfs "
                                  "(~/.config/containers/storage.conf)")
            fuse.connect("clicked", lambda b: self.on_start_engine(b, fuse=True))
            again = kiteui.pill_button("Try again")
            again.connect("clicked", self.on_start_engine)
            button.pack_start(fuse, False, False, 0)
            button.pack_start(again, False, False, 0)
        elif getattr(error, "can_start", False):
            button = kiteui.pill_button("Start the container engine", suggested=True)
            button.connect("clicked", self.on_start_engine)
        title = "The container engine is not available"
        if getattr(error, "reason", "") == "not-installed":
            title = "No container engine"
        elif getattr(error, "reason", "") == "failed":
            title = "The container engine could not start"
        state = kiteui.empty_state(self.ICON, title, words(error), button)
        state.set_hexpand(True)
        self.state_holder.pack_start(state, True, True, 0)
        self.state_holder.show_all()
        self.stack.set_visible_child_name("state")

    def on_start_engine(self, button, fuse=False):
        button.set_sensitive(False)
        name = self.ctx.prefs.get("engine", "podman")

        def done(problem):
            # try to connect either way: the engine may be up although
            # systemctl complained; the problem is told only if it is not
            self.start_problem = problem
            self.ctx.reset_containers()
            self.stack.set_visible_child_name("busy")
            self.spinner.start()
            self.connect_engine()
        work = engine.use_fuse_storage if fuse else (lambda: engine.start(name))
        self.ctx.run(work, done, lambda e: (self.ctx.toast(words(e)), button.set_sensitive(True), False)[2])

    def listen(self):
        self.stop_events()
        if self.client is None:
            return
        client = self.client
        stream_box = []

        def on_event(event):
            GLib.idle_add(self.on_event, event)

        def on_end(error):
            GLib.idle_add(self.events_ended, stream_box[0] if stream_box else None, error)
        try:
            self.events = client.events(on_event, on_end, filters={"type": list(self.EVENT_TYPES)})
            stream_box.append(self.events)
        except Exception as e:            # noqa: BLE001 (the thread could not start)
            self.ctx.toast(words(e))

    def stop_events(self):
        events, self.events = self.events, None
        if events is not None:
            events.close()

    def events_ended(self, stream, _error):
        if stream is not self.events or not self.on_screen:
            return False
        # The engine went away (Docker restarted, Podman's service died):
        # one quiet try in 2 s, then the page says so.
        self.events = None
        if not self.retry_source:
            self.retry_source = GLib.timeout_add_seconds(2, self.retry)
        return False

    def retry(self):
        self.retry_source = 0
        if self.on_screen:
            self.ctx.reset_containers()
            self.connect_engine()
        return False

    def on_event(self, event):
        if not self.on_screen:
            return False
        action = (event.get("Action") or event.get("status") or "").split(":")[0]
        if action in QUIET_ACTIONS:
            return False
        self.event_seen(event)
        self.queue_refresh()
        return False

    def event_seen(self, event):
        """Subclasses: an event arrived (before the refresh)."""

    def queue_refresh(self, delay=300):
        if self.pending:
            GLib.source_remove(self.pending)
        self.pending = GLib.timeout_add(delay, self._refresh_now)

    def _refresh_now(self):
        self.pending = 0
        self.refresh()
        return False

    def refresh(self):
        if self.client is None:
            return
        if self.loading:
            self.again = True
            return
        self.loading = True
        client = self.client

        def done(data):
            self.loading = False
            if client is self.client and self.on_screen:
                self.spinner.stop()
                self.show_data(data)
                if self.stack.get_visible_child_name() != "main":
                    self.stack.set_visible_child_name("main")
            if self.again:
                self.again = False
                self.refresh()

        def failed(error):
            self.loading = False
            self.again = False
            if isinstance(error, engine.EngineError) and error.status == 0:
                self.ctx.reset_containers()
                self.client = None
                self.stop_events()
                self.show_unavailable(error)
            else:
                self.ctx.toast(words(error))
            return False
        self.ctx.run(lambda: self.load(client), done, failed)

    def tell_containers(self, api_rows):
        """The side bar's foot hears how many run, from a page that asked for the containers anyway."""
        self.ctx.tell(running=sum(1 for c in api_rows if (c.get("State") or "").lower() == "running"), total=len(api_rows), cpu=None)

    # ---- actions ----
    def act(self, work, done_words=None, widget=None, after=None):
        """WORK() in a thread; a toast with DONE_WORDS (or the error)."""
        if widget is not None:
            self.kept = kiteui.focus_place(self.body)       # an insensitive button loses the keyboard
            widget.set_sensitive(False)

        def ready():
            if widget is not None:
                widget.set_sensitive(True)
                if self.kept and widget.get_mapped() and self.ctx.window.get_focus() is None:
                    widget.grab_focus()

        def done(result):
            ready()
            if done_words:
                self.ctx.toast(done_words(result) if callable(done_words) else done_words)
            if after is not None:
                after(result)
            self.queue_refresh(100)

        def failed(error):
            ready()
            self.ctx.toast(words(error))
            self.queue_refresh(100)
            return False
        self.ctx.run(work, done, failed)

    def place(self):
        """Where the keyboard is in the list (or was, on a button that works now):
        the list is about to be made again."""
        kept, self.kept = self.kept, []
        return kiteui.focus_place(self.body) or (kept if self.ctx.window.get_focus() is None else [])

    # ---- layout helpers ----
    def build_frame(self, title, subtitle_label, bar):
        """The fixed head (title, subtitle, toolbar) and a scrolled body
        column; returns the body column."""
        head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        titles.pack_start(kiteui.label(title, "kite-title"), False, False, 0)
        titles.pack_start(subtitle_label, False, False, 0)
        head.pack_start(titles, False, False, 0)
        head.pack_start(bar, False, False, 0)
        top = kiteui.page(head, width=PAGE_WIDTH, scroll=False)
        top.column.set_margin_bottom(12)
        kiteui.add_class(top, "kite-machines-head")
        self.main.pack_start(top, False, False, 0)
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        scroller = kiteui.page(self.body, width=PAGE_WIDTH)
        scroller.column.set_margin_top(4)
        self.scroller = scroller
        self.main.pack_start(scroller, True, True, 0)
        return self.body

    def clear_body(self):
        for child in self.body.get_children():
            self.body.remove(child)
            child.destroy()


class BulkBar(Gtk.Revealer):
    """What can be done with the ticked lines, over the list: ACTIONS (id, words, icon)."""

    def __init__(self, page, actions):
        super().__init__(transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN, transition_duration=120)
        self.page = page
        self.count = kiteui.label("", "kite-row-title")
        bar = kiteui.Wrap(spacing=6, line_spacing=6)
        kiteui.add_class(bar, "kite-machines-bulk")
        bar.add(self.count)
        self.buttons = {}
        for key, text, icon in actions:
            button = kiteui.pill_button(text, icon=icon, compact=True)
            button.connect("clicked", lambda _b, k=key: page.on_bulk(k))
            self.buttons[key] = button
            bar.add(button)
        clear = kiteui.pill_button("Clear", flat=True, compact=True)
        clear.connect("clicked", lambda _b: page.table.check_all(False))
        bar.add(clear)
        self.add(bar)
        self.set_no_show_all(True)
        bar.show_all()

    def show_for(self, n, fits, more=""):
        self.count.set_text("%d selected%s" % (n, more))
        for key, button in self.buttons.items():
            button.set_sensitive(bool(fits.get(key, True)))
        if n:
            self.show()
        self.set_reveal_child(n > 0)
        if not n:
            GLib.timeout_add(150, lambda: (self.set_visible(self.get_reveal_child()), False)[1])


# ------------------------------------------------------------ compose run --
def run_compose(ctx, client, title, argv, cwd, done=None):
    """Run a compose command with its output in a dialog (it can be closed
    while the command goes on). DONE(ok) on the main loop when it ends."""
    dialog = Gtk.Dialog(transient_for=ctx.window, modal=False, destroy_with_parent=True)
    dialog.set_default_size(*kiteui.fit_to_screen(720, 460, ctx.window))
    kiteui.add_class(dialog, "kite-machines-compose")
    area = dialog.get_content_area()
    area.set_spacing(10)
    area.set_border_width(0)
    head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    head.set_margin_top(18)
    head.set_margin_start(20)
    head.set_margin_end(20)
    head.pack_start(kiteui.label(title, "kite-dialog-title", wrap=True), False, False, 0)
    status_box = Gtk.Box(spacing=8)
    spinner = Gtk.Spinner()
    spinner.start()
    status = kiteui.label("Running %s… It goes on when this is closed." % os.path.basename(argv[0]), "kite-muted", wrap=True)
    status_box.pack_start(spinner, False, False, 0)
    status_box.pack_start(status, True, True, 0)
    head.pack_start(status_box, False, False, 0)
    area.pack_start(head, False, False, 0)
    view = Gtk.TextView(editable=False, cursor_visible=False, wrap_mode=Gtk.WrapMode.WORD_CHAR)
    kiteui.add_class(view, "kite-mono", "kite-machines-log")
    view.set_left_margin(10)
    view.set_right_margin(10)
    view.set_top_margin(8)
    view.set_bottom_margin(8)
    buf = view.get_buffer()
    buf.insert(buf.get_end_iter(), "$ %s\n" % " ".join(GLib.shell_quote(a) if " " in a else a for a in argv[0:1] + argv[1:]))
    scroller = Gtk.ScrolledWindow()
    kiteui.add_class(scroller, "kite-machines-log-frame")
    scroller.add(view)
    scroller.set_margin_start(20)
    scroller.set_margin_end(20)
    scroller.set_margin_bottom(12)
    area.pack_start(scroller, True, True, 0)
    close = dialog.add_button("Close", Gtk.ResponseType.CLOSE)
    kiteui.add_class(close, "suggested-action")
    kiteui.dialog_look(dialog)
    state = {"proc": None, "closed": False}

    def append(text):
        if state["closed"]:
            return
        end = buf.get_end_iter()
        buf.insert(end, text)
        view.scroll_to_mark(buf.get_insert(), 0, False, 0, 0)
        buf.place_cursor(buf.get_end_iter())
        view.scroll_mark_onscreen(buf.get_insert())

    def read_line(stream):
        def got(src, result):
            try:
                line, _length = src.read_line_finish_utf8(result)
            except GLib.Error as e:
                if not state["closed"]:
                    append("%s\n" % e.message)
                return
            if line is None:
                return
            append(_plain(line) + "\n")
            read_line(src)
        stream.read_line_async(GLib.PRIORITY_DEFAULT, None, got)

    def finished(proc, result):
        ok = False
        try:
            proc.wait_finish(result)
            ok = proc.get_if_exited() and proc.get_exit_status() == 0
            code = proc.get_exit_status() if proc.get_if_exited() else -1
        except GLib.Error as e:
            code = -1
            append(e.message + "\n")
        if not state["closed"]:
            spinner.stop()
            spinner.hide()
            status.set_text("Done." if ok else "It failed (exit code %d). The output above says why." % code)
        else:
            ctx.toast("%s: %s" % (title, "done" if ok else "it failed (exit code %d)" % code))
        if done is not None:
            done(ok)

    try:
        launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_MERGE)
        launcher.set_environ(["%s=%s" % kv for kv in compose.env(client).items()])
        launcher.set_cwd(cwd)
        proc = launcher.spawnv(argv)
        state["proc"] = proc
        read_line(Gio.DataInputStream.new(proc.get_stdout_pipe()))
        proc.wait_async(None, finished)
    except GLib.Error as e:
        spinner.stop()
        status.set_text("Could not start it: %s" % e.message)
        if done is not None:
            GLib.idle_add(lambda: (done(False), False)[1])

    def response(d, _r):
        state["closed"] = True
        d.destroy()
    dialog.connect("response", response)
    dialog.show_all()
    return dialog


def _plain(line):
    """Compose output without colour codes (in case NO_COLOR is ignored)."""
    import re
    return re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", line).replace("\r", "")


def choose_compose_file(parent):
    """A compose file chosen by the person, or None."""
    dialog = Gtk.FileChooserNative.new("Open a compose file", parent, Gtk.FileChooserAction.OPEN, "Open", "Cancel")
    filt = Gtk.FileFilter()
    filt.set_name("Compose files")
    for pattern in ("compose.yaml", "compose.yml", "compose.*.yaml", "compose.*.yml",
                    "docker-compose.yaml", "docker-compose.yml", "docker-compose.*.yaml", "docker-compose.*.yml"):
        filt.add_pattern(pattern)
    dialog.add_filter(filt)
    every = Gtk.FileFilter()
    every.set_name("Every YAML file")
    every.add_pattern("*.yaml")
    every.add_pattern("*.yml")
    dialog.add_filter(every)
    dialog.set_current_folder(os.path.expanduser("~"))
    answer = dialog.run()
    path = dialog.get_filename() if answer == Gtk.ResponseType.ACCEPT else None
    dialog.destroy()
    return path


# ------------------------------------------------------------------- rows --
def port_link(ctx, port):
    if port["url"]:
        text = GLib.markup_escape_text(port["text"])
        link = Gtk.Label(ellipsize=Pango.EllipsizeMode.END)
        link.set_markup('<a href="%s" title="%s">%s</a>' % (
            GLib.markup_escape_text(port["url"]), GLib.markup_escape_text("Open %s" % port["url"]), text))
        link.connect("activate-link", lambda _l, uri: (ctx.open_uri(uri), True)[1])
        kiteui.add_class(link, "kite-machines-port")
        return link
    return kiteui.label(port["text"], "kite-machines-port", "kite-muted", ellipsize=True)


def ports_cell(ctx, row):
    """The first port as a link, and the others behind a "+2"."""
    box = Gtk.Box(spacing=4)
    ports = [p if row["running"] else dict(p, url=None) for p in row["ports"]]      # a link while something answers
    if ports:
        box.pack_start(port_link(ctx, ports[0]), False, True, 0)
    if len(ports) > 1:
        more = Gtk.Button(label="+%d" % (len(ports) - 1))
        kiteui.add_class(more, "flat", "kite-machines-more-ports")
        more.set_valign(Gtk.Align.CENTER)
        more.set_tooltip_text("All %d ports" % len(ports))
        more.connect("clicked", lambda b: menu_at(b, [
            (("Open %s" % p["url"]) if p["url"] else p["text"], lambda u=p["url"]: ctx.open_uri(u), bool(p["url"]), None)
            for p in ports]))
        box.pack_start(more, False, False, 0)
    return box


def busy_button():
    """Where Start or Stop was while it is being done."""
    spinner = Gtk.Spinner()
    spinner.set_size_request(16, 16)
    spinner.set_halign(Gtk.Align.CENTER)
    spinner.set_valign(Gtk.Align.CENTER)
    spinner.start()
    return spinner


COLUMNS = (
    Column("short_id", "Container ID", 104, shown=False, keep=1),
    Column("image", "Image", 150, keep=3),
    Column("ports", "Ports", 110, keep=4),
    Column("cpu", "Processor", 82, keep=6, right=True),
    Column("mem", "Memory", 82, keep=5, right=True),
    Column("started", "Last started", containers.when_width(), keep=2),
)


def container_line(page, table, row, in_project=False):
    """A container's line, and how it is kept up to date."""
    word = page.busy.get(row["id"])
    name = name_cell(row["name"])
    dot = state_dot("busy" if word else row["kind"])
    numbers = page.numbers.get(row["id"])
    cells = {
        "short_id": text_cell(row["short_id"], "kite-mono"),
        "image": text_cell(row["image"]),
        "ports": ports_cell(page.ctx, row),
        "cpu": text_cell(live.percent(numbers["cpu"]) if numbers else "", right=True),
        "mem": text_cell(util.memory(numbers["mem"]) if numbers else "", right=True),
        "started": text_cell(containers.when_words(row["started"]) if row["started"] else "Never"),
    }
    on = row["running"] or row["paused"]
    if word:
        first = busy_button()
    elif row["paused"]:
        first = kiteui.round_button("media-playback-start-symbolic", "Resume")
        first.connect("clicked", lambda _b: page.do("unpause", [row]))
    else:
        first = kiteui.round_button("media-playback-stop-symbolic" if on else "media-playback-start-symbolic", "Stop" if on else "Start")
        first.connect("clicked", lambda _b: page.do("stop" if on else "start", [row]))
    term = kiteui.round_button("utilities-terminal-symbolic", "Open in terminal")
    term.set_sensitive(row["running"])
    term.connect("clicked", lambda _b: page.open_detail(row["id"], tab="terminal"))
    delete = kiteui.round_button("user-trash-symbolic", "Delete")
    delete.set_sensitive(not word)
    delete.connect("clicked", lambda _b: page.delete_containers([row]))
    more = kiteui.round_button("view-more-symbolic", "More")
    more.connect("clicked", lambda b: page.row_menu(b, row))
    line = Line(table, name, cells, check=table.new_check(row["name"]), lead=dot,
                buttons=((first, True), (term, False), (delete, False), (more, True)), indent=22 if in_project else 0)
    line.on_activate = lambda: page.open_detail(row["id"])

    def columns(shown):
        words = [word or row["status"]]
        if row["restarts"] > 2 and row["kind"] in ("running", "busy") and time.time() - row["started"] < 600:
            words.append("started again %d times" % row["restarts"])
        if "image" not in shown:
            words.append(row["image"])
        if "ports" not in shown and row["ports"]:
            words.append(", ".join(p["text"] for p in row["ports"][:2]))
        set_sub(name, " · ".join(words))
    line.on_columns = columns
    columns({"image", "ports"})
    return line


def project_line(page, table, group, collapsed):
    project, running, total = group["project"], group["running"], group["total"]
    arrow = kiteui.round_button("pan-end-symbolic" if collapsed else "pan-down-symbolic",
                                "Show its containers" if collapsed else "Hide its containers", compact=True)
    arrow.connect("clicked", lambda _b: page.toggle_project(project))
    if running == total:
        words = "All %s running" % util.plural(total, "container") if total > 1 else "Running"
    elif running == 0:
        words = "Stopped · %s" % util.plural(total, "container")
    else:
        words = "%d of %s running" % (running, util.plural(total, "container"))
    if group["working_dir"]:
        words += " · " + short_path(group["working_dir"])
    if any(m["id"] in page.busy for m in group["containers"]):
        words = "Working…"
    name = name_cell(project, words, tag("Compose"))
    cells = {"cpu": text_cell("", right=True), "mem": text_cell("", right=True)}
    if words == "Working…":
        first = busy_button()
    else:
        first = kiteui.round_button("media-playback-stop-symbolic" if running else "media-playback-start-symbolic",
                                    "Stop the project" if running else "Start the project")
        first.connect("clicked", lambda _b: page.do("stop" if running else "start", group["containers"], project))
    restart = kiteui.round_button("view-refresh-symbolic", "Restart the project")
    restart.connect("clicked", lambda _b: page.do("restart", group["containers"], project))
    restart.set_sensitive(any(m["running"] or m["paused"] for m in group["containers"]) and words != "Working…")
    delete = kiteui.round_button("user-trash-symbolic", "Delete the project (compose down)")
    delete.connect("clicked", lambda _b: page.delete_project(group))
    more = kiteui.round_button("view-more-symbolic", "More")
    more.connect("clicked", lambda b: page.project_menu(b, group))
    line = Line(table, name, cells, check=table.new_check("the project " + project), lead=arrow,
                buttons=((first, True), (restart, False), (delete, False), (more, True)))
    line.on_activate = lambda: page.open_project(project)
    return line


def short_path(path):
    home = os.path.expanduser("~")
    return "~" + path[len(home):] if path == home or path.startswith(home + "/") else path


def confirm_stop(ctx, rows, client):
    """A container that was run to be deleted when it stops: stopping it deletes it. True to go on."""
    if client.name != "podman":      # Docker's list does not say so: each is asked (the engine is on this computer)
        for r in rows:
            try:
                r["auto_remove"] = bool((client.container(r["id"]).get("HostConfig") or {}).get("AutoRemove"))
            except engine.EngineError:
                pass
    gone = [r["name"] for r in rows if r.get("auto_remove")]
    return not gone or kiteui.confirm(
        ctx.window, "Stop and delete %s?" % (gone[0] if len(gone) == 1 else "%d containers" % len(gone)),
        "%s run to be deleted when %s: what %s wrote outside volumes, and volumes without a name, are gone then." % (
            ("It was", "it stops", "it") if len(gone) == 1 else ("%s were" % ", ".join(gone[:6]), "they stop", "they")),
        ok="Stop and delete", destructive=True)


# what a button says when it is done, while it is done, and what the engine is asked
VERBS = {"start": ("Started", "Starting…"), "stop": ("Stopped", "Stopping…"), "restart": ("Restarted", "Restarting…"),
         "pause": ("Paused", "Pausing…"), "unpause": ("Resumed", "Resuming…"), "kill": ("Stopped", "Stopping…"),
         "delete": ("Deleted", "Deleting…")}


# ------------------------------------------------------------------- page --
class ContainersPage(EnginePage):
    EVENT_TYPES = ("container",)
    ICON = "kite-machines-container-symbolic"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.rows = []
        self.busy = {}                          # container id -> what is being done with it
        self.numbers = {}                       # container id -> its processor and memory now
        self.live = live.LiveStats(self.on_numbers)
        self.collapsed = set()
        self.detail = None
        self.want_detail = None
        self.want_action = None
        self.view = Gtk.Stack(hhomogeneous=False)
        self.view.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.view.set_transition_duration(100)
        list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.view.add_named(list_box, "list")
        self.main.pack_start(self.view, True, True, 0)
        # build_frame packs into self.main: point it at the list view
        self.main, real_main = list_box, self.main
        self.subtitle = kiteui.label("", "kite-subtitle", wrap=True)
        self.search = kiteui.search_entry("Search containers")
        self.search.set_size_request(220, -1)
        self.search.connect("search-changed", lambda *_: self.show_rows())
        choices = [("all", "All"), ("running", "Running"), ("stopped", "Stopped")]
        self.filter = kiteui.choice_or_list(kiteui.pill_group(choices, on_change=lambda *_: self.show_rows()), choices)
        self.table = Table(COLUMNS, self, "containers", buttons=(2, 2))
        self.table.on_menu = self.menu_for
        self.table.on_delete = lambda idents: self.delete_containers(self.rows_of(idents))
        self.table.on_checks = self.on_checks
        self.table.on_closed_head = self.open_and_tick
        columns = kiteui.round_button("kite-machines-columns-symbolic", "Columns", flat=False)
        columns.connect("clicked", self.table.columns_menu)
        run = kiteui.pill_button("Run a container", icon="list-add-symbolic", suggested=True)
        run.connect("clicked", lambda *_: self.run_dialog())
        open_file = kiteui.pill_button("Open a compose file…", icon="document-open-symbolic")
        open_file.connect("clicked", lambda *_: self.open_compose_file())
        self.build_frame("Containers", self.subtitle, toolbar(self.search, self.filter, columns, open_file, run))
        self.body.set_spacing(12)
        self.totals = live.Totals()
        self.tiles = live.Tiles(self.totals.cpu, self.totals.mem, most=2, width=140)
        self.bulk = BulkBar(self, (("start", "Start", "media-playback-start-symbolic"), ("stop", "Stop", "media-playback-stop-symbolic"),
                                   ("restart", "Restart", "view-refresh-symbolic"), ("pause", "Pause", "media-playback-pause-symbolic"),
                                   ("delete", "Delete", "user-trash-symbolic")))
        self.note = Gtk.Box()                   # what stands there instead of the list
        for w in (self.tiles, self.bulk, self.table, self.note):
            self.body.pack_start(w, False, False, 0)
        self.main = real_main

    # ---- the page contract ----
    def open(self, container=None, tab=None, action=None, project=None, search=None, example=None, **_kw):
        """container=ID: its detail page (tab="logs", "terminal", "stats", "inspect", "mounts", "files");
        project=NAME: a compose project's; search=WORDS: the list with only these; action="run" (with
        example=ID, a details.EXAMPLES one) or "compose": that dialog."""
        if search is not None:
            self.close_detail(animate=False)
            self.search.set_text(search)
            self.filter.set_active_id("all")
        if action in ("run", "compose"):
            if self.client is None:
                self.want_action = (action, example)
            else:
                GLib.idle_add(lambda: (self.do_action(action, example), False)[1])
        if container or project:
            if self.client is None:
                self.want_detail = (container, tab, project)
            elif container:
                self.open_detail(container, tab=tab)
            else:
                self.open_project(project)

    def shown(self):
        super().shown()
        if self.detail is not None:
            self.detail.shown()

    def hidden(self):
        super().hidden()
        self.live.stop()
        if self.detail is not None:
            self.detail.hidden()

    def closing(self):
        """The window closes: a terminal's shell does not stay in the container."""
        if self.detail is not None:
            self.detail.close()

    def event_seen(self, event):
        if self.detail is not None:
            self.detail.on_event(event)

    # ---- data ----
    def load(self, client):
        rows = [containers.container_row(c) for c in client.containers(all=True)]
        if not self.totals.host:
            self.totals.set_host(client.info())
        return rows

    def show_data(self, rows):
        self.rows = rows
        running = sum(1 for r in rows if r["running"])
        self.ctx.tell(running=running, total=len(rows))
        if rows:
            self.subtitle.set_text("%s · %d running · %s" % (
                util.plural(len(rows), "container"), running, self.client.title))
        else:
            self.subtitle.set_text(self.client.title)
        self.numbers = {i: n for i, n in self.numbers.items() if i in {r["id"] for r in rows if r["running"]}}
        self.show_rows()
        self.follow_numbers()
        if hasattr(self.detail, "rows_changed"):
            self.detail.rows_changed()
        if self.want_detail:
            container, tab, project = self.want_detail
            self.want_detail = None
            if container:
                self.open_detail(container, tab=tab)
            else:
                self.open_project(project)
        if self.want_action:
            action, self.want_action = self.want_action, None
            GLib.idle_add(lambda: (self.do_action(*action), False)[1])

    def follow_numbers(self):
        """Processor and memory of what runs, while the list (not a detail page) is seen."""
        if self.on_screen and self.client is not None and self.detail is None and any(r["running"] for r in self.rows):
            self.live.start(self.client)
        else:
            self.live.stop()
            if not any(r["running"] for r in self.rows):
                self.totals.nothing()

    def on_numbers(self, numbers):
        self.ctx.sampled()
        self.numbers = numbers
        self.totals.take(numbers)
        shared = {}
        for row in self.rows:
            n = numbers.get(row["id"])
            self.table.cell(row["id"], "cpu", live.percent(n["cpu"]) if n else "")
            self.table.cell(row["id"], "mem", util.memory(n["mem"]) if n else "")
            if n and row["project"]:
                got = shared.setdefault(row["project"], [0, 0])
                got[0] += n["cpu"]
                got[1] += n["mem"]
        for project, (cpu, mem) in shared.items():
            self.table.cell("project:" + project, "cpu", live.percent(cpu))
            self.table.cell("project:" + project, "mem", util.memory(mem))
        self.ctx.tell(cpu=details.totals(numbers)["cpu"], mem=details.totals(numbers)["mem"])
        if self.table.sort_key in ("cpu", "mem"):
            for item in getattr(self.table, "items", ()):
                if item.sort.get("head"):
                    cpu, mem = shared.get(item.group, (-1, -1))
                    item.sort.update(cpu=cpu, mem=mem)
                    continue
                n = numbers.get(item.id)
                item.sort.update(cpu=n["cpu"] if n else -1, mem=n["mem"] if n else -1)
            self.table.arrange()

    def do_action(self, action, example=None):
        if action == "run":
            self.run_dialog(preset=details.example(example))
        elif action == "compose":
            self.open_compose_file()

    def show_rows(self):
        if self.client is None:
            return
        text = self.search.get_text()
        which = self.filter.get_active_id()
        rows = [r for r in self.rows if containers.matches(r, text) and
                (which == "all" or (r["running"] or r["paused"]) == (which == "running"))]
        for child in self.note.get_children():
            child.destroy()
        if not self.rows:
            self.note.pack_start(self.empty(), True, True, 0)
        elif not rows:
            self.note.pack_start(kiteui.empty_state(
                "edit-find-symbolic", "Nothing matches",
                "No container's name, image or port has “%s”." % text if text else
                "No container is %s." % ("running" if which == "running" else "stopped")), True, True, 0)
        self.note.show_all()
        self.tiles.set_visible(bool(self.rows))
        self.table.set_visible(bool(rows))
        items = []
        whole = {g["project"]: g for g in containers.group_rows(self.rows)}
        for group in containers.group_rows(rows):
            project = group["project"]
            if project:
                members, group = group["containers"], whole[project]    # its line speaks of all of it, whatever is searched for
                collapsed = project in self.collapsed
                sig = (collapsed, group["running"], group["total"], group["working_dir"],
                       any(m["id"] in self.busy for m in group["containers"]))
                items.append(Item("project:" + project, sig, lambda _i, g=group, c=collapsed: project_line(self, self.table, g, c),
                                  group=project, sort=dict(self.shared(group), head=True, name=project.lower())))
                if collapsed:
                    continue
            for row in members if project else group["containers"]:
                sig = (row["state"], row["status"], row["name"], row["image"], tuple(p["text"] for p in row["ports"]),
                       row["restarts"], self.busy.get(row["id"]))
                n = self.numbers.get(row["id"])
                sort = dict(row, name=row["name"].lower(), ports=row["ports"][0]["host"] if row["ports"] else 0,
                            cpu=n["cpu"] if n else -1, mem=n["mem"] if n else -1)
                items.append(Item(row["id"], sig, lambda _i, r=row, p=bool(project): container_line(self, self.table, r, p),
                                  group=project, sort=sort))
        self.table.set_rows(items)              # (what a search hides loses its tick: nobody sees it)

    def shared(self, group):
        """What a project's line is sorted by: what its containers take together."""
        numbers = [self.numbers[m["id"]] for m in group["containers"] if m["id"] in self.numbers]
        return {"cpu": sum(n["cpu"] for n in numbers) if numbers else -1, "mem": sum(n["mem"] for n in numbers) if numbers else -1,
                "started": max(m["started"] for m in group["containers"]), "image": "", "short_id": "", "ports": 0}

    def rows_of(self, idents):
        idents = set(idents)
        return [r for r in self.rows if r["id"] in idents]

    def on_checks(self, idents):
        rows = self.rows_of(idents)
        self.bulk.show_for(len(rows), {
            "start": any(not r["running"] for r in rows), "stop": any(r["running"] or r["paused"] for r in rows),
            "restart": any(r["running"] for r in rows), "pause": any(r["running"] for r in rows), "delete": True})

    def on_bulk(self, action):
        rows = self.rows_of(self.table.checked())
        if action == "delete":
            self.delete_containers(rows)
        else:
            self.do(action, rows)

    def empty(self):
        from . import ui_examples
        return ui_examples.start_here(
            self.ctx, self.ICON, "Run your first container",
            "A container runs an app in a small system of its own, made from an image. Choose one of these: its "
            "settings are filled in, and it is pulled from Docker Hub when you press Run.",
            lambda example: self.run_dialog(preset=example),
            (("Run another image…", lambda: self.run_dialog()), ("Open a compose file…", self.open_compose_file)))

    # ---- actions ----
    def run_dialog(self, image="", preset=None):
        from . import ui_run
        if self.client is not None:
            ui_run.run_dialog(self.ctx, self.client, image, preset=preset)

    def container_action(self, action, row, _widget=None):
        self.do(action, [row])

    def do(self, action, rows, project=None):
        """ACTION with each of ROWS that it fits, several at a time; each line shows that it is being done."""
        client = self.client
        fits = {"start": lambda r: not r["running"], "stop": lambda r: r["running"] or r["paused"], "restart": lambda r: r["running"] or r["paused"],
                "pause": lambda r: r["running"], "unpause": lambda r: r["paused"], "kill": lambda r: r["running"] or r["paused"],
                "delete": lambda r: True}[action]
        rows = [r for r in rows if fits(r) and r["id"] not in self.busy]
        if not rows or client is None or action in ("stop", "kill") and not confirm_stop(self.ctx, rows, client):
            return

        def stop(r):
            if r["paused"]:                     # (Podman stops nothing that is paused)
                client.unpause(r["id"])
            client.stop(r["id"])
        calls = {"start": lambda r: client.unpause(r["id"]) if r["paused"] else client.start(r["id"]),
                 "stop": stop, "restart": lambda r: (r["paused"] and client.unpause(r["id"]), client.restart(r["id"])),
                 "pause": lambda r: client.pause(r["id"]), "unpause": lambda r: client.unpause(r["id"]),
                 "kill": lambda r: client.kill(r["id"]),
                 "delete": lambda r: client.remove(r["id"], force=r["running"] or r["paused"])}
        done_word, doing = VERBS[action]
        for row in rows:
            self.busy[row["id"]] = doing
        self.show_rows()
        if hasattr(self.detail, "rows_changed"):
            self.detail.rows_changed()

        def one(row):
            try:
                calls[action](row)
            except engine.EngineError as e:
                if e.status == 404 and action == "delete":
                    return None                 # gone meanwhile (--rm, another window)
                text = str(e)
                if action in ("pause", "unpause") and ("crun" in text or "cgroup" in text.lower()):
                    text = ("it cannot be paused: pausing needs the processor controls systemd gives your "
                            "account (sign out and in again after installing Machines).")
                return "%s: %s" % (row["name"], text)
            return None

        def work():
            import concurrent.futures
            # a project is started in its own order (a database before what needs it), the rest side by side
            with concurrent.futures.ThreadPoolExecutor(1 if project and action == "start" else 6) as pool:
                return [p for p in pool.map(one, rows) if p]

        def done(problems):
            for row in rows:
                self.busy.pop(row["id"], None)
            what = project or (rows[0]["name"] if len(rows) == 1 else util.plural(len(rows), "container"))
            if problems:
                self.ctx.toast("; ".join(problems[:3]) + (" … and %d more" % (len(problems) - 3) if len(problems) > 3 else ""))
            else:
                self.ctx.toast("%s %s" % (done_word, what) + (" at once" if action == "kill" else ""))
            self.show_rows()
            self.queue_refresh(50)
        self.ctx.run(work, done, lambda e: done([words(e)]))

    def delete_container(self, row, _widget=None):
        self.delete_containers([row])

    def delete_containers(self, rows):
        if not rows:
            return
        running = [r for r in rows if r["running"] or r["paused"]]
        one = len(rows) == 1
        text = ("%s deleted with what %s wrote outside %s volumes. Images and volumes are kept%s." % (
            ("The container is", "it", "its") if one else ("They are", "they", "their")) + (
            ", but for volumes without a name of those that were run to be deleted when they stop" if any(r.get("auto_remove") for r in rows) else "",))
        if running:
            text = ("It is running, so it is stopped first. " if one else
                    "%d of them %s running and %s stopped first. " % (len(running), *(("is", "is") if len(running) == 1 else ("are", "are")))) + text
        title = "Delete %s?" % rows[0]["name"] if one else "Delete %d containers?" % len(rows)
        if not one:
            text = "%s. %s" % (", ".join(r["name"] for r in rows[:6]) + (" and %d more" % (len(rows) - 6) if len(rows) > 6 else ""), text)
        if not kiteui.confirm(self.ctx.window, title, text, ok="Delete", destructive=True):
            return
        if self.detail is not None and getattr(self.detail, "ident", None) in [r["id"] for r in rows]:
            self.close_detail()
        self.do("delete", rows)

    def rename_container(self, row):
        name = kiteui.ask_text(self.ctx.window, "Rename %s" % row["name"], value=row["name"], ok="Rename")
        if not name or name == row["name"]:
            return
        try:
            name = containers.valid_name(name)
        except ValueError as e:
            self.ctx.toast(str(e))
            return
        client = self.client
        self.act(lambda: client.rename(row["id"], name), "Renamed to %s" % name)

    def menu_for(self, widget, ident):
        if ident.startswith("project:"):
            group = next((g for g in containers.group_rows(self.rows) if g["project"] == ident[8:]), None)
            if group is not None:
                self.project_menu(widget, group)
            return
        for row in self.rows_of([ident]):
            self.row_menu(widget, row)

    def row_menu(self, button, row):
        menu_at(button, self.menu_items(row))

    def menu_items(self, row, here=False):
        """What can be done with a container; HERE: its own page asks, which has the tabs."""
        from . import ui_container_more as more
        paused, running, busy = row["paused"], row["running"], row["id"] in self.busy
        items = [] if here else [
            ("View details", lambda: self.open_detail(row["id"], tab="logs"), True, "text-x-generic-symbolic"),
            ("View files", lambda: self.open_detail(row["id"], tab="files"), True, "folder-symbolic"),
            ("Open in terminal", lambda: self.open_detail(row["id"], tab="terminal"), running, "utilities-terminal-symbolic"),
            ("Stats", lambda: self.open_detail(row["id"], tab="stats"), running, None),
            None]
        if not here:
            items.append(("Restart", lambda: self.do("restart", [row]), (running or paused) and not busy, "view-refresh-symbolic"))
        items += [
            ("Resume" if paused else "Pause", lambda: self.do("unpause" if paused else "pause", [row]),
             (running or paused) and not busy, "media-playback-start-symbolic" if paused else "media-playback-pause-symbolic"),
            ("Stop at once (kill)", lambda: self.do("kill", [row]), (running or paused) and not busy, None),
            None]
        for port in row.get("ports") or ():
            if port["url"] and running:
                items.append(("Open %s" % port["url"], lambda u=port["url"]: self.ctx.open_uri(u), True, "web-browser-symbolic"))
        items += [
            None,
            ("Copy docker run", lambda: more.copy_run(self, row), True, "edit-copy-symbolic"),
            ("Copy the ID", lambda: self.copy(row["id"]), True, None),
            ("View its image", lambda: self.ctx.show_page("images", image=row.get("image_id") or row.get("image_full")),
             bool(row.get("image_id") or row.get("image_full")), None),
            None,
            ("Rename…", lambda: self.rename_container(row), True, None),
            ("Limits and restarts…", lambda: more.limits_dialog(self, row), running or self.client.name != "podman", None),
            ("Save as an image…", lambda: more.commit_dialog(self, row), True, None),
            ("Export its files…", lambda: more.export(self, row), True, None),
        ]
        if not here:
            items += [None, ("Delete…", lambda: self.delete_containers([row]), not busy, "user-trash-symbolic")]
        return items

    def copy(self, text, said="Copied"):
        from gi.repository import Gdk
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(text, -1)
        self.ctx.toast(said)

    # ---- projects ----
    def toggle_project(self, name):
        if name in self.collapsed:
            self.collapsed.discard(name)
        else:
            self.collapsed.add(name)
        self.show_rows()

    def whole_project(self, project):
        """The project with all its containers, whatever the list shows."""
        return next((g for g in containers.group_rows(self.rows) if g["project"] == project), None)

    def open_and_tick(self, ident):
        """The tick of a project whose containers are hidden: they are shown, ticked."""
        project = ident[len("project:"):]
        if project in self.collapsed:
            self.toggle_project(project)
            self.table.set_ticks([i.id for i in self.table.items if i.group == project and not i.sort.get("head")], True)

    def delete_project(self, group):
        group = self.whole_project(group["project"]) or group
        if not kiteui.confirm(
                self.ctx.window, "Delete the project %s?" % group["project"],
                "Its %s and its network are deleted (compose down). Its volumes and images are kept, "
                "and compose up starts it again." % (util.plural(group["total"], "container") + " (%s)" % ", ".join(
                    m["service"] or m["name"] for m in group["containers"][:8]) + (" and more" if group["total"] > 8 else "")),
                ok="Delete", destructive=True):
            return
        prog = compose.program()
        if prog is not None and (prog.kind == "docker-compose" or compose.can_run(group)):
            run_compose(self.ctx, self.client, "Deleting %s" % group["project"],
                        compose.project_argv(prog, group, "down"), compose.cwd_for(group),
                        done=lambda _ok: self.queue_refresh(100))
            return
        self.do("delete", group["containers"], group["project"])

    def project_menu(self, button, group):
        group = self.whole_project(group["project"]) or group
        prog = compose.program()
        runnable = prog is not None and compose.can_run(group)
        folder = group["working_dir"] if group["working_dir"] and os.path.isdir(group["working_dir"]) else None
        members, project, busy = group["containers"], group["project"], any(m["id"] in self.busy for m in group["containers"])
        paused = [m for m in members if m["paused"]]
        items = [
            ("View details", lambda: self.open_project(project), True, "text-x-generic-symbolic"),
            None,
            ("Start", lambda: self.do("start", members, project), group["running"] < group["total"] and not busy, "media-playback-start-symbolic"),
            ("Stop", lambda: self.do("stop", members, project), bool(group["running"] or paused) and not busy, "media-playback-stop-symbolic"),
            ("Restart", lambda: self.do("restart", members, project), bool(group["running"] or paused) and not busy, "view-refresh-symbolic"),
            ("Resume" if paused else "Pause", lambda: self.do("unpause" if paused else "pause", members, project),
             bool(group["running"] or paused) and not busy, None),
            None,
            ("Pull newer images", lambda: self.compose(group, "pull", "Pulling the images of %s"), runnable, None),
            ("Start again from its file (up)", lambda: self.compose(group, "up", "Starting %s"), runnable, None),
            None,
            ("Open its folder", lambda: self.ctx.open_uri(GLib.filename_to_uri(folder, None)), folder is not None,
             "folder-open-symbolic"),
            ("Collapse" if group["project"] not in self.collapsed else "Expand",
             lambda: self.toggle_project(group["project"]), True, None),
            None,
            ("Delete…", lambda: self.delete_project(group), not busy, "user-trash-symbolic"),
        ]
        if prog is None:
            items.append(("No compose program is installed", lambda: None, False, None))
        menu_at(button, items)

    def compose(self, group, action, title):
        prog = compose.program()
        if prog is None:
            self.ctx.toast("Docker Compose is not installed.")
            return
        run_compose(self.ctx, self.client, title % group["project"], compose.project_argv(prog, group, action),
                    compose.cwd_for(group), done=lambda _ok: self.queue_refresh(100))

    def open_compose_file(self):
        if self.client is None:
            return
        prog = compose.program()
        if prog is None:
            kiteui.message(self.ctx.window, "Docker Compose is not installed",
                           "Install KiteOS Machines again from App Centre to get it.", error=True)
            return
        path = choose_compose_file(self.ctx.window)
        if not path:
            return
        run_compose(self.ctx, self.client, "Starting %s" % os.path.basename(os.path.dirname(path)),
                    compose.file_argv(prog, path, "up"), compose.cwd_for(path),
                    done=lambda _ok: self.queue_refresh(100))

    # ---- the detail page ----
    def open_detail(self, ident, tab=None):
        from . import ui_container_detail
        if self.client is None:
            self.want_detail = (ident, tab, None)
            return
        if self.detail is not None and self.detail.ident == ident:
            if tab:
                self.detail.show_tab(tab)
            self.view.set_visible_child_name("detail")
            return
        self.show_detail(lambda: ui_container_detail.ContainerDetail(self.ctx, self.client, ident, self.close_detail,
                                                                     tab=tab or "logs", page=self))

    def open_project(self, project):
        from . import ui_project
        if self.detail is not None and self.detail.ident == "project:" + project:
            return
        self.show_detail(lambda: ui_project.ProjectDetail(self.ctx, self.client, project, self.close_detail, self))

    def show_detail(self, make):
        self.close_detail(animate=False)
        self.detail = make()
        self.live.stop()
        self.view.add_named(self.detail, "detail")
        self.detail.show_all()
        self.view.set_visible_child(self.detail)
        if self.on_screen:
            self.detail.shown()

    def close_detail(self, animate=True):
        detail, self.detail = self.detail, None
        if detail is None:
            return
        detail.hidden()
        detail.close()
        self.view.set_visible_child_name("list")
        if animate:
            GLib.timeout_add(150, lambda: (detail.destroy(), False)[1])
        else:
            detail.destroy()
        self.follow_numbers()
        self.queue_refresh(50)
