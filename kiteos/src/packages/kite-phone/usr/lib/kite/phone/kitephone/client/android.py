"""Android's input constants as scrcpy uses them (app/src/android/input.h
and keycodes.h, from the NDK), and GTK 3 key events as Android key events.

Follows kite-phone-mac's AndroidInput.swift; the GDK half takes the place
of its Mac key code table (KeyMapping.swift) and follows scrcpy 5.0.1's
keyboard_sdk.c (convert_keycode, convert_meta_state) for which keys go as
key events in each typing mode.
"""


class KeyAction:
    """AKEY_EVENT_ACTION_*"""
    DOWN = 0
    UP = 1


class MotionAction:
    """AMOTION_EVENT_ACTION_*"""
    DOWN = 0
    UP = 1
    MOVE = 2
    CANCEL = 3
    HOVER_MOVE = 7


class MotionButton:
    """AMOTION_EVENT_BUTTON_*"""
    PRIMARY = 1 << 0
    SECONDARY = 1 << 1
    TERTIARY = 1 << 2
    BACK = 1 << 3
    FORWARD = 1 << 4


class Meta:
    """AMETA_* (KeyEvent.META_*)"""
    NONE = 0
    SHIFT_ON = 0x01
    ALT_ON = 0x02
    ALT_LEFT_ON = 0x10
    ALT_RIGHT_ON = 0x20
    SHIFT_LEFT_ON = 0x40
    SHIFT_RIGHT_ON = 0x80
    CTRL_ON = 0x1000
    CTRL_LEFT_ON = 0x2000
    CTRL_RIGHT_ON = 0x4000
    META_ON = 0x10000
    META_LEFT_ON = 0x20000
    META_RIGHT_ON = 0x40000
    CAPS_LOCK_ON = 0x100000
    NUM_LOCK_ON = 0x200000


class Key:
    """AKEYCODE_*: the ones a laptop keyboard can type, plus Home, Back,
    App switch and Power for the mouse buttons and the title bar."""
    UNKNOWN = 0
    HOME = 3
    BACK = 4
    DIGIT_0 = 7                 # AKEYCODE_0 .. AKEYCODE_9 = 7 ... 16
    STAR = 17
    POUND = 18
    DPAD_UP = 19
    DPAD_DOWN = 20
    DPAD_LEFT = 21
    DPAD_RIGHT = 22
    VOLUME_UP = 24
    VOLUME_DOWN = 25
    POWER = 26
    A = 29                      # AKEYCODE_A .. AKEYCODE_Z = 29 ... 54
    C = 31
    V = 50
    X = 52
    COMMA = 55
    PERIOD = 56
    ALT_LEFT = 57
    ALT_RIGHT = 58
    SHIFT_LEFT = 59
    SHIFT_RIGHT = 60
    TAB = 61
    SPACE = 62
    ENTER = 66
    DEL = 67                    # Backspace
    GRAVE = 68
    MINUS = 69
    EQUALS = 70
    LEFT_BRACKET = 71
    RIGHT_BRACKET = 72
    BACKSLASH = 73
    SEMICOLON = 74
    APOSTROPHE = 75
    SLASH = 76
    AT = 77
    PLUS = 81
    MENU = 82
    MUTE = 91
    PAGE_UP = 92
    PAGE_DOWN = 93
    ESCAPE = 111
    FORWARD_DEL = 112           # Delete
    CTRL_LEFT = 113
    CTRL_RIGHT = 114
    CAPS_LOCK = 115
    META_LEFT = 117
    META_RIGHT = 118
    FUNCTION = 119
    MOVE_HOME = 122
    MOVE_END = 123
    INSERT = 124
    F1 = 131                    # AKEYCODE_F1 .. AKEYCODE_F12 = 131 ... 142
    NUM_LOCK = 143
    NUMPAD_0 = 144              # AKEYCODE_NUMPAD_0 .. 9 = 144 ... 153
    NUMPAD_DIVIDE = 154
    NUMPAD_MULTIPLY = 155
    NUMPAD_SUBTRACT = 156
    NUMPAD_ADD = 157
    NUMPAD_DOT = 158
    NUMPAD_ENTER = 160
    NUMPAD_EQUALS = 161
    NUMPAD_LEFT_PAREN = 162
    NUMPAD_RIGHT_PAREN = 163
    VOLUME_MUTE = 164
    APP_SWITCH = 187


