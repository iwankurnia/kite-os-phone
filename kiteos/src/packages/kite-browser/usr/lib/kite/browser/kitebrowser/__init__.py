"""KiteOS's browser: WebKitGTK with an interface for a phone.

    address.py   what was typed, what is shown, what is taken out of a link
    memory.py    which tab gives way, and when
    store.py     history, bookmarks, what each site may do, open tabs
    filters.py   the ad-blocking lists: fetched, checked, compiled
    ime.py       when the on-screen keyboard opens
    engine.py    WebKit set up safely; a tab; no widgets of ours
    ui*.py       the screens (kitemobile)

docs/BROWSER.md says why it is built this way.
"""
import os

SHARE = os.environ.get("KITE_BROWSER_SHARE", "/usr/share/kite/browser")
LIB = os.environ.get("KITE_BROWSER_LIB", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
