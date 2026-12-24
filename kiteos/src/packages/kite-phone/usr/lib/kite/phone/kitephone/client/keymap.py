"""Mapped keys: a key on the computer plays touches on the phone. One keymap
per Android app (by package; the same app on another phone shares it),
stored as ~/.local/state/kite/phone/keys/<package>.json, with presets for
the video apps. Points are fractions (0..1) of the picture, so they survive
resizing, the fit switch and full screen.

  tap       a touch down and up at a point (taps: 2 = a quick double tap)
  swipe     down at `at`, moves along the line to `to` over durationMs, up
  hold      down while the key is held, up when it is let go
  joystick  four keys (up, left, down, right) drag one finger from the
            centre by `radius`; diagonals when two are held; back to the
            centre and up when all are let go
  macro     recorded touches played back with their timing

Follows kite-phone-mac's Keymap.swift (model, presets, store). Keys are
Linux evdev codes (linux/input-event-codes.h) here, where the Mac has its
own key codes; the file also carries each key's name ("key": "Space", or a
joystick's four names), so a keymap moves between the editions. Reading,
the name wins when there is one. The planner is keyplan.py.
"""
import json
import math
import os
import tempfile
from dataclasses import dataclass, field, replace
from typing import NamedTuple, Optional

CURRENT_VERSION = 1
DEFAULT_SWIPE_MS = 180
MAX_MACRO_STEPS = 4000
MAX_MACRO_MS = 120_000
KINDS = ("tap", "swipe", "hold", "joystick", "macro")
PHASES = ("down", "move", "up")

# The key the phone's own screen is stored under (not a package: no dot).
SCREEN_KEY = "screen"


# ------------------------------------------------------------------ keys --
# evdev codes (linux/input-event-codes.h)
KEY_ESC = 1
KEY_SPACE = 57
KEY_UP = 103
KEY_LEFT = 105
KEY_RIGHT = 106
KEY_DOWN = 108


def _names():
    t = {}
    letters = {"Q": 16, "W": 17, "E": 18, "R": 19, "T": 20, "Y": 21, "U": 22, "I": 23, "O": 24, "P": 25,
               "A": 30, "S": 31, "D": 32, "F": 33, "G": 34, "H": 35, "J": 36, "K": 37, "L": 38,
               "Z": 44, "X": 45, "C": 46, "V": 47, "B": 48, "N": 49, "M": 50}
    for n, c in letters.items():
        t[c] = n
    for d in range(1, 10):                          # KEY_1 .. KEY_9 = 2 .. 10, KEY_0 = 11
        t[d + 1] = str(d)
    t[11] = "0"
    punctuation = {12: "-", 13: "=", 26: "[", 27: "]", 39: ";", 40: "'", 41: "`", 43: "\\",
                   51: ",", 52: ".", 53: "/"}
    t.update(punctuation)
    t[KEY_SPACE] = "Space"
    t[KEY_UP] = "Up"
    t[KEY_DOWN] = "Down"
    t[KEY_LEFT] = "Left"
    t[KEY_RIGHT] = "Right"
    for i, c in enumerate(list(range(59, 69)) + [87, 88]):   # F1..F10 = 59..68, F11 87, F12 88
        t[c] = "F%d" % (i + 1)
    pad = {82: "0", 79: "1", 80: "2", 81: "3", 75: "4", 76: "5", 77: "6", 71: "7", 72: "8", 73: "9"}
    for c, n in pad.items():
        t[c] = "Pad " + n
    return t


# evdev code -> the name written in the file (the keys that may be mapped)
NAMES = _names()
# a name (any case) -> evdev code; the Mac's marker labels (arrows) read too
_BY_NAME = {n.lower(): c for c, n in NAMES.items()}
_BY_NAME.update({"↑": KEY_UP, "↓": KEY_DOWN, "←": KEY_LEFT, "→": KEY_RIGHT})
_ARROWS = {KEY_UP: "↑", KEY_DOWN: "↓", KEY_LEFT: "←", KEY_RIGHT: "→"}


def evdev_from_gtk_hardware_keycode(hw):
    """GTK's hardware_keycode on Linux is the XKB key code: evdev + 8."""
    return hw - 8 if isinstance(hw, int) and hw >= 8 else None


