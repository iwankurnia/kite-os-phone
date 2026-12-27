"""Backup of the home folder (Settings > Backup): readable snapshots made
with rsync. No GTK, no D-Bus: the engine (/usr/lib/kite/kite-backup), the
shell's part (kiteshell/backup.py) and the Settings page all use this.

Owner's choice (2026-12-19): every backup is a dated folder on the chosen
drive that Files can open, "<drive>/KiteOS Backups/<host> <user>/2026-12-19
1030". Files that did not change are hard links to the same file in the
backup before (`rsync --link-dest`), so each backup costs only what changed.
On exFAT and FAT drives (no hard links) the drive keeps ONE copy, brought up
to date each time. Not encrypted. Caches and the Trash are left out
(/usr/share/kite/backup/excludes, plus your own ~/.config/kite/backup-exclude
when it is there).

A folder that App Centre moved to the external disk (kite-storage's
moved.tsv) is a link in the home: its files are copied from where they are,
to their place in the home, so that a backup gives them back on any computer.
Other links and file systems that lead out of the home are left out, and the
summary names them ("elsewhere").

A run writes into "<host> <user>/.in-progress" and renames it to the date
only when rsync finished, so a drive pulled out half way never leaves a
backup that looks complete; the next run carries on in .in-progress.

Files:
  ~/.config/kite/backup.json        the choice: uuid + subpath (a drive,
                                    found whatever its mount point), or
                                    folder (a place that is always there);
                                    label; auto
  ~/.local/state/kite/backup.json   what happened: last_ok, last_size,
                                    last_change, last_result, last_error ...
  $XDG_RUNTIME_DIR/kite/backup.lock         held by the run (its pid inside)
  $XDG_RUNTIME_DIR/kite/backup-progress     the run's progress (JSON), at
                                    most once a second, gone at the end
"""
import datetime
import errno
import fcntl
import json
import os
import pwd
import re
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time

TOP = "KiteOS Backups"
IN_PROGRESS = ".in-progress"
DAY = 86400
NAME_FORMAT = "%Y-%m-%d %H%M"
NAME_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2}) (\d{2})(\d{2})(?: \((\d+)\))?$")

# Exit statuses of `kite-backup run`
OK, FAILED, USAGE, RUNNING, NO_DESTINATION, STOPPED, REMOVED, NOT_DUE = 0, 1, 2, 3, 4, 5, 6, 7

# Filesystems, by what rsync can keep on them
UNIX_FS = {"ext2", "ext3", "ext4", "btrfs", "xfs", "f2fs", "jfs", "reiserfs", "nilfs2", "bcachefs", "zfs",
           "tmpfs", "nfs", "nfs4"}
NTFS_FS = {"ntfs", "ntfs3"}
FAT_FS = {"vfat", "fat", "msdos", "exfat", "fat12", "fat16", "fat32"}
NETWORK_FS = {"nfs", "nfs4", "cifs", "smb3", "smbfs", "fuse.sshfs", "fuse.rclone", "fuse.davfs2", "davfs", "9p",
              "ceph", "glusterfs", "fuse.glusterfs"}
NOT_A_PLACE = {"swap", "squashfs", "iso9660", "udf", "overlay", "erofs"}
SYSTEM_TARGETS = ("/", "/boot", "/boot/efi", "/efi", "/home", "/usr", "/var", "/tmp", "/srv", "/opt", "/root")


def env(name, default):
    return os.environ.get(name) or default


# ------------------------------------------------------------------ paths --
def config_path():
    return os.path.join(env("XDG_CONFIG_HOME", os.path.expanduser("~/.config")), "kite", "backup.json")


def own_excludes_path():
    return os.path.join(env("XDG_CONFIG_HOME", os.path.expanduser("~/.config")), "kite", "backup-exclude")


def state_path():
    return os.path.join(env("XDG_STATE_HOME", os.path.expanduser("~/.local/state")), "kite", "backup.json")


def runtime_dir():
    return os.path.join(env("XDG_RUNTIME_DIR", "/run/user/%d" % os.getuid()), "kite")


def lock_path():
    return os.path.join(runtime_dir(), "backup.lock")


def progress_path():
    return os.path.join(runtime_dir(), "backup-progress")


def excludes_path():
    return env("KITE_BACKUP_EXCLUDES", "/usr/share/kite/backup/excludes")


def moved_path():
    """kite-storage's list of the folders it moved to the external disk."""
    return os.path.join(env("KITE_STATE_DIR", "/var/lib/kite/storage"), "moved.tsv")


def power_path():
    return env("KITE_POWER_STATE", "/run/kite/power")


def owner_folder_name(host=None, user=None):
    """"<host> <user>": the folder for this computer and account."""
    host = host or socket.gethostname() or "computer"
    user = user or pwd.getpwuid(os.getuid()).pw_name
    return ("%s %s" % (host, user)).replace("/", "_")


def backup_root(dest, host=None, user=None):
    return os.path.join(dest, TOP, owner_folder_name(host, user))


# ------------------------------------------------------- the files we keep --
def _read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_json(path, data):
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".kite-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, sort_keys=True)
            f.write("\n")
        os.replace(tmp, path)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


CONFIG_DEFAULTS = {"uuid": "", "subpath": "", "folder": "", "mount": "", "label": "", "auto": True}


def read_config():
    data = dict(CONFIG_DEFAULTS)
    data.update({k: v for k, v in _read_json(config_path()).items() if k in CONFIG_DEFAULTS})
    data["auto"] = bool(data["auto"])
    for key in ("uuid", "subpath", "folder", "mount", "label"):
        data[key] = str(data[key] or "")
    return data


def write_config(**changes):
    data = read_config()
    data.update(changes)
    _write_json(config_path(), data)
    return data


def configured(config):
    return bool(config.get("uuid") or config.get("folder"))


def read_state():
    return _read_json(state_path())


def write_state(**changes):
    data = read_state()
    data.update(changes)
    _write_json(state_path(), data)
    return data


