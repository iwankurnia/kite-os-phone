"""The on-screen keyboard's logic, without GTK or Wayland (part of kite-shell;
drawn by oskview.py, wired to the compositor by oskwl.py, started by osk.py).

Four small pieces, each tested on its own (tests/shell/test_osk_model.py):

    layout(page)         the keys (the Hide button is not one: it is in the taskbar) of a page as rows of Key (QWERTY letters,
                         numbers and symbols, a second symbols page)
    Shift                off -> once (one capital) -> off; a second tap inside
                         DOUBLE_TAP_S makes Caps Lock; a tap turns it off
    Visibility           whether the keyboard should be on screen, from the
                         input method's activate/deactivate and the Hide key
    page_for(purpose)    the page a field starts on (a number field opens the
                         numbers)
    split_at(row)        where a row parts in the floating keyboard (split_sizes
                         says how wide its halves and the gap between are;
                         split_button where its round switch sits)

Nothing here reads a clock, a file or the display: times are passed in.
"""

# ---------------------------------------------------------------- keys --
CHAR, SPACE, SHIFT, BACKSPACE, ENTER, PAGE, HIDE = ("char", "space", "shift", "backspace", "enter",
                                                    "page", "hide")
LETTERS, NUMBERS, SYMBOLS = "letters", "numbers", "symbols"
PAGES = (LETTERS, NUMBERS, SYMBOLS)

DOUBLE_TAP_S = 0.40          # Shift tapped twice inside this: Caps Lock
REPEAT_DELAY_MS = 420        # a held Backspace: first repeat after this ...
REPEAT_MS = 55               # ... then every this many


class Key:
    """One key. KIND is one of the constants above; TEXT is what a CHAR key
    types (its lower-case form; shifted() gives the capital); LABEL what it
    shows when that is not the text (the page keys: "123", "ABC", "#+=");
    WIDTH is in key units (a letter is 1)."""

    __slots__ = ("kind", "text", "label", "width", "page")

    def __init__(self, kind, text="", label="", width=1.0, page=None):
        self.kind, self.text, self.label, self.width, self.page = kind, text, label, width, page

    def shown(self, shift_on=False):
        """The text on the key cap."""
        if self.kind == CHAR:
            return self.shifted() if shift_on else self.text
        return self.label or self.text

    def shifted(self):
        return self.text.upper() if self.text.isalpha() else self.text

    def types(self, shift_on=False):
        """What a CHAR or SPACE key sends: the text, or None for the others."""
        if self.kind == CHAR:
            return self.shifted() if shift_on else self.text
        if self.kind == SPACE:
            return " "
        return None

    def __repr__(self):
        return "Key(%s %r %.1f)" % (self.kind, self.shown(), self.width)


def _chars(text, width=1.0):
    return [Key(CHAR, c, width=width) for c in text]


def _bottom(first_label, first_page, split=False):
    """The bottom row every page shares: the page key, comma, space, full
    stop, Enter. Ten units wide and symmetric: the keys left of the space
    bar (page key + comma) are as wide as those right of it (full stop +
    Enter), so the space bar is exactly in the middle. Enter is as wide as
    Backspace. Hide keyboard is not a key: its button is at the
    left end of the taskbar (hide_button_visible()); nor is the floating
    keyboard's switch (a round button above the board, oskview).

    SPLIT (the floating keyboard) cuts the space bar in two, one for each
    thumb, where the rows above part (SPLIT_POINT)."""
    head = [Key(PAGE, label=first_label, width=1.5, page=first_page), Key(CHAR, ",", width=1.0)]
    tail = [Key(CHAR, ".", width=1.0), Key(ENTER, width=1.5)]
    space = 10.0 - sum(k.width for k in head + tail)
    if not split:
        return head + [Key(SPACE, label="", width=space)] + tail
    left = SPLIT_POINT - sum(k.width for k in head)   # the halves part where rows 2 and 3 do
    return head + [Key(SPACE, label="", width=left), Key(SPACE, label="", width=space - left)] + tail


