"""Keyboard layouts from xkeyboard-config's list, and the keyboard shortcuts
of the compositor in plain words. No GTK here.

    layouts()             # [("us", "English (US)"), ...] by name
    variants("us")        # [("", "Default"), ("dvorak", "English (Dvorak)"), ...]
    shortcuts(ini_text)   # [("Windows", "Close the window", "Alt + F4"), ...]
"""
import os

from . import util


def rules_file():
    return os.environ.get("KITE_XKB_RULES", "/usr/share/X11/xkb/rules/evdev.lst")


def parse_rules(text):
    """({layout: name}, {layout: [(variant, name)]}) from an evdev.lst text."""
    layouts, variants, section = {}, {}, None
    for line in text.splitlines():
        if line.startswith("!"):
            section = line[1:].strip()
            continue
        parts = line.split(None, 1)
        if len(parts) < 2:
            continue
        code, rest = parts[0], parts[1].strip()
        if section == "layout":
            layouts[code] = rest
        elif section == "variant" and ":" in rest:
            layout, name = rest.split(":", 1)
            variants.setdefault(layout.strip(), []).append((code, name.strip()))
    return layouts, variants


def _rules():
    return parse_rules(util.read_text(rules_file()))


def layouts():
    """[(code, name)] sorted by name; "custom" is left out."""
    found, _ = _rules()
    return sorted(((c, n) for c, n in found.items() if c != "custom"), key=lambda i: i[1].lower())


def variants(layout):
    """[(variant, name)] of a layout, the plain one ("") first."""
    _, found = _rules()
    return [("", "Default")] + sorted(found.get(layout, []), key=lambda i: i[1].lower())


def layout_name(code, variant=""):
    names, found = _rules()
    for v, name in found.get(code, []):
        if variant and v == variant:
            return name
    return names.get(code, code or "")


# --------------------------------------------------------------- shortcuts --
MODIFIERS = {"<super>": "Super", "<ctrl>": "Ctrl", "<alt>": "Alt", "<shift>": "Shift"}
KEYS = {"SPACE": "Space", "TAB": "Tab", "ESC": "Esc", "ENTER": "Enter", "SYSRQ": "Print Screen",
        "PRINT": "Print Screen", "LEFTBRACE": "[", "RIGHTBRACE": "]", "MINUS": "-", "EQUAL": "=",
        "UP": "Up", "DOWN": "Down", "LEFT": "Left", "RIGHT": "Right", "DELETE": "Delete",
        "BACKSPACE": "Backspace", "COMMA": ",", "DOT": ".", "SLASH": "/", "GRAVE": "`",
        "VOLUMEUP": "Volume up key", "VOLUMEDOWN": "Volume down key", "MUTE": "Mute key",
        "MICMUTE": "Microphone mute key", "BRIGHTNESSUP": "Brightness up key",
        "BRIGHTNESSDOWN": "Brightness down key", "PAGEUP": "Page Up", "PAGEDOWN": "Page Down",
        "HOME": "Home", "END": "End", "SEMICOLON": ";"}
BUTTONS = {"BTN_LEFT": "left mouse button", "BTN_RIGHT": "right mouse button",
           "BTN_MIDDLE": "middle mouse button"}