def power_mode():
    try:
        with open(power_path(), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


# ------------------------------------------------------------ filesystems --
def fs_family(fstype):
    """"unix" (owners, permissions, hard links), "ntfs" (hard links, no Unix
    owners or permissions), "fat" (neither: one copy) or "other"."""
    fstype = (fstype or "").lower()
    if fstype.startswith("fuse."):
        fstype = fstype[5:]
    if fstype in UNIX_FS:
        return "unix"
    if fstype in NTFS_FS or fstype == "ntfs-3g":
        return "ntfs"
    if fstype in FAT_FS or fstype == "exfat-fuse":
        return "fat"
    return "other"


def one_copy(family):
    """No hard links on the drive: it keeps one copy, updated each time."""
    return family == "fat"


def rsync_options(family, link_dest=None):
    """rsync's options for a destination of this family.

    unix: everything (-aHAX): owners where allowed, permissions, ACLs,
          extended attributes, hard links, symbolic links.
    ntfs: hard links and symbolic links, times; no Unix owners, groups or
          permissions (ntfs3 and ntfs-3g refuse or ignore them, and rsync
          would compare them when it decides what may be linked).
    fat:  files and times only; FAT keeps times to 2 s; symbolic links
          cannot be made, so they are skipped and counted (never followed:
          a link may point at the whole disk).
    other: as ntfs (cifs, sshfs ...).
    """
    common = ["--recursive", "--times", "--one-file-system", "--delete", "--delete-excluded",
              "--info=progress2,stats2", "--no-inc-recursive"]
    if family == "unix":
        opts = ["-aHAX"] + common
    elif family == "fat":
        opts = common + ["--modify-window=2", "--no-perms", "--no-owner", "--no-group"]
    else:
        opts = common + ["--links", "--hard-links", "--no-perms", "--no-owner", "--no-group"]
    if link_dest and not one_copy(family):
        opts.append("--link-dest=" + link_dest)
    return opts


# ----------------------------------------------------------------- mounts --
def read_mounts():
    """Every mount: [{target, source, fstype, uuid, label, options}]. ntfs-3g
    and exfat-fuse say "fuseblk": the device's own type comes from lsblk."""
    try:
        out = subprocess.run(["findmnt", "-J", "-l", "-o", "TARGET,SOURCE,FSTYPE,UUID,LABEL,OPTIONS"],
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             timeout=10).stdout
        found = json.loads(out.decode("utf-8", "replace") or "{}").get("filesystems") or []
    except (OSError, ValueError, subprocess.SubprocessError):
        return []
    mounts = []
    for m in found:
        mount = {key: (m.get(key) or "") for key in ("target", "source", "fstype", "uuid", "label", "options")}
        if mount["fstype"].startswith("fuseblk") and mount["source"].startswith("/dev/"):
            mount["fstype"] = _lsblk_type(mount["source"]) or mount["fstype"]
        mounts.append(mount)
    return mounts


def _lsblk_type(device):
    try:
        out = subprocess.run(["lsblk", "-ndo", "FSTYPE", device], stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=5).stdout
        return out.decode("utf-8", "replace").strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def mount_for_path(path, mounts):
    """The mount PATH is on: the longest mount point that holds it."""
    return _mount_of(os.path.realpath(path), mounts)


def _mount_of(path, mounts):
    """The same for a path without links, by its words alone: nothing is
    asked of a network drive that may not answer."""
    best = None
    for m in mounts:
        target = m["target"]
        if path == target or path.startswith(target.rstrip("/") + "/") or target == "/":
            if best is None or len(target) > len(best["target"]):
                best = m
    return best


def system_mount(mount):
    t = mount["target"]
    return t in SYSTEM_TARGETS or t.startswith("/boot/") or t.startswith("/run/live")


def candidate_drives(mounts, home=None):
    """Drives one could back up to: real devices, writable, not one of the
    system's own (/, /boot, /home ...) and not the one the home folder is on."""
    home_mount = mount_for_path(home or os.path.expanduser("~"), mounts)
    out, seen = [], set()
    for m in mounts:
        if not m["source"].startswith("/dev/") or m["fstype"] in NOT_A_PLACE or not m["uuid"]:
            continue
        if system_mount(m) or "ro" in m["options"].split(","):
            continue
        if home_mount is not None and m["source"] == home_mount["source"]:
            continue
        if m["uuid"] in seen:                  # the same filesystem mounted twice
            continue
        seen.add(m["uuid"])
        out.append(m)
    return out


def drive_label(mount):
    return mount.get("label") or os.path.basename(mount["target"].rstrip("/")) or mount["source"]


def choice_for_path(path, mounts, home=None):
    """What to remember for a chosen folder: by its filesystem's UUID and
    the path inside it when that filesystem is a drive of its own (found again
    wherever it is mounted next time), else the folder itself and, for a
    network folder, where it is mounted ("mount")."""
    path = os.path.realpath(path)
    mount = mount_for_path(path, mounts)
    drives = {m["uuid"] for m in candidate_drives(mounts, home)}
    if mount is not None and mount["uuid"] and mount["uuid"] in drives:
        sub = os.path.relpath(path, mount["target"])
        return {"uuid": mount["uuid"], "subpath": "" if sub == "." else sub, "folder": "", "mount": "",
                "label": drive_label(mount) if sub == "." else "%s (%s)" % (drive_label(mount), os.path.basename(path))}
    return {"uuid": "", "subpath": "", "folder": path, "mount": network_mount(path, mounts),
            "label": os.path.basename(path) or path}


def network_mount(path, mounts):
    """Where the network drive that PATH is on is mounted, "" for a folder on
    this computer. Its mount point stays there, an empty folder, when the
    network does not answer: a backup must not go into that."""
    mount = mount_for_path(path, mounts)
    return mount["target"] if mount is not None and mount["fstype"] in NETWORK_FS else ""


def find_destination(config, mounts):
    """Where the backups go now: {path, target, fstype, family, uuid}, or
    None when the drive is not plugged in (or nothing is chosen)."""
    if config.get("uuid"):
        for m in mounts:
            if m["uuid"] == config["uuid"] and m["target"] and os.path.isdir(m["target"]):
                return {"path": os.path.join(m["target"], config.get("subpath") or ""), "target": m["target"],
                        "fstype": m["fstype"], "family": fs_family(m["fstype"]), "uuid": m["uuid"]}
        return None
    folder = config.get("folder")
    if folder and config.get("mount") and network_mount(folder, mounts) != config["mount"]:
        return None                             # the network folder is not connected
    if folder and os.path.isdir(folder):
        m = mount_for_path(folder, mounts) or {"target": "/", "fstype": "", "uuid": ""}
        return {"path": folder, "target": m["target"], "fstype": m["fstype"], "family": fs_family(m["fstype"]),
                "uuid": m["uuid"]}
    return None


def place_key(config):
    """One name for the place that CONFIG backs up to."""
    return "|".join(str(config.get(key) or "") for key in ("uuid", "subpath", "mount", "folder")).rstrip("|")


def same_disk_as_home(dest, mounts, home=None):
    a = mount_for_path(dest["path"], mounts)
    b = mount_for_path(home or os.path.expanduser("~"), mounts)
    return a is not None and b is not None and a["source"] == b["source"]


# -------------------------------------------------------------- snapshots --
def snapshot_name(when):
    return when.strftime(NAME_FORMAT)


def parse_name(name):
    """The time a snapshot folder's name says, or None for any other name."""
    m = NAME_RE.match(name or "")
    if not m:
        return None
    try:
        return datetime.datetime(*(int(x) for x in m.groups()[:5]))
    except ValueError:
        return None


def unique_name(root, when):
    base = snapshot_name(when)
    name, n = base, 1
    while os.path.lexists(os.path.join(root, name)):
        n += 1
        name = "%s (%d)" % (base, n)
    return name


def list_snapshots(root):
    """[(datetime, name)] oldest first: real folders whose names are dates."""
    try:
        names = os.listdir(root)
    except OSError:
        return []
    out = []
    for name in names:
        when = parse_name(name)
        path = os.path.join(root, name)
        if when is not None and os.path.isdir(path) and not os.path.islink(path):
            m = NAME_RE.match(name)
            out.append((when, int(m.group(6) or 1), name))
    out.sort()
    return [(when, name) for when, _n, name in out]


# -------------------------------------------------------------- retention --
def keep_by_age(snapshots, now):
    """The names the age rules keep: every snapshot of the last 24 hours,
    the newest of each day for 14 days, of each week for 12 weeks, of each
    month after that; and always the newest. SNAPSHOTS: [(datetime, name)]."""
    if not snapshots:
        return set()
    ordered = sorted(snapshots)
    keep = {ordered[-1][1]}
    newest_in = {}
    for when, name in ordered:                    # later ones overwrite: the newest per bucket
        newest_in[("day", when.date())] = name
        newest_in[("week",) + tuple(when.isocalendar()[:2])] = name
        newest_in[("month", when.year, when.month)] = name
    for when, name in ordered:
        age = (now - when).total_seconds()
        if age < DAY:
            keep.add(name)
        elif age < 14 * DAY:
            if newest_in[("day", when.date())] == name:
                keep.add(name)
        elif age < 84 * DAY:
            if newest_in[("week",) + tuple(when.isocalendar()[:2])] == name:
                keep.add(name)
        elif newest_in[("month", when.year, when.month)] == name:
            keep.add(name)
    return keep


def low_space(free, total, last_change=0):
    """Under 10 % free, or less free than the last backup changed."""
    return total > 0 and (free < total * 0.10 or free < (last_change or 0))


def prune_plan(snapshots, now, free=None, total=None, last_change=0, one=False):
    """What to delete, in order: first what the age rules let go (oldest
    first), then, while space is short, the oldest that are left, never the
    newest. On a one-copy drive (ONE) everything but the newest goes.
    Space is re-measured by the caller after each deletion; this plan
    assumes nothing is freed, so its space part is the most it may take."""
    ordered = sorted(snapshots)
    if not ordered:
        return []
    if one:
        return [name for _w, name in ordered[:-1]]
    keep = keep_by_age(ordered, now)
    plan = [name for _w, name in ordered if name not in keep]
    if free is not None and total is not None and low_space(free, total, last_change):
        plan += [name for _w, name in ordered[:-1] if name in keep]
    return plan


def remove_tree(path):
    """Remove a snapshot; folders copied without write permission (a Go
    module cache, read-only trees) are made writable first."""
    def again(func, failed, _exc):
        parent = os.path.dirname(failed)
        for p in (parent, failed):
            try:
                st = os.lstat(p)
                if stat.S_ISDIR(st.st_mode):
                    os.chmod(p, st.st_mode | stat.S_IWUSR | stat.S_IXUSR | stat.S_IRUSR)
            except OSError:
                pass
        func(failed)
    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=again)
    else:                                           # pragma: no cover (Debian 13 has 3.13)
        shutil.rmtree(path, onerror=again)