def layout(page, split=False):
    """The rows of PAGE: a list of rows, each a list of Key. Every row is
    ten units wide (the second letter row has half a unit of padding each
    side, which the view adds: row_padding()). SPLIT: the floating keyboard's
    two space bars (_bottom)."""
    if page == NUMBERS:
        return [
            _chars("1234567890"),
            _chars("-/:;()$&@\""),
            [Key(PAGE, label="#+=", width=1.5, page=SYMBOLS)] + _chars(".,?!'", 1.4) + [Key(BACKSPACE, width=1.5)],
            _bottom("ABC", LETTERS, split),
        ]
    if page == SYMBOLS:
        return [
            _chars("[]{}#%^*+="),
            _chars("_\\|~<>€£¥•"),       # the full stop is in the bottom row: its place here has the backtick
            [Key(PAGE, label="123", width=1.5, page=NUMBERS)] + _chars("`,?!'", 1.4) + [Key(BACKSPACE, width=1.5)],
            _bottom("ABC", LETTERS, split),
        ]
    return [
        _chars("qwertyuiop"),
        _chars("asdfghjkl"),
        [Key(SHIFT, width=1.5)] + _chars("zxcvbnm", 1.0) + [Key(BACKSPACE, width=1.5)],
        _bottom("123", NUMBERS, split),
    ]


def row_units(row):
    return sum(k.width for k in row)


def row_padding(row):
    """Units of empty space at each side of ROW, so that a short row (the
    nine home-row letters) sits in the middle of a ten-unit keyboard."""
    return max(0.0, (10.0 - row_units(row)) / 2.0)


def row_rects(row, width, gap, middle=0):
    """[(x, w)] for each key of ROW in a keyboard WIDTH px wide with GAP px
    between keys: the ten units share the width left after the gaps of a
    full row, so rows line up. MIDDLE (the floating keyboard): the right half
    of the row (split_at) moves MIDDLE px right, leaving that gap between
    the halves; WIDTH is then the keys' width without it."""
    unit = (width - 9 * gap) / 10.0           # a ten-key row has nine gaps
    x = row_padding(row) * (unit + gap)
    cut = split_at(row) if middle > 0 else len(row)
    out = []
    for i, key in enumerate(row):
        if i == cut:
            x += middle
        w = key.width * unit + (key.width - 1) * gap
        out.append((x, w))
        x += w + gap
    return out


# ------------------------------------------------ the floating keyboard --
# Owner, 2026-12-13: "a toggle for floating keyboard, where the key is divided
# into 2 for thumb reachability". One strip across the screen, as always (the
# windows still make room above it); its keys part in two halves, one at each
# edge, with an empty gap of Mica between (his pick over two floating
# panels). It splits in portrait too (his pick), with smaller keys there.
SPLIT_POINT = 5.5            # units: a row parts at its first key whose middle lies right of 5 (rows 2-4 at 5.5)
SPLIT_HALF_MM = 95.0         # a half's widest row when the screen's size is known: within a thumb's reach
SPLIT_HALF_SHARE = 0.34      # size unknown, landscape: a half is at most this share of the screen's width
SPLIT_GAP_SHARE = 0.16       # the gap between the halves is at least this share of the screen's width
SPLIT_KEY = "osk_split"      # shell.ini [kite-shell]: true while the keyboard is split (missing: off)


def button_room(key_h, gap):
    """px a strip needs beside the keys for the switch (desktop layout): its
    width and a gap each side."""
    return int(2 * max(17.0, key_h * 0.42) + 2 * gap + 0.999)


def split_button(width, headroom, key_h, gap, tablet=True, board_w=None, middle=0):
    """(centre x, centre y, radius) of the floating keyboard's round switch
    (owner, 2026-12-13: "put the toggle somewhere else"; his pick: a small
    button above the board's top-right corner) on a board WIDTH px wide with
    HEADROOM px of clear space above it.

    TABLET layout: in the clear space above the board (kept for the key
    pop-ups), against the right edge, its bottom GAP px above the board; the
    tablet layout's dock sits in the middle, nothing else is there.
    Desktop layout (owner: "please mind the right taskbar content when we're
    not in tablet mode"): the taskbar runs the whole width just above the
    board, its tray and clock at the right end, so the switch goes inside the
    strip, beside the top row: in the margin right of the keys (BOARD_W, the
    keys' width with their margins; Keyboard.plan keeps button_room() free
    there), or, floating (MIDDLE px between the halves), in the middle of the
    gap."""
    r = max(17.0, key_h * 0.42)                    # 34 px across at least
    side = side_margin(gap)
    if tablet:
        return width - side - r, headroom - gap - r, r
    cy = headroom + gap + key_h / 2.0              # level with the top row
    if middle > 0:
        return width / 2.0, cy, r
    keys_right = (width + (board_w or width)) / 2.0 - side
    return keys_right + (width - keys_right) / 2.0, cy, r


