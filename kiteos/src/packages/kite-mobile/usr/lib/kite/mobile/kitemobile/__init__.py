"""kitemobile: KiteOS's app toolkit for a phone.

    import sys; sys.path.insert(0, "/usr/lib/kite/mobile")
    import kitemobile as km

    app = km.Application("org.kiteos.Example", lambda app: Example(app))

    class Example(km.PhoneWindow):
        def __init__(self, app):
            super().__init__(application=app, title="Example")
            page = km.Page("Example")
            page.add(km.Section("Today"), km.Card(km.Row("Tea", "4 minutes", on_activate=self.tea)))
            self.push(page)

docs/MOBILE-KIT.md shows how to build and test a screen, docs/PHONE-UX.md has the
rules, docs/MOTION-CONTRACT.md says who moves what.

Importing this module costs next to nothing (no GTK): `active()` can be asked
anywhere. The widgets are imported with the first of their names that is used.
Use them through this module (km.Page, or `from kitemobile import Page`), not
from its files: the toolkit kiteui has to be loaded first, and is here.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
UI_DIR = os.environ.get("KITE_UI_DIR", "/usr/lib/kite/ui")
SHARE = os.environ.get("KITE_MOBILE_SHARE", "/usr/share/kite/mobile")
if UI_DIR not in sys.path:      # kitedate and kitetime are there, which need no GTK
    sys.path.append(UI_DIR)

# Which file a name lives in (imported when it is first used).
_WHERE = {
    "window": "PhoneWindow Page PageStack Application StateView",
    "sheet": "Sheet ActionSheet menu_sheet choose confirm message ask_text",
    "widgets": "Row SwitchRow SliderRow Card Section Chips Segmented TabPill BigButton TextButton IconButton Fab "
               "SearchField Field Snackbar Slider Switch Avatar Meter Panel Column Label Number Tile Tiles AppIcon visual set_name on_long_press SwipeRow pill_text takes_its_shadow",
    "scroll": "Scroller Kinetic fling_curve",
    "motion": "Motion",
    "haptics": "haptic",
    "metrics": "SCREEN STATUS_BAR GESTURE_BAR HAIR SMALL GAP MARGIN WIDE FAR VAST TARGET OFTEN TWO_LINES WITH_PICTURE EDGE "
               "MINOR ICON APP PICTURE TILE ROUND_INNER ROUND ROUND_TILE ROUND_SHEET text_scale reduced_motion",
    "chooser": "FileChooser",
    "keyboard": "EntryKeyboard Keys",
    "wheel": "Wheel wheels",
}
_FILE_OF = {name: module for module, names in _WHERE.items() for name in names.split()}
__all__ = ["active", "LEFT_OUT", *_FILE_OF]
# Apps of the laptop that have nothing to do on a phone: neither in Start nor under "Open with" or "Share". Paint only says that it
# is made for a bigger screen and leads to Notes and Preview, which are there themselves (kitemedia/paint.py: for who calls it by name)
LEFT_OUT = ("kite-paint.desktop",)
_active = None


def _chassis(files=("/etc/machine-info", "/usr/share/kite/device/chassis")):
    """The kind of computer, as the device package says it: CHASSIS= in
    /etc/machine-info (systemd's own place, `hostnamectl chassis`), or one
    word in /usr/share/kite/device/chassis. "" when neither does."""
    for path in files:
        try:
            with open(path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line.startswith("CHASSIS="):
                        return line[8:].strip().strip("\"'").lower()
                    if line and "=" not in line and not line.startswith("#"):
                        return line.lower()
        except (OSError, UnicodeDecodeError):
            continue
    return ""


def active():
    """True on a phone. KITE_MOBILE=1 or 0 decides instead (tests; an app on
    a monitor beside the phone gets 0). The same for the life of a process."""
    global _active
    if _active is None:
        told = os.environ.get("KITE_MOBILE")
        _active = told != "0" if told else _chassis() == "handset"
    return _active


def _load(module):
    import importlib
    parent = os.path.dirname(HERE)
    if parent not in sys.path:
        sys.path.append(parent)
    importlib.import_module("kiteui")           # first: it takes its phone form from our files
    return importlib.import_module("kitemobile." + module)


def __getattr__(name):
    module = _FILE_OF.get(name)
    if module is None:
        raise AttributeError("kitemobile has no %r" % name)
    value = getattr(_load(module), name)
    globals()[name] = value
    return value


def __dir__():
    return sorted(__all__)
