"""Subtitles that are words, for Video: what is said, and what is only written in the picture. No GTK, no GStreamer.

    decoded(data)               the text of a file, by its mark or by guess
    plain(text)                 (the words without orders in braces, whether they belong to the top)
    Lines()                     .feed(data, pts, duration): one line a packet, with Pango's markup if it is any
    Styled(head)                the same for .ass and .ssa; .file(text) reads a whole file
    Web(headed)                 the same for WebVTT, inside a film and as a file
    subrip(text)                a whole .srt file

.ass and .ssa can place, turn and animate every letter, and draw. Here they are read to be able to follow the film:
what is said stands whole at the foot, signs (what has a place of its own) at the top, out of its way, and drawings are left out.
"""
import html
import re

from kiteapps.picsub import SECOND, Step, Words

LETTERS = 4                             # so short, with a place of its own, a line may be a piece of one (karaoke)
LONGEST = 2000                          # letters of one line
SAMPLE = 200000                         # bytes a guess is made by
NEVER_SAID = 4 * SECOND                 # how long a line is on that does not say so
ORDER = ("layer", "start", "end", "style", "name", "marginl", "marginr", "marginv", "effect", "text")

# --------------------------------------------------------------- letters --
# The commonest letters of the languages that use an encoding, as their bytes there: about two thirds of a text.
COMMON = {
    "cp1251": bytes.fromhex("eee5e0e8edf2f1ebe2f0"),            # Russian, and near enough its neighbours
    "koi8-r": bytes.fromhex("cfc5c1c9ced4d3ccd7d2"),
    "cp1253": bytes.fromhex("e1efe9e5f4f3ede7f5f1f0ea"),
    "cp1255": bytes.fromhex("e9e5e4ece0f8faeef9e1"),
    "cp1256": bytes.fromhex("c7e1ede3e6e4d1cac8dae5"),
    "cp874": bytes.fromhex("d2b9c3e0cda1e8e9a7c1d5c2"),
}


# And of the languages with two bytes a letter: such a text is full of these signs, other bytes taken for one have few.
KANA = "".join(map(chr, range(0x3041, 0x30fb)))
COMMON_SIGNS = (
    ("cp932", KANA), ("euc_jp", KANA),
    ("cp949", "이다는을를에의가고하지나은도로기사아어그해한안서거내니라만게요있네야여자리시대인정제수일말보면없었했왜뭐너좀잘우것건당신들세오와과"),
    ("gb18030", "的一是不了在有我他这中大来上国个到说们为你好时要就会那得着么没去过还什知道可以她很看想吗吧啊能对下都子天生出里后面自"),
    ("big5hkscs", "的一是不了在有我他這中大來上國個到說們為你好時要就會那得著麼沒去過還什知道可以她很看想嗎吧啊能對下都子天生出裡後面自"),
)


def _asian(data):
    """An encoding of two bytes a letter, or None. On strong evidence only: a "\xb6\xb6", a dash before a quotation mark or one
    accent after an apostrophe make such a letter too, and an English film must not get Korean signs."""
    plain_words = len(re.findall(rb"(?<![\x80-\xff])[A-Za-z]{2,}", data))
    best = (0, None)
    for name, common in COMMON_SIGNS:
        try:
            text = data.decode(name)
        except UnicodeDecodeError:
            continue
        letters = [c for c in text if c > "\u2fff" and c.isalpha()]
        letters = [c for c in letters if len(set(c.encode(name))) > 1]
        kinds = set(letters)
        many = len(kinds) >= 10 and len(letters) > 0.4 * plain_words
        most = len(kinds) >= 2 and len(letters) > 2 * plain_words
        share = sum(c in common for c in letters) / max(1, len(letters))
        if (many or most) and share > 0.15 and share > best[0]:
            best = share, name
    return best[1]


