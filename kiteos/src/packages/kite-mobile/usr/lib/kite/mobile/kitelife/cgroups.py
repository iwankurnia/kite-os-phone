"""The kernel's side of an app: its systemd scope is a control group, a folder
in /sys/fs/cgroup. Writing 1 to its cgroup.freeze stops every process in it
(no processor time at all, memory kept), 0 lets them go on where they were.

Done straight on the file, not through systemd's FreezeUnit: these folders
belong to the user, one write takes microseconds against milliseconds for the
call, and anyone may undo it: the compositor's kite-rest plug-in, the client
module, the shell script kite-life. The kernel says so in cgroup.events, which
Watcher hears, so the state is never out of step. (systemd reads the same
file and knows, too.)

Only units under the user manager's app.slice are ever touched: not the
session, not the sound server, not the shell."""
import ctypes
import os
import re
import struct

ROOT = os.environ.get("KITE_CGROUP", "/sys/fs/cgroup")
PROC = os.environ.get("KITE_PROC", "/proc")
PAGE = os.sysconf("SC_PAGE_SIZE")


def app_slice(uid=None):
    uid = os.getuid() if uid is None else uid
    return "%s/user.slice/user-%d.slice/user@%d.service/app.slice" % (ROOT, uid, uid)


def read(path, default=""):
    try:
        with open(path) as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return default


def write(path, text):
    try:
        with open(path, "w") as f:
            f.write(text)
        return True
    except OSError:
        return False


def unescape(text):
    """systemd's \\x2d back to "-"."""
    return re.sub(r"\\x([0-9a-f]{2})", lambda m: chr(int(m.group(1), 16)), text)


def app_id(unit):
    """The application a unit runs, by the names desktops agree on
    (systemd.io/DESKTOP_ENVIRONMENTS), or None:
        app-kite-org.kiteos.Files-1234.scope      app-flatpak-org.x.Y-99.scope
        app-org.x.Y@autostart.service             dbus-:1.7-org.x.Y@0.service"""
    unit = os.path.basename(unit)
    if unit.endswith(".scope"):
        parts = unit[:-6].split("-")
        if parts[0] != "app" or len(parts) < 3:
            return None
        return unescape(parts[-2])
    if unit.endswith(".service"):
        name = unit[:-8].split("@")[0]
        m = re.match(r"^dbus-[^-]+-(.+)$", name)
        if m:
            return unescape(m.group(1))
        if name.startswith("app-"):
            return unescape(name.split("-")[-1])
    return None


def key_of_path(path, base):
    """The unit in the cgroup path PATH below BASE (the app slice): the part up
    to the first .scope or .service, None for anything outside."""
    if not path.startswith(base + "/"):
        return None
    done = []
    for part in path[len(base) + 1:].split("/"):
        done.append(part)
        if part.endswith((".scope", ".service")):
            return "/".join(done)
    return None


def key_of_pid(pid, base=None):
    base = base or app_slice()
    for line in read("%s/%d/cgroup" % (PROC, pid)).splitlines():
        if line.startswith("0::"):
            return key_of_path(ROOT + line[3:], base)
    return None


def units(base=None):
    """The keys of all units with processes of their own below BASE."""
    base, out = base or app_slice(), []

    def look(folder, prefix):
        try:
            names = sorted(e.name for e in os.scandir(folder) if e.is_dir(follow_symlinks=False))
        except OSError:
            return
        for name in names:
            if name.endswith((".scope", ".service")):
                out.append(prefix + name)
            elif name.endswith(".slice"):
                look(os.path.join(folder, name), prefix + name + "/")
    look(base, "")
    return out


def scope_pid(key):
    """The process a scope was made for: the number at the end of its name."""
    m = re.search(r"-(\d+)\.scope$", key)
    return int(m.group(1)) if m else None


def parent(pid):
    m = re.search(r"^PPid:\t(\d+)", read("%s/%d/status" % (PROC, pid)), re.M)
    return int(m.group(1)) if m else 0


SHELLS = ("sh", "dash", "bash")


def same_app(key, others):
    """Which of OTHERS is the same app as the scope KEY, or None. Programs made
    from Chromium (Brave, every Electron app) move their first process to a
    scope of their own, app-org.chromium.Chromium-PID.scope: the desktop's keeps
    those it had started before, or only the shell script that started it.
    Neither half can do without the other."""
    pid = scope_pid(key)
    if pid is None:
        return None
    for other in others:
        if other != key and scope_pid(other) == pid:
            return other
    above = parent(pid)
    if above > 1 and re.match(r"Name:\t(%s)\n" % "|".join(SHELLS), read("%s/%d/status" % (PROC, above))):
        return next((o for o in others if o != key and scope_pid(o) == above), None)
    return None


def terminal_scopes(pids, base=None):
    """The scopes that VTE makes for the shells of a terminal whose processes are
    PIDS: beside the terminal's own, so they are never paused, but what runs in
    them stands still once nobody reads what it prints."""
    base, out = base or app_slice(), []
    try:
        names = [n for n in os.listdir(base) if n.startswith("vte-spawn-") and n.endswith(".scope")]
    except OSError:
        return out
    for name in names:
        group = Group(name, base)
        if any(parent(p) in pids for p in group.pids()):
            out.append(group)
    return out


