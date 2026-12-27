"""The screens, as wlr-randr reports them. No GTK here.

    outputs = read_outputs()          # [] when the compositor cannot be asked
    out = outputs[0]
    out["name"], out["enabled"], out["scale"], out["transform"], out["position"]
    resolutions(out)                  # [(1920, 1080), (1366, 768), ...] largest first
    refresh_rates(out, 1920, 1080)    # [60.0, 48.0]
    mode_value(1920, 1080, 60.0)      # "1920x1080@60000": what Wayfire's [output:NAME] mode takes

`wlr-randr --json` is used where this version has it; otherwise its text is
parsed. Changes are not made here: the page calls kite-shell-config.
"""
import json
import os
import re
import struct

from . import util

TRANSFORMS = (("normal", "Landscape"), ("90", "Portrait (turned right)"),
              ("180", "Landscape (upside down)"), ("270", "Portrait (turned left)"))
SCALES = (1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0)
SIDES = ("right", "left", "above", "below")     # where the second screen is beside the first
MIN_LOGICAL_WIDTH = 800           # a scale that leaves less than this is not offered
MIN_LOGICAL_WIDTH_UPRIGHT = 360   # the same for a screen taller than wide (a phone's)


def _output(name):
    return {"name": name, "description": "", "make": "", "model": "", "serial": "", "enabled": True, "modes": [],
            "position": (0, 0), "transform": "normal", "scale": 1.0, "physical": (0, 0)}


def parse_json(text):
    """The outputs from `wlr-randr --json`; raises ValueError on other text."""
    data = json.loads(text)
    if not isinstance(data, list):
        raise ValueError("not a list of outputs")
    outputs = []
    for item in data:
        out = _output(str(item.get("name", "")))
        out["description"] = item.get("description") or ""
        out["make"] = item.get("make") or ""
        out["model"] = item.get("model") or ""
        out["serial"] = item.get("serial") or ""
        out["enabled"] = bool(item.get("enabled", True))
        size = item.get("physical_size") or {}
        out["physical"] = (int(size.get("width", 0) or 0), int(size.get("height", 0) or 0))
        for m in item.get("modes") or []:
            out["modes"].append({"width": int(m.get("width", 0)), "height": int(m.get("height", 0)),
                                 "refresh": float(m.get("refresh", 0) or 0),
                                 "preferred": bool(m.get("preferred")), "current": bool(m.get("current"))})
        pos = item.get("position") or {}
        out["position"] = (int(pos.get("x", 0) or 0), int(pos.get("y", 0) or 0))
        out["transform"] = str(item.get("transform") or "normal")
        out["scale"] = float(item.get("scale") or 1.0)
        outputs.append(out)
    return told_apart(outputs)


def told_apart(outputs):
    """OUTPUTS; two monitors of one make and model that tell no serial number (or the same) are twins: only the
    connector tells which is which (kite-screens does the same for their windows)."""
    ids = [screen_id(out) for out in outputs]
    for out, ident in zip(outputs, ids):
        out["twin"] = ids.count(ident) > 1
    return outputs


_MODE = re.compile(r"^\s+(\d+)x(\d+)(?: px)?(?:, ([\d.]+) Hz)?(?: \(([^)]*)\))?\s*$")


def parse_text(text):
    """The outputs from wlr-randr's plain listing."""
    outputs, out, in_modes = [], None, False
    for line in text.splitlines():
        if not line.strip():
            continue
        if not line[0].isspace():
            name, _, rest = line.partition(" ")
            out = _output(name)
            out["description"] = rest.strip().strip('"')
            outputs.append(out)
            in_modes = False
            continue
        if out is None:
            continue
        mode = _MODE.match(line)
        if in_modes and mode:
            flags = [f.strip() for f in (mode.group(4) or "").split(",")]
            out["modes"].append({"width": int(mode.group(1)), "height": int(mode.group(2)),
                                 "refresh": float(mode.group(3) or 0), "preferred": "preferred" in flags,
                                 "current": "current" in flags})
            continue
        key, _, value = line.strip().partition(":")
        value = value.strip()
        in_modes = key == "Modes"
        if key == "Enabled":
            out["enabled"] = value == "yes"
        elif key == "Make":
            out["make"] = "" if value == "(null)" else value
        elif key == "Model":
            out["model"] = "" if value == "(null)" else value
        elif key == "Physical size":
            m = re.match(r"(\d+)x(\d+)", value)
            if m:
                out["physical"] = (int(m.group(1)), int(m.group(2)))
        elif key == "Position":
            m = re.match(r"(-?\d+),\s*(-?\d+)", value)
            if m:
                out["position"] = (int(m.group(1)), int(m.group(2)))
        elif key == "Transform":
            out["transform"] = value or "normal"
        elif key == "Scale":
            try:
                out["scale"] = float(value)
            except ValueError:
                pass
    return told_apart(outputs)