def prune(root, now=None, last_change=0, one=False, statvfs=os.statvfs, remove=remove_tree):
    """Apply prune_plan to ROOT; only folders whose names are dates, inside
    ROOT, are ever deleted. Returns the names deleted."""
    now = now or datetime.datetime.now()
    real_root = os.path.realpath(root)
    snapshots = list_snapshots(root)

    def space():
        try:
            st = statvfs(root)
            return st.f_bavail * st.f_frsize, st.f_blocks * st.f_frsize
        except OSError:
            return None, None

    free, total = space()
    plan = prune_plan(snapshots, now, free, total, last_change, one)
    by_age = set(prune_plan(snapshots, now, one=one))
    deleted = []
    for name in plan:
        space_deletion = name not in by_age
        if space_deletion:                         # only while still short
            free, total = space()
            if free is None or not low_space(free, total, last_change):
                break
            if len(list_snapshots(root)) <= 1:
                break
        path = os.path.join(root, name)
        if parse_name(name) is None or os.path.dirname(os.path.realpath(path)) != real_root \
                or os.path.islink(path):
            continue
        remove(path)
        deleted.append(name)
        if space_deletion:
            # Unchanged files are hard links shared with the other backups,
            # so deleting one may free next to nothing; if it did, deleting
            # more would only lose history without making room (other data
            # fills the drive, or one large change): stop.
            after, total = space()
            if after is None or after - free < enough_freed(total):
                break
    return deleted


