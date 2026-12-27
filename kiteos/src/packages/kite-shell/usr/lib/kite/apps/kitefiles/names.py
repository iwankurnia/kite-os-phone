"""Names, sizes, sorting and the small text formats a file manager reads and
writes. No GTK here: tested by tests/shell/test_files_names.py."""
import functools
import gettext
import locale
import os
import re
import time
import unicodedata
from urllib.parse import quote, unquote, urlparse

from kiteapps.common import kitedate, kitetime

# ------------------------------------------------------------------ sizes --


def format_size(n):
    """Bytes as people read them: 0 B, 942 B, 1.5 KB, 12 MB, 3.4 GB (the same
    rule as kiteui.format_size, kept here so this module needs no GTK)."""
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            if unit == "B":
                return "%d B" % n
            return ("%.1f %s" % (n, unit)) if n < 10 else ("%d %s" % (round(n), unit))
        n /= 1000.0
    return "%d TB" % n


def format_bytes_exact(n):
    """'412 KB (421,884 bytes)'."""
    n = int(n or 0)
    if n < 1000:
        return "%d bytes" % n if n != 1 else "1 byte"
    return "%s (%s bytes)" % (format_size(n), "{:,}".format(n))


def format_count(folders, files):
    parts = []
    if folders:
        parts.append("%d folder%s" % (folders, "" if folders == 1 else "s"))
    if files or not folders:
        parts.append("%d file%s" % (files, "" if files == 1 else "s"))
    return ", ".join(parts)


def format_speed(bytes_per_second):
    return "%s/s" % format_size(bytes_per_second)


