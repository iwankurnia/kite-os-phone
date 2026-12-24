"""The phone's photos, videos and apps for the Phone app's Photos and Manage
pages (owner, 2026-12-08): read through the companion (1.0.27+) and moved
with adb. Plain functions over an Adb, run in the Phone app's worker
threads; nothing here runs on its own.

Where things go on this computer:
  ~/.cache/kite/phone/thumbs/<phone>/<i|v><id>.jpg   thumbnails (kept, small)
  ~/.cache/kite/phone/files/<phone>/                  a photo opened or dragged
                                                      out (until the cache is cleared)
  the folder the person chose                         Save, a drop into Files
Sent to the phone: its Download folder.
"""
import os
import re
import shlex
import tempfile

from . import companion, registry

PHONE_DOWNLOADS = "/sdcard/Download"
PHONE_HOME = "/sdcard"
# where Files may go on the phone: its shared storage and memory cards
PHONE_ROOTS = ("/sdcard", "/storage")
# memory cards and USB drives (owner, 2026-12-15: the Files tab shows the
# microSD card too): Android's public volumes, mounted at /storage/<id>;
# block major 179 is an SD/MMC card, anything else a USB drive
CARD_MAJOR = "179"
PULL_TIMEOUT = 30 * 60          # a long video over Wi-Fi
INSTALL_TIMEOUT = 10 * 60


def cache_dir(*parts):
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(base, "kite", "phone", *parts)


def safe_name(name, fallback="file"):
    """A file name from the phone, safe as one name here."""
    name = os.path.basename(str(name or "")).replace("\0", "").strip()
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", name)
    return name if name not in ("", ".", "..") else fallback


def free_path(folder, name):
    """FOLDER/NAME, or "NAME (2)" and so on when that is taken."""
    base, ext = os.path.splitext(name)
    path, n = os.path.join(folder, name), 2
    while os.path.exists(path):
        path = os.path.join(folder, "%s (%d)%s" % (base, n, ext))
        n += 1
    return path


def phone_path_ok(path):
    """A path on the phone that Files may show or change: absolute, under
    PHONE_ROOTS, no . or .. parts and no line breaks."""
    if not isinstance(path, str) or not path.startswith("/") or "\n" in path or "\0" in path:
        return False
    if "/../" in path + "/" or "/./" in path + "/":
        return False
    norm = os.path.normpath(path)
    return any(norm == r or norm.startswith(r + "/") for r in PHONE_ROOTS)


def parse_listing(text, folder):
    """`stat -L -c '%F/%s/%Y/%n'` lines -> [{name, path, dir, size, mtime}],
    folders first, then by name."""
    out = []
    for line in (text or "").splitlines():
        parts = line.split("/", 3)
        if len(parts) != 4 or not parts[3] or parts[3] in (".", ".."):
            continue
        kind, size, mtime, name = parts
        if not size.isdigit() or not mtime.isdigit():
            continue
        out.append({"name": name, "path": folder.rstrip("/") + "/" + name, "dir": kind == "directory",
                    "size": int(size), "mtime": int(mtime)})
    out.sort(key=lambda e: (not e["dir"], e["name"].lower()))
    return out


def parse_volumes(text):
    """`sm list-volumes public` lines ("public:179,2 mounted 6AB8-DE0D") ->
    [{path, name, icon}] for each mounted memory card or USB drive, in order;
    a second of a kind is numbered ("SD card 2")."""
    out, seen = [], {}
    for line in (text or "").splitlines():
        parts = line.split()
        if len(parts) < 3 or not parts[0].startswith("public:") or parts[1] != "mounted":
            continue
        uuid = parts[2]
        if uuid == "null" or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*", uuid):
            continue
        kind = "SD card" if parts[0][len("public:"):].split(",")[0] == CARD_MAJOR else "USB drive"
        seen[kind] = seen.get(kind, 0) + 1
        out.append({"path": "/storage/" + uuid, "name": kind if seen[kind] == 1 else "%s %d" % (kind, seen[kind]),
                    "icon": "media-flash-symbolic" if kind == "SD card" else "drive-removable-media-symbolic"})
    return out