WINDOWS, DESKTOP, MEDIA = "Windows", "Apps and desktop", "Sound and screen"
# (section, option) of the compositor -> (group, what it does)
ACTIONS = {
    ("core", "close_top_view"): (WINDOWS, "Close the window"),
    ("switcher", "next_view"): (WINDOWS, "Switch to the next window"),
    ("switcher", "prev_view"): (WINDOWS, "Switch to the window before"),
    ("grid", "slot_c"): (WINDOWS, "Make the window fill the screen"),
    ("grid", "slot_l"): (WINDOWS, "Put the window on the left half"),
    ("grid", "slot_r"): (WINDOWS, "Put the window on the right half"),
    ("grid", "restore"): (WINDOWS, "Give the window its own size back"),
    ("wm-actions", "minimize"): (WINDOWS, "Minimise the window"),
    ("wm-actions", "toggle_fullscreen"): (WINDOWS, "Full screen"),
    ("wm-actions", "toggle_showdesktop"): (DESKTOP, "Show the desktop"),
    ("move", "activate"): (WINDOWS, "Move a window by dragging it"),
    ("resize", "activate"): (WINDOWS, "Resize a window by dragging it"),
}
# [command] names -> (group, what it does)
COMMANDS = {
    "start": (DESKTOP, "Open Start"),
    "taskview": (DESKTOP, "Task view: every window side by side"),
    "taskview_tab": (DESKTOP, "Task view, as well"),
    "lock": (DESKTOP, "Lock the screen"),
    "files": (DESKTOP, "Open Files"),
    "terminal": (DESKTOP, "Open Terminal"),
    "tasks": (DESKTOP, "Open Task Manager"),
    "safety": (DESKTOP, "Safety options: Task Manager, restart the desktop, sign out"),
    "settings": (DESKTOP, "Open Settings"),
    "screenshot": (DESKTOP, "Take a picture of the screen"),
    "screenshot_area": (DESKTOP, "Take a picture of part of the screen"),
    "clipboard": (DESKTOP, "Clipboard history"),
    "emoji": (DESKTOP, "Emoji"),
    "emoji_alt": (DESKTOP, "Emoji"),
    "screen_reader": (DESKTOP, "Screen reader on or off"),
    "cast": (DESKTOP, "Cast to a wireless display"),
    "volume_up": (MEDIA, "Volume up"),
    "volume_down": (MEDIA, "Volume down"),
    "volume_mute": (MEDIA, "Mute the sound"),
    "mic_mute": (MEDIA, "Mute the microphone"),
    "brightness_up": (MEDIA, "Screen brighter"),
    "brightness_down": (MEDIA, "Screen dimmer"),
}
GROUPS = (WINDOWS, DESKTOP, MEDIA)


def parse_ini(text):
    """A Wayfire ini text as {section: {key: value}}."""
    out, section, pending = {}, None, ""
    for raw in text.splitlines():
        line = pending + raw.strip()
        pending = ""
        if line.endswith("\\"):
            pending = line[:-1]
            continue
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip()
            out.setdefault(section, {})
        elif "=" in line and section is not None:
            key, value = line.split("=", 1)
            out[section][key.strip()] = value.strip()
    return out


def key_words(binding):
    """A Wayfire binding in words: "<super> KEY_SPACE" -> "Super + Space";
    alternatives ("a | b") are joined with "or". "" for none."""
    spoken = []
    for alternative in binding.split("|"):
        parts = []
        for token in alternative.split():
            low = token.lower()
            if low in MODIFIERS:
                parts.append(MODIFIERS[low])
            elif token in BUTTONS:
                parts.append(BUTTONS[token])
            elif token.startswith("KEY_"):
                name = token[4:]
                parts.append(KEYS.get(name, name if len(name) <= 3 else name.capitalize()))
            elif low in ("none", "disabled"):
                parts = []
                break
            else:
                parts.append(token)
        if parts:
            spoken.append(" + ".join(parts))
    return " or ".join(spoken)


# Wayfire's kinds of [command] keys: those that repeat, those that also work
# while a window is being moved (Task view's), and the plain ones.
BINDINGS = ("repeatable_binding_", "always_binding_", "binding_")


def shortcuts(text):
    """[(group, what it does, keys in words)] from the compositor's settings
    file, grouped and in a steady order."""
    config = parse_ini(text)
    found = []
    for (section, option), (group, words) in ACTIONS.items():
        keys = key_words(config.get(section, {}).get(option, ""))
        if keys:
            found.append((group, words, keys))
    commands = config.get("command", {})
    for key, binding in commands.items():
        for prefix in BINDINGS:
            if not key.startswith(prefix):
                continue
            name = key[len(prefix):]
            if name.startswith("own_"):              # your own shortcuts are listed on their own
                break
            keys = key_words(binding)
            if not keys:
                break
            if name in COMMANDS:
                group, words = COMMANDS[name]
            elif commands.get("command_" + name):
                group, words = DESKTOP, "Run “%s”" % commands["command_" + name]
            else:
                break
            found.append((group, words, keys))
            break
    order = {g: i for i, g in enumerate(GROUPS)}
    found.sort(key=lambda f: order.get(f[0], len(order)))        # stable: order within a group is kept
    return found


def shortcuts_file():
    return os.path.join(util.config_dir(), "wayfire.ini")


# ------------------------------------------------------- several layouts --
# The keys that switch between layouts (xkb "grp:" options). Super + Space
# is Windows' own, but KiteOS gives it to Start (wayfire.ini [command]
# binding_start), so Alt + Shift, Windows' other one, is the default.
SWITCH_KEYS = (("grp:alt_shift_toggle", "Alt + Shift"), ("grp:ctrl_shift_toggle", "Ctrl + Shift"),
               ("grp:caps_toggle", "Caps Lock"), ("grp:menu_toggle", "Menu key"))
