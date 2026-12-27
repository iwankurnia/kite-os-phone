"""What a QR code says: an address, a Wi-Fi network, somebody's contact, a number, a text to send, a payment, or just words.
No GTK, nothing is opened here. What is not surely one of the others is words."""
import re
import urllib.parse

from kitecalls import numbers, texts


class Code:
    """KIND: link, wifi, person, call, text, mail, pay, key or words. TITLE and SECOND: for the chip over the picture and
    the head of the sheet. ROWS: [(what, value)]. More by kind: see parse()."""

    def __init__(self, kind, raw, title, second="", rows=(), **more):
        self.kind, self.raw, self.title, self.second, self.rows = kind, raw, seen(title), seen(second), [(a, seen(b)) for a, b in rows if b]
        for name, value in more.items():
            setattr(self, name, value)


def seen(text, limit=600):
    """TEXT for the screen: what cannot be seen, or turns the direction of other words, is no part of it."""
    text = "".join(c if c.isprintable() else "\n" if c == "\n" else " " if c in "\t\r" else "" for c in text)
    return text.strip()[:limit]


def _fields(text):
    """WIFI: and MECARD: "S:name;P:pass\\;word;;" -> {"S": ["name"], "P": ["pass;word"]}"""
    out = {}
    for m in re.finditer(r"([A-Za-z0-9-]{1,16}):((?:\\.|[^\\;])*);?", text, re.S):
        out.setdefault(m.group(1).upper(), []).append(re.sub(r"\\(.)", r"\1", m.group(2), flags=re.S))
    return out


def _first(fields, key):
    return fields.get(key, [""])[0]


def parse(raw):
    text = raw.strip()
    head = text[:24].lower()
    if head.startswith(("http://", "https://")) and not re.search(r"\s", text):
        return _link(raw, text)
    for start, make in (("wifi:", _wifi), ("begin:vcard", _vcard), ("mecard:", _mecard), ("tel:", _call), ("smsto:", _text), ("sms:", _text),
                        ("mailto:", _mail), ("otpauth:", _key), ("otpauth-migration:", _key), ("000201", _pay)):
        if head.startswith(start):
            found = make(raw, text)
            if found is not None:
                return found
    links = texts.links(text)
    if len(links) == 1 and links[0][0] == 0 and links[0][1] == len(text):       # "example.org/menu", without http
        return _link(raw, links[0][2])
    return Code("words", raw, texts.one_line(seen(text), 60) or "Nothing that can be read")


def _link(raw, address):
    host = texts.host(address)
    if not re.fullmatch(r"[a-z0-9._-]+(:\d{1,5})?|\[[0-9a-f:.]+\](:\d{1,5})?", host):
        return Code("words", raw, texts.one_line(seen(raw), 60))
    plain = address.lower().startswith("http:")
    return Code("link", raw, host, "An address on the internet", [("Address", address)], address=address, plain=plain)


def _wifi(raw, text):
    """WIFI:T:WPA;S:name;P:password;H:true;;  T: WPA, WEP, SAE, nopass; H: the network hides its name."""
    f = _fields(text[5:])
    name, kind, password = _first(f, "S"), _first(f, "T").upper(), _first(f, "P")
    if not 1 <= len(name.encode()) <= 32:
        return None
    security = "open" if kind in ("", "NOPASS") and not password else "sae" if kind == "SAE" else "old" if kind == "WEP" else \
        "company" if "EAP" in kind or "E" in f else "psk"
    if security in ("psk", "sae") and not (8 <= len(password) <= 63 or re.fullmatch("[0-9a-fA-F]{64}", password) or security == "sae" and password):
        return None
    words = {"open": "Open: everybody near can listen", "psk": "With a password", "sae": "With a password", "old": "WEP, which protects nothing",
             "company": "With a user name"}[security]
    return Code("wifi", raw, name, "A Wi-Fi network", [("Security", words)], ssid=name, password=password, security=security,
                hidden=_first(f, "H").lower() == "true")


def _vcard(raw, text):
    from kitecalls import vcard
    people = vcard.read(text.encode())
    if not people:
        return None
    return _person(raw, people[0], text)


