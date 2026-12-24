"""scrcpy's control messages, client to server, byte for byte as scrcpy
5.0.1's C client writes them (app/src/control_msg.c
sc_control_msg_serialize) and its server reads them
(ControlMessageReader.java). Big-endian throughout.

Follows kite-phone-mac's ControlMessage.swift. Each message is a function
that returns its bytes, ready for the control socket.
"""
import math
import struct
from collections import namedtuple

from .android import MotionAction

# enum sc_control_msg_type (ControlMessage.TYPE_*)
TYPE_INJECT_KEYCODE = 0
TYPE_INJECT_TEXT = 1
TYPE_INJECT_TOUCH_EVENT = 2
TYPE_INJECT_SCROLL_EVENT = 3
TYPE_BACK_OR_SCREEN_ON = 4
TYPE_EXPAND_NOTIFICATION_PANEL = 5
TYPE_EXPAND_SETTINGS_PANEL = 6
TYPE_COLLAPSE_PANELS = 7
TYPE_GET_CLIPBOARD = 8
TYPE_SET_CLIPBOARD = 9
TYPE_SET_DISPLAY_POWER = 10
TYPE_ROTATE_DEVICE = 11
TYPE_OPEN_HARD_KEYBOARD_SETTINGS = 15
TYPE_START_APP = 16
TYPE_RESET_VIDEO = 17
TYPE_RESIZE_DISPLAY = 21
TYPE_SCAN_FILE = 22

MAX_SIZE = 1 << 18                          # SC_CONTROL_MSG_MAX_SIZE
INJECT_TEXT_MAX_LENGTH = 300                # SC_CONTROL_MSG_INJECT_TEXT_MAX_LENGTH
CLIPBOARD_TEXT_MAX_LENGTH = MAX_SIZE - 14   # type 1 + sequence 8 + paste 1 + length 4
SCAN_FILE_PATH_MAX_LENGTH = 256             # SC_CONTROL_MSG_SCAN_FILE_PATH_MAX_LENGTH

POINTER_ID_MOUSE = (1 << 64) - 1            # SC_POINTER_ID_MOUSE, UINT64_C(-1)
POINTER_ID_GENERIC_FINGER = (1 << 64) - 2   # SC_POINTER_ID_GENERIC_FINGER, UINT64_C(-2)

# sc_copy_key
COPY_KEY_NONE = 0
COPY_KEY_COPY = 1
COPY_KEY_CUT = 2

# Where a touch or scroll happens: a pixel of the video frame plus the
# frame's size, which the server checks against the size it streams (it
# drops events meant for an older size).
Position = namedtuple("Position", "x y width height")


# ------------------------------------------------------------- the encoding --
def _position(p):
    return struct.pack(">iiHH", int(p.x), int(p.y), int(p.width), int(p.height))


def _f32(f):
    """F as a C float, so the fixed-point values come out as scrcpy's do
    (NaN as 0, too large as infinity)."""
    f = float(f)
    if math.isnan(f):
        return 0.0
    try:
        return struct.unpack(">f", struct.pack(">f", f))[0]
    except OverflowError:
        return math.copysign(math.inf, f)


def float_to_u16fp(f):
    """sc_float_to_u16fp: a float in [0, 1] as unsigned 16-bit fixed point."""
    u = int(min(max(_f32(f), 0.0), 1.0) * 65536)    # C truncates towards zero
    return 0xffff if u >= 0xffff else u


def float_to_i16fp(f):
    """sc_float_to_i16fp: a float in [-1, 1] as signed 16-bit fixed point."""
    i = int(min(max(_f32(f), -1.0), 1.0) * 32768)
    return 0x7fff if i >= 0x7fff else i


def utf8_truncation_index(data, max_len):
    """sc_str_utf8_truncation_index: the length of the longest start of
    DATA of at most MAX_LEN bytes that does not cut a UTF-8 character."""
    if len(data) <= max_len:
        return len(data)
    n = max_len
    # a continuation byte is 10xxxxxx: step back to its character's start
    while n > 0 and (data[n] & 0xC0) == 0x80:
        n -= 1
    return n


def _utf8(text):
    """TEXT as the C client has it: UTF-8, ending at the first NUL (strlen)."""
    data = (text or "").encode("utf-8", "replace")
    nul = data.find(b"\0")
    return data if nul < 0 else data[:nul]


def _string32(text, max_len):
    """write_string: 4-byte length + UTF-8 bytes (cut, not NUL-terminated)."""
    data = _utf8(text)
    n = utf8_truncation_index(data, max_len)
    return struct.pack(">I", n) + data[:n]


def _string8(text, max_len):
    """write_string_tiny: 1-byte length + UTF-8 bytes."""
    data = _utf8(text)
    n = utf8_truncation_index(data, min(max_len, 255))
    return struct.pack(">B", n) + data[:n]


# ------------------------------------------------------------- the messages --
def inject_keycode(action, keycode, repeat=0, meta_state=0):
    return struct.pack(">BBIII", TYPE_INJECT_KEYCODE, action, keycode, repeat, meta_state)


def inject_text(text):
    """Text typed on the phone, cut at 300 bytes (whole characters)."""
    return bytes([TYPE_INJECT_TEXT]) + _string32(text, INJECT_TEXT_MAX_LENGTH)


def inject_touch(action, pointer_id, position, pressure, action_button=0, buttons=0):
    """POINTER_ID may be negative (-1 is the mouse): it is sent as a u64."""
    return (struct.pack(">BBQ", TYPE_INJECT_TOUCH_EVENT, action, pointer_id & ((1 << 64) - 1))
            + _position(position)
            + struct.pack(">HII", float_to_u16fp(pressure), action_button, buttons))