def parse(text):
    """Either form of wlr-randr's output."""
    if text.lstrip().startswith("["):
        try:
            return parse_json(text)
        except (ValueError, TypeError, AttributeError):
            return []
    return parse_text(text)


def read_outputs():
    rc, text = util.run(["wlr-randr", "--json"])
    if rc == 0 and text.lstrip().startswith("["):
        return parse(text)
    rc, text = util.run(["wlr-randr"])
    return parse_text(text) if rc == 0 else []


# ------------------------------------------------------------------ modes --
def current_mode(out):
    """The mode in use, else the preferred one, else the first; None without modes."""
    for flag in ("current", "preferred"):
        for mode in out["modes"]:
            if mode[flag]:
                return mode
    return out["modes"][0] if out["modes"] else None


def resolutions(out):
    """Every (width, height) the screen offers, largest first."""
    sizes = {(m["width"], m["height"]) for m in out["modes"]}
    return sorted(sizes, key=lambda s: (s[0] * s[1], s[0]), reverse=True)


def refresh_rates(out, width, height):
    """The refresh rates (Hz) offered at a resolution, highest first; rates
    that read the same to a person (59.94 and 59.95) are listed once."""
    seen, rates = set(), []
    for m in sorted(out["modes"], key=lambda m: m["refresh"], reverse=True):
        if (m["width"], m["height"]) != (width, height):
            continue
        label = rate_label(m["refresh"])
        if label not in seen:
            seen.add(label)
            rates.append(m["refresh"])
    return rates


def rate_label(hz):
    text = ("%.2f" % hz).rstrip("0").rstrip(".")
    return "%s Hz" % text


def mode_value(width, height, refresh=None):
    """A mode as Wayfire's [output:NAME] `mode` option takes it (the rate in
    mHz, so 59.94 Hz is not mistaken for 60)."""
    if refresh:
        return "%dx%d@%d" % (width, height, round(refresh * 1000))
    return "%dx%d" % (width, height)


def parse_mode_value(value):
    """(width, height, Hz or None) from a Wayfire mode value; None for
    "auto", "off", "mirror X" and anything else."""
    m = re.match(r"^\s*(\d+)\s*x\s*(\d+)(?:@(\d+))?\s*$", value or "")
    if not m:
        return None
    rate = int(m.group(3)) if m.group(3) else None
    if rate is not None:
        rate = rate / 1000.0 if rate >= 1000 else float(rate)
    return int(m.group(1)), int(m.group(2)), rate


def scale_label(scale):
    return "%d %%" % round(scale * 100)


def scale_choices(width, height=0):
    """The scales worth offering for a screen of this many pixels."""
    least = MIN_LOGICAL_WIDTH_UPRIGHT if 0 < width < height else MIN_LOGICAL_WIDTH
    choices = [s for s in SCALES if width / s >= least]
    return choices or [1.0]


def _single(value):
    """VALUE as the compositor's single-precision number."""
    return struct.unpack("f", struct.pack("f", value))[0]


def logical_size(out, mode=None):
    """The room the screen takes on the desktop: pixels over scale, turned.
    The fraction is dropped, as wlroots does (wlr_output_effective_resolution):
    rounded up, the next screen would begin a pixel too far away for the
    pointer to get across."""
    mode = mode or current_mode(out)
    if not mode:
        return 0, 0
    scale = _single(out["scale"] or 1.0)
    w, h = (int(_single(mode[k] / scale)) for k in ("width", "height"))
    if out["transform"] in ("90", "270", "flipped-90", "flipped-270"):
        w, h = h, w
    return w, h


