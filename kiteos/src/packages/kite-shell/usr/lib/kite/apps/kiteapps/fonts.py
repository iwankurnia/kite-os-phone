"""The parts of Font Viewer (kite-fonts) that need no GTK, tested by
tests/shell/test_apps_fonts.py: what a font file is (fontconfig's fc-scan,
and the font's own name table for the copyright and the designer), which
fonts are installed (fc-list), and installing or removing them.

Where fonts go, as on Windows ("Install" and "Install for all users"):

    for you        ~/.local/share/fonts            (XDG_DATA_HOME/fonts)
    for everyone   /usr/local/share/fonts/kite     (root: pkexec kite-font-install)

Only fonts in those two folders can be uninstalled here; the fonts KiteOS
and Debian's packages bring (/usr/share/fonts) are never touched.
After a change, `fc-cache` brings that one folder's cache up to date; apps
see the font the next time fontconfig looks (at once in new apps).
"""
import collections
import filecmp
import os
import shutil
import struct
import subprocess
import zlib

EXTENSIONS = (".ttf", ".otf", ".ttc", ".otc", ".woff", ".woff2")
# the font types a double-click in Files opens with Font Viewer (canonical
# names and the aliases other systems still write)
MIME_TYPES = ("font/ttf", "font/otf", "font/collection", "font/woff", "font/woff2", "application/x-font-ttf",
              "application/x-font-otf", "application/vnd.ms-opentype", "application/font-woff",
              "application/x-font-truetype", "application/x-font-opentype")
MAGIC = {b"\x00\x01\x00\x00": "ttf", b"true": "ttf", b"OTTO": "otf", b"ttcf": "ttc", b"wOFF": "woff",
         b"wOF2": "woff2"}
MAX_BYTES = 100 * 1024 * 1024       # the largest font file accepted (big CJK collections are ~30 MB)
SYSTEM_DIR = "/usr/local/share/fonts/kite"
HELPER = "/usr/lib/kite/kite-font-install"
SAMPLE = "The quick brown fox jumps over the lazy dog. 1234567890"
SIZES = (12, 18, 24, 36, 48, 60, 72)
CHARSET_LINES = ("abcdefghijklmnopqrstuvwxyz", "ABCDEFGHIJKLMNOPQRSTUVWXYZ",
                 "1234567890.:,;'\"(!?)+-*/=")

Face = collections.namedtuple("Face", "file index family style fullname version postscript format variable charset")
Installed = collections.namedtuple("Installed", "file index family style")


# ------------------------------------------------------------------ files --
def is_font_name(path):
    return os.path.splitext(path)[1].lower() in EXTENSIONS


def kind_of(head):
    """'ttf', 'otf', 'ttc', 'woff' or 'woff2' from a file's first 4 bytes, else None."""
    return MAGIC.get(bytes(head[:4]))


def looks_like_font(path):
    """A regular file with a font's name and a font's first bytes."""
    if not is_font_name(path) or not os.path.isfile(path):
        return False
    try:
        with open(path, "rb") as f:
            return kind_of(f.read(4)) is not None
    except OSError:
        return False


def user_dir():
    data = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(data, "fonts")


def system_dir():
    return os.environ.get("KITE_FONTS_SYSTEM_DIR", SYSTEM_DIR)


def helper():
    return os.environ.get("KITE_FONT_INSTALL", HELPER)


def inside(path, folder):
    """PATH is in FOLDER (both resolved: a link cannot lead out)."""
    try:
        real, top = os.path.realpath(path), os.path.realpath(folder)
    except OSError:
        return False
    return real.startswith(top.rstrip(os.sep) + os.sep)


def where(path):
    """'user', 'system' (KiteOS's folder for every account) or 'os' (fonts
    that came with the system: never removed here)."""
    if inside(path, user_dir()):
        return "user"
    if inside(path, system_dir()):
        return "system"
    return "os"


# ---------------------------------------------------------------- fc-scan --
FIELDS = ("file", "index", "family[0]", "style[0]", "fullname[0]", "fontversion", "postscriptname", "fontformat",
          "variable", "charset")
