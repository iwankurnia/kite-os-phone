"""What is in a folder, and how it is said on a narrow screen. No widgets here:
runs on a worker thread and in tests."""
import os
import stat
import time

from gi.repository import Gio

import kitemobile  # noqa: F401  (says where the next one is)
import kitedate
from kiteapps.common import kitetime
from kitefiles import attrs, names, places, thumbs, trash

HOME = os.path.expanduser("~")
FOLDER_ICONS = {"DESKTOP": "user-desktop", "DOCUMENTS": "folder-documents", "DOWNLOAD": "folder-download",
                "MUSIC": "folder-music", "PICTURES": "folder-pictures", "VIDEOS": "folder-videos"}


class Item:
    """One file or folder. KIND (the content type) is worked out when asked."""
    __slots__ = ("name", "path", "is_dir", "size", "mtime", "hidden", "_kind", "note", "trashed")

    def __init__(self, path, name=None, is_dir=False, size=0, mtime=0.0, hidden=False, note=None, trashed=None):
        self.path, self.name = path, names.shown(name or os.path.basename(path))      # (as it is shown)
        self.is_dir, self.size, self.mtime, self.hidden = is_dir, size, mtime, hidden
        self.note, self.trashed = note, trashed
        self._kind = None

    @property
    def kind(self):
        if self._kind is None:
            self._kind = "inode/directory" if self.is_dir else \
                Gio.content_type_guess(self.name, None)[0] or "application/octet-stream"
        return self._kind

    @property
    def type_name(self):
        return "" if self.is_dir else Gio.content_type_get_description(self.kind) or ""

    @property
    def is_picture(self):
        return self.kind in thumbs.PICTURE_TYPES

    def gicon(self):
        return Gio.ThemedIcon.new("folder") if self.is_dir else Gio.content_type_get_icon(self.kind)


def item_of(path, note=None):
    """The Item for PATH, or None when there is nothing."""
    try:
        st = os.stat(path)
    except OSError:
        try:
            st = os.lstat(path)                 # a link that leads nowhere
        except OSError:
            return None
    return Item(path, os.path.basename(path.rstrip("/")) or path, stat.S_ISDIR(st.st_mode), st.st_size, st.st_mtime,
                names.is_hidden(os.path.basename(path)), note)


def scan(folder, cancel=None):
    """[Item] of everything in FOLDER, hidden things too. OSError as it comes."""
    pseudo = places.on_pseudo(folder)
    listed = set(attrs.read_hidden_list(folder))
    out = []
    with os.scandir(folder) as entries:
        for entry in entries:
            if cancel is not None and cancel.is_set():
                break
            size, mtime = 0, 0.0
            try:
                is_dir = entry.is_dir()
                if not pseudo:
                    st = entry.stat()
                    size, mtime = st.st_size, st.st_mtime
            except OSError:
                try:
                    st = entry.stat(follow_symlinks=False)
                    is_dir, size, mtime = False, st.st_size, st.st_mtime
                except OSError:
                    continue                    # it went while we looked
            out.append(Item(entry.path, entry.name, is_dir, size, mtime,
                            names.is_hidden(entry.name) or entry.name in listed))
    return out


def arrange(items, key="name", descending=False, hidden=False):
    """([folders], [files]) sorted, without the hidden ones unless HIDDEN."""
    shown = [i for i in items if hidden or not i.hidden]
    folders = [i for i in shown if i.is_dir]
    files = [i for i in shown if not i.is_dir]
    # folders have no size or kind of their own to sort by
    folder_key = key if key in ("name", "date") else "name"
    folders = names.sort_entries(folders, folder_key, descending and folder_key == key, folders_first=False)
    return folders, names.sort_entries(files, key, descending, folders_first=False)


def day(ts, now=None):
    """"10:02" today, "Yesterday", "18 Dec", "18 Dec 2025"."""
    if not ts:
        return ""
    now = time.time() if now is None else now
    t, n, y = time.localtime(ts), time.localtime(now), time.localtime(now - 86400)
    if t[:3] == n[:3]:
        return kitetime.clock(t)
    if t[:3] == y[:3]:
        return "Yesterday"
    return kitedate.date(t, short=True, year=t.tm_year != n.tm_year)


