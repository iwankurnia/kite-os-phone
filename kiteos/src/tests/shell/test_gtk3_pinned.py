"""KiteOS's programs are GTK 3. With GTK 4's Python bindings installed too (a
program of Debian's may bring them), `from gi.repository import Gdk, Gtk` takes
Gdk 4 first unless Gdk is pinned as well, and the program does not start: Files
did not (found 2026-12-23)."""
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite")


def sources():
    for folder, _dirs, files in os.walk(ROOT):
        for name in files:
            path = os.path.join(folder, name)
            try:
                with open(path, encoding="utf-8") as f:
                    text = f.read()
            except (UnicodeDecodeError, OSError):
                continue
            if "gi.repository" in text and (name.endswith(".py") or text.startswith("#!")):
                yield os.path.relpath(path, ROOT), text


PIN = r"""require_version\(["']%s["'], *["']3\.0["']\)"""


def test_gdk_is_pinned_wherever_it_is_imported_before_gtk():
    checked, loose = 0, []
    for path, text in sources():
        for pinned in re.finditer(PIN % "Gtk", text):
            imported = re.search(r"^\s*from gi\.repository import ([^#\n]*)", text[pinned.end():], re.M)
            names = [n.strip(" ()\\") for n in imported.group(1).split(",")] if imported else []
            if "Gdk" in names and ("Gtk" not in names or names.index("Gdk") < names.index("Gtk")):
                checked += 1
                if not re.search(PIN % "Gdk", text[max(0, pinned.start() - 200):pinned.end() + imported.start()]):
                    loose.append("%s:%d" % (path, text.count("\n", 0, pinned.start()) + 1))
    assert checked > 20
    assert loose == []
