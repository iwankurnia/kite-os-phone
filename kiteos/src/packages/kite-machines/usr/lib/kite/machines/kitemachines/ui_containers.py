"""The Containers page: every container, grouped by compose project, with a
detail page per container (ui_container_detail). Also the pieces the
Images and Volumes pages share: EnginePage (connect off the main loop, the
engine's state in words, one /events stream while shown), the compose
output dialog and small row helpers.

Battery: one /events stream while the page is on screen (the engine tells
us what changed: no timer polls); a change is shown 0.3 s after the last
event of a burst (a one-shot timeout, only after an event). Hidden, the
stream closes, and Podman's API service leaves 5 s later.
"""
import os

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402

from . import compose, containers, engine, util  # noqa: E402

CSS = os.path.join(os.path.dirname(os.environ.get("KITE_MACHINES_CSS", "/usr/share/kite/machines/machines.css")),
                   "containers.css")
PAGE_WIDTH = 980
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
        for child in self.state_holder.get_children():
            self.state_holder.remove(child)
        button = None
        if getattr(error, "fuse", False):
            # the home folder is on overlayfs (a live session): Podman needs fuse-overlayfs
            button = Gtk.Box(spacing=8)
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

    # ---- actions ----
    def act(self, work, done_words=None, widget=None, after=None):
        """WORK() in a thread; a toast with DONE_WORDS (or the error)."""
        if widget is not None:
            widget.set_sensitive(False)

        def done(result):
            if widget is not None:
                widget.set_sensitive(True)
            if done_words:
                self.ctx.toast(done_words(result) if callable(done_words) else done_words)
            if after is not None:
                after(result)
            self.queue_refresh(100)

        def failed(error):
            if widget is not None:
                widget.set_sensitive(True)
            self.ctx.toast(words(error))
            self.queue_refresh(100)
            return False
        self.ctx.run(work, done, failed)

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
    status = kiteui.label("Running %s…" % os.path.basename(argv[0]), "kite-muted", wrap=True)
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
class ContainerRow(Gtk.ListBoxRow):
    def __init__(self, page, row, in_project=False):
        super().__init__()
        self.page = page
        self.data = row
        self.set_activatable(True)
        self.set_selectable(False)
        self.on_activate = lambda: page.open_detail(row["id"])
        kiteui.add_class(self, "kite-machines-row")
        box = Gtk.Box(spacing=12)
        kiteui.add_class(box, "kite-row")
        if in_project:
            box.set_margin_start(28)
        dot = state_dot(row["kind"])
        dot.set_valign(Gtk.Align.START)          # on the name's line, also when the buttons wrap under
        dot.set_margin_top(7)
        box.pack_start(dot, False, False, 0)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        text.set_valign(Gtk.Align.CENTER)
        title = kiteui.label(row["name"], "kite-row-title", ellipsize=True)
        title.set_width_chars(min(len(row["name"]), 14))
        text.pack_start(title, False, False, 0)
        sub = "%s · %s" % (row["status"], row["image"])
        if row["service"] and in_project:
            sub = "%s · %s" % (row["status"], row["image"])
        subtitle = kiteui.label(sub, "kite-row-subtitle", ellipsize=True)
        text.pack_start(subtitle, False, False, 0)
        if row["ports"]:
            ports = kiteui.Wrap(spacing=6, line_spacing=4)
            for port in row["ports"][:6]:
                # a link only while something answers on it
                ports.add(port_link(page.ctx, port if row["running"] else dict(port, url=None)))
            if len(row["ports"]) > 6:
                ports.add(kiteui.label("+%d" % (len(row["ports"]) - 6), "kite-muted"))
            text.pack_start(ports, False, False, 2)
        actions = Gtk.Box(spacing=2)
        actions.set_valign(Gtk.Align.CENTER)
        actions.set_halign(Gtk.Align.END)
        if row["running"] or row["paused"]:
            stop = kiteui.round_button("media-playback-stop-symbolic", "Stop")
            stop.connect("clicked", lambda b: page.container_action("stop", row, b))
            actions.pack_start(stop, False, False, 0)
        else:
            start = kiteui.round_button("media-playback-start-symbolic", "Start")
            start.connect("clicked", lambda b: page.container_action("start", row, b))
            actions.pack_start(start, False, False, 0)
        term = kiteui.round_button("utilities-terminal-symbolic", "Open in terminal")
        term.set_sensitive(row["running"])
        term.connect("clicked", lambda _b: page.open_detail(row["id"], tab="terminal"))
        actions.pack_start(term, False, False, 0)
        delete = kiteui.round_button("user-trash-symbolic", "Delete")
        delete.connect("clicked", lambda b: page.delete_container(row, b))
        actions.pack_start(delete, False, False, 0)
        more = kiteui.round_button("view-more-symbolic", "More")
        more.connect("clicked", lambda b: page.row_menu(b, row))
        actions.pack_start(more, False, False, 0)
        box.pack_start(kiteui.Reflow(text, actions, lead_room=200), True, True, 0)
        self.add(box)


