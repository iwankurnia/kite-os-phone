"""Encrypted notebooks (owner, 2026-12-18: "also add option to encrypt
notebook"; per item, so merging still works; unlocked until Notes closes).

A notebook with a password keeps, in notebook.json,

    "encryption": {"v": 1, "kdf": "scrypt", "n": 32768, "r": 8, "p": 1,
                   "salt": <base64>, "check": <base64>}
    "title": ""   and   "enc_title": <base64>

and every page item as

    {"id", "t", "type", "enc": <base64>}

where "enc" is AES-256-GCM (12-byte nonce in front) of the item's other
fields as JSON, its kind and time bound to it as associated data (so they
cannot be changed, or a ciphertext moved to another kind of item, unseen).
The id, the time it changed and its kind stay readable, so
git's merge (kite-notes-merge) matches items on two computers WITHOUT the
password, also in the push that finishes after Notes has closed; what is in
the item (points, words, colours, places) is not. Pictures and PDFs are
encrypted whole and named by a keyed hash of their contents, with a nonce
derived from that hash too: the same picture added on two computers is the
same file, byte for byte, so git sees no conflict, and the name tells nothing
about the picture. The associated data of every encryption starts with the
notebook's id, so an item or file copied into another notebook does not open
there.

The password (NFC-normalised) gives a master key with scrypt (64 MB, about
0.2 s here); two keys are derived from it, one for AES and one for names and
file nonces. They are kept only in memory while Notes runs and never written
anywhere. A forgotten password cannot be recovered.

Changing the password is crash-safe: notebook.json first gets the new
settings plus the old key sealed under the new one ("previous"; the keys
before it in the list "older"), so every item and file opens with the new
password whether it was rewritten yet or not. They stay (since 1.1.3):
another computer that was offline may have written pages with the old key,
which come in with a later pull; they are sealed with the new key when their
page is next saved. Until then somebody with the old password and the files
can read those pages, and only those: the old key opens nothing that was
written with the new one, and does not lead to it.

The AES itself is python3-cryptography's (Debian's package, a dependency of
kite-notes); it is imported only when an encrypted notebook is used, so
everything else works without it.
"""
import base64
import hashlib
import hmac
import json
import os
import unicodedata

CHECK = b"KiteOS Notes"
SCRYPT = {"n": 2 ** 16, "r": 8, "p": 1}
KEEP = ("id", "t", "type")              # what stays readable in an encrypted item


class NeedsLibrary(RuntimeError):
    pass


class WrongPassword(ValueError):
    pass


def available():
    try:
        _aes()
        return True
    except NeedsLibrary:
        return False


def _aes():
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError as e:
        raise NeedsLibrary("Encrypted notebooks need the python3-cryptography package") from e
    return AESGCM


def _b64(data):
    return base64.b64encode(data).decode("ascii")


def _unb64(text):
    return base64.b64decode(text.encode("ascii"), validate=True)


def derive(password, params):
    """The 32-byte master key for PASSWORD with a notebook's scrypt settings."""
    password = unicodedata.normalize("NFC", password)
    return hashlib.scrypt(password.encode("utf-8"), salt=_unb64(params["salt"]), n=int(params["n"]),
                          r=int(params["r"]), p=int(params["p"]), maxmem=256 * 1024 * 1024, dklen=32)


def _sub(master, purpose):
    return hmac.new(master, b"kite-notes " + purpose, hashlib.sha256).digest()


def aes_key(master):
    return _sub(master, b"aes")


def file_key(master):
    return _sub(master, b"files")


def new_params(password, nb_id):
    """Settings for a new password, and its master key."""
    params = {"v": 1, "kdf": "scrypt", "salt": _b64(os.urandom(16))}
    params.update(SCRYPT)
    master = derive(password, params)
    params["check"] = encrypt_bytes(master, nb_id, CHECK, b"check")
    return params, master


def fits(master, params, nb_id):
    """True when MASTER is the key of these settings (a password changed on
    another computer makes a key kept in memory stop fitting)."""
    try:
        return decrypt_bytes(master, nb_id, params["check"], b"check") == CHECK
    except (ValueError, KeyError, TypeError):
        return False


def unlock(password, params, nb_id):
    """The master key, or WrongPassword."""
    master = derive(password, params)
    if not fits(master, params, nb_id):
        raise WrongPassword("That is not the password of this notebook")
    return master


def wrap_previous(new_master, old_master, nb_id):
    return encrypt_bytes(new_master, nb_id, old_master, b"previous")


def unwrap_previous(master, nb_id, data):
    try:
        return decrypt_bytes(master, nb_id, data, b"previous")
    except ValueError:
        return None


def seal_former(new_master, former, nb_id):
    """The settings that keep the FORMER keys (the latest first) for whoever
    has the new one: {"previous", "older"}. Notes before 1.1.3 knows only
    "previous"."""
    out = {}
    if former:
        out["previous"] = wrap_previous(new_master, former[0], nb_id)
    if former[1:]:
        out["older"] = [wrap_previous(new_master, key, nb_id) for key in former[1:]]
    return out


