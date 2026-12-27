"""The Virtual machines page: a tile per machine (its last screen, its state),
New virtual machine, Import from VMware, and inside the page a machine's
detail view (Back): Start/Open screen, Pause/Resume, Suspend, Shut down,
snapshots, Settings, Clone, Delete. The New VM flow (ui_vm_new) and a
machine's settings (ui_vm_settings) are views of this page too.

    page.open(action="new")      the New virtual machine flow
    page.open(action="import")   Import from VMware (choose a .vmx)
    page.open(vm=NAME)           that machine's detail view

Battery: libvirt's lifecycle events tell the page what changed (no polling).
Screens of RUNNING machines are fetched only while the page is on screen,
every THUMB_SECONDS, one at a time, never in Battery saver
(/run/kite/power says "saving"); the last one is kept in
~/.cache/kite/machines/thumbs so a machine that is off still shows it. The
timer exists only while the page is shown and a machine runs.
"""
import os
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402

from . import util, virt  # noqa: E402

CSS = os.path.join(os.path.dirname(os.environ.get("KITE_MACHINES_CSS", "/usr/share/kite/machines/machines.css")),
                   "vms.css")
PAGE_WIDTH = 1180
THUMB_W, THUMB_H = 224, 140
DETAIL_W, DETAIL_H = 400, 250
THUMB_SECONDS = 5
POWER_FILE = "/run/kite/power"
STATE_DOT = {"running": "running", "paused": "paused", "suspended": "saved", "saving": "busy",
             "starting": "busy", "stopping": "busy", "crashed": "failed", "sleeping": "paused"}


def load_css():
    kiteui.init(None, extra_css=CSS)


def words(error):
    if isinstance(error, (virt.Error, virt.Unavailable, ValueError)):
        return str(error)
    if isinstance(error, GLib.Error):
        return error.message
    if isinstance(error, OSError):
        return error.strerror or str(error)
    return str(error) or type(error).__name__


def battery_saver():
    try:
        with open(POWER_FILE, encoding="ascii") as f:
            return f.read().strip() == "saving"
    except OSError:
        return False


def thumbs_dir():
    base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return os.path.join(base, "kite", "machines", "thumbs")


def thumb_path(uuid):
    return os.path.join(thumbs_dir(), "%s.png" % uuid)


def gib(mib):
    return ("%.1f GB" % (mib / 1024.0)).replace(".0 ", " ")


def size(n):
    """Bytes in the units disk and memory sizes are set in (1 GB = 1024 MB,
    as the New machine form and VMware count them)."""
    n = float(n or 0)
    for unit, step in (("GB", 1024.0 ** 3), ("MB", 1024.0 ** 2), ("KB", 1024.0)):
        if n >= step:
            value = n / step
            return ("%.1f %s" % (value, unit)).replace(".0 ", " ") if value < 10 else "%d %s" % (round(value), unit)
    return "%d B" % n


def tag(text, *classes):
    widget = kiteui.label(text, "kite-tag", *classes)
    widget.set_valign(Gtk.Align.CENTER)
    return widget


def state_dot(state):
    dot = Gtk.Box()
    dot.set_valign(Gtk.Align.CENTER)
    kiteui.add_class(dot, "kite-machines-dot", STATE_DOT.get(state, "off"))
    return dot


def menu_at(widget, items):
    return kiteui.popup_menu(widget, Gtk.get_current_event(), items)


def facts(vm):
    """One line about a machine: "Debian 13 · 2 GB · 2 processors"."""
    return "%s · %s · %s" % (vm["os_name"], gib(vm["memory_mib"]), util.plural(vm["vcpus"], "processor"))


# ---------------------------------------------------------------- thumbnail --
class Thumb(Gtk.DrawingArea):
    """A machine's screen, letter-boxed on a dark rounded panel; its icon on a
    soft panel when there is no picture yet."""

    def __init__(self, width, height, grow=False):
        super().__init__()
        self.width, self.height = width, height
        self.grow = grow                       # wider when there is room, 16:10
        self.pixbuf = None
        self.state = "off"
        self.connect("draw", self.on_draw)
        kiteui.add_class(self, "kite-machines-thumb")

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_get_preferred_width(self):
        # narrower than its natural size in a small window (down to 200 px)
        return min(200, self.width), self.width

    def do_get_preferred_height(self):
        return self.height, self.height

    def do_get_preferred_height_for_width(self, width):
        if not self.grow:
            width = min(width, self.width)
        h = int(width * self.height / float(self.width))
        return h, h

    def set_picture(self, path_or_pixbuf):
        pixbuf = path_or_pixbuf
        if isinstance(path_or_pixbuf, str):
            try:
                pixbuf = GdkPixbuf.Pixbuf.new_from_file(path_or_pixbuf)
            except GLib.Error:
                pixbuf = None
        self.pixbuf = pixbuf
        self.queue_draw()

    def set_state(self, state):
        if state != self.state:
            self.state = state
            self.queue_draw()

    def on_draw(self, widget, cr):
        import math
        w, h = widget.get_allocated_width(), widget.get_allocated_height()
        r = 8
        cr.new_sub_path()
        cr.arc(w - r, r, r, -math.pi / 2, 0)
        cr.arc(w - r, h - r, r, 0, math.pi / 2)
        cr.arc(r, h - r, r, math.pi / 2, math.pi)
        cr.arc(r, r, r, math.pi, 1.5 * math.pi)
        cr.close_path()
        cr.clip()
        ctx = widget.get_style_context()
        if self.pixbuf is not None:
            cr.set_source_rgb(0.08, 0.08, 0.09)
            cr.paint()
            pw, ph = self.pixbuf.get_width(), self.pixbuf.get_height()
            scale = min(w / float(pw), h / float(ph))
            dw, dh = pw * scale, ph * scale
            cr.save()
            cr.translate((w - dw) / 2.0, (h - dh) / 2.0)
            cr.scale(scale, scale)
            Gdk.cairo_set_source_pixbuf(cr, self.pixbuf, 0, 0)
            cr.paint_with_alpha(1.0 if self.state in ("running", "paused") else 0.55)
            cr.restore()
        else:
            found, colour = ctx.lookup_color("kite_fill")
            if found:
                Gdk.cairo_set_source_rgba(cr, colour)
                cr.paint()
            theme = Gtk.IconTheme.get_default()
            size = 40 if h < 200 else 56
            try:
                info = theme.lookup_icon("kite-machines-vm-symbolic", size, 0)
                if info is not None:
                    fg = ctx.get_color(widget.get_state_flags())
                    fg.alpha = 0.45
                    icon, _sym = info.load_symbolic(fg, None, None, None)
                    Gdk.cairo_set_source_pixbuf(cr, icon, (w - icon.get_width()) / 2.0,
                                                (h - icon.get_height()) / 2.0)
                    cr.paint()
            except GLib.Error:
                pass
        if self.state == "paused":
            # two bars on a dark disc: the machine is paused
            cx, cy, rad = w / 2.0, h / 2.0, 22
            cr.set_source_rgba(0, 0, 0, 0.55)
            cr.arc(cx, cy, rad, 0, 2 * math.pi)
            cr.fill()
            cr.set_source_rgb(1, 1, 1)
            cr.rectangle(cx - 8, cy - 9, 5, 18)
            cr.rectangle(cx + 3, cy - 9, 5, 18)
            cr.fill()
        return False


