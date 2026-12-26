"""What Appearance and Apps choose from: wallpapers, icon themes, the apps
that can open a kind of file. No GTK here (Gio is used for the apps).
"""
import os

from . import util

PICTURES = (".jpg", ".jpeg", ".png", ".webp")
TEXT_SIZES = ((0.9, "Small"), (1.0, "Normal"), (1.1, "Large"), (1.25, "Larger"), (1.5, "Largest"))
CURSOR_SIZES = ((24, "Normal"), (32, "Large"), (48, "Larger"), (64, "Largest"))
PREFERRED_ICONS = ("KiteOS", "Adwaita")
HIDDEN_ICONS = {"hicolor", "default", "locolor", "HighContrast", "ContrastHigh"}


def backgrounds_dir():
    return os.environ.get("KITE_BACKGROUNDS", "/usr/share/backgrounds/kite")


def wallpapers(folder=None):
    """[(path, name)] of KiteOS's wallpapers: the pictures of the folder
    without the login screen's own ("login-*"), by name."""
    folder = folder or backgrounds_dir()
    try:
        names = sorted(os.listdir(folder), key=str.lower)
    except OSError:
        return []
    out = []
    for name in names:
        stem, ext = os.path.splitext(name)
        if ext.lower() in PICTURES and not stem.startswith("login-"):
            out.append((os.path.join(folder, name), stem.replace("-", " ").replace("_", " ").capitalize()))
    return out


def nearest(choices, value):
    """The choice (first item of each pair) closest to VALUE."""
    return min((c for c, _ in choices), key=lambda c: abs(c - value))


