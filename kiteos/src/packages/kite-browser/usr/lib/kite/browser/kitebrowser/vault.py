"""The saved passwords: what is kept, and the one file it is kept in. No GTK and no WebKit here.

    passwords.kite          magic, the key's name (8 bytes), a number used once (12), then everything in AES-256-GCM
    passwords.kite.before   the same as it was one change earlier

The key (32 random bytes) is not here: it lies in the login keyring (keys.py), which the PIN opens. docs/BROWSER.md,
"Passwords", says why, and what this does not protect against.

Nothing is lost in the middle of a change: the new file is written beside the old, brought to the storage, read back and
opened, and only then takes its place; the old one stays as `before`. A change that cannot be written has not happened."""
import copy
import errno
import json
import os
import secrets as chance
import string
import time

MAGIC = b"KITEPW1\n"
NAME = "passwords.kite"
HEAD = len(MAGIC) + 8 + 12
BLOCK = 4096                    # the content is filled up to a multiple of this: the size says little of how many there are
MOST = 20000                    # passwords
KEPT = 6                        # of those that were in use before, for each
LONGEST = {"host": 260, "name": 400, "secret": 4000, "note": 8000}

SHUT, OPEN, LOCKED, NONE, LOST, DAMAGED, UNREAD = "shut", "open", "locked", "none", "lost", "damaged", "unread"


class Problem(Exception):
    """What went wrong, in words for the person."""


def _cipher(key):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM      # (30 ms, and only who has passwords needs it)
    return AESGCM(key)


def seal(key, ident, content):
    head = MAGIC + ident + os.urandom(12)
    text = json.dumps(content, ensure_ascii=False, separators=(",", ":")).encode("utf-8", "surrogatepass")
    text += b" " * (-len(text) % BLOCK)
    return head + _cipher(key).encrypt(head[-12:], text, head[:-12])


def unseal(key, data):
    """The content, or None: damaged, changed by somebody, or another key's."""
    if len(data) < HEAD + 16 or not data.startswith(MAGIC):
        return None
    try:
        text = _cipher(key).decrypt(data[HEAD - 12:HEAD], data[HEAD:], data[:HEAD - 12])
        found = json.loads(text.decode("utf-8", "surrogatepass"))
    except Exception:           # noqa: BLE001 - InvalidTag and whatever a broken text raises: all the same to us
        return None
    return found if isinstance(found, dict) and isinstance(found.get("logins"), list) and isinstance(found.get("never"), list) else None


def key_name(data):
    return data[len(MAGIC):len(MAGIC) + 8] if data.startswith(MAGIC) and len(data) >= HEAD else None


def _read(path):
    """None: there is no such file. One with a broken place on the storage counts as damaged, like any other. Whatever else
    keeps it shut (too many open files, no memory) is over in a moment and raises: taken for "no passwords yet", the next
    two that were saved would have been the only ones."""
    try:
        with open(path, "rb") as f:
            return f.read(256 << 20)
    except FileNotFoundError:
        return None
    except OSError as why:
        if why.errno != errno.EIO:
            raise
        return b""