# ----------------------------------------------------------- two screens --
def screen_id(out):
    """Which screen this is, whatever it is plugged into: maker, model and
    serial number (the connector for one that tells none of them, and beside
    them for one of two that say the same: told_apart)."""
    parts = [str(out.get(k) or "").strip() for k in ("make", "model", "serial")]
    parts = ["" if p.lower() == "unknown" else p for p in parts]
    if not any(parts):
        return str(out.get("name", ""))
    return "|".join(parts + ([str(out.get("name", ""))] if out.get("twin") else []))


def box(out):
    """(x, y, width, height) on the desktop."""
    return tuple(out["position"]) + logical_size(out)


def side_of(a, b):
    """The side of box A that box B touches ("right", "left", "above",
    "below"), so that the pointer gets across; None when they overlap or
    there is a gap (or only a corner) between them."""
    (ax, ay, aw, ah), (bx, by, bw, bh) = a, b
    beside = ay < by + bh and by < ay + ah
    over = ax < bx + bw and bx < ax + aw
    if beside and bx == ax + aw:
        return "right"
    if beside and bx + bw == ax:
        return "left"
    if over and by + bh == ay:
        return "above"
    if over and by == ay + ah:
        return "below"
    return None


def overlap(a, b):
    (ax, ay, aw, ah), (bx, by, bw, bh) = a, b
    return ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah


def places(first, second, where):
    """((x, y), (x, y)) for screens of the sizes FIRST and SECOND, the second
    to the WHERE of the first, touching it. Beside each other they line up
    at the top, one above the other in the middle. No place is negative."""
    (fw, fh), (sw, sh) = first, second
    x, y = {"right": (fw, 0), "left": (-sw, 0), "above": ((fw - sw) // 2, -sh), "below": ((fw - sw) // 2, fh)}[where]
    left, top = min(0, x), min(0, y)
    return (-left, -top), (x - left, y - top)


def lined_up(first, second, where):
    """Are the two where arrange() would put them (not moved by hand)?"""
    one, two = places(logical_size(first), logical_size(second), where)
    return all(two[i] - one[i] == second["position"][i] - first["position"][i] for i in (0, 1))


def arrangement(first, second, second_mode_value=None):
    """Where SECOND is against FIRST: "mirror" or one of SIDES. Screens that
    do not touch count by where their middles are."""
    if (second_mode_value or "").strip().startswith("mirror"):
        return "mirror"
    a, b = box(first), box(second)
    return side_of(a, b) or side_by_middles(a, b)


def side_by_middles(a, b):
    """The side of box A that B is on, whether or not they touch."""
    x = (b[0] + b[2] / 2.0) - (a[0] + a[2] / 2.0)
    y = (b[1] + b[3] / 2.0) - (a[1] + a[3] / 2.0)
    if abs(y) > abs(x):
        return "above" if y < 0 else "below"
    return "left" if x < 0 else "right"


def arrange(first, second, where):
    """The settings that put SECOND to the WHERE (one of SIDES) of FIRST, or
    make it "mirror" FIRST: {output name: {key: value}}."""
    if where == "mirror":
        return {second["name"]: {"mode": "mirror %s" % first["name"]}}
    one, two = places(logical_size(first), logical_size(second), where)
    return {first["name"]: {"position": "%d,%d" % one}, second["name"]: {"position": "%d,%d" % two}}


def title(out):
    """A screen's name for people: make and model, else the description,
    else the connector."""
    text = " ".join(p for p in (out["make"], out["model"]) if p and p.lower() != "unknown")
    if text:
        return text
    return out["description"] or out["name"]


# --------------------------------------------- one screen only (Win+P) --
# As Windows' "PC screen only" / "Second screen only": the other screen is
# switched off (`mode off`), and what its own mode was is kept so that it
# comes back as it was (~/.config/kite/display-off.json).
INTERNAL = ("eDP", "LVDS", "DSI")


def is_internal(name):
    """A laptop's own panel, by its connector name (as kiteshell/lid.py;
    KITE_LID_INTERNAL names one for tests)."""
    override = os.environ.get("KITE_LID_INTERNAL")
    return name in override.split(",") if override else name.split("-")[0] in INTERNAL


def in_order(outputs):
    """The first and the second screen, then the others. First is the
    built-in one: "the second screen" is the one plugged in, and in Duplicate
    that one shows the built-in screen's picture. Without a built-in one it
    is one whose side was never chosen (`known`: mark_known()). Second is the
    one whose side was chosen, else the one beside the first, so that a
    third screen that is plugged in does not take its place. All else by
    connector: the compositor lists the newest first."""
    left = sorted(outputs, key=lambda out: (not is_internal(out["name"]), out["name"]))
    if len(left) < 2:
        return left
    first = left[0]
    if not is_internal(first["name"]):
        first = next((out for out in left if not out.get("known")), first)
    left.remove(first)

    def beside(out):
        if not (first.get("enabled") and out.get("enabled")):
            return False
        return side_of(*(o.get("box") or box(o) for o in (first, out))) is not None
    return [first] + sorted(left, key=lambda out: (not out.get("known"), len(left) > 1 and not beside(out)))


def mark_known(outputs, sides):
    """OUTPUTS, each with `known`: is its side among SIDES (util.read_places)?"""
    for out in outputs:
        out["known"] = screen_id(out) in sides
    return outputs


def is_off(out, mode_value=None):
    return (mode_value or "").strip() == "off" or not out.get("enabled", True)


def arrangement_choice(first, second, settings):
    """Which of the arrangement choices is in force: one of SIDES,
    "mirror", "first-only" or "second-only". SETTINGS: {name: the mode
    setting in force (kite-shell-config get output:NAME mode) or None}."""
    first_mode, second_mode = settings.get(first["name"]), settings.get(second["name"])
    if any((mode or "").strip().startswith("mirror") for mode in (first_mode, second_mode)):
        return "mirror"
    if is_off(second, second_mode) and not is_off(first, first_mode):
        return "first-only"
    if is_off(first, first_mode) and not is_off(second, second_mode):
        return "second-only"
    return arrangement(first, second, second_mode)


def only_label(out):
    """"Only the built-in screen" / "Only DELL U2419H" for the list."""
    return "Only the built-in screen" if is_internal(out["name"]) else "Only %s" % title(out)


def arrangement_items(first, second):
    """The list in Settings; where an extended desktop goes on is the
    picture's to say (screenplace.py)."""
    return [("extend", "Extend"), ("mirror", "Show the same on both"), ("first-only", only_label(first)), ("second-only", only_label(second))]


def arrange_with_off(first, second, where, settings, kept):
    """{output name: {key: value or None}} for any choice, None meaning
    "back to KiteOS's own value", and the new KEPT ({name: mode it had
    before it was switched off here, or None})."""
    kept = dict(kept or {})
    changes = {}

    def switch_off(out):
        had = settings.get(out["name"])
        if (had or "").strip() != "off":
            kept[out["name"]] = had if had and not had.strip().startswith("mirror") else None
        changes.setdefault(out["name"], {})["mode"] = "off"

    def switch_on(out):
        had = (settings.get(out["name"]) or "").strip()
        if had.startswith("mirror"):              # its own picture again, not the other's
            changes.setdefault(out["name"], {})["mode"] = None
        elif is_off(out, had):
            changes.setdefault(out["name"], {})["mode"] = kept.pop(out["name"], None)

    def nowhere():
        """No fixed places: the compositor puts whatever is on side by side
        (another screen may come beside the only one)."""
        for out in (first, second):
            changes.setdefault(out["name"], {})["position"] = None

    if where == "first-only":
        switch_on(first)
        switch_off(second)
        nowhere()
        return changes, kept
    if where == "second-only":
        switch_on(second)
        switch_off(first)
        nowhere()
        return changes, kept
    switch_on(first)
    if where == "mirror":
        kept.pop(second["name"], None)            # it mirrors now; its old mode is not wanted back
    else:
        switch_on(second)
    for name, keys in arrange(first, second, where).items():
        changes.setdefault(name, {}).update(keys)
    return changes, kept