def evdev_from_name(name):
    """The evdev code for a key name ("Space", "W", "Down", "↓", "Pad 1"), or None."""
    if not isinstance(name, str):
        return None
    return _BY_NAME.get(name.strip().lower())


def key_name(code):
    """The name written in the file, or None for a key with no name."""
    return NAMES.get(code)


def label(code):
    """The name shown on a marker: arrows as arrows, "#57" for a key with no name."""
    return _ARROWS.get(code) or NAMES.get(code) or "#%d" % code


def is_mappable(code):
    """Letters, digits, punctuation, Space, the arrows, F1-F12 and the keypad's
    digits. Escape (leaves the editor), Return, Tab, Backspace and the
    modifiers are never mapped."""
    return code in NAMES


# ----------------------------------------------------------------- model --
def _unit(v):
    return min(max(v if math.isfinite(v) else 0.5, 0.0), 1.0)


class KeyPoint(NamedTuple):
    """A point as fractions of the picture (0..1, top-left origin)."""
    x: float
    y: float

    def clamped(self):
        return KeyPoint(_unit(float(self.x)), _unit(float(self.y)))


class MacroStep(NamedTuple):
    """One recorded touch of a macro: `t` ms after the macro starts."""
    t: int
    phase: str          # "down", "move" or "up"
    x: float
    y: float


@dataclass
class Binding:
    kind: str                               # one of KINDS
    keys: list                              # evdev codes: one; a joystick's four as up, left, down, right
    at: KeyPoint                            # tap/hold point, swipe start, joystick centre, macro marker
    to: Optional[KeyPoint] = None           # a swipe's end
    taps: Optional[int] = None              # a tap: 1, or 2 for a double tap
    duration_ms: Optional[int] = None       # a swipe's length in time
    radius: Optional[float] = None          # a joystick's reach, a fraction of the picture's shorter side
    steps: Optional[list] = None            # a macro's MacroSteps

    @staticmethod
    def tap(key, p, taps=1):
        return Binding("tap", [key], KeyPoint(*p), taps=taps)

    @staticmethod
    def swipe(key, frm, to, ms=DEFAULT_SWIPE_MS):
        return Binding("swipe", [key], KeyPoint(*frm), to=KeyPoint(*to), duration_ms=ms)

    @staticmethod
    def hold(key, p):
        return Binding("hold", [key], KeyPoint(*p))

    @staticmethod
    def joystick(keys, centre, radius):
        return Binding("joystick", list(keys), KeyPoint(*centre), radius=radius)

    @staticmethod
    def macro(key, steps):
        steps = [MacroStep(*s) for s in steps]
        first = KeyPoint(steps[0].x, steps[0].y) if steps else KeyPoint(0.5, 0.5)
        return Binding("macro", [key], first, steps=steps)

    @property
    def swipe_ms(self):
        return min(max(self.duration_ms if self.duration_ms is not None else DEFAULT_SWIPE_MS, 20), 5000)

    @property
    def tap_count(self):
        return 2 if self.taps == 2 else 1

    def sanitised(self):
        """The binding made safe to play (fractions in 0..1, counts and times
        in range), or None when it cannot be."""
        b = replace(self, keys=list(self.keys), at=self.at.clamped(),
                    to=self.to.clamped() if self.to is not None else None)
        if self.kind not in KINDS:
            return None
        if self.kind == "tap":
            if len(self.keys) != 1:
                return None
            b.taps = self.tap_count
        elif self.kind == "hold":
            if len(self.keys) != 1:
                return None
        elif self.kind == "swipe":
            if len(self.keys) != 1 or b.to is None:
                return None
            b.duration_ms = self.swipe_ms
        elif self.kind == "joystick":
            r = self.radius
            if len(self.keys) != 4 or len(set(self.keys)) != 4 or r is None or not math.isfinite(r):
                return None
            b.radius = min(max(r, 0.01), 1.0)
        elif self.kind == "macro":
            if len(self.keys) != 1 or not self.steps:
                return None
            s = []
            for m in self.steps[:MAX_MACRO_STEPS]:
                p = KeyPoint(m.x, m.y).clamped()
                s.append(MacroStep(min(max(m.t, 0), MAX_MACRO_MS), m.phase, p.x, p.y))
            s.sort(key=lambda m: m.t)               # stable: equal times keep their order
            if s[-1].phase != "up":
                s.append(MacroStep(s[-1].t, "up", s[-1].x, s[-1].y))
            b.steps = s
        return b

    def to_dict(self):
        d = {"kind": self.kind, "keys": list(self.keys), "at": {"x": self.at.x, "y": self.at.y}}
        names = [key_name(k) for k in self.keys]
        if all(names):
            d["key"] = names if self.kind == "joystick" else names[0]
        if self.to is not None:
            d["to"] = {"x": self.to.x, "y": self.to.y}
        if self.taps is not None:
            d["taps"] = self.taps
        if self.duration_ms is not None:
            d["durationMs"] = self.duration_ms
        if self.radius is not None:
            d["radius"] = self.radius
        if self.steps is not None:
            d["steps"] = [{"t": s.t, "phase": s.phase, "x": s.x, "y": s.y} for s in self.steps]
        return d

    @staticmethod
    def from_dict(d):
        """A binding as read from a file (not yet sanitised), or None when an
        entry does not read: a kind from a newer version, a wrong type, or a
        key name this edition does not know (it could not be the right key)."""
        try:
            if not isinstance(d, dict) or d.get("kind") not in KINDS:
                return None
            if "key" in d and d["key"] is not None:
                names = d["key"] if isinstance(d["key"], list) else [d["key"]]
                keys = [evdev_from_name(n) for n in names]
                if not keys or None in keys:
                    return None
            else:
                keys = d.get("keys")
                if not isinstance(keys, list) or not all(_is_int(k) and 0 <= k <= 0xFFFF for k in keys):
                    return None
                keys = [int(k) for k in keys]
            b = Binding(d["kind"], keys, _point(d["at"]))
            if d.get("to") is not None:
                b.to = _point(d["to"])
            if d.get("taps") is not None:
                b.taps = _int(d["taps"])
            if d.get("durationMs") is not None:
                b.duration_ms = _int(d["durationMs"])
            if d.get("radius") is not None:
                b.radius = _float(d["radius"])
            if d.get("steps") is not None:
                if not isinstance(d["steps"], list):
                    return None
                b.steps = [_step(s) for s in d["steps"]]
            return b
        except (KeyError, TypeError, ValueError):
            return None


