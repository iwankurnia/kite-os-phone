"""What Settings > Storage measures and cleans up, as Windows 11's Settings >
System > Storage. No GTK here (tested by tests/shell/test_settings_storage.py).

    disk_usage("/")                       (total, used, free) in bytes
    internal_drives()                     the other internal drives that are mounted
    scan(root, buckets, ...)              bytes per bucket under ROOT: no symlink
                                          followed, no other drive entered, a hard
                                          link counted once, cancellable
    measure(cancel, progress)             every category (Apps, Documents, ...,
                                          Temporary files, System)
    children(folder, cancel, progress)    the biggest things in a folder
    temporary_plan(), downloads_plan(), trash_plan()
                                          what a clean-up would remove, with sizes

Nothing here runs by itself: the page measures when it is opened and when
Refresh is pressed, in a worker thread, and stops when the page closes.
Removing is always the person's choice in a dialog that lists what goes.
"""
import collections
import os
import shutil
import stat
import subprocess
import time

from . import util

# --------------------------------------------------------------- the drive --
# File systems that hold files on a disk (a drive mounted from one of these is
# a drive here; the rest are views of the kernel, memory or the network).
DISK_FS = {"ext2", "ext3", "ext4", "btrfs", "xfs", "f2fs", "jfs", "reiserfs", "bcachefs", "zfs",
           "ntfs", "ntfs3", "fuseblk", "vfat", "exfat", "hfsplus"}
# Mounted elsewhere in KiteOS: removable drives are in Files; boot and EFI
# partitions are the system's own (Windows hides them too).
SKIP_MOUNTS = ("/boot", "/media/", "/run/media/", "/snap", "/var/snap", "/efi")


def disk_usage(path, statvfs=os.statvfs):
    """(total, used, free) in bytes of the drive PATH is on; free is what an
    ordinary account can still use (the root reserve left out), so used +
    free can be a little under total, as in Windows. (0, 0, 0) when it
    cannot be read."""
    try:
        st = statvfs(path)
    except OSError:
        return 0, 0, 0
    total = st.f_blocks * st.f_frsize
    used = (st.f_blocks - st.f_bfree) * st.f_frsize
    free = st.f_bavail * st.f_frsize
    return total, used, free


def _unescape(text):
    """Mount points in /proc are written with octal escapes (\\040 = space)."""
    out, i = [], 0
    while i < len(text):
        code = text[i + 1:i + 4]
        if text[i] == "\\" and len(code) == 3 and all(c in "01234567" for c in code):
            out.append(chr(int(code, 8)))
            i += 4
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


Mount = collections.namedtuple("Mount", "device root point fstype source")


def parse_mountinfo(text):
    """[Mount] from /proc/self/mountinfo."""
    mounts = []
    for line in text.splitlines():
        left, sep, right = line.partition(" - ")
        if not sep:
            continue
        a, b = left.split(), right.split()
        if len(a) < 5 or len(b) < 2:
            continue
        mounts.append(Mount(a[2], _unescape(a[3]), _unescape(a[4]), b[0], _unescape(b[1])))
    return mounts


def is_removable(device, sys_root="/sys"):
    """True when the block device MAJ:MIN is a USB drive or a memory card
    (they belong to Files, not here)."""
    try:
        real = os.path.realpath(os.path.join(sys_root, "dev", "block", device))
    except OSError:
        return False
    return "/usb" in real or _removable_flag(real)


def _removable_flag(real):
    for folder in (real, os.path.dirname(real)):
        flag = util.read_text(os.path.join(folder, "removable")).strip()
        if flag:
            return flag == "1"
    return False


def drive_label(mount, by_label="/dev/disk/by-label"):
    """The name people gave the drive (its file system label), or the last
    part of where it is mounted."""
    try:
        for name in os.listdir(by_label):
            if os.path.realpath(os.path.join(by_label, name)) == os.path.realpath(mount.source):
                return _unescape(name.replace("\\x20", " "))
    except OSError:
        pass
    return os.path.basename(mount.point.rstrip("/")) or mount.point


