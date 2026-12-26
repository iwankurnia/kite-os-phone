"""KiteOS Notes settings of this computer (never synced): where the notes
folder is, Touch draws or Pen only, each tool's colour and width, and the
last notebook. ~/.config/kite/notes.json.

Touch draws / Pen only is kept per computer. It starts as Touch draws;
whenever a pen writes, Notes switches to Pen only by itself (owner,
2026-12-19: "every time a pen writes"; the first time in a session with a
note and Undo). Choosing Touch lasts until the pen writes again."""
import copy
import json
import os

PEN_COLOURS = ("#1b1b1f", "#1d3a8a", "#c62828", "#2e7d32", "#ef6c00", "#7b1fa2")
HIGHLIGHTER_COLOURS = ("#ffd600", "#7cf27c", "#ff80ab", "#80d8ff", "#ffab40")
TEXT_COLOURS = PEN_COLOURS
# what the colours above and the covers' (model.COVERS) are called
COLOUR_NAMES = {"#1b1b1f": "Black", "#1d3a8a": "Dark blue", "#c62828": "Red", "#2e7d32": "Green", "#ef6c00": "Orange",
                "#7b1fa2": "Purple", "#ffd600": "Yellow", "#7cf27c": "Light green", "#ff80ab": "Pink",
                "#80d8ff": "Light blue", "#ffab40": "Light orange", "#2f6fde": "Blue", "#e8890c": "Orange",
                "#2e9e5b": "Green", "#9b3fc4": "Purple", "#d6336c": "Pink", "#0f9aa8": "Turquoise", "#6b7280": "Grey"}
PEN_WIDTHS = (30, 50, 90)               # model units (0.30, 0.50, 0.90 mm)
SHAPE_KINDS = (("line", "Line", "kite-notes-line-symbolic"),
               ("arrow", "Arrow", "kite-notes-arrow-symbolic"),
               ("rectangle", "Rectangle", "kite-notes-rectangle-symbolic"),
               ("ellipse", "Ellipse", "kite-notes-ellipse-symbolic"),
               ("triangle", "Triangle", "kite-notes-triangle-symbolic"))
PEN_STYLES = (("ballpoint", "Ballpoint pen", "kite-notes-ballpoint-symbolic"),
              ("fountain", "Fountain pen", "kite-notes-fountain-symbolic"),
              ("pencil", "Pencil", "kite-notes-pencil-symbolic"),
              ("marker", "Marker", "kite-notes-marker-symbolic"))
# each pen's three widths (fine, medium, bold), model units
STYLE_WIDTHS = {"ballpoint": (30, 50, 90), "fountain": (40, 70, 120), "pencil": (45, 65, 100),
                "marker": (120, 200, 320)}
HIGHLIGHTER_WIDTHS = (300, 500, 800)
ERASER_SIZES = (150, 350, 800)          # radius, model units
# The width sliders (owner, 2026-12-19: "make the stroke width a slider"):
# (smallest, largest) in model units, per pen, the highlighter, shapes and
# the eraser's radius.
# The smallest go down to a hairline (owner: "the smallest is more small").
WIDTH_RANGES = {"ballpoint": (5, 150), "fountain": (8, 200), "pencil": (8, 160), "marker": (30, 500),
                "highlighter": (80, 1200), "shape": (5, 300), "eraser": (40, 1500)}


def width_range(tool, conf):
    """The slider's range for TOOL with its settings CONF."""
    if tool == "pen":
        return WIDTH_RANGES.get(conf.get("style", "ballpoint"), WIDTH_RANGES["ballpoint"])
    return WIDTH_RANGES.get(tool, WIDTH_RANGES["ballpoint"])

DEFAULTS = {
    "folder": None,                     # None: ~/Documents/Notes
    "mode": "touch",                    # "touch": a finger writes; "pen": a finger moves the page
    "tool": "pen",
    "pen": {"colour": PEN_COLOURS[1], "width": 10, "style": "ballpoint"},          # 0.1 mm (owner, 2026-12-19)
    "highlighter": {"colour": HIGHLIGHTER_COLOURS[0], "width": HIGHLIGHTER_WIDTHS[1]},
    "eraser": {"mode": "stroke", "size": ERASER_SIZES[1]},
    "text": {"colour": TEXT_COLOURS[0], "size": 140, "bold": False},
    "shape": {"kind": "rectangle", "colour": PEN_COLOURS[1], "width": PEN_WIDTHS[1]},
    "sync": True,                       # commit and push when the folder is a git repository
    "last": None,                       # the notebook open when the app was closed
    "zoom": {},                         # notebook id -> zoom
}


def path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "kite", "notes.json")


def default_folder():
    try:
        from gi.repository import GLib
        docs = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOCUMENTS)
    except Exception:                   # noqa: BLE001
        docs = None
    if not docs or os.path.realpath(docs) == os.path.realpath(os.path.expanduser("~")):
        docs = os.path.join(os.path.expanduser("~"), "Documents")
    return os.path.join(docs, "Notes")


def load():
    prefs = copy.deepcopy(DEFAULTS)
    try:
        with open(path(), encoding="utf-8") as f:
            saved = json.load(f)
    except (OSError, ValueError):
        saved = {}
    if isinstance(saved, dict):
        for key, value in saved.items():
            if key in prefs and isinstance(prefs[key], dict) and isinstance(value, dict):
                prefs[key].update(value)
            elif key in prefs:
                prefs[key] = value
    if prefs["mode"] not in ("touch", "pen"):
        prefs["mode"] = "touch"
    if prefs["tool"] not in ("pen", "highlighter", "eraser", "lasso", "shape", "text"):
        prefs["tool"] = "pen"
    if prefs["shape"].get("kind") not in [k for k, _n, _i in SHAPE_KINDS]:
        prefs["shape"]["kind"] = "rectangle"
    if prefs["pen"].get("style") not in STYLE_WIDTHS:
        prefs["pen"]["style"] = "ballpoint"
    for tool, key in (("pen", "width"), ("highlighter", "width"), ("shape", "width"), ("eraser", "size")):
        lo, hi = width_range(tool, prefs[tool])
        try:
            prefs[tool][key] = int(min(hi, max(lo, int(prefs[tool].get(key, lo)))))
        except (TypeError, ValueError):
            prefs[tool][key] = lo
    if prefs["eraser"].get("mode") not in ("stroke", "partial"):
        prefs["eraser"]["mode"] = "stroke"
    return prefs


def save(prefs):
    target = path()
    os.makedirs(os.path.dirname(target), exist_ok=True)
    tmp = target + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(prefs, f, indent=2, sort_keys=True)
    os.replace(tmp, target)


def folder(prefs):
    return prefs.get("folder") or default_folder()
