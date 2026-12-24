"""What the setup accepts: names, passwords, Wi-Fi details. No GTK here.

The app uses these to say what is wrong before it asks for anything; the
root helper (kite-setup-apply) checks everything again with the same rules,
because it never trusts what it is handed.

    suggest_user("Siti Nur Aisyah")          -> "siti"
    suggest_host("siti", "laptop")           -> "siti-laptop"
    user_problem("siti", taken)              -> "" or what is wrong
"""
import re
import unicodedata

USER_RULE = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
HOST_RULE = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")
# Names a person's account may not take: the system's own accounts and
# words that would confuse (as Settings' accounts.py, plus the setup's own).
RESERVED = {"root", "daemon", "bin", "sys", "sync", "games", "man", "lp", "mail", "news", "uucp", "proxy",
            "www-data", "backup", "list", "irc", "nobody", "admin", "sudo", "kite", "guest", "user",
            "_kitesetup", "_greetd", "systemd-network", "messagebus", "polkitd", "sshd"}
SETUP_USER = "_kitesetup"
MAX_FULL_NAME = 100
MAX_PASSWORD = 512
CHASSIS_WORDS = {"handset": "phone", "laptop": "laptop", "tablet": "tablet", "desktop": "pc"}


def ascii_fold(text):
    """"Aisyah Müller" -> "Aisyah Muller"."""
    return unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii")


def suggest_user(full_name, taken=()):
    """A user name from a full name: the first word, lower case, plain
    letters; a number after it when that is taken or reserved."""
    words = re.findall(r"[a-z0-9]+", ascii_fold(full_name).lower())
    base = next((w for w in words if w[0].isalpha()), "")[:28]
    if not base:
        return ""
    name, n = base, 2
    while name in taken or name in RESERVED:
        name = "%s%d" % (base, n)
        n += 1
    return name


def suggest_host(user_name, chassis="laptop"):
    """"sam" -> "sam-laptop" (or -pc, -tablet by the computer's kind)."""
    base = re.sub(r"[^a-z0-9-]+", "-", ascii_fold(user_name).lower()).strip("-")[:40]
    word = CHASSIS_WORDS.get(chassis, "pc")
    return "%s-%s" % (base, word) if base else "kiteos-%s" % word


def full_name_problem(text):
    text = text or ""
    if not text.strip():
        return "Type your name."
    if len(text) > MAX_FULL_NAME:
        return "That name is too long."
    if any(c in text for c in ":,=") or any(unicodedata.category(c) == "Cc" for c in text):
        return "Your name can't have : , or = in it."
    return ""


def user_problem(name, taken=()):
    """"" when NAME can be a new account's user name; TAKEN: names in use."""
    if not name:
        return "Type a user name."
    if not USER_RULE.match(name):
        return ("A user name starts with a small letter and has only small letters, numbers, - and _ "
                "(at most 32).")
    if name in RESERVED:
        return "%s is kept for the system. Choose another user name." % name
    if name in taken:
        return "%s is used already. Choose another user name." % name
    return ""


def password_problem(password, again):
    if not password:
        return "Type a password."
    if len(password) > MAX_PASSWORD:
        return "That password is too long."
    if "\n" in password or "\r" in password or "\0" in password:
        return "A password can't have line breaks in it."
    if password != again:
        return "The two passwords are not the same."
    return ""


def host_problem(name):
    if not name:
        return "Type a name for this computer."
    if not HOST_RULE.match(name):
        return ("A computer name has only small letters, numbers and - (not at the start or the end), "
                "at most 63.")
    return ""


def ssid_problem(ssid):
    """SSID: 1-32 bytes once written as UTF-8, no NUL."""
    if isinstance(ssid, str):
        ssid = ssid.encode("utf-8", "surrogateescape")
    if not ssid:
        return "Type the network's name."
    if len(ssid) > 32:
        return "A Wi-Fi network's name is at most 32 letters long."
    if b"\0" in ssid:
        return "That is not a Wi-Fi network's name."
    return ""


def psk_problem(psk, security):
    """The password of a WPA network: 8-63 printable characters, or 64 hex digits."""
    if security == "none":
        return ""
    if re.fullmatch(r"[0-9A-Fa-f]{64}", psk or ""):
        return ""
    if not psk or len(psk) < 8:
        return "A Wi-Fi password has at least 8 characters."
    if len(psk) > 63 or any(not (" " <= c <= "~") for c in psk):
        return "That is not a Wi-Fi password: it has 8 to 63 plain letters, numbers and signs."
    return ""