def internal_drives(mountinfo="/proc/self/mountinfo", sys_root="/sys", by_label="/dev/disk/by-label"):
    """[{"point", "label", "fstype"}] of the internal drives mounted besides
    the system drive: one per file system (a btrfs /home on the same file
    system as / is the same drive), bind mounts and removable drives left
    out."""
    mounts = parse_mountinfo(util.read_text(mountinfo))
    seen, out = set(), []
    for m in mounts:
        if m.point == "/":
            seen.add(m.device)
    for m in mounts:
        if m.point == "/" or m.fstype not in DISK_FS or m.device in seen or m.root != "/":
            continue
        if m.point.startswith(SKIP_MOUNTS) or m.point in ("/boot", "/efi"):
            continue
        if is_removable(m.device, sys_root):
            continue
        seen.add(m.device)
        out.append({"point": m.point, "label": drive_label(m, by_label), "fstype": m.fstype})
    return out


# ------------------------------------------------------------- the walker --
class Cancelled(Exception):
    pass


class Totals:
    """What a scan found: bytes per bucket, files and folders seen, and the
    folders that could not be read."""

    def __init__(self):
        self.bytes = collections.Counter()
        self.files = 0
        self.folders = 0
        self.unreadable = 0
        self.newest = {}            # bucket -> newest change seen (scan(times=True))

    def add(self, other):
        self.bytes.update(other.bytes)
        self.files += other.files
        self.folders += other.folders
        self.unreadable += other.unreadable
        for key, when in other.newest.items():
            self.newest[key] = max(self.newest.get(key, 0), when)


def changed(st):
    """When a file last changed or arrived: its content (mtime) or its
    record (ctime: copied, downloaded, renamed). Never the access time:
    KiteOS mounts its drives noatime, so that says nothing about use."""
    return max(st.st_mtime, st.st_ctime)


def used_bytes(st):
    """What a file takes on the disk (as du counts it): its blocks, so a
    sparse file counts what it uses and a small file a whole block."""
    return st.st_blocks * 512


def scan(root, buckets=None, default="", cancel=None, progress=None, seen=None, every=0.25, times=False,
         totals=None):
    """Walk ROOT and add up what its files use, per bucket.

    BUCKETS {folder: key} changes the bucket from that folder down (a
    folder that is not under ROOT is ignored); everything else goes to
    DEFAULT. Symbolic links are never followed (a link counts as the link),
    other drives mounted inside are not entered, a file with several hard
    links counts once (SEEN, a set of (device, inode), may be shared between
    scans), and a folder that cannot be read is counted in `unreadable` and
    skipped. CANCEL (a threading.Event) stops the walk with Cancelled;
    PROGRESS(totals) is called at most every EVERY seconds while it runs.
    TIMES: also keep the newest change or access time per bucket.
    """
    buckets = {os.path.normpath(k): v for k, v in (buckets or {}).items()}
    totals = Totals() if totals is None else totals
    seen = set() if seen is None else seen
    try:
        top = os.lstat(root)
    except OSError:
        totals.unreadable += 1
        return totals
    if not stat.S_ISDIR(top.st_mode):
        key = buckets.get(os.path.normpath(root), default)
        _count(totals, key, top, seen, times)
        return totals
    dev = top.st_dev
    stack = [(os.path.normpath(root), buckets.get(os.path.normpath(root), default))]
    last = time.monotonic()
    while stack:
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        folder, key = stack.pop()
        totals.folders += 1
        try:
            with os.scandir(folder) as it:
                for entry in it:
                    try:
                        st = entry.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if stat.S_ISDIR(st.st_mode):
                        if st.st_dev != dev:
                            continue                    # another drive mounted here
                        path = entry.path
                        stack.append((path, buckets.get(path, key)))
                        totals.bytes[buckets.get(path, key)] += used_bytes(st)
                    else:
                        _count(totals, key, st, seen, times)
        except OSError:
            totals.unreadable += 1
            continue
        if progress is not None:
            now = time.monotonic()
            if now - last >= every:
                last = now
                progress(totals)
    return totals