def _is_int(v):
    return (isinstance(v, int) and not isinstance(v, bool)) or (isinstance(v, float) and v.is_integer())


def _int(v):
    if not _is_int(v):
        raise ValueError("not a whole number")
    return int(v)


def _float(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError("not a number")
    return float(v)


def _point(d):
    if not isinstance(d, dict):
        raise ValueError("not a point")
    return KeyPoint(_float(d["x"]), _float(d["y"]))


def _step(d):
    if not isinstance(d, dict) or d.get("phase") not in PHASES:
        raise ValueError("not a macro step")
    return MacroStep(_int(d["t"]), d["phase"], _float(d["x"]), _float(d["y"]))


@dataclass
class Keymap:
    enabled: bool = True                    # mapped keys on (the title bar's keyboard, Ctrl+Alt+K); per app
    preset: Optional[str] = None            # the preset it was copied from ("TikTok"), None for none
    bindings: list = field(default_factory=list)
    version: int = CURRENT_VERSION

    def index_of(self, key):
        """The place of the binding that uses this key, or None."""
        for i, b in enumerate(self.bindings):
            if key in b.keys:
                return i
        return None

    def put(self, binding, replacing=None):
        """Puts a binding in, taking its keys away from the bindings that had
        them (a joystick that loses one of its keys goes as a whole: the
        editor's "Replaced"). REPLACING is the place of the binding this one
        takes over (an edit keeps its place). Returns the bindings it replaced."""
        removed, kept, insert_at = [], [], None
        for i, b in enumerate(self.bindings):
            if i == replacing:
                insert_at = len(kept)
                continue
            if any(k in binding.keys for k in b.keys):
                removed.append(b)
                continue
            kept.append(b)
        if insert_at is None:
            kept.append(binding)
        else:
            kept.insert(insert_at, binding)
        self.bindings = kept
        return removed

    def reset_to_preset(self, package):
        """The editor's Reset to Preset: the preset's keys and name back (the
        on/off switch stays). False when the app has no preset."""
        p = preset_for(package)
        if p is None:
            return False
        self.bindings = p.bindings
        self.preset = p.preset
        return True

    def clear(self):
        """The editor's Clear All (the preset's name stays, as on the Mac)."""
        self.bindings = []

    def to_dict(self):
        d = {"version": self.version, "enabled": self.enabled, "bindings": [b.to_dict() for b in self.bindings]}
        if self.preset is not None:
            d["preset"] = self.preset
        return d

    @staticmethod
    def from_dict(d):
        """Lenient: a binding that does not read is left out, not the file.
        None when D is not a keymap at all."""
        if not isinstance(d, dict):
            return None
        v = d.get("version")
        e = d.get("enabled")
        p = d.get("preset")
        raw = d.get("bindings")
        bindings = []
        for entry in raw if isinstance(raw, list) else []:
            b = Binding.from_dict(entry)
            b = b.sanitised() if b is not None else None
            if b is not None:
                bindings.append(b)
        return Keymap(enabled=e if isinstance(e, bool) else True,
                      preset=p if isinstance(p, str) else None,
                      bindings=bindings,
                      version=int(v) if _is_int(v) else CURRENT_VERSION)

    def to_json(self):
        return json.dumps(self.to_dict(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"

    @staticmethod
    def from_json(text):
        try:
            return Keymap.from_dict(json.loads(text))
        except ValueError:
            return None


# --------------------------------------------------------------- presets --
# package -> preset name
PRESET_NAMES = {
    "com.ss.android.ugc.trill": "TikTok",
    "com.zhiliaoapp.musically": "TikTok",
    "com.instagram.android": "Instagram",
    "com.google.android.youtube": "YouTube",
}


def video_preset(name):
    """The video apps: Down next video (swipe up 40 % of the height through
    the centre), Up previous, Space play/pause (a tap in the centre), Left /
    Right a quick double tap at a quarter / three quarters of the width
    (YouTube's 10 s seek; harmless elsewhere)."""
    return Keymap(enabled=True, preset=name, bindings=[
        Binding.swipe(KEY_DOWN, (0.5, 0.7), (0.5, 0.3)),
        Binding.swipe(KEY_UP, (0.5, 0.3), (0.5, 0.7)),
        Binding.tap(KEY_SPACE, (0.5, 0.5)),
        Binding.tap(KEY_LEFT, (0.25, 0.5), taps=2),
        Binding.tap(KEY_RIGHT, (0.75, 0.5), taps=2),
    ])


def preset_for(package):
    """A fresh copy of the app's preset, or None."""
    name = PRESET_NAMES.get(package)
    return video_preset(name) if name else None


# ----------------------------------------------------------------- store --
def keys_dir(base=None):
    """Where keymaps live: BASE (tests), else $XDG_STATE_HOME/kite/phone/keys
    (~/.local/state/kite/phone/keys), as registry.state_dir()."""
    if base:
        return str(base)
    state = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    return os.path.join(state, "kite", "phone", "keys")


def is_valid_key(key):
    """An Android package name or SCREEN_KEY; anything else (a path, a stray
    character) is refused."""
    if not isinstance(key, str) or not key or len(key) > 255 or key.startswith("."):
        return False
    return all((c.isascii() and c.isalnum()) or c in "._" for c in key)


def keymap_file(key, base=None):
    return os.path.join(keys_dir(base), key + ".json") if is_valid_key(key) else None


def load(key, base=None):
    """The app's keymap: its own file; else its preset, copied into its file
    now (as the Mac does); else an empty one."""
    path = keymap_file(key, base)
    if path:
        try:
            with open(path, encoding="utf-8") as f:
                m = Keymap.from_json(f.read())
            if m is not None:
                return m
        except (OSError, UnicodeDecodeError):
            pass
    p = preset_for(key)
    if p is not None:
        try:
            save(p, key, base)
        except (OSError, ValueError):
            pass
        return p
    return Keymap()


def save(keymap, key, base=None):
    """Writes the keymap (atomically). ValueError for a key that is not a
    package name."""
    path = keymap_file(key, base)
    if path is None:
        raise ValueError("not a package name: %r" % (key,))
    keymap.version = CURRENT_VERSION
    folder = os.path.dirname(path)
    os.makedirs(folder, mode=0o700, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".kite-", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(keymap.to_json())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def set_enabled(key, on, base=None):
    """The switch (Ctrl+Alt+K, the title bar's keyboard): mapped keys on or
    off for this app, remembered in its keymap. Returns the keymap."""
    m = load(key, base)
    m.enabled = bool(on)
    save(m, key, base)
    return m