DEFAULT_SWITCH = "grp:alt_shift_toggle"
MAX_LAYOUTS = 4                 # xkb's limit of groups


def split_layouts(layout, variant=""):
    """Wayfire's xkb_layout and xkb_variant ("us,id", ",") as
    [(layout, variant)]; empty names are left out."""
    layouts = [part.strip() for part in (layout or "").split(",")]
    variants = [part.strip() for part in (variant or "").split(",")]
    out = []
    for i, code in enumerate(layouts):
        if code:
            out.append((code, variants[i] if i < len(variants) else ""))
    return out


def join_layouts(pairs):
    """[(layout, variant)] as (xkb_layout, xkb_variant); the variant string
    is "" when no layout has one, so a plain list stays plain."""
    pairs = [(code, v or "") for code, v in pairs if code][:MAX_LAYOUTS]
    layout = ",".join(code for code, _ in pairs)
    variant = ",".join(v for _, v in pairs) if any(v for _, v in pairs) else ""
    return layout, variant


def switch_key(options):
    """The grp: option in an xkb_options string, or ""."""
    for part in (options or "").split(","):
        if part.strip().startswith("grp:"):
            return part.strip()
    return ""


def with_switch_key(options, key):
    """XKB_OPTIONS with its grp: option replaced by KEY ("" takes it out);
    the other options (Caps Lock as Ctrl, Compose ...) are kept."""
    parts = [p.strip() for p in (options or "").split(",") if p.strip() and not p.strip().startswith("grp:")]
    if key:
        parts.append(key)
    return ",".join(parts)


def layout_choices():
    """Every layout and every variant for the "Add a layout" list:
    [("us", "English (US)"), ("us:dvorak", "English (Dvorak)"), ...] by name."""
    names, found = _rules()
    out = [(code, name) for code, name in names.items() if code != "custom"]
    for code, items in found.items():
        if code == "custom" or code not in names:
            continue
        out += [("%s:%s" % (code, v), name) for v, name in items]
    return sorted(out, key=lambda i: i[1].lower())


def choice_pair(choice):
    """"us:dvorak" -> ("us", "dvorak"); "us" -> ("us", "")."""
    code, _, variant = (choice or "").partition(":")
    return code, variant


# ------------------------------------------------------ your own shortcuts --
# Wayfire names a key by its Linux input code (KEY_A ...). A pressed key is
# read from its key symbol (what is printed on the key in the layout in use)
# and, for keys without a printable symbol, from its hardware code.
_EVDEV = {1: "ESC", 12: "MINUS", 13: "EQUAL", 14: "BACKSPACE", 15: "TAB", 26: "LEFTBRACE", 27: "RIGHTBRACE",
          28: "ENTER", 39: "SEMICOLON", 40: "APOSTROPHE", 41: "GRAVE", 43: "BACKSLASH", 51: "COMMA",
          52: "DOT", 53: "SLASH", 57: "SPACE", 58: "CAPSLOCK", 87: "F11", 88: "F12", 96: "KPENTER",
          99: "SYSRQ", 102: "HOME", 103: "UP", 104: "PAGEUP", 105: "LEFT", 106: "RIGHT", 107: "END",
          108: "DOWN", 109: "PAGEDOWN", 110: "INSERT", 111: "DELETE", 113: "MUTE", 114: "VOLUMEDOWN",
          115: "VOLUMEUP", 119: "PAUSE", 127: "COMPOSE"}
_EVDEV.update({2 + i: str((i + 1) % 10) for i in range(10)})                  # 1 ... 9, 0
_EVDEV.update({16 + i: c for i, c in enumerate("QWERTYUIOP")})
_EVDEV.update({30 + i: c for i, c in enumerate("ASDFGHJKL")})
_EVDEV.update({44 + i: c for i, c in enumerate("ZXCVBNM")})
_EVDEV.update({59 + i: "F%d" % (i + 1) for i in range(10)})                   # F1 ... F10
_EVDEV.update({183 + i: "F%d" % (i + 13) for i in range(12)})                 # F13 ... F24
_KEYSYMS = {"Return": "ENTER", "KP_Enter": "KPENTER", "space": "SPACE", "Tab": "TAB", "ISO_Left_Tab": "TAB",
            "BackSpace": "BACKSPACE", "Escape": "ESC", "Delete": "DELETE", "Insert": "INSERT",
            "Home": "HOME", "End": "END", "Page_Up": "PAGEUP", "Prior": "PAGEUP", "Page_Down": "PAGEDOWN",
            "Next": "PAGEDOWN", "Left": "LEFT", "Right": "RIGHT", "Up": "UP", "Down": "DOWN",
            "Print": "SYSRQ", "Pause": "PAUSE", "minus": "MINUS", "equal": "EQUAL", "comma": "COMMA",
            "period": "DOT", "slash": "SLASH", "semicolon": "SEMICOLON", "apostrophe": "APOSTROPHE",
            "grave": "GRAVE", "backslash": "BACKSLASH", "bracketleft": "LEFTBRACE",
            "bracketright": "RIGHTBRACE", "XF86AudioMute": "MUTE", "XF86AudioLowerVolume": "VOLUMEDOWN",
            "XF86AudioRaiseVolume": "VOLUMEUP", "XF86Calculator": "CALC", "XF86Mail": "MAIL",
            "XF86HomePage": "HOMEPAGE", "XF86Search": "SEARCH"}
