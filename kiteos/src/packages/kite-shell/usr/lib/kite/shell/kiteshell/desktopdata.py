"""The desktop icons' data code, with no GTK (tested by
tests/shell/test_desktop_data.py without a screen).

* where the desktop folder is (XDG user dirs, ~/Desktop by default);
* the icon sizes and the grid: how many cells fit, which cell a point is
  in, where every icon goes (remembered places first, the rest in the first
  free cell from the top left, down the columns, as in Windows);
* moving icons by dragging (a taken or off-screen cell gives the nearest
  free one), the arrow keys, the rubber band;
* sorting (Home and Trash first, then folders, then files);
* names for new items ("New folder (2)");
* ~/.config/kite/desktop.json: the key "icons" is ours, every other key
  (the wallpaper, the taskbar's alignment, removable drives ...) is kept as
  it is when we write;
* the next picture for "Next desktop background".

Positions are kept in cell units ([column, row], floats when Align to grid
is off), so they survive a change of icon size or screen.
"""
import json
import math
import os
import sys
import tempfile

# KiteOS Files' GTK-free modules (names: sorting, conflict names, URIs).
_APPS = os.environ.get("KITE_APPS_LIB") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "apps")
if os.path.isdir(_APPS) and _APPS not in sys.path:
    sys.path.append(_APPS)
for _fallback in ("/usr/lib/kite/apps",):
    if os.path.isdir(_fallback) and _fallback not in sys.path:
        sys.path.append(_fallback)

from kitefiles import engine, names  # noqa: E402

HOME = "::home"
COMPUTER = "::computer"     # the old "This computer" icon, now Home (owner, 2026-12-01)
TRASH = "::trash"
SPECIALS = (HOME, TRASH)

# icon px, cell width, cell height (the highlight fills the cell less 1 px
# on each side; the name is two lines of 9 pt under the icon).
SIZES = {
    "small": (32, 72, 74),     # as wide as medium: names need the room
    "medium": (48, 72, 90),
    "large": (96, 112, 138),
}
SIZE_NAMES = ("large", "medium", "small")
SORT_KEYS = ("name", "size", "type", "date")
MARGIN = 4          # px between the screen's edge (or the bar) and the grid
PICTURES = (".jpg", ".jpeg", ".png", ".webp")

DEFAULTS = {
    "size": "medium",
    "auto_arrange": False,
    "align": True,
    "show": True,
    "sort": "name",
    "positions": {},
}


# ---------------------------------------------------------------- places --

def config_path():
    home = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(home, "kite", "desktop.json")


def desktop_dir(home=None, config_home=None):
    """The XDG desktop folder (user-dirs.dirs), else HOME/Desktop."""
    home = home or os.path.expanduser("~")
    config_home = config_home or os.environ.get("XDG_CONFIG_HOME") or os.path.join(home, ".config")
    try:
        with open(os.path.join(config_home, "user-dirs.dirs"), encoding="utf-8", errors="replace") as f:
            found = names.parse_user_dirs(f.read(), home).get("DESKTOP")
        if found:
            return found
    except OSError:
        pass
    return os.path.join(home, "Desktop")


# ------------------------------------------------------------ desktop.json --