def enough_freed(total):
    """What a deletion must free for the next one to be worth it: 1 % of the
    drive, at most 1 GiB."""
    return min(1024 ** 3, max(1, (total or 0) // 100))


# ---------------------------------------------------------- when to run --
def due(state, now_ts=None):
    """The last good backup is more than a day old (or there is none)."""
    last = state.get("last_ok")
    now_ts = time.time() if now_ts is None else now_ts
    return not isinstance(last, (int, float)) or now_ts - last >= DAY or last > now_ts + 60


def should_run(config, state, power, present, running=False, now_ts=None):
    """(run?, why not) for an automatic backup."""
    if not configured(config):
        return False, "nothing chosen"
    if not config.get("auto", True):
        return False, "Automatically is off"
    if running:
        return False, "running"
    if not present:
        return False, "the drive is not here"
    if power == "saving":
        return False, "Battery saver"
    if not due(state, now_ts):
        return False, "not due"
    return True, ""


# --------------------------------------------------------- rsync output --
PROGRESS_RE = re.compile(r"^\s*([\d,.]+)\s+(\d{1,3})%")
STAT_RE = re.compile(r"^(Total file size|Total transferred file size):\s*([\d,.]+)")
NAMES_KEPT = 100                # of the files that could not be copied
VANISHED_RE = re.compile(r'^[a-z ]+ has vanished: "(.*)"$', re.DOTALL)
SKIP_RE = re.compile(r'^skipping non-regular file "')


def _number(text):
    return int(re.sub(r"[^\d]", "", text) or 0)


def parse_progress(line):
    """(bytes so far, percent) from an --info=progress2 line, else None."""
    m = PROGRESS_RE.match(line)
    if not m:
        return None
    return _number(m.group(1)), min(100, int(m.group(2)))


def parse_stats(lines):
    out = {"total": 0, "changed": 0}
    for line in lines:
        m = STAT_RE.match(line.strip())
        if m:
            out["total" if m.group(1) == "Total file size" else "changed"] = _number(m.group(2))
    return out


def _shown(name):
    """A name that can be shown and printed, whatever bytes are in it."""
    return name.encode("utf-8", "surrogateescape").decode("utf-8", "replace")


def _plain_names(raw):
    """A line of rsync's with the names as they are: in English it writes “é” as \\#303\\#251."""
    return re.sub(rb"\\#([0-3][0-7]{2})", lambda m: bytes([int(m.group(1), 8)]), raw).decode("utf-8", "surrogateescape")


def read_excludes(path):
    """The patterns of an exclude file: blank lines and # comments dropped."""
    out = []
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.rstrip("\n")
                if line.strip() and not line.lstrip().startswith("#"):
                    out.append(line)
    except OSError:
        pass
    return out


def exclude_args(home, dest_root, moved=()):
    """--exclude options: the system's list, your own, and the backup folder
    itself when it is inside the home folder or a folder MOVED out of it."""
    args = ["--exclude=" + p for p in read_excludes(excludes_path())]
    args += ["--exclude=" + p for p in read_excludes(own_excludes_path())]
    home = os.path.realpath(home)
    dest = os.path.realpath(dest_root)
    for m in moved:
        real = os.path.realpath(m.source)
        if inside(dest, real):
            dest = os.path.normpath(os.path.join(home, m.rel, os.path.relpath(dest, real)))
    if inside(dest, home):
        # Exactly the "KiteOS Backups" folder (every computer's backups in
        # it), anchored at the home folder: only that folder, never the
        # folder it sits in (a backup kept in ~/Documents/Backups must not
        # leave out the rest of ~/Documents).
        parent = os.path.dirname(dest)
        place = parent if parent != home and parent.startswith(home.rstrip("/") + "/") else dest
        rel = os.path.relpath(place, home)
        if rel not in (".", ""):
            args.append("--exclude=/%s/" % rsync_literal(rel))
    return args


# ------------------------------------------ what is not in the home itself --
def inside_any(places):
    """inside() for many paths and the same PLACES: a function of the path."""
    same, under = frozenset(p.rstrip("/") or "/" for p in places), tuple(p.rstrip("/") + "/" for p in places)
    return lambda path: path in same or path.startswith(under)


def inside(path, folder):
    """PATH is FOLDER or lies in it (by the words: no links are followed)."""
    return path == folder or path.startswith(folder.rstrip("/") + "/")


class Moved:
    """A folder of the home that App Centre moved to the external disk."""

    def __init__(self, rel, source, disk=None):
        self.rel = rel                  # its place in the home: "Videos", ".config/BraveSoftware"
        self.source = source            # where its files are
        self.there = os.path.isdir(source)
        self.disk = self.there or bool(disk) and os.path.isfile(os.path.join(disk, "kite", ".kite-storage"))   # the disk is there

    def argument(self, root=None, stage=None):
        """The folder for rsync --relative: what follows "/./" is its place
        in the backup. ROOT: an older backup to take it from instead. STAGE():
        a folder for a link of that name, where its place on the disk has
        another (its last slash: the folder the link leads to)."""
        if root or self.source.endswith("/" + self.rel):
            return "%s/./%s" % ((root or self.source[:-len(self.rel) - 1]).rstrip("/"), self.rel)
        link = os.path.join(stage(), self.rel)
        os.makedirs(os.path.dirname(link), exist_ok=True)
        os.symlink(self.source, link)
        return "%s/./%s/" % (stage(), self.rel)


def moved_folders(home):
    """([Moved], [path from HOME of one that cannot be found again]) from
    kite-storage's list: kind, package, user, the place in the home, the
    place on the disk. Only what is a link to that place now. Where a folder
    above it is a link itself (~/.config leads to ~/dotfiles/config), its place
    is the real one: rsync would write through that link, into the home. When
    that link leads out of the home the folder is not in the home at all; the
    link is named (links_out)."""
    found, lost = [], []
    try:
        with open(moved_path(), encoding="utf-8", errors="surrogateescape") as f:
            rows = [line.rstrip("\n").split("\t") for line in f]
    except OSError:
        return [], []
    home = home.rstrip("/")
    real_home = os.path.realpath(home)
    for row in rows:
        if len(row) != 5 or row[0] != "data" or not row[3].startswith(home + "/") or not os.path.islink(row[3]):
            continue
        place = os.path.join(os.path.realpath(os.path.dirname(row[3])), os.path.basename(row[3]))
        if not inside(place, real_home):
            continue
        rel, named = os.path.relpath(place, real_home), os.path.relpath(row[3], home)
        if rel in [m.rel for m in found] + lost:
            continue
        if os.readlink(row[3]) == row[4] and row[4].endswith("/" + named):
            # <disk>/kite/home/<user>/<named>
            disk = os.path.dirname(os.path.dirname(os.path.dirname(row[4][:-len(named) - 1])))
            found.append(Moved(rel, row[4], disk))
        elif not inside(link_target(row[3]), home):
            lost.append(rel)
    return found, lost


def link_target(path):
    """Where the link PATH leads, by its words."""
    return os.path.normpath(os.path.join(os.path.dirname(path), os.readlink(path)))


# What a link in the home may lead to without being anybody's files: the system's own
NOT_FILES = ("/usr", "/etc", "/lib", "/lib64", "/bin", "/sbin", "/opt", "/proc", "/sys", "/dev", "/tmp", "/var/tmp",
             "/nix", "/run", "/app", "/snap", "/var/lib/flatpak", "/var/lib/snapd")


# Where containers keep what people put in them (Podman's and Docker's own)
VOLUMES = (".local/share/containers/storage/volumes", ".local/share/docker/volumes")


class Tree:
    """What `find` saw in a folder, by its place in the home."""

    def __init__(self):
        self.dirs = []                  # every folder rsync will go into, the outer ones first
        self.links = {}                 # the symbolic links: {place: where they lead, by their words}
        self.whole = True               # `find` was there and came to its end
        self.volumes = []               # folders that are a file system of their own (a btrfs subvolume, a mount)


def plain_excludes():
    """The folders that both exclude lists leave out by their whole name."""
    return [p.strip("/") for p in read_excludes(excludes_path()) + read_excludes(own_excludes_path())
            if p.startswith("/") and p.endswith("/") and not re.search(r"[*?[\\]", p)]


def look_through(top, rel="", run=None, tree=None):
    """Walk TOP, the folder at REL in the home, without the folders that are
    left out by name: Tree. As rsync, not into other file systems. The disk
    reads nothing here that rsync does not read as well."""
    tree = tree or Tree()
    top = os.path.realpath(top)

    def literal(path):                          # for find's -path
        return re.sub(r"([\\*?[])", r"\\\1", path)
    argv = ["find", top, "-xdev"]
    skip = [p[len(rel) + 1:] if rel else p for p in plain_excludes() if not rel or p.startswith(rel + "/")]
    if skip:
        argv += ["("] + sum((["-o", "-path", literal(os.path.join(top, p))] for p in skip), [])[1:] + [")", "-prune", "-o"]
    argv += ["-type", "d", "-printf", "d%D\\0%P\\0\\0", "-o", "-type", "l", "-printf", "l\\0%P\\0%l\\0"]
    out = (run or _output)(gentle(argv)).split(b"\0")
    tree.whole = tree.whole and out[0][:1] == b"d"          # (TOP itself comes first)
    device = None
    for n in range(0, len(out) - 2, 3):
        what, name, to = out[n].decode("ascii", "replace"), os.fsdecode(out[n + 1]), os.fsdecode(out[n + 2])
        place = os.path.join(rel, name) if name else rel
        if what == "l":
            tree.links[place] = os.path.normpath(os.path.join(top, os.path.dirname(name), to))
        elif not name:
            device = what
        elif what != device:
            tree.volumes.append(place)
        else:
            tree.dirs.append(place)
    return tree


def _output(argv):
    try:
        return subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout
    except OSError:
        return b""


def links_out(home, links, moved=()):
    """Of LINKS ({place: where}) those that lead out of the home and of the
    folders MOVED out of it: {place: where}. One deeper in the home only if
    there is something, or where drives come and go: programs keep many that
    were never anybody's files (a lock, Wine's drive Z:)."""
    out = {}
    homes = {home.rstrip("/"), os.path.realpath(home)} | {m.source for m in moved}
    at_home, systems, volume, drives = (inside_any(p) for p in (homes, NOT_FILES, VOLUMES, DRIVES))
    for name, to in sorted(links.items()):
        if at_home(to) or systems(to) and not inside(to, "/run/media"):
            continue
        if "/" in name and (any(inside(h, to) for h in homes) or "/dosdevices/" in name or volume(name) or
                            not (drives(to) or os.path.exists(to))):
            continue
        out[name] = to
    return out


DRIVES = ("/media", "/mnt", "/run/media")


def drives_place(path):
    """PATH is where drives come and go."""
    return any(inside(path, place) for place in DRIVES)


def on_other_drive(path, home, mounts):
    """PATH is on another file system than the home, or where drives come and go."""
    if drives_place(path):
        return True
    a, b = _mount_of(path, mounts), _mount_of(os.path.realpath(home), mounts)
    return a is not None and b is not None and a["source"] != b["source"]


def mounts_in(home, mounts):
    """The other file systems mounted in the home: disks, network folders,
    FUSE. --one-file-system passes over them. (The home's own mounted a
    second time is copied like any folder; btrfs gives each subvolume a
    number of its own, so there it is passed over too.)"""
    home = os.path.realpath(home)
    own = _mount_of(home, mounts)
    device = (own["source"] if own else "").split("[")[0]
    out = []
    for m in mounts:
        if m["target"] == home or not inside(m["target"], home):
            continue
        if device and m["source"].split("[")[0] == device and m["fstype"] != "btrfs":
            continue
        out.append(os.path.relpath(m["target"], home))
    return [rel for rel in dict.fromkeys(out) if not any(rel != o and inside(rel, o) for o in out)]


def not_excluded(folders, links, excludes, stop=lambda: False):
    """The paths of FOLDERS and LINKS (from the home) that EXCLUDES let
    through, as rsync itself reads them: it copies a tree of empty ones.
    Nothing when STOP() says so meanwhile."""
    if not folders and not links:
        return set()
    try:
        with tempfile.TemporaryDirectory(prefix="kite-backup-") as tmp:
            here, there = os.path.join(tmp, "a"), os.path.join(tmp, "b")
            os.mkdir(here)
            for rel in folders:
                os.makedirs(os.path.join(here, rel), exist_ok=True)
            for rel in links:
                if stop():
                    return set()
                os.makedirs(os.path.dirname(os.path.join(here, rel)), exist_ok=True)
                os.symlink("nowhere", os.path.join(here, rel))
            subprocess.run([env("KITE_BACKUP_RSYNC", "rsync"), "-rl"] + excludes + [here + "/", there + "/"],
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=60)
            return {rel for rel in list(folders) + list(links) if os.path.lexists(os.path.join(there, rel))}
    except (OSError, subprocess.SubprocessError):
        return set(folders) | set(links)


TURNED_MOST = 200


def turned_real(dirs, newest):
    """Of the folders DIRS (outer ones first) those that were links in the
    backup NEWEST: compared with what the link leads to, rsync would join the
    backup to files in use there."""
    out = []
    for rel in dirs if newest else ():
        if out and inside(rel, out[-1]):            # (what is in a folder comes right after it)
            continue
        if os.path.islink(os.path.join(newest, rel)):
            out.append(rel)
            if len(out) > TURNED_MOST:              # (the caller does without the older backup then)
                break
    return out


def link_on_the_way(root, rel):
    """REL or a folder it is in is a link in the backup ROOT (made before
    2026-12-26, when a moved folder went in as the link)."""
    parts = rel.split("/")
    return any(os.path.islink(os.path.join(root, *parts[:n + 1])) for n in range(len(parts)))


def closed_volumes(home, stop=lambda: False):
    """What rsync could not read in the containers' volumes: [path from HOME].
    A database in a container keeps its files under an account number of its
    own, closed to everyone else. rsync takes one unreadable folder for a
    fault of the disk and then takes nothing away that was deleted since,
    anywhere; so these are left out by name, and said."""
    found = []
    for tree in VOLUMES:
        top = os.path.join(home, tree)
        if not os.path.isdir(top) or os.path.islink(top):
            continue
        for folder, dirs, files in os.walk(top, onerror=lambda e: found.append(e.filename)):
            if stop():
                return []
            for name in list(dirs):
                path = os.path.join(folder, name)
                if not os.path.islink(path) and not os.access(path, os.R_OK | os.X_OK):
                    dirs.remove(name)
                    found.append(path)
            for name in files:
                path = os.path.join(folder, name)
                try:
                    if stat.S_ISREG(os.lstat(path).st_mode) and not os.access(path, os.R_OK):
                        found.append(path)
                except OSError:
                    pass                        # gone meanwhile
    return [os.path.relpath(path, home) for path in dict.fromkeys(found)]


def volume_name(path):
    """The volume a path of closed_volumes() is in: "pg"."""
    parts = path.split("volumes/", 1)
    return parts[1].split("/", 1)[0] if len(parts) == 2 else os.path.basename(path)


def rsync_literal(path):
    """PATH with rsync's wildcard characters taken literally (without one of
    them in the path a backslash is an ordinary character to rsync)."""
    if not re.search(r"[*?[]", path):
        return path
    for ch in ("\\", "[", "*", "?"):
        path = path.replace(ch, "\\" + ch)
    return path


def human_error(code, stderr_lines, removed=False):
    text = "\n".join(stderr_lines[-20:])
    if removed:
        return "The drive was removed before the backup finished. It carries on next time."
    if "No space left on device" in text or code == errno.ENOSPC:
        return "The drive is full."
    if "Read-only file system" in text:
        return "The drive can only be read (it may need checking)."
    if "Permission denied" in text and code not in (23, 24):
        return "KiteOS may not write to that place."
    last = stderr_lines[-1].strip() if stderr_lines else ""
    return "rsync stopped (error %d)%s" % (code, ": " + last if last else ".")


# ------------------------------------------------------------------- lock --
class Lock:
    """Only one backup at a time: an flock on the runtime lock file, held
    for the life of the run, with its pid inside."""

    def __init__(self, path=None):
        self.path = path or lock_path()
        self.fd = None

    def acquire(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(fd)
            return False
        os.ftruncate(fd, 0)
        os.write(fd, b"%d\n" % os.getpid())
        self.fd = fd
        return True

    def release(self):
        if self.fd is not None:
            try:
                os.ftruncate(self.fd, 0)
            except OSError:
                pass
            os.close(self.fd)
            self.fd = None


def running_pid(path=None):
    """The pid of the backup that runs now, or 0."""
    path = path or lock_path()
    try:
        fd = os.open(path, os.O_RDWR | os.O_CLOEXEC)
    except OSError:
        return 0
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(fd, fcntl.LOCK_UN)
            return 0                                # nobody holds it
        except OSError:
            pass
        text = os.pread(fd, 32, 0).decode("ascii", "replace").strip()
        return int(text) if text.isdigit() else 0
    finally:
        os.close(fd)


def stop():
    """Ask the running backup to stop; True when there was one."""
    pid = running_pid()
    if not pid:
        return False
    try:
        os.kill(pid, signal.SIGTERM)
        return True
    except OSError:
        return False


# ------------------------------------------------------------------ status --
def read_progress():
    data = _read_json(progress_path())
    return data or None


def status(mounts=None):
    """Everything the Settings page shows, as one dict (also `kite-backup
    status`, as JSON)."""
    config = read_config()
    state = read_state()
    mounts = read_mounts() if mounts is None else mounts
    dest = find_destination(config, mounts) if configured(config) else None
    pid = running_pid()
    out = {"config": config, "state": state, "configured": configured(config), "present": dest is not None,
           "running": bool(pid), "progress": read_progress() if pid else None, "destination": dest,
           "one_copy": bool(dest and one_copy(dest["family"])), "same_disk": False, "snapshots": []}
    if dest is not None:
        out["same_disk"] = same_disk_as_home(dest, mounts)
        root = backup_root(dest["path"])
        out["root"] = root
        out["snapshots"] = [{"name": name, "path": os.path.join(root, name), "time": when.timestamp()}
                            for when, name in reversed(list_snapshots(root))]
    return out


# ------------------------------------------------------------------ words --
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")


def format_size(n):
    """Bytes as people read them: 942 B, 1.5 KB, 12 MB, 3.4 GB."""
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            if unit == "B":
                return "%d B" % n
            return ("%.1f %s" % (n, unit)) if n < 10 else ("%d %s" % (round(n), unit))
        n /= 1000.0
    return "%d TB" % n


def _clock(when):
    """"14:05", or "2:05 pm" as the taskbar shows it (/usr/lib/kite/ui/kitetime.py)."""
    ui = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))), "ui")
    if ui not in sys.path:
        sys.path.append(ui)
    import kitetime
    return kitetime.clock(when)


