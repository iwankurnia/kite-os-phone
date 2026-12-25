"""vCards (RFC 6350 and its elders): read what phones write (2.1 with its
quoted-printable, 3.0, 4.0), write 3.0, which every phone and mail program takes.
What is not understood is kept as it came and written back."""
import base64
import binascii
import quopri
import re
import uuid

KINDS = {"cell": "Mobile", "mobile": "Mobile", "home": "Home", "work": "Work", "main": "Main", "fax": "Fax", "pager": "Pager",
         "other": "Other"}
LABELS = ("Mobile", "Home", "Work", "Main", "Other")
LIMIT = 32 * 1024 * 1024
LINES = 200                                     # of one card that are kept without being understood
_CONTROL = re.compile(r"[\x00-\x09\x0b-\x1f\x7f]")
_CHARSETS = {"utf-8", "utf8", "us-ascii", "ascii", "utf-16", "utf-16le", "utf-16be", "shift_jis", "euc-jp", "euc-kr", "gb2312", "gbk",
             "gb18030", "big5", "koi8-r", "tis-620"}


class Person:
    """One contact. Phones and emails are [label, value] pairs."""

    def __init__(self, name="", phones=(), emails=(), uid=None, **more):
        self.uid = uid or str(uuid.uuid4())
        self.name = name
        self.parts = None                       # N: family, given, more names, before, after
        self.phones = [list(p) for p in phones]
        self.emails = [list(e) for e in emails]
        self.org = self.title = self.note = self.birthday = self.address = ""
        self.groups = []
        self.favourite = False
        self.photo = b""
        self.extra = []                         # lines we do not know
        for key, value in more.items():
            setattr(self, key, value)

    def shown(self):
        """What to call it, always something."""
        return self.name or self.org or (self.phones[0][1] if self.phones else "") or \
            (self.emails[0][1] if self.emails else "") or "No name"


def _unfold(text):
    """Whole lines. The pieces of one are joined once: a photo has thousands of them."""
    pieces = []
    for line in re.split(r"\r\n|\n|\r", text):
        last = pieces[-1] if pieces else None
        if line[:1] in (" ", "\t") and last:
            last.append(line[1:])
        elif last and last[-1].endswith("=") and re.search(r"QUOTED-PRINTABLE", last[0].split(":", 1)[0], re.I):
            last[-1] = last[-1][:-1]                    # 2.1's soft line break
            last.append(line)
        else:
            pieces.append([line])
    return ["".join(p) for p in pieces]


def _split(text, by):
    """TEXT at each BY that is not escaped; the parts unescaped."""
    out, part, i = [], "", 0
    while i < len(text):
        c = text[i]
        if c == "\\" and i + 1 < len(text):
            part += "\n" if text[i + 1] in "nN" else text[i + 1]
            i += 2
            continue
        if c == by:
            out.append(part)
            part = ""
        else:
            part += c
        i += 1
    return out + [part]


def _plain(text):
    return _split(text, "\0")[0].strip()


def _escape(text):
    text = _CONTROL.sub("", text.replace("\r\n", "\n").replace("\r", "\n"))         # or it would be a line of its own
    return text.replace("\\", "\\\\").replace("\n", "\\n").replace(",", "\\,").replace(";", "\\;")


def _line(line):
    """(name, {parameter: [values]}, value) or None."""
    head, colon, value = "", "", ""
    quoted = False
    for i, c in enumerate(line):
        if c == '"':
            quoted = not quoted
        elif c == ":" and not quoted:
            head, colon, value = line[:i], c, line[i + 1:]
            break
    if not colon:
        return None
    words = head.split(";")
    name = words[0].rsplit(".", 1)[-1].upper()          # "item1.TEL": the group is Apple's
    params = {}
    for word in words[1:]:
        key, equals, values = word.partition("=")
        if not equals:                                  # 2.1: TEL;CELL;PREF
            key, values = ("ENCODING", key) if key.upper() in ("QUOTED-PRINTABLE", "BASE64", "B") else ("TYPE", key)
        params.setdefault(key.upper(), []).extend(v.strip('" ').lower() for v in values.split(","))
    if "quoted-printable" in params.get("ENCODING", ()):
        raw = quopri.decodestring(value.encode("latin-1", "replace"))
        try:
            coding = params.get("CHARSET", ["utf-8"])[0]
            value = raw.decode(coding if coding in _CHARSETS or re.fullmatch(r"(iso-8859|windows|cp)-?\d{1,4}", coding) else "utf-8")
        except (LookupError, ValueError):
            value = raw.decode("utf-8", "replace")
        value = _CONTROL.sub("", value.replace("\r\n", "\n").replace("\r", "\n")).replace("\n", "\\n")
    return name, params, value


def _label(params):
    types = [t for t in params.get("TYPE", []) if t not in ("voice", "pref", "internet", "msg")]
    if "fax" in types:
        return "Fax"
    return next((KINDS[t] for t in types if t in KINDS), "Mobile" if not types else "Other")


def _photo(params, value):
    if value.lower().startswith("data:"):
        value = value.split(",", 1)[-1]
    elif not {"b", "base64"} & set(params.get("ENCODING", ())):
        return b""                                      # an address on the network: never fetched
    try:
        data = base64.b64decode(re.sub(r"\s", "", value), validate=False)
    except (binascii.Error, ValueError):
        return b""
    return data if data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n" else b""