def port_link(ctx, port):
    if port["url"]:
        text = GLib.markup_escape_text(port["text"])
        link = Gtk.Label()
        link.set_markup('<a href="%s" title="%s">%s</a>' % (
            GLib.markup_escape_text(port["url"]), GLib.markup_escape_text("Open %s" % port["url"]), text))
        link.connect("activate-link", lambda _l, uri: (ctx.open_uri(uri), True)[1])
        kiteui.add_class(link, "kite-machines-port")
        return link
    return kiteui.label(port["text"], "kite-machines-port", "kite-muted")


class ProjectRow(Gtk.ListBoxRow):
    def __init__(self, page, group, collapsed):
        super().__init__()
        self.set_activatable(True)
        self.set_selectable(False)
        self.on_activate = lambda: page.toggle_project(group["project"])
        kiteui.add_class(self, "kite-machines-project")
        box = Gtk.Box(spacing=12)
        kiteui.add_class(box, "kite-row")
        arrow = kiteui.icon_image("pan-end-symbolic" if collapsed else "pan-down-symbolic", 16)
        arrow.set_valign(Gtk.Align.START)
        arrow.set_margin_top(3)
        box.pack_start(arrow, False, False, 0)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        text.set_valign(Gtk.Align.CENTER)
        title_line = Gtk.Box(spacing=8)
        title = kiteui.label(group["project"], "kite-row-title", ellipsize=True)
        title.set_width_chars(min(len(group["project"]), 14))
        title_line.pack_start(title, False, False, 0)
        title_line.pack_start(tag("Compose"), False, False, 0)
        text.pack_start(title_line, False, False, 0)
        running, total = group["running"], group["total"]
        if running == total:
            sub = "All %s running" % util.plural(total, "container") if total > 1 else "Running"
        elif running == 0:
            sub = "Stopped · %s" % util.plural(total, "container")
        else:
            sub = "%d of %s running" % (running, util.plural(total, "container"))
        if group["working_dir"]:
            sub += " · " + group["working_dir"].replace(os.path.expanduser("~"), "~", 1)
        text.pack_start(kiteui.label(sub, "kite-row-subtitle", ellipsize=True), False, False, 0)
        actions = Gtk.Box(spacing=2)
        actions.set_valign(Gtk.Align.CENTER)
        actions.set_halign(Gtk.Align.END)
        if running:
            stop = kiteui.round_button("media-playback-stop-symbolic", "Stop the project")
            stop.connect("clicked", lambda b: page.project_action("stop", group, b))
            actions.pack_start(stop, False, False, 0)
        if running < total:
            start = kiteui.round_button("media-playback-start-symbolic", "Start the project")
            start.connect("clicked", lambda b: page.project_action("start", group, b))
            actions.pack_start(start, False, False, 0)
        restart = kiteui.round_button("view-refresh-symbolic", "Restart the project")
        restart.connect("clicked", lambda b: page.project_action("restart", group, b))
        actions.pack_start(restart, False, False, 0)
        delete = kiteui.round_button("user-trash-symbolic", "Delete the project (compose down)")
        delete.connect("clicked", lambda b: page.delete_project(group, b))
        actions.pack_start(delete, False, False, 0)
        more = kiteui.round_button("view-more-symbolic", "More")
        more.connect("clicked", lambda b: page.project_menu(b, group))
        actions.pack_start(more, False, False, 0)
        box.pack_start(kiteui.Reflow(text, actions, lead_room=200), True, True, 0)
        self.add(box)


