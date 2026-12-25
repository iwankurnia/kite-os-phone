"""Small things every app needs: the JSON settings file (written whole, then
renamed into place) and the import path of the shared toolkit."""
import json
import os
import sys
import tempfile

UI_DIR = os.environ.get("KITE_UI_DIR", "/usr/lib/kite/ui")
APPS_CSS = os.environ.get("KITE_APPS_CSS", "/usr/share/kite/apps/apps.css")


def config_dir():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "kite")


def use_toolkit():
    """Put the shared toolkit on the import path (call before `import kiteui`)."""
    if UI_DIR not in sys.path:
        sys.path.insert(0, UI_DIR)


def phone(module):
    """On a phone (package kite-mobile) the module kitemedia.MODULE, which has
    this app's screens for one; None on every other computer, and when it
    cannot be loaded (the app then shows its own window, in kiteui's phone form)."""
    folder = os.environ.get("KITE_MOBILE_DIR", "/usr/lib/kite/mobile")
    if not os.path.isdir(os.path.join(folder, "kitemedia")):
        return None
    if folder not in sys.path:
        sys.path.append(folder)
    try:
        import kitemobile
        if not kitemobile.active():
            return None
        import importlib
        use_toolkit()
        return importlib.import_module("kitemedia." + module)
    except Exception as e:                      # noqa: BLE001 - an app without its phone screens still runs
        import traceback
        traceback.print_exc()
        print("%s: no phone screens: %s" % (module, e))
        return None


def load_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data
    except (OSError, ValueError):
        return {} if default is None else default


def save_json(path, data):
    """Write DATA to PATH by writing a temporary file next to it and renaming."""
    folder = os.path.dirname(path) or "."
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".kite-", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, sort_keys=True)
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