def read(text):
    """The people in TEXT; a damaged card loses only what is damaged."""
    if isinstance(text, bytes):
        text = text[:LIMIT]
        for coding in ("utf-8-sig", "utf-16" if text[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig", "latin-1"):
            try:
                text = text.decode(coding)
                break
            except UnicodeDecodeError:
                continue
    people, person = [], None
    for line in _unfold(text):
        upper = line.strip().upper()
        if upper == "BEGIN:VCARD":
            person = Person()
            person.uid = ""
            continue
        if person is None:
            continue
        if upper == "END:VCARD":
            _finish(person)
            if person.name or person.phones or person.emails or person.org:
                people.append(person)
            person = None
            continue
        found = _line(line)
        if found is None:
            continue
        name, params, value = found
        if name == "FN":
            person.name = person.name or _plain(value)
        elif name == "N":
            person.parts = [p.strip() for p in (_split(value, ";") + [""] * 5)[:5]]
        elif name == "TEL":
            number = _plain(re.sub(r"^tel:", "", value, flags=re.I))
            if number and [n for _l, n in person.phones if n == number] == []:
                person.phones.append([_label(params), number])
        elif name == "EMAIL":
            if _plain(value):
                label = _label(params)
                person.emails.append(["Home" if label == "Mobile" else label, _plain(value)])
        elif name == "ORG":
            person.org = ", ".join(p.strip() for p in _split(value, ";") if p.strip())
        elif name == "TITLE":
            person.title = _plain(value)
        elif name == "NOTE":
            person.note = _plain(value)
        elif name == "BDAY":
            person.birthday = _day(value)
        elif name == "ADR":
            person.address = person.address or ", ".join(p.strip() for p in _split(value, ";") if p.strip())
        elif name == "CATEGORIES":
            person.groups += [g.strip() for g in _split(value, ",") if g.strip() and g.strip() not in person.groups]
        elif name == "X-KITE-FAVOURITE":
            person.favourite = value.strip() == "1"
        elif name == "UID":
            person.uid = _plain(value)
        elif name == "PHOTO":
            person.photo = person.photo or _photo(params, value)
        elif name not in ("VERSION", "PRODID", "REV", "BEGIN", "END") and len(person.extra) < LINES:
            person.extra.append(line)
    return people


def _finish(person):
    if not person.name and person.parts:
        family, given, middle, before, after = person.parts
        person.name = " ".join(p for p in (before, given, middle, family, after) if p)
    if not person.uid or len(person.uid) > 200:
        person.uid = str(uuid.uuid4())
    if "starred" in [g.lower() for g in person.groups]:             # Android's export
        person.favourite = True
        person.groups = [g for g in person.groups if g.lower() != "starred"]
    person.groups = [g for g in person.groups if g.lower() != "mycontacts"]


def _day(value):
    """"1990-05-17" or "--05-17" (no year), "" when it is neither."""
    m = re.fullmatch(r"\s*(\d{4}|--)-?(\d\d)-?(\d\d).*", value)
    if not m:
        return ""
    return "--%s-%s" % m.group(2, 3) if m.group(1) == "--" else "-".join(m.group(1, 2, 3))


def write(person, photo=True):
    """PERSON as a vCard 3.0, lines folded at 75 bytes."""
    lines = ["BEGIN:VCARD", "VERSION:3.0", "UID:" + _escape(person.uid)]
    parts = person.parts or _name_parts(person.name)
    lines.append("N:" + ";".join(_escape(p) for p in parts))
    lines.append("FN:" + _escape(person.shown()))
    kinds = {"Mobile": "CELL", "Home": "HOME", "Work": "WORK", "Main": "MAIN", "Fax": "FAX", "Pager": "PAGER", "Other": "OTHER"}
    lines += ["TEL;TYPE=%s:%s" % (kinds.get(label, "OTHER"), _escape(number)) for label, number in person.phones]
    lines += ["EMAIL;TYPE=%s:%s" % (kinds.get(label, "OTHER"), _escape(mail)) for label, mail in person.emails]
    for key, value in (("ORG", person.org), ("TITLE", person.title), ("NOTE", person.note)):
        if value:
            lines.append("%s:%s" % (key, _escape(value)))
    if person.address:
        lines.append("ADR;TYPE=HOME:;;%s;;;;" % _escape(person.address))
    if person.birthday:
        lines.append("BDAY:" + person.birthday)
    if person.groups:
        lines.append("CATEGORIES:" + ",".join(_escape(g) for g in person.groups))
    if person.favourite:
        lines.append("X-KITE-FAVOURITE:1")
    if photo and person.photo:
        kind = "PNG" if person.photo[:4] == b"\x89PNG" else "JPEG"
        lines.append("PHOTO;ENCODING=b;TYPE=%s:%s" % (kind, base64.b64encode(person.photo).decode("ascii")))
    lines += person.extra + ["END:VCARD"]
    return "".join(_fold(line) + "\r\n" for line in lines)


def _name_parts(name):
    words = name.split()
    return [words[-1], " ".join(words[:-1]), "", "", ""] if len(words) > 1 else ["", name, "", "", ""]


def _fold(line):
    out, room, part = [], 75, ""
    for c in line:
        size = len(c.encode("utf-8"))
        if size > room:
            out.append(part)
            part, room = " ", 74
        part += c
        room -= size
    return "\r\n".join(out + [part])