def _mecard(raw, text):
    from kitecalls import vcard
    f = _fields(text[7:])
    family, _comma, given = _first(f, "N").partition(",")
    person = vcard.Person(" ".join((given + " " + family).split()), [["Mobile", n] for n in f.get("TEL", ())][:5],
                          [["Home", m] for m in f.get("EMAIL", ())][:5], note=_first(f, "NOTE"))
    if not (person.name or person.phones or person.emails):
        return None
    return _person(raw, person, vcard.write(person))


def _person(raw, person, card):
    rows = [("Phone", numbers.pretty(n)) for _l, n in person.phones[:4]] + [("Email", m) for _l, m in person.emails[:4]] + \
        [("Company", person.org), ("Address", person.address), ("Note", person.note)]
    return Code("person", raw, person.shown(), "A contact", rows, card=card)


def _call(raw, text):
    number = numbers.dialable(urllib.parse.unquote(text[4:].split(";")[0]))
    if not number or "*" in number or "#" in number:            # a code for the network does things on its own
        return None
    return Code("call", raw, numbers.pretty(number), "A telephone number", number=number)


def _text(raw, text):
    """SMSTO:0812...:words, sms:0812...?body=words"""
    target, mark, rest = re.fullmatch(r"([^?&:]*)([?&:]?)(.*)", text.split(":", 1)[1], re.S).groups()
    number = numbers.dialable(urllib.parse.unquote(target).split(",")[0])
    words = urllib.parse.unquote(rest) if mark == ":" else urllib.parse.parse_qs(rest).get("body", [""])[0]
    if not number or "*" in number or "#" in number:
        return None
    return Code("text", raw, "Text to " + numbers.pretty(number), "A text somebody has written for you to send", [("Words", words)], number=number,
                words=words[:1000])


def _mail(raw, text):
    address, _q, rest = text[7:].partition("?")
    address = urllib.parse.unquote(address).strip()
    if not re.fullmatch(r"[^\s@<>,;]{1,64}@[^\s@<>,;]{1,190}", address):
        return None
    return Code("mail", raw, address, "An email address", [("Subject", urllib.parse.parse_qs(rest).get("subject", [""])[0])], address=address)


def _key(raw, _text):
    return Code("key", raw, "A key for sign-in codes", "For an app such as Authenticator. Whoever has it can make your codes: show it to nobody")


CURRENCIES = {"360": "Rp", "702": "S$", "458": "RM", "764": "THB", "840": "US$", "978": "€", "356": "₹", "608": "PHP", "704": "VND"}


def tags(text):
    """What a payment code (EMVCo; QRIS here) is made of: two figures for what it is, two for how long, the value."""
    out, at = {}, 0
    while at < len(text):
        size = text[at + 2:at + 4]
        if not (text[at:at + 2].isdecimal() and size.isdecimal() and text.isascii()) or at + 4 + int(size) > len(text):
            return None
        out[text[at:at + 2]] = text[at + 4:at + 4 + int(size)]
        at += 4 + int(size)
    return out


def _grouped(amount):
    whole, dot, rest = amount.partition(".")
    return "{:,}".format(int(whole or 0)) + (dot + rest if rest.strip("0") else "")


def _pay(raw, text):
    """Words only: this phone pays nobody, and what stands in a code proves nothing."""
    found = tags(text)
    if not found or "59" not in found or "53" not in found:
        return None
    amount = found.get("54", "")
    amount = "%s %s" % (CURRENCIES.get(found["53"], found["53"]), _grouped(amount)) if re.fullmatch(r"[0-9.]{1,13}", amount) else ""
    return Code("pay", raw, found["59"], "A payment code", [("City", found.get("60", "")), ("Amount", amount or "You choose it")])


# ------------------------------------------------------------- to make one --
def _safe(value):
    return re.sub(r'([\\;,:"])', r"\\\1", value)


def wifi_words(name, password, security="psk", hidden=False):
    kind = {"psk": "WPA", "sae": "SAE", "open": "nopass"}[security]
    return "WIFI:T:%s;S:%s;%s%s;" % (kind, _safe(name), "P:%s;" % _safe(password) if password else "", "H:true;" if hidden else "")


def person_words(person):
    """Name, numbers and mail: no note, no birthday, no picture. Who shows a code on a screen shows it to the room."""
    from kitecalls import vcard
    card = vcard.write(vcard.Person(person.shown(), person.phones, person.emails, parts=person.parts, org=person.org), photo=False)
    return "".join(line for line in card.splitlines(True) if not line.startswith("UID:"))
