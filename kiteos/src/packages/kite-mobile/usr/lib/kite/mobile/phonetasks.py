"""Task Manager on a phone: processes, performance, start-up apps, each a tab.

All that is read (processes, processor, drives, start-up entries) is kite-tasks' own
code, handed to main() as DATA; whether an app is paused comes from org.kiteos.Life1.

It measures only while somebody looks: every 3 s on Processes (read in a thread:
a slow core needs a tenth of a second for it), every second on Performance, and
nothing while another app is in front or on Start-up apps.

A tap on a process shows what it is and ends it: on a phone nothing is "selected"
first, and nothing that ends an app lies beside what is tapped all the time."""
import glob
import os
import signal
import subprocess
import sys
import time
from collections import deque

import gi

gi.require_version("Gtk", "3.0")
import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402
from gi.repository import Gio, GLib, Gtk  # noqa: E402

from phoneparts import note  # noqa: E402

PROCESSES_S, PERFORMANCE_S = 3, 1
HISTORY = 60
TOUCHED_S = 3.0                 # rows keep their places so long after a finger was on the list


# ------------------------------------------------------- without a screen --
class Sampler:
    """What runs, with the processor's share since the last look."""

    def __init__(self, data):
        self.data = data
        self.index = data.AppIndex()
        self.ticks, self.cpu = {}, data.cpu_ticks()

    def look(self, windows, hung=()):
        """[{key, name, icon, kind, pids, endable, restart, cpu, mem, hung, unit}]"""
        data, procs = self.data, self.data.list_procs()
        busy, total = data.cpu_ticks()
        passed = max(total - self.cpu[1], 1)
        self.cpu, before, self.ticks, share = (busy, total), self.ticks, {}, {}
        for pid, p in procs.items():
            self.ticks[pid] = (p.ticks, p.start)
            old = before.get(pid)
            share[pid] = 100.0 * (p.ticks - old[0]) / passed if old and old[1] == p.start else 0.0
        out = data.group_processes(procs, os.getuid(), self.index, None if windows is None else set(windows),
                                   os.geteuid() == 0, windows)
        for group in out:
            group["cpu"] = sum(share.get(p, 0.0) for p in group["pids"])
            group["mem"] = sum(procs[p].mem for p in group["pids"])
            group["hung"] = any(p in hung for p in group["pids"])
            group["starts"] = {p: procs[p].start for p in group["pids"]}
            group["unit"] = unit_of(group["pids"][0]) if group["kind"] != "system" else ""
        return out


def unit_of(pid, proc="/proc"):
    """The systemd scope or service of a process: "app-kite-kite\\x2dfiles-812.scope"."""
    try:
        with open("%s/%d/cgroup" % (os.environ.get("KITE_PROC", proc), pid), encoding="utf-8") as f:
            return f.read().strip().rsplit("/", 1)[-1]
    except OSError:
        return ""


def words_for(group, lives):
    """The line under a process's name. LIVES: {unit: org.kiteos.Life1's app}. "Part of KiteOS" is only what
    Task Manager protects or starts again: a program without a picture may be anybody's."""
    app = lives.get(group.get("unit"))
    if group["hung"]:
        return "Does not answer"
    if app:
        state, why = app.get("state"), ", ".join(app.get("reasons") or ())
        words = {"paused": "Paused", "open": "Open", "leaving": "Open", "checking": "Checking for messages",
                 "running": "In the background" + (": " + why[:1].lower() + why[1:] if why else "")}.get(state)
        if words:
            return words + (", wakes now and then" if state == "paused" and app.get("policy") == "checkin" else "")
    if group["restart"] or group["kind"] == "background" and not group["endable"]:
        return "Part of KiteOS"
    return {"app": "Open", "background": "In the background", "system": "System"}[group["kind"]]


def order(group, by):
    """What a list sorted by BY is sorted by."""
    return {"name": (group["name"].lower(),), "cpu": (-round(group["cpu"], 1), -group["mem"]),
            "memory": (-group["mem"],)}[by] + (group["key"],)


