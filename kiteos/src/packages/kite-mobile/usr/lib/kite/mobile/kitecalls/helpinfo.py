"""Emergency information: what the owner wants a helper to know, and whom to call.

Two files. The owner's own, ~/.config/kite/emergency-info.json, lies in the encrypted home. What they
chose to show is copied to a folder that is always readable, for the sign-in after a restart, when the
home is still shut (docs/ENCRYPTION.md, "What stays in the clear"):

    /var/lib/kite/help/UID/info.json    the folder is made by root (user@.service.d/kite-alarm-door.conf);
                                        only its person and the sign-in's account can enter

With "show" off, or with nothing written, there is no copy. Who reads the copy is another account than who
wrote it: whatever is not of the kind it should be is left out."""
import json
import os
import pwd
import stat

from . import conf, emergency, numbers

FOLDER = os.environ.get("KITE_HELP_DIR", "/var/lib/kite/help")
FIELDS = (("name", "Name", 80), ("born", "Date of birth", 40), ("blood", "Blood group", 12), ("allergies", "Allergies", 400),
          ("medicines", "Medicines", 400), ("other", "Illnesses and anything else", 600))
BLOOD = ("O+", "O−", "A+", "A−", "B+", "B−", "AB+", "AB−")
PEOPLE, LARGEST = 5, 32768
SERVICES = {number for known in emergency.BY_COUNTRY.values() for number, _what in known} | set(emergency.ALWAYS)


def own_file():
    return os.path.join(conf.folder(), "emergency-info.json")


def shown_file(uid):
    return os.path.join(FOLDER, str(uid), "info.json")


def clean(found):
    """FOUND, whatever it is, as what this module promises."""
    found = found if isinstance(found, dict) else {}
    out = {"show": found.get("show") is not False}
    for key, _words, most in FIELDS:
        value = found.get(key)
        out[key] = "".join(c for c in value if c == "\n" or c.isprintable()).strip()[:most] if isinstance(value, str) else ""
    people = found.get("people")
    out["people"] = []
    for person in people if isinstance(people, list) else ():
        if not isinstance(person, dict) or len(out["people"]) == PEOPLE:
            continue
        who, number = person.get("name"), callable_number(person.get("number"))
        if number:
            who = " ".join(who.split())[:80] if isinstance(who, str) else ""
            out["people"].append({"name": who or number, "number": number})
    return out


def callable_number(number):
    """NUMBER as it is dialled from the locked phone, or "": an ordinary telephone number, no code for the network
    and none of the emergency services', which have a page of their own."""
    number = numbers.dialable(number) if isinstance(number, str) else ""
    return "" if not number or "*" in number or "#" in number or number in SERVICES else number


def anything(info):
    return bool(info["people"] or any(info[key] for key, _w, _m in FIELDS))


def _read(path, owner=None):
    """The file's words, or None when there is none that can be used. OWNER: whose it has to be."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except OSError:
        return None
    with os.fdopen(fd, "rb") as f:
        about = os.fstat(f.fileno())
        if not stat.S_ISREG(about.st_mode) or about.st_size > LARGEST or owner is not None and about.st_uid != owner:
            return None
        try:
            found = json.loads(f.read(LARGEST + 1).decode("utf-8"))
        except (OSError, ValueError, RecursionError):
            return None
    return found if isinstance(found, dict) else None


def load():
    """The owner's own, for the page where it is written."""
    return clean(_read(own_file()))


def shown(name=None):
    """What a helper may see, or None. NAME: whose phone, on the sign-in screen, where the home is shut;
    without one the owner's, on their own lock screen."""
    if name is None:
        found = _read(own_file())
    else:
        try:
            uid = pwd.getpwnam(name).pw_uid
        except (KeyError, TypeError):
            return None
        found = _read(shown_file(uid), uid)
        if found is not None and found.get("account") != name:     # an account that had this number before
            return None
    info = clean(found)
    return info if found is not None and info["show"] and anything(info) else None


def _write(path, data, mode):
    text = json.dumps(data, ensure_ascii=False, sort_keys=True).encode()
    try:
        with open(path, "rb") as f:
            if f.read() == text:
                return
    except OSError:
        pass
    try:
        os.unlink(path + ".new")
    except FileNotFoundError:
        pass
    fd = os.open(path + ".new", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC, mode)
    with os.fdopen(fd, "wb") as f:
        os.fchmod(f.fileno(), mode)                 # whatever the umask is: the sign-in has to read it
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(path + ".new", path)


def save(info):
    """Keep INFO, and show it or not. Returns whether it shows after a restart too (False: this phone has no
    place for the copy yet; it has one after the next restart)."""
    info = clean(info)
    os.makedirs(conf.folder(), exist_ok=True)
    if os.path.lexists(own_file()) and _read(own_file()) is None:       # it could not be shown either: what was in it is not gone
        os.replace(own_file(), own_file() + ".unread")
    _write(own_file(), info, 0o600)
    return publish(info)


def publish(info=None):
    """The copy as it should be, or none. Without INFO: what stands in the owner's file, which the calls service
    asks for with each sign-in, for a home that came back from a backup."""
    path = shown_file(os.getuid())
    if info is None:
        if conf.shut():
            return True                             # the home is another one now, and knows nothing of this
        found = _read(own_file())
        if found is None and os.path.lexists(own_file()):
            return True                             # cannot be read: no reason to take away what helps
        info = clean(found)
    if not (info["show"] and anything(info)):
        for name in (path, path + ".new"):
            try:
                os.unlink(name)
            except FileNotFoundError:
                pass
        return True
    if not os.path.isdir(os.path.dirname(path)):
        return False
    _write(path, dict({k: v for k, v in info.items() if v}, account=pwd.getpwuid(os.getuid()).pw_name), 0o640)
    return True
