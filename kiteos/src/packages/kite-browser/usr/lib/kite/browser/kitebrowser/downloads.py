"""Files coming in. They go to Downloads under a harmless name, are never
opened, run or unpacked by themselves, and are not executable."""
import os
import time

import gi

gi.require_version("WebKit2", "4.1")
from gi.repository import Gio, GLib, WebKit2  # noqa: E402

from . import address  # noqa: E402

# Named so in the sheet that offers to open the file: they can do things.
RISKY = (".desktop", ".directory", ".service", ".sh", ".bash", ".run", ".bin", ".deb", ".rpm", ".snap", ".appimage", ".py", ".pyz", ".pl", ".rb",
         ".jar", ".jnlp", ".exe", ".msi", ".bat", ".cmd", ".com", ".scr", ".ps1", ".apk", ".flatpak", ".flatpakref", ".flatpakrepo", ".ovpn", ".xpi")
# ... whatever it is called: what the file itself is.
RISKY_TYPES = ("application/x-desktop", "application/x-executable", "application/x-pie-executable", "application/x-sharedlib",
               "application/x-shellscript", "application/vnd.debian.binary-package", "application/vnd.appimage", "application/x-iso9660-appimage",
               "application/vnd.flatpak", "application/vnd.flatpak.ref", "application/vnd.flatpak.repo", "application/x-ms-dos-executable",
               "application/vnd.microsoft.portable-executable", "application/x-java-archive", "application/java-archive", "text/x-python", "text/x-python3",
               "application/x-perl")


def folder():
    return GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD) or os.path.join(GLib.get_home_dir(), "Downloads")


def free_path(directory, name):
    """A path nothing has yet: "name (2).pdf"."""
    stem, ending = os.path.splitext(name)
    path, n = os.path.join(directory, name), 1
    while os.path.lexists(path):
        n += 1
        path = os.path.join(directory, "%s (%d)%s" % (stem, n, ending))
    return path


DONE, RUNNING, FAILED, STOPPED = "done", "running", "failed", "stopped"
CUT = "cut"                     # the browser ended while it came
PART = ".wkdownload"            # how WebKit calls a file that is not all there


class Item:
    """One file, coming in or from the list of earlier ones (DOWNLOAD None)."""

    def __init__(self, download=None, private=False):
        self.download, self.private = download, private
        self.path, self.name, self.state = None, "", RUNNING
        self.why, self.at, self.size, self.key = "", time.time(), 0, None
        self.url = self.host = ""
        if download is not None:
            request = download.get_request()
            url = request.get_uri() or ""
            self.host = address.host_of(url)
            if url.startswith(("http://", "https://")) and request.get_http_method() in (None, "", "GET"):
                self.url = url                  # what "try again" asks for; what a form has sent, or a page made, cannot be had so

    @property
    def again(self):
        """It did not come, and can be asked for once more."""
        return self.state in (FAILED, STOPPED, CUT) and bool(self.url)

    @property
    def risky(self):
        if self.name.lower().endswith(RISKY):
            return True
        if self.state != DONE or not self.path:
            return False
        try:
            info = Gio.File.new_for_path(self.path).query_info("standard::content-type", Gio.FileQueryInfoFlags.NONE, None)
            with open(self.path, "rb") as f:
                start = f.read(256)
        except (GLib.Error, OSError):
            return True
        return info.get_content_type() in RISKY_TYPES or start.startswith((b"\x7fELF", b"#!", b"[Desktop Entry]", b"MZ"))

    def part(self):
        return self.download.get_estimated_progress() if self.state == RUNNING else 1.0

    def got(self):
        return self.download.get_received_data_length() if self.download is not None else self.size

    def words(self):
        got = GLib.format_size(self.got())
        if self.state == RUNNING:
            response = self.download.get_response()
            whole = response.get_content_length() if response is not None else 0
            return "%s of %s" % (got, GLib.format_size(whole)) if whole else got
        if self.state == DONE:
            if not self.path or not os.path.exists(self.path):
                return "Not in Downloads any more"
            return "%s from %s" % (got, address.shown_host(self.host)) if self.host else got
        return {STOPPED: "Stopped", CUT: "Not finished: the browser was closed", FAILED: "Failed: %s" % self.why}[self.state] + (". Tap to try again" if self.again else "")