# ------------------------------------------------------------------- page --
class ContainersPage(EnginePage):
    EVENT_TYPES = ("container",)
    ICON = "kite-machines-container-symbolic"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.rows = []
        self.signature = None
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
        self.subtitle = kiteui.label("", "kite-subtitle")
        self.search = kiteui.search_entry("Search containers")
        self.search.set_size_request(260, -1)
        self.search.connect("search-changed", lambda *_: self.show_rows())
        self.filter = kiteui.pill_group([("all", "All"), ("running", "Running")],
                                        on_change=lambda *_: self.show_rows())
        run = kiteui.pill_button("Run a container", icon="list-add-symbolic", suggested=True)
        run.connect("clicked", lambda *_: self.run_dialog())
        open_file = kiteui.pill_button("Open a compose file…", icon="document-open-symbolic")
        open_file.connect("clicked", lambda *_: self.open_compose_file())
        self.build_frame("Containers", self.subtitle, toolbar(self.search, self.filter, open_file, run))
        self.main = real_main

    # ---- the page contract ----
    def open(self, container=None, tab=None, action=None, **_kw):
        """container=ID: its detail page (tab="logs", "terminal", "stats",
        "inspect", "mounts"); action="run": the Run a container dialog;
        action="compose": the Open a compose file chooser."""
        if action in ("run", "compose"):
            if self.client is None:
                self.want_action = action
            else:
                GLib.idle_add(lambda: (self.do_action(action), False)[1])
        if container:
            if self.client is None:
                self.want_detail = (container, tab)
            else:
                self.open_detail(container, tab=tab)

    def shown(self):
        super().shown()
        if self.detail is not None:
            self.detail.shown()

    def hidden(self):
        super().hidden()
        if self.detail is not None:
            self.detail.hidden()

    def event_seen(self, event):
        if self.detail is not None:
            self.detail.on_event(event)

    # ---- data ----
    def load(self, client):
        return [containers.container_row(c) for c in client.containers(all=True)]

    def show_data(self, rows):
        self.rows = rows
        running = sum(1 for r in rows if r["running"])
        if rows:
            self.subtitle.set_text("%s · %d running · %s" % (
                util.plural(len(rows), "container"), running, self.client.title))
        else:
            self.subtitle.set_text(self.client.title)
        self.show_rows()
        if self.want_detail:
            ident, tab = self.want_detail
            self.want_detail = None
            self.open_detail(ident, tab=tab)
        if self.want_action:
            action, self.want_action = self.want_action, None
            GLib.idle_add(lambda: (self.do_action(action), False)[1])

    def do_action(self, action):
        if action == "run":
            self.run_dialog()
        elif action == "compose":
            self.open_compose_file()

    def show_rows(self):
        if self.client is None:
            return
        text = self.search.get_text()
        only_running = self.filter.get_active_id() == "running"
        rows = [r for r in self.rows if containers.matches(r, text) and (r["running"] or not only_running)]
        signature = (tuple((r["id"], r["state"], r["status"], r["name"], tuple(p["text"] for p in r["ports"]))
                           for r in rows), tuple(sorted(self.collapsed)), bool(self.rows), text, only_running)
        if signature == self.signature and self.body.get_children():
            return
        self.signature = signature
        adj = self.scroller.get_vadjustment()
        where = adj.get_value()
        self.clear_body()
        if not self.rows:
            self.body.pack_start(self.empty(), True, True, 0)
        elif not rows:
            self.body.pack_start(kiteui.empty_state(
                "edit-find-symbolic", "Nothing matches",
                "No container's name, image or port has “%s”." % text if text else "No container is running."),
                False, False, 0)
        for group in containers.group_rows(rows):
            card = kiteui.Card()
            kiteui.add_class(card, "kite-machines-list")
            if group["project"]:
                collapsed = group["project"] in self.collapsed
                card.add_row(ProjectRow(self, group, collapsed))
                if not collapsed:
                    for row in group["containers"]:
                        card.add_row(ContainerRow(self, row, in_project=True))
            else:
                for row in group["containers"]:
                    card.add_row(ContainerRow(self, row))
            self.body.pack_start(card, False, False, 0)
        self.body.show_all()
        GLib.idle_add(lambda: (adj.set_value(min(where, adj.get_upper() - adj.get_page_size())), False)[1])

    def empty(self):
        buttons = Gtk.Box(spacing=8)
        buttons.set_halign(Gtk.Align.CENTER)
        try_it = kiteui.pill_button("Try nginx, a web server", suggested=True)
        try_it.connect("clicked", lambda b: self.try_nginx(b))
        own = kiteui.pill_button("Run a container…")
        own.connect("clicked", lambda *_: self.run_dialog())
        buttons.pack_start(try_it, False, False, 0)
        buttons.pack_start(own, False, False, 0)
        return kiteui.empty_state(
            self.ICON, "No containers yet",
            "A container runs an app in a small system of its own, made from an image. "
            "Try nginx: it is pulled from Docker Hub and opens in your browser on port 8080. "
            "Or open a compose file to start a whole project.", buttons)

    # ---- actions ----
    def try_nginx(self, button):
        from . import ui_run
        ui_run.quick_run(self.ctx, self.client, "nginx:alpine", name="hello-nginx",
                         ports=[("", 8080, 80, "tcp")], widget=button,
                         started=lambda _id: self.queue_refresh(100))

    def run_dialog(self, image=""):
        from . import ui_run
        if self.client is None:
            return
        ui_run.run_dialog(self.ctx, self.client, image)

    def container_action(self, action, row, widget=None):
        client = self.client
        name = row["name"]
        verbs = {"start": ("Started %s", client.start), "stop": ("Stopped %s", client.stop),
                 "restart": ("Restarted %s", client.restart), "pause": ("Paused %s", client.pause),
                 "unpause": ("Resumed %s", client.unpause), "kill": ("Stopped %s at once", client.kill)}
        text, call = verbs[action]

        def work():
            try:
                call(row["id"])
            except engine.EngineError as e:
                if action in ("pause", "unpause") and ("crun" in str(e) or "cgroup" in str(e).lower()):
                    raise engine.EngineError(
                        "%s cannot be paused: pausing needs the processor controls systemd gives your "
                        "account (sign out and in again after installing Machines)." % name) from None
                raise
        self.act(work, text % name, widget)

    def delete_container(self, row, widget=None):
        running = row["running"] or row["paused"]
        text = "The container is deleted with what it wrote outside its volumes. Its image and volumes are kept."
        if running:
            text = "It is running, so it is stopped first. " + text
        if not kiteui.confirm(self.ctx.window, "Delete %s?" % row["name"], text, ok="Delete", destructive=True):
            return
        client = self.client
        if self.detail is not None and self.detail.ident == row["id"]:
            self.close_detail()
        self.act(lambda: client.remove(row["id"], force=running), "Deleted %s" % row["name"], widget)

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

    def row_menu(self, button, row):
        paused = row["paused"]
        running = row["running"]
        items = [
            ("Logs", lambda: self.open_detail(row["id"], tab="logs"), True, "text-x-generic-symbolic"),
            ("Open in terminal", lambda: self.open_detail(row["id"], tab="terminal"), running,
             "utilities-terminal-symbolic"),
            ("Stats", lambda: self.open_detail(row["id"], tab="stats"), running, None),
            None,
            ("Restart", lambda: self.container_action("restart", row), running or paused, "view-refresh-symbolic"),
            ("Resume" if paused else "Pause", lambda: self.container_action("unpause" if paused else "pause", row),
             running or paused, "media-playback-pause-symbolic"),
            ("Stop at once (kill)", lambda: self.container_action("kill", row), running, None),
            None,
            ("Rename…", lambda: self.rename_container(row), True, None),
            ("Copy the ID", lambda: self.copy(row["id"]), True, "edit-copy-symbolic"),
        ]
        for port in row["ports"]:
            if port["url"]:
                items.append(("Open %s" % port["url"], lambda u=port["url"]: self.ctx.open_uri(u), True, None))
        menu_at(button, items)

    def copy(self, text):
        from gi.repository import Gdk
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(text, -1)
        self.ctx.toast("Copied")

    # ---- projects ----
    def toggle_project(self, name):
        if name in self.collapsed:
            self.collapsed.discard(name)
        else:
            self.collapsed.add(name)
        self.show_rows()

    def project_action(self, action, group, widget=None):
        client = self.client
        members = group["containers"]

        def work():
            problems = []
            for m in members:
                try:
                    if action == "start" and not m["running"]:
                        client.unpause(m["id"]) if m["paused"] else client.start(m["id"])
                    elif action == "stop" and (m["running"] or m["paused"]):
                        client.stop(m["id"])
                    elif action == "restart":
                        client.restart(m["id"])
                except engine.EngineError as e:
                    problems.append("%s: %s" % (m["name"], e))
            if problems:
                raise engine.EngineError("; ".join(problems))
        done = {"start": "Started %s", "stop": "Stopped %s", "restart": "Restarted %s"}[action]
        self.act(work, done % group["project"], widget)

    def delete_project(self, group, widget=None):
        if not kiteui.confirm(
                self.ctx.window, "Delete the project %s?" % group["project"],
                "Its %s and its network are deleted (compose down). Its volumes and images are kept, "
                "and compose up starts it again." % util.plural(group["total"], "container"),
                ok="Delete", destructive=True):
            return
        prog = compose.program()
        if prog is not None and (prog.kind == "docker-compose" or compose.can_run(group)):
            run_compose(self.ctx, self.client, "Deleting %s" % group["project"],
                        compose.project_argv(prog, group, "down"), compose.cwd_for(group),
                        done=lambda _ok: self.queue_refresh(100))
            return
        client = self.client
        members = group["containers"]

        def work():
            for m in members:
                client.remove(m["id"], force=True)
        self.act(work, "Deleted %s" % group["project"], widget)

    def project_menu(self, button, group):
        prog = compose.program()
        runnable = prog is not None and compose.can_run(group)
        folder = group["working_dir"] if group["working_dir"] and os.path.isdir(group["working_dir"]) else None
        items = [
            ("Logs of every service", lambda: self.compose(group, "logs", "Logs of %s"), runnable,
             "text-x-generic-symbolic"),
            ("Pull newer images", lambda: self.compose(group, "pull", "Pulling the images of %s"), runnable, None),
            ("Start again from its file (up)", lambda: self.compose(group, "up", "Starting %s"), runnable, None),
            None,
            ("Open its folder", lambda: self.ctx.open_uri(GLib.filename_to_uri(folder, None)), folder is not None,
             "folder-open-symbolic"),
            ("Collapse" if group["project"] not in self.collapsed else "Expand",
             lambda: self.toggle_project(group["project"]), True, None),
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
            self.want_detail = (ident, tab)
            return
        if self.detail is not None and self.detail.ident == ident:
            if tab:
                self.detail.show_tab(tab)
            self.view.set_visible_child_name("detail")
            return
        self.close_detail(animate=False)
        self.detail = ui_container_detail.ContainerDetail(self.ctx, self.client, ident, self.close_detail,
                                                          tab=tab or "logs", page=self)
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
        self.queue_refresh(50)