# ------------------------------------------------------------- typing modes --
# scrcpy's sc_key_inject_mode: which keys travel as key events and which as
# text. KiteOS's windows use TEXT (--prefer-text); the Mac edition RAW.
MODE_MIXED = "mixed"            # scrcpy's default: letters and space as keys
MODE_TEXT = "text"              # --prefer-text: letters, space, digits as text
MODE_RAW = "raw"                # --raw-key-events: every key as a key event


# ------------------------------------------------------------- GDK key values --
# gdkkeysyms.h (the X keysyms). Only the ones the table below uses.
GDK_SPACE = 0x020
GDK_BACKSPACE = 0xff08
GDK_TAB = 0xff09
GDK_RETURN = 0xff0d
GDK_ESCAPE = 0xff1b
GDK_HOME = 0xff50
GDK_LEFT = 0xff51
GDK_UP = 0xff52
GDK_RIGHT = 0xff53
GDK_DOWN = 0xff54
GDK_PAGE_UP = 0xff55
GDK_PAGE_DOWN = 0xff56
GDK_END = 0xff57
GDK_INSERT = 0xff63
GDK_KP_ENTER = 0xff8d
GDK_F1 = 0xffbe                 # F1 .. F12 = 0xffbe ... 0xffc9
GDK_DELETE = 0xffff
GDK_ISO_LEFT_TAB = 0xfe20       # Shift+Tab
GDK_ISO_LEVEL3_SHIFT = 0xfe03   # AltGr
GDK_SHIFT_L = 0xffe1
GDK_SHIFT_R = 0xffe2
GDK_CONTROL_L = 0xffe3
GDK_CONTROL_R = 0xffe4
GDK_CAPS_LOCK = 0xffe5
GDK_META_L = 0xffe7
GDK_META_R = 0xffe8
GDK_ALT_L = 0xffe9
GDK_ALT_R = 0xffea
GDK_SUPER_L = 0xffeb
GDK_SUPER_R = 0xffec

# Sent as key events in every mode (scrcpy special_keys). F1-F12 and Insert
# are ours: scrcpy's SDK keyboard does not send them at all.
SPECIAL_KEYS = {
    GDK_RETURN: Key.ENTER,
    GDK_KP_ENTER: Key.NUMPAD_ENTER,
    GDK_ESCAPE: Key.ESCAPE,
    GDK_BACKSPACE: Key.DEL,
    GDK_TAB: Key.TAB,
    GDK_ISO_LEFT_TAB: Key.TAB,
    GDK_PAGE_UP: Key.PAGE_UP,
    GDK_DELETE: Key.FORWARD_DEL,
    GDK_HOME: Key.MOVE_HOME,
    GDK_END: Key.MOVE_END,
    GDK_PAGE_DOWN: Key.PAGE_DOWN,
    GDK_RIGHT: Key.DPAD_RIGHT,
    GDK_LEFT: Key.DPAD_LEFT,
    GDK_DOWN: Key.DPAD_DOWN,
    GDK_UP: Key.DPAD_UP,
    GDK_CONTROL_L: Key.CTRL_LEFT,
    GDK_CONTROL_R: Key.CTRL_RIGHT,
    GDK_SHIFT_L: Key.SHIFT_LEFT,
    GDK_SHIFT_R: Key.SHIFT_RIGHT,
    GDK_ALT_L: Key.ALT_LEFT,
    GDK_ALT_R: Key.ALT_RIGHT,
    GDK_ISO_LEVEL3_SHIFT: Key.ALT_RIGHT,
    GDK_SUPER_L: Key.META_LEFT,
    GDK_SUPER_R: Key.META_RIGHT,
    GDK_META_L: Key.META_LEFT,
    GDK_META_R: Key.META_RIGHT,
    GDK_INSERT: Key.INSERT,
    # the keypad with Num Lock off (scrcpy kp_nav_keys): GDK already gives
    # these key values only then
    0xff95: Key.MOVE_HOME,      # KP_Home
    0xff96: Key.DPAD_LEFT,      # KP_Left
    0xff97: Key.DPAD_UP,        # KP_Up
    0xff98: Key.DPAD_RIGHT,     # KP_Right
    0xff99: Key.DPAD_DOWN,      # KP_Down
    0xff9a: Key.PAGE_UP,        # KP_Page_Up
    0xff9b: Key.PAGE_DOWN,      # KP_Page_Down
    0xff9c: Key.MOVE_END,       # KP_End
    0xff9e: Key.INSERT,         # KP_Insert
    0xff9f: Key.FORWARD_DEL,    # KP_Delete
}
SPECIAL_KEYS.update({GDK_F1 + i: Key.F1 + i for i in range(12)})