def read_config(path=None):
    """The whole of desktop.json, {} when it is missing or broken."""
    try:
        with open(path or config_path(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_config(path=None, **changes):
    """Merge CHANGES into desktop.json (None removes a key), keep every other
    key, and rename the whole file into place (Settings does the same)."""
    path = path or config_path()
    data = read_config(path)
    for key, value in changes.items():
        if value is None:
            data.pop(key, None)
        else:
            data[key] = value
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".desktop.json.", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(data, indent=2, sort_keys=True) + "\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return data


def icon_settings(data):
    """The "icons" key of desktop.json made whole: every option present and
    of the right type, positions as {id: [x, y]}."""
    raw = data.get("icons") if isinstance(data, dict) else None
    raw = raw if isinstance(raw, dict) else {}
    out = dict(DEFAULTS)
    out["positions"] = {}
    if raw.get("size") in SIZES:
        out["size"] = raw["size"]
    for key in ("auto_arrange", "align", "show"):
        if isinstance(raw.get(key), bool):
            out[key] = raw[key]
    if raw.get("sort") in SORT_KEYS:
        out["sort"] = raw["sort"]
    positions = raw.get("positions")
    if isinstance(positions, dict):
        for key, value in positions.items():
            if (isinstance(key, str) and isinstance(value, (list, tuple)) and len(value) == 2
                    and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
                            and v >= 0 for v in value)):
                out["positions"][key] = [value[0], value[1]]
        # "This computer" became Home: its place carries over.
        if COMPUTER in out["positions"]:
            old = out["positions"].pop(COMPUTER)
            out["positions"].setdefault(HOME, old)
    return out


def save_icons(settings, path=None):
    """Write SETTINGS (as icon_settings returns them) under "icons"."""
    clean = dict(settings)
    clean["positions"] = {k: [round(float(v[0]), 2) if not float(v[0]).is_integer() else int(v[0]),
                              round(float(v[1]), 2) if not float(v[1]).is_integer() else int(v[1])]
                          for k, v in settings.get("positions", {}).items()}
    return write_config(path, icons=clean)


# ------------------------------------------------------------------ grid --

def cell_size(size, text=1.0):
    """(cell width, cell height) for an icon size name; with larger TEXT
    (Settings' text size, 1.25) room for two lines of it and wider words."""
    _icon, width, height = SIZES.get(size, SIZES["medium"])
    more = max(0.0, text - 1.0)
    return int(round(width * (1 + more * 0.6))), height + int(round(2 * 15 * more))


def icon_px(size):
    return SIZES.get(size, SIZES["medium"])[0]


def highlight_radius(height):
    """Corners by size, in kite-ui.css's named steps (docs/DESKTOP2.md):
    xs 3 px up to 27 px high, s 4 px to 35, m 5 px to 43, l 6 px to 59,
    then panel 8 px. Every icon cell (74 to 138 px) is 8 px."""
    for top, radius in ((27, 3), (35, 4), (43, 5), (59, 6)):
        if height <= top:
            return radius
    return 8


def grid_size(width, height, cell, margin=MARGIN):
    """(columns, rows) of CELL = (w, h) that fit WIDTH x HEIGHT, at least 1x1."""
    cw, ch = cell
    cols = max(1, (width - 2 * margin) // cw)
    rows = max(1, (height - 2 * margin) // ch)
    return int(cols), int(rows)


def cell_rect(pos, cell, margin=MARGIN):
    """The pixel rectangle (x, y, w, h) of the cell at POS (cell units)."""
    cw, ch = cell
    return (int(round(margin + pos[0] * cw)), int(round(margin + pos[1] * ch)), cw, ch)


def point_to_cell(x, y, cell, margin=MARGIN, align=True):
    """The cell position for a point (the cell's top-left corner when the
    point is where an icon's top-left goes, so callers pass that)."""
    cw, ch = cell
    fx = max(0.0, (x - margin) / float(cw))
    fy = max(0.0, (y - margin) / float(ch))
    if align:
        return (int(round(fx)), int(round(fy)))
    return (round(fx, 2), round(fy, 2))


def column_major(cols, rows):
    """Every cell, top to bottom, then left to right (Windows' order)."""
    return [(c, r) for c in range(cols) for r in range(rows)]


def _key(pos):
    return (int(round(pos[0])), int(round(pos[1])))


def _clamp(pos, cols, rows):
    return (min(max(pos[0], 0), cols - 1), min(max(pos[1], 0), rows - 1))


def nearest_free(target, taken, cols, rows):
    """The free cell nearest to TARGET (the target itself when free); ties
    go to the earlier cell in column order. None when the grid is full."""
    tx, ty = _clamp(_key(target), cols, rows)
    if (tx, ty) not in taken:
        return (tx, ty)
    best = None
    for c, r in column_major(cols, rows):
        if (c, r) in taken:
            continue
        d = (c - tx) ** 2 + (r - ty) ** 2
        if best is None or d < best[0]:
            best = (d, (c, r))
    return best[1] if best else None


def layout(ids, positions, cols, rows, auto_arrange=False, align=True):
    """Where each of IDS goes: {id: (x, y)} in cell units.

    Auto arrange: in the order of IDS, down the columns. Otherwise a
    remembered place is kept (rounded to the grid when ALIGN; moved into
    view when the screen got smaller; the nearest free cell when it is
    taken), and everything else takes the first free cell in column order.
    With more icons than cells, the last ones share the last cell."""
    cells = column_major(cols, rows)
    out = {}
    taken = set()
    if auto_arrange:
        for i, item in enumerate(ids):
            out[item] = cells[min(i, len(cells) - 1)]
        return out
    later = []
    for item in ids:
        pos = positions.get(item)
        if pos is None:
            later.append(item)
            continue
        if align:
            pos = _clamp(_key(pos), cols, rows)
        else:
            pos = (min(max(float(pos[0]), 0.0), cols - 1.0), min(max(float(pos[1]), 0.0), rows - 1.0))
        key = _key(pos)
        if key in taken:
            free = nearest_free(key, taken, cols, rows)
            if free is None:
                later.append(item)
                continue
            pos = key = free
        out[item] = pos
        taken.add(key)
    free = [c for c in cells if c not in taken]
    for item in later:
        if free:
            pos = free.pop(0)
        else:
            pos = cells[-1]
        out[item] = pos
        taken.add(pos)
    return out


def drop(current, moving, offset, cols, rows, align=True):
    """Icons MOVING dragged by OFFSET (dx, dy in cell units): the new
    {id: position} for everything. Each moved icon lands on its cell, or on
    the nearest free one when that is taken or off the screen; the others
    stay where they are."""
    out = {k: v for k, v in current.items() if k not in moving}
    taken = {_key(v) for v in out.values()}
    # Move them in the order they sit, so a block keeps its shape.
    for item in sorted(moving, key=lambda k: (current[k][0], current[k][1])):
        x, y = current[item]
        target = (x + offset[0], y + offset[1])
        if align:
            target = _key(target)
        inside = 0 <= _key(target)[0] < cols and 0 <= _key(target)[1] < rows
        if not inside or _key(target) in taken:
            free = nearest_free(target, taken, cols, rows)
            target = free if free is not None else (cols - 1, rows - 1)
        elif not align:
            target = (round(min(max(target[0], 0.0), cols - 1.0), 2),
                      round(min(max(target[1], 0.0), rows - 1.0), 2))
        out[item] = target
        taken.add(_key(target))
    return out


def reorder(order, moving, before):
    """Auto arrange: MOVING taken out of ORDER and put back before the item
    BEFORE (at the end when None)."""
    rest = [i for i in order if i not in moving]
    block = [i for i in order if i in moving]
    at = rest.index(before) if before in rest else len(rest)
    return rest[:at] + block + rest[at:]


def hit(positions, x, y, cell, margin=MARGIN):
    """The id whose cell holds the point, the last drawn first; or None."""
    found = None
    for item, pos in positions.items():
        rx, ry, rw, rh = cell_rect(pos, cell, margin)
        if rx + 1 <= x < rx + rw - 1 and ry + 1 <= y < ry + rh - 1:
            found = item
    return found


def in_band(positions, band, cell, margin=MARGIN, icon=48):
    """Ids whose icon or name box touches the rubber band (x, y, w, h)."""
    bx, by, bw, bh = band
    if bw < 0:
        bx, bw = bx + bw, -bw
    if bh < 0:
        by, bh = by + bh, -bh
    out = []
    for item, pos in positions.items():
        rx, ry, rw, rh = cell_rect(pos, cell, margin)
        # The visible part: the icon and its name, not the empty sides.
        rx, rw = rx + 2, rw - 4
        if rx < bx + bw and bx < rx + rw and ry < by + bh and by < ry + rh:
            out.append(item)
    return out


def neighbour(positions, current, direction):
    """The icon the arrow key DIRECTION ("left", "right", "up", "down")
    goes to from CURRENT: the nearest one that way, preferring the same
    column or row. CURRENT itself when there is none; the first icon (top
    left) when nothing is current."""
    if not positions:
        return None
    if current not in positions:
        return min(positions, key=lambda k: (positions[k][0], positions[k][1]))
    cx, cy = positions[current]
    best = None
    for item, (x, y) in positions.items():
        if item == current:
            continue
        dx, dy = x - cx, y - cy
        if direction == "down":
            along, across = dy, dx
        elif direction == "up":
            along, across = -dy, dx
        elif direction == "right":
            along, across = dx, dy
        else:
            along, across = -dx, dy
        if along <= 0.5:
            continue
        score = (abs(across) > 0.5, along + 2 * abs(across))
        if best is None or score < best[0]:
            best = (score, item)
    return best[1] if best else current


def reading_order(positions):
    """Ids in Windows' range order (down the columns), for Shift+click."""
    return sorted(positions, key=lambda k: (round(positions[k][0], 2), round(positions[k][1], 2)))


def select_range(positions, anchor, target):
    order = reading_order(positions)
    if anchor not in order or target not in order:
        return [target] if target in order else []
    a, b = sorted((order.index(anchor), order.index(target)))
    return order[a:b + 1]


# --------------------------------------------------------------- sorting --

def sort_ids(entries, key="name"):
    """Ids in the order of a sort: Home, Trash, then folders, then
    files (names.sort_entries: numbers as numbers, ties by name). Size and
    date sort largest and newest first, as Windows does."""
    specials = [e for e in entries if e.id in SPECIALS]
    specials.sort(key=lambda e: SPECIALS.index(e.id))
    rest = [e for e in entries if e.id not in SPECIALS]
    key = key if key in SORT_KEYS else "name"
    ordered = names.sort_entries(rest, key=key, descending=key in ("size", "date"), folders_first=True)
    return [e.id for e in specials] + [e.id for e in ordered]


# ------------------------------------------------------------- new items --

NEW_FOLDER = "New folder"
NEW_TEXT = "New text document.txt"


def new_name(folder, base, is_dir=False):
    """BASE, or the first free 'BASE (n)' in FOLDER."""
    return names.free_name(base, lambda n: os.path.lexists(os.path.join(folder, n)), is_dir=is_dir)


def rename_check(folder, old, new):
    """Why OLD cannot be renamed to NEW in FOLDER, or None. The same name is
    fine (nothing to do)."""
    problem = names.valid_name(new)
    if problem:
        return problem
    target = os.path.join(folder, new)
    if new != old and os.path.lexists(target) and not engine.same_entry(os.path.join(folder, old), target):
        return "There is already an item called “%s” here." % new
    return None


def stem_length(name, is_dir=False):
    """How much of NAME to select when renaming starts: the part before the
    extension."""
    stem, _ext = names.split_ext(name, is_dir)
    return len(stem)


# ------------------------------------------------------------ scanning ----

class Entry:
    """One file or folder on the desktop (GTK fills in the rest)."""

    def __init__(self, folder, name):
        self.id = name
        self.name = name
        self.path = os.path.join(folder, name)
        try:
            st = os.stat(self.path)
        except OSError:
            st = None
        try:
            lst = os.lstat(self.path)
        except OSError:
            lst = None
        import stat as _stat
        self.is_dir = bool(st and _stat.S_ISDIR(st.st_mode))
        self.is_link = bool(lst and _stat.S_ISLNK(lst.st_mode))
        self.size = st.st_size if st else 0
        self.mtime = st.st_mtime if st else 0
        self.content_type = ""
        self.type_name = ""

    def __repr__(self):
        return "Entry(%r)" % self.name


class Special:
    def __init__(self, ident, name):
        self.id = ident
        self.name = name
        self.path = None
        self.is_dir = True
        self.is_link = False
        self.size = 0
        self.mtime = 0
        self.content_type = ""
        self.type_name = ""


def scan(folder, show_hidden=False):
    """The entries in FOLDER (hidden ones only when asked), unsorted."""
    try:
        listing = os.listdir(folder)
    except OSError:
        return []
    return [Entry(folder, n) for n in listing if show_hidden or not names.is_hidden(n)]


# ------------------------------------------------------------ wallpapers --

def pictures_in(folder):
    try:
        listing = os.listdir(folder)
    except OSError:
        return []
    return sorted(os.path.join(folder, n) for n in listing
                  if n.lower().endswith(PICTURES) and not n.startswith("login-") and not n.startswith("."))


def next_wallpaper(current, folder):
    """The picture after CURRENT in FOLDER (the login screen's own pictures
    left out), going round; the first when CURRENT is not one of them."""
    pictures = pictures_in(folder)
    if not pictures:
        return None
    try:
        i = pictures.index(os.path.abspath(current)) if current else -1
    except ValueError:
        i = -1
    return pictures[(i + 1) % len(pictures)]


def is_picture(content_type, name=""):
    if content_type:
        return content_type.startswith("image/") and content_type not in ("image/x-xcf",)
    return name.lower().endswith(PICTURES + (".gif", ".bmp", ".svg", ".tif", ".tiff"))


PLATE_LIGHT = 0.18     # relative luminance white names can stand on by themselves (4.5 : 1)


def plate(pixels, stride, width, height, limit=PLATE_LIGHT):
    """How strong a black plate (0 none .. 1) a white name needs on a small
    RGB24 picture of what is behind it (cairo's: blue, green, red, unused per
    pixel, little-endian): so much that its light parts (nine in ten are
    darker) come down to LIMIT."""
    def linear(v):
        return v / 3294.6 if v <= 10 else ((v / 255.0 + 0.055) / 1.055) ** 2.4

    def grey(light):
        return 12.92 * light if light <= 0.0031308 else 1.055 * light ** (1 / 2.4) - 0.055
    found = []
    for row in range(height):
        for i in range(row * stride, row * stride + width * 4, 4):
            if i + 2 < len(pixels):
                found.append(0.0722 * linear(pixels[i]) + 0.7152 * linear(pixels[i + 1]) +
                             0.2126 * linear(pixels[i + 2]))
    if not found:
        return 0.0
    light = sorted(found)[len(found) * 9 // 10]
    if light <= limit:
        return 0.0
    return 1.0 - grey(limit) / grey(light)
