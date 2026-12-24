"""What a laptop's page says, as it reads on a phone. No GTK."""
import re

# Not in "to a paired phone, tablet or computer": there a computer is meant.
_COMPUTER = re.compile(r"(?<!or )(?<!other )(?<!another )(?<!a )(?<!from your )\b([Cc]omputer|[Ll]aptop)(s?)\b(?! or)")
_WORDS = (
    (re.compile(r"\bthe end of the taskbar\b"), "the top of the screen"),
    (re.compile(r"\b[Tt]he taskbar, Start\b"), "Home, Start"),
    (re.compile(r"\btaskbar\b"), "status bar"),
    (re.compile(r"\bTaskbar\b"), "Status bar"),
    (re.compile(r"\bClick\b"), "Tap"), (re.compile(r"\bclick\b"), "tap"),
    (re.compile(r"\bclicks\b"), "taps"),
    (re.compile(r"\bon your desktop\b"), "in your folder Desktop"),
    (re.compile(r"\bsign in to KiteOS\b"), "unlock the phone"),
    (re.compile(r"\bstarts with the desktop except the desktop itself\b"), "starts with the phone except KiteOS itself"),
    (re.compile(r" \((?:Super|Ctrl|Alt|Shift)\+[^)]*\)"), ""),          # keys nobody has here
)


def phone_words(text):
    """TEXT of a laptop's page as it reads on a phone."""
    if not text or not isinstance(text, str):
        return text
    text = _COMPUTER.sub(lambda m: ("Phone" if m.group(1)[0].isupper() else "phone") + m.group(2), text)
    for pattern, words in _WORDS:
        text = pattern.sub(words, text)
    return text