def split_button_hit(width, headroom, key_h, gap, x, y, tablet=True, board_w=None, middle=0):
    """Whether a finger at X, Y (board coordinates) is on the switch: its
    circle and a margin of a gap round it (a touch target)."""
    cx, cy, r = split_button(width, headroom, key_h, gap, tablet, board_w, middle)
    reach = r + gap
    return (x - cx) ** 2 + (y - cy) ** 2 <= reach * reach


# Which layout the shell shows (owner, 2026-12-13): the shell (osk.py) writes
# "tablet" or "desktop" here whenever kiteshell/tabletlayout changes; kite-osk
# reads it when the board opens and follows it through an inotify watch.
# Missing (an older shell): the desktop layout, where the switch keeps clear
# of the taskbar.
TABLET, DESKTOP = "tablet", "desktop"


def split_button_path(env):
    """Where kite-osk says where its switch is, for the tablet layout's dock
    (owner, 2026-12-13: "for keyboard button, please align that with dock when
    keyboard hide, and align with split keyboard button when show"): one line
    "ABOVE RADIUS SIDE" in logical px while the board is up in the tablet
    layout (format_split_button); no file otherwise."""
    base = env.get("XDG_RUNTIME_DIR") or "/tmp"
    return base.rstrip("/") + "/kite/osk-split-button"


def format_split_button(key_h, gap):
    """"ABOVE RADIUS SIDE": how far the switch's centre lies above the top of
    the board's strip, its radius, and its edge's gap from the screen's right
    edge (split_button in the tablet layout)."""
    r = max(17.0, key_h * 0.42)
    return "%d %d %d" % (int(round(gap + r)), int(round(r)), side_margin(gap))


def parse_split_button(text):
    """(above, radius, side) from format_split_button's line, or None."""
    try:
        above, radius, side = (int(v) for v in (text or "").split())
        return above, radius, side
    except ValueError:
        return None


def layout_path(env):
    base = env.get("XDG_RUNTIME_DIR") or "/tmp"
    return base.rstrip("/") + "/kite/osk-layout"


def parse_layout(text):
    return TABLET if (text or "").strip() == TABLET else DESKTOP


TYPE_MAX = 64               # characters kite-osk takes from one request (an emoji is at most a few)


def type_path(env):
    """Text the shell asks kite-osk to type (the emoji picker, kiteshell/insert.py):
    kite-osk holds the input method, so it commits it into the text field."""
    base = env.get("XDG_RUNTIME_DIR") or "/tmp"
    return base.rstrip("/") + "/kite/osk-type"


def parse_type_request(text, now, fresh_s=2.0):
    """The text of a request file ("TIME\\nTEXT", insert.type_request), or None
    when it is malformed, empty or older than FRESH_S seconds at NOW (a request
    left over from a keyboard that was not running must not type later)."""
    stamp, sep, body = (text or "").partition("\n")
    if not sep or not body:
        return None
    try:
        when = float(stamp)
    except ValueError:
        return None
    if not (now - fresh_s <= when <= now + fresh_s):
        return None
    return body[:TYPE_MAX]


def split_at(row):
    """Index of the first key of ROW's right half: the first whose middle
    lies right of five units (the row's padding counted), so "qwert" |
    "yuiop", "asdfg" | "hjkl", Shift "zxcv" | "bnm" Backspace, and on the
    number pages "#+=" ". , ?" | "! '" Backspace."""
    x = row_padding(row)
    for i, key in enumerate(row):
        if x + key.width / 2.0 > 5.0:
            return i
        x += key.width
    return len(row)