def format_eta(seconds):
    if seconds is None or seconds < 0:
        return ""
    seconds = int(seconds + 0.5)
    if seconds < 60:
        return "%d s left" % max(seconds, 1)
    if seconds < 3600:
        return "%d min left" % ((seconds + 30) // 60)
    return "%d h %d min left" % (seconds // 3600, (seconds % 3600) // 60)


def format_date(ts, now=None):
    """Modified dates in the list: 'Today, 14:40', 'Yesterday, 09:12',
    '20 Nov, 14:40' this year, '20 Nov 2025' before (2:40 pm on a clock of 12 hours)."""
    if not ts:
        return ""
    now = time.time() if now is None else now
    t = time.localtime(ts)
    n = time.localtime(now)
    if (t.tm_year, t.tm_yday) == (n.tm_year, n.tm_yday):
        return "Today, %s" % kitetime.clock(t)
    y = time.localtime(now - 86400)
    if (t.tm_year, t.tm_yday) == (y.tm_year, y.tm_yday):
        return "Yesterday, %s" % kitetime.clock(t)
    if t.tm_year == n.tm_year:
        return "%s, %s" % (kitedate.date(t, short=True, year=False), kitetime.clock(t))
    return kitedate.date(t, short=True)


def format_date_long(ts):
    if not ts:
        return "Unknown"
    t = time.localtime(ts)
    return "%s, %s" % (kitedate.date(t, short=True), kitetime.clock(t))


def format_mode(mode):
    """'rwxr-xr-x' for the permission bits of MODE."""
    out = []
    for who in (6, 3, 0):
        bits = (mode >> who) & 7
        out.append(("r" if bits & 4 else "-") + ("w" if bits & 2 else "-") + ("x" if bits & 1 else "-"))
    return "".join(out)


# ---------------------------------------------------------------- sorting --

_DIGITS = re.compile(r"(\d+)")


@functools.lru_cache(maxsize=16384)       # a changing folder is sorted again and again
def natural_key(name):
    """Sort key that reads numbers as numbers ("file 2" before "file 10"),
    ignores case and accents, and still orders by the locale where it can."""
    folded = unicodedata.normalize("NFKD", name).casefold()
    folded = "".join(c for c in folded if not unicodedata.combining(c))
    parts = []
    for i, part in enumerate(_DIGITS.split(folded)):
        if i % 2:
            parts.append((0, int(part), ""))
        elif part:
            try:
                parts.append((1, 0, locale.strxfrm(part)))
            except Exception:  # an unusable locale: plain text order
                parts.append((1, 0, part))
    return tuple(parts), name


SORT_KEYS = ("name", "size", "type", "date", "created")


def sort_key(key="name"):
    """The function that sort_entries() sorts by."""
    def k(e):
        name = natural_key(e.name)
        if key == "size":
            primary = (e.size if not e.is_dir else getattr(e, "child_count", 0) or 0,)
        elif key == "type":
            primary = (natural_key(getattr(e, "type_name", "") or getattr(e, "content_type", "") or ""),)
        elif key == "date":
            primary = (e.mtime or 0,)
        elif key == "created":
            primary = (getattr(e, "ctime", 0) or 0,)
        else:
            primary = ()
        return primary + (name,)
    return k


def place_for(entry, order, key="name", descending=False):
    """Where ENTRY goes in ORDER, a list as sort_entries() makes it: a few
    comparisons, where sorting thousands of files again for each one that
    comes in holds the window up."""
    k = sort_key(key)

    def first(low, high, before):
        while low < high:
            mid = (low + high) // 2
            if before(order[mid]):
                low = mid + 1
            else:
                high = mid
        return low
    folders = first(0, len(order), lambda e: e.is_dir)
    low, high = (0, folders) if entry.is_dir else (folders, len(order))
    mine = k(entry)
    return first(low, high, (lambda e: k(e) >= mine) if descending else (lambda e: k(e) <= mine))


def sort_entries(entries, key="name", descending=False, folders_first=True):
    """Sort a list of objects with .name, .is_dir, .size, .mtime and
    .type_name (or .content_type). Folders stay first whichever way the rest
    is sorted; ties fall back to the name."""
    out = sorted(entries, key=sort_key(key), reverse=descending)
    if folders_first:
        out = [e for e in out if e.is_dir] + [e for e in out if not e.is_dir]
    return out


def without_extension(name):
    """NAME without its file name extension, as Windows shows names while
    "File name extensions" is off: only the last one goes ("a.tar"), and a
    name that is nothing but an extension (".bashrc") stays whole."""
    stem, dot, ext = name.rpartition(".")
    if not dot or not ext or not stem.strip("."):
        return name
    return stem


# what a name may hold and a line of words must not: line ends and other control characters, half letters
# (bytes that are no UTF-8, as Python keeps them), and marks that turn the direction ("gpj.exe" shown as "exe.jpg")
_UNSEEN = re.compile("[\\x00-\\x1f\\x7f-\\x9f\\u2028\\u2029\\u202a-\\u202e\\u2066-\\u2069\\ud800-\\udfff]")


def shown(text):
    """TEXT (a file's name) as it can be put on the screen: each character
    that would break the line, or that GTK refuses, becomes U+FFFD. Only to
    look at: the file is still found by its own name."""
    return _UNSEEN.sub("\ufffd", text) if text else text


def base(path):
    """The name of PATH, to be shown."""
    return shown(os.path.basename(path.rstrip("/")))


# A list of GTK's holds only UTF-8, and a path may be any bytes: those that are none stand there as the last
# characters of Unicode, which no name has.
_HALF, _WHOLE = 0xDC00, 0x10FC00


def row_path(path):
    """PATH as a list of GTK's can hold it (path_of_row() turns it back)."""
    if path.isascii():
        return path
    return "".join(chr(ord(c) - _HALF + _WHOLE) if 0xDC80 <= ord(c) <= 0xDCFF else c for c in path)


def path_of_row(text):
    if text.isascii():
        return text
    return "".join(chr(ord(c) - _WHOLE + _HALF) if _WHOLE + 0x80 <= ord(c) <= _WHOLE + 0xFF else c for c in text)


def kind_of_empty(name):
    """What a file with nothing in it is, by its name: the system says "Empty document" of all of them, with a program's
    cogwheel, also of the text file that was just made. One whose name says nothing is a text to be written, too."""
    from gi.repository import Gio
    kind = Gio.content_type_guess(name, None)[0] or ""
    return "text/plain" if kind in ("", "application/octet-stream", EMPTY) else kind


EMPTY = "application/x-zerosize"


def is_hidden(name):
    return name.startswith(".") or name.endswith("~")


# ---------------------------------------------------------- conflict names --

# Double extensions that stay together when a number goes in: "a (2).tar.gz".
_DOUBLE = (".tar.gz", ".tar.bz2", ".tar.xz", ".tar.zst", ".tar.lz", ".tar.lzma", ".tar.z")
_NUMBERED = re.compile(r"^(.*) \((\d+)\)$")


def split_ext(name, is_dir=False):
    """('Report', '.pdf'); a folder, a dot-file or a name without a dot has no
    extension; '.tar.gz' and friends count as one."""
    if is_dir:
        return name, ""
    low = name.lower()
    for ext in _DOUBLE:
        if low.endswith(ext) and len(name) > len(ext):
            return name[:-len(ext)], name[-len(ext):]
    dot = name.rfind(".")
    if dot <= 0 or dot == len(name) - 1:
        return name, ""
    return name[:dot], name[dot:]


def columns(text):
    """How wide TEXT is in Latin letters: a Chinese, Japanese or Korean
    character (East Asian wide or full-width) counts as two, a combining
    mark as none."""
    width = 0
    for ch in text:
        if unicodedata.combining(ch):
            continue
        width += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return width


def _cut(text, limit, from_end=False):
    """The longest start (or end) of TEXT that is at most LIMIT columns."""
    out, width = [], 0
    for ch in (reversed(text) if from_end else text):
        w = columns(ch)
        if width + w > limit:
            break
        out.append(ch)
        width += w
    return "".join(reversed(out) if from_end else out)


def short_name(name, limit=42):
    """NAME cut in the middle with "…" to about LIMIT columns (three lines
    under an icon), keeping the extension: "Laporan_K…uangan_2026.pdf". Wide
    characters count double, so a Chinese name is cut at three lines too
    (A4-21)."""
    if columns(name) <= limit:
        return name
    stem, ext = split_ext(name)
    keep = limit - columns(ext) - 1
    if keep < 12:
        return _cut(name, limit - 1) + "…"
    head = keep * 2 // 3
    return _cut(stem, head) + "…" + _cut(stem, keep - head, from_end=True) + ext


LRM = "‎"


def ltr_name(name, rtl_desktop=None):
    """NAME as a left-to-right desktop shows it: a name in Arabic or Hebrew
    letters keeps its extension at the end ("تقرير.txt", not "txt.تقرير",
    A4-28), as Windows shows it. A left-to-right mark in front makes the line
    left-to-right; the letters themselves still run right to left. Nothing
    changes for other names, or when the desktop itself is right-to-left."""
    import unicodedata
    if rtl_desktop is None:
        rtl_desktop = _desktop_is_rtl()
    if rtl_desktop or not name or name.startswith(LRM):
        return name
    if any(unicodedata.bidirectional(ch) in ("R", "AL") for ch in name):
        return LRM + name
    return name


def _desktop_is_rtl():
    try:
        from gi.repository import Gtk
        return Gtk.Widget.get_default_direction() == Gtk.TextDirection.RTL
    except Exception:
        return False


def numbered_name(name, n, is_dir=False):
    """The Nth name in the 'Keep both' row: 'Invoice (2).pdf'. A name that
    already ends in '(k)' gets its number replaced, not a second one."""
    stem, ext = split_ext(name, is_dir)
    m = _NUMBERED.match(stem)
    if m:
        stem = m.group(1)
    return "%s (%d)%s" % (stem, n, ext)


def without_number(name):
    """'Invoice (2).pdf' -> 'Invoice.pdf': the name a kept-both one began as."""
    for is_dir in (False, True):
        stem, ext = split_ext(name, is_dir)
        m = _NUMBERED.match(stem)
        if m:
            return m.group(1) + ext
    return name


def free_name(name, exists, is_dir=False, start=2):
    """NAME if EXISTS(NAME) is false, else the first free 'NAME (n)'."""
    if not exists(name):
        return name
    stem, _ext = split_ext(name, is_dir)
    m = _NUMBERED.match(stem)
    n = max(start, int(m.group(2)) + 1) if m else start
    while True:
        candidate = numbered_name(name, n, is_dir)
        if not exists(candidate):
            return candidate
        n += 1


def valid_name(name):
    """None if NAME can be a file name, else why not (for the rename box)."""
    if not name or not name.strip():
        return "A name cannot be empty."
    if "/" in name:
        return "A name cannot contain \"/\"."
    if name in (".", ".."):
        return "\".\" and \"..\" are taken by the system."
    if "\0" in name:
        return "A name cannot contain a null character."
    if len(name.encode("utf-8", "surrogateescape")) > 255:
        return "That name is too long."
    return None


# ---------------------------------------------------------------- paths ----

def is_inside(path, folder):
    """True when PATH is FOLDER or lies below it (both made absolute, links
    in the parents resolved, the last part not followed)."""
    p = os.path.join(os.path.realpath(os.path.dirname(os.path.abspath(path))),
                     os.path.basename(os.path.abspath(path)))
    f = os.path.realpath(folder)
    return p == f or p.startswith(f.rstrip("/") + "/")


def crumbs(path, home=None, places=None, known=None):
    """The path bar's chips for PATH: a list of (label, path). Below the
    home folder the first chip is 'Home'; elsewhere it is the root '/'.
    PLACES maps other roots (a mounted drive) to a label, KNOWN the known folders to theirs."""
    home = (home or os.path.expanduser("~")).rstrip("/") or "/"
    path = os.path.normpath(path) if path else "/"
    roots = [(home, "Home")]
    for root, name in sorted((places or {}).items(), key=lambda kv: -len(kv[0])):
        roots.insert(0, (root.rstrip("/") or "/", name))
    roots.sort(key=lambda r: -len(r[0]))
    for root, name in roots:
        if root != "/" and (path == root or path.startswith(root + "/")):
            out = [(name, root)]
            rest = path[len(root):].strip("/")
            base = root
            break
    else:
        out = [("/", "/")]
        rest = path.strip("/")
        base = "/"
    for part in rest.split("/") if rest else []:
        base = os.path.join(base, part)
        out.append(((known or {}).get(base) or shown(part), base))
    return out


def parse_typed_path(text, cwd, home=None):
    """What the person typed in the path box: '~/x', a relative path, an
    absolute one or a URI. Returns a path or a URI string."""
    text = text.strip()
    if not text:
        return cwd
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", text):
        if text.startswith("file://"):
            return uri_to_path(text)
        return text
    if text.startswith("\\\\"):
        return network_uri(text) or cwd
    if text == "~" or text.startswith("~/"):
        text = (home or os.path.expanduser("~")) + text[1:]
    if not text.startswith("/"):
        text = os.path.join(cwd, text)
    return os.path.normpath(text)


# ------------------------------------------------------------------ URIs ---

def without_password(uri):
    """URI without the password somebody wrote into it (smb://me:secret@nas):
    it would stand in the sidebar and in the bookmarks file for all to read.
    GVfs asks for it and keeps it in the keyring."""
    return re.sub(r"^([^/]*://[^/:@]*):[^/]*@", r"\1@", uri)


def network_uri(text):
    """The URI of a network folder as people write one: \\\\computer\\folder
    (Windows'), //computer/folder, computer/folder, or a URI, which is taken as
    it is. None when it names no computer."""
    text = (text or "").strip()
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://[^/]", text):
        text = without_password(text)
        # a space is written %20 (the bookmarks file ends an address at a space)
        return None if text.lower().startswith("file:") else quote(text, safe="/%:@?#[]!$&'()*+,;=~")
    if "://" in text or re.match(r"[A-Za-z]:|[/\\]([^/\\]|$)", text):     # a folder of a computer: C:\Users, /home
        return None
    parts = [p for p in text.replace("\\", "/").split("/") if p]
    if not parts or parts[0] in (".", "..", "~") or re.search(r"\s", parts[0]):
        return None
    return "smb://" + "/".join([parts[0]] + [quote(p, safe="") for p in parts[1:]]) + ("" if parts[1:] else "/")


def path_to_uri(path):
    return "file://" + quote(os.fsencode(path) if isinstance(path, str) else path, safe="/")


def uri_to_path(uri):
    """The local path of a file:// URI, or None for anything else."""
    parsed = urlparse(uri)
    if parsed.scheme != "file":
        return None
    if parsed.netloc not in ("", "localhost"):
        return None
    return os.fsdecode(unquote(parsed.path, errors="surrogateescape").encode("utf-8", "surrogateescape"))


# ------------------------------------------------------------- clipboard ---

GNOME_TARGET = "x-special/gnome-copied-files"
URI_TARGET = "text/uri-list"


def clipboard_gnome(op, paths):
    """The text Nautilus, Thunar, Nemo and Caja put on the clipboard:
    'copy' or 'cut', then one URI per line."""
    assert op in ("copy", "cut")
    return "\n".join([op] + [path_to_uri(p) for p in paths])


def clipboard_uri_list(paths):
    return "".join(path_to_uri(p) + "\r\n" for p in paths)


def parse_clipboard(text, plain=False):
    """('copy' | 'cut', [paths]) from either format, or plain text paths;
    (None, []) when it is not a list of files. PLAIN: words, which come from
    anywhere, a web page too: what they name is copied, never moved."""
    if not text:
        return None, []
    lines = [l.strip() for l in text.replace("\r\n", "\n").split("\n")]
    lines = [l for l in lines if l and not l.startswith("#")]
    op = "copy"
    if lines and lines[0] in ("copy", "cut"):
        op = lines.pop(0)
        if plain:
            op = "copy"
    paths = []
    for line in lines:
        if line.startswith("file://"):
            p = uri_to_path(line)
        elif line.startswith("/"):
            p = line
        else:
            return None, []
        if p:
            paths.append(p)
    return (op, paths) if paths else (None, [])


# ------------------------------------------------- bookmarks, user folders --

def parse_bookmarks(text):
    r"""~/.config/gtk-3.0/bookmarks: 'URI [label]' per line. Returns
    [(uri, label)]; the label falls back to the folder's name."""
    out = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        uri, _, name = line.partition(" ")
        uri, name = without_password(uri), shown(without_password(name.strip()))
        if not name:
            path = uri_to_path(uri)
            if path is not None:
                name = base(path) or path
            else:
                name = shown(unquote(uri.rstrip("/").rsplit("/", 1)[-1])) or uri
        out.append((uri, name))
    return out


def format_bookmarks(items):
    return "".join(("%s %s\n" % (uri, name)) if name else uri + "\n" for uri, name in items)


def parse_user_dirs(text, home):
    """~/.config/user-dirs.dirs: {'DESKTOP': '/home/x/Desktop', ...}. A
    folder set to the home folder itself means 'not used' and is left out."""
    out = {}
    for line in (text or "").splitlines():
        m = re.match(r'^\s*XDG_([A-Z]+)_DIR\s*=\s*"(.*)"\s*$', line)
        if not m:
            continue
        value = m.group(2).replace("$HOME", home)
        value = value.replace('\\"', '"')
        if not value.startswith("/"):
            continue
        value = os.path.normpath(value)
        if value.rstrip("/") == home.rstrip("/"):
            continue
        out[m.group(1)] = value
    return out


def known_name(default, name, language):
    """What the known folder DEFAULT ("Documents") is called that has the name NAME on the disk: in English, as all of
    KiteOS, also when it was made in LANGUAGE ("de_DE": Dokumente). A folder of the person's own choice keeps its name."""
    if name == default:
        return default
    try:
        made = gettext.translation("xdg-user-dirs", languages=[language], fallback=True).gettext(default) if language else default
    except (OSError, UnicodeError):
        made = default
    return default if name == made else shown(name)


USER_DIR_DEFAULTS = (("DESKTOP", "Desktop"), ("DOCUMENTS", "Documents"), ("DOWNLOAD", "Downloads"),
                     ("MUSIC", "Music"), ("PICTURES", "Pictures"), ("VIDEOS", "Videos"))