def when_words(when, now=None):
    """"today at 10:30", "yesterday at 09:05", "15 December at 14:00",
    "15 December 2025 at 14:00". WHEN: a datetime or Unix time."""
    if isinstance(when, (int, float)):
        when = datetime.datetime.fromtimestamp(when)
    now = now or datetime.datetime.now()
    clock = _clock(when)
    days = (now.date() - when.date()).days
    if days == 0:
        return "today at %s" % clock
    if days == 1:
        return "yesterday at %s" % clock
    day = "%d %s" % (when.day, MONTHS[when.month - 1])
    if when.year != now.year:
        day += " %d" % when.year
    return "%s at %s" % (day, clock)


def problem_words(state):
    """"3 files or folders could not be copied (data, a.txt and 1 more)."""
    n = state.get("problems") or 0
    names = [str(x) for x in state.get("problem_names") or []][:2]
    more = n - len(names)
    which = ", ".join("“%s”" % x for x in names) + (" and %d more" % more if names and more > 0 else "")
    return "%d file%s or folder%s could not be copied%s." % (n, "" if n == 1 else "s", "" if n == 1 else "s",
                                                             " (%s)" % which if which else "")


def _names(names):
    """"“Pictures”", "“Pictures” and “Work”", "“A”, “B” and 3 more"."""
    shown = ["“%s”" % _shown(n) for n in names]
    if len(shown) > 3:
        shown = shown[:2] + ["%d more" % (len(shown) - 2)]
    return shown[0] if len(shown) == 1 else "%s and %s" % (", ".join(shown[:-1]), shown[-1])