def guessed(data):
    """The encoding of a text that is not UTF-8. By the bytes themselves: files do not say it."""
    data = data[:SAMPLE] if len(data) <= SAMPLE else data[:data.rfind(b"\n", 0, SAMPLE) + 1 or SAMPLE]
    data = re.sub(rb"<[^<>\n]*>|\{\\[^{}\n]*\}", b"", data)      # (the words of tags are nobody's)
    high = [b for b in data if b > 127]
    if not high:
        return "cp1252"
    found = _asian(data)
    if found:
        return found
    # other letters than Latin: whole words of high bytes, not single accents
    mixed = len(re.findall(rb"[A-Za-z][\x80-\xff]+|[\x80-\xff]+[A-Za-z]", data))
    whole = len(re.findall(rb"[\xa1-\xff]{3,}", data))
    shares = {name: sum(b in common for b in high) / len(high) for name, common in COMMON.items()}
    best = max(shares, key=shares.get)
    if shares[best] > 0.3 and mixed < 0.1 * len(high) and whole > 0.2 * len(re.findall(rb"[A-Za-z]{3,}", data)):
        return best
    # Latin letters: the west, unless there are letters where the west has signs
    inside = [b[0] for b in re.findall(rb"(?<=[a-z])[\x80-\xff]|[\x80-\xff](?=[a-z])", data)]
    letters = [b for b in inside if b >= 0xc0 or b in (0x8a, 0x8e, 0x9a, 0x9e)]

    def count(*which):
        return sum(b in which for b in inside)
    if count(0xb9, 0xb3, 0x9f, 0xbe, 0x9d) + (0 if count(0xf5, 0xe4) else count(0x9a, 0x9e)) > 0.05 * len(high):
        return "cp1250"                                         # Polish, Czech ... (Estonian has these two in the west's as well)
    if count(0xf5, 0xfb) and set(letters) <= set(b"\xe1\xe9\xed\xf3\xf6\xf5\xfa\xfc\xfb\xc1\xc9\xcd\xd3\xd6\xd5\xda\xdc\xdb"):
        return "cp1250"                                         # Hungarian
    if count(0xe3) and count(0xba, 0xfe) and not count(0xf0, 0xfd):
        return "cp1250"                                         # Romanian
    if count(0xfd, 0xfe, 0xf0) > 0.3 * len(letters) and count(0xe6, 0xe1, 0xed, 0xf3, 0xfa, 0xe9) <= 0.05 * len(letters):
        return "cp1254"
    return "cp1252"