def _count(totals, key, st, seen, times):
    if st.st_nlink > 1 and not stat.S_ISDIR(st.st_mode):
        ident = (st.st_dev, st.st_ino)
        if ident in seen:
            return
        seen.add(ident)
    totals.bytes[key] += used_bytes(st)
    totals.files += 1
    if times:
        when = changed(st)
        if when > totals.newest.get(key, 0):
            totals.newest[key] = when


# ----------------------------------------------------------- the categories --
Category = collections.namedtuple("Category", "key title icon")

CATEGORIES = (
    Category("apps", "Installed apps", "view-app-grid-symbolic"),
    Category("documents", "Documents", "folder-documents-symbolic"),
    Category("pictures", "Pictures", "folder-pictures-symbolic"),
    Category("videos", "Videos", "folder-videos-symbolic"),
    Category("music", "Music", "folder-music-symbolic"),
    Category("downloads", "Downloads", "folder-download-symbolic"),
    Category("desktop", "Desktop", "user-desktop-symbolic"),
    Category("other", "Other files in your home", "folder-symbolic"),
    Category("temp", "Temporary files", "user-trash-symbolic"),
    Category("system", "System and reserved", "emblem-system-symbolic"),
)
TITLES = {c.key: c.title for c in CATEGORIES}
# the folders of the home a category is (XDG user folders)
USER_DIRS = (("documents", "XDG_DOCUMENTS_DIR", "Documents"), ("pictures", "XDG_PICTURES_DIR", "Pictures"),
             ("videos", "XDG_VIDEOS_DIR", "Videos"), ("music", "XDG_MUSIC_DIR", "Music"),
             ("downloads", "XDG_DOWNLOAD_DIR", "Downloads"), ("desktop", "XDG_DESKTOP_DIR", "Desktop"))
# Temporary files, in parts (each its own line in the clean-up)
TEMP_PARTS = ("trash", "cache", "thumbnails", "apt")
SHOWN = 5                       # categories shown before "Show more categories"


def home():
    return os.environ.get("HOME") or os.path.expanduser("~")


def config_home():
    return os.environ.get("XDG_CONFIG_HOME") or os.path.join(home(), ".config")


def data_home():
    return os.environ.get("XDG_DATA_HOME") or os.path.join(home(), ".local", "share")


def cache_home():
    return os.environ.get("XDG_CACHE_HOME") or os.path.join(home(), ".cache")


def parse_user_dirs(text, home_dir):
    """{XDG_..._DIR: path} from user-dirs.dirs ("$HOME/Documents" or an
    absolute path)."""
    out = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip('"')
        if value.startswith("$HOME"):
            value = home_dir + value[5:]
        if value.startswith("/"):
            out[key.strip()] = os.path.normpath(value)
    return out


def user_folders(home_dir=None, config=None):
    """{category key: folder} of the person's folders that exist; a folder
    set to the home itself (some people point Desktop at it) is left out."""
    home_dir = home_dir or home()
    dirs = parse_user_dirs(util.read_text(os.path.join(config or config_home(), "user-dirs.dirs")), home_dir)
    out = {}
    for key, name, fallback in USER_DIRS:
        path = dirs.get(name) or os.path.join(home_dir, fallback)
        if os.path.normpath(path) != os.path.normpath(home_dir) and os.path.isdir(path) and path not in out.values():
            out[key] = os.path.normpath(path)
    return out