SEP, END = "\x1f", "\x1e"


def scan_format():
    return SEP.join("%{" + f + "}" for f in FIELDS) + END


def version_text(value):
    """fontconfig's fontversion is a 16.16 number: 65602 -> '1.001'."""
    try:
        n = int(value)
    except (TypeError, ValueError):
        return ""
    if n <= 0:
        return ""
    return "%.3f" % (n / 65536.0)


def parse_scan(text):
    """[Face] from `fc-scan --format scan_format()` output."""
    faces = []
    for record in text.split(END):
        if not record.strip():
            continue
        parts = record.split(SEP)
        if len(parts) != len(FIELDS):
            continue
        file, index, family, style, fullname, version, ps, fmt, variable, charset = parts
        try:
            index = int(index)
        except ValueError:
            index = 0
        faces.append(Face(file, index, unescape(family), unescape(style), unescape(fullname),
                          version_text(version), ps, fmt, variable.strip() == "True", charset.strip()))
    return faces


def unescape(value):
    """fc's format escapes a few characters with a backslash."""
    return value.replace("\\\\", "\x00").replace("\\", "").replace("\x00", "\\")


def run(argv, timeout=60):
    """(status, output) of a command; (127, '') when it cannot run."""
    try:
        r = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           timeout=timeout)
        return r.returncode, r.stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return 127, ""


def run_all(argv, timeout=600):
    """(status, what it printed and said) of a command: for the root helper,
    whose reasons come on stderr."""
    try:
        r = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           timeout=timeout)
        return r.returncode, r.stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return 127, ""


def scan(paths, runner=run):
    """[Face] of the font files PATHS (a collection gives several); a file
    that is not a font gives none."""
    paths = [p for p in paths if is_font_name(p)]
    if not paths:
        return []
    _rc, out = runner(["fc-scan", "--format", scan_format()] + list(paths))
    return tidy(parse_scan(out))


def tidy(faces):
    """fc-scan lists a variable font three ways: its named instances (an
    index past 0xFFFF), its default instance and the variable font itself
    (no style). Keep one face per font in the file: the variable one only
    when nothing else stands for it, called "Variable"."""
    faces = [f for f in faces if f.index < 0x10000]
    plain = {(f.file, f.index) for f in faces if not f.variable}
    out = []
    for f in faces:
        if f.variable:
            if (f.file, f.index) in plain:
                continue
            f = f._replace(style=f.style or "Variable")
        out.append(f)
    return out


def charset_ranges(text):
    """[(first, last)] code points from fontconfig's charset text ("20-7e a0")."""
    out = []
    for part in text.split():
        a, _sep, b = part.partition("-")
        try:
            first = int(a, 16)
            out.append((first, int(b, 16) if b else first))
        except ValueError:
            continue
    return out


def covers(ranges, text):
    """How many of TEXT's characters (spaces left out) the ranges hold."""
    chars = [ord(c) for c in text if not c.isspace()]
    return sum(1 for c in chars if any(a <= c <= b for a, b in ranges))


def sample_text(ranges, sample=SAMPLE):
    """The sample sentence when the font has most of its letters; else the
    font's own first characters (a symbol or another script's font)."""
    if not ranges or covers(ranges, sample) >= 0.8 * len([c for c in sample if not c.isspace()]):
        return sample
    chars = []
    for a, b in ranges:
        for c in range(max(a, 0x21), b + 1):
            if 0xD800 <= c <= 0xDFFF or c in (0xFFFE, 0xFFFF):
                continue
            chars.append(chr(c))
            if len(chars) >= 40:
                return " ".join("".join(chars[i:i + 10]) for i in range(0, len(chars), 10))
    return " ".join("".join(chars[i:i + 10]) for i in range(0, len(chars), 10)) or sample


# ------------------------------------------------------- the name table --
NAME_IDS = {0: "copyright", 1: "family", 2: "style", 4: "fullname", 5: "version", 8: "manufacturer",
            9: "designer", 10: "description", 11: "vendor_url", 12: "designer_url", 13: "licence", 14: "licence_url"}


