"""Something on the disk that only a document's own password opens: the edits
of a locked PDF that are not saved yet (preview.py).

    seal = Seal(password)               slow on purpose (a third of a second on a phone): not on the main thread
    words = seal.close({"any": "json"})
    Seal(password, words).open(words)   -> {"any": "json"}; ValueError: another password, or not whole

AES-256-GCM with a key that scrypt makes of the password (32 MB of memory for
each guess), as Notes has it for its notebooks (kitenotes/crypt.py). The
password itself is written nowhere. Without python3-cryptography: ImportError.
"""
import base64
import hashlib
import json
import os
import unicodedata

COST = {"n": 32768, "r": 8, "p": 1, "maxmem": 64 * 1024 * 1024}


class Seal:
    def __init__(self, password, words=None):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        try:
            self.salt = base64.b64decode(words["salt"], validate=True) if words else os.urandom(16)
        except (KeyError, TypeError, ValueError) as e:
            raise ValueError("not whole") from e
        self.password = password
        secret = unicodedata.normalize("NFC", password).encode("utf-8")
        self.key = AESGCM(hashlib.scrypt(secret, salt=self.salt, dklen=32, **COST))

    def close(self, value):
        nonce = os.urandom(12)
        text = json.dumps(value, ensure_ascii=False).encode("utf-8")
        return {"salt": base64.b64encode(self.salt).decode("ascii"),
                "data": base64.b64encode(nonce + self.key.encrypt(nonce, text, b"kite-preview")).decode("ascii")}

    def open(self, words):
        from cryptography.exceptions import InvalidTag
        try:
            data = base64.b64decode(words["data"], validate=True)
            return json.loads(self.key.decrypt(data[:12], data[12:], b"kite-preview"))
        except (InvalidTag, KeyError, TypeError, ValueError) as e:
            raise ValueError("another password, or not whole") from e