def icon_dirs():
    data = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    system = (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
    dirs = [os.path.expanduser("~/.icons"), os.path.join(data, "icons")]
    dirs += [os.path.join(d, "icons") for d in system if d]
    seen, out = set(), []
    for d in dirs:
        if d not in seen:
            seen.add(d)
            out.append(d)
    return out


def read_index(path):
    """The [Icon Theme] keys of an index.theme file."""
    keys, inside = {}, False
    for line in util.read_text(path).splitlines():
        line = line.strip()
        if line.startswith("["):
            if inside:
                break
            inside = line == "[Icon Theme]"
        elif inside and "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            keys[k.strip()] = v.strip()
    return keys


def icon_themes(dirs=None):
    """[(id, name)] of the icon themes that hold app icons (not the ones
    that are only mouse pointers): KiteOS's and Adwaita first, then by name."""
    found = {}
    for folder in dirs or icon_dirs():
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for name in names:
            if name in found or name in HIDDEN_ICONS:
                continue
            index = read_index(os.path.join(folder, name, "index.theme"))
            if not index.get("Directories") or index.get("Hidden", "false").lower() == "true":
                continue
            found[name] = index.get("Name") or name
    order = {name: i for i, name in enumerate(PREFERRED_ICONS)}
    return sorted(found.items(), key=lambda item: (order.get(item[0], len(order)), item[1].lower()))


# -------------------------------------------------------------- default apps --
# (key, title, the kind that decides which apps are offered, every kind set)
DEFAULT_APPS = (
    ("browser", "Web browser", "x-scheme-handler/http",
     ("x-scheme-handler/http", "x-scheme-handler/https", "text/html", "application/xhtml+xml")),
    ("mail", "Email", "x-scheme-handler/mailto", ("x-scheme-handler/mailto",)),
    ("files", "File manager", "inode/directory", ("inode/directory",)),
    ("text", "Text editor", "text/plain", ("text/plain",)),
    ("images", "Image viewer", "image/jpeg",
     ("image/jpeg", "image/png", "image/gif", "image/webp", "image/bmp", "image/svg+xml", "image/tiff",
      "image/avif", "image/heif", "image/heic")),
    ("video", "Video player", "video/mp4",
     ("video/mp4", "video/x-matroska", "video/webm", "video/quicktime", "video/x-msvideo", "video/mpeg",
      "video/ogg")),
    ("music", "Music player", "audio/mpeg",
     ("audio/mpeg", "audio/flac", "audio/ogg", "audio/x-wav", "audio/mp4", "audio/aac", "audio/x-vorbis+ogg",
      "audio/opus")),
)


def apps_for(kind):
    """([(desktop id, name)], id of the default or None) for a kind of file."""
    from gi.repository import Gio
    apps = []
    for app in Gio.AppInfo.get_all_for_type(kind):
        if app.get_id() and app.should_show() and app.get_id() not in [a[0] for a in apps]:
            apps.append((app.get_id(), app.get_display_name() or app.get_name()))
    default = Gio.AppInfo.get_default_for_type(kind, kind.startswith("x-scheme-handler/"))
    default_id = default.get_id() if default is not None else None
    if default_id and default_id not in [a[0] for a in apps]:
        apps.insert(0, (default_id, default.get_display_name() or default.get_name()))
    return sorted(apps, key=lambda a: a[1].lower()), default_id


def set_default_app(desktop_id, kinds):
    """Make an app the one that opens every kind in KINDS; the kinds it
    could not be set for are returned."""
    from gi.repository import Gio, GLib
    app = Gio.DesktopAppInfo.new(desktop_id)
    failed = []
    if app is None:
        return list(kinds)
    for kind in kinds:
        try:
            app.set_as_default_for_type(kind)
        except GLib.Error:
            failed.append(kind)
    return failed


# ------------------------------------------------------------ accent colour --
# Preset accents, as Windows 11 offers a palette: calm, professional colours,
# each dark enough for white text on a button (4.5:1, WCAG AA), so kite-accent
# uses them unchanged. desktop.json "accent" holds the one chosen; without it
# the accent comes from the wallpaper.
ACCENTS = (("#0078D4", "Blue"), ("#2D7D9A", "Steel blue"), ("#038387", "Teal"), ("#107C10", "Green"),
           ("#986F0B", "Gold"), ("#CA5010", "Orange"), ("#D13438", "Red"), ("#C30052", "Raspberry"),
           ("#B146C2", "Orchid"), ("#744DA9", "Purple"), ("#515C6B", "Slate"))


def parse_colour(text):
    """"#rrggbb" or "#rgb" (any case, # optional) as "#RRGGBB", or None."""
    text = (text or "").strip().lstrip("#")
    if len(text) == 3:
        text = "".join(c * 2 for c in text)
    if len(text) != 6 or any(c not in "0123456789abcdefABCDEF" for c in text):
        return None
    return "#" + text.upper()


def contrast_with_white(colour):
    """The contrast ratio of white text on COLOUR ("#RRGGBB")."""
    def lin(c):
        c = c / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    rgb = [int(colour[i:i + 2], 16) for i in (1, 3, 5)]
    lum = 0.2126 * lin(rgb[0]) + 0.7152 * lin(rgb[1]) + 0.0722 * lin(rgb[2])
    return 1.05 / (lum + 0.05)


def chosen_accent(desktop):
    """The accent chosen in Settings ("#RRGGBB"), or None: from the wallpaper."""
    return parse_colour(desktop.get("accent")) if isinstance(desktop.get("accent"), str) else None


# ------------------------------------------------------------ pointer, fonts --
def cursor_themes(dirs=None):
    """[(id, name)] of the installed mouse pointer themes (an icon theme
    folder with a cursors/ folder), Adwaita first."""
    found = {}
    for folder in dirs or icon_dirs():
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for name in names:
            if name in found or name == "default" or not os.path.isdir(os.path.join(folder, name, "cursors")):
                continue
            found[name] = read_index(os.path.join(folder, name, "index.theme")).get("Name") or name
    return sorted(found.items(), key=lambda item: (item[0] != "Adwaita", item[1].lower()))


FONT_SIZES = (9, 10, 11, 12, 13)


def split_font(text, default=("Inter", 10)):
    """A GSettings font ("Inter Semi-Bold 10") as (family and style, size)."""
    parts = (text or "").strip().rsplit(" ", 1)
    if len(parts) == 2:
        try:
            size = float(parts[1])
            return parts[0], int(size) if size == int(size) else size
        except ValueError:
            pass
    return (text or "").strip() or default[0], default[1]


def join_font(family, size):
    return "%s %s" % (family, ("%g" % float(size)))


# ----------------------------------------------------------- the desktop --
# The shell's own choices (kite-shell-config set kite-shell KEY VALUE; the
# shell reads them from shell.ini).
FITS = (("fill", "Fill"), ("fit", "Fit"), ("stretch", "Stretch"), ("centre", "Centre"), ("tile", "Tile"))
SLIDESHOW_MINUTES = ((1, "1 minute"), (10, "10 minutes"), (30, "30 minutes"), (60, "1 hour"),
                     (360, "6 hours"), (1440, "1 day"))


def shell_ini_path():
    return os.path.join(util.config_dir(), "shell.ini")


def shell_choices(path=None):
    """The [kite-shell] keys of shell.ini (the user's choices; defaults are
    left to the reader)."""
    out, inside = {}, False
    for raw in util.read_text(path or shell_ini_path()).splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            inside = line[1:-1].strip() == "kite-shell"
        elif inside and "=" in line:
            key, value = line.split("=", 1)
            out[key.strip()] = value.strip()
    return out


def truthy(value):
    return str(value).strip().lower() in ("true", "1", "yes", "on")


# Hide the taskbar / the dock (kite-shell taskbar_autohide / dock_autohide, read by kiteshell/autohide.py)
AUTOHIDE = (("false", "Never"), ("true", "Always"), ("overlap", "When a window covers it"),
            ("maximized", "When a window is maximised"))


def autohide_choice(value):
    """The AUTOHIDE id for a taskbar_autohide value (the shell's own reading)."""
    from kiteshell import autohide
    return {"off": "false", "always": "true"}.get(autohide.parse_mode(value), autohide.parse_mode(value))


def wallpaper_key(output):
    return "wallpaper_%s" % output


# ------------------------------------------------------------------ fonts --
# Appearance > Fonts lists the installed families (fc-list); Font Viewer
# (kite-fonts) shows one, installs and uninstalls (kiteapps/fonts.py).
FC_FORMAT = "%{family[0]}\x1f%{style[0]}\x1f%{file}\x1f%{charset}\x1e"


def _has_letters(charset, text):
    """True when fontconfig's CHARSET ("20-7e a0-17f") holds every letter
    of TEXT: a family that cannot write its own name (a symbol font) is
    listed in the interface font instead."""
    ranges = []
    for part in charset.split():
        a, _sep, b = part.partition("-")
        try:
            ranges.append((int(a, 16), int(b or a, 16)))
        except ValueError:
            continue
    return all(any(lo <= ord(c) <= hi for lo, hi in ranges) for c in text if c.isalnum())


def parse_font_families(text):
    """[(family, styles, files, readable)] from fc-list FC_FORMAT output, by
    name; READABLE: every one of its fonts has the letters of its name."""
    found = {}
    for record in text.split("\x1e"):
        parts = record.split("\x1f")
        if len(parts) != 4 or not parts[0].strip():
            continue
        family = parts[0].replace("\\", "").strip()
        styles, files, readable = found.setdefault(family, (set(), set(), [True]))
        styles.add(parts[1].replace("\\", "").strip())
        files.add(parts[2])
        if not _has_letters(parts[3], family):
            readable[0] = False
    return [(f, sorted(found[f][0]), sorted(found[f][1]), found[f][2][0]) for f in sorted(found, key=str.lower)]


def read_font_families():
    _rc, out = util.run(["fc-list", "--format", FC_FORMAT], timeout=30)
    return parse_font_families(out)


def font_source(files, home=None):
    """'you' when every file of a family is in the account's font folder,
    'everyone' when in KiteOS's folder for every account, else '' (the
    fonts that came with the system)."""
    data = os.environ.get("XDG_DATA_HOME") or os.path.join(home or os.path.expanduser("~"), ".local", "share")
    mine = os.path.join(data, "fonts") + os.sep
    if files and all(f.startswith(mine) for f in files):
        return "you"
    if files and all(f.startswith("/usr/local/share/fonts/") for f in files):
        return "everyone"
    return ""