def _tables(data, offset):
    """{tag: (offset, length)} of the SFNT font at OFFSET."""
    num = struct.unpack_from(">H", data, offset + 4)[0]
    out = {}
    for i in range(num):
        tag, _check, off, length = struct.unpack_from(">4sLLL", data, offset + 12 + 16 * i)
        out[tag] = (off, length)
    return out


NAME_TABLE_MAX = 16 * 1024 * 1024      # a name table is a few KB; past this it is not one


def _woff_table(data, want, limit=NAME_TABLE_MAX):
    """The bytes of table WANT of a WOFF 1 font (each table zlib-packed).
    Unpacked to at most the size the font says, and never past LIMIT: a
    file that unpacks to more (a "zip bomb") is refused with ValueError."""
    num = struct.unpack_from(">H", data, 12)[0]
    for i in range(num):
        tag, off, comp, orig, _check = struct.unpack_from(">4sLLLL", data, 44 + 20 * i)
        if tag == want:
            raw = data[off:off + comp]
            if comp >= orig:
                return raw
            if orig > limit:
                raise ValueError("the table says it is too large")
            unpack = zlib.decompressobj()
            table = unpack.decompress(raw, orig)
            if unpack.unconsumed_tail or len(table) != orig:
                raise ValueError("the table unpacks to another size than it says")
            return table
    return None


def _decode(platform, encoding, raw):
    if platform == 3 or platform == 0:
        return raw.decode("utf-16-be", "replace")
    if platform == 1 and encoding == 0:
        return raw.decode("mac_roman", "replace")
    return None


def parse_name_table(table):
    """{key: text} of a 'name' table, English (or the first language) first."""
    fmt, count, strings = struct.unpack_from(">HHH", table, 0)
    found = {}
    for i in range(count):
        platform, encoding, language, name_id, length, off = struct.unpack_from(">HHHHHH", table, 6 + 12 * i)
        key = NAME_IDS.get(name_id)
        if key is None:
            continue
        text = _decode(platform, encoding, table[strings + off:strings + off + length])
        if not text:
            continue
        english = (platform == 3 and language == 0x409) or (platform == 1 and language == 0)
        rank = 0 if english and platform == 3 else 1 if english else 2
        if key not in found or rank < found[key][0]:
            found[key] = (rank, text.strip())
    return {k: v for k, (_r, v) in found.items()}


def name_table(path, index=0, limit=MAX_BYTES):
    """The font's own words about itself (copyright, designer, version,
    licence...), read from its 'name' table; {} for WOFF 2 (Brotli-packed)
    or anything that cannot be read."""
    try:
        with open(path, "rb") as f:
            # read(n) sets aside n bytes first: ask for what the file holds
            data = f.read(min(os.fstat(f.fileno()).st_size, limit))
        kind = kind_of(data)
        if kind == "woff":
            table = _woff_table(data, b"name")
            return parse_name_table(table) if table else {}
        if kind == "ttc":
            count = struct.unpack_from(">L", data, 8)[0]
            if not 0 <= index < count:
                index = 0
            offset = struct.unpack_from(">L", data, 12 + 4 * index)[0]
        elif kind in ("ttf", "otf"):
            offset = 0
        else:
            return {}
        tables = _tables(data, offset)
        if b"name" not in tables:
            return {}
        off, length = tables[b"name"]
        return parse_name_table(data[off:off + length])
    except (OSError, struct.error, zlib.error, ValueError):
        return {}


# ------------------------------------------------------------- installed --
LIST_FIELDS = ("file", "index", "family[0]", "style[0]")


def parse_list(text):
    out = []
    for record in text.split(END):
        parts = record.split(SEP)
        if len(parts) != len(LIST_FIELDS) or not parts[0]:
            continue
        try:
            index = int(parts[1])
        except ValueError:
            index = 0
        out.append(Installed(parts[0], index, unescape(parts[2]), unescape(parts[3])))
    return out


def installed(runner=run):
    """[Installed] of every font fontconfig knows."""
    _rc, out = runner(["fc-list", "--format", SEP.join("%{" + f + "}" for f in LIST_FIELDS) + END])
    return [i for i in parse_list(out) if i.index < 0x10000]