def dpkg_packages(status_file="/var/lib/dpkg/status"):
    """[(name, bytes)] of the installed Debian packages, from their
    Installed-Size (what the package says it takes, in KiB)."""
    out = []
    for block in util.read_text(status_file).split("\n\n"):
        name, size, installed = None, 0, False
        for line in block.splitlines():
            if line.startswith("Package:"):
                name = line[8:].strip()
            elif line.startswith("Status:"):
                installed = line.split()[-1] == "installed"
            elif line.startswith("Installed-Size:"):
                try:
                    size = int(line[15:].strip()) * 1024
                except ValueError:
                    size = 0
        if name and installed:
            out.append((name, size))
    return out


def flatpak_folders(home_dir=None):
    """Where Flatpak keeps apps and runtimes, for this account and for all."""
    return [p for p in ("/var/lib/flatpak", os.path.join(data_home() if home_dir is None
                                                         else os.path.join(home_dir, ".local", "share"), "flatpak"))
            if os.path.isdir(p)]


def apt_archives():
    return os.environ.get("KITE_APT_ARCHIVES", "/var/cache/apt/archives")


class Measure:
    """The page's numbers, as they arrive: bytes per category key and per
    temporary part, the drive, and whether it is still counting."""

    def __init__(self):
        self.drive = (0, 0, 0)
        self.root_dev = None
        self.parts = collections.Counter()      # apps_dpkg, apps_flatpak, trash, cache, thumbnails, apt, + homes
        self.on_root = collections.Counter()    # the same, only what is on the system drive
        self.files = 0
        self.unreadable = 0
        self.done = False
        self.seconds = 0.0
        self.finished = 0.0                     # when it was done (time.time())
        self.others = []                        # the other internal drives: {"point", "label", "fstype", "usage"}

    def categories(self):
        """{key: bytes} for every category, System worked out from the rest."""
        p = self.parts
        sizes = {
            "apps": p["apps_dpkg"] + p["apps_flatpak"],
            "temp": sum(p[k] for k in TEMP_PARTS),
        }
        for key in ("documents", "pictures", "videos", "music", "downloads", "desktop", "other"):
            sizes[key] = p[key]
        sizes["system"] = system_bytes(self.drive[1], sum(self.on_root.values())) if self.done else 0
        return sizes

    def ordered(self):
        """[(Category, bytes)] biggest first, System last while it is unknown."""
        sizes = self.categories()
        cats = sorted(CATEGORIES, key=lambda c: -sizes.get(c.key, 0))
        return [(c, sizes.get(c.key, 0)) for c in cats]


def system_bytes(used, others):
    """System and reserved: what is used on the drive and is not in any
    other category. Never below 0 (the estimates of Apps can be over)."""
    return max(0, int(used) - int(others))