# Letters and space (scrcpy alphaspace_keys): key events in MIXED and RAW,
# and in TEXT with Ctrl held (Ctrl+C, Ctrl+A ...). Shift+a is "A" in GDK.
ALPHASPACE_KEYS = {GDK_SPACE: Key.SPACE}
ALPHASPACE_KEYS.update({ord("a") + i: Key.A + i for i in range(26)})
ALPHASPACE_KEYS.update({ord("A") + i: Key.A + i for i in range(26)})

# Digits and punctuation (scrcpy numbers_punct_keys): key events in RAW
# only. GDK gives the shifted symbol (Shift+1 is "!"): those are the key
# the symbol is on in a US layout, the Shift going in the meta state.
NUMBERS_PUNCT_KEYS = {ord("0") + i: Key.DIGIT_0 + i for i in range(10)}
NUMBERS_PUNCT_KEYS.update({ord(c): k for c, k in {
    "#": Key.POUND, "'": Key.APOSTROPHE, "*": Key.STAR, "+": Key.PLUS,
    ",": Key.COMMA, "-": Key.MINUS, ".": Key.PERIOD, "/": Key.SLASH,
    ";": Key.SEMICOLON, "=": Key.EQUALS, "@": Key.AT, "[": Key.LEFT_BRACKET,
    "\\": Key.BACKSLASH, "]": Key.RIGHT_BRACKET, "`": Key.GRAVE,
    # shifted, US layout
    "!": Key.DIGIT_0 + 1, "\"": Key.APOSTROPHE, "$": Key.DIGIT_0 + 4,
    "%": Key.DIGIT_0 + 5, "^": Key.DIGIT_0 + 6, "&": Key.DIGIT_0 + 7,
    "(": Key.DIGIT_0 + 9, ")": Key.DIGIT_0, ":": Key.SEMICOLON, "<": Key.COMMA,
    ">": Key.PERIOD, "?": Key.SLASH, "_": Key.MINUS, "{": Key.LEFT_BRACKET,
    "|": Key.BACKSLASH, "}": Key.RIGHT_BRACKET, "~": Key.GRAVE,
}.items()})
NUMBERS_PUNCT_KEYS.update({0xffb0 + i: Key.NUMPAD_0 + i for i in range(10)})   # KP_0 .. KP_9
NUMBERS_PUNCT_KEYS.update({
    0xffaa: Key.NUMPAD_MULTIPLY,    # KP_Multiply
    0xffab: Key.NUMPAD_ADD,         # KP_Add
    0xffad: Key.NUMPAD_SUBTRACT,    # KP_Subtract
    0xffae: Key.NUMPAD_DOT,         # KP_Decimal
    0xffaf: Key.NUMPAD_DIVIDE,      # KP_Divide
    0xffbd: Key.NUMPAD_EQUALS,      # KP_Equal
})

# Every key value this module knows, whatever the mode.
GDK_KEYVALS = {**NUMBERS_PUNCT_KEYS, **ALPHASPACE_KEYS, **SPECIAL_KEYS}


def android_keycode(keyval):
    """A GDK key value as an Android key code, whatever the typing mode;
    Key.UNKNOWN (0) for one the table does not have."""
    return GDK_KEYVALS.get(keyval, Key.UNKNOWN)


# ------------------------------------------------------------- GDK modifiers --
# GdkModifierType (GTK 3). GDK cannot tell left from right here, so a held
# modifier counts as the left one, as scrcpy's own keys mostly are. Super
# shows as SUPER_MASK (and MOD4 on X11); GDK's META_MASK is left out, as X11
# often sets it for Alt.
GDK_SHIFT_MASK = 1 << 0
GDK_LOCK_MASK = 1 << 1
GDK_CONTROL_MASK = 1 << 2
GDK_MOD1_MASK = 1 << 3          # Alt
GDK_MOD2_MASK = 1 << 4          # Num Lock
GDK_MOD4_MASK = 1 << 6
GDK_SUPER_MASK = 1 << 26