def decoded(data):
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", "replace")
    part = data[:4096]
    even, odd = part[0::2].count(0), part[1::2].count(0)        # UTF-16 without its mark: figures and signs have a nil
    if even + odd > 0.05 * len(part) and max(even, odd) > 10 * min(even, odd):
        return data.decode("utf-16-le" if odd > even else "utf-16-be", "replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode(guessed(data), "replace")


# ----------------------------------------------------------------- lines --
def plain(text, bottom=True, height=288):
    """TEXT with orders in braces ({\\an8}, {\\pos(100,20)}, {\\p1}). BOTTOM: where it belongs without any; HEIGHT: of the
    canvas that places count in. -> (words, does it belong to the top?, has it a place of its own?)"""
    words, drawing, place = [], False, None
    for piece in re.split(r"(\{[^{}]*\})", text):
        if not (piece.startswith("{") and piece.endswith("}") and len(piece) > 1):
            if not drawing:
                words.append(piece)
            continue
        if "\\" not in piece:                                   # a remark, or words that are in braces: not to be known
            continue
        for number in re.findall(r"\\p(\d{1,3})(?!\d)", piece):
            drawing = int(number) > 0
        for old, number in re.findall(r"\\a(n?)(\d{1,2})", piece):
            number = int(number)
            bottom = number in (1, 2, 3)
        found = re.search(r"\\(?:pos|move)\(\s*[-\d.]+\s*,\s*(-?\d{1,6}(?:\.\d*)?)", piece)
        if found:
            place = float(found.group(1)) / max(1, height)
    if place is not None:
        bottom = bottom and place >= 0.75                       # (what is said is sometimes put a little higher)
    return "".join(words).strip(), not bottom, place is not None


def clean(text):
    """TEXT of an .srt or .vtt with nothing in it but words and <i>, <b>, <u>, each closed: fonts, classes, who speaks and
    times within a line are left out, "&eacute;" is the letter, and a "<" or "&" that is one stays."""
    out, open_ = [], []
    for piece in re.split(r"(</?[A-Za-z0-9:][^<>\n]*>)", text):
        found = re.fullmatch(r"<(/?)([A-Za-z0-9:]+)[^<>\n]*>", piece)
        if found is None:
            piece = html.unescape(piece).replace("\\h", " ").replace("\xa0", " ").replace("\u200e", "").replace("\u200f", "")
            out.append(html.escape(piece, quote=False))
            continue
        close, name = found.group(1), found.group(2).lower()
        if name not in ("i", "b", "u"):
            continue
        if not close:
            open_.append(name)
            out.append("<%s>" % name)
        elif name in open_:
            while True:                                         # (one that was closed in the wrong order)
                last = open_.pop()
                out.append("</%s>" % last)
                if last == name:
                    break
    return ("".join(out) + "".join("</%s>" % name for name in reversed(open_))).strip()


class Lines:
    """The decoder of streams that are words already."""

    def reset(self):
        pass

    def feed(self, data, pts, duration=None):
        text = data[:4 * LONGEST].decode("utf-8", "replace").strip("\x00").strip()
        if pts is None or not text:
            return []
        text, top, _placed = plain(text) if "{\\" in text else (text, False, False)
        text = text.replace("\\h", " ")                          # (a space of .ass, left there by ffmpeg)
        return [Step(pts, Words(text[:LONGEST], top), pts + (duration or NEVER_SAID))] if text else []

    def learn(self, _older):
        return []


class Web(Lines):
    """WebVTT. HEADED: a cue has its name and its place in two lines before its words (D_WEBVTT, as ffmpeg writes it);
    otherwise (S_TEXT/WEBVTT, as mkvmerge does) the words are all there is."""

    def __init__(self, headed=False):
        self.headed = headed

    @staticmethod
    def _words(text, place):
        line = re.search(r"(?:^|\s)line:(-?\d{1,4})(?:\.\d*)?(%?)", place)
        top = line is not None and (int(line.group(1)) < 50 if line.group(2) else int(line.group(1)) in range(8))
        text = clean(text[:LONGEST])
        return Words(text, top) if text else None

    def feed(self, data, pts, duration=None):
        text, place = data[:4 * LONGEST].decode("utf-8", "replace").replace("\r\n", "\n").strip("\0"), ""
        if self.headed:
            _name, place, text = (text.split("\n", 2) + ["", ""])[:3]
        words = self._words(text, place) if pts is not None else None
        return [Step(pts, words, pts + (duration or NEVER_SAID))] if words else []

    def file(self, text):
        steps = []
        for block in re.split(r"\n{2,}", text.replace("\r\n", "\n").replace("\r", "\n")):
            lines = block.strip("\n").split("\n")
            at = next((n for n, line in enumerate(lines[:2]) if "-->" in line), None)
            if at is None:                                          # the head, a remark, styles
                continue
            start, _arrow, rest = lines[at].partition("-->")
            end, place = (rest.split(None, 1) + ["", ""])[:2]
            start, end = _when(start), _when(end)
            words = self._words("\n".join(lines[at + 1:]), place)
            if words and start is not None and end is not None and end > start:
                steps.append(Step(start, words, end))
        return steps


TIMES = re.compile(r"[ \t]*((?:\d{1,3}:)?\d{1,2}:\d{1,2}(?:[.,:]\d{1,3})?)[ \t]*-+>[ \t]*((?:\d{1,3}:)?\d{1,2}:\d{1,2}(?:[.,:]\d{1,3})?)(?:[ \t].*)?", re.ASCII)


def subrip(text):
    """The steps of an .srt file: every line, also one inside another, which GStreamer's reader leaves out."""
    lines, steps = text.replace("\r\n", "\n").replace("\r", "\n").split("\n"), []
    places = [(n, m) for n, m in ((n, TIMES.fullmatch(line)) for n, line in enumerate(lines) if "->" in line) if m]
    for (at, times), (after, _m) in zip(places, places[1:] + [(len(lines), None)]):
        part = lines[at + 1:after]
        if after < len(lines) and part and part[-1].strip().isdigit():      # the next one's number
            part.pop()
        words = "\n".join(line.strip() for line in part if line.strip())[:LONGEST]
        words, top, _placed = plain(words) if "{\\" in words else (words, False, False)
        words, start, end = clean(words), _when(times.group(1)), _when(times.group(2))
        if words and start is not None and end is not None and end > start:
            steps.append(Step(start, Words(words, top), end))
    return steps


def _when(value):
    value = "0:" + value.strip() if value.count(":") == 1 else value        # (WebVTT leaves the hours out)
    m = re.fullmatch(r"\s*(\d{1,3}):(\d{1,2}):(\d{1,2})(?:[.:,](\d{1,3}))?\s*", value, re.ASCII)
    return None if m is None else round((int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3)) + float("0." + (m.group(4) or "0"))) * SECOND)