def gpu_speed(root=None):
    """(MHz now, most MHz) of a graphics chip that says its speed, or None."""
    for folder in glob.glob((root or os.environ.get("KITE_SYS", "/sys")) + "/class/devfreq/*"):
        if "gpu" in folder.lower() or "mali" in folder.lower():
            try:
                with open(folder + "/cur_freq", encoding="ascii") as now, open(folder + "/max_freq", encoding="ascii") as most:
                    return int(now.read()) / 1e6, int(most.read()) / 1e6
            except (OSError, ValueError):
                continue
    return None


# ---------------------------------------------------------------- graphs --
class Graph(Gtk.DrawingArea):
    """The last minute as a line over a light fill. SMALL: without a frame, in a tile."""

    def __init__(self, small=False):
        super().__init__()
        self.values, self.scale, self.small = deque(maxlen=HISTORY), 100.0, small
        self.set_size_request(-1, 32 if small else 168)
        self.connect("draw", self._draw)

    def push(self, value, scale=100.0):
        self.values.append(value)
        self.scale = scale or 1.0
        self.queue_draw()

    def _draw(self, _w, cr):
        context = self.get_style_context()
        found, accent = context.lookup_color("kite_accent")
        ink = context.get_color(context.get_state())
        accent = accent if found else ink
        width, height = self.get_allocated_width(), self.get_allocated_height()
        if not self.small:
            cr.set_source_rgba(ink.red, ink.green, ink.blue, 0.10)
            for i in range(5):                          # quarters, and the same sixths of the minute to both sides
                cr.rectangle(0, min(height - 1, round(height * i / 4.0)), width, 1)
            for i in range(7):
                cr.rectangle(min(width - 1, round(width * i / 6.0)), 0, 1, height)
            cr.fill()
        if not self.values:
            return False
        step, count = width / (HISTORY - 1.0), len(self.values)
        points = [(width - (count - 1 - i) * step, 1 + (height - 2) * (1 - min(1.0, max(0.0, v / self.scale))))
                  for i, v in enumerate(self.values)]
        if self.small and points[0][0] > 0:             # the time before it was watched: level with the first value, fainter
            x, y = points[0]
            cr.rectangle(0, y, x, height - y)
            cr.set_source_rgba(accent.red, accent.green, accent.blue, 0.08)
            cr.fill()
            cr.move_to(0, y)
            cr.line_to(x, y)
            cr.set_line_width(1.5)
            cr.set_source_rgba(accent.red, accent.green, accent.blue, 0.40)
            cr.stroke()
        if count < 2:
            return False
        cr.move_to(points[0][0], height)
        for x, y in points:
            cr.line_to(x, y)
        cr.line_to(points[-1][0], height)
        cr.close_path()
        cr.set_source_rgba(accent.red, accent.green, accent.blue, 0.16)
        cr.fill()
        cr.move_to(*points[0])
        for x, y in points[1:]:
            cr.line_to(x, y)
        cr.set_line_width(1.5 if self.small else 2)
        cr.set_line_join(1)
        cr.set_source_rgba(accent.red, accent.green, accent.blue, 1)
        cr.stroke()
        return False


