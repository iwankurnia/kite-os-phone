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


class Group:
    """One unit's control group."""

    def __init__(self, key, base=None):
        self.key = key
        self.path = os.path.join(base or app_slice(), key)

    def there(self):
        return os.path.isdir(self.path)

    def events(self):
        out = {}
        for line in read(self.path + "/cgroup.events").splitlines():
            name, _, value = line.partition(" ")
            out[name] = value == "1"
        return out

    def asked_to_freeze(self):
        return read(self.path + "/cgroup.freeze").strip() == "1"

    def freeze(self):
        return write(self.path + "/cgroup.freeze", "1")

    def thaw(self):
        return write(self.path + "/cgroup.freeze", "0")

    def kill(self):
        """SIGKILL to every process, frozen or not, with no race against new ones."""
        return write(self.path + "/cgroup.kill", "1")

    def signal(self, number):
        for pid in self.pids():
            try:
                os.kill(pid, number)
            except OSError:
                pass

    def pids(self):
        out = []
        for folder, _dirs, _files in os.walk(self.path):
            out += [int(p) for p in read(folder + "/cgroup.procs").split()]
        return out

    def cpu_seconds(self):
        m = re.search(r"^usage_usec (\d+)", read(self.path + "/cpu.stat"), re.M)
        return int(m.group(1)) / 1e6 if m else 0.0

    def memory(self):
        """Bytes the app holds that nobody else does: its own pages in memory
        and what of them lies in the compressed swap. File pages are left out:
        the kernel drops them when it needs room."""
        stat = dict(line.split(" ", 1) for line in read(self.path + "/memory.stat").splitlines() if " " in line)
        own = sum(int(stat.get(name, 0)) for name in ("anon", "shmem", "kernel"))
        swap = read(self.path + "/memory.swap.current").strip()
        return own + (int(swap) if swap.isdigit() else 0)

    def oom_kills(self):
        m = re.search(r"^oom_kill (\d+)", read(self.path + "/memory.events"), re.M)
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
IN_MODIFY, IN_CREATE, IN_DELETE, IN_ISDIR, IN_IGNORED = 0x2, 0x100, 0x200, 0x40000000, 0x8000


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
            if wd in self.folders and mask & IN_ISDIR:
                changed = True
            elif wd in self.files and mask & IN_MODIFY and self.files[wd] not in keys:
                keys.append(self.files[wd])
        for key in keys:
            self.on_events(key)
        if changed:
            self.on_units()

    def close(self):
        os.close(self.fd)