class Styled(Lines):
    """HEAD: the file's beginning, with the styles."""

    def __init__(self, head=""):
        self.height, self.low, self.steps = 288, {}, []         # low: {style: does it stand at the foot?}
        self._read(head)

    def file(self, text):
        self.steps = []
        self._read(text)
        steps, self.steps = self.steps, []
        return steps

    def feed(self, data, pts, duration=None):
        """In Matroska: number, layer, style, name, three margins, effect, text."""
        fields = data[:8 * LONGEST].decode("utf-8", "replace").strip("\x00").split(",", 8)
        if pts is None or len(fields) < 9:
            return []
        words = self._words(fields[2], fields[8])
        return [Step(pts, words, pts + (duration or NEVER_SAID))] if words else []

    def _words(self, style, text):
        text = text.replace("\\N", "\n").replace("\\n", "\n").replace("\\h", " ")
        text, top, placed = plain(text, self.low.get(style.strip().lstrip("*"), True), self.height)
        text = re.sub(r"\n\s*\n+", "\n", text)[:LONGEST]
        return Words(html.escape(text, quote=False), top, placed and len(text) <= LETTERS) if text else None

    def _read(self, text):
        part, order = "", ORDER
        for line in text.splitlines():
            kind, _colon, rest = line.partition(":")
            kind, rest = kind.strip().lower(), rest.strip()
            if kind.startswith("["):
                part, order = kind.strip("[]"), ORDER
            elif kind == "playresy" and re.fullmatch(r"\d{1,5}", rest, re.ASCII):
                self.height = int(rest) or 288
            elif kind == "format":
                order = [name.strip().lower() for name in rest.split(",")]
            elif kind == "style" and "styles" in part:
                fields = dict(zip(order, rest.split(",")))
                number = fields.get("alignment", "").strip()
                if "name" in fields and number.isdigit():       # (the older kind counts otherwise, but 1 to 3 is the foot)
                    self.low[fields["name"].strip().lstrip("*")] = int(number) in (1, 2, 3)
            elif kind == "dialogue" and part == "events":
                fields = dict(zip(order, rest.split(",", max(0, len(order) - 1))))
                start, end = _when(fields.get("start", "")), _when(fields.get("end", ""))
                words = self._words(fields.get("style", ""), fields.get("text", ""))
                if words and start is not None and end is not None and end > start:
                    self.steps.append(Step(start, words, end))
