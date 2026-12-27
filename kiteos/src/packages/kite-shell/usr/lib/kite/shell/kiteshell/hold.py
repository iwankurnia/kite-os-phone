"""kitetouch's still_down() and long_press() for the shell's modules, the lock and the login screen's keyboard among
them, which have the shared folder (/usr/lib/kite/ui, or the tree's own beside shell/) not always on their path."""
import os
import sys

for _folder in (os.environ.get("KITE_UI_LIB"), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "ui"),
                "/usr/lib/kite/ui"):
    if _folder and os.path.isfile(os.path.join(_folder, "kitetouch.py")):
        if _folder not in sys.path:
            sys.path.append(_folder)
        break

from kitetouch import long_press, still_down  # noqa: E402,F401