class Note:
    """One thing the last backup says: its WORDS, whether something is LOST when the computer is
    (not in the backup, and nobody chose that), and all the NAMES it is about."""

    def __init__(self, words, lost=False, names=()):
        self.words, self.lost, self.names = words, lost, [_shown(str(n)) for n in names]


# STATE["elsewhere"]: {key: [paths from the home]}, in the order it is told: what is lost first.
# (key, lost?, the words for one, the words for several; {copied}: when it was)
ELSEWHERE = (
    ("gone", True, "is missing from the external disk and is not in this backup",
     "are missing from the external disk and are not in this backup"),
    ("gonepart", True, "is missing from the external disk, and only a part of it is in this backup",
     "are missing from the external disk, and only a part of them is in this backup"),
    ("off", True, "is on the external disk, which was not connected, and is not in this backup",
     "are on the external disk, which was not connected, and are not in this backup"),
    ("part", True, "is on the external disk, which was not connected, and only a part of it is in this backup",
     "are on the external disk, which was not connected, and only a part of them is in this backup"),
    ("gonebefore", True, "is missing from the external disk: this backup has it as it was before{copied}",
     "are missing from the external disk: this backup has them as they were before{copied}"),
    ("before", False, "is on the external disk, which was not connected: this backup has it as it was before{copied}",
     "are on the external disk, which was not connected: this backup has them as they were before{copied}"),
    ("out", False, "is on another drive and is not in this backup", "are on other drives and are not in this backup"),
    ("volume", False, "is kept apart from the rest of your home folder on the disk and is not in this backup",
     "are kept apart from the rest of your home folder on the disk and are not in this backup"),
    ("link", False, "leads to a place outside your home folder and is not in this backup",
     "lead to places outside your home folder and are not in this backup"),
    ("same", False, "is kept on the same drive as this backup: if that drive fails, both are lost",
     "are kept on the same drive as this backup: if that drive fails, both are lost"),
)


def elsewhere_notes(state):
    """[Note] about folders that are not in the home itself. STATE["whole"]: when each folder on
    the external disk was last copied to this drive without a fault."""
    said = state.get("elsewhere")
    lists = {key: [str(n) for n in value] for key, value in said.items() if isinstance(value, list) and value} \
        if isinstance(said, dict) else {}
    whole = state.get("whole") if isinstance(state.get("whole"), dict) else {}
    out = []
    for key, lost, one, many in ELSEWHERE:
        names = lists.get(key)
        if names:
            dates = [whole[n] for n in names if isinstance(whole.get(n), (int, float))]
            copied = " (copied %s)" % when_words(min(dates)) if dates else ""
            out.append(Note("%s %s." % (_names(names), (one if len(names) == 1 else many).replace("{copied}", copied)), lost, names))
    return out


def elsewhere_words(state):
    return [n.words for n in elsewhere_notes(state)]


def vanished_words(state):
    """["3 files were gone before they could be copied."], or []: no fault, programs do that all day."""
    n = state.get("vanished")
    if not isinstance(n, int) or n < 1:
        return []
    return ["1 file was gone before it could be copied." if n == 1 else "%d files were gone before they could be copied." % n]


def everything(state):
    """All that is in the home is in the last backup, as it was then."""
    said = state.get("elsewhere")
    return not (state.get("problems") or state.get("vanished") or state.get("skipped_links")) and \
        not (isinstance(said, dict) and any(said[key] for key in said if key != "same"))


def notes(state):
    """Everything the last backup has to say, [Note]: what is lost first."""
    if state.get("last_result") != "ok":
        return []
    out = [Note(problem_words(state), True, state.get("problem_names") or [])] if state.get("problems") else []
    out += elsewhere_notes(state) + [Note(words) for words in vanished_words(state)]
    if state.get("skipped_links"):
        n = state["skipped_links"]
        out.append(Note("%d shortcut%s (symbolic link%s) left out: this drive cannot keep them."
                        % (n, "" if n == 1 else "s", "" if n == 1 else "s")))
    return sorted(out, key=lambda note: not note.lost)


def report(info, now=None):
    """(headline, a line, [Note]) for the top of Settings > Backup."""
    state = info.get("state") or {}
    if info.get("running"):
        p = info.get("progress") or {}
        if p.get("phase") == "copying":
            return ("Backing up… %d %%" % int(p.get("percent") or 0),
                    "%s copied. You can keep working." % format_size(p.get("bytes") or 0), [])
        if p.get("phase") == "cleaning":
            return "Backing up… finishing", "Old backups are thinned out.", []
        return "Backing up…", "Looking at what changed since the last backup.", []
    if not info.get("configured"):
        return "Not set up", "Choose a drive or folder to back up your home folder to.", []
    last = state.get("last_ok")
    head = ("Last backup: %s (%s)" % (when_words(last, now), format_size(state.get("last_size") or 0))
            if isinstance(last, (int, float)) else "No backup yet")
    if state.get("last_result") in ("failed", "removed", "stopped") and (state.get("last_attempt") or 0) >= (last or 0):
        return head, state.get("last_error") or "The last backup did not finish.", []
    line = ""
    if not info.get("present"):
        line = ("Plug in %s to back up." if (info.get("config") or {}).get("uuid") else
                "Connect to %s to back up.") % ((info.get("config") or {}).get("label") or "the drive")
    elif isinstance(last, (int, float)) and not due(state):
        line = "Your files are backed up." if everything(state) else "Everything else is backed up."
    return head, line, notes(state)


def summary(info, now=None):
    """(headline, all the rest in one line)."""
    head, line, said = report(info, now)
    words = [note.words for note in said]
    return head, " ".join(filter(None, [line] + words if line.startswith("Your files are") else words + [line]))


