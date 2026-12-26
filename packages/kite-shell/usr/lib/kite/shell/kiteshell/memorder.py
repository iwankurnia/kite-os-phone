"""Who is ended first when memory runs out: the app that has been out of sight the longest.

The kernel and earlyoom (kite-system) end the process with the highest out-of-memory score. Every app the
desktop starts has 200 (appscope), a browser's tabs 300, so the choice fell on whoever was biggest, which is
as a rule what somebody is working with. When memory gets short, the scores of the apps that are out of
sight are raised, the most for the one that had the keyboard the longest ago; what can be seen keeps its own,
and so does an app that plays, or that keeps the computer awake (a copy, a call).

    watch = memorder.Pressure(callback)      # kite-powerd: CALLBACK when programs wait for memory
    memorder.apply(views, outputs, busy)     # the compositor's lists, pids that are at work out of sight

Costs nothing until then: the kernel itself says when programs have waited for memory for a tenth of two
seconds (/proc/pressure/memory, a poll without a timer); then one question to the compositor and a few files in
/proc, once in ten seconds at most. Processes that belong to no app's scope are never touched.
"""
import json
import os
import re
import sys

PROC = os.environ.get("KITE_PROC", "/proc")
CGROUPS = os.environ.get("KITE_CGROUPS", "/sys/fs/cgroup")
PSI = os.environ.get("KITE_PSI", "/proc/pressure/memory")
TRIGGER = b"some 200000 2000000\0"      # 0.2 s in 2 s (whole 2 s are what the kernel lets everybody ask for)
EVERY = 10.0                            # s: not again before
STEP, MOST = 60, 300                    # added to the one longest out of sight, and less by a step for each after it
ALL_EDGES = 15                          # tiled-edges of a maximised window
_SCOPE = re.compile(r"^0::(/.*/app\.slice/app-[^/]+\.scope)(?:/|$)", re.M)

given = {}                              # pid -> (its start, the score it had, the one it was given)
KEPT = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/nonexistent", "kite-memorder.json")


def remember():
    """For the next kite-powerd, should this one end: else a score that was given would pass for the app's own."""
    try:
        with open(KEPT + ".new", "w", encoding="ascii") as f:
            json.dump(given, f)
        os.replace(KEPT + ".new", KEPT)
    except OSError:
        pass


def recall():
    try:
        with open(KEPT, encoding="ascii") as f:
            for pid, (began, own, want) in json.load(f).items():
                given[int(pid)] = (str(began), int(own), int(want))
    except (OSError, ValueError, TypeError, AttributeError):
        pass


def in_sight(views, outputs):
    """The ids of the app windows in VIEWS (window-rules/list-views) that can be seen: not minimised, on the
    desktop its screen shows, and not behind a maximised or full-screen window used after it."""
    widths = {o.get("id"): (o.get("geometry") or {}).get("width", 0) for o in outputs or ()}
    seen, behind = set(), set()
    for view in windows(views):
        out, geo = view.get("output-id"), view.get("geometry") or {}
        x, w = geo.get("x", 0), geo.get("width", 0)
        if view.get("minimized") or x + w <= 0 or x >= widths.get(out, x + 1) or out in behind:
            continue
        seen.add(view.get("id"))
        if view.get("fullscreen") or view.get("tiled-edges") == ALL_EDGES:
            behind.add(out)
    return seen


def windows(views):
    """The app windows, the one that had the keyboard last first."""
    return sorted((v for v in views or () if isinstance(v, dict) and v.get("role") == "toplevel" and v.get("mapped", True)),
                  key=lambda v: v.get("last-focus-timestamp", 0), reverse=True)


def scope_of(pid):
    """The control group of the app that PID is of, or None (the desktop itself, a service)."""
    try:
        with open("%s/%d/cgroup" % (PROC, int(pid)), encoding="utf-8") as f:
            found = _SCOPE.search(f.read())
    except (OSError, ValueError, TypeError):
        return None
    return found.group(1) if found else None


