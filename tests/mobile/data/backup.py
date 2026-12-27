"""A backup that left something out: what Settings > Backup has to say of it (backup.py of the tests' data)."""
import json
import os
import time

home = os.path.expanduser("~")
for path, words in ((".config/kite/backup.json", {"uuid": "0000-0000", "subpath": "Backup", "label": "the memory card", "auto": True}),
                    (".local/state/kite/backup.json", {
                        "last_result": "ok", "last_ok": time.time() - 7200, "last_attempt": time.time() - 7200, "last_size": 9.4e9, "problems": 0, "vanished": 3,
                        "elsewhere": {"off": ["Videos"], "link": ["Projects/%s" % n for n in ("garden", "kites", "boats", "maps", "songs", "letters", "recipes")]}})):
    os.makedirs(os.path.dirname(os.path.join(home, path)), exist_ok=True)
    with open(os.path.join(home, path), "w", encoding="utf-8") as f:
        json.dump(words, f)