def former_keys(master, nb_id, params):
    """The keys seal_former() kept in PARAMS, the latest first."""
    older = params.get("older")
    sealed = [params.get("previous")] + (older if isinstance(older, list) else [])
    keys = [unwrap_previous(master, nb_id, x) for x in sealed if isinstance(x, str)]
    return [k for k in keys if k]


def seal_names(master, nb_id, names):
    """{former file name: name now}, sealed (the name of a plain file is a
    hash of what is in it, so it does not stand in the notebook readable)."""
    return encrypt_bytes(master, nb_id, json.dumps(names, sort_keys=True).encode("utf-8"), b"names")


def open_names(master, nb_id, data):
    """What seal_names() sealed; {} when there is none or it does not open."""
    if not isinstance(data, str):
        return {}
    try:
        names = json.loads(decrypt_bytes(master, nb_id, data, b"names").decode("utf-8"))
    except ValueError:
        return {}
    return names if isinstance(names, dict) else {}


def _ad(nb_id, extra=b""):
    return nb_id.encode("utf-8") + (b"|" + extra if extra else b"")


def encrypt_bytes(master, nb_id, data, extra=b""):
    nonce = os.urandom(12)
    return _b64(nonce + _aes()(aes_key(master)).encrypt(nonce, data, _ad(nb_id, extra)))


def decrypt_bytes(master, nb_id, text, extra=b""):
    """The plain bytes, or ValueError (wrong key, changed or damaged data)."""
    try:
        raw = _unb64(text) if isinstance(text, str) else text
        return _aes()(aes_key(master)).decrypt(raw[:12], raw[12:], _ad(nb_id, extra))
    except NeedsLibrary:
        raise
    except Exception as e:              # noqa: BLE001  (InvalidTag, bad base64: all "cannot open")
        raise ValueError("cannot decrypt") from e


def seal_file(master, nb_id, data):
    """A picture or PDF: (encrypted bytes, keyed name stem). The same file
    gives the same bytes and name (nonce from the keyed hash): no git
    conflict when two computers add it."""
    digest = hmac.new(file_key(master), data, hashlib.sha256).digest()
    nonce = digest[:12]
    sealed = nonce + _aes()(aes_key(master)).encrypt(nonce, data, _ad(nb_id, b"file"))
    return sealed, digest.hex()[:32]


def open_file(master, nb_id, sealed):
    return decrypt_bytes(master, nb_id, sealed, b"file")


def _item_ad(item):
    return ("%s|%s" % (item.get("type", ""), item.get("t", ""))).encode("utf-8")


class ItemCodec:
    """Encrypts and decrypts one notebook's page items. It remembers what it
    read, so an item that did not change is written back with the SAME
    ciphertext: git then sees only the items that really changed (new
    ciphertext for every item on every save would rewrite the whole page in
    the history and make every item look changed on both computers)."""

    def __init__(self, key, nb_id, older=()):
        self.key = key
        self.nb_id = nb_id
        self.older = [k for k in older if k]    # the keys of former passwords, the latest first
        self.known = {}                 # item id -> (plain JSON, type|t, enc)

    @staticmethod
    def _plain(item):
        return json.dumps({k: v for k, v in item.items() if k not in KEEP}, sort_keys=True,
                          separators=(",", ":"), ensure_ascii=False)

    def decrypt(self, item):
        """A stored item as the app uses it. An item that does not open (a
        damaged line) comes back as None and is left out."""
        if "enc" not in item:
            return item                 # written before the notebook was encrypted
        fields = None
        for key in [self.key] + self.older:
            try:
                fields = json.loads(decrypt_bytes(key, self.nb_id, item["enc"], _item_ad(item)).decode("utf-8"))
                break
            except (ValueError, UnicodeDecodeError):
                continue
        if not isinstance(fields, dict):
            return None
        plain = dict(fields)
        for k in KEEP:
            if k in item:
                plain[k] = item[k]
        if key is self.key:             # written with an older key: rewritten at the next save
            self.known[item["id"]] = (self._plain(plain), _item_ad(item), item["enc"])
        return plain

    def open_file(self, sealed):
        for key in [self.key] + self.older:
            try:
                return open_file(key, self.nb_id, sealed)
            except ValueError:
                continue
        raise ValueError("cannot decrypt")

    def encrypt(self, item):
        plain = self._plain(item)
        ad = _item_ad(item)
        known = self.known.get(item.get("id"))
        if known and known[0] == plain and known[1] == ad:
            enc = known[2]
        else:
            enc = encrypt_bytes(self.key, self.nb_id, plain.encode("utf-8"), ad)
        self.known[item["id"]] = (plain, ad, enc)
        out = {k: item[k] for k in KEEP if k in item}
        out["enc"] = enc
        return out
