"""Several desktops in one row, on the compositor's workspaces.

How many there are is the user's: one comes with "New desktop" (Task view, the
taskbar's flyout, Ctrl+Super+D, a window's "Move to") and goes with the X on its
picture or Ctrl+Super+F4, its windows to its neighbour; an empty one is never
taken away by itself (owner, 2026-12-23). The row itself is the compositor's
Task view plug-in's (kite-overview), which moves the windows; the shell tells
it at the start what there was, and hears on `kite-overview/watch`
(kiteshell/taskview.py hands the events on) how the row has changed:
`on_plan`. Switching is the `vswitch` plug-in's short slide; windows move
between desktops through `window-rules/configure-view`, whose coordinates are
relative to the desktop on screen, one screen width per desktop.

Without that plug-in the shell does it all: Wayfire's grid is `vwidth` x 1, set
through `kite-shell-config set core vwidth N` (Wayfire 0.9 applies a new grid
at once and keeps the windows).

~/.config/kite/desktop.json, key "desktops": a list with one entry per
desktop, the name the user gave it or null for the default ("Desktop 2"),
so default names renumber when a desktop goes. It is how many there are and
what they are called at the next sign-in. Every other key of the file is kept;
the file is written whole and renamed into place, and only when a desktop
comes, goes, moves or gets a name.

For the taskbar (kiteshell/taskbar.py):

    from kiteshell import desktops
    model = desktops.get()                     # one shared model
    model.connect(callback)                    # after a switch, add, close, move, rename
    model.windows_here(xfw_windows)            # those on the desktop on screen
    model.where(xfw_windows)                   # (desktop on screen, [each one's desktop])
    model.targets(app_ids, title)              # [(index, name)] for "Move to"
    model.move_window(app_ids, title, index)   # index == count: a new desktop

Costs nothing while idle: the model listens on the shell's one compositor
watch (kiteshell/taskview.py hands it the events), and reads the compositor
only when something asks.
"""
import json
import os
import subprocess
import tempfile

from . import wf

MAX_DESKTOPS = 9           # kite-overview-rules.hpp, MOST_DESKTOPS
PLUGIN = "kite-overview/"
SWITCH_MS = 180            # vswitch's slide ([vswitch] duration)
RELOAD_MS = 150            # Wayfire applies a rewritten wayfire.ini within this


# ------------------------------------------------------------ pure logic --

def config_path():
    home = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(home, "kite", "desktop.json")


def default_name(index):
    return "Desktop %d" % (index + 1)


def normalise(raw):
    """The stored list made safe: strings (trimmed, 40 characters at most)
    or None, between 1 and MAX_DESKTOPS entries."""
    out = []
    if isinstance(raw, list):
        for item in raw[:MAX_DESKTOPS]:
            if isinstance(item, str) and item.strip():
                out.append(item.strip()[:40])
            else:
                out.append(None)
    return out or [None]


def names(entries):
    return [entry or default_name(i) for i, entry in enumerate(entries)]


def entry_for(index, name):
    """What a rename stores: None when the name is empty or the default."""
    name = (name or "").strip()[:40]
    return None if not name or name == default_name(index) else name


