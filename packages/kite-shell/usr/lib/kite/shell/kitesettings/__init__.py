"""KiteOS Settings: one window, one page per subject.

    kite-settings [PAGE]

A page is kitesettings/pages/NAME.py with a class `Page` (see page.py). The
pages are listed here in the order the side bar shows them; the ids are the
contract other parts of the desktop use (`kite-settings network`).

Code that needs no screen (parsing wlr-randr and pactl, the keyboard layout
list, start-up entries, the search index, desktop.json) is kept apart from
the GTK code and tested in tests/shell/test_settings_*.py.
"""

PAGES = ("network", "vpn", "bluetooth", "printers", "display", "graphics", "sound", "notifications",
         "appearance", "accessibility", "battery", "storage", "keyboard", "touchpad", "datetime", "region", "users", "signin", "apps", "search", "backup", "drivers", "firmware", "troubleshoot", "about")