def split_sizes(screen_w, screen_h, mm_w=0, mm_h=0):
    """(key height, gap, board width, board height, middle) for the floating
    keyboard on a SCREEN_W x SCREEN_H px screen: the keys as board_size()
    makes them, narrowed so each half (SPLIT_POINT units, the widest) stays
    within a thumb's reach (SPLIT_HALF_MM, else SPLIT_HALF_SHARE of a
    landscape screen's width) and the gap between is at least SPLIT_GAP_SHARE of the width;
    the board then spans the whole screen (board width, the keys and both
    side margins, + MIDDLE). A key never gets taller than KEY_ASPECT times its width (so
    portrait gets shorter keys and a lower board), nor shorter than MIN_KEY."""
    key_h, gap, board_w, _h = board_size(screen_w, screen_h, mm_w, mm_h)
    width = max(screen_w, 320)
    side = side_margin(gap)
    unit = (board_w - 2 * side - 9 * gap) / 10.0            # the one-piece board's key
    ppmm = physical(screen_w, screen_h, mm_w, mm_h)
    if ppmm:
        half = SPLIT_HALF_MM * ppmm[0]
    elif screen_w > screen_h:
        half = SPLIT_HALF_SHARE * width
    else:
        half = width                      # portrait, size unknown: only the gap limits the halves
    half = min(half, (width - 2 * side - SPLIT_GAP_SHARE * width) / 2.0)
    # widest half: SPLIT_POINT units with a gap after each whole one
    unit = max(1.0, min(unit, (half + gap) / SPLIT_POINT - gap))
    key_h = max(MIN_KEY, min(key_h, int(unit * KEY_ASPECT)))
    gap = max(5, key_h // 8)
    side = side_margin(gap)
    keys_w = int(round(10 * unit + 9 * gap))
    middle = max(0, width - 2 * side - keys_w)
    return key_h, gap, keys_w + 2 * side, board_height(key_h, gap), middle


def key_at(rows_rects, x, y):
    """The (row, column) of the key under (x, y), or None. ROWS_RECTS is
    [(y, h, [(x, w)])]. A point in a gap belongs to the nearest key (a
    finger between two keys never hits nothing, as on a phone), but a point
    outside the keyboard's rows, above the first or below the last by more
    than half a row, hits nothing."""
    if not rows_rects:
        return None
    best_row, best_rd = None, None
    for r, (ry, rh, _cells) in enumerate(rows_rects):
        d = 0 if ry <= y < ry + rh else min(abs(y - ry), abs(y - (ry + rh)))
        if best_rd is None or d < best_rd:
            best_row, best_rd = r, d
    ry, rh, cells = rows_rects[best_row]
    if best_rd > rh / 2:
        return None
    best, best_d = None, None
    for c, (cx, cw) in enumerate(cells):
        d = 0 if cx <= x < cx + cw else min(abs(x - cx), abs(x - (cx + cw)))
        if best_d is None or d < best_d:
            best, best_d = c, d
    return (best_row, best) if best is not None else None


# ---------------------------------------------------------------- shift --
OFF, ONCE, CAPS = "off", "once", "caps"


class Shift:
    """Shift as on a phone. One tap: the next letter is a capital, then it
    is off again. A second tap within DOUBLE_TAP_S: Caps Lock. A tap while
    it is on (once or caps): off."""

    def __init__(self):
        self.state = OFF
        self.last_tap = None

    @property
    def on(self):
        return self.state != OFF

    def tap(self, now):
        double = self.last_tap is not None and 0 <= now - self.last_tap <= DOUBLE_TAP_S
        if self.state == OFF:
            self.state = ONCE
        elif self.state == ONCE and double:
            self.state = CAPS
        else:
            self.state = OFF
        self.last_tap = now
        return self.state

    def typed(self):
        """A letter was typed: a single capital is used up."""
        if self.state == ONCE:
            self.state = OFF
            return True
        return False

    def reset(self, state=OFF):
        self.state = state
        self.last_tap = None


# ----------------------------------------------------------- visibility --
class Visibility:
    """When the keyboard is on screen: while a text field is active (the
    input method got `activate`) and the Hide key has not been pressed for
    it. Hide stays in force until the focus leaves the field (deactivate)
    and a field is entered again, which is the Android and iOS behaviour
    (the keyboard comes back when you tap into a field after leaving it).

    Each method returns whether the keyboard should be shown after it."""

    def __init__(self):
        self.active = False
        self.dismissed = False

    @property
    def shown(self):
        return self.active and not self.dismissed

    def activate(self):
        self.active = True
        self.dismissed = False
        return self.shown

    def deactivate(self):
        self.active = False
        self.dismissed = False
        return self.shown

    def hide_key(self):
        self.dismissed = True
        return self.shown


# Keys that are only modifiers or locks: pressing one is not typing.
MODIFIER_KEYCODES = frozenset((29, 42, 54, 56, 97, 100, 125, 126, 58, 69, 70))


class Grab:
    """The keyboard grab of an active text field (zwp_input_method_context_v1
    .grab_keyboard): the compositor gives the input method every key and
    modifiers event of every keyboard, physical or virtual, instead of the
    application. Wayfire 0.9 sends them as the keyboards produce them
    (plugins/protocols/input-method-v1.cpp); nothing reaches the application
    unless it is passed back with context.key / context.modifiers, so EVERY
    event is forwarded first, unchanged (time, key, state, the modifier masks),
    and only then looked at.

    A press on a physical keyboard ends the on-screen keyboard until the next
    text field (the Android behaviour): ON_TYPING() is called once per context.
    The on-screen keyboard's own virtual-keyboard presses come back through
    the grab too; they are told apart by (key, time), because kite-osk chose
    the time it sent them with (own()). Taps on the board never hide it.

    FORWARD_KEY(time, code, state), FORWARD_MODS(depressed, latched, locked,
    group) and ON_TYPING() are the Wayland side; no compositor is needed to
    test this."""

    REMEMBER = 32

    def __init__(self, forward_key, forward_mods, on_typing):
        self.forward_key, self.forward_mods, self.on_typing = forward_key, forward_mods, on_typing
        self.own_keys = []
        self.typed = False

    def reset(self):
        """A new text field (context): typing may hide the board again."""
        self.own_keys = []
        self.typed = False

    def own(self, code, time):
        """kite-osk is about to send this key through its virtual keyboard."""
        self.own_keys.append((code, time & 0xFFFFFFFF))
        del self.own_keys[:-self.REMEMBER]

    def key(self, time, code, state):
        """One grabbed key event; True when it hid the board."""
        self.forward_key(time, code, state)
        mark = (code, time & 0xFFFFFFFF)
        if mark in self.own_keys:
            self.own_keys.remove(mark)
            return False                       # our own key coming back
        if state == 1 and not self.typed and code not in MODIFIER_KEYCODES:
            self.typed = True
            self.on_typing()
            return True
        return False

    def modifiers(self, depressed, latched, locked, group):
        self.forward_mods(depressed, latched, locked, group)


# What a field is for, in the numbers of the protocol its program speaks: the compositor hands them on as they are.
# text-input-v3 (GTK, Chromium): 9 a PIN, 10 date, 11 time, 12 both; v1: 9 date, 10 time, 11 both, 12 a terminal.
PURPOSE_DIGITS, PURPOSE_NUMBER, PURPOSE_PHONE = 2, 3, 4
PURPOSE_PIN = 9
WITH_NUMBERS = (PURPOSE_DIGITS, PURPOSE_NUMBER, PURPOSE_PHONE, PURPOSE_PIN, 10, 11)


def page_for(purpose):
    """The page a field starts on: numbers for digits, a number, a telephone
    number, a PIN, a date or a time, letters for anything else (including a password)."""
    return NUMBERS if purpose in WITH_NUMBERS else LETTERS


# ------------------------------------------------------------- sizes --
MAX_SHARE = 0.40             # the keyboard never takes more than this of the screen's height, as on phones
MIN_KEY, MAX_KEY = 40, 66    # px: a touch target at least, and no more on a screen of unknown size (was 60)
MAX_BOARD_W = 1180
KEY_ASPECT = 1.4             # a key is never taller than this times its width (narrow portrait screens)
FALLBACK_DIV = 16            # size unknown: a key is this fraction of the screen's height (was 13, then 18)
# Key height on a phone-sized screen, on a tablet or bigger (owner, 2026-12-10: "a bit
# taller"; was 7.5 and 9.0 mm).
PHONE_KEY_MM, TABLET_KEY_MM = 8.0, 10.5
PHONE_DIAG_MM, TABLET_DIAG_MM = 190.0, 300.0   # screen diagonal (mm) up to which a screen counts as a phone / from which a tablet
POPUP_BELOW_MM = 8.0         # a key narrower than this gets the pop-up preview (phones); wider ones do not
POPUP_FONT_RATIO = 2.2       # size unknown: pop-up when a key is narrower than this many font heights
FONT_SHARE = 0.42            # the key font's size as a share of the key height


def side_margin(gap):
    """px between the board's edge and the first and last key, each side."""
    return max(4, gap)


def physical(screen_w, screen_h, mm_w=0, mm_h=0):
    """(px per mm across, px per mm down) when the output reports a plausible
    size (between 40 and 600 dpi), else None."""
    try:
        if mm_w and mm_h and mm_w > 0 and mm_h > 0:
            px_x, px_y = screen_w / float(mm_w), screen_h / float(mm_h)
            if 40 / 25.4 <= px_x <= 600 / 25.4 and 40 / 25.4 <= px_y <= 600 / 25.4:
                return px_x, px_y
    except (TypeError, ZeroDivisionError):
        pass
    return None


def key_height_mm(mm_w, mm_h):
    """The key height (mm) wanted on a screen of MM_W x MM_H mm: 8 mm on a
    phone-sized screen (diagonal up to 190 mm, about 7.5 inches), 10.5 mm from a
    300 mm diagonal (about 12 inches), in between on a straight line."""
    diag = (mm_w * mm_w + mm_h * mm_h) ** 0.5
    if diag <= PHONE_DIAG_MM:
        return PHONE_KEY_MM
    if diag >= TABLET_DIAG_MM:
        return TABLET_KEY_MM
    t = (diag - PHONE_DIAG_MM) / (TABLET_DIAG_MM - PHONE_DIAG_MM)
    return PHONE_KEY_MM + t * (TABLET_KEY_MM - PHONE_KEY_MM)


def popup_wanted(key_w, key_h, px_per_mm_x=None):
    """Whether pressing a key shows the magnified preview: on phones, where
    the finger hides the key, not on a key big enough to read under a
    finger. By physical width when known (narrower than 8 mm), else by the
    key's pixel width against its font size (narrower than 2.2 font heights)."""
    if px_per_mm_x:
        return key_w / float(px_per_mm_x) < POPUP_BELOW_MM
    return key_w < POPUP_FONT_RATIO * FONT_SHARE * key_h


def board_height(key_h, gap):
    """The board's height: a gap, four rows with three gaps, then the bottom
    pad (no strip: Hide is in the taskbar)."""
    return gap + 4 * key_h + 3 * gap + (gap + 3)


def board_size(screen_w, screen_h, mm_w=0, mm_h=0):
    """(key height, gap, board width, board height) in px for a screen of
    SCREEN_W x SCREEN_H px, landscape or portrait, MM_W x MM_H mm when the
    output reports its size (0 when it does not).

    Key height: by physical size when known (key_height_mm(): 7.5 mm on a
    phone-sized screen up to 9 mm on a tablet or bigger), else a
    eighteenth of the screen's height (40 to 60 px). Then it is held to: at
    most MAX_SHARE of the screen's height for the whole keyboard, at most
    KEY_ASPECT times a key's width (a narrow portrait screen does not get tall
    thin keys), and at least 40 px (a touch target; on a screen under about 480
    px high this floor wins over the share). The board is no wider than 1180 px
    (a wide screen gets a centred keyboard, not a stretched one)."""
    width = min(max(screen_w, 320), MAX_BOARD_W)
    ppmm = physical(screen_w, screen_h, mm_w, mm_h)
    if ppmm:
        key_h = int(round(key_height_mm(mm_w, mm_h) * ppmm[1]))
        key_h = min(key_h, 160)
    else:
        key_h = min(screen_h // FALLBACK_DIV, MAX_KEY)

    height_for = board_height

    while key_h > MIN_KEY and height_for(key_h, max(5, key_h // 8)) > MAX_SHARE * screen_h:
        key_h -= 1
    gap = max(5, key_h // 8)
    unit = (width - 2 * side_margin(gap) - 9 * gap) / 10.0
    key_h = max(MIN_KEY, min(key_h, int(unit * KEY_ASPECT)))
    gap = max(5, key_h // 8)
    return key_h, gap, width, height_for(key_h, gap)


# ------------------------------------------------- taskbar order (shell) --
# Wanted, bottom up: keyboard, taskbar, windows, with ONE resize of the windows
# per open and per close and no jump of the taskbar. Wayfire stacks reserved
# areas (exclusive zone above 0) in the order they registered, so a keyboard
# that reserved its own space would sit above the taskbar, and swapping them
# afterwards (zone dances) resizes windows two or three times and makes the
# taskbar pop. So the keyboard NEVER reserves space (zone -1: the screen's
# edge, over everything). The taskbar carries the keyboard's space instead:
#
#   opening  the keyboard says where its slide starts and ends, how long it
#            takes and when it began; the taskbar's surface is made tall (the
#            keyboard's height more, transparent and without input there) and
#            the bar inside it is lifted by the keyboard's visible height on
#            the same curve and clock, so the two move as one.
#   shown    the slide is over: the taskbar's zone becomes its own plus the
#            keyboard's height (the windows resize once, hidden by the keyboard).
#   closing  the zone is its own again at once (the windows grow once, while
#            the keyboard still covers that space) and the bar is lowered in
#            step with the keyboard's slide.
#   hidden   the surface is its normal height again.
#
# The state file is one line: "<state> <height> <from> <to> <ms> <t0>" (the
# board's height; the slide's first and last offset, px; its length, ms; and
# its start, microseconds of CLOCK_MONOTONIC), or just the state.
OPENING, SHOWN, CLOSING, HIDDEN = "opening", "shown", "closing", "hidden"
STATES = (OPENING, SHOWN, CLOSING)


def state_path(env):
    """Where kite-osk says its state (env is os.environ): the user's runtime dir."""
    base = env.get("XDG_RUNTIME_DIR") or "/tmp"
    return base.rstrip("/") + "/kite/osk-state"


def ease_out(t):
    """The slide's curve (cubic ease-out), T from 0 to 1."""
    t = min(1.0, max(0.0, t))
    return 1 - (1 - t) ** 3


class Line:
    """What the state file says: the state and the slide's numbers."""

    def __init__(self, state=HIDDEN, h=0.0, start=0.0, end=0.0, ms=0.0, t0=0.0):
        self.state, self.h, self.start, self.end, self.ms, self.t0 = state, h, start, end, ms, t0

    def __eq__(self, other):
        return isinstance(other, Line) and vars(self) == vars(other)


def format_line(state, h=0, start=0, end=0, ms=0, t0=0):
    if state == HIDDEN:
        return HIDDEN
    return "%s %d %.1f %.1f %d %d" % (state, round(h), start, end, round(ms), round(t0))


def parse_line(text):
    """A Line from the state file's text (anything unreadable is HIDDEN)."""
    words = (text or "").split()
    if not words or words[0] not in STATES:
        return Line()
    try:
        nums = [float(w) for w in words[1:6]]
    except ValueError:
        return Line()
    nums += [0.0] * (5 - len(nums))
    return Line(words[0], *nums)


def parse_state(text):
    """OPENING, SHOWN, CLOSING or HIDDEN from the state file's text."""
    return parse_line(text).state


def lift_at(h, start, end, ms, t0, now):
    """How many px of the keyboard (of H, its board's height) are in view at NOW
    (microseconds), for a slide of the window from offset START to END px over
    MS ms from T0. The window is the board plus clear space above it, so the
    board is in view only once the offset is under H."""
    if ms <= 0 or now >= t0 + ms * 1000.0:
        offset = end
    elif now <= t0:
        offset = start
    else:
        offset = start + (end - start) * ease_out((now - t0) / (ms * 1000.0))
    return min(float(h), max(0.0, h - offset))


def hide_button_visible(state):
    """Whether the taskbar shows its Hide-keyboard button: while the keyboard
    is opening or shown, not while it closes or when it is hidden (or died)."""
    return state in (OPENING, SHOWN)


def taskbar_zone(state, zone, h=0):
    """The exclusive zone the taskbar holds for a keyboard in STATE of height H,
    ZONE being its own (its height, or 0 when it auto-hides): the keyboard's
    space is added only while it is fully up."""
    return zone + (int(h) if state == SHOWN else 0)