def parse_json(path):
    """The file's object; {} when it holds none. OSError when it cannot be
    read, which says nothing about what is in it."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (ValueError, RecursionError):
        return {}


def read_json(path):
    try:
        return parse_json(path)
    except OSError:
        return {}


def load(path=None):
    """The desktops desktop.json lists; None when it names none."""
    data = read_json(path or config_path())
    if "desktops" not in data:
        return None
    return normalise(data["desktops"])


def save(entries, path=None):
    """Merge into desktop.json: whole file, renamed into place. OSError when
    it is there but cannot be read: its other keys would be lost."""
    path = path or config_path()
    try:
        data = parse_json(path)
    except FileNotFoundError:
        data = {}
    data["desktops"] = list(entries)
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".desktop-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
            f.write("\n")
        os.replace(tmp, path)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def desktop_of(geometry, output_width, current):
    """Which desktop a window is on, from its geometry (relative to the
    desktop on screen): the one that holds its centre."""
    if output_width <= 0:
        return current
    centre = geometry.get("x", 0) + geometry.get("width", 0) / 2.0
    return current + int(centre // output_width)


def close_plan(where, closing):
    """Where each window goes when desktop CLOSING closes: {view: new index}
    for the windows that move. Its own windows go to the desktop on its left
    (the right one, which becomes the first, for the first desktop); every
    desktop after it moves one place left."""
    plan = {}
    for view, index in where.items():
        if index == closing:
            plan[view] = max(closing - 1, 0)
        elif index > closing:
            plan[view] = index - 1
    return plan


def follow_plan(entries, plan):
    """The names after the compositor changed the row of desktops: PLAN has,
    for each desktop now, the number it had before, or None for a new one."""
    out = [entries[old] if isinstance(old, int) and 0 <= old < len(entries) else None for old in plan]
    return out[:MAX_DESKTOPS] or [None]


def named(entries):
    """ENTRIES up to the last one with a name."""
    out = list(entries or [])
    while out and out[-1] is None:
        out.pop()
    return out


def current_after_close(current, closing):
    if current < closing:
        return current
    return max(current - 1, 0)


def pick_here(windows, here):
    """The windows (objects with .key: (app_id, title)) on the desktop on
    screen, given HERE: the (app_id, title) pairs of its views, repeated
    once per view. Pairs not known to the compositor count as here."""
    left = {}
    for pair in here:
        left[pair] = left.get(pair, 0) + 1
    out = []
    for window, pair, known in windows:
        if not known:
            out.append(window)
        elif left.get(pair, 0) > 0:
            left[pair] -= 1
            out.append(window)
    return out


def place_windows(rows, placed, current):
    """Which desktop each of the taskbar's windows is on. ROWS: [(window,
    pair, known)] as for pick_here; PLACED: [(pair, desktop)] for the
    compositor's views (desktop -1: on every desktop). Windows that share a
    pair take that pair's desktops in turn, the one on screen first (as
    pick_here counts them); a window the compositor does not know, or one on
    every desktop, is on CURRENT. Returns [desktop] in ROWS' order."""
    pools = {}
    for pair, desktop in placed:
        pools.setdefault(pair, []).append(current if desktop < 0 else desktop)
    for pool in pools.values():
        pool.sort(key=lambda d: d != current)          # stable: the one on screen first
    out = []
    for _window, pair, known in rows:
        pool = pools.get(pair) if known else None
        out.append(pool.pop(0) if pool else current)
    return out


# ------------------------------------------------------------- the model --

