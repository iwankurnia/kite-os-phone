"""How much memory the browser may use, and which tab gives way.

A tab is in one of three states:
  live      on screen, or just left
  paused    loaded, but its process is stopped: no processor time at all, and
            the kernel can move its memory to compressed swap
  let go    no process; the picture on its card, its address, history, scroll
            position and form text are kept, and it loads again when opened

`plan()` decides and touches nothing, so every rule can be tested. `Watcher`
wakes the browser when the kernel says memory is short (PSI): no timer runs.
"""
import dataclasses
import os
import signal

PAUSE_AFTER = 20            # seconds out of sight
FEW = 6                     # loaded tabs at most, however small they are
CALM, SHORT, CRITICAL = 0, 1, 2


def total_mb(path="/proc/meminfo"):
    try:
        with open(path, encoding="ascii") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    return int(line.split()[1]) // 1024
    except (OSError, ValueError):
        pass
    return 4096


def available_mb(path="/proc/meminfo"):
    try:
        with open(path, encoding="ascii") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) // 1024
    except (OSError, ValueError):
        pass
    return 1024


def budget_mb(total):
    """For all pages together: a fifth of the memory, 350 MB to 1.5 GB. On a
    phone with 4 GB (about 3.6 usable) that is 720 MB."""
    return max(350, min(1500, total // 5))


@dataclasses.dataclass
class Facts:
    """What the plan needs to know of one loaded tab."""
    key: int
    seen: float                 # when it was last on screen
    mb: int = 0
    visible: bool = False
    paused: bool = False
    sound: bool = False         # plays something one can hear
    capture: bool = False       # camera, microphone or screen in use: a call
    unsent: bool = False        # text typed and not sent
    busy: bool = False          # still loading, or uploading a form

    @property
    def runs_on(self):
        return self.visible or self.sound or self.capture

    @property
    def stays(self):
        return self.runs_on or self.unsent


def plan(tabs, budget, level, now, hidden=False):
    """(keys to pause, keys to let go). `hidden`: the whole browser is off
    screen, so its front tab counts as out of sight too."""
    if hidden:
        tabs = [dataclasses.replace(t, visible=False) for t in tabs]
    limit = {CALM: budget, SHORT: budget // 2, CRITICAL: 0}[level]
    most = {CALM: FEW, SHORT: 3, CRITICAL: 1}[level]
    used, loaded, go = sum(t.mb for t in tabs), len(tabs), []
    latest = max((t.seen for t in tabs), default=0)
    for tab in sorted(tabs, key=lambda t: t.seen):          # longest unseen first
        if used <= limit and loaded <= most:
            break
        # The tab one comes back to is the last to go, and only when it must be.
        if tab.stays or (tab.busy and level != CRITICAL) or (hidden and level != CRITICAL and tab.seen == latest):
            continue
        go.append(tab.key)
        used -= tab.mb
        loaded -= 1
    pause = [t.key for t in tabs if t.key not in go and not t.paused and not t.runs_on
             and (not t.busy or now - t.seen >= 3 * PAUSE_AFTER) and (now - t.seen >= PAUSE_AFTER or level != CALM)]
    return pause, go


def _children(root):
    parents = {}
    for entry in os.scandir("/proc"):
        if entry.name.isdigit():
            try:
                with open("/proc/%s/stat" % entry.name, encoding="ascii", errors="replace") as f:
                    parents.setdefault(int(f.read().rsplit(")", 1)[1].split()[1]), []).append(int(entry.name))
            except (OSError, IndexError, ValueError):
                continue
    todo, found = [root], []
    while todo:
        for child in parents.get(todo.pop(), ()):
            found.append(child)
            todo.append(child)
    return found


def processes(root=None):
    """{page id: process} of this browser's tabs. The part inside each web
    process has named it "tab-<id>" (browser/extension/kite-web.c). Only our
    own children are looked at: a page cannot point this at another program."""
    found = {}
    for pid in _children(root or os.getpid()):
        try:
            with open("/proc/%d/comm" % pid, encoding="utf-8", errors="replace") as f:
                name = f.read().strip()
        except OSError:
            continue
        if name.startswith("tab-") and name[4:].isdigit():
            found[int(name[4:])] = pid
    return found


def used_mb(pid):
    """Its share of the memory, compressed swap included."""
    total = 0
    try:
        with open("/proc/%d/smaps_rollup" % pid, encoding="ascii") as f:
            for line in f:
                if line.startswith(("Pss:", "SwapPss:")):
                    total += int(line.split()[1])
    except (OSError, ValueError):
        return 0
    return total // 1024


def pause(pid):
    try:
        os.kill(pid, signal.SIGSTOP)
        return True
    except OSError:
        return False


def go_on(pid):
    try:
        os.kill(pid, signal.SIGCONT)
        return True
    except OSError:
        return False


class Watcher:
    """Calls `short(level)` when programs have to wait for memory. The kernel
    wakes us (a PSI trigger); nothing is asked on a timer. Programs without
    privileges may only use windows of whole 2 seconds."""
    TRIGGERS = ((b"some 200000 2000000", SHORT), (b"full 200000 2000000", CRITICAL))

    def __init__(self, short, path=None):
        from gi.repository import GLib
        self.sources, self.files = [], []
        path = path or os.environ.get("MEMORY_PRESSURE_WATCH") or "/proc/pressure/memory"
        for words, level in self.TRIGGERS:
            try:
                fd = os.open(path, os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)
            except OSError:
                break                                       # a kernel without PSI
            try:
                os.write(fd, words + b"\0")
            except OSError:
                os.close(fd)
                break
            self.files.append(fd)
            self.sources.append(GLib.unix_fd_add_full(
                GLib.PRIORITY_DEFAULT, fd, GLib.IOCondition.PRI | GLib.IOCondition.ERR,
                lambda _fd, condition, l=level: self._event(condition, l, short)))

    @staticmethod
    def _event(condition, level, short):
        from gi.repository import GLib
        if condition & GLib.IOCondition.ERR:
            return False
        short(level)
        return True

    @property
    def works(self):
        return bool(self.files)

    def close(self):
        from gi.repository import GLib
        for source in self.sources:
            GLib.source_remove(source)
        for fd in self.files:
            os.close(fd)
        self.sources, self.files = [], []
