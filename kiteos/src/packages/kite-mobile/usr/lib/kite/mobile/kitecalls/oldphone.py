"""Texts and the list of calls from an old Android phone: the XML files of the free app "SMS Backup & Restore".

The format is described by who makes the app (synctech.com.au, "Fields in XML backup files"):
    <smses> <sms address date type body .../> <mms address date msg_box ...><parts><part ct text data/></parts>...</mms> </smses>
    <calls> <call number duration date type presentation/> </calls>
Everything is in attributes, times are milliseconds. A picture is one attribute of many megabytes: it is cut out
before anything reads it. Emoji come as two halves (&#55357;&#56832;) from older versions, which is no XML: they are joined.

The file is a stranger's. No document type (so no entities of its own), nothing larger than the limits below, nothing
in it is sent, dialled or opened, and what was still to be sent on the old phone is never sent from here."""
import collections
import re
import time
from xml.parsers import expat

from . import numbers

CHUNK = 1 << 18
MOST_BYTES = 8 << 30            # a file with years of pictures; read, not kept
MOST_RECORDS = 300000
MOST_WORDS = 96 << 20           # letters kept of all texts together
LONGEST = 20000                 # of one text
DEEPEST = 12                    # elements in one another; the app writes five
AT_ONCE = 4 << 20               # bytes without a record: somebody's bomb, or no such file
OLDEST = 631152000000           # 1990

Text = collections.namedtuple("Text", "number out text time state")
Call = collections.namedtuple("Call", "number incoming start answered ended result")
SMS_TYPES = {"1": (0, "in"), "2": (1, "sent"), "4": (1, "failed"), "5": (1, "failed"), "6": (1, "failed")}
_PART = re.compile(rb"<part(?=[\s/>])")
_NEXT = re.compile(rb"[\"'>]")
_DATA = re.compile(rb"\sdata\s*=\s*\Z")
_HALVES = re.compile(rb"&#(5[5-7]\d\d\d);\s?&#(5[5-7]\d\d\d);")
_REFERENCE = re.compile(rb"&#(\d{1,9}|x[0-9a-fA-F]{1,8});")
_FIRST_HALF = rb"&#5(?:5\d\d\d|6[0-2]\d\d|63[01]\d);\s?"
_BEGUN = re.compile(rb"(?:<[a-z]{0,5}|%s|(?:%s)?&[#0-9a-zA-Z]{0,11})\Z" % (_FIRST_HALF, _FIRST_HALF))


class NotOne(ValueError):
    """The file is not what it should be. Its words are for the person."""


class Found:
    def __init__(self):
        self.texts, self.calls = [], []
        self.pictures = self.groups = self.drafts = self.unread = 0     # what is not brought over, and why


def _joined(match):
    high, low = int(match.group(1)), int(match.group(2))
    if 0xD800 <= high < 0xDC00 <= low < 0xE000:
        return b"&#%d;" % (0x10000 + ((high - 0xD800) << 10) + (low - 0xDC00))
    return match.group(0)


def _allowed(match):
    """A letter XML has no place for (a half emoji, a control character) becomes a question mark in a diamond."""
    word = match.group(1)
    code = int(word[1:], 16) if word[:1] == b"x" else int(word)
    fine = code in (9, 10, 13) or 0x20 <= code < 0xD800 or 0xE000 <= code < 0xFFFE or 0x10000 <= code < 0x110000
    return match.group(0) if fine else b"&#65533;"