# --------------------------------------------------------------------- run --
class Run:
    """One backup. Lines on OUT for the shell (one per event):
        start <family> <destination path>
        progress <percent> <bytes>
        done <total bytes> <changed bytes> <skipped links> <snapshot name>
        failed <exit status> <words>
    """

    def __init__(self, source=None, out=None, now=None, mounts=None):
        self.source = source or os.path.expanduser("~")
        self.out = out if out is not None else sys.stdout
        self.now = now
        self.mounts = mounts
        self.proc = None
        self.problems = self.skipped = 0
        self.problem_names = []
        self.gone = 0
        self.vanished = []                      # (the first 5,000 of them)  what was there when rsync looked and gone when it came to copy it
        self.stage = None
        self.stopping = False
        self.last_progress = 0.0
        self.progress = {}

    def emit(self, *words):
        if self.out is None:
            return
        try:
            self.out.write(" ".join(str(w) for w in words) + "\n")
            self.out.flush()
        except (OSError, ValueError):
            self.out = None                     # the reader went away (the shell restarted): carry on

    def on_term(self, _sig, _frame):
        self.stopping = True
        if self.proc is not None and self.proc.poll() is None:
            try:
                os.killpg(self.proc.pid, signal.SIGTERM)
            except OSError:
                pass

    def write_progress(self, force=False, **changes):
        """Note the progress; the file (and a progress line) at most once a
        second. True when they were written."""
        self.progress.update(changes)
        t = time.monotonic()
        if not force and t - self.last_progress < 1.0:
            return False
        self.last_progress = t
        try:
            _write_json(progress_path(), self.progress)
        except OSError:
            pass
        return True

    def fail(self, status, words, **state):
        write_state(last_result={STOPPED: "stopped", REMOVED: "removed"}.get(status, "failed"),
                    last_error=words, last_attempt=time.time(), **state)
        self.emit("failed", status, words)
        return status

    def __call__(self, auto=False):
        lock = Lock()
        if not lock.acquire():
            self.emit("failed", RUNNING, "A backup is already running.")
            return RUNNING
        old = {s: signal.signal(s, self.on_term) for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)}
        try:
            return self.run(auto)
        finally:
            for s, handler in old.items():
                signal.signal(s, handler)
            if self.stage:
                shutil.rmtree(self.stage, ignore_errors=True)       # (links alone: none is followed)
            try:
                os.remove(progress_path())
            except OSError:
                pass
            lock.release()

    def stage_folder(self):
        if self.stage is None:
            self.stage = tempfile.mkdtemp(prefix="kite-backup-")
        return self.stage

    def look(self, argv):
        """What a program prints, ended when the backup is stopped."""
        try:
            self.proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                         start_new_session=True, preexec_fn=_die_with_parent)
        except OSError:
            return b""
        if self.stopping:
            self.on_term(None, None)
        out = self.proc.communicate()[0]
        return out if self.proc.returncode >= 0 else b""        # (1: a folder it may not read, nor may rsync)

    def not_whole(self, folder):
        """Did something of the moved FOLDER escape: gone when rsync came to
        it, but there again now, or gone with the folder it was in (renamed)?"""
        tops = [folder.source] + ([os.path.join(self.stage, folder.rel)] if self.stage else [])
        return not os.path.isdir(folder.source) or self.gone > len(self.vanished) or any(
            inside(path, top) and (os.path.lexists(path) or not os.path.isdir(os.path.dirname(path)))
            for path in self.vanished for top in tops)

    def run(self, auto):
        config = read_config()
        if not configured(config):
            self.emit("failed", NO_DESTINATION, "No drive or folder is chosen.")
            return NO_DESTINATION
        mounts = read_mounts() if self.mounts is None else self.mounts
        dest = find_destination(config, mounts)
        state = read_state()
        if auto:
            go, why = should_run(config, state, power_mode(), dest is not None)
            if not go:
                self.emit("skipped", why)
                return NOT_DUE
        if dest is None:
            return self.fail(NO_DESTINATION, "%s is not %s." % (
                config.get("label") or "The drive", "plugged in" if config.get("uuid") else "connected"))
        if not config.get("uuid") and not config.get("mount"):
            mount = network_mount(dest["path"], mounts)     # chosen before KiteOS remembered this
            if mount:
                config = write_config(mount=mount)
        family = dest["family"]
        root = backup_root(dest["path"])
        work = os.path.join(root, IN_PROGRESS)
        try:
            os.makedirs(root, exist_ok=True)
        except PermissionError:                     # KiteOS's external disk, for one: its top is the system's
            return self.fail(FAILED, "KiteOS may not write in “%s”. Choose a folder of your own on that drive "
                             "instead." % (config.get("label") or dest["path"]))
        except OSError as e:
            return self.fail(FAILED, "The backup folder could not be made: %s." % e.strerror)
        if not one_copy(family):
            try:                                    # room first, when the drive is short of it
                prune(root, now=self.now or datetime.datetime.now(), last_change=state.get("last_change") or 0)
            except OSError as e:
                print("kite-backup: prune: %s" % e, file=sys.stderr)
        snapshots = list_snapshots(root)
        newest = os.path.join(root, snapshots[-1][1]) if snapshots else None
        if one_copy(family) and newest and not os.path.isdir(work):
            os.rename(newest, work)                 # one copy: brought up to date in place
            newest = None
        os.makedirs(work, exist_ok=True)
        when = self.now or datetime.datetime.now()
        started = time.time()
        self.write_progress(force=True, pid=os.getpid(), started=started, percent=0, bytes=0,
                            label=config.get("label") or "", phase="scanning")
        self.emit("start", family, dest["path"])
        closed = closed_volumes(self.source, lambda: self.stopping)
        # which folder of the external disk is whole there, and since when: each drive, and each folder on it, has a copy of its own
        drives = state.get("whole_on") if isinstance(state.get("whole_on"), dict) else {}
        drives, drive = dict(drives), place_key(config)
        whole = dict(drives[drive]) if isinstance(drives.get(drive), dict) else {}
        moved, elsewhere, excludes = self.look_elsewhere(mounts, root, newest, dest, whole)
        # In a backup from before 2026-12-26 a moved folder is the link: to compare with "the same file
        # there" would be to compare with the file itself, and on the same drive to link to it. The first
        # time such a folder is copied on its own, without the older backup.
        first = [(m, folder) for m, folder in moved if folder is not None and newest
                 and link_on_the_way(newest, m.rel)]
        # The same for a folder, however deep, that was a link when the last backup was made.
        turned = turned_real(self.tree.dirs, newest)
        many, turned = len(turned) > TURNED_MOST, [rel for rel in turned if not any(inside(rel, m.rel) for m, _folder in first)]
        if many or not self.tree.whole:        # (or nobody knows: no older backup to compare with is safe too)
            newest, turned = None, []
        for rel in turned:
            within = next((folder for m, folder in moved if folder is not None and inside(rel, m.rel)), None)
            first.append((None, (within.split("/./", 1)[0] if within else self.source.rstrip("/")) + "/./" + rel))
        sources = [folder for m, folder in moved if folder is not None and (m, folder) not in first]

        def leave(paths):                       # not sent; a copy from a time when it could be read stays
            return [o + rsync_literal(path) for path in paths for o in ("--exclude=/", "--filter=P /")]
        keep = leave(closed + [m.rel for m, folder in moved if folder not in sources] +
                     [folder.split("/./", 1)[1] for m, folder in first if m is None])
        rsync = [env("KITE_BACKUP_RSYNC", "rsync")]
        extra = excludes + os.environ.get("KITE_BACKUP_RSYNC_EXTRA", "").split()     # tests: --bwlimit
        argv = rsync + rsync_options(family, newest)
        if sources:
            # A moved folder comes from the disk, under its place in the home. rsync keeps the folder
            # where another source has something else of that name: here, the home's link.
            argv += ["--relative", "--no-implied-dirs"] + keep + extra + [self.source.rstrip("/") + "/./"] + sources
        else:
            argv += keep + extra + [self.source.rstrip("/") + "/"]
        if one_copy(family):                    # it is changed in place: not whole from here on, if this run is stopped
            drives[drive] = {rel: at for rel, at in whole.items() if rel not in {m.rel for m, folder in moved if m.there and folder is not None}}
            write_state(whole=drives[drive], whole_on=drives)
        code, lines, errors = self.rsync(gentle(argv + [work + "/"]))
        stats = parse_stats(lines)
        skipped = self.skipped
        if first and code in (0, 23, 24) and not self.stopping:
            problems, names, partly = self.problems, self.problem_names, code       # (vanished: added up)
            code, lines, errors = self.rsync(gentle(
                rsync + rsync_options(family) + ["--relative", "--no-implied-dirs"] + leave(closed) + extra +
                [folder for _m, folder in first] + [work + "/"]))
            code = partly if code in (0, 24) and partly else code
            self.problems, self.problem_names = self.problems + problems, names + self.problem_names
            stats = {key: n + parse_stats(lines)[key] for key, n in stats.items()}
        if self.stopping:
            return self.fail(STOPPED, "Stopped. It carries on from where it stopped next time.")
        if code not in (0, 23, 24):
            removed = not os.path.isdir(dest["target"]) or find_destination(config, read_mounts()
                                                                            if self.mounts is None else mounts) is None
            if not removed:
                try:
                    os.stat(work)
                except OSError:
                    removed = True
            return self.fail(REMOVED if removed else FAILED, human_error(code, errors, removed))
        for m, folder in moved:                 # (a part of it, by a run that was stopped, is no copy)
            if m.there and folder is not None:
                whole.pop(m.rel, None)
                if code in (0, 24) and not self.problems and not self.not_whole(m):
                    whole[m.rel] = time.time()
        whole = drives[drive] = {rel: at for rel, at in whole.items() if rel in {m.rel for m, _folder in moved}}
        name = unique_name(root, when)
        try:
            os.rename(work, os.path.join(root, name))
            os.utime(os.path.join(root, name))
        except OSError as e:
            return self.fail(FAILED, "The backup could not be finished: %s." % e.strerror)
        self.write_progress(force=True, phase="cleaning", percent=100)
        try:
            prune(root, now=when, last_change=stats["changed"], one=one_copy(family))
        except OSError as e:
            print("kite-backup: prune: %s" % e, file=sys.stderr)
        write_state(last_ok=time.time(), last_snapshot=name, last_size=stats["total"],
                    last_change=stats["changed"], last_result="ok", last_error="",
                    last_attempt=started, last_seconds=round(time.time() - started), elsewhere=elsewhere, whole=whole, whole_on=drives,
                    skipped_links=skipped if one_copy(family) else 0,
                    problems=len(closed) + (max(1, self.problems) if code == 23 else 0),
                    problem_names=(list(dict.fromkeys(volume_name(p) for p in closed)) +
                                   (self.problem_names if code == 23 else []))[:NAMES_KEPT], vanished=self.gone,
                    label=config.get("label") or "")
        self.emit("done", stats["total"], stats["changed"], skipped, name)
        return OK

    def look_elsewhere(self, mounts, root, newest, dest, whole=()):
        """What is in the home by name only: ([(Moved, rsync's argument for
        it, or None: left as it is)], what to tell the person, the excludes)."""
        moved, lost = moved_folders(self.source)
        excludes = exclude_args(self.source, root, moved)
        self.tree = look_through(self.source, run=self.look)
        for m in moved:
            if m.there:
                look_through(m.source, m.rel, self.look, self.tree)
        links = {n: to for n, to in links_out(self.source, self.tree.links, moved).items() if n not in {m.rel for m in moved}}
        links.update({rel: link_target(os.path.join(self.source, rel)) for rel in lost})
        mounted = mounts_in(self.source, mounts)
        volumes = [rel for rel in self.tree.volumes if not any(inside(rel, m) for m in mounted)]
        wanted = not_excluded([m.rel for m in moved] + mounted + volumes, list(links), excludes, lambda: self.stopping)
        other = {n for n, to in links.items() if on_other_drive(to, self.source, mounts)}
        out = {"out": [n for n in list(links) + mounted if n in wanted and (n in other or n not in links)],
               "link": [n for n in links if n in wanted and n not in other], "volume": [n for n in volumes if n in wanted],
               "off": [], "part": [], "before": [], "gone": [], "gonepart": [], "gonebefore": [], "same": []}
        use = []
        for m in moved:
            if m.rel not in wanted:             # a cache: not in a backup wherever it is
                continue
            if m.there:
                use.append((m, m.argument(stage=self.stage_folder)))
                on = mount_for_path(m.source, mounts)
                if on is not None and on["source"] == (mount_for_path(dest["path"], mounts) or {}).get("source"):
                    out["same"].append(m.rel)
            elif newest and os.path.isdir(os.path.join(newest, m.rel)) and not link_on_the_way(newest, m.rel):
                use.append((m, m.argument(newest)))         # unchanged files: hard links, no room
                out[self.away(m, "before" if m.rel in whole else "part")].append(m.rel)
            else:
                use.append((m, None))
                kept = os.path.isdir(os.path.join(root, IN_PROGRESS, m.rel))     # (also of a run that was stopped)
                out[self.away(m, "off" if not kept else "before" if m.rel in whole and one_copy(dest["family"]) else "part")].append(m.rel)
        return use, {key: names for key, names in out.items() if names}, excludes

    @staticmethod
    def away(folder, how):
        """HOW a folder that is not there is said: its disk is there, or that is away too."""
        return how if not folder.disk else {"off": "gone", "part": "gonepart", "before": "gonebefore"}[how]

    def rsync(self, argv):
        """Run rsync; (exit status, its output lines, its error lines)."""
        lines, errors = [], []
        self.problems = self.skipped = 0
        self.problem_names = []
        env_c = dict(os.environ, LC_ALL="C")
        try:
            self.proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                         stderr=subprocess.PIPE, env=env_c, start_new_session=True,
                                         preexec_fn=_die_with_parent)
        except OSError as e:
            return 127, [], ["rsync could not be started: %s" % e.strerror]
        if self.stopping:
            self.on_term(None, None)
        def drain_errors():
            for raw in self.proc.stderr:
                line = _plain_names(raw.rstrip(b"\n"))
                gone = VANISHED_RE.match(line)
                if gone:                                # (a folder is said once; what was in it was not looked at yet)
                    self.gone += 1
                    if self.gone <= 5000:
                        self.vanished.append(os.path.normpath(gone.group(1)))
                line = _shown(line)
                if line.startswith("rsync:"):         # one file or folder that could not be copied
                    self.problems += 1
                    name = re.search(r'"(.+)"', line)
                    if name and len(self.problem_names) < NAMES_KEPT:
                        self.problem_names.append(os.path.basename(name.group(1).rstrip("/")))
                errors.append(line)
                del errors[:-200]
        reader = threading.Thread(target=drain_errors, daemon=True)
        reader.start()
        buf = b""
        while True:
            try:
                chunk = self.proc.stdout.read1(8192)
            except (OSError, ValueError):
                break
            if not chunk:
                break
            buf += chunk
            parts = re.split(rb"[\r\n]", buf)
            buf = parts.pop()
            for raw in parts:
                line = raw.decode("utf-8", "replace")
                p = parse_progress(line)
                if p is not None:
                    done, percent = p
                    if self.write_progress(percent=percent, bytes=done, phase="copying"):
                        self.emit("progress", percent, done)
                elif line.strip():
                    if SKIP_RE.match(line):             # a symbolic link on a FAT drive
                        self.skipped += 1
                    lines.append(line)
                    del lines[:-400]
        if buf:
            lines.append(buf.decode("utf-8", "replace"))
        code = self.proc.wait()
        reader.join(5)
        return code, lines, errors


def _die_with_parent():
    """rsync ends with the engine, even when the engine is killed."""
    try:
        import ctypes
        ctypes.CDLL(None, use_errno=True).prctl(1, signal.SIGTERM)      # PR_SET_PDEATHSIG
    except Exception:
        pass


def gentle(argv):
    """Run at the lowest CPU and disk priority (nice 19, ionice idle)."""
    out = list(argv)
    if shutil.which("ionice"):
        out = ["ionice", "-c", "3"] + out
    if shutil.which("nice"):
        out = ["nice", "-n", "19"] + out
    return out


def run(auto=False, **kwargs):
    return Run(**kwargs)(auto)


def prune_now():
    config = read_config()
    dest = find_destination(config, read_mounts()) if configured(config) else None
    if dest is None:
        return []
    return prune(backup_root(dest["path"]), last_change=read_state().get("last_change") or 0,
                 one=one_copy(dest["family"]))
