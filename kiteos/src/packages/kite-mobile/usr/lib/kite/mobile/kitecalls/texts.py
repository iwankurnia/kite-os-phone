"""What is in a text: how many parts it takes to send, a code to copy, links, and
whether the sender is somebody one knows."""
import re
import unicodedata
import urllib.parse

_GSM = ("@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?"
        "¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà")
_TWO = "^{}\\[~]|€\f"
# Characters phones put in by themselves, that would turn a text of 160 into one of 70
_PLAIN = {"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-", "…": "...", "\u00a0": " ", "\u200b": ""}

_CODE_WORDS = re.compile(r"\b(code|codes|otp|pin|passcode|password|verif\w*|kode|sandi|token|tac|login|masuk|rahasia|"
                         r"one.?time|2fa|authenti\w*|c[oó]digo|kod)\b", re.I)
_CODE = re.compile(r"(?<![\w.,/+:-])(?:[A-Z]{1,3}-)?(\d{4,8}|\d{3}[ -]\d{3}|\d{4}[ -]\d{4})(?![\w/%:]|[.,-]\d)")
_MONEY = re.compile(r"(rp|idr|usd|rm|sgd|\$|€|£)\.?\s*$", re.I)
_LINK = re.compile(r"(?i)\b((?:https?://|www\.)[^\s<>\"']+|(?:[a-z0-9-]+\.)+(?:com|id|net|org|co|io|me|ly|app|info|biz|link|site|"
                   r"xyz|gl|cc|to|dev|shop|online|top)(?:/[^\s<>\"']*)?)")
_LEAVE = ".,;:!?)]}…'\""


def plain_marks(text):
    """TEXT with a computer's quotes and dashes as the ones every phone has, if
    that is all that keeps it out of the short alphabet."""
    simple = "".join(_PLAIN.get(c, c) for c in text)
    return simple if all(c in _GSM or c in _TWO for c in simple) else text


def parts(text):
    """(parts, characters left in the last one)."""
    if all(c in _GSM or c in _TWO for c in text):
        size, one, more = sum(2 if c in _TWO else 1 for c in text), 160, 153
    else:
        size, one, more = len(text.encode("utf-16-be")) // 2, 70, 67
    if size <= one:
        return 1, one - size
    count = -(-size // more)
    return count, count * more - size


def code(text):
    """The code a text brings ("482913"), or None. Only when the text speaks of
    one, and never an amount or a phone number."""
    if not text or not _CODE_WORDS.search(text):
        return None
    found = []
    for m in _CODE.finditer(text):
        if _MONEY.search(text[max(0, m.start() - 6):m.start()]):
            continue
        digits = re.sub(r"\D", "", m.group(1))
        if len(digits) == 4 and digits[:2] in ("19", "20") and re.search(r"\b(20\d\d)\b", text) and len(_CODE.findall(text)) > 1:
            continue                                    # a year beside the code
        near = min((abs(w.start() - m.start()) for w in _CODE_WORDS.finditer(text)), default=999)
        found.append((near, m.start(), digits))
    return min(found)[2] if found else None


def readable(text, data=b""):
    """(the words to show, is it better left quiet?). What comes without words is a message
    for a program: MMS and WAP announce themselves so, and some are sent to find out
    whether a phone is on. Nothing in it is opened."""
    if (text or "").strip():
        return text, False
    if b"application/vnd.wap.mms" in data:
        return "A picture message (MMS) waits at the operator. KiteOS cannot fetch it: ask for it in another way.", False
    if data:
        return "A message for a program, without words. KiteOS did not open it.", True
    return "An empty message.", True


def links(text):
    """[(start, end, address)] of the addresses in TEXT."""
    out = []
    for m in _LINK.finditer(text or ""):
        if m.start() and text[m.start() - 1] == "@":
            continue
        # what cannot be seen, or turns the direction of the words, does not belong to an address
        word = re.split(r"[^\S ]|[\u0000-\u0020\u007f-\u00a0]", "".join(
            " " if unicodedata.category(c) in ("Cf", "Cc", "Co", "Cn", "Zs") else c for c in m.group(1)), maxsplit=1)[0].rstrip(_LEAVE)
        if not host(word):
            continue
        out.append((m.start(1), m.start(1) + len(word), word if "://" in word else "http://" + word))
    return out


def host(address):
    """The part of an address that says whose it is, as a browser reads it: "\\" is a "/" to
    it, "#" and "?" end the name, what stands before an "@" is nobody's name. Letters
    of other scripts that look like ours show as what they are ("xn--...")."""
    rest = re.sub(r"^[a-z][a-z0-9+.-]*:", "", address.strip(), flags=re.I).replace("\\", "/").lstrip("/")
    place = urllib.parse.unquote(re.split(r"[/?#]", rest, maxsplit=1)[0]).rsplit("@", 1)[-1]
    place = re.split(r"[/?#\\]", place, maxsplit=1)[0]
    name, colon, port = place.partition(":")
    name = unicodedata.normalize("NFKC", name).lower()
    if not name.isascii():
        name = ".".join(part if part.isascii() else "xn--" + part.encode("punycode").decode("ascii") for part in re.split("[.\u3002]", name))
    return name + colon + port


def one_line(text, limit=120):
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"