def measure(cancel=None, progress=None, home_dir=None, status_file="/var/lib/dpkg/status", every=0.25,
            flatpak=None):
    """Measure every category; PROGRESS(Measure) as numbers arrive (from
    this thread: the caller hands it to the main loop). Raises Cancelled."""
    started = time.monotonic()
    home_dir = os.path.normpath(home_dir or home())
    m = Measure()
    m.drive = disk_usage("/")
    try:
        m.root_dev = os.stat("/").st_dev
    except OSError:
        m.root_dev = None
    seen = set()

    def on_root(path):
        try:
            return os.stat(path).st_dev == m.root_dev
        except OSError:
            return False

    def report(_totals=None):
        if progress is not None:
            progress(m)

    # Apps: what the Debian packages say they take, then Flatpak's folders
    m.parts["apps_dpkg"] = sum(size for _n, size in dpkg_packages(status_file))
    m.on_root["apps_dpkg"] = m.parts["apps_dpkg"]
    report()
    for folder in (flatpak_folders(home_dir) if flatpak is None else flatpak):
        if os.path.normpath(folder).startswith(home_dir + os.sep):
            continue                                    # counted with the home below
        t = scan(folder, default="apps_flatpak", cancel=cancel, seen=seen, every=every)
        m.parts["apps_flatpak"] += t.bytes["apps_flatpak"]
        if on_root(folder):
            m.on_root["apps_flatpak"] += t.bytes["apps_flatpak"]
    # the app packages apt downloaded and kept
    archives = apt_archives()
    if os.path.isdir(archives):
        t = scan(archives, default="apt", cancel=cancel, seen=seen, every=every)
        m.parts["apt"] = t.bytes["apt"]
        if on_root(archives):
            m.on_root["apt"] = m.parts["apt"]
    report()

    # The home, in one walk: each folder goes to its category
    buckets = {path: key for key, path in user_folders(home_dir).items()}
    cache = cache_home() if home_dir == os.path.normpath(home()) else os.path.join(home_dir, ".cache")
    data = data_home() if home_dir == os.path.normpath(home()) else os.path.join(home_dir, ".local", "share")
    if cache_folder_ok(cache, home_dir):        # not the whole home counted as a cache
        buckets[os.path.normpath(cache)] = "cache"
        buckets[os.path.normpath(os.path.join(cache, "thumbnails"))] = "thumbnails"
    buckets[os.path.normpath(os.path.join(data, "Trash"))] = "trash"
    buckets[os.path.normpath(os.path.join(data, "flatpak"))] = "apps_flatpak"
    base = dict(m.parts)

    def home_progress(t):
        for key, value in t.bytes.items():
            m.parts[key] = base.get(key, 0) + value
        m.files = t.files
        report()

    t = scan(home_dir, buckets, default="other", cancel=cancel, progress=home_progress, seen=seen, every=every)
    home_progress(t)
    m.unreadable = t.unreadable
    if on_root(home_dir):
        for key, value in t.bytes.items():
            m.on_root[key] += value
    m.others = [dict(d, usage=disk_usage(d["point"])) for d in internal_drives()]
    m.done = True
    m.finished = time.time()
    m.seconds = time.monotonic() - started
    report()
    return m


# ------------------------------------------------------------- the details --
Item = collections.namedtuple("Item", "name path folder bytes")


def children(folder, cancel=None, progress=None, exclude=(), every=0.25):
    """[Item] of what is in FOLDER, biggest first, each folder with all it
    holds. EXCLUDE: paths left out (the other categories' folders, when
    FOLDER is the home). PROGRESS(items so far) after each big entry."""
    exclude = {os.path.normpath(p) for p in exclude}
    items, seen = [], set()
    try:
        entries = sorted(os.scandir(folder), key=lambda e: e.name.lower())
    except OSError:
        return []
    last = time.monotonic()
    for entry in entries:
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        path = os.path.normpath(entry.path)
        if path in exclude:
            continue
        try:
            st = entry.stat(follow_symlinks=False)
        except OSError:
            continue
        if stat.S_ISDIR(st.st_mode):
            t = scan(path, buckets={p: "x" for p in exclude}, default="", cancel=cancel, seen=seen)
            items.append(Item(entry.name, path, True, t.bytes[""]))
        else:
            if st.st_nlink > 1:
                seen.add((st.st_dev, st.st_ino))
            items.append(Item(entry.name, path, False, used_bytes(st)))
        now = time.monotonic()
        if progress is not None and now - last >= every:
            last = now
            progress(sorted(items, key=lambda i: -i.bytes))
    return sorted(items, key=lambda i: -i.bytes)


def swap_files(swaps="/proc/swaps"):
    """[(path, bytes)] of the swap files (not partitions) in use."""
    out = []
    for line in util.read_text(swaps).splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 3 and parts[1] == "file":
            try:
                out.append((_unescape(parts[0]), int(parts[2]) * 1024))
            except ValueError:
                pass
    return out


def biggest_packages(status_file="/var/lib/dpkg/status", count=30):
    return sorted(dpkg_packages(status_file), key=lambda p: -p[1])[:count]


