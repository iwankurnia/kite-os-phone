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


class Item:
    def __init__(self, download, private):
        self.download, self.private = download, private
        self.path, self.name, self.state = None, "", "running"       # done, failed, stopped
        self.why, self.at = "", time.time()
        self.host = address.host_of(download.get_request().get_uri() or "")

    @property
    def risky(self):
        if self.name.lower().endswith(RISKY):
            return True
        if self.state != "done" or not self.path:
            return False
        try:
            info = Gio.File.new_for_path(self.path).query_info("standard::content-type", Gio.FileQueryInfoFlags.NONE, None)
            with open(self.path, "rb") as f:
                start = f.read(256)
        except (GLib.Error, OSError):
            return True
        return info.get_content_type() in RISKY_TYPES or start.startswith((b"\x7fELF", b"#!", b"[Desktop Entry]", b"MZ"))

    def part(self):
        return self.download.get_estimated_progress() if self.state == "running" else 1.0

    def words(self):
        got = GLib.format_size(self.download.get_received_data_length())
        if self.state == "running":
            response = self.download.get_response()
            whole = response.get_content_length() if response is not None else 0
            return "%s of %s" % (got, GLib.format_size(whole)) if whole else got
        return {"done": "%s from %s" % (got, address.shown_host(self.host)), "stopped": "Stopped",
                "failed": "Failed: %s" % self.why}[self.state]


class Downloads:
    """ON_CHANGE() while something comes in (WebKit's own steps, no timer); ON_DONE(item) when it is there or has failed."""

    def __init__(self, on_change=None, on_done=None, on_start=None):
        self.items = []
        self.on_change, self.on_done, self.on_start = on_change, on_done, on_start

    def _lost(self, item, why):
        item.state, item.why = "failed", why
        if self.on_done:
            self.on_done(item)

    def running(self):
        return [i for i in self.items if i.state == "running"]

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
        if self.on_start:
            self.on_start(item)
        return True

    def _failed(self, _download, error, item):
        if item.state == "running":
            stopped = error.matches(WebKit2.download_error_quark(), WebKit2.DownloadError.CANCELLED_BY_USER)
            if stopped:
                item.state = "stopped"
            else:
                self._lost(item, error.message)
        if self.on_change:
            self.on_change()

    def _finished(self, _download, item):
        if item.state != "running":
            return
        item.state = "done"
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
        if item.state == "running":
            self.stop(item)
        if item in self.items:
            self.items.remove(item)
