"""What the tests of Web Apps share: the modules, a home of their own."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
KITE = os.path.abspath(os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite"))
for part in ("webapps", "shell", "ui"):
    if os.path.join(KITE, part) not in sys.path:
        sys.path.insert(0, os.path.join(KITE, part))
PROGRAM = os.path.join(KITE, "webapps", "kite-webapp")
BRAVE = os.path.join(HERE, "webapps_brave.py")


def home(tmp_path, monkeypatch):
    """A home with nothing in it, for this process and what it starts."""
    for name, part in (("XDG_CONFIG_HOME", "config"), ("XDG_DATA_HOME", "data"), ("XDG_CACHE_HOME", "cache"),
                       ("XDG_STATE_HOME", "state"), ("XDG_RUNTIME_DIR", "run")):
        (tmp_path / part).mkdir(mode=0o700, exist_ok=True)
        monkeypatch.setenv(name, str(tmp_path / part))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")
    return tmp_path


def record(store, ident="chat1", **more):
    return store.save(dict({"id": ident, "name": "Chat", "url": "https://chat.example.org/", "created": 1}, **more))
