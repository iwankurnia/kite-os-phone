"""Machines > Overview, the dashboard: how much runs and what it takes now, what needs a look, what is
running (the most hungry first), what takes the disk, what happened lately, and the quickest ways to begin.

Battery: read when the page comes on screen, and the list of containers again when the engine says that
one changed; the numbers are the engine's stream every 2 s (5 s in Battery saver) while the page is seen
and something runs. Nothing of it goes on when the page or the window is hidden.
"""
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402

from . import containers, details, live, util  # noqa: E402
from .ui_containers import PAGE_WIDTH, QUIET_ACTIONS, confirm_stop, load_css, ports_cell, state_dot, words as in_words  # noqa: E402
from .ui_examples import examples  # noqa: E402
from .ui_table import Column, Item, Line, Table, name_cell, set_sub, text_cell  # noqa: E402

RUNNING_SHOWN = 8
COLUMNS = (Column("ports", "Ports", 110, keep=3), Column("cpu", "Processor", 82, keep=6, right=True), Column("mem", "Memory", 82, keep=5, right=True))
LOOKS = {"start": "media-playback-start-symbolic", "stop": "media-playback-stop-symbolic", "delete": "user-trash-symbolic",
         "pause": "media-playback-pause-symbolic", "new": "list-add-symbolic", "pull": "kite-machines-pull-symbolic",
         "push": "document-send-symbolic", "bad": "dialog-warning-symbolic"}


def _get(item, key, default=None):
    if isinstance(item, dict):
        return item.get(key, default)
    return getattr(item, key, default)


def df_sizes(df):
    """[(label, bytes, reclaimable bytes)] from client.df()."""
    out = []
    for key, title in (("images", "Images"), ("containers", "Containers"), ("volumes", "Volumes"), ("build_cache", "Build cache")):
        part = (df or {}).get(key)
        if isinstance(part, dict) and (part.get("size") or key != "build_cache"):
            out.append((title, max(0, part.get("size", 0)), part.get("reclaimable") or 0))
    return out


class SpaceBar(Gtk.DrawingArea):
    """What takes the disk, side by side: PARTS are byte counts, SHADES how strong each one's accent is."""
    SHADES = (1.0, 0.72, 0.5, 0.34, 0.2)

    def __init__(self, parts):
        super().__init__()
        self.parts = parts
        self.set_size_request(-1, 12)
        self.connect("draw", self.on_draw)

    def on_draw(self, widget, cr):
        width, height, total = widget.get_allocated_width(), widget.get_allocated_height(), float(sum(self.parts)) or 1.0
        ok, colour = widget.get_style_context().lookup_color("theme_selected_bg_color")
        if not ok:
            return False
        radius = height / 2.0
        cr.new_sub_path()
        cr.arc(radius, radius, radius, 1.5708, 4.7124)
        cr.arc(width - radius, radius, radius, -1.5708, 1.5708)
        cr.close_path()
        cr.clip()
        x = 0.0
        for size, shade in zip(self.parts, self.SHADES):
            wide = size / total * width
            if wide > 0:
                cr.set_source_rgba(colour.red, colour.green, colour.blue, shade)
                cr.rectangle(x, 0, wide if wide >= width else max(1.0, wide - 2), height)
                cr.fill()
            x += wide
        return False


class Swatch(SpaceBar):
    """The colour of one part, beside its name."""

    def __init__(self, n):
        super().__init__([1])
        self.SHADES = (SpaceBar.SHADES[n % len(SpaceBar.SHADES)],)
        self.set_size_request(14, 12)
        self.set_valign(Gtk.Align.CENTER)