MODIFIER_KEYS = {29, 42, 54, 56, 97, 100, 125, 126}      # Ctrl, Shift, Alt, Super (left and right)
_MODIFIER_SYMS = ("Control_L", "Control_R", "Shift_L", "Shift_R", "Alt_L", "Alt_R", "Super_L", "Super_R",
                  "Meta_L", "Meta_R", "ISO_Level3_Shift", "Hyper_L", "Hyper_R")
_ALONE_OK = {"F%d" % n for n in range(1, 25)} | {"SYSRQ", "PAUSE", "CALC", "MAIL", "HOMEPAGE", "SEARCH"}


def key_name(keysym_name, hardware_code=None):
    """The Wayfire name of a pressed key ("KEY_B"), or None for a modifier
    alone or a key that cannot be bound. KEYSYM_NAME is Gdk.keyval_name();
    HARDWARE_CODE the event's hardware keycode (evdev + 8)."""
    if keysym_name in _MODIFIER_SYMS:
        return None
    name = None
    if keysym_name and len(keysym_name) == 1 and keysym_name.isascii() and keysym_name.isalnum():
        name = keysym_name.upper()
    elif keysym_name and keysym_name[0] == "F" and keysym_name[1:].isdigit() and 1 <= int(keysym_name[1:]) <= 24:
        name = keysym_name
    elif keysym_name in _KEYSYMS:
        name = _KEYSYMS[keysym_name]
    elif hardware_code is not None and hardware_code - 8 not in MODIFIER_KEYS:
        name = _EVDEV.get(hardware_code - 8)
    return "KEY_" + name if name else None


def binding(modifiers, key):
    """("super", "ctrl", "alt", "shift") + "KEY_B" -> "<super> <ctrl> KEY_B",
    or None when the combination should not be a shortcut: a plain letter
    (or one with only Shift) would stop that letter being typed."""
    if not key:
        return None
    order = [m for m in ("super", "ctrl", "alt", "shift") if m in modifiers]
    if not set(order) & {"super", "ctrl", "alt"} and key[4:] not in _ALONE_OK:
        return None
    return " ".join(["<%s>" % m for m in order] + [key])


def normalise(value):
    """A binding with its modifiers in one order, "" for none."""
    tokens = (value or "").split()
    mods = sorted(t.lower() for t in tokens if t.startswith("<"))
    keys = [t for t in tokens if not t.startswith("<")]
    if len(keys) != 1 or not keys[0].startswith(("KEY_", "BTN_")):
        return ""
    return " ".join(mods + keys)


def bindings_in_use(text, skip=None):
    """{normalised binding: what uses it} from the compositor's settings
    file, to warn before a shortcut takes keys that already do something.
    SKIP: a [command] name not to count (the shortcut being edited)."""
    config = parse_ini(text)
    used = {}

    def note(value, words):
        for alternative in (value or "").split("|"):
            norm = normalise(alternative)
            if norm:
                used.setdefault(norm, words)

    for (section, option), (_group, words) in ACTIONS.items():
        note(config.get(section, {}).get(option), words)
    commands = config.get("command", {})
    for key, value in commands.items():
        for prefix in BINDINGS:
            if key.startswith(prefix):
                name = key[len(prefix):]
                if name == skip:
                    break
                words = COMMANDS.get(name, (None, "Run “%s”" % commands.get("command_" + name, name)))[1]
                note(value, words)
                break
    for section, keys in config.items():          # the other plug-ins' keys (vswitch, scale ...)
        if section == "command":
            continue
        for option, value in keys.items():
            if (section, option) not in ACTIONS and "KEY_" in value:
                note(value, "%s (%s)" % (option.replace("_", " ").capitalize(), section))
    return used