class Group:
    """One app's control groups: mostly a single unit's (same_app says when not)."""

    def __init__(self, key, base=None):
        self.base = base or app_slice()
        self.keys = [key]

    @property
    def paths(self):
        return [os.path.join(self.base, k) for k in self.keys]

    def there(self):
        return any(map(os.path.isdir, self.paths))

    def events(self):
        """populated: any of it; frozen: all of it."""
        out = {}
        for path in self.paths:
            for line in read(path + "/cgroup.events").splitlines():
                name, _, value = line.partition(" ")
                out.setdefault(name, []).append(value == "1")
        return {name: all(v) if name == "frozen" else any(v) for name, v in out.items()}

    def asked_to_freeze(self):
        """All of it: an app of which a part was let go is to go on."""
        states = [read(path + "/cgroup.freeze").strip() for path in self.paths]
        return "1" in states and "0" not in states

    def freeze(self):
        done = [write(path + "/cgroup.freeze", "1") for path in self.paths if os.path.isdir(path)]
        if done and all(done):
            return True
        self.thaw()
        return False

    def thaw(self):
        done = [write(path + "/cgroup.freeze", "0") for path in self.paths
                if read(path + "/cgroup.freeze").strip() == "1"]
        return bool(done) and all(done)

    def kill(self):
        """SIGKILL to every process, frozen or not, with no race against new ones."""
        return any([write(path + "/cgroup.kill", "1") for path in self.paths])

    def signal(self, number):
        for pid in self.pids():
            try:
                os.kill(pid, number)
            except OSError:
                pass

    def pids(self):
        out = []
        for path in self.paths:
            for folder, _dirs, _files in os.walk(path):
                out += [int(p) for p in read(folder + "/cgroup.procs").split()]
        return out

    def cpu_seconds(self):
        return sum(_number(r"^usage_usec (\d+)", path + "/cpu.stat") for path in self.paths) / 1e6

    def memory(self):
        """Bytes the app holds that nobody else does: its own pages in memory
        and what of them lies in the compressed swap. File pages are left out:
        the kernel drops them when it needs room."""
        own = 0
        for path in self.paths:
            stat = dict(line.split(" ", 1) for line in read(path + "/memory.stat").splitlines() if " " in line)
            swap = read(path + "/memory.swap.current").strip()
            own += sum(int(stat.get(name, 0)) for name in ("anon", "shmem", "kernel")) + (int(swap) if swap.isdigit() else 0)
        return own

    def oom_kills(self):
        return sum(_number(r"^oom_kill (\d+)", path + "/memory.events") for path in self.paths)


def _number(pattern, path):
    m = re.search(pattern, read(path), re.M)
    return int(m.group(1)) if m else 0


def thaw_all(base=None):
    """Let everything run. How many had been stopped."""
    count = 0
    for key in units(base):
        group = Group(key, base)
        if group.asked_to_freeze():
            count += group.thaw()
    return count


def meminfo():
    out = {}
    for line in read(PROC + "/meminfo").splitlines():
        name, _, rest = line.partition(":")
        value = rest.split()
        if value and value[0].isdigit():
            out[name] = int(value[0]) * 1024
    return out


# ------------------------------------------------------------------ watching --
IN_MODIFY, IN_CREATE, IN_DELETE, IN_ISDIR, IN_Q_OVERFLOW = 0x2, 0x100, 0x200, 0x40000000, 0x4000


class Watcher:
    """inotify, by hand: GLib's file monitor holds events back to merge them,
    and a thaw must be known at once. on_units(): units came or went;
    on_events(key): a unit's cgroup.events changed (frozen, populated)."""

    def __init__(self, base, on_units, on_events):
        self.base, self.on_units, self.on_events = base, on_units, on_events
        self.libc = ctypes.CDLL(None, use_errno=True)
        self.fd = self.libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
        if self.fd < 0:
            raise OSError(ctypes.get_errno(), "inotify")
        self.folders, self.files, self.wanted = {}, {}, {}
        self.watch_folder(base)

    def _add(self, path, mask):
        return self.libc.inotify_add_watch(self.fd, os.fsencode(path), mask)

    def watch_folder(self, folder):
        wd = self._add(folder, IN_CREATE | IN_DELETE)
        if wd >= 0:
            self.folders[wd] = folder

    def follow(self, key):
        if key in self.wanted:
            return
        wd = self._add(os.path.join(self.base, key, "cgroup.events"), IN_MODIFY)
        if wd >= 0:
            self.files[wd] = key
            self.wanted[key] = wd

    def forget(self, key):
        wd = self.wanted.pop(key, None)
        if wd is not None:
            self.files.pop(wd, None)
            self.libc.inotify_rm_watch(self.fd, wd)

    def ready(self):
        try:
            data = os.read(self.fd, 65536)
        except OSError:
            return
        changed, keys, at = False, [], 0
        while at + 16 <= len(data):
            wd, mask, _cookie, size = struct.unpack_from("iIII", data, at)
            at += 16 + size
            if mask & IN_Q_OVERFLOW:            # too much at once, some of it was dropped: look at all
                changed, keys = True, list(self.wanted)
            elif wd in self.folders and mask & IN_ISDIR:
                changed = True
            elif wd in self.files and mask & IN_MODIFY and self.files[wd] not in keys:
                keys.append(self.files[wd])
        for key in keys:
            self.on_events(key)
        if changed:
            self.on_units()

    def close(self):
        os.close(self.fd)