class _Cleaner:
    """The file in pieces, without what is in the pictures and with the letters mended."""

    def __init__(self):
        self.rest, self.inside, self.quote, self.dropping = b"", False, b"", False

    def feed(self, piece, last=False):
        """Bytes that a reader of XML can have."""
        data, self.rest = self.rest + piece, b""
        out = []
        while data:
            if self.dropping:                           # in the picture itself
                end = data.find(self.quote)
                if end < 0:
                    break
                data, self.dropping = data[end:], False
            if self.inside:
                data = self._in_part(data, out, last)
                if self.inside:
                    break
                continue
            start = _PART.search(data)
            if start is None:
                keep = 0 if last else self._unsure(data)
                out.append(data[:len(data) - keep])
                self.rest = data[len(data) - keep:]
                break
            out.append(data[:start.end()])
            data, self.inside, self.quote = data[start.end():], True, b""
        return _REFERENCE.sub(_allowed, _HALVES.sub(_joined, b"".join(out)))

    @staticmethod
    def _unsure(data):
        """How many bytes at the end may be the beginning of "<part" or of a letter's number (two halves: 16)."""
        found = _BEGUN.search(data[-48:])
        return len(found.group()) if found else 0

    def _in_part(self, data, out, last):
        """The attributes of a <part>, up to its end; the picture's words are dropped."""
        at, before = 0, self.quote                      # in which quotes DATA begins
        while True:
            if self.quote:
                end = data.find(self.quote, at)
                if end < 0:
                    break
                at, self.quote = end + 1, b""
                continue
            found = _NEXT.search(data, at)
            if found is None:
                break
            if found.group() == b">":
                self.inside = False
                out.append(data[:found.end()])
                return data[found.end():]
            self.quote = found.group()
            if _DATA.search(data, max(0, found.start() - 40), found.start()):
                out.append(data[:found.end()])
                end = data.find(self.quote, found.end())
                if end < 0:
                    self.dropping = True
                    return b""
                data, at, before = data[end:], 0, self.quote
                continue
            at = found.end()
        self.quote = before                             # its end is in the next piece: read again from here then
        self.rest = b"" if last else data
        if len(self.rest) > AT_ONCE:
            raise NotOne("It has something in it that is larger than any text.")
        return b""


