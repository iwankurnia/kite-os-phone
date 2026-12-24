"""Other accounts on this computer (Settings > Your account > Other people),
through AccountsService, as GNOME's Settings does it: adding one
(CreateUser, then SetPassword with a hashed password), changing its type
(Standard or Administrator: Debian's "sudo" group) and removing it, each
asking for an administrator's password through polkit. No GTK here.

    suggest_user_name("Siti Nur Aisyah")    -> "siti"
    check_new_account(form, taken)         -> "" or what is wrong
    hash_password("secret")                -> "$y$..." (libcrypt, yescrypt)
    list_accounts()                         -> [{"path", "uid", "name", "real_name", "admin", "icon", "me"}]
"""
import ctypes
import ctypes.util
import os
import pwd
import re
import unicodedata

ACCOUNTS = "org.freedesktop.Accounts"
ACCOUNTS_PATH = "/org/freedesktop/Accounts"
USER = "org.freedesktop.Accounts.User"
STANDARD, ADMINISTRATOR = 0, 1
TYPES = (("standard", "Standard account"), ("admin", "Administrator"))
NAME_RULE = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
RESERVED = {"root", "daemon", "bin", "sys", "sync", "games", "man", "lp", "mail", "news", "uucp", "proxy",
            "www-data", "backup", "list", "irc", "nobody", "admin", "sudo", "kite", "guest", "user"}


# ------------------------------------------------------------------ names --
def ascii_fold(text):
    """"Aisyah Müller" -> "Aisyah Muller"."""
    return unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii")


def suggest_user_name(full_name, taken=()):
    """A user name from a full name: the first word, lower case, plain
    letters; a number after it when that is taken."""
    words = re.findall(r"[a-z0-9]+", ascii_fold(full_name).lower())
    base = next((w for w in words if w[0].isalpha()), "")
    base = base[:28]
    if not base:
        return ""
    name, n = base, 2
    while name in taken or name in RESERVED or exists(name):
        name = "%s%d" % (base, n)
        n += 1
    return name


def exists(name):
    try:
        pwd.getpwnam(name)
        return True
    except KeyError:
        return False


def check_new_account(form, taken=()):
    """"" when FORM (full_name, user_name, password, again) can be used."""
    if not (form.get("full_name") or "").strip():
        return "Type the person's name."
    name = (form.get("user_name") or "").strip()
    if not NAME_RULE.match(name):
        return ("The user name has to start with a small letter and have only small letters, digits, "
                "“-” and “_” (32 at most).")
    if name in RESERVED or name in taken or exists(name):
        return "The user name “%s” is already taken." % name
    password = form.get("password") or ""
    if len(password) < 8:
        return "The password needs at least 8 characters."
    if password != (form.get("again") or ""):
        return "The two passwords are not the same."
    return ""


# ---------------------------------------------------------------- password --
def _libcrypt():
    path = ctypes.util.find_library("crypt") or "libcrypt.so.1"
    lib = ctypes.CDLL(path)
    lib.crypt.restype = ctypes.c_char_p
    lib.crypt.argtypes = (ctypes.c_char_p, ctypes.c_char_p)
    lib.crypt_gensalt.restype = ctypes.c_char_p
    lib.crypt_gensalt.argtypes = (ctypes.c_char_p, ctypes.c_ulong, ctypes.c_char_p, ctypes.c_int)
    return lib


def hash_password(password, prefix=b"$y$"):
    """The password hashed the way Debian keeps it in /etc/shadow
    (yescrypt; SHA-512 where yescrypt is missing). Python 3.13 has no crypt
    module, so the system's libcrypt is called directly."""
    lib = _libcrypt()
    for method in (prefix, b"$6$"):
        salt = lib.crypt_gensalt(method, 0, None, 0)      # random bytes from the system
        if not salt:
            continue
        result = lib.crypt(password.encode("utf-8"), salt)
        if result and not result.startswith(b"*"):
            return result.decode("ascii")
    raise RuntimeError("the password could not be hashed (libcrypt)")


def verify_password(password, hashed):
    """True when PASSWORD gives HASHED (for tests)."""
    lib = _libcrypt()
    result = lib.crypt(password.encode("utf-8"), hashed.encode("ascii"))
    return bool(result) and result.decode("ascii") == hashed


# ------------------------------------------------------------------ listing --
def list_accounts(bus=None):
    """The people with an account here, as AccountsService knows them (the
    ones that can sign in; system accounts are left out). Blocking."""
    from gi.repository import Gio, GLib
    bus = bus or Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
    paths = bus.call_sync(ACCOUNTS, ACCOUNTS_PATH, ACCOUNTS, "ListCachedUsers", None,
                          GLib.VariantType("(ao)"), Gio.DBusCallFlags.NONE, 5000, None).unpack()[0]
    people = []
    for path in paths:
        props = bus.call_sync(ACCOUNTS, path, "org.freedesktop.DBus.Properties", "GetAll",
                              GLib.Variant("(s)", (USER,)), GLib.VariantType("(a{sv})"),
                              Gio.DBusCallFlags.NONE, 5000, None).unpack()[0]
        if props.get("SystemAccount"):
            continue
        icon = props.get("IconFile") or ""
        people.append({"path": path, "uid": int(props.get("Uid", 0)), "name": props.get("UserName", ""),
                       "real_name": props.get("RealName") or props.get("UserName", ""),
                       "admin": int(props.get("AccountType", 0)) == ADMINISTRATOR,
                       "icon": icon if icon and os.path.isfile(icon) else "",
                       "locked": bool(props.get("Locked")), "me": int(props.get("Uid", -1)) == os.getuid()})
    return sort_accounts(people)


def sort_accounts(people):
    """You first, then the others by name."""
    return sorted(people, key=lambda p: (not p["me"], p["real_name"].lower()))


def type_words(admin):
    return "Administrator" if admin else "Standard account"


def admins_left(people, without_uid):
    """How many administrators there would be without the account WITHOUT_UID."""
    return sum(1 for p in people if p["admin"] and p["uid"] != without_uid)