def inject_scroll(position, hscroll, vscroll, buttons=0):
    """HSCROLL and VSCROLL in [-16, 16], one unit a wheel notch (positive:
    right and up); the server gets them as [-1, 1] in 16-bit fixed point."""
    h = float_to_i16fp(min(max(_f32(hscroll) / 16, -1.0), 1.0))
    v = float_to_i16fp(min(max(_f32(vscroll) / 16, -1.0), 1.0))
    return (bytes([TYPE_INJECT_SCROLL_EVENT]) + _position(position)
            + struct.pack(">hhI", h, v, buttons))


def back_or_screen_on(action):
    return bytes([TYPE_BACK_OR_SCREEN_ON, action])


def expand_notification_panel():
    return bytes([TYPE_EXPAND_NOTIFICATION_PANEL])


def expand_settings_panel():
    return bytes([TYPE_EXPAND_SETTINGS_PANEL])


def collapse_panels():
    return bytes([TYPE_COLLAPSE_PANELS])


def get_clipboard(copy_key=COPY_KEY_NONE):
    return bytes([TYPE_GET_CLIPBOARD, copy_key])


def set_clipboard(sequence, text, paste=False):
    return (struct.pack(">BQB", TYPE_SET_CLIPBOARD, sequence, 1 if paste else 0)
            + _string32(text, CLIPBOARD_TEXT_MAX_LENGTH))


def set_display_power(on):
    return bytes([TYPE_SET_DISPLAY_POWER, 1 if on else 0])


def rotate_device():
    return bytes([TYPE_ROTATE_DEVICE])


def open_hard_keyboard_settings():
    return bytes([TYPE_OPEN_HARD_KEYBOARD_SETTINGS])


def start_app(name):
    """"[+]package" ("+": force-stop it first); the server starts it on the
    display it streams."""
    return bytes([TYPE_START_APP]) + _string8(name, 255)


def reset_video():
    return bytes([TYPE_RESET_VIDEO])


def resize_display(width, height):
    return struct.pack(">BHH", TYPE_RESIZE_DISPLAY, width, height)


def scan_file(path):
    return bytes([TYPE_SCAN_FILE]) + _string32(path, SCAN_FILE_PATH_MAX_LENGTH)


# ------------------------------------------------------------- about a message --
def is_droppable(msg):
    """Touch moves and scrolls may be dropped when the socket is busy
    (sc_control_msg_is_droppable drops more; key and button events are kept
    here, so no key stays held down)."""
    if not msg:
        return False
    if msg[0] == TYPE_INJECT_TOUCH_EVENT:
        return len(msg) > 1 and msg[1] in (MotionAction.MOVE, MotionAction.HOVER_MOVE)
    return msg[0] == TYPE_INJECT_SCROLL_EVENT


_NAMES = {
    TYPE_INJECT_KEYCODE: "key", TYPE_INJECT_TEXT: "text", TYPE_INJECT_TOUCH_EVENT: "touch",
    TYPE_INJECT_SCROLL_EVENT: "scroll", TYPE_BACK_OR_SCREEN_ON: "back-or-screen-on",
    TYPE_EXPAND_NOTIFICATION_PANEL: "expand notification panel",
    TYPE_EXPAND_SETTINGS_PANEL: "expand settings panel", TYPE_COLLAPSE_PANELS: "collapse panels",
    TYPE_GET_CLIPBOARD: "get clipboard", TYPE_SET_CLIPBOARD: "clipboard",
    TYPE_SET_DISPLAY_POWER: "display power", TYPE_ROTATE_DEVICE: "rotate device",
    TYPE_OPEN_HARD_KEYBOARD_SETTINGS: "open hard keyboard settings", TYPE_START_APP: "start app",
    TYPE_RESET_VIDEO: "reset video", TYPE_RESIZE_DISPLAY: "resize display", TYPE_SCAN_FILE: "scan file",
}


def describe(msg):
    """A message for the log, in scrcpy's sc_control_msg_log words (texts
    are not shown: they may be private)."""
    if not msg:
        return "empty message"
    t = msg[0]
    name = _NAMES.get(t, "unknown message %d" % t)
    try:
        if t == TYPE_INJECT_KEYCODE:
            _, action, code, rep, meta = struct.unpack(">BBIII", msg[:14])
            return "key %s code=%d repeat=%d meta=%x" % ("down" if action == 0 else "up", code, rep, meta)
        if t in (TYPE_INJECT_TOUCH_EVENT, TYPE_INJECT_SCROLL_EVENT):
            at = 10 if t == TYPE_INJECT_TOUCH_EVENT else 1
            x, y = struct.unpack(">ii", msg[at:at + 8])
            return "%s position=%d,%d" % (name, x, y)
        if t in (TYPE_INJECT_TEXT, TYPE_SCAN_FILE):
            return "%s (%d bytes)" % (name, len(msg) - 5)
        if t == TYPE_SET_CLIPBOARD:
            return "clipboard %s (%d bytes)" % ("paste" if msg[9] else "nopaste", len(msg) - 14)
        if t == TYPE_SET_DISPLAY_POWER:
            return "display power " + ("on" if msg[1] else "off")
        if t == TYPE_START_APP:
            return "start app \"%s\"" % msg[2:].decode("utf-8", "replace")
        if t == TYPE_RESIZE_DISPLAY:
            return "resize display %dx%d" % struct.unpack(">HH", msg[1:5])
        if t == TYPE_BACK_OR_SCREEN_ON:
            return "back-or-screen-on " + ("down" if msg[1] == 0 else "up")
    except (struct.error, IndexError):
        return name + " (short)"
    return name