# a modifier key's own bits, set while it is down
_MODIFIER_KEYS = {
    GDK_SHIFT_L: Meta.SHIFT_LEFT_ON, GDK_SHIFT_R: Meta.SHIFT_RIGHT_ON,
    GDK_CONTROL_L: Meta.CTRL_LEFT_ON, GDK_CONTROL_R: Meta.CTRL_RIGHT_ON,
    GDK_ALT_L: Meta.ALT_LEFT_ON, GDK_ALT_R: Meta.ALT_RIGHT_ON,
    GDK_ISO_LEVEL3_SHIFT: Meta.ALT_RIGHT_ON,
    GDK_SUPER_L: Meta.META_LEFT_ON, GDK_SUPER_R: Meta.META_RIGHT_ON,
    GDK_META_L: Meta.META_LEFT_ON, GDK_META_R: Meta.META_RIGHT_ON,
}
_SIDES = {
    Meta.SHIFT_LEFT_ON | Meta.SHIFT_RIGHT_ON: Meta.SHIFT_ON,
    Meta.CTRL_LEFT_ON | Meta.CTRL_RIGHT_ON: Meta.CTRL_ON,
    Meta.ALT_LEFT_ON | Meta.ALT_RIGHT_ON: Meta.ALT_ON,
    Meta.META_LEFT_ON | Meta.META_RIGHT_ON: Meta.META_ON,
}


def autocomplete_meta(meta):
    """scrcpy autocomplete_metastate: a left or right bit sets the general
    one (SHIFT_LEFT_ON -> SHIFT_ON too)."""
    for sides, general in _SIDES.items():
        if meta & sides:
            meta |= general
    return meta


def meta_state(state, keyval=None, pressed=True):
    """A GDK event's modifier state as Android's meta state (scrcpy
    convert_meta_state). GDK's state is from before the event, so when
    KEYVAL is a modifier key its own bits are added on a press and taken
    away on a release, as SDL's state already has them."""
    meta = 0
    if state & GDK_SHIFT_MASK:
        meta |= Meta.SHIFT_LEFT_ON
    if state & GDK_CONTROL_MASK:
        meta |= Meta.CTRL_LEFT_ON
    if state & GDK_MOD1_MASK:
        meta |= Meta.ALT_LEFT_ON
    if state & (GDK_SUPER_MASK | GDK_MOD4_MASK):
        meta |= Meta.META_LEFT_ON
    if state & GDK_LOCK_MASK:
        meta |= Meta.CAPS_LOCK_ON
    if state & GDK_MOD2_MASK:
        meta |= Meta.NUM_LOCK_ON
    own = _MODIFIER_KEYS.get(keyval, 0)
    if own:
        group = next(s for s in _SIDES if s & own)
        meta &= ~group              # GDK's state says left; the key says which
        if pressed:
            meta |= own
    return autocomplete_meta(meta)


def key_event_keycode(keyval, state=0, mode=MODE_TEXT):
    """scrcpy convert_keycode: the Android key code a GDK key event is sent
    as in MODE, or None when the key goes as text instead (or not at all)."""
    k = SPECIAL_KEYS.get(keyval)
    if k is not None:
        return k
    if mode == MODE_TEXT and not state & GDK_CONTROL_MASK:
        return None                 # letters and space come as text
    k = ALPHASPACE_KEYS.get(keyval)
    if k is not None:
        return k
    if mode == MODE_RAW:
        return NUMBERS_PUNCT_KEYS.get(keyval)
    return None


def text_is_injected(text, mode=MODE_TEXT):
    """scrcpy sc_key_processor_process_text: whether typed TEXT goes as an
    INJECT_TEXT message. RAW sends keys only; MIXED leaves a single letter
    or space to its key event."""
    if not text or mode == MODE_RAW:
        return False
    if mode == MODE_MIXED and len(text) == 1 and (text == " " or (text.isascii() and text.isalpha())):
        return False
    return True