class Downloads:
    """ON_CHANGE() while something comes in (WebKit's own steps, no timer); ON_DONE(item) when it is there or has failed.
    STORE keeps the list for the next start, without what private tabs have saved."""

    def __init__(self, on_change=None, on_done=None, on_start=None):
        self.items = []
        self.on_change, self.on_done, self.on_start = on_change, on_done, on_start
        self.store = None

    def load(self, store):
        """The list of before. What was still coming when the browser ended will not go on: its beginnings go, and it says so."""
        self.store = store
        for key, at, host, url, path, name, size, state, why in store.downloads():
            item = Item()
            item.key, item.at, item.host, item.url, item.path, item.name, item.size, item.state, item.why = key, at, host, url, path, name, size, state, why
            if state == RUNNING:
                item.state = CUT if os.path.exists((path or "") + PART) or not self._whole(path) else DONE     # (all there, only nobody wrote it down)
                self._sweep(item)
                self._keep(item)
            self.items.append(item)

    @staticmethod
    def _whole(path):
        try:
            return os.path.getsize(path) > 0
        except (OSError, TypeError):
            return False

    def _keep(self, item):
        if self.store is None or item.private or not item.name:
            return
        item.size = item.got()
        item.key = self.store.download(item.key, item.at, item.host, "" if item.state == DONE else item.url, item.path, item.name, item.size, item.state, item.why)

    @staticmethod
    def _sweep(item):
        """What WebKit has left of a file that did not come: the part, and the empty file it keeps its place with."""
        if not item.path:
            return
        try:
            os.unlink(item.path + PART)
        except OSError:
            pass
        try:
            if os.path.getsize(item.path) == 0:
                os.unlink(item.path)
        except OSError:
            pass

    def made(self, path, private=False, host=""):
        """A file this browser has made itself (a page as a PDF)."""
        item = Item(None, private)
        item.path, item.name, item.state, item.host = path, os.path.basename(path), DONE, host
        item.size = os.path.getsize(path)
        self.items.insert(0, item)
        self._keep(item)
        if self.on_change:
            self.on_change()
        return item

    def forget_since(self, since=0, site=None, site_of=None):
        """Off the list, not off the phone: what came after SINCE, or from SITE."""
        gone = [i for i in self.items if i.state != RUNNING and (site_of(i.host) == site if site else i.at >= since)]
        self.items = [i for i in self.items if i not in gone]
        if self.store is not None:
            self.store.forget_downloads([i.key for i in gone if i.key])
        if self.on_change:
            self.on_change()

    def _lost(self, item, why):
        item.state, item.why = FAILED, why
        self._keep(item)
        if self.on_done:
            self.on_done(item)

    def running(self):
        return [i for i in self.items if i.state == RUNNING]

    def add(self, download, private=False):
        item = Item(download, private)
        self.items.insert(0, item)
        download.set_allow_overwrite(False)
        download.connect("decide-destination", self._where, item)
        download.connect("notify::estimated-progress", lambda *_: self.on_change and self.on_change())
        download.connect("failed", self._failed, item)
        download.connect("finished", self._finished, item)
        return item

    def _where(self, download, suggested, item):
        directory = folder()
        try:
            os.makedirs(directory, exist_ok=True)
        except OSError as why:
            self._lost(item, why.strerror)
            download.cancel()
            return True
        response = download.get_response()
        size = response.get_content_length() if response is not None else 0
        space = os.statvfs(directory)
        item.name = address.file_name(suggested, download.get_request().get_uri() or "")
        if size and size > space.f_bavail * space.f_frsize - (50 << 20):
            self._lost(item, "there is no room for %s" % GLib.format_size(size))
            download.cancel()
            return True
        item.path = free_path(directory, item.name)
        item.name = os.path.basename(item.path)
        download.set_destination(GLib.filename_to_uri(item.path, None))
        self._keep(item)
        if self.on_start:
            self.on_start(item)
        return True

    def _failed(self, _download, error, item):
        if item.state == RUNNING:
            stopped = error.matches(WebKit2.download_error_quark(), WebKit2.DownloadError.CANCELLED_BY_USER)
            if stopped:
                item.state = STOPPED
                self._keep(item)
            else:
                self._lost(item, error.message)
            self._sweep(item)
        if self.on_change:
            self.on_change()

    def _finished(self, _download, item):
        if item.state != RUNNING:
            return
        item.state = DONE
        self._keep(item)
        try:
            os.chmod(item.path, 0o600 if item.private else 0o644)
        except OSError:
            pass
        # WebKit writes the whole address it came from onto the file, private tabs or not, and may do so a moment
        # after it has told us: so once now and once when it surely has.
        self._origin(item)
        GLib.timeout_add(1500, lambda: self._origin(item) and False)
        if self.on_done:
            self.on_done(item)
        if self.on_change:
            self.on_change()

    @staticmethod
    def _origin(item):
        """On the file, for Files and other programs: the site it is from, not the address (which can hold a key to
        it); nothing at all when it is from a private tab."""
        for name in ("user.xdg.origin.url", "user.xdg.referrer.url"):
            try:
                os.removexattr(item.path, name)
            except OSError:
                pass
        try:
            Gio.File.new_for_path(item.path).set_attribute("metadata::download-uri", Gio.FileAttributeType.INVALID, None, Gio.FileQueryInfoFlags.NONE, None)
        except (GLib.Error, TypeError):
            pass                                        # (nothing here keeps such notes)
        if not item.private and item.host:
            try:
                os.setxattr(item.path, "user.xdg.origin.url", ("https://%s/" % item.host).encode())
            except OSError:
                pass

    def stop(self, item):
        item.download.cancel()

    def forget(self, item):
        if item.state == RUNNING:
            self.stop(item)
        if item in self.items:
            self.items.remove(item)
        if item.key and self.store is not None:
            self.store.forget_downloads([item.key])