class Desktops:
    def __init__(self, path=None):
        self.path = path or config_path()
        self.listeners = []
        self.event_listeners = []
        self.entries = load(self.path)
        self.on_file = self.entries        # what the file said when it was last read or written
        self.plugin = False                # the compositor has the row (kite-overview): asked at start
        self.old_plugin = False            # ... in the session of an update: 0.5.40 and 0.5.41 kept one
                                           # empty desktop by themselves; how many is not written down
        self.shrink_source = 0
        self.busy = False                  # in the middle of a close

    # ---- listeners ----
    def connect(self, callback):
        self.listeners.append(callback)

    def disconnect(self, callback):
        if callback in self.listeners:
            self.listeners.remove(callback)

    def changed(self):
        for callback in list(self.listeners):
            try:
                callback()
            except Exception as e:             # one listener must not stop the rest
                print("kiteshell.desktops: %s" % e)

    def on_event(self, event):
        """Called with each compositor event (from the shell's watch)."""
        if event.get("event") == "wset-workspace-changed":
            self.changed()

    # ---- the compositor ----
    @staticmethod
    def outputs():
        try:
            outs = wf.call("window-rules/list-outputs")
        except wf.Error:
            return []
        return outs if isinstance(outs, list) else []

    @staticmethod
    def focused_output():
        try:
            return wf.call("window-rules/get-focused-output").get("info") or {}
        except wf.Error:
            return {}

    def current(self):
        return (self.focused_output().get("workspace") or {}).get("x", 0)

    def grid(self):
        return (self.focused_output().get("workspace") or {}).get("grid_width", 1)

    @property
    def count(self):
        return len(self.entries or [None])

    def names(self):
        return names(self.entries or [None])

    def placed_views(self):
        """[(view, desktop)] for every app window, from one list-views."""
        outs = {o.get("id"): o for o in self.outputs()}
        try:
            views = wf.call("window-rules/list-views")
        except wf.Error:
            return []
        out = []
        for v in views:
            if v.get("role") != "toplevel" or not v.get("mapped", True):
                continue
            o = outs.get(v.get("output-id")) or {}
            width = (o.get("geometry") or {}).get("width", 0)
            current = (o.get("workspace") or {}).get("x", 0)
            index = -1 if v.get("sticky") else desktop_of(v.get("geometry") or {}, width, current)
            out.append((v, index))
        return out

    # ---- the compositor's row of desktops (kite-overview) ----
    def ask(self, method, data=None):
        """One call to the plug-in; None when it cannot be had (yet: what was asked for is done all the same)."""
        try:
            return wf.ask(PLUGIN + method, data or {})
        except wf.Error as e:
            print("kiteshell.desktops: %s" % e)
            return None

    def adopt(self, answer):
        """What the plug-in says there is ("names", one per desktop)."""
        if isinstance(answer, dict) and isinstance(answer.get("names"), list):
            self.entries = normalise(answer["names"])
            return True
        return False

    def start_plugin(self):
        """Tells the plug-in what desktops there were at the last sign-out;
        True when it is there. A shell that starts again in a session under
        way gets the row as it is instead."""
        try:
            calls = wf.methods()
        except wf.Error:
            calls = ()
        there = PLUGIN + "desktops" in calls
        self.old_plugin = there and PLUGIN + "add" not in calls
        self.on_file = load(self.path)
        self.plugin = there and self.adopt(self.ask("desktops", {"names": self.on_file or [], "start": True}))
        if self.plugin and self.on_file is not None:
            self.store()
        return self.plugin

    def on_plan(self, event):
        """{"event": "kite-overview/desktops", "map", "names"}: desktops came,
        went or moved."""
        if isinstance(event.get("map"), list):
            self.entries = follow_plan(self.entries or [None], event["map"])
        self.adopt(event)
        self.store()
        self.changed()

    # ---- start-up ----
    def sync_grid(self):
        """desktop.json says how many desktops there are and what they are
        called; the compositor follows. Without the key, the grid says. Read
        again before every change and when Task view opens, so a change made
        by another program (Settings, a second shell) is never overwritten
        with an old list."""
        if self.busy:
            return
        if self.plugin:
            entries = load(self.path)
            if entries is None:
                # Unreadable, gone, or without the list: no reason to take
                # desktops away. (A reset tells the plug-in itself.)
                self.on_file = None
            elif entries != self.on_file:
                self.on_file = entries
                self.adopt(self.ask("desktops", {"names": entries}))
            return
        entries = load(self.path)
        grid = self.grid()
        self.entries = entries if entries is not None else normalise([None] * max(1, grid))
        if grid != self.count:
            self.set_grid(self.count)

    reload = sync_grid

    @staticmethod
    def set_grid(count):
        try:
            subprocess.run(["kite-shell-config", "set", "core", "vwidth", str(count)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
        except (OSError, subprocess.SubprocessError) as e:
            print("kiteshell.desktops: %s" % e)

    def store(self):
        entries = list(self.entries or [None])
        if self.old_plugin:
            # Its number of desktops is its own; the names are the user's.
            before = self.on_file or [None]
            if named(entries) == named(before):
                return
            entries = named(entries) + [None] * (len(before) - len(named(entries)))
        if entries == self.on_file:
            return
        try:
            save(entries, self.path)
            self.on_file = entries
        except OSError as e:
            print("kiteshell.desktops: %s" % e)

    # ---- what the user does ----
    def switch(self, index, attempts=12):
        """To desktop INDEX on every screen (vswitch slides). Right after the
        grid has grown, the compositor may not know the new desktop yet: then
        it is tried again a few times, 40 ms apart."""
        index = max(0, min(index, self.count - 1))
        if self.plugin:
            return wf.order(PLUGIN + "go", {"desktop": index})
        ok = True
        for o in self.outputs() or [{"id": None}]:
            data = {"x": index, "y": 0}
            if o.get("id") is not None:
                data["output-id"] = o["id"]
            try:
                wf.ask("vswitch/set-workspace", data)
            except wf.Error:
                ok = False
        if not ok and attempts > 0:
            from gi.repository import GLib
            GLib.timeout_add(40, lambda: self.switch(index, attempts - 1) and False)
        return ok

    def step(self, delta):
        here = self.focused_output().get("workspace")
        if here is not None:                    # (no answer: a busy compositor; the first desktop is not "here")
            self.switch(here.get("x", 0) + delta)

    def add(self, then_switch=False):
        """A new desktop at the end: its number, or None when there are as
        many as there may be."""
        self.reload()
        if self.old_plugin:
            index = self.count - 1             # its empty one
            if then_switch:
                self.switch(index)
            return index
        if self.count >= MAX_DESKTOPS:
            return None
        if self.plugin:
            answer = self.ask("add", {"go": bool(then_switch)})
            if not self.adopt(answer):
                return None
            self.store()
            self.changed()
            return answer.get("desktop", self.count - 1)
        self.entries = (self.entries or [None]) + [None]
        self.store()
        self.set_grid(self.count)
        index = self.count - 1
        if then_switch:
            self.switch(index)
        self.changed()
        return index

    def rename(self, index, name):
        self.reload()
        if 0 <= index < self.count:
            self.entries = list(self.entries)
            self.entries[index] = entry_for(index, name)
            self.store()
            if self.old_plugin:
                self.adopt(self.ask("desktops", {"names": self.entries}))
            elif self.plugin:
                self.ask("desktops", {"desktop": index, "name": self.entries[index] or ""})
            self.changed()

    def move_view(self, view, index, current=None, width=None):
        """Put VIEW (a list-views dict) on desktop INDEX, where it is on its
        own desktop (a maximised window stays maximised)."""
        if current is None or width is None:
            o = {x.get("id"): x for x in self.outputs()}.get(view.get("output-id")) or {}
            width = (o.get("geometry") or {}).get("width", 0)
            current = (o.get("workspace") or {}).get("x", 0)
        g = dict(view.get("geometry") or {})
        here = desktop_of(g, width, current)
        if here == index or not width:
            return False
        g["x"] = g.get("x", 0) + (index - here) * width
        return wf.order("window-rules/configure-view", {"id": view["id"], "geometry": g})

    def close(self, index, done=None):
        """Close desktop INDEX: its windows go to its neighbour, the ones
        after it move one place left, then the grid shrinks."""
        self.reload()
        if self.plugin:
            ok = self.can_close(index) and self.ask("desktops", {"close": index}) is not None
            if done:
                done()
            return ok
        if self.count <= 1 or not 0 <= index < self.count or self.busy:
            if done:
                done()
            return False
        self.busy = True
        before = self.current()
        placed = self.placed_views()
        plan = close_plan({v["id"]: d for v, d in placed if d >= 0}, index)
        for v, d in placed:
            if v["id"] in plan:
                self.move_view(v, plan[v["id"]])
        self.entries = list(self.entries)
        del self.entries[index]
        self.store()
        after = current_after_close(before, index)

        from gi.repository import GLib

        def finish():
            self.busy = False
            self.changed()
            if done:
                done()
            return False

        def shrink():
            self.shrink_source = 0
            self.set_grid(self.count)
            # Wayfire reads its settings again a moment later; Task view
            # opening in the middle of that loses scale's window labels.
            GLib.timeout_add(RELOAD_MS, finish)
            return False
        if after != before:
            self.switch(after)
            self.shrink_source = GLib.timeout_add(SWITCH_MS + 80, shrink)
        else:
            shrink()
        return True

    def can_close(self, index):
        """Any but the last one there is."""
        return 0 <= index < self.count and self.count > 1

    # ---- for the taskbar ----
    def windows_here(self, windows):
        """Of Libxfce4windowing's windows, the ones on the desktop on screen
        (matched to the compositor's views by app id and title). With one
        desktop, or without the compositor, all of them."""
        if self.count <= 1:
            return list(windows)
        placed = self.placed_views()
        if not placed:
            return list(windows)
        current = self.current()
        here = [(v.get("app-id") or "", v.get("title") or "") for v, d in placed if d in (current, -1)]
        known = {(v.get("app-id") or "", v.get("title") or "") for v, _d in placed}
        rows = []
        for w in windows:
            pair = (((w.get_class_ids() or [""])[0]) or "", w.get_name() or "")
            rows.append((w, pair, pair in known))
        return pick_here(rows, here)

    def where(self, windows):
        """(the desktop on screen, [the desktop of each of Libxfce4windowing's
        WINDOWS]), matched as windows_here does. With one desktop, or without
        the compositor, all are on the one on screen."""
        if self.count <= 1:
            return 0, [0] * len(windows)
        placed = self.placed_views()
        current = self.current()
        if not placed:
            return current, [current] * len(windows)
        known = {(v.get("app-id") or "", v.get("title") or "") for v, _d in placed}
        rows = []
        for w in windows:
            pair = (((w.get_class_ids() or [""])[0]) or "", w.get_name() or "")
            rows.append((w, pair, pair in known))
        pairs = [((v.get("app-id") or "", v.get("title") or ""), d) for v, d in placed]
        return current, place_windows(rows, pairs, current)

    def find_view(self, app_ids, title):
        """The compositor's view for a taskbar window (the most recently used
        one when several share app id and title)."""
        ids = set(app_ids or [])
        try:
            views = wf.order_views(wf.call("window-rules/list-views"))
        except wf.Error:
            return None
        for v in views:
            if v.get("app-id") in ids and (v.get("title") or "") == (title or ""):
                return v
        return None

    def targets(self, app_ids, title):
        """[(index, name)] for a window's "Move to" menu: every other
        desktop, then "New desktop" (index == count) while there is room."""
        self.reload()
        view = self.find_view(app_ids, title)
        mine = None
        if view is not None:
            for v, d in self.placed_views():
                if v["id"] == view["id"]:
                    mine = d
        out = [(i, n) for i, n in enumerate(self.names()) if i != mine]
        if self.count < MAX_DESKTOPS:
            out.append((self.count, "New desktop"))
        return out

    def move_window(self, app_ids, title, index):
        view = self.find_view(app_ids, title)
        if view is None:
            return False
        if index >= self.count:
            index = self.add()
            if index is None:
                return False
            if self.plugin:                    # the desktop is there already
                ok = self.move_view(view, index)
                self.changed()
                return ok
            from gi.repository import GLib
            # the grid grows when Wayfire has read its new settings
            GLib.timeout_add(120, lambda: (self.move_view(view, index), self.changed()) and False)
            return True
        ok = self.move_view(view, index)
        self.changed()
        return ok


_model = None


def get():
    global _model
    if _model is None:
        _model = Desktops()
    return _model