class Vault:
    """KEYS has get(name or None, done(state, name, key)) and make(done(state, name, key)), see keys.py. Everything that
    changes something returns nothing, or raises Problem and has changed nothing."""

    def __init__(self, folder, keys):
        self.path, self.keys = os.path.join(folder, NAME), keys
        self.state, self.content, self._key, self._ident = SHUT, None, None, None
        self.mended = False                     # the last file was damaged, the one before it was taken
        self._waiting = []

    # --- opening ---------------------------------------------------------------------
    def exists(self):
        return os.path.exists(self.path) or os.path.exists(self.path + ".before")

    def open(self, done):
        """DONE(state) now or later; asks nobody anything."""
        if self.state == OPEN:
            return done(OPEN)
        self._waiting.append(done)
        if len(self._waiting) > 1:
            return None
        try:
            files = [d for d in (_read(self.path), _read(self.path + ".before")) if d is not None]
        except OSError:
            return self._opened(UNREAD)
        names = [n for n in map(key_name, files) if n]
        if files and not names:                 # nothing in them that says which key
            return self._opened(DAMAGED)
        names = list(dict.fromkeys(names)) or [None]
        return self.keys.get(names[0], lambda *answer: self._got(files, names[1:], *answer))

    def _got(self, files, names, state, ident, key):
        if state != OPEN:
            return self._opened(state)
        if key is None and names:               # the name itself may be what is damaged: the other file's
            return self.keys.get(names[0], lambda *answer: self._got(files, names[1:], *answer))
        if key is None:                         # the keyring is open and has no such key
            return self._opened(LOST if files else OPEN, {"v": 1, "logins": [], "never": []})
        for n, data in enumerate(files):
            content = unseal(key, data) if key_name(data) == ident else None
            if content is not None:
                self.mended = n > 0 or not os.path.exists(self.path)
                self._key, self._ident = key, ident
                return self._opened(OPEN, content)
        if files:
            return self._opened(DAMAGED)
        self._key, self._ident = key, ident     # a key, and no file yet
        return self._opened(OPEN, {"v": 1, "logins": [], "never": []})

    def _opened(self, state, content=None):
        self.state, self.content = state, content if state == OPEN else None
        waiting, self._waiting = self._waiting, []
        for done in waiting:
            done(state)

    def forget(self):
        """Out of our memory, as far as Python lets go of it; the next question reads it again."""
        if not self._waiting:
            self.state, self.content, self._key, self._ident = SHUT, None, None, None

    def start_anew(self):
        """After LOST or DAMAGED, when the person says so. What cannot be opened is kept, under another name."""
        for path in (self.path, self.path + ".before"):
            if os.path.exists(path):
                os.replace(path, "%s.%s" % (path, time.strftime("old-%Y%m%d-%H%M%S")))
        self.forget()

    # --- writing ---------------------------------------------------------------------
    def _change(self, act, twice=False):
        """ACT(content) on a copy, which counts once it is on the storage. TWICE: `before` becomes the new one too, so
        that what was deleted is in neither."""
        if self.state != OPEN:
            raise Problem("The saved passwords are not open.")
        new = copy.deepcopy(self.content)
        out = act(new)
        if self._key is None:
            raise Problem("There is no key for the saved passwords yet.")
        for _ in range(2 if twice else 1):
            self._write(seal(self._key, self._ident, new))
        self.content = new
        return out

    def ready(self, done):
        """DONE(state): open, and with a key, so that something can be kept."""
        def opened(state):
            if state != OPEN or self._key is not None:
                return done(state)
            return self.keys.make(made)

        def made(state, ident, key):
            if state == OPEN and self.state == OPEN and self._key is None:
                self._key, self._ident = key, ident
            done(state)
        self.open(opened)

    def _write(self, data):
        new, before = self.path + ".new", self.path + ".before"
        folder = os.path.dirname(self.path)
        try:
            os.makedirs(folder, mode=0o700, exist_ok=True)
            for old in (new, before + ".new"):
                if os.path.lexists(old):
                    os.unlink(old)
            fd = os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            if unseal(self._key, _read(new) or b"") is None:
                raise OSError(5, "the storage gave back something else")
            if os.path.exists(self.path) and not self.mended:       # (a damaged one does not push out the good one)
                os.link(self.path, before + ".new")
                os.replace(before + ".new", before)
            os.replace(new, self.path)
            self.mended = False
        except OSError as why:
            try:
                os.unlink(new)
            except OSError:
                pass
            raise Problem("The phone's storage is full." if why.errno in (28, 122) else
                          "It could not be written: %s." % (why.strerror or "an error of the storage")) from None
        try:                                    # it is done, and says so, whatever comes of this
            fd = os.open(folder, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        except OSError:
            pass

    # --- passwords --------------------------------------------------------------------
    def logins(self):
        return self.content["logins"] if self.content else []

    def get(self, ident):
        return next((e for e in self.logins() if e["id"] == ident), None)

    def for_place(self, place, site_of):
        """[(login, exact)]: those of this very host, then those of other hosts of the same registrable site. PLACE is
        host or host:port, always https. Another port is another server: it gets its own, and nobody else's."""
        exact, site = [e for e in self.logins() if e["host"] == place], site_of(place) if "." in place and ":" not in place else None
        near = [e for e in self.logins() if site and e["host"] != place and ":" not in e["host"]
                and e["host"].endswith(site) and site_of(e["host"]) == site]       # (thousands of them: the cheap question first)
        recent = lambda e: -max(e.get("used", 0), e.get("changed", 0))  # noqa: E731
        return [(e, True) for e in sorted(exact, key=recent)] + [(e, False) for e in sorted(near, key=recent)]

    def judge(self, place, name, secret, old=None):
        """What a sign-in that worked means: ("same", [login]), ("update", [login or several]) or ("new", [])."""
        mine = [e for e in self.logins() if e["host"] == place]
        named = [e for e in mine if name and e["name"].casefold() == name.casefold()]
        if any(e["secret"] == secret for e in named or (mine if not name else [])):
            return "same", [e for e in named or mine if e["secret"] == secret]
        if named:
            return "update", named[:1]
        if old:                                     # a changed password, on a page that does not say whose
            known = [e for e in mine if e["secret"] == old]
            if known:
                return "update", known[:1]
        if not name and mine:
            return "update", mine
        return "new", []

    def add(self, place, name, secret, note="", now=None):
        now = int(now or time.time())
        entry = _login(place, name, secret, note, now)

        def act(content):
            if len(content["logins"]) >= MOST:
                raise Problem("There are %d passwords already, more are not kept." % MOST)
            content["logins"].append(entry)
            if place in content["never"]:
                content["never"].remove(place)
        self._change(act)
        return entry

    def change(self, ident, now=None, twice=False, **what):
        """name=, secret=, note=, used=. The password before a new one stays with it: a site may not have taken the new
        one, and somebody may have answered a question too fast."""
        def act(content):
            for e in content["logins"]:
                if e["id"] == ident:
                    if "secret" in what and what["secret"] != e["secret"]:
                        _keep_before(e, int(now or time.time()), what["secret"])
                    e.update({k: v if k == "used" else v[:LONGEST[k]] for k, v in what.items()})
                    return
            raise Problem("It is not there any more.")
        self._change(act, twice=twice)

    def remove(self, ident):
        """Returns what put_back() takes."""
        gone = self.get(ident)
        self._change(lambda content: content.__setitem__("logins", [e for e in content["logins"] if e["id"] != ident]))
        return gone

    def go_back(self, ident, which=0):
        """The password and one that was in use before it change places."""
        self.change(ident, secret=self.get(ident)["was"][which]["secret"])

    def put_back(self, entry):
        self._change(lambda content: content["logins"].append(entry) if all(e["id"] != entry["id"] for e in content["logins"]) else None)

    def truly_gone(self):
        """What was removed goes from the older file, too."""
        self._change(lambda _content: None, twice=True)

    # --- never here -------------------------------------------------------------------
    def never(self):
        return sorted(self.content["never"]) if self.content else []

    def set_never(self, place, on=True):
        def act(content):
            if on and place not in content["never"]:
                content["never"].append(place)
            elif not on and place in content["never"]:
                content["never"].remove(place)
        self._change(act)

    # --- many at once -----------------------------------------------------------------
    def bring_in(self, rows, take_theirs=False):
        """ROWS: [(place, name, secret, note)]. Returns (new, the same, [rows that differ from ours and were left])."""
        known = {(e["host"], e["name"].casefold()): e for e in self.logins()}
        new, same, differ, now = [], 0, [], int(time.time())
        for place, name, secret, note in rows:
            at = (place, name.casefold())
            if at not in known:
                known[at] = _login(place, name, secret, note, now)
                new.append(known[at])
            elif known[at]["secret"] == secret:
                same += 1
            else:
                differ.append((place, name, secret, note))
        if len(self.logins()) + len(new) > MOST:
            raise Problem("That would be more than %d passwords." % MOST)

        def act(content):
            content["logins"] += new
            if take_theirs:
                theirs = {(p, n.casefold()): s for p, n, s, _note in differ}
                for e in content["logins"]:
                    if (e["host"], e["name"].casefold()) in theirs:
                        _keep_before(e, now)
                        e["secret"] = theirs[e["host"], e["name"].casefold()]
        if new or take_theirs and differ:
            self._change(act)
        return len(new), same, [] if take_theirs else differ


def fits(place, secret):
    return len(secret) <= LONGEST["secret"] and len(place) <= LONGEST["host"]


def _keep_before(login, now, but=None):
    """[{"secret", "until"}], the latest first. Several: a site may refuse the first strong one and the second, too, and the
    one that works must still be there then."""
    login["was"] = [{"secret": login["secret"], "until": now}, *(w for w in login.get("was", []) if w["secret"] != but)][:KEPT]
    login["changed"] = now


def _login(place, name, secret, note, now):
    if not place or not secret:
        raise Problem("A password needs a site and the password itself.")
    if not fits(place, secret):     # (a password cut short would be a wrong one)
        raise Problem("That password is too long to be kept.")
    return {"id": chance.token_hex(8), "host": place, "name": name[:LONGEST["name"]], "secret": secret,
            "note": note[:LONGEST["note"]], "made": now, "changed": now, "used": 0}


PARTS, PART = 3, 6


def strong(longest=0):
    """A password no one can guess: three groups of six letters and digits, 107 bits; None where the site takes less
    than twelve signs. The hyphens are the "special sign" many sites want. LONGEST: what the field takes (0: anything)."""
    signs = string.ascii_letters + string.digits
    if longest and longest < 12:
        return None
    while True:
        text = "-".join("".join(chance.choice(signs) for _ in range(PART)) for _ in range(PARTS))
        if longest and longest < len(text):
            text = text[:longest - 1] + chance.choice(signs)            # (never a hyphen at the end)
        if all(any(c in kind for c in text) for kind in (string.ascii_lowercase, string.ascii_uppercase, string.digits)):
            return text