# ------------------------------------------------------------- the window --
class TaskManager(km.PhoneWindow):
    def __init__(self, data, **how):
        super().__init__(title="Task Manager", **how)
        self.data, self.admin = data, os.geteuid() == 0
        self.set_icon_name("kite-tasks")
        self.sampler, self.life = None, None
        self.lives, self.groups, self.lines = {}, {}, {}
        self.by, self.words, self.system = "memory", "", False
        self.looking, self.timer, self.touched = False, 0, 0.0
        self.tab = "processes"
        self.set_tabs([("processes", "Processes"), ("performance", "Performance"), ("startup", "Start-up")],
                      {"processes": self.make_processes, "performance": self.make_performance, "startup": self.make_startup},
                      on_change=self.on_tab)
        self.connect("notify::is-active", lambda *_: self.follow())
        self.connect("map", lambda *_: self.follow())
        self.connect("destroy", lambda *_: self.rest())
        self.gone = False

    # -- measuring, only while somebody looks
    def looked_at(self):
        """One of our windows is in front (a sheet is one of its own, with the compositor's help)."""
        return any(w.is_active() for w in Gtk.Window.list_toplevels() if isinstance(w, Gtk.Window))

    def follow(self):
        ours = self.looked_at()
        want = {"processes": PROCESSES_S, "performance": PERFORMANCE_S}.get(self.tab, 0) if ours and self.get_mapped() else 0
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        if want:
            self.measure()
            self.timer = GLib.timeout_add_seconds(want, self.measure)

    def rest(self):
        self.gone = True
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        if self.life is not None:
            self.life.close_client()
            self.life = None

    def on_tab(self, tab):
        self.tab = tab
        self.follow()

    def measure(self):
        if self.gone:
            return False
        if not self.looked_at():                        # a sheet was open as another app came in front
            self.timer = 0
            return False
        if self.tab == "performance":
            self.tick()
        elif self.tab == "processes" and not self.looking:
            self.looking = True

            def work():
                if self.sampler is None:
                    self.sampler = Sampler(self.data)
                    self.sampler.look(None)
                    time.sleep(0.35)                    # the first look has nothing to compare with
                windows = self.data.window_list()
                return self.sampler.look(windows, self.data.hung_pids() if windows else ())
            kiteui.run_async(work, self.show_groups, self.no_groups)
        return True

    # -- processes
    def make_processes(self):
        self.search = km.SearchField("Search processes", self.on_search)
        page = self.processes = km.Page("Task Manager", top=self.search,
                                        actions=[km.IconButton("view-more-symbolic", "More", self.on_more)])
        self.sort = km.Chips([("memory", "Memory"), ("cpu", "Processor"), ("name", "Name")], self.on_sort, self.by,
                             name="Sort by")
        self.list = km.Card()
        self.list.set_sort_func(lambda a, b: (a.kite_order > b.kite_order) - (a.kite_order < b.kite_order))
        self.more = km.Card()
        self.more_row = self.more.add_row(km.Row("", icon="view-more-symbolic", on_activate=self.on_system, chevron=False))
        page.add(self.sort, self.list, self.more)
        page.scroller.get_vadjustment().connect("value-changed", lambda *_: setattr(self, "touched", time.monotonic()))
        page.set_state("loading")
        try:
            from phonesettings import life
            self.life = life.client(lambda what, _v: what in ("apps", "there") and self.ask_lives())
            self.ask_lives()
        except ImportError:                             # Settings is not installed
            self.life = None
        return page

    def ask_lives(self):
        if self.life is not None:
            self.life.get("ListApps", self.on_lives)

    def on_lives(self, apps):
        self.lives = {u: a for a in apps or () if a.get("unit") for u in a.get("units") or [a["unit"]]}

    def no_groups(self, error):
        self.looking = False
        if self.gone:
            return
        self.processes.set_state("failed", "The processes could not be read", str(error)[:160],
                                 button=("Try again", self.measure))

    def show_groups(self, groups):
        self.looking = False
        if self.gone:
            return
        if self.processes.state is not None:
            self.processes.set_state("ready")
        self.groups = {g["key"]: g for g in groups}
        seen = set()
        for group in groups:
            hidden = group["kind"] == "system" and not self.system or \
                self.words and self.words not in group["name"].lower()
            if hidden:
                continue
            seen.add(group["key"])
            row = self.lines.get(group["key"])
            if row is None:
                row = self.lines[group["key"]] = self.make_row(group)
                row.kite_order = order(group, self.by)
                self.list.add_row(row)
                row.show_all()
            row.title.set_text(group["name"] + (" (%d)" % len(group["pids"]) if len(group["pids"]) > 1 else ""))
            row.set_subtitle("%s, %.1f %%" % (words_for(group, self.lives), group["cpu"]))
            row.set_value(self.data.fmt_bytes(group["mem"]))
            row.kite_order = order(group, self.by)
        for key in [k for k in self.lines if k not in seen]:
            self.lines.pop(key).destroy()
        if time.monotonic() - self.touched > TOUCHED_S:
            self.list.invalidate_sort()
        system = sum(g["kind"] == "system" for g in groups)
        self.more_row.title.set_text("Hide the system's processes" if self.system else "Show %d of the system" % system)
        self.more.set_visible(bool(system) and not self.words)
        self.list.set_visible(bool(self.lines))

    def make_row(self, group):
        icon = kiteui.icon_image(group["icon"] or "application-x-executable-symbolic", km.APP if group["icon"] else km.ICON)
        return km.Row(group["name"], " ", icon=icon, value=" ", chevron=False,
                      on_activate=lambda k=group["key"]: self.open_task(k), lines=1)

    def on_sort(self, by):
        self.by, self.touched = by, 0.0
        for key, row in self.lines.items():
            row.kite_order = order(self.groups[key], by)
        self.list.invalidate_sort()
        self.processes.to_top()

    def on_search(self, text):
        self.words = text.strip().lower()
        self.touched = 0.0
        if self.groups:
            self.show_groups(list(self.groups.values()))

    def on_system(self):
        self.system = not self.system
        self.show_groups(list(self.groups.values()))

    def on_more(self):
        rows = [("emblem-system-symbolic", "Hide the system's processes" if self.system else "Show the system's processes",
                 self.on_system), ("view-refresh-symbolic", "Restart Home and the shades", self.restart_shell)]
        if not self.admin:
            rows.append(("security-high-symbolic", "Open as administrator", self.on_admin))
        km.ActionSheet(self, "Task Manager", rows).open()

    def restart_shell(self):
        try:
            subprocess.Popen(["kite-desktop-restart"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError as e:
            self.snack("Not restarted: %s" % e.strerror)

    # -- one process
    def open_task(self, key):
        group = self.groups.get(key)
        if group is None:
            return
        app = self.lives.get(group["unit"])
        sheet = km.Sheet(self, group["name"])
        facts = km.Card(km.Row("State", value=words_for(group, self.lives)),
                        km.Row("Memory", value=self.data.fmt_bytes(group["mem"])),
                        km.Row("Processor", value="%.1f %%" % group["cpu"]),
                        km.Row("Processes", value=str(len(group["pids"]))))
        sheet.add(facts)
        actions = km.Card()
        if app:
            def info():
                sheet.close()
                open_settings("apps/" + app["id"])
            actions.add_row(km.Row("App info", "Background, battery, what it may use", icon="dialog-information-symbolic",
                                   on_activate=info))
        if group["restart"]:
            def again():
                sheet.close()
                subprocess.Popen(group["restart"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, start_new_session=True)
            actions.add_row(km.Row("Start it again", "Open apps stay open", icon="view-refresh-symbolic", on_activate=again,
                                   chevron=False))
        if actions.get_children():
            sheet.add(actions)

        def end():
            sheet.close()
            self.end_task(group)
        button = km.BigButton("End task", end, kind="danger")
        button.set_sensitive(group["endable"])
        sheet.set_foot(button)
        if not group["endable"]:
            sheet.add(note("KiteOS needs it: it cannot be ended here." if group["kind"] != "system" else
                               "Only an administrator can end it."))
        sheet.open()

    def end_task(self, group):
        """Ask it to end, make it end after 3 s: the same processes only, for the sheet may have been open
        for long and the number belong to another by now. A paused program hears nothing: the background
        service lets it go on first."""
        def same(pid):
            p = self.data.read_proc(pid)
            return p is not None and p.start == group["starts"].get(pid)
        if self.life is not None and group["unit"] in self.lives:
            self.life.do("Thaw", "s", self.lives[group["unit"]]["id"])
        there = [pid for pid in group["pids"] if same(pid)]
        for pid in there:
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass
        if not there:
            self.snack("%s has ended already" % group["name"])
            self.measure()
            return

        def force():
            for pid in there:
                if same(pid):
                    try:
                        os.kill(pid, signal.SIGKILL)
                    except OSError:
                        pass
            return False
        GLib.timeout_add(3000, force)
        GLib.timeout_add(500, lambda: self.measure() and False)
        self.snack("%s ends" % group["name"])

    def on_admin(self):
        """Again as root, through pkexec; back here when that was not wanted."""
        try:
            child = Gio.Subprocess.new(["pkexec", os.path.realpath(sys.argv[0]), *self.data.session_args()],
                                       Gio.SubprocessFlags.STDERR_PIPE)
        except GLib.Error as e:
            self.snack("Not possible: %s" % e.message)
            return

        def done(process, result):
            try:
                _ok, _out, err = process.communicate_utf8_finish(result)
            except GLib.Error as e:
                err = e.message
            status = process.get_exit_status() if process.get_if_exited() else -1
            if status in (self.data.PKEXEC_DISMISSED, self.data.PKEXEC_REFUSED):
                words = self.data.admin_refusal(status, err or "")
                if words:
                    self.snack(words)
        child.communicate_utf8_async(None, None, done)

    # -- performance
    def make_performance(self):
        page = km.Page("Performance")
        self.tiles, self.facts, self.chosen, self.before = {}, {}, None, {}
        self.grid = Gtk.Grid(column_homogeneous=True, row_homogeneous=True, column_spacing=km.GAP, row_spacing=km.GAP)
        data, self.iface = self.data, None
        self.disk = data.root_disk()
        items = [("cpu", "Processor"), ("memory", "Memory")]
        if self.disk and data.disk_stats(self.disk):
            items.append(("disk", "Storage"))
        names = [os.path.basename(p) for p in sorted(glob.glob(os.environ.get("KITE_SYS", "/sys") + "/class/net/*"))]
        for title, kinds in (("Wi-Fi", ("wlan", "wlp")), ("Mobile data", ("rmnet", "wwan"))):
            items += [("net:" + n, title) for n in names if n.startswith(kinds) and data.net_bytes(n)][:1]
        if gpu_speed():
            items.append(("gpu", "Graphics"))
        if data.battery():
            items.append(("battery", "Battery"))
        for i, (key, title) in enumerate(items):
            tile = Gtk.ToggleButton()
            kiteui.add_class(tile, "km-gauge")
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=km.HAIR)
            value, spark = km.Label("", lines=2, use="second"), Graph(small=True)
            box.pack_start(km.Label(title), False, False, 0)
            box.pack_start(value, False, False, 0)
            box.pack_start(spark, True, True, 0)
            tile.add(box)
            tile.connect("clicked", lambda _b, k=key: self.choose(k))
            alone = i % 2 == 0 and i == len(items) - 1          # the last of an odd number is as wide as two
            self.grid.attach(tile, i % 2, i // 2, 2 if alone else 1, 1)
            self.tiles[key] = {"tile": tile, "value": value, "spark": spark, "title": title, "stats": [], "scale": 100.0,
                               "caption": "", "top": "100 %", "text": ""}
        self.big_title = km.Label("", use="head")
        self.big = Graph()
        self.caption, self.top = km.Label("", use="second"), km.Label("", use="second", xalign=1.0)
        line = Gtk.Box(spacing=km.GAP)
        line.pack_start(self.caption, True, True, 0)
        line.pack_end(self.top, False, False, 0)
        frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=km.SMALL)
        for part in (self.big_title, line, self.big):
            frame.pack_start(part, False, False, 0)
        self.stats = km.Card()
        page.add(self.grid, kiteui.card_box(frame, padding=km.MARGIN), self.stats)
        self.busy = False
        self.choose("cpu")
        return page

    def choose(self, key):
        if self.busy:
            return
        self.busy = True
        self.chosen = key
        for name, tile in self.tiles.items():
            tile["tile"].set_active(name == key)
        self.busy = False
        self.stats.clear()
        self.facts = {}
        self.show_big(fresh=True)

    def push(self, key, value, text, stats, caption, top="100 %", scale=100.0):
        tile = self.tiles.get(key)
        if tile is None:
            return
        tile["spark"].push(value, scale)
        tile["value"].set_text(text)
        km.set_name(tile["tile"], "%s, %s" % (tile["title"], text))
        tile.update(stats=stats, caption=caption, top=top, scale=scale, text=text)
        if key == self.chosen:
            self.show_big()

    def show_big(self, fresh=False):
        tile = self.tiles[self.chosen]
        self.big_title.set_text("%s  %s" % (tile["title"], tile["text"]) if tile["text"] else tile["title"])
        self.caption.set_text(tile["caption"])
        self.top.set_text(tile["top"])
        if fresh:
            self.big.values = deque(tile["spark"].values, maxlen=HISTORY)
            self.big.scale = tile["scale"]
            self.big.queue_draw()
        else:
            self.big.push(tile["spark"].values[-1], tile["scale"])
        for title, value in tile["stats"]:
            row = self.facts.get(title)
            if row is None:
                row = self.facts[title] = self.stats.add_row(km.Row(title, value=value))
                row.show_all()
            row.set_value(value)

    def tick(self):
        data, now = self.data, time.monotonic()
        passed = max(now - self.before.get("t", now - 1), 0.05)
        size, rate = data.fmt_bytes, lambda n: data.fmt_bytes(n, True)
        busy, total = data.cpu_ticks()
        old = self.before.get("cpu", (busy, total))
        used = 100.0 * (busy - old[0]) / max(total - old[1], 1)
        speed, most = data.cpu_speed_ghz()
        processes, threads = data.task_counts()
        self.push("cpu", used, "%.0f %%%s" % (used, ", %.1f GHz" % speed if speed else ""), [
            ("In use", "%.0f %%" % used), ("Speed", "%.2f of %.2f GHz" % (speed, most) if speed and most else "Not known"),
            ("Cores", str(os.cpu_count() or 1)), ("Processes", str(processes)), ("Threads", str(threads)),
            ("Running for", data.fmt_uptime(data.uptime_s()))], "The last 60 seconds")
        memory = data.meminfo()
        whole = memory.get("MemTotal", 1)
        taken = whole - memory.get("MemAvailable", 0)
        swap = memory.get("SwapTotal", 0) - memory.get("SwapFree", 0)
        self.push("memory", 100.0 * taken / whole, "%s of %s" % (size(taken), size(whole)), [
            ("In use", size(taken)), ("Free for apps", size(memory.get("MemAvailable", 0))),
            ("Kept files", size(memory.get("Cached", 0))),
            ("Compressed", size(swap) if swap else "Nothing")], "The last 60 seconds", size(whole))
        disk = data.disk_stats(self.disk) if self.disk else None
        if disk:
            old = self.before.get("disk", disk)
            active = min(100.0, (disk[2] - old[2]) / (passed * 10))
            space, free = data.disk_space(["/"])
            self.push("disk", active, "%.0f %% busy" % active, [
                ("Read", rate((disk[0] - old[0]) * 512 / passed)), ("Write", rate((disk[1] - old[1]) * 512 / passed)),
                ("Used", "%s of %s" % (size(space - free), size(space)) if space else "Not known"),
                ("Free", size(free) if space else "Not known")], "Busy, the last 60 seconds")
        for key in [k for k in self.tiles if k.startswith("net:")]:
            carried = data.net_bytes(key[4:])
            if carried:
                old = self.before.get(key, carried)
                down, up = (carried[0] - old[0]) / passed, (carried[1] - old[1]) / passed
                scale = 128e3
                while scale < max([down + up, *self.tiles[key]["spark"].values]):
                    scale *= 2
                self.push(key, down + up, rate(down + up), [("Receive", rate(down)), ("Send", rate(up)),
                                                            ("Since the start", size(sum(carried)))],
                          "The last 60 seconds", rate(scale), scale)
                self.before[key] = carried
        speed = gpu_speed() if "gpu" in self.tiles else None
        if speed:
            self.push("gpu", 100.0 * speed[0] / max(speed[1], 1), "%.0f MHz" % speed[0],
                      [("Speed", "%.0f of %.0f MHz" % speed)], "Its speed, the last 60 seconds", "%.0f MHz" % speed[1])
        charge = data.battery() if "battery" in self.tiles else None
        if charge:
            self.push("battery", charge["capacity"], "%d %%" % charge["capacity"],
                      [("Charge", "%d %%" % charge["capacity"]), ("State", charge["status"])], "The last 60 seconds")
        self.before.update(t=now, cpu=(busy, total), disk=disk)

    # -- start-up apps
    def make_startup(self):
        page = km.Page("Start-up apps")
        entries = [e for e in self.data.startup_entries() if not plumbing(e)]
        if not entries:
            return page.set_state("empty", "Nothing starts by itself", "Only KiteOS does.", icon="media-playback-start-symbolic")
        own, needed = km.Card(), km.Card()
        for entry in entries:
            icon = kiteui.icon_image(entry["icon"] or "application-x-executable-symbolic", km.APP)
            if entry["essential"]:
                needed.add_row(km.Row(entry["name"], entry["comment"] or None, icon=icon, value="Needed"))
            else:
                row = km.SwitchRow(entry["name"], entry["comment"] or None, entry["enabled"], icon=icon, lines=4)
                row.switch.kite_link = row.switch.connect("notify::active", self.on_startup, entry["file"])
                own.add_row(row)
        page.add(note("They start with the phone and then pause. Fewer leaves more memory free."))
        if own.get_children():
            own.set_sensitive(not self.admin)
            page.add(own)
        if needed.get_children():
            page.add(km.Section("KiteOS needs these"), needed)
        return page


    def on_startup(self, switch, _what, file):
        try:
            self.data.set_startup(file, switch.get_active())
        except OSError as e:
            self.snack("Not saved: %s" % (e.strerror or e))
            switch.handler_block(switch.kite_link)
            switch.set_active(not switch.get_active())
            switch.handler_unblock(switch.kite_link)


def plumbing(entry):
    """Not an app somebody would switch off, as Settings > Apps sees it (the night light has its own switch)."""
    try:
        from kitesettings import autostart
        return not entry["essential"] and autostart.is_plumbing(entry["file"], {"Name": entry["name"]})
    except ImportError:
        return False


def open_settings(address):
    try:
        GLib.spawn_async(["kite-settings", address], flags=GLib.SpawnFlags.SEARCH_PATH)
    except GLib.Error as e:
        print("kite-tasks: %s" % e.message, file=sys.stderr, flush=True)


def main(data, argv):
    css = os.path.join(os.environ.get("KITE_MOBILE_SHARE", "/usr/share/kite/mobile"), "tasks.css")
    tab = argv[1] if len(argv) > 1 and argv[0] == "--tab" else None
    if os.geteuid() == 0:                               # no session bus as root: just the window
        kiteui.init("kite-tasks")
        from kitemobile import look
        look.load()
        look.app_css(css)
        window = TaskManager(data)
        window.connect("destroy", Gtk.main_quit)
        window.show_all()
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, lambda: window.destroy() and False)
        Gtk.main()
        return 0

    def make(app):
        window = TaskManager(data, application=app)
        if tab in ("performance", "startup"):
            window.show_tab(tab)
        return window
    app = km.Application("org.kiteos.TaskManager", make, name="kite-tasks", css=css)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, lambda: app.quit() and False)
    return app.run([sys.argv[0]])