# --------------------------------------------------------------------- tile --
class Tile(Gtk.FlowBoxChild):
    def __init__(self, page, vm):
        super().__init__()
        self.page = page
        self.vm = vm
        kiteui.add_class(self, "kite-machines-tile")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.thumb = Thumb(THUMB_W, THUMB_H, grow=True)
        box.pack_start(self.thumb, False, False, 0)
        line = Gtk.Box(spacing=8)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.name = kiteui.label(vm["title"], "kite-machines-tile-name", ellipsize=True)
        self.name.set_max_width_chars(20)       # one long name would make every tile as wide as the page
        text.pack_start(self.name, False, False, 0)
        state_line = Gtk.Box(spacing=6)
        self.dot = state_dot(vm["state"])
        state_line.pack_start(self.dot, False, False, 0)
        self.state = kiteui.label(vm["state_text"], "kite-muted", ellipsize=True)
        state_line.pack_start(self.state, False, False, 0)
        text.pack_start(state_line, False, False, 0)
        line.pack_start(text, True, True, 0)
        self.button = kiteui.round_button("media-playback-start-symbolic", "Start", flat=False)
        self.button.connect("clicked", lambda _b: self.page.primary(self.vm))
        line.pack_end(self.button, False, False, 0)
        box.pack_start(line, False, False, 0)
        self.add(box)
        self.update(vm)

    def update(self, vm):
        self.vm = vm
        self.name.set_text(vm["title"])
        self.state.set_text(vm["state_text"])
        kiteui.add_class(self.dot, "kite-machines-dot")
        ctx = self.dot.get_style_context()
        for cls in set(STATE_DOT.values()) | {"off"}:
            ctx.remove_class(cls)
        ctx.add_class(STATE_DOT.get(vm["state"], "off"))
        self.thumb.set_state(vm["state"])
        icon, tip = primary_look(vm["state"])
        self.button.get_child().set_from_icon_name(icon, Gtk.IconSize.BUTTON)
        self.button.set_tooltip_text(tip)
        self.button.set_sensitive(vm["state"] not in ("saving", "stopping", "starting"))
        self.set_tooltip_text(None)


def primary_look(state):
    """(icon, words) of a machine's main action in its state."""
    if state in ("running",):
        return "kite-machines-screen-symbolic", "Open screen"
    if state == "paused":
        return "media-playback-start-symbolic", "Resume"
    if state == "suspended":
        return "media-playback-start-symbolic", "Start (from where it was saved)"
    return "media-playback-start-symbolic", "Start"


