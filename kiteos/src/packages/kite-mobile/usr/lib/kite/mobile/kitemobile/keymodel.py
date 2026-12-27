"""The phone keyboard's logic: which keys a field gets, which key a touch
means, when a capital starts. No GTK, no Wayland (tests/mobile/test_keys.py).

A field says what it is for with a purpose and hints (the text-input
protocol's numbers); layout_for() gives the keys. A key is 29 px wide on the
first phone, 5 mm, less than a thumb: key_at() takes the nearest key, a
little above where the finger came down (people aim with the nail and land
lower), and between two keys the letter that is likelier after the last one.
"""

CHAR, SPACE, SHIFT, BACK, ENTER, PAGE, WORD, GAP_KEY = "char", "space", "shift", "back", "enter", "page", "word", "gap"

# zwp_text_input_v3's content purposes. (v1 has date 9, time 10; a field of the
# old protocol asking for a date gets a digits pad, which serves as well.)
NORMAL, ALPHA, DIGITS, NUMBER, PHONE, URL, EMAIL, NAME, PASSWORD, PIN, DATE, TIME, DATETIME, TERMINAL = range(14)
HINT_CAPS = 0x4                 # a capital at the start of a sentence
HINT_LOWER, HINT_UPPER, HINT_TITLE = 0x8, 0x10, 0x20
HINT_HIDDEN, HINT_SENSITIVE, HINT_LINES = 0x40, 0x80, 0x200

LETTERS, NUMBERS, SYMBOLS, PAD, EMOJI = "letters", "numbers", "symbols", "pad", "emoji"


class Key:
    __slots__ = ("kind", "text", "label", "width", "page", "more")

    def __init__(self, kind, text="", label="", width=1.0, page=None, more=""):
        """MORE: what holding the key offers, the first one is shown small."""
        self.kind, self.text, self.label, self.width, self.page, self.more = kind, text, label, width, page, more

    def types(self, capital=False):
        if self.kind == SPACE:
            return " "
        if self.kind == CHAR and capital and self.text.isalpha():
            return self.text.upper()
        return self.text if self.kind in (CHAR, WORD) else None

    def __repr__(self):
        return "Key(%s %r)" % (self.kind, self.text or self.label)


# Held letters: what the languages of the Latin alphabet put on it, the commoner first. The top row has the digits
# before them (_row).
MORE = {"w": "ŵ", "e": "éèêëēęė", "r": "ř", "t": "ťþ", "y": "ýÿ", "u": "üúùûūůű", "i": "íìîïīį", "o": "öóòôõøōœő",
        "a": "áàâäãåāæą", "s": "ßśš", "d": "đďð", "g": "ğ", "l": "łľ", "z": "žźż", "c": "çćč", "n": "ñńň",
        ".": "…,?!:;", ",": ";'\"", "-": "–—_", "'": "’‘\"", "\"": "“”„", "$": "€£¥₹", "/": "\\|", "&": "§", "?": "¿", "!": "¡",
        "0": "°", "1": "½¼", "+": "±", "=": "≈≠", "*": "×"}


# The rows of letters, by the first layout that is chosen in Settings > Keyboard (xkb's names). All others: QWERTY.
QWERTY, QWERTZ, AZERTY = ("qwertyuiop", "asdfghjkl", "zxcvbnm"), ("qwertzuiop", "asdfghjkl", "yxcvbnm"), \
    ("azertyuiop", "qsdfghjklm", "wxcvbn")
BY_LAYOUT = {**dict.fromkeys(("de", "at", "ch", "li", "lu", "cz", "sk", "hu", "si", "hr", "ba", "me", "al"), QWERTZ),
             **dict.fromkeys(("fr", "be"), AZERTY)}


def letters_for(layouts):
    """The rows for "de,us" (Wayfire's xkb_layout)."""
    return BY_LAYOUT.get((layouts or "").split(",")[0].strip().lower(), QWERTY)


def _row(text, width=1.0, digits=""):
    return [Key(CHAR, c, width=width, more=digits[i:i + 1] + MORE.get(c, "")) for i, c in enumerate(text)]


def _foot(first, page, purpose):
    head = [Key(PAGE, label=first, width=1.5, page=page)]
    if page == NUMBERS and purpose in (NORMAL, ALPHA, NAME):
        head.append(Key(PAGE, label=EMOJI, page=EMOJI))
    tail = [Key(ENTER, width=1.5)]
    if purpose == EMAIL:
        middle = (Key(CHAR, "@"), Key(CHAR, ".", more=MORE["."]))
    elif purpose == URL:
        middle = (Key(CHAR, "/"), Key(CHAR, "."))
        tail.insert(0, Key(WORD, ".com", ".com", 1.4))
    else:
        middle = (Key(CHAR, ",", more=MORE[","]), Key(CHAR, ".", more=MORE["."]))
    used = sum(k.width for k in [*head, *tail, *middle])
    return [*head, middle[0], Key(SPACE, width=10.0 - used), middle[1], *tail]