# ---------------------------------------------------------------- clean-up --
Plan = collections.namedtuple("Plan", "key title detail paths bytes ticked needs_root busy when count",
                              defaults=(False, False, False, 0, 0))
DAY = 86400
UNUSED_DAYS = 30
# caches the desktop itself keeps (Start's icons, the dark icon copies) and
# the font cache: never offered
KEEP_CACHES = ("kite", "kite-start", "fontconfig", "tracker", "tracker3")
KEEP_PREFIXES = ("localsearch",)            # the file search index (Start), however it is named
# caches known to be made again without loss: ticked. Any other folder is
# listed unticked (an IDE's local history, a model download, a search index
# being built can live in ~/.cache too)
SAFE_CACHES = {
    "mesa_shader_cache", "mesa_shader_cache_db", "nvidia", "radv_builtin_shaders", "BraveSoftware", "mozilla",
    "google-chrome", "chromium", "microsoft-edge", "vivaldi", "opera", "thunderbird", "pip", "npm", "yarn",
    "pnpm", "go-build", "gstreamer-1.0", "appstream", "vlc", "spotify", "typescript", "node-gyp", "deno",
}
# what people know a cache folder by; others keep their folder's name
CACHE_NAMES = {
    "mesa_shader_cache": "Graphics shader cache", "mesa_shader_cache_db": "Graphics shader cache",
    "nvidia": "Graphics shader cache (NVIDIA)", "BraveSoftware": "Brave", "mozilla": "Firefox",
    "google-chrome": "Google Chrome", "chromium": "Chromium", "microsoft-edge": "Microsoft Edge",
    "thunderbird": "Thunderbird", "appstream": "App Centre's app list", "flatpak": "Flatpak",
    "gstreamer-1.0": "Sound and video plug-ins", "pip": "Python packages (pip)", "npm": "Node packages (npm)",
    "yarn": "Node packages (Yarn)", "go-build": "Go builds", "JetBrains": "JetBrains IDEs",
    "vlc": "VLC", "spotify": "Spotify", "gimp": "GIMP", "libreoffice": "LibreOffice", "evolution": "Evolution",
    "tracker3": "File search index", "Microsoft": "Microsoft apps", "onlyoffice": "ONLYOFFICE",
}


def cache_title(name):
    return CACHE_NAMES.get(name, name)


def running_users_of(cache, proc="/proc", uid=None):
    """The names of the folders directly in CACHE that a running program of
    this account has open (a file open or mapped in it): those are in use
    and are left alone."""
    uid = os.getuid() if uid is None else uid
    cache = os.path.normpath(cache) + os.sep
    found = set()
    try:
        pids = [p for p in os.listdir(proc) if p.isdigit()]
    except OSError:
        return found

    def note(target):
        if target.startswith(cache):
            found.add(target[len(cache):].split(os.sep, 1)[0])

    for pid in pids:
        base = os.path.join(proc, pid)
        try:
            if os.stat(base).st_uid != uid:
                continue
        except OSError:
            continue
        try:
            for fd in os.listdir(os.path.join(base, "fd")):
                try:
                    note(os.readlink(os.path.join(base, "fd", fd)))
                except OSError:
                    pass
        except OSError:
            pass
        for line in util.read_text(os.path.join(base, "maps")).splitlines():
            parts = line.split(None, 5)
            if len(parts) == 6:
                note(parts[5].strip())
    return found