def _key(family, style):
    return (family or "").strip().lower(), (style or "").strip().lower()


def same_face(face, known):
    """The installed fonts that are FACE (same family and style), the file
    itself excepted when it is an installed file already."""
    want = _key(face.family, face.style)
    return [i for i in known if _key(i.family, i.style) == want]


def state_of(faces, known):
    """'new' (none installed), 'installed' (all are) or 'some', and the
    installed files of those faces."""
    files, hits = [], 0
    for face in faces:
        found = same_face(face, known)
        if found:
            hits += 1
            files.extend(i.file for i in found if i.file not in files)
    state = "new" if not hits else "installed" if hits == len(faces) else "some"
    return state, files


def families(known):
    """[(family, [Installed])] sorted by name, for the Fonts list in Settings."""
    out = collections.OrderedDict()
    for i in sorted(known, key=lambda i: (i.family.lower(), i.style.lower())):
        if i.family:
            out.setdefault(i.family, []).append(i)
    return list(out.items())


def removable_files(files):
    """The files of FILES that can be uninstalled here, by where they are."""
    return [f for f in files if where(f) in ("user", "system")]


# ------------------------------------------------------- install, remove --
def free_name(folder, name):
    """NAME, or 'stem (2).ext' when the folder has another file so called."""
    stem, ext = os.path.splitext(name)
    candidate, n = name, 1
    while os.path.lexists(os.path.join(folder, candidate)):
        n += 1
        candidate = "%s (%d)%s" % (stem, n, ext)
    return candidate


def refresh_cache(folder, runner=run):
    """fc-cache on that one folder (not the whole system)."""
    if os.path.isdir(folder):
        runner(["fc-cache", folder], timeout=300)


def install_user(paths, runner=run, folder=None):
    """Copy the font files PATHS into the account's font folder (a file
    that is already there, the same, is not copied twice); then fc-cache.
    Returns ([installed paths], [(path, why)] not installed)."""
    folder = folder or user_dir()
    done, failed = [], []
    for path in paths:
        if not looks_like_font(path):
            failed.append((path, "not a font file"))
            continue
        try:
            os.makedirs(folder, exist_ok=True)
            name = os.path.basename(path)
            target = os.path.join(folder, name)
            if os.path.isfile(target) and filecmp.cmp(path, target, shallow=False):
                done.append(target)
                continue
            target = os.path.join(folder, free_name(folder, name))
            shutil.copyfile(path, target)
            os.chmod(target, 0o644)
            done.append(target)
        except OSError as e:
            failed.append((path, e.strerror or str(e)))
    if done:
        refresh_cache(folder, runner)
    return done, failed


def uninstall_user(files, runner=run, folder=None):
    """Delete FILES that are in the account's font folder (anything else is
    refused); then fc-cache. Returns ([removed], [(path, why)])."""
    folder = folder or user_dir()
    done, failed = [], []
    for path in files:
        if not inside(path, folder) or os.path.islink(path):
            failed.append((path, "not one of your fonts"))
            continue
        try:
            os.unlink(path)
            done.append(path)
        except OSError as e:
            failed.append((path, e.strerror or str(e)))
    if done:
        refresh_cache(folder, runner)
    return done, failed


def install_system(paths, runner=run_all):
    """For every account, through pkexec kite-font-install: (ok, words)."""
    rc, out = runner(["pkexec", helper(), "install"] + [os.path.abspath(p) for p in paths], timeout=600)
    return rc == 0, _pkexec_words(rc) if rc in (126, 127) else out.strip()


def uninstall_system(files, runner=run_all):
    names = [os.path.basename(f) for f in files if where(f) == "system"]
    if not names:
        return False, "Nothing to remove"
    rc, out = runner(["pkexec", helper(), "remove"] + names, timeout=600)
    return rc == 0, _pkexec_words(rc) if rc in (126, 127) else out.strip()


def _pkexec_words(rc):
    if rc in (126, 127):
        return "Not done: the password was not given."
    return "" if rc == 0 else "Not done (status %d)." % rc
