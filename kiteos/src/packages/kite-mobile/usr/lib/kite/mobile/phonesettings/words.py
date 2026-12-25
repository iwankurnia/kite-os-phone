"""What a laptop's page says, as it reads on a phone. No GTK.

The texts that come here have names in them: of networks, devices, songs, folders. So only
what KiteOS itself says is changed ("this computer", "the taskbar"), never a word alone:
"Alex's laptop" on the list of Bluetooth devices stays a laptop."""
import re

_COMPUTER = re.compile(r"\b([Tt]his|[Tt]he|(?<!from )[Yy]our|[Ww]hole) (?:computer|laptop)\b(?! or)")
_WORDS = (
    (re.compile(r"This Wi-Fi card cannot share the Wi-Fi network it is connected to\. Connect a cable, or a phone by USB, to "
                r"share that instead\."),
     "The phone cannot share the Wi-Fi network it is on. Turn mobile data on, and it shares that instead."),
    (re.compile(r"\bthis Wi-Fi card cannot do both\b"), "the phone cannot do both"),
    (re.compile(r"\bmobile broadband\b"), "mobile data"),
    (re.compile(r"\bCaches, the Trash and container images are left out; containers' volumes are in, except files that only the "
                r"container may read\."), "Caches and the Trash are left out."),
    (re.compile(r"\bWindows, apps, the taskbar and menus\b"), "Apps, the status bar and menus"),
    (re.compile(r"\bThe taskbar, Start, quick settings and title bars are dark\b"), "Home, Start and the shades are dark"),
    (re.compile(r"\bDark taskbar, light apps\b"), "Dark shades, light apps"),
    (re.compile(r"\bWindows and menus appear\b"), "Pages and menus appear"),
    (re.compile(r"\bMenus, buttons and window titles\b"), "Menus, buttons and titles"),
    (re.compile(r"\bkernel, computer model\b"), "kernel, phone model"),
    (re.compile(r"\(computer default\)"), "(phone default)"),
    (re.compile(r"\bthe end of the taskbar\b"), "the top of the screen"),
    (re.compile(r"\b[Tt]he taskbar, Start\b"), "Home, Start"),
    (re.compile(r"\b([Tt]he|on-screen) taskbar\b"), r"\1 status bar"),
    (re.compile(r"\bClick(?=,? (?:the|then|a|an|it|on|here)\b)"), "Tap"),
    (re.compile(r"\bclick(?=,? (?:the|then|a|an|it|on|here)\b)"), "tap"),
    (re.compile(r"\bon your desktop\b"), "in your folder Desktop"),
    (re.compile(r"NetworkManager has to be running to change network settings\."), "Restarting the phone starts it again."),
    (re.compile(r"\b1:00 pm\b"), "1:00\u00a0pm"),
    (re.compile(r"\bsign in to KiteOS\b"), "unlock the phone"),
    (re.compile(r"\bstarts with the desktop except the desktop itself\b"), "starts with the phone except KiteOS itself"),
    (re.compile(r" \((?:Super|Ctrl|Alt|Shift)\+[^)]*\)"), ""),          # keys nobody has here
)


def phone_words(text):
    """TEXT of a laptop's page as it reads on a phone."""
    if not text or not isinstance(text, str):
        return text
    text = _COMPUTER.sub(r"\1 phone", text)
    for pattern, words in _WORDS:
        text = pattern.sub(words, text)
    return text