def cache_plans(cache=None, cancel=None, proc="/proc", uid=None):
    """[Plan] for each app's cache folder: ticked unless a running app uses
    it (then it is listed, unticked, and the dialog says why)."""
    cache = os.path.normpath(cache or cache_home())
    in_use = running_users_of(cache, proc, uid)
    plans = []
    try:
        names = sorted(os.listdir(cache), key=str.lower)
    except OSError:
        return plans
    for name in names:
        if name in KEEP_CACHES or name.startswith(KEEP_PREFIXES) or name == "thumbnails":
            continue
        path = os.path.join(cache, name)
        try:
            st = os.lstat(path)
        except OSError:
            continue
        size = scan(path, cancel=cancel).bytes[""] if stat.S_ISDIR(st.st_mode) else used_bytes(st)
        if not size:
            continue
        busy = name in in_use
        known = name in SAFE_CACHES
        title = cache_title(name)
        if busy:
            detail = "In use: close the app first"
        elif known:
            detail = "App cache" if title == name else "App cache: " + name
        else:
            detail = "Not known to be safe to delete: tick it only if you are sure"
        plans.append(Plan("cache:" + name, title, detail, [path], size, ticked=known and not busy, busy=busy))
    return sorted(plans, key=lambda p: -p.bytes)


def cache_folder_ok(cache, home_dir=None):
    """The cache folder may be cleaned only when it is a real folder inside
    the home, not the home itself, not a link and not elsewhere: an
    XDG_CACHE_HOME set to the home or to / would offer every folder there as
    an app cache."""
    home_dir = os.path.realpath(home_dir or home())
    try:
        if os.path.islink(cache) or not os.path.isdir(cache):
            return False
        real = os.path.realpath(cache)
    except OSError:
        return False
    return real != home_dir and real.startswith(home_dir.rstrip(os.sep) + os.sep)


def temporary_plan(cache=None, archives=None, cancel=None, proc="/proc", uid=None, home_dir=None):
    """[Plan] of the Temporary files clean-up: thumbnails, each app's cache,
    the app packages apt keeps (a root step). Thumbnails and caches only
    when the cache folder is a real one inside the home."""
    cache = os.path.normpath(cache or cache_home())
    archives = archives or apt_archives()
    plans = []
    if not cache_folder_ok(cache, home_dir):
        cache = None
    thumbs = os.path.join(cache, "thumbnails") if cache else None
    if thumbs and os.path.isdir(thumbs) and not os.path.islink(thumbs):
        size = scan(thumbs, cancel=cancel).bytes[""]
        if size:
            plans.append(Plan("thumbnails", "Thumbnails", "Small pictures of your files; made again when needed",
                              [thumbs], size, ticked=True))
    if cache:
        plans.extend(cache_plans(cache, cancel, proc, uid))
    debs = apt_package_files(archives)
    size = sum(used_bytes(os.lstat(p)) for p in debs if os.path.lexists(p))
    if size:
        plans.append(Plan("apt", "Downloaded app packages", "Kept after app installs; asks for your password",
                          debs, size, ticked=True, needs_root=True))
    return plans


def apt_package_files(archives=None):
    archives = archives or apt_archives()
    try:
        return sorted(os.path.join(archives, n) for n in os.listdir(archives) if n.endswith(".deb"))
    except OSError:
        return []


def downloads_plan(folder, now=None, days=UNUSED_DAYS, cancel=None):
    """[Plan] of what is in the Downloads folder and has not changed (nor
    arrived) for DAYS days (a folder: nothing in it), biggest first. Whether
    it was opened cannot be known (noatime). None is ticked: the person ticks
    them one by one, and they go to the Trash."""
    now = time.time() if now is None else now
    limit = now - days * DAY
    plans = []
    try:
        entries = list(os.scandir(folder))
    except OSError:
        return plans
    for entry in entries:
        try:
            st = entry.stat(follow_symlinks=False)
        except OSError:
            continue
        if stat.S_ISDIR(st.st_mode):
            t = scan(entry.path, cancel=cancel, times=True)
            size, newest = t.bytes[""], max(t.newest.get("", 0), changed(st))
        else:
            size, newest = used_bytes(st), changed(st)
        if newest < limit:
            plans.append(Plan("download:" + entry.name, entry.name, "folder" if stat.S_ISDIR(st.st_mode) else "file",
                              [entry.path], size, when=newest))
    return sorted(plans, key=lambda p: -p.bytes)