class OverviewPage(Gtk.Box):
    def __init__(self, ctx):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        load_css()
        self.ctx = ctx
        self.reading = self.on_screen = False
        self.want_clean = False
        self.client = self.events = None
        self.pending = 0
        self.data, self.numbers = {}, {}
        self.live = live.LiveStats(self.on_numbers)
        self.totals = live.Totals()
        self.count = live.Tile("Containers", spark=False)
        self.machines = live.Tile("Virtual machines", spark=False)
        self.space = live.Tile("Space used", spark=False)
        tiles = live.Tiles(self.count, self.machines, self.totals.cpu, self.totals.mem, self.space, most=5, width=140)
        self.off = Gtk.Box()                    # why the engine cannot be used
        self.look = Gtk.Box()
        self.table = Table(COLUMNS, checks=False, buttons=(2, 0), sort="use")
        self.all_button = kiteui.pill_button("Show every container", flat=True)
        self.all_button.set_halign(Gtk.Align.START)
        self.all_button.connect("clicked", lambda _b: ctx.show_page("containers"))
        self.running = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for w in (kiteui.section_label("Running now"), self.table, self.all_button):
            self.running.pack_start(w, False, False, 0)
        self.disk, self.lately = Gtk.Box(), Gtk.Box()
        two = Gtk.FlowBox(homogeneous=True, min_children_per_line=1, max_children_per_line=2,
                          selection_mode=Gtk.SelectionMode.NONE, column_spacing=16, row_spacing=16)
        kiteui.add_class(two, "kite-machines-tiles-row")
        for box in (self.disk, self.lately):
            box.set_size_request(300, -1)
            box.set_valign(Gtk.Align.START)
            two.add(box)
            box.get_parent().set_can_focus(False)
        begin = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        begin.pack_start(kiteui.section_label("Run something ready-made"), False, False, 0)
        begin.pack_start(examples(lambda e: ctx.show_page("containers", action="run", example=e["id"])), False, False, 0)
        self.body = kiteui.page(kiteui.page_title("Overview", "Containers and virtual machines on this computer"), self.quick_actions(),
                                self.off, tiles, self.look, self.running, two, begin, width=PAGE_WIDTH)
        self.pack_start(self.body, True, True, 0)
        self.running.set_no_show_all(True)
        self.table.show_all()
        for child in self.running.get_children():
            child.show()

    # ---- the page contract ----
    def shown(self):
        self.on_screen = True
        self.refresh()

    def hidden(self):
        self.on_screen = False
        self.live.stop()
        events, self.events = self.events, None
        if events is not None:
            events.close()
        if self.pending:
            GLib.source_remove(self.pending)
            self.pending = 0

    def open(self, action=None, **_kw):
        if action == "clean":
            self.want_clean = True
            if not self.reading:
                self.refresh()

    # ---- reading ----
    def refresh(self):
        if self.reading:
            return
        self.reading = True
        ctx = self.ctx

        def work():
            data = {}
            try:
                client = data["client"] = ctx.containers()
                data["rows"] = [containers.container_row(c) for c in client.containers()]
                data["info"] = client.info()
                for key, ask in (("df", client.df), ("events", client.recent_events)):
                    try:
                        data[key] = ask()
                    except Exception:                       # noqa: BLE001 (extra: the rest still shows)
                        data[key] = None
            except Exception as e:                          # noqa: BLE001 (said on the page)
                data["error"] = e
            try:
                vms = ctx.vms()
                data["vms"] = list(vms.list())
                try:
                    data["vm_disk"] = vms.disk_usage()
                except Exception:                           # noqa: BLE001
                    data["vm_disk"] = 0
            except Exception as e:                          # noqa: BLE001
                data["vm_error"] = in_words(e)
            return data

        def failed(e):
            self.reading = False
            self.ctx.toast(str(e))
        ctx.run(work, self.fill, failed)

    def listen(self):
        if self.events is None and self.client is not None and self.on_screen:
            self.events = self.client.events(lambda e: GLib.idle_add(self.on_event, e),
                                             lambda _e: GLib.idle_add(self.ended), filters={"type": ["container"]})

    def ended(self):
        if self.events is not None and self.on_screen:      # the engine went away: said when it is asked again
            self.events = None
            self.ctx.reset_containers()
            self.queue(2000, self.refresh)
        return False

    def queue(self, delay, what):
        if self.pending:
            GLib.source_remove(self.pending)

        def now():
            self.pending = 0
            what()
            return False
        self.pending = GLib.timeout_add(delay, now)

    def on_event(self, event):
        action = (event.get("Action") or event.get("status") or "").split(":")[0]
        if self.on_screen and action not in QUIET_ACTIONS:
            self.data["events"] = (self.data.get("events") or []) + [event]
            self.queue(400, self.reread)
        return False

    def reread(self):
        """Only the containers: how much disk they take is not asked at every start and stop."""
        client = self.client

        def done(rows):
            if self.on_screen and client is self.client:
                self.data["rows"] = rows
                self.show_containers()
        self.ctx.run(lambda: [containers.container_row(c) for c in client.containers()], done, lambda _e: self.refresh())

    # ---- the page ----
    def fill(self, data):
        self.reading = False
        self.data, self.client = data, data.get("client")
        if data.get("info"):
            self.totals.set_host(data["info"])
        self.show_off(data.get("error"))
        self.show_machines()
        self.show_containers()
        self.show_space()
        if self.on_screen and self.client is not None and not data.get("error"):
            self.listen()
        if self.want_clean:
            self.want_clean = False
            GLib.idle_add(lambda: (self.clean_up(), False)[1])

    @staticmethod
    def put(box, widget):
        place = kiteui.focus_place(box)
        for child in box.get_children():
            child.destroy()
        if widget is not None:
            box.pack_start(widget, True, True, 0)
        box.show_all()
        box.set_visible(widget is not None)
        kiteui.focus_at(box, place)

    def show_off(self, error):
        self.ctx.tell(on=error is None)
        if error is None:
            self.put(self.off, None)
            return
        button = kiteui.pill_button("Open Containers")      # its page says what helps, and does it
        button.connect("clicked", lambda _b: self.ctx.show_page("containers"))
        self.put(self.off, kiteui.banner(in_words(error), "warning", button))

    def show_machines(self):
        if self.data.get("vm_error"):
            self.machines.set("–", self.data["vm_error"])
            return
        vms = self.data.get("vms") or []
        on = [v for v in vms if str(_get(v, "state", "")) in ("running", "paused")]
        self.machines.set("%d running" % len(on) if on else "None running", "%d in all" % len(vms) if vms else "None made yet")

    def show_containers(self):
        rows = self.data.get("rows") or []
        on = [r for r in rows if r["running"]]
        paused = sum(1 for r in rows if r["paused"])
        stopped = len(rows) - len(on) - paused
        rest = ", ".join(x for x in ("%d paused" % paused if paused else "", "%d stopped" % stopped if stopped else "") if x)
        self.count.set("%d running" % len(on) if on else "None running" if not self.data.get("error") else "–",
                       rest or "%d in all" % len(rows) if rows else "None made yet"
                       if not self.data.get("error") else "The engine does not run")
        if not self.data.get("error"):
            self.ctx.tell(running=len(on), total=len(rows))
        if on and self.on_screen and self.client is not None:
            self.live.start(self.client)
        else:
            self.live.stop()
            self.numbers = {}
            self.totals.nothing()
        self.show_look(rows)
        self.show_running()
        self.show_lately()

    def show_look(self, rows):
        found = details.attention(rows, self.data.get("events"))
        sig = [(r["id"], w) for r, w in found]
        if sig == getattr(self, "look_sig", None):
            return
        self.look_sig = sig
        if not found:
            self.put(self.look, None)
            return
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.pack_start(kiteui.section_label("Needs a look"), False, False, 0)
        card = kiteui.Card()
        for row, said in found[:5]:
            see = kiteui.pill_button("See its log")
            see.connect("clicked", lambda _b, i=row["id"]: self.ctx.show_page("containers", container=i, tab="logs"))
            card.add_row(kiteui.Row(row["name"], "%s · %s" % (said, row["image"]), icon="dialog-warning-symbolic", control=see))
        if len(found) > 5:
            card.add_row(kiteui.Row("%d more" % (len(found) - 5), None, on_activate=lambda: self.ctx.show_page("containers")))
        box.pack_start(card, False, False, 0)
        self.put(self.look, box)

    def show_running(self):
        rows = [r for r in self.data.get("rows") or [] if r["running"]]
        if self.numbers:
            rows.sort(key=lambda r: -(self.numbers.get(r["id"]) or {"cpu": -1})["cpu"])
        items = []
        for row in rows[:RUNNING_SHOWN]:
            n = self.numbers.get(row["id"]) or {}
            items.append(Item(row["id"], (row["name"], row["status"], tuple(p["text"] for p in row["ports"])),
                              lambda _i, r=row: self.container_line(r), sort={"name": row["name"].lower(), "use": 1, "cpu": n.get("cpu", -1),
                                                                             "mem": n.get("mem", -1), "ports": 0}))
        for vm in self.data.get("vms") or []:
            state = str(_get(vm, "state", ""))
            if state in ("running", "paused"):
                name = _get(vm, "name", "")
                items.append(Item("vm:" + name, state, lambda _i, n=name, s=state: self.machine_line(n, s), sort={"name": name.lower(), "use": 0}))
        self.table.set_rows(items)
        self.running.set_visible(bool(items))
        self.all_button.set_visible(len(rows) > RUNNING_SHOWN)
        if len(rows) > RUNNING_SHOWN:
            self.all_button.set_label("Show all %d that run" % len(rows))

    def container_line(self, row):
        name = name_cell(row["name"], "%s · %s" % (row["image"], row["status"]))
        n = self.numbers.get(row["id"])
        cells = {"ports": ports_cell(self.ctx, row), "cpu": text_cell(live.percent(n["cpu"]) if n else "", right=True),
                 "mem": text_cell(util.memory(n["mem"]) if n else "", right=True)}
        stop = kiteui.round_button("media-playback-stop-symbolic", "Stop")
        stop.connect("clicked", lambda b: self.stop(b, row))
        see = kiteui.round_button("go-next-symbolic", "Details")
        see.connect("clicked", lambda _b: self.ctx.show_page("containers", container=row["id"]))
        line = Line(self.table, name, cells, lead=kiteui.icon_image("kite-machines-container-symbolic", 16), buttons=((stop, True), (see, True)))
        line.on_activate = lambda: self.ctx.show_page("containers", container=row["id"])
        return line

    def machine_line(self, name, state):
        cell = name_cell(name, "Virtual machine · %s" % ("paused" if state == "paused" else "running"))
        screen = kiteui.round_button("kite-machines-screen-symbolic", "Open its screen")
        screen.connect("clicked", lambda _b: self.ctx.open_console(name))
        see = kiteui.round_button("go-next-symbolic", "Details")
        see.connect("clicked", lambda _b: self.ctx.show_page("vms", vm=name))
        line = Line(self.table, cell, {}, lead=kiteui.icon_image("kite-machines-vm-symbolic", 16), buttons=((screen, True), (see, True)))
        line.on_activate = lambda: self.ctx.show_page("vms", vm=name)
        return line

    def stop(self, button, row):
        client = self.client
        if not confirm_stop(self.ctx, [row], client):
            return
        button.set_sensitive(False)
        self.ctx.run(lambda: client.stop(row["id"]), lambda _r: self.ctx.toast("Stopped %s" % row["name"]),
                     lambda e: (button.set_sensitive(True), self.ctx.toast(in_words(e))))

    def on_numbers(self, numbers):
        self.ctx.sampled()
        first = not self.numbers
        self.numbers = numbers
        self.totals.take(numbers)
        now = details.totals(numbers)
        self.ctx.tell(cpu=now["cpu"], mem=now["mem"])
        if first or len(numbers) > RUNNING_SHOWN:
            self.show_running()                 # the hungriest are chosen
        for ident, n in numbers.items():
            self.table.cell(ident, "cpu", live.percent(n["cpu"]))
            self.table.cell(ident, "mem", util.memory(n["mem"]))
        if self.table.sort_key in ("cpu", "mem"):
            for item in self.table.items:
                item.sort.update(cpu=(numbers.get(item.id) or {}).get("cpu", -1), mem=(numbers.get(item.id) or {}).get("mem", -1))
            self.table.arrange()

    def show_space(self):
        parts = df_sizes(self.data.get("df"))
        if self.data.get("vm_disk"):
            parts.append(("Virtual machine disks", self.data["vm_disk"], 0))
        total, free = sum(p[1] for p in parts), sum(p[2] for p in parts)
        self.space.set(util.size(total) or "0 B", "%s can be freed" % util.size(free) if free else "Nothing to free")
        if not parts:
            self.put(self.disk, None)
            return
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.pack_start(kiteui.section_label("Space used"), False, False, 0)
        card = kiteui.Card()
        head = Gtk.ListBoxRow(activatable=False, selectable=False, can_focus=False)
        bar = SpaceBar([p[1] for p in parts])
        for side in ("start", "end"):
            getattr(bar, "set_margin_" + side)(14)
        bar.set_margin_top(14)
        bar.set_margin_bottom(12)
        head.add(bar)
        if total:
            card.add_row(head)
        pages = {"Images": "images", "Containers": "containers", "Volumes": "volumes", "Virtual machine disks": "vms"}
        for n, (title, size, unused) in enumerate(parts):
            said = (util.size(size) or "0 B") + (" · %s not in use" % util.size(unused) if unused else "")
            page = pages.get(title)
            card.add_row(kiteui.Row(title, said, icon=Swatch(n), on_activate=(lambda p=page: self.ctx.show_page(p)) if page else None))
        if self.client is not None:
            clean = kiteui.pill_button("Free up space…")
            clean.connect("clicked", lambda _b: self.clean_up())
            card.add_row(kiteui.Row("Remove what containers no longer use", ("Up to %s" % util.size(free)) if free else
                                    "Stopped containers, unused images, volumes and build cache", control=clean))
        box.pack_start(card, False, False, 0)
        self.put(self.disk, box)

    def show_lately(self):
        said = details.joined(details.activity(self.data.get("events"), None))[:7]
        sig = [(a["words"], a["when"], a["times"]) for a in said]
        if sig == getattr(self, "lately_sig", None):
            return
        self.lately_sig = sig
        if not said:
            self.put(self.lately, None)
            return
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.pack_start(kiteui.section_label("Lately"), False, False, 0)
        card = kiteui.Card()
        known = {r["id"] for r in self.data.get("rows") or []}
        for a in said:
            when = containers.when_words(a["when"]) + (" · %d times in the last day" % a["times"] if a["times"] > 1 else "")
            go = None
            if a["kind"] == "container" and a["id"] in known:
                go = lambda i=a["id"]: self.ctx.show_page("containers", container=i)      # noqa: E731
            card.add_row(kiteui.Row(a["words"], when, icon=LOOKS.get(a["look"]), icon_size=16, on_activate=go))
        box.pack_start(card, False, False, 0)
        self.put(self.lately, box)

    def quick_actions(self):
        box = kiteui.Wrap(spacing=8)
        kiteui.add_class(box, "kite-machines-quick")
        for label, icon, page, kw in (
                ("Run a container", "media-playback-start-symbolic", "containers", {"action": "run"}),
                ("Open a compose file", "document-open-symbolic", "containers", {"action": "compose"}),
                ("Build an image", "kite-machines-build-symbolic", "builds", {"action": "new"}),
                ("New virtual machine", "list-add-symbolic", "vms", {"action": "new"}),
                ("Import from VMware", "kite-machines-pull-symbolic", "vms", {"action": "import"})):
            button = kiteui.pill_button(label, icon=icon)
            button.connect("clicked", lambda _b, p=page, k=kw: self.ctx.show_page(p, **k))
            box.pack_start(button, False, False, 0)
        return box

    # ---- clean up (Docker Desktop's "Clean up") ----
    def clean_up(self):
        from . import ui_clean
        if self.client is None:
            self.ctx.toast("The container engine is not running.")
        else:
            ui_clean.clean_dialog(self.ctx, self.client, lambda: self.on_screen and self.refresh())