def pids_in(scope):
    out = []
    for folder, _dirs, files in os.walk(CGROUPS + scope):
        if "cgroup.procs" in files:
            try:
                with open(os.path.join(folder, "cgroup.procs"), encoding="ascii") as f:
                    out += [int(row) for row in f]
            except (OSError, ValueError):
                pass
    return out


def extras(views, outputs, busy=()):
    """{scope: what its processes' scores are raised by}. BUSY: pids at work although nobody sees them."""
    seen, away, now = set(), [], in_sight(views, outputs)
    for view in windows(views):
        scope = scope_of(view.get("pid"))
        if scope is None:
            continue
        if view.get("id") in now:
            seen.add(scope)
        elif scope not in away:
            away.append(scope)
    seen.update(filter(None, map(scope_of, busy)))
    out = dict.fromkeys(seen, 0)
    away = [s for s in away if s not in seen]               # the one used last first
    step = min(STEP, MOST // max(1, len(away)))
    out.update({s: MOST - step * i for i, s in enumerate(reversed(away))})
    return out


def started(pid):
    """When PID began, so that a number that is used again is not taken for it; None when it has gone."""
    try:
        with open("%s/%d/stat" % (PROC, pid), encoding="utf-8", errors="replace") as f:
            return f.read().rsplit(")", 1)[1].split()[19]
    except (OSError, IndexError):
        return None


def set_score(pid, extra):
    path, began = "%s/%d/oom_score_adj" % (PROC, pid), started(pid)
    try:
        with open(path, encoding="ascii") as f:
            now = int(f.read())
        old = given.get(pid)
        # its own score: what it had before we came, unless the app has set another since
        own = old[1] if old and old[0] == began and old[2] == now else now
        if own < 0:
            return
        want = min(1000, own + extra)
        if want != now:
            with open(path, "w", encoding="ascii") as f:
                f.write("%d\n" % want)
        given[pid] = (began, own, want)
    except (OSError, ValueError):
        given.pop(pid, None)


def apply(views, outputs, busy=()):
    """Give every app's processes their scores. Returns extras()."""
    out = extras(views, outputs, busy)
    kept = set()
    for scope, extra in out.items():
        for pid in pids_in(scope):
            kept.add(pid)
            set_score(pid, extra)
    for pid in [p for p in given if p not in kept]:         # no window any more: its own again
        if started(pid) == given[pid][0]:
            set_score(pid, 0)
        given.pop(pid, None)
    remember()
    return out


class Pressure:
    """Calls CALLBACK when programs wait for memory, at most once in EVERY seconds. Nothing on a kernel that cannot say."""

    def __init__(self, callback):
        from gi.repository import GLib
        self.callback, self.source, self.pause = callback, 0, 0
        self.fd = -1
        try:
            self.fd = os.open(PSI, os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)
            os.write(self.fd, TRIGGER)
        except OSError as e:
            print("kiteshell.memorder: %s" % e, file=sys.stderr)
            self.close()
            return
        self.GLib = GLib
        self.listen()

    def listen(self):
        self.pause = 0
        self.source = self.GLib.unix_fd_add_full(self.GLib.PRIORITY_HIGH, self.fd, self.GLib.IOCondition.PRI
                                                 | self.GLib.IOCondition.ERR, self.ready)
        return False

    def ready(self, _fd, condition):
        self.source = 0
        if condition & self.GLib.IOCondition.ERR:
            self.close()
            return False
        self.pause = self.GLib.timeout_add(int(EVERY * 1000), self.listen)
        try:
            self.callback()
        except Exception as e:              # the power daemon goes on whatever happens here
            print("kiteshell.memorder: %s: %s" % (type(e).__name__, e), file=sys.stderr)
        return False

    def close(self):
        for source in filter(None, (self.source, self.pause)):
            self.GLib.source_remove(source)
        self.source = self.pause = 0
        if self.fd >= 0:
            os.close(self.fd)
            self.fd = -1