# The page of pictures: three rows of eight, the groups and Backspace under them
EMOJI_ROWS, EMOJI_COLUMNS = 3, 8
RECENT = "recent"


def emoji_pages(pictures):
    """How many pages a group of PICTURES has."""
    return max(1, -(-len(pictures) // (EMOJI_ROWS * EMOJI_COLUMNS)))


def emoji_layout(pictures, page, groups):
    """The rows of the page number PAGE of PICTURES; GROUPS: [(name, its picture)], six and the ones used last."""
    size = EMOJI_ROWS * EMOJI_COLUMNS
    here = pictures[page * size:(page + 1) * size]
    here += [""] * (size - len(here))
    rows = [[Key(CHAR if c else GAP_KEY, c, width=10.0 / EMOJI_COLUMNS) for c in here[r * EMOJI_COLUMNS:(r + 1) * EMOJI_COLUMNS]]
            for r in range(EMOJI_ROWS)]
    wide = 7.0 / len(groups)
    return [*rows, [Key(PAGE, label="ABC", width=1.5, page=LETTERS), *(Key(PAGE, name, label, wide, EMOJI) for name, label in groups),
                    Key(BACK, width=1.5)]]


def without_pictures(rows):
    """ROWS without the key that leads to them; the space bar has its room."""
    foot = rows[-1]
    gone = next((k for k in foot if k.kind == PAGE and k.page == EMOJI and k.label == EMOJI), None)
    if gone is None:
        return rows
    return [*rows[:-1], [Key(SPACE, width=k.width + gone.width) if k.kind == SPACE else k for k in foot if k is not gone]]


def is_pad(purpose):
    return purpose in (DIGITS, NUMBER, PHONE, PIN, DATE, TIME, DATETIME)


def first_page(purpose):
    return PAD if is_pad(purpose) else LETTERS


def layout(page, purpose=NORMAL, letters=QWERTY):
    """The rows of PAGE for a field of PURPOSE; LETTERS: letters_for()."""
    if page == PAD:
        side = {NUMBER: "-,.", PHONE: "+*#", DATE: "/-.", TIME: ":.-", DATETIME: "/: "}.get(purpose)
        digits = [_row(r) for r in ("123", "456", "789")]
        for row in digits:
            for key in row:
                key.more = ""
        if side is None:                                    # digits only: three columns, as a phone's PIN pad
            return [*digits, [Key(BACK), Key(CHAR, "0"), Key(ENTER)]]
        last = [Key(CHAR, side[1]), Key(CHAR, "0"), Key(CHAR, side[2])] if side[2] != " " else \
            [Key(CHAR, side[1]), Key(CHAR, "0"), Key(SPACE)]
        return [digits[0] + [Key(BACK)], digits[1] + [Key(CHAR, side[0])], digits[2] + [Key(PAGE, label="ABC", page=LETTERS)],
                last + [Key(ENTER)]]
    if page == NUMBERS:
        return [_row("1234567890"), _row("-/:;()$&@\""),
                [Key(PAGE, label="#+=", width=1.5, page=SYMBOLS), *_row(".,?!'", 1.4), Key(BACK, width=1.5)],
                _foot("ABC", LETTERS, purpose)]
    if page == SYMBOLS:
        return [_row("[]{}#%^*+="), _row("_\\|~<>€£¥•"),
                [Key(PAGE, label="123", width=1.5, page=NUMBERS), *_row(".,?!'", 1.4), Key(BACK, width=1.5)],
                _foot("ABC", LETTERS, purpose)]
    return [_row(letters[0], digits="1234567890"), _row(letters[1]), [Key(SHIFT, width=1.5), *_row(letters[2]), Key(BACK, width=1.5)],
            _foot("?123", NUMBERS, purpose)]


# --------------------------------------------------------------- places --
GAP = 6                         # px between keys, and at both sides (PHONE-UX: keys 6)
ROW_GAP = 8
KEY = 44
STRIP = 48                      # over the keys: paste, the arrows, away with it; and room for the pressed key's picture
FOOT = 24                       # the gesture bar


# A screen that lies on its side is 360 high: 280 of keys would leave 44 for the app. There the
# rows are lower (a key is 70 wide, a finger finds it), and the strip's four stand in a column at the right.
LOW_TOP, LOW_KEY, LOW_GAP, SIDE = 8, 34, 6, 48 + GAP
WORDS_SIDE = 170 + GAP          # that column where words are offered: three of them, one under the other, and Away
LOW_SCREEN = 480                # a screen less high than that


def height(low=False):
    return LOW_TOP + 4 * (LOW_KEY + LOW_GAP) + FOOT if low else STRIP + 4 * (KEY + ROW_GAP) + FOOT


def places(rows, width, low=False, side=SIDE):
    """[[(key, x, y, w, h)]]: where each key of ROWS is drawn on a board WIDTH wide, lying down without the column SIDE."""
    top, key, row_gap = (LOW_TOP, LOW_KEY, LOW_GAP) if low else (STRIP, KEY, ROW_GAP)
    width -= side if low else 0
    units = max(sum(k.width for k in row) for row in rows)
    pitch = (width - GAP) / units                           # one key and the gap after it
    out = []
    for r, row in enumerate(rows):
        x = GAP + (units - sum(k.width for k in row)) * pitch / 2.0
        line = []
        for k in row:
            line.append((k, x, top + r * (key + row_gap), k.width * pitch - GAP, key))
            x += k.width * pitch
        out.append(line)
    return out


# What often follows a letter in English and Indonesian, the likeliest first.
FOLLOW = {"": "taiswdmcpbk", "a": "ntrlkdsmupgyc", "b": "eiauolr", "c": "oahektiu", "d": "aieuio", "e": "rnsdmaltcng", "f": "oiraeu",
          "g": "aeihuro", "h": "eaiotu", "i": "ntsnkdmlacg", "j": "aueoi", "k": "aeiunl", "l": "aeiludoy", "m": "aeuiopb",
          "n": "gdyatesiok", "o": "nrulmtwkfdp", "p": "aeurilo", "q": "u", "r": "aeiosutkd", "s": "etiaouhpk", "t": "heaioru",
          "u": "rntskalmdhp", "v": "eiao", "w": "aieoh", "x": "tpia", "y": "aosei", "z": "eaio"}
LOWER_BY = 4                    # px a finger lands under where it was aimed
BETWEEN = 0.20                  # of a key's width on either side of a border: there the likelier letter counts


def tool_places(count, width, low=False, column=SIDE):
    """[(x, y, w, h)]: the strip's COUNT tools, the last one at the right end; lying down one under the other."""
    if low:
        return [(width - column, LOW_TOP + i * (LOW_KEY + LOW_GAP), column - GAP, LOW_KEY) for i in range(count)]
    side, high = 48, STRIP - ROW_GAP / 2.0
    return [(GAP + i * side, 0, side, high) for i in range(count - 1)] + [(width - side - GAP, 0, side, high)]


def offer_places(wide, width, left=0.0):
    """[(x, y, w, h)] for the words offered over the keys, WIDE: how wide each is written. They share the strip between LEFT and
    its last tool evenly while they fit, else each gets its own width; those that do not fit are left out, from the end."""
    room = width - left - 48 - GAP
    wide = [max(48.0, w + 24) for w in wide]
    while wide and sum(wide) > room:
        wide.pop()
    if not wide:
        return []
    even = room / len(wide)
    if max(wide) <= even:
        wide = [even] * len(wide)
    else:
        spare = (room - sum(wide)) / len(wide)
        wide = [w + spare for w in wide]
    out, x = [], left
    for w in wide:
        out.append((x, 0, w, STRIP - ROW_GAP / 2.0))
        x += w
    return out


def tool_at(boxes, x, y):
    """Which of the BOXES a touch means, or None."""
    for i, (bx, by, w, h) in enumerate(boxes):
        if bx - GAP / 2.0 <= x <= bx + w + GAP / 2.0 and by - ROW_GAP / 2.0 <= y - LOWER_BY / 2.0 <= by + h + ROW_GAP / 2.0:
            return i
    return None


def secret(purpose, hints=0):
    """What is typed is nobody's business: no guess is made from it, and nothing of it is kept."""
    return purpose in (PASSWORD, PIN) or bool(hints & (HINT_HIDDEN | HINT_SENSITIVE))


def key_at(board, x, y, last=""):
    """(row, column) of the key a touch at X, Y means, or None beside the keys:
    the strip over them or, lying down, the column at their right. LAST is the
    letter typed before; None: a password, whose letters follow no language, and
    only the place counts."""
    y -= LOWER_BY
    if board[0][0][2] >= STRIP:
        if y < board[0][0][2] - ROW_GAP:
            return None
    elif x > max(row[-1][1] + row[-1][3] for row in board) + GAP / 2.0:
        return None
    r = min(range(len(board)), key=lambda i: abs(board[i][0][2] + board[i][0][4] / 2.0 - y))
    row = board[r]

    def off(c):
        _k, kx, _y, w, _h = row[c]
        return max(kx - GAP / 2.0 - x, x - (kx + w + GAP / 2.0), 0.0)
    c = min(range(len(row)), key=lambda i: (off(i), abs(row[i][1] + row[i][3] / 2.0 - x)))
    key, kx, _y, w, _h = row[c]
    if last is not None and key.kind == CHAR and key.text.isalpha() and off(c) == 0:
        side = -1 if x < kx + w / 2.0 else 1
        border = (x - (kx - GAP / 2.0)) if side < 0 else (kx + w + GAP / 2.0 - x)
        other = c + side
        if border < BETWEEN * w and 0 <= other < len(row) and row[other][0].kind == CHAR and row[other][0].text.isalpha():
            likely = FOLLOW.get(last.lower(), "")

            def rank(letter):
                found = likely.find(letter)
                return found if found >= 0 else 30
            if rank(row[other][0].text) + 6 < rank(key.text):
                c = other
    return r, c


def starts_sentence(before, purpose, hints):
    """The next letter is a capital by itself. BEFORE: the text before the
    cursor, or None when the app does not say."""
    if hints & HINT_UPPER:
        return True
    if purpose not in (NORMAL, ALPHA, NAME) or hints & (HINT_LOWER | HINT_HIDDEN | HINT_SENSITIVE):
        return False
    if before is None:
        return False
    if purpose == NAME or hints & HINT_TITLE:
        return not before or before[-1].isspace() or before[-1] == "-"
    if not hints & HINT_CAPS:
        return False
    text = before.rstrip(" ")
    return not text or text[-1] == "\n" or (text[-1] in ".!?" and len(text) < len(before))


class Shift:
    """off, once (the next letter) or locked (tapped twice)."""
    OFF, ONCE, LOCKED = 0, 1, 2
    TWICE_S = 0.4

    def __init__(self):
        self.state, self.tapped, self.own = self.OFF, -9.0, False

    @property
    def on(self):
        return self.state != self.OFF

    def tap(self, now):
        if self.state == self.LOCKED:
            self.state = self.OFF
        elif self.state == self.ONCE:
            self.state = self.LOCKED if now - self.tapped < self.TWICE_S else self.OFF
        else:
            self.state = self.ONCE
        self.tapped, self.own = now, True

    def typed(self):
        if self.state == self.ONCE:
            self.state = self.OFF
        self.own = False

    def suggest(self, capital):
        """The start of a sentence; what the person set stands."""
        if self.state != self.LOCKED and not self.own:
            self.state = self.ONCE if capital else self.OFF


class Wish:
    """Whether the keyboard should be up (docs/PHONE-UX.md, "Keyboard").

    A field that takes the focus opens it when a finger's tap led there, or
    the page asked for it, or it was up when this window was left. TAPS False:
    nobody tells about taps, so every field opens it."""
    TAP_S = 0.6                 # a tap counts for a focus this much later

    def __init__(self, taps=False):
        self.taps = taps
        self.up = False
        self.field = False
        self.window = None
        self.was_up = {}        # window -> it was up when the field went
        self.tapped = -9.0
        self.keys = False       # somebody types on real keys
        self.auto = True        # Settings > Keyboard, "Open it by itself"

    def tap(self, now):
        self.tapped = now

    def enter(self, now):
        """A field has the focus (again): returns whether to be up."""
        fresh = not self.field
        self.field = True
        touched = now - self.tapped < self.TAP_S
        if touched:
            self.keys = False
        if self.keys or not self.auto:
            return self.up
        if not self.taps or touched or (fresh and self.was_up.get(self.window)):
            self.up = True
        return self.up

    def leave(self):
        """No field has the focus any more (after a moment: fields change)."""
        if self.field:
            self.was_up[self.window] = self.up
        self.field = self.up = False
        return False

    def put_away(self):
        """The person closed it: it stays away until the next tap into a field."""
        self.up = False
        self.was_up[self.window] = False
        return False

    def ask(self, up):
        """A page or a button asked."""
        self.up = up
        self.keys = self.keys and not up
        return up

    def real_keys(self):
        self.keys, self.up = True, False
        return False

    def look_at(self, window):
        self.window = window
        if len(self.was_up) > 40:
            self.was_up.clear()