def second_line(item, count=None):
    """"240 KB · 10:02"; a folder's says how many things are in it."""
    if item.note is not None:
        return item.note
    first = names.format_size(item.size) if not item.is_dir else \
        "" if count is None else "Empty" if not count else "1 item" if count == 1 else "{:,} items".format(count)
    return " · ".join(p for p in (first, day(item.mtime)) if p)


def count_in(folder, limit=100000):
    """How many things a person sees in FOLDER, or None when it cannot be read."""
    n = 0
    try:
        with os.scandir(folder) as entries:
            for entry in entries:
                if not names.is_hidden(entry.name):
                    n += 1
                    if n >= limit:
                        break
    except OSError:
        return None
    return n


def month(ts, now=None):
    """The words over a month of photos: "This month", "November", "March 2025"."""
    if not ts:
        return "Undated"
    t, n = time.localtime(ts), time.localtime(time.time() if now is None else now)
    if t[:2] == n[:2]:
        return "This month"
    return time.strftime("%OB", t).capitalize() if t.tm_year == n.tm_year else kitedate.month(t.tm_year, t.tm_mon)


def by_month(items):
    """[(words, [items])], the newest first."""
    out = []
    for item in sorted(items, key=lambda i: -i.mtime):
        words = month(item.mtime)
        if not out or out[-1][0] != words:
            out.append((words, []))
        out[-1][1].append(item)
    return out


def pictures_below(folder, cancel=None, limit=20000):
    """The photos in FOLDER and the folders inside it."""
    out, stack = [], [folder]
    while stack and len(out) < limit:
        if cancel is not None and cancel.is_set():
            break
        try:
            found = scan(stack.pop(), cancel)
        except OSError:
            continue
        for item in found:
            if item.hidden:
                continue
            if item.is_dir:
                if not os.path.islink(item.path):
                    stack.append(item.path)
            elif item.is_picture:
                out.append(item)
    return out


def album_of(path, folder):
    """The folder in FOLDER that the photo PATH lies in or below: its album; "" for one that lies there itself."""
    first, _, rest = os.path.relpath(path, folder).partition(os.sep)
    return first if rest and first != os.pardir else ""


def recent(manager_items, limit=200):
    """The files opened lately that are still there: [(uri, time)] -> [Item]."""
    out, seen = [], set()
    for uri, when in sorted(manager_items, key=lambda i: -i[1]):
        path = names.uri_to_path(uri)
        if not path or path in seen or "/gvfs/" in path:        # a computer that is off would keep us waiting
            continue
        seen.add(path)
        item = item_of(path)
        if item is None or item.is_dir:
            continue
        item.note = "%s · %s" % (where(os.path.dirname(path)), day(when))
        out.append(item)
        if len(out) >= limit:
            break
    return out


def where(folder, drives=()):
    """A folder in words: "Documents", "Phone storage", "SD card › Music"."""
    folder = folder.rstrip("/") or "/"
    for path, name in sorted(drives, key=lambda d: -len(d[0])):
        if folder == path:
            return name
        if folder.startswith(path.rstrip("/") + "/"):
            return "%s › %s" % (name, names.shown(os.path.basename(folder)))
    if folder == HOME:
        return "Phone storage"
    if folder == "/":
        return "System files"
    return names.shown(os.path.basename(folder))


def trash_items():
    """[Item] of the trash, the last thrown away first."""
    out = []
    for thrown in trash.list_all():
        found = item_of(thrown.path)
        if found is None:
            continue
        found.name = names.shown(thrown.display_name)
        found.trashed = thrown
        found._kind = None
        found.note = "%s · %s" % (where(os.path.dirname(thrown.original)), day(thrown.deleted) or "some time ago")
        out.append((thrown.deleted, found))
    return [found for _when, found in sorted(out, key=lambda pair: -pair[0])]


def trash_count():
    """How many things are in the trash, without reading what they are."""
    n = 0
    for where in trash.trash_dirs():
        try:
            n += len(os.listdir(where.files)) if where.usable() else 0
        except OSError:
            pass
    return n


def space(path):
    """(free, size) in bytes of the storage PATH is on, or None."""
    try:
        st = os.statvfs(path)
    except OSError:
        return None
    if not st.f_blocks:
        return None
    return st.f_bavail * st.f_frsize, st.f_blocks * st.f_frsize