def kept_path(path):
    """A folder Files never deletes: a storage root (the phone's, a card's)
    or its Android folder."""
    norm = os.path.normpath(path)
    if norm in PHONE_ROOTS + ("/sdcard/Android", "/storage/emulated", "/storage/emulated/0",
                              "/storage/emulated/0/Android"):
        return True
    return re.fullmatch(r"/storage/[^/]+(/Android)?", norm) is not None


def human_size(n):
    if n is None:
        return ""
    for unit in ("bytes", "KB", "MB", "GB"):
        if n < 1000 or unit == "GB":
            return ("%d %s" % (n, unit)) if unit == "bytes" else ("%.1f %s" % (n, unit)).replace(".0 ", " ")
        n /= 1000.0
    return ""


def app_size(app):
    """What an app takes on the phone: its own size and data (usage access),
    else its APK."""
    if app.get("app_bytes") is not None:
        return (app.get("app_bytes") or 0) + (app.get("data_bytes") or 0)
    return app.get("apk") or 0


def removable(app):
    """Apps a person installed (and updates of the phone's own, which go back
    to the version the phone came with): the phone's own apps stay."""
    return not app.get("system") or app.get("updated_system")


class Library:
    def __init__(self, adb, serial, phone_id):
        self.adb, self.serial, self.phone_id = adb, serial, phone_id

    def read(self, uri, timeout=60):
        rc, data, _ = self.adb.shell(self.serial, "content", "read", "--uri", uri, timeout=timeout, binary=True)
        return data if rc == 0 else None

    # ------------------------------------------------------------- photos
    def media(self, offset, count):
        data = self.read(companion.media_uri(offset, count))
        return companion.parse_media(data) if data is not None else None

    def thumbs(self, items):
        """{thumb name: local JPEG path} for ITEMS, from the cache or read in
        bundles (a read each would take minutes over Wi-Fi)."""
        folder = cache_dir("thumbs", self.phone_id)
        out, need = {}, []
        for it in items:
            name = companion.thumb_name(it)
            path = os.path.join(folder, name + ".jpg")
            if os.path.isfile(path) and os.path.getsize(path) > 0:
                out[name] = path
            else:
                need.append(name)
        if need:
            os.makedirs(folder, exist_ok=True)
        for i in range(0, len(need), companion.THUMBS_AT_ONCE):
            part = need[i:i + companion.THUMBS_AT_ONCE]
            data = self.read(companion.thumbs_uri(part))
            for name, jpeg in companion.parse_thumbs(data or b"").items():
                if name not in part:
                    continue
                path = os.path.join(folder, name + ".jpg")
                with open(path + ".tmp", "wb") as f:
                    f.write(jpeg)
                os.replace(path + ".tmp", path)
                out[name] = path
        return out

    def pull(self, remote, folder, name=None):
        """Copy REMOTE from the phone into FOLDER (a new name if one is
        taken): its path here, or None."""
        os.makedirs(folder, exist_ok=True)
        target = free_path(folder, safe_name(name or os.path.basename(remote)))
        fd, part = tempfile.mkstemp(dir=folder, prefix=".kite-phone-", suffix=".part")
        os.close(fd)
        rc, _out, _err = self.adb.run("pull", remote, part, serial=self.serial, timeout=PULL_TIMEOUT)
        if rc != 0 or not os.path.isfile(part):
            try:
                os.unlink(part)
            except OSError:
                pass
            return None
        os.replace(part, target)
        return target

    def cached(self, item):
        """A photo or video here for opening or dragging out: the copy kept
        in the cache, else pulled into it."""
        folder = cache_dir("files", self.phone_id, str(item["id"]))
        path = os.path.join(folder, safe_name(item["name"]))
        if os.path.isfile(path) and os.path.getsize(path) == item.get("size", -1):
            return path
        if os.path.isdir(folder):
            for old in os.listdir(folder):
                os.unlink(os.path.join(folder, old))
        return self.pull(item["path"], folder, item["name"])

    def free_path(self, folder, name):
        """Where NAME can go in FOLDER on the phone: "photo (2).jpg" when
        there is a photo.jpg (adb push writes over it, and there is no Undo on
        a phone). None when the phone does not answer."""
        stem, ext = os.path.splitext(name)
        folder = folder.rstrip("/") + "/"
        rc, out, _err = self.adb.run("shell", "d=%s; s=%s; e=%s; p=$d$s$e; n=2; while [ -e \"$p\" ] || [ -L \"$p\" ]; "
                                     "do p=\"$d$s ($n)$e\"; n=$((n+1)); done; echo \"$((n-1))\""
                                     % tuple(shlex.quote(x) for x in (folder, stem, ext)),
                                     serial=self.serial, timeout=20)
        if rc != 0 or not out.strip().isdigit():
            return None
        n = int(out.strip())
        return folder + (name if n < 2 else "%s (%d)%s" % (stem, n, ext))

    def push(self, local, remote_dir=PHONE_DOWNLOADS):
        """Send a file here to the phone's Download folder (Android lists it in
        its gallery and Files by itself)."""
        remote = self.free_path(remote_dir, safe_name(os.path.basename(local)))
        if remote is None:
            return False
        rc, out, err = self.adb.run("push", local, remote, serial=self.serial, timeout=PULL_TIMEOUT)
        if rc == 0:
            self.scan(remote)
        return rc == 0

    def scan(self, remote):
        """Have Android list a file sent to it now (its gallery and Files),
        not whenever it next looks."""
        self.adb.run("shell", "am", "broadcast", "-a", "android.intent.action.MEDIA_SCANNER_SCAN_FILE",
                     "-d", shlex.quote("file://" + remote), serial=self.serial, timeout=20)

    # --------------------------------------------------------------- files
    def listing(self, folder):
        """What is in FOLDER on the phone (hidden files too), or None when it
        cannot be read."""
        if not phone_path_ok(folder):
            return None
        q = shlex.quote(folder)
        rc, out, _ = self.adb.run("shell", "cd %s && stat -L -c '%%F/%%s/%%Y/%%n' -- * .[!.]* ..?* 2>/dev/null; "
                                  "cd %s" % (q, q), serial=self.serial, timeout=30)
        return parse_listing(out, folder) if rc == 0 else None

    def volumes(self):
        """The phone's memory cards and USB drives ([{path, name}]); none
        when it cannot say."""
        rc, out, _ = self.adb.run("shell", "sm", "list-volumes", "public", serial=self.serial, timeout=15)
        return parse_volumes(out) if rc == 0 else []

    def pull_any(self, remote, folder, name=None):
        """A file or a whole folder from the phone into FOLDER (a new name if
        one is taken): its path here, or None."""
        rc, out, _ = self.adb.run("shell", "test -d %s && echo dir" % shlex.quote(remote),
                                  serial=self.serial, timeout=20)
        if "dir" not in out:
            return self.pull(remote, folder, name)
        os.makedirs(folder, exist_ok=True)
        target = free_path(folder, safe_name(name or os.path.basename(remote.rstrip("/"))))
        rc, _out, _err = self.adb.run("pull", remote, target, serial=self.serial, timeout=PULL_TIMEOUT)
        return target if rc == 0 and os.path.isdir(target) else None

    def push_into(self, local, remote_dir):
        """A file or folder here into REMOTE_DIR on the phone."""
        if not phone_path_ok(remote_dir):
            return False
        remote = self.free_path(remote_dir, safe_name(os.path.basename(local.rstrip("/"))))
        if remote is None:
            return False
        rc, _out, _err = self.adb.run("push", local, remote, serial=self.serial, timeout=PULL_TIMEOUT)
        if rc == 0 and os.path.isfile(local):
            self.scan(remote)
        return rc == 0

    def delete_media(self, item):
        """A photo or video off the phone, and out of its gallery's list."""
        if not self.delete(item["path"]):
            return False
        self.scan(item["path"])                     # a scan of a gone file takes it out of the list
        return True

    def make_folder(self, folder, name):
        path = folder.rstrip("/") + "/" + safe_name(name, "")
        if not safe_name(name, "") or not phone_path_ok(path):
            return False
        rc, _out, _err = self.adb.run("shell", "mkdir", shlex.quote(path), serial=self.serial, timeout=20)
        return rc == 0

    def rename(self, path, new_name):
        new = os.path.dirname(path) + "/" + safe_name(new_name, "")
        if not safe_name(new_name, "") or not phone_path_ok(path) or not phone_path_ok(new):
            return False
        rc, out, _err = self.adb.run("shell", "test -e %s && echo taken || mv -- %s %s"
                                     % (shlex.quote(new), shlex.quote(path), shlex.quote(new)),
                                     serial=self.serial, timeout=20)
        return rc == 0 and "taken" not in out

    def delete(self, path):
        """Delete a file or a folder with all in it, on the phone (no bin there)."""
        if not phone_path_ok(path) or kept_path(path):
            return False
        rc, _out, _err = self.adb.run("shell", "rm", "-rf", "--", shlex.quote(path),
                                      serial=self.serial, timeout=120)
        return rc == 0

    # --------------------------------------------------------------- apps
    def packages(self):
        """Every app on the phone, with sizes when the companion may read them."""
        self.adb.run("shell", *companion.usage_grant_args(), serial=self.serial, timeout=15)
        data = self.read(companion.PACKAGES_URI, timeout=90)
        return companion.parse_packages(data) if data is not None else None

    def icons(self, packages):
        """{package: icon path} for PACKAGES, read in bundles when not here yet."""
        folder = registry.icons_dir(self.phone_id)
        out, need = {}, []
        for pkg in packages:
            path = os.path.join(folder, pkg + ".png")
            if os.path.isfile(path):
                out[pkg] = path
            elif registry.valid_package(pkg):
                need.append(pkg)
        if need:
            os.makedirs(folder, exist_ok=True)
        for i in range(0, len(need), companion.ICONS_AT_ONCE):
            part = need[i:i + companion.ICONS_AT_ONCE]
            for pkg, png in companion.parse_icon_bundle(self.read(companion.icons_uri(part)) or b"").items():
                if pkg in part:
                    path = os.path.join(folder, pkg + ".png")
                    with open(path + ".tmp", "wb") as f:
                        f.write(png)
                    os.replace(path + ".tmp", path)
                    out[pkg] = path
        return out

    def uninstall(self, package):
        """(done, Android's words)."""
        if not registry.valid_package(package):
            return False, "not an app"
        rc, out, err = self.adb.run("shell", "pm", "uninstall", package, serial=self.serial, timeout=60)
        words = (out + err).strip()
        return rc == 0 and "Success" in words, words

    def stop(self, package):
        if registry.valid_package(package):
            self.adb.run("shell", "am", "force-stop", package, serial=self.serial, timeout=20)

    def apk_paths(self, package):
        rc, out, _ = self.adb.run("shell", "pm", "path", package, serial=self.serial, timeout=20)
        if rc != 0:
            return []
        return [line[8:].strip() for line in out.splitlines()
                if line.startswith("package:") and line[8:].strip().endswith(".apk")]

    def save_apk(self, app, folder):
        """The app's APK into FOLDER as "<name> <version>.apk"; an app in
        several parts (split APKs) as a folder of them, which Install here
        takes back. Its path, or None."""
        if not registry.valid_package(app.get("package", "")):
            return None
        paths = self.apk_paths(app["package"])
        if not paths:
            return None
        title = safe_name(("%s %s" % (app.get("label") or app["package"], app.get("version") or "")).strip(),
                          app["package"])
        if len(paths) == 1:
            return self.pull(paths[0], folder, title + ".apk")
        target = free_path(folder, title)
        os.makedirs(target)
        for p in paths:
            if not self.pull(p, target):
                return None
        return target

    def install(self, path):
        """Install an APK, or a folder of one app's APKs (save_apk's), on the
        phone: (done, Android's words)."""
        if os.path.isdir(path):
            parts = sorted(os.path.join(path, n) for n in os.listdir(path) if n.endswith(".apk"))
            if not parts:
                return False, "No APK in that folder."
            args = ["install-multiple", "-r"] + parts
        else:
            args = ["install", "-r", path]
        rc, out, err = self.adb.run(*args, serial=self.serial, timeout=INSTALL_TIMEOUT)
        words = (out + err).strip()
        return rc == 0 and "Success" in words, words