# --------------------------------------------------------------------- page --
class VmsPage(Gtk.Box):
    def __init__(self, ctx):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        load_css()
        kiteui.add_class(self, "kite-machines-page", "kite-machines-vms")
        self.ctx = ctx
        self.manager = None
        self.host = virt.host()
        self.vms = []
        self.tiles = {}
        self.on_screen = False
        self.token = None
        self.loading = False
        self.again = False
        self.pending = 0
        self.thumb_source = 0
        self.thumb_busy = False
        self.thumb_round = []
        self.thumb_cache = {}
        self.busy_names = set()
        self.detail = None
        self.view_stack = []
        self.tasks = []                       # the TaskViews that still work, on show or not
        self.wanted = None                    # open(...) before the list was read

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(100)
        busy = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        busy.set_valign(Gtk.Align.CENTER)
        busy.set_halign(Gtk.Align.CENTER)
        self.spinner = Gtk.Spinner()
        self.spinner.set_size_request(32, 32)
        busy.pack_start(self.spinner, False, False, 0)
        busy.pack_start(kiteui.label("Starting the virtual machine service…", "kite-muted"), False, False, 0)
        self.stack.add_named(busy, "busy")
        self.state_holder = Gtk.Box()
        self.stack.add_named(self.state_holder, "state")
        self.stack.add_named(self.build_list(), "list")
        self.pack_start(self.stack, True, True, 0)

    # ---- the page contract ----
    def shown(self):
        self.on_screen = True
        if self.view_stack and self.view_stack[-1] in self.tasks:
            self.home()                         # back from another page: the machines, not the job that goes on
        if self.manager is None:
            self.stack.set_visible_child_name("busy")
            self.spinner.start()
        self.refresh()
        view = self.stack.get_visible_child()
        if hasattr(view, "shown"):
            view.shown()

    def hidden(self):
        self.on_screen = False
        self.spinner.stop()
        if self.token is not None and self.manager is not None:
            self.manager.unwatch(self.token)
            self.token = None
        self.stop_thumbs()
        if self.pending:
            GLib.source_remove(self.pending)
            self.pending = 0
        view = self.stack.get_visible_child()
        if hasattr(view, "hidden"):
            view.hidden()

    def open(self, action=None, vm=None, **_kw):
        if action == "new":
            self.show_new()
        elif action == "import":
            self.import_vmware()
        elif action == "task" and self.tasks:
            if len(self.tasks) == 1:
                self.show_task(self.tasks[0])
            else:                               # which one? the list has them all, above the machines
                self.home()
        elif vm:
            if any(v["name"] == vm for v in self.vms):
                self.show_detail(vm)
            else:
                self.wanted = vm

    # ---- data ----
    def refresh(self):
        if self.loading:
            self.again = True
            return
        self.loading = True

        def work():
            manager = self.ctx.vms()
            return manager, manager.list()

        def done(result):
            self.loading = False
            self.manager, vms = result
            if self.token is None and self.on_screen:
                self.token = self.manager.watch(self.on_event)
            self.show_vms(vms)
            if self.again:
                self.again = False
                self.refresh()

        def failed(error):
            self.loading = False
            self.again = False
            self.spinner.stop()
            self.show_state("dialog-error-symbolic", "Virtual machines are not available", words(error),
                            kiteui.pill_button("Try again"), self.retry)
            return False
        self.ctx.run(work, done, failed)

    def retry(self):
        self.stack.set_visible_child_name("busy")
        self.spinner.start()
        self.refresh()

    def queue_refresh(self, delay=150):
        if self.pending:
            GLib.source_remove(self.pending)

        def fire():
            self.pending = 0
            if self.on_screen:
                self.refresh()
            return False
        self.pending = GLib.timeout_add(delay, fire)

    def on_event(self, name, state):
        if not self.on_screen:
            return
        if state == "disconnected":
            self.queue_refresh(500)
            return
        self.queue_refresh()

    def show_state(self, icon, title, text, button=None, callback=None):
        for child in self.state_holder.get_children():
            self.state_holder.remove(child)
        if button is not None and callback is not None:
            button.connect("clicked", lambda _b: callback())
        state = kiteui.empty_state(icon, title, text, button)
        state.set_hexpand(True)
        self.state_holder.pack_start(state, True, True, 0)
        self.state_holder.show_all()
        self.stack.set_visible_child_name("state")

    # ---- the list view ----
    def build_list(self):
        main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        titles.pack_start(kiteui.label("Virtual machines", "kite-title", wrap=True), False, False, 0)
        self.subtitle = kiteui.label("", "kite-subtitle", wrap=True)
        titles.pack_start(self.subtitle, False, False, 0)
        head.pack_start(titles, False, False, 0)
        bar = kiteui.Wrap(spacing=8, line_spacing=8)
        new = kiteui.pill_button("New virtual machine", icon="list-add-symbolic", suggested=True)
        new.connect("clicked", lambda _b: self.show_new())
        bar.add(new)
        imp = kiteui.pill_button("Import from VMware", icon="document-open-symbolic")
        imp.connect("clicked", lambda _b: self.import_vmware())
        bar.add(imp)
        head.pack_start(bar, False, False, 0)
        top = kiteui.page(head, width=PAGE_WIDTH, scroll=False)
        top.column.set_margin_bottom(12)
        main.pack_start(top, False, False, 0)

        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        self.kvm_banner = kiteui.banner("", "warning")
        self.kvm_banner.set_no_show_all(True)
        self.body.pack_start(self.kvm_banner, False, False, 0)
        self.flow = Gtk.FlowBox()
        self.flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self.flow.set_activate_on_single_click(True)
        self.flow.set_homogeneous(True)
        self.flow.set_min_children_per_line(1)
        self.flow.set_max_children_per_line(6)
        self.flow.set_column_spacing(16)
        self.flow.set_row_spacing(16)
        self.flow.set_valign(Gtk.Align.START)
        self.flow.connect("child-activated", lambda _f, tile: self.show_detail(tile.vm["name"]))
        self.flow.connect("button-press-event", self.on_flow_press)
        self.flow.connect("popup-menu", self.on_flow_menu_key)
        self.task_card = kiteui.Card()        # copies, imports and downloads under way
        self.task_card.set_no_show_all(True)
        self.body.pack_start(self.task_card, False, False, 0)
        self.body.pack_start(self.flow, False, False, 0)
        self.empty = self.start_here()
        self.empty.set_no_show_all(True)
        self.body.pack_start(self.empty, False, False, 0)
        for hidden in (self.kvm_banner, self.empty):    # (show_all() does nothing on them: their words are
            for child in hidden.get_children():         # shown here, and they come up with them)
                child.show_all()
        scroller = kiteui.page(self.body, width=PAGE_WIDTH)
        scroller.column.set_margin_top(4)
        main.pack_start(scroller, True, True, 0)
        return main

    def start_here(self):
        """No machine yet: what one is for, and the three ways to the first."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        state = kiteui.empty_state(
            "kite-machines-vm-symbolic", "Make your first virtual machine",
            "A whole computer in a window: try another system, or keep one Windows program at hand, without touching this one.")
        box.pack_start(state, False, False, 0)
        ways = Gtk.FlowBox(homogeneous=True, min_children_per_line=1, max_children_per_line=3,
                           selection_mode=Gtk.SelectionMode.NONE, column_spacing=12, row_spacing=12)
        kiteui.add_class(ways, "kite-machines-tiles-row")
        for icon, title, text, callback in (
                ("kite-machines-pull-symbolic", "Debian or Ubuntu", "Downloaded for you, with its checksum", self.show_new),
                ("media-optical-symbolic", "An installer you have", "An ISO file, such as Windows 11's", self.show_new),
                ("document-open-symbolic", "One from VMware", "A copy; the VMware machine stays as it is", self.import_vmware)):
            button = Gtk.Button()
            kiteui.add_class(button, "kite-card", "kite-machines-example")
            line = Gtk.Box(spacing=12)
            line.pack_start(kiteui.icon_image(icon, 20), False, False, 0)
            words_ = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            words_.pack_start(kiteui.label(title, "kite-machines-card-title", ellipsize=True), False, False, 0)
            words_.pack_start(kiteui.label(text, "kite-muted", "kite-small", ellipsize=True), False, False, 0)
            line.pack_start(words_, True, True, 0)
            button.add(line)
            button.set_size_request(220, -1)
            button.connect("clicked", lambda _b, c=callback: c())
            ways.add(button)
            button.get_parent().set_can_focus(False)
        box.pack_start(ways, False, False, 0)
        return box

    def on_flow_press(self, _flow, event):
        """A right-click (or a long press's button 3) on a tile: its menu."""
        if event.type != Gdk.EventType.BUTTON_PRESS or event.button != 3:
            return False
        tile = self.flow.get_child_at_pos(int(event.x), int(event.y))
        if tile is None:
            return False
        self.machine_menu(tile, tile.vm)
        return True

    def on_flow_menu_key(self, _flow):
        """The Menu key (Shift+F10) on the focused tile."""
        tile = self.flow.get_focus_child()
        if tile is None:
            return False
        self.machine_menu(tile, tile.vm)
        return True

    def show_vms(self, vms):
        self.spinner.stop()
        self.vms = vms
        names = {v["name"] for v in vms}
        for name in list(self.tiles):
            if name not in names:
                tile = self.tiles.pop(name)
                self.flow.remove(tile)
                tile.destroy()
        for i, vm in enumerate(vms):
            tile = self.tiles.get(vm["name"])
            if tile is None:
                tile = Tile(self, vm)
                self.tiles[vm["name"]] = tile
                self.flow.insert(tile, i)
                tile.show_all()
                self.load_cached_thumb(vm, tile.thumb)
            else:
                tile.update(vm)
        running = [v for v in vms if v["state"] in ("running", "paused")]
        if not vms:
            self.subtitle.set_text("Whole computers in a window: another system beside KiteOS.")
        else:
            self.subtitle.set_text("%s%s" % (util.plural(len(vms), "machine"),
                                             (", %d running" % len(running)) if running else ""))
        if not self.host["kvm"]:
            self.kvm_banner.get_children()[0].set_text(
                "This computer cannot run virtual machines at full speed, so they will be slow. %s"
                % self.host["kvm_reason"])
            self.kvm_banner.show()
        else:
            self.kvm_banner.hide()
        self.empty.set_visible(not vms)
        if self.stack.get_visible_child_name() in ("busy", "state"):
            self.stack.set_visible_child_name("list")
        if self.detail is not None:
            vm = next((v for v in vms if v["name"] == self.detail.name), None)
            if vm is None and self.stack.get_visible_child() is self.detail:
                self.back()
            elif vm is not None:
                self.detail.update(vm)
        if self.wanted and self.wanted in names:
            wanted, self.wanted = self.wanted, None
            self.show_detail(wanted)
        self.plan_thumbs()

    # ---- thumbnails ----
    def load_cached_thumb(self, vm, thumb):
        path = thumb_path(vm["uuid"])
        if os.path.isfile(path):
            thumb.set_picture(path)

    def plan_thumbs(self):
        """Keep the screens of running machines fresh while the page is on
        screen: one timer, only while something runs, never in Battery saver."""
        running = [v["name"] for v in self.vms if v["state"] == "running"]
        if not self.on_screen or not running or battery_saver():
            self.stop_thumbs()
            return
        if not self.thumb_source:
            self.take_thumbs()
            self.thumb_source = GLib.timeout_add_seconds(THUMB_SECONDS, self.take_thumbs)

    def stop_thumbs(self):
        if self.thumb_source:
            GLib.source_remove(self.thumb_source)
            self.thumb_source = 0

    def take_thumbs(self):
        if not self.on_screen or battery_saver():
            self.thumb_source = 0
            return False
        self.ctx.sampled()
        if self.thumb_busy or self.manager is None:
            return True
        view = self.stack.get_visible_child()
        if view is self.detail and self.detail is not None:
            names = [self.detail.name]
        elif self.stack.get_visible_child_name() == "list":
            names = [v["name"] for v in self.vms if v["state"] == "running"]
        else:
            return True
        names = [n for n in names if any(v["name"] == n and v["state"] == "running" for v in self.vms)]
        if not names:
            return True
        self.thumb_busy = True
        manager = self.manager
        by_name = {v["name"]: v for v in self.vms}

        def work():
            out = {}
            for name in names:
                try:
                    png = manager.screenshot(name)
                except virt.Error:
                    continue
                if png:
                    out[name] = png
            return out

        def done(pictures):
            self.thumb_busy = False
            for name, png in pictures.items():
                pixbuf = pixbuf_from_png(png, DETAIL_W * 2)
                if pixbuf is None:
                    continue
                tile = self.tiles.get(name)
                if tile is not None:
                    tile.thumb.set_picture(pixbuf)
                if self.detail is not None and self.detail.name == name:
                    self.detail.thumb.set_picture(pixbuf)
                vm = by_name.get(name)
                if vm:
                    save_thumb(pixbuf, thumb_path(vm["uuid"]))

        def failed(_e):
            self.thumb_busy = False
            return False
        self.ctx.run(work, done, failed)
        return True

    # ---- actions ----
    def primary(self, vm):
        state = vm["state"]
        if state == "running":
            self.ctx.open_console(vm["name"])
        elif state == "paused":
            self.act(vm["name"], lambda m: m.resume(vm["name"]))
        elif state in ("off", "suspended", "crashed"):
            self.start(vm["name"])

    def start(self, name, open_screen=True):
        def after(_r):
            if open_screen:
                self.ctx.open_console(name)
        self.act(name, lambda m: m.start(name), after=after)

    def act(self, name, work, done_words=None, after=None, refused=None, anyway=False):
        """WORK(manager) in a thread; a toast with what went wrong (then REFUSED()).
        One thing at a time for a machine (a second click is no second start),
        but for what must always go (ANYWAY: Force off)."""
        if name in self.busy_names and not anyway:
            self.ctx.toast("%s is still busy with the last request." % name)
            if refused is not None:
                refused()
            return
        manager = self.manager

        def run():
            return work(manager or self.ctx.vms())

        def done(result):
            self.busy_names.discard(name)
            if done_words:
                self.ctx.toast(done_words(result) if callable(done_words) else done_words)
            if after is not None:
                after(result)
            self.queue_refresh(50)

        def failed(error):
            self.busy_names.discard(name)
            self.ctx.toast(words(error))
            if refused is not None:
                refused()
            self.queue_refresh(50)
            return False
        self.busy_names.add(name)
        self.ctx.run(run, done, failed)

    def machine_menu(self, widget, vm):
        name, state = vm["name"], vm["state"]
        running = state in ("running", "paused")
        items = [
            ("Open screen" if running else "Start", lambda: self.primary(vm) if state != "paused"
             else self.ctx.open_console(name), state not in ("saving", "stopping", "starting"),
             "media-playback-start-symbolic"),
            ("Resume" if state == "paused" else "Pause",
             lambda: self.act(name, (lambda m: m.resume(name)) if state == "paused" else (lambda m: m.pause(name))),
             running, "media-playback-pause-symbolic"),
            ("Suspend", lambda: self.act(name, lambda m: m.suspend(name), "%s is saved to disk" % name),
             running, "system-hibernate-symbolic"),
            ("Shut down", lambda: self.act(name, lambda m: m.shutdown(name)), state == "running",
             "system-shutdown-symbolic"),
            ("Force off…", lambda: self.force_off(name), running or state == "stopping", None),
            None,
            ("Settings", lambda: self.show_settings(name), True, "emblem-system-symbolic"),
            ("Make a copy…", lambda: self.clone(vm), state == "off", "edit-copy-symbolic"),
            ("Delete…", lambda: self.delete(vm), True, "user-trash-symbolic"),
        ]
        menu_at(widget, items)

    def force_off(self, name):
        if kiteui.confirm(self.get_toplevel(), "Force %s off?" % name,
                          "Like pulling the plug: anything not saved inside the machine is lost.",
                          ok="Force off", destructive=True):
            self.act(name, lambda m: m.force_off(name), anyway=True)

    def delete(self, vm):
        name = vm["name"]

        def work():
            m = self.manager or self.ctx.vms()
            files = m.owned_files(name)
            kept = [d["path"] for d in m.spec(name)["disks"] if d.get("path") and not d.get("readonly") and os.path.isfile(d["path"])
                    and d["path"] not in files]
            return files, len(m.snapshots(name).list()), kept, os.path.realpath(m.images_dir)

        def ask(result):
            files, snaps, kept, own = result
            total = sum(virt.file_allocation(p) for p in files)
            text = "The machine and everything in it are deleted: %s%s%s. This cannot be undone." % (
                util.plural(len(files), "disk"), " (%s)" % size(total) if total else "",
                ", %s" % util.plural(snaps, "snapshot") if snaps else "")
            # disks somewhere else (made by another program, or chosen by the person) are named
            away = [p for p in files if not os.path.realpath(p).startswith(own + "/")]
            if away:
                text += " %s deleted too: %s." % ("This file is" if len(away) == 1 else "These files are", ", ".join(away))
            if kept:
                text += " Another machine uses %s, which stays." % ", ".join(os.path.basename(p) for p in kept)
            if vm["state"] in ("running", "paused"):
                text = "It is running and will be switched off first. " + text
            elif vm["state"] == "suspended":
                text = "What it was doing when it was suspended goes too. " + text
            if not kiteui.confirm(self.get_toplevel(), "Delete %s?" % name, text, ok="Delete", destructive=True):
                return
            try:
                os.remove(thumb_path(vm["uuid"]))
            except OSError:
                pass
            if self.detail is not None and self.detail.name == name:
                self.back()
            self.act(name, lambda m: m.delete(name, delete_disks=True), "%s was deleted" % name)

        self.ctx.run(work, ask, lambda e: (self.ctx.toast(words(e)), False)[1])

    def clone(self, vm):
        name = vm["name"]
        if vm["state"] != "off":
            self.ctx.toast("Shut %s down before you copy it." % name)
            return
        new = kiteui.ask_text(self.get_toplevel(), "Make a copy of %s" % name,
                              "A full, separate copy: its own disks, network address and UEFI settings. "
                              "Snapshots are not copied.", value="%s copy" % name, ok="Copy")
        if not new:
            return
        task = TaskView(self, "Copying %s" % name, "Copying the disks", cancellable=True)

        def work():
            m = self.manager or self.ctx.vms()
            return m.clone(name, new, progress=lambda f: task.progress(f), cancel=task.cancel_event)

        def done(new_name):
            seen = task.finish()
            self.ctx.toast("%s is ready" % new_name)
            self.queue_refresh(50)
            if seen:
                self.show_detail(new_name)

        def failed(error):
            task.finish()
            if not task.cancel_event.is_set():
                self.ctx.toast(words(error))
            return False
        self.push(task)
        self.ctx.run(work, done, failed)

    def import_vmware(self):
        dialog = Gtk.FileChooserNative.new("Import a VMware virtual machine", self.get_toplevel(),
                                           Gtk.FileChooserAction.OPEN, "Import", "Cancel")
        filt = Gtk.FileFilter()
        filt.set_name("VMware virtual machines (.vmx)")
        filt.add_pattern("*.vmx")
        filt.add_pattern("*.VMX")
        dialog.add_filter(filt)
        vmware = os.path.expanduser("~/Documents/Virtual Machines")
        if os.path.isdir(vmware):
            dialog.set_current_folder(vmware)
        answer = dialog.run()
        path = dialog.get_filename() if answer == Gtk.ResponseType.ACCEPT else None
        dialog.destroy()
        if not path:
            return
        from . import vmimport

        def check():
            return vmimport.parse_vmx(path)

        def go(vm):
            disk = sum(d["capacity"] for d in vm["disks"])
            text = ("%s, %s of memory, %s, %s of disk. Its disks are copied and converted; the VMware "
                    "files are left as they are." % (vm["os_name"] or "Unknown system", gib(vm["memory_mib"]),
                                                     util.plural(vm["vcpus"], "processor"),
                                                     size(disk)))
            if vm["windows"]:
                text += (" Windows starts with a SATA disk and an Intel network card, which it has "
                         "drivers for; install the virtio drivers later for speed.")
            if not kiteui.confirm(self.get_toplevel(), "Import %s?" % vm["name"], text, ok="Import"):
                return
            task = TaskView(self, "Importing %s" % vm["name"], "Converting the disks", cancellable=True)

            def work():
                m = self.manager or self.ctx.vms()
                return vmimport.import_vmx(m, path, progress=lambda f, t: task.progress(f, t),
                                           cancel=task.cancel_event)

            def done(name):
                seen = task.finish()
                self.ctx.toast("%s was imported" % name)
                self.queue_refresh(50)
                if seen:
                    self.show_detail(name)

            def failed(error):
                task.finish()
                if not task.cancel_event.is_set():
                    kiteui.message(self.get_toplevel(), "The machine could not be imported", words(error),
                                   error=True)
                return False
            self.push(task)
            self.ctx.run(work, done, failed)

        def refused(error):
            kiteui.message(self.get_toplevel(), "This machine cannot be imported", words(error), error=True)
            return False
        self.ctx.run(check, go, refused)

    # ---- views inside the page ----
    def show_tasks(self):
        """What is being copied, imported or downloaded, above the machines: a
        click shows it again."""
        for row in self.task_card.get_children():
            row.destroy()
        for task in self.tasks:
            task.small = Gtk.ProgressBar(valign=Gtk.Align.CENTER, fraction=task.bar.get_fraction())
            task.small.set_size_request(120, -1)
            self.task_card.add_row(kiteui.Row(task.title, None, icon="folder-download-symbolic", control=task.small,
                                              on_activate=lambda t=task: self.show_task(t)))
        self.task_card.set_no_show_all(False)
        self.task_card.show_all()
        self.task_card.set_no_show_all(True)
        self.task_card.set_visible(bool(self.tasks))
        self.ctx.working(self.tasks)

    def show_task(self, task):
        if task in self.tasks and task not in self.view_stack:
            self.push(task)

    def push(self, view):
        current = self.stack.get_visible_child()
        if current is not None and hasattr(current, "hidden"):
            current.hidden()
        if view.get_parent() is None:
            self.stack.add(view)
        view.show_all()
        self.view_stack.append(view)
        self.stack.set_visible_child(view)
        if hasattr(view, "shown"):
            view.shown()

    def back(self):
        view = self.view_stack.pop() if self.view_stack else None
        if view is not None:
            if hasattr(view, "hidden"):
                view.hidden()
            target = self.view_stack[-1] if self.view_stack else None
            if target is not None:
                self.stack.set_visible_child(target)
                if hasattr(target, "shown"):
                    target.shown()
            else:
                self.stack.set_visible_child_name("list")
            if view is self.detail:
                self.detail = None
            if view is not target and view not in self.tasks:       # one that works goes on, in the list
                GLib.timeout_add(200, lambda: (view.destroy(), False)[1])
        else:
            self.stack.set_visible_child_name("list")
        self.queue_refresh(50)

    def home(self):
        while self.view_stack:
            view = self.view_stack.pop()
            if hasattr(view, "hidden"):
                view.hidden()
            if view not in self.tasks:
                GLib.timeout_add(200, lambda v=view: (v.destroy(), False)[1])
        self.detail = None
        self.stack.set_visible_child_name("list")

    def show_detail(self, name):
        vm = next((v for v in self.vms if v["name"] == name), None)
        if vm is None:
            self.wanted = name
            self.queue_refresh(10)
            return
        self.home()
        self.detail = DetailView(self, vm)
        self.push(self.detail)
        self.plan_thumbs()

    def show_new(self):
        from . import ui_vm_new
        self.home()
        self.push(ui_vm_new.NewVmView(self))

    def show_settings(self, name):
        from . import ui_vm_settings
        if self.detail is None or self.detail.name != name:
            self.show_detail(name)
        self.push(ui_vm_settings.SettingsView(self, name))


def pixbuf_from_png(data, max_width):
    loader = GdkPixbuf.PixbufLoader()
    try:
        loader.write(data)
        loader.close()
    except GLib.Error:
        return None
    pixbuf = loader.get_pixbuf()
    if pixbuf is not None and pixbuf.get_width() > max_width:
        h = max(1, int(pixbuf.get_height() * max_width / float(pixbuf.get_width())))
        pixbuf = pixbuf.scale_simple(max_width, h, GdkPixbuf.InterpType.BILINEAR)
    return pixbuf


def save_thumb(pixbuf, path):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        pixbuf.savev(path + ".tmp", "png", [], [])
        os.replace(path + ".tmp", path)
    except (GLib.Error, OSError):
        pass


# ------------------------------------------------------------- view frame --
def view_frame(page, title, back=True, extra=None):
    """A view of the page: a head with Back and a title, and a scrolled
    column; returns (box, head row, body column)."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    head = Gtk.Box(spacing=8)
    if back:
        button = kiteui.round_button("go-previous-symbolic", "Back (Alt+Left)")
        button.connect("clicked", lambda _b: page.back())
        head.pack_start(button, False, False, 0)
    title_label = kiteui.label(title, "kite-title", ellipsize=True)
    head.pack_start(title_label, False, True, 0)
    if extra is not None:
        head.pack_start(extra, False, False, 0)
    top = kiteui.page(head, width=PAGE_WIDTH, scroll=False)
    top.column.set_margin_bottom(8)
    box.pack_start(top, False, False, 0)
    body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
    scroller = kiteui.page(body, width=PAGE_WIDTH)
    scroller.column.set_margin_top(4)
    box.pack_start(scroller, True, True, 0)
    box.title_label = title_label
    box.connect("key-press-event", lambda _w, e: _alt_left(page, e))
    return box, head, body


def _alt_left(page, event):
    if event.keyval == Gdk.KEY_Left and event.state & Gdk.ModifierType.MOD1_MASK:
        page.back()
        return True
    return False


# ------------------------------------------------------------------- detail --
class DetailView(Gtk.Box):
    def __init__(self, page, vm):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.page = page
        self.ctx = page.ctx
        self.name = vm["name"]
        self.vm = vm
        self.snap_gen = 0
        self.state_tag = tag(vm["state_text"])
        frame, _head, body = view_frame(page, vm["title"], extra=self.state_tag)
        self.title_label = frame.title_label
        self.pack_start(frame, True, True, 0)

        self.thumb = Thumb(DETAIL_W, DETAIL_H)
        self.thumb.set_valign(Gtk.Align.START)
        page.load_cached_thumb(vm, self.thumb)
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.info = Gtk.Grid(column_spacing=16, row_spacing=6)
        kiteui.add_class(self.info, "kite-machines-facts")
        side.pack_start(self.info, False, False, 0)
        self.note = kiteui.label("", "kite-muted", wrap=True)
        self.note.set_max_width_chars(36)
        self.note.set_no_show_all(True)
        side.pack_start(self.note, False, False, 0)
        # the screen and its facts side by side where there is room, the
        # facts under the screen where not; the actions in a row below
        top = kiteui.Wrap(spacing=24, line_spacing=16)
        top.add(self.thumb)
        top.add(side)
        body.pack_start(top, False, False, 0)
        self.buttons = kiteui.Wrap(spacing=8, line_spacing=8)
        body.pack_start(self.buttons, False, False, 0)

        snap_head = Gtk.Box(spacing=8)
        snap_head.pack_start(kiteui.section_label("Snapshots"), False, False, 0)
        self.take_button = kiteui.pill_button("Take snapshot", icon="camera-photo-symbolic", compact=True)
        self.take_button.connect("clicked", lambda _b: self.take_snapshot())
        snap_head.pack_end(self.take_button, False, False, 0)
        body.pack_start(snap_head, False, False, 0)
        self.snap_card = kiteui.Card()
        body.pack_start(self.snap_card, False, False, 0)

        body.pack_start(kiteui.section_label("Manage"), False, False, 0)
        manage = kiteui.Card()
        manage.add_row(kiteui.Row("Settings", "Processors, memory, disks, CD/DVD, network, shared folder",
                                  icon="emblem-system-symbolic", on_activate=lambda: page.show_settings(self.name)))
        self.clone_row = manage.add_row(kiteui.Row(
            "Make a copy", "A full copy with its own disks and network address",
            icon="edit-copy-symbolic", on_activate=lambda: page.clone(self.vm)))
        manage.add_row(kiteui.Row("Delete", "The machine, its disks and its snapshots",
                                  icon="user-trash-symbolic", on_activate=lambda: page.delete(self.vm)))
        body.pack_start(manage, False, False, 0)
        self.update(vm)
        self.load_snapshots()

    def shown(self):
        pass

    def hidden(self):
        pass

    def update(self, vm):
        changed_state = vm["state"] != self.vm["state"]
        self.vm = vm
        self.title_label.set_text(vm["title"])
        self.state_tag.set_text(vm["state_text"])
        ctx = self.state_tag.get_style_context()
        for cls in ("accent", "warning"):
            ctx.remove_class(cls)
        if vm["state"] == "running":
            ctx.add_class("accent")
        elif vm["state"] == "crashed":
            ctx.add_class("warning")
        self.thumb.set_state(vm["state"])
        self.fill_buttons(vm)
        self.fill_info(vm)
        self.clone_row.set_sensitive(vm["state"] == "off")
        self.clone_row.set_subtitle("A full copy with its own disks and network address" if vm["state"] == "off"
                                    else "Shut the machine down first")
        if changed_state:
            self.load_snapshots()

    def fill_buttons(self, vm):
        place = kiteui.focus_place(self.buttons)
        for child in self.buttons.get_children():
            self.buttons.remove(child)
            child.destroy()
        name, state = vm["name"], vm["state"]
        page = self.page

        def button(text, icon, callback, suggested=False, sensitive=True):
            b = kiteui.pill_button(text, icon=icon, suggested=suggested)
            b.connect("clicked", lambda _b: callback())
            b.set_sensitive(sensitive)
            self.buttons.add(b)
            return b
        busy = state in ("saving", "stopping", "starting")
        if state == "running":
            button("Open screen", "kite-machines-screen-symbolic", lambda: self.ctx.open_console(name), True)
            button("Pause", "media-playback-pause-symbolic", lambda: page.act(name, lambda m: m.pause(name)))
            button("Suspend", "system-hibernate-symbolic",
                   lambda: page.act(name, lambda m: m.suspend(name), "%s is saved to disk" % name))
            down = kiteui.pill_button("Shut down", icon="system-shutdown-symbolic")
            down.connect("clicked", lambda b: menu_at(b, [
                ("Shut down", lambda: page.act(name, lambda m: m.shutdown(name)), True, "system-shutdown-symbolic"),
                ("Restart", lambda: page.act(name, lambda m: m.reboot(name)), True, "system-reboot-symbolic"),
                None,
                ("Force off", lambda: page.force_off(name), True, None)]))
            self.buttons.add(down)
        elif state == "paused":
            button("Resume", "media-playback-start-symbolic", lambda: page.act(name, lambda m: m.resume(name)), True)
            button("Open screen", "kite-machines-screen-symbolic", lambda: self.ctx.open_console(name))
            button("Suspend", "system-hibernate-symbolic",
                   lambda: page.act(name, lambda m: m.suspend(name), "%s is saved to disk" % name))
            button("Force off", "system-shutdown-symbolic", lambda: page.force_off(name))
        else:
            button("Start", "media-playback-start-symbolic", lambda: page.start(name), True, not busy)
            if state == "suspended":
                button("Discard saved state", "edit-clear-symbolic", lambda: self.discard(), sensitive=not busy)
            if state == "stopping":
                button("Force off", "system-shutdown-symbolic", lambda: page.force_off(name))
        self.buttons.show_all()
        kiteui.focus_at(self.buttons, place)
        notes = {
            "suspended": "Saved to disk: it starts where it left off.",
            "paused": "Paused: it uses memory but no processor time.",
            "stopping": "Shutting down…",
            "saving": "Saving its memory to disk…",
            "crashed": "It stopped unexpectedly.",
        }
        self.note.set_text(notes.get(state, ""))
        self.note.set_visible(state in notes)

    def discard(self):
        name = self.name
        if kiteui.confirm(self.get_toplevel(), "Discard the saved state?",
                          "%s then starts from scratch, as after a power cut: anything not saved inside it "
                          "is lost." % name, ok="Discard", destructive=True):
            self.page.act(name, lambda m: m.discard_saved_state(name))

    def fill_info(self, vm):
        for child in self.info.get_children():
            self.info.remove(child)
            child.destroy()
        used = vm["disk_allocation"]
        cap = vm["disk_capacity"]
        fw = "UEFI" if vm["firmware"] == "uefi" else "BIOS"
        if vm["secure_boot"]:
            fw += ", Secure Boot"
        if vm["tpm"]:
            fw += ", TPM 2.0"
        rows = [("System", vm["os_name"]),
                ("Memory", gib(vm["memory_mib"])),
                ("Processors", str(vm["vcpus"])),
                ("Disk", "%s used of %s" % (size(used), size(cap)) if cap
                 else size(used)),
                ("Firmware", fw)]
        if vm.get("iso"):
            rows.append(("CD/DVD", os.path.basename(vm["iso"])))
        if vm.get("forwards"):
            rows.append(("Ports", ", ".join("%d→%d" % (f["host"], f["guest"]) for f in vm["forwards"])))
        if vm.get("shared_folder"):
            rows.append(("Shared folder", vm["shared_folder"]))
        if not vm.get("kvm"):
            rows.append(("Speed", "Emulated (no KVM): slow"))
        for i, (key, value) in enumerate(rows):
            self.info.attach(kiteui.label(key, "kite-muted"), 0, i, 1, 1)
            v = kiteui.label(value, ellipsize=True)
            v.set_max_width_chars(36)           # a long file name must not push the facts under the screen
            v.set_hexpand(True)
            self.info.attach(v, 1, i, 1, 1)
        self.info.show_all()

    # ---- snapshots ----
    def load_snapshots(self):
        gen = self.snap_gen = self.snap_gen + 1
        name = self.name

        def work():
            store = (self.page.manager or self.ctx.vms()).snapshots(name)
            return store.supported(), store.list()

        def done(result):
            if gen != self.snap_gen:
                return
            (ok, why), snaps = result
            self.fill_snapshots(ok, why, snaps)

        def failed(error):
            if gen == self.snap_gen:
                self.fill_snapshots(False, words(error), [])
            return False
        self.ctx.run(work, done, failed)

    def fill_snapshots(self, ok, why, snaps):
        self.snap_card.clear()
        self.take_button.set_sensitive(ok and self.vm["state"] not in ("saving", "stopping", "starting"))
        if not ok:
            self.snap_card.add_row(kiteui.Row("Snapshots are not available", why, icon="dialog-information-symbolic"))
        elif not snaps:
            self.snap_card.add_row(kiteui.Row(
                "No snapshots yet", "A snapshot keeps the machine as it is now, running or not, so you can "
                "come back to it later." + ((" " + why) if why else ""), icon="camera-photo-symbolic"))
        for snap in reversed(snaps):
            when = util.ago(snap.get("created"))
            sub = when + (" · with what was running" if snap.get("has_state") else " · machine was off")
            if snap.get("description"):
                sub += " · " + snap["description"]
            controls = Gtk.Box(spacing=8)
            revert = kiteui.pill_button("Revert", compact=True)
            revert.connect("clicked", lambda _b, s=snap: self.revert(s))
            controls.pack_start(revert, False, False, 0)
            remove = kiteui.round_button("user-trash-symbolic", "Delete snapshot")
            remove.connect("clicked", lambda _b, s=snap: self.delete_snapshot(s))
            controls.pack_start(remove, False, False, 0)
            self.snap_card.add_row(kiteui.Row(snap["name"], sub, icon="camera-photo-symbolic", control=controls))
        self.snap_card.show_all()

    def take_snapshot(self):
        name = self.name
        state = self.vm["state"]
        default = time.strftime("Snapshot %-d %b %H:%M")
        text = ("Its memory is saved too, so reverting brings back exactly what was running. It stops for a "
                "moment while that is written." if state in ("running", "paused") else
                "The machine's disks and settings as they are now.")
        label = kiteui.ask_text(self.get_toplevel(), "Take a snapshot of %s" % name, text, value=default,
                                ok="Take snapshot")
        if label is None:
            return
        self.take_button.set_sensitive(False)
        self.page.act(name, lambda m: m.snapshots(name).take(label.strip() or default),
                      "Snapshot taken", after=lambda _r: self.load_snapshots())

    def revert(self, snap):
        state = self.vm["state"]
        lost = ("What it is doing now, and every change since, is lost." if state in ("running", "paused")
                else "What it was doing when it was suspended, and every change since, is lost." if state == "suspended"
                else "Every change since is lost.")
        after = "It carries on from that moment." if snap.get("has_state") else "It is then off."
        if not kiteui.confirm(self.get_toplevel(), "Revert to “%s”?" % snap["name"],
                              "%s goes back to how it was %s, its settings too. %s %s" % (self.name, util.ago(snap.get("created")), lost, after),
                              ok="Revert", destructive=True):
            return
        name = self.name
        self.page.act(name, lambda m: m.snapshots(name).revert(snap["id"]),
                      "Back to “%s”" % snap["name"], after=lambda _r: self.load_snapshots())

    def delete_snapshot(self, snap):
        if not kiteui.confirm(self.get_toplevel(), "Delete “%s”?" % snap["name"],
                              "The machine stays as it is; you can no longer go back to this moment.",
                              ok="Delete", destructive=True):
            return
        name = self.name
        self.page.act(name, lambda m: m.snapshots(name).delete(snap["id"]), "Snapshot deleted",
                      after=lambda _r: self.load_snapshots())


# --------------------------------------------------------------------- task --
class TaskView(Gtk.Box):
    """A long job in the page (copy, import, download): its progress, a
    Cancel button; the page goes back when it ends. Nobody has to stay: Back,
    Escape and "Virtual machines" lead to the machines, and the job goes on in
    the list there and in the side bar."""
    escapes = True                          # (kite-machines on_key)

    def __init__(self, page, title, text, cancellable=False):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        import threading
        self.page, self.title, self.small = page, title, None
        self.cancel_event = threading.Event()
        self.done = False
        self.last = 0.0
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        back = kiteui.round_button("go-previous-symbolic", "Back to the virtual machines (Alt+Left)")
        back.connect("clicked", lambda _b: page.back())
        head = Gtk.Box()
        head.pack_start(back, False, False, 0)
        top = kiteui.page(head, width=PAGE_WIDTH, scroll=False)
        self.pack_start(top, False, False, 0)
        box.pack_start(kiteui.label(title, "kite-machines-task-title", wrap=True), False, False, 0)
        self.bar = Gtk.ProgressBar()
        box.pack_start(self.bar, False, False, 0)
        self.text = kiteui.label(text, "kite-muted", wrap=True)
        box.pack_start(self.text, False, False, 0)
        box.pack_start(kiteui.label("You can go back and use the other machines meanwhile.", "kite-muted", "kite-small", wrap=True), False, False, 0)
        if cancellable:
            cancel = kiteui.pill_button("Cancel")
            cancel.set_halign(Gtk.Align.END)
            cancel.connect("clicked", lambda _b: self.cancel())
            box.pack_start(cancel, False, False, 0)
        holder = kiteui.page(box, width=420, scroll=False)
        holder.set_valign(Gtk.Align.CENTER)
        self.pack_start(holder, True, True, 0)
        page.tasks.append(self)
        page.show_tasks()

    def progress(self, fraction, text=None):
        """From any thread."""
        if fraction - self.last < 0.01 and fraction < 1.0 and not text:
            return
        self.last = fraction

        def show():
            if not self.done:
                for bar in (self.bar, self.small):
                    if bar is not None:
                        bar.set_fraction(max(0.0, min(1.0, fraction)))
                self.page.ctx.working(self.page.tasks)
                if text:
                    self.text.set_text(text)
            return False
        GLib.idle_add(show)

    def cancel(self):
        self.cancel_event.set()
        self.text.set_text("Stopping…")

    def finish(self):
        """It is over. True when it was on show (what it made may be shown then;
        somebody who went elsewhere stays there)."""
        self.done = True
        if self in self.page.tasks:
            self.page.tasks.remove(self)
            self.page.show_tasks()
        if self.page.view_stack and self.page.view_stack[-1] is self:
            self.page.back()
            return True
        if self in self.page.view_stack:
            self.page.view_stack.remove(self)
        self.destroy()
        return False