def trash_plan(data=None, cancel=None):
    """Plan for emptying the home's Trash: how many items and their size."""
    root = os.path.join(data or data_home(), "Trash")
    files = os.path.join(root, "files")
    try:
        count = len(os.listdir(files))
    except OSError:
        count = 0
    size = scan(root, cancel=cancel).bytes[""] if os.path.isdir(root) else 0
    return Plan("trash", "Trash", "", [os.path.join(root, "files"), os.path.join(root, "info")], size,
                ticked=True, count=count)


def remove_paths(paths, cancel=None):
    """Delete PATHS (folders with everything in them, links as links).
    Returns the paths that could not be removed."""
    failed = []
    for path in paths:
        if cancel is not None and cancel.is_set():
            break
        try:
            if os.path.isdir(path) and not os.path.islink(path):
                shutil.rmtree(path)
            else:
                os.unlink(path)
        except FileNotFoundError:
            pass
        except OSError:
            failed.append(path)
    return failed


def empty_folder(folder):
    """Delete what is inside FOLDER, keeping the folder."""
    try:
        names = os.listdir(folder)
    except OSError:
        return []
    return remove_paths([os.path.join(folder, n) for n in names])


def run_plans(plans, trash=None):
    """Carry out the user-side PLANS (not the root ones): a cache or the
    thumbnails is deleted, a download is moved to the Trash with TRASH(path)
    (never deleted), the Trash is emptied. Returns [(plan title, path)] of
    what could not be done."""
    problems = []
    for plan in plans:
        if plan.needs_root:
            continue
        if plan.key.startswith("download:"):
            for path in plan.paths:
                try:
                    trash(path)
                except Exception:
                    problems.append((plan.title, path))
        elif plan.key == "trash":
            for folder in plan.paths:
                problems.extend((plan.title, p) for p in empty_folder(folder))
        elif plan.key == "thumbnails":
            problems.extend((plan.title, p) for p in empty_folder(plan.paths[0]))
        else:
            problems.extend((plan.title, p) for p in remove_paths(plan.paths))
    return problems


# ------------------------------------------------------- root steps, Flatpak --
APT_CLEAN = os.environ.get("KITE_CLEAN_APT", "/usr/lib/kite/kite-clean-apt")
KITE_STORAGE = os.environ.get("KITE_STORAGE_TOOL", "/usr/sbin/kite-storage")


def clean_apt():
    """`pkexec kite-clean-apt` (polkit org.kiteos.clean-apt): (ok, words)."""
    rc, out = util.run(["pkexec", APT_CLEAN], timeout=600)
    if rc in (126, 127):
        return False, "Not done: the password was not given."
    return rc == 0, out.strip()


def flatpak_available(tool=None, which=shutil.which):
    """The Flatpak clean-up is offered only where App Centre's tool can do
    it and Flatpak is there."""
    return os.path.isfile(tool or KITE_STORAGE) and which("flatpak") is not None


def flatpak_unused_size(tool=None):
    """Bytes the unused Flatpak runtimes take (kite-storage
    flatpak-unused-size); None when the tool cannot say (an older App
    Centre without that command): the clean-up is then not offered."""
    rc, out = util.run([tool or KITE_STORAGE, "flatpak-unused-size"], timeout=120)
    if rc != 0:
        return None
    try:
        return max(0, int(out.strip().split()[-1]))
    except (ValueError, IndexError):
        return None


def flatpak_clean(tool=None):
    rc, out = util.run(["pkexec", tool or KITE_STORAGE, "flatpak-clean"], timeout=1800)
    if rc in (126, 127):
        return False, "Not done: the password was not given."
    return rc == 0, out.strip()


def open_with_files(path):
    """Files at PATH (the KiteOS Files app, else what opens folders)."""
    argv = ["kite-files", path] if shutil.which("kite-files") else ["gio", "open", path]
    try:
        subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
        return True
    except OSError:
        return False
