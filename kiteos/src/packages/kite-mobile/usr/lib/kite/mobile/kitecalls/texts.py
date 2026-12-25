"""What is in a text: how many parts it takes to send, a code to copy, links, and
whether the sender is somebody one knows."""
import re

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


def links(text):
    """[(start, end, address)] of the addresses in TEXT."""
    out = []
    for m in _LINK.finditer(text or ""):
        if m.start() and text[m.start() - 1] == "@":
            continue
        word = m.group(1).rstrip(_LEAVE)
        out.append((m.start(1), m.start(1) + len(word), word if "://" in word else "http://" + word))
    return out


def host(address):
    """The part of an address that says whose it is."""
    return re.sub(r"^[a-z]+://", "", address, flags=re.I).split("/")[0].split("?")[0].split("@")[-1].lower()


def one_line(text, limit=120):
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"