class _Reader:
    def __init__(self, region):
        self.found, self.region, self.words, self.count = Found(), region, 0, 0
        self.kind = self.mms = None
        self.quiet = self.deep = 0                      # bytes since something came; elements that are open
        self.latest = int(time.time() * 1000) + 86400000
        self.parser = expat.ParserCreate()
        self.parser.StartElementHandler, self.parser.EndElementHandler = self.start, self.end
        self.parser.StartDoctypeDeclHandler = self.doctype

    def doctype(self, *_):
        raise NotOne("The app writes no such file: it brings rules of its own.")

    def feed(self, data, last=False):
        self.quiet += len(data)
        if self.quiet > AT_ONCE:
            raise NotOne("It has something in it that is larger than any text.")
        self.parser.Parse(data, last)

    # -- what is in it
    def start(self, name, about):
        self.quiet = 0
        self.deep += 1
        if self.deep > DEEPEST:
            raise NotOne("The app writes no such file.")
        if self.kind is None:
            if name not in ("smses", "calls"):
                raise NotOne("It has neither texts nor calls in it.")
            self.kind = name
        elif self.kind == "smses" and name == "sms":
            self.sms(about)
        elif self.kind == "smses" and name == "mms":
            self.mms = {"about": about, "text": [], "pictures": 0, "from": ""}
        elif self.mms is not None and name == "part":
            kind = about.get("ct", "")
            if kind == "text/plain":
                words = self.said(about.get("text"))
                if words and sum(map(len, self.mms["text"])) < LONGEST:       # of all its parts together: they are kept until it ends
                    self.mms["text"].append(words)
            elif kind != "application/smil":
                self.mms["pictures"] += 1
        elif self.mms is not None and name == "addr" and about.get("type") == "137":
            self.mms["from"] = about.get("address", "")
        elif self.kind == "calls" and name == "call":
            self.call(about)

    def end(self, name):
        self.deep -= 1
        if name == "mms" and self.mms is not None:
            self.picture_text(self.mms)
            self.mms = None

    def one_more(self):
        self.count += 1
        if self.count > MOST_RECORDS:
            raise NotOne("It has more than %d entries." % MOST_RECORDS)

    @staticmethod
    def said(value):
        return "" if value in (None, "null") else value[:LONGEST].replace("\0", "")

    def when(self, about):
        value = about.get("date", "")
        when = int(value) if value.isdigit() and value.isascii() and len(value) < 16 else 0
        return when if OLDEST < when < self.latest else 0

    def who(self, address):
        """A number, or the name a company writes from; "" for what is neither."""
        address = " ".join(self.said(address).split())[:80]
        if numbers.is_number(address):
            return numbers.clean(address)[:40]
        return address if address.isprintable() and "@" not in address else ""

    def text(self, who, out, words, when, state):
        if not (who and words and when):
            self.found.unread += 1
            return
        self.words += len(words)
        if self.words > MOST_WORDS:
            raise NotOne("It has more words in it than this phone can take at once.")
        self.found.texts.append(Text(who, out, words, when, state))

    def sms(self, about):
        self.one_more()
        kind = about.get("type")
        if kind == "3":
            self.found.drafts += 1
        elif kind in SMS_TYPES:
            out, state = SMS_TYPES[kind]
            self.text(self.who(about.get("address")), out, self.said(about.get("body")), self.when(about), state)
        else:
            self.found.unread += 1

    def picture_text(self, mms):
        """A text with something in it, or a long one: the words of it come over, if it was between two people."""
        self.one_more()
        about, words = mms["about"], "\n".join(t for t in mms["text"] if t)
        box = about.get("msg_box")
        if about.get("m_type") == "134":                # that one was delivered
            return
        if box == "3":
            self.found.drafts += 1
            return
        address = self.said(about.get("address"))
        if "~" in address:
            self.found.groups += 1
            return
        self.found.pictures += mms["pictures"]
        if box not in SMS_TYPES:
            self.found.unread += 1
        elif words:
            out, state = SMS_TYPES[box]
            self.text(self.who(address or (mms["from"] if not out else "")), out, words, self.when(about), state)

    def call(self, about):
        self.one_more()
        kind, when = about.get("type"), self.when(about)
        lasted = about.get("duration", "")
        lasted = min(int(lasted), 7 * 86400) if lasted.isdigit() and lasted.isascii() and len(lasted) < 9 else 0
        number = self.said(about.get("number"))
        hidden = about.get("presentation", "1") in ("2", "3", "4") or number in ("-1", "-2", "-3")
        number = "" if hidden else numbers.dialable(number)
        incoming = int(kind != "2")
        result = {"1": "answered" if lasted else "missed", "2": "out" if lasted else "noanswer", "3": "missed", "4": "missed", "5": "declined",
                  "6": "blocked", "7": "answered"}.get(kind)
        if result is None or not when or not (number or hidden and incoming):
            self.found.unread += 1
            return
        answered = when if result in ("answered", "out") else None
        self.found.calls.append(Call(number, incoming, when, answered, when + lasted * 1000, result))


def read(path, region=numbers.DEFAULT, stopped=lambda: False):
    """What is in the file. NotOne when it is not such a file, or breaks the limits; a file that is cut off at its end
    gives what came before that, with `cut` set. STOPPED(): nobody waits for it any more."""
    reader, cleaner = _Reader(region), _Cleaner()
    size, cut = 0, False
    with open(path, "rb") as f:
        while True:
            piece = f.read(CHUNK)
            size += len(piece)
            if size > MOST_BYTES:
                raise NotOne("It is larger than 8 GB.")
            if stopped():
                raise NotOne("Stopped.")
            try:
                reader.feed(cleaner.feed(piece, not piece), not piece)
            except expat.ExpatError:
                if not reader.count:
                    raise NotOne("It cannot be read as a file of that app.") from None
                cut = True
                break
            if not piece:
                break
    reader.found.cut = cut
    return reader.found
