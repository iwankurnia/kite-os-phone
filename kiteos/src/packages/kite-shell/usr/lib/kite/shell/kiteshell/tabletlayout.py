"""Tablet layout: the shell's look for a computer used as a tablet (owner,
2026-12-13: "learn from android tablet").

    desktop layout   the taskbar along the bottom with the tray, quick
                     settings and the clock at its right end (Windows 11)
    tablet layout    a status bar along the top (kiteshell/statusbar.py):
                     notification icons on the left, the date and time in the
                     middle, the tray and the status icons on the right; a
                     swipe down (or a tap) on its left or middle opens the
                     notification shade, on its right Quick settings, both
                     full screen (kiteshell/popup.py, shade mode); new
                     notifications drop in at the top centre
                     (kiteshell/notify.py); the taskbar keeps Start, Task view
                     and the apps

Which (owner, 2026-12-14: "3 switch toggle ... Desktop, Tablet and auto"):
the Layout tile in Quick settings works as Dark mode's: named after the
choice, a click switches to the other layout, its ">" opens a chooser of three.

    Desktop   the desktop layout, in tablet mode too
    Tablet    the tablet layout, out of tablet mode too
    Auto      tablet mode decides (kiteshell/tablet.py: the kernel's
              tablet-mode switch, or a tablet-like chassis with no keyboard)

The choice is kept as `[kite-shell] layout = desktop | tablet | auto` in
~/.config/kite/shell.ini (missing or anything else: auto), so it holds after
a sign-out; a change made there (kite-shell-config) is followed.

    from kiteshell import tabletlayout
    tabletlayout.active()            the tablet layout is in force
    tabletlayout.choice()            "desktop", "tablet" or "auto"
    tabletlayout.choose(word)        the chooser: in force at once, then saved
    tabletlayout.listeners           callables run (no arguments) when what is
                                     in force or the choice changes
    tabletlayout.set_auto(on)        tablet.py: tablet mode came or went
    tabletlayout.toggle()            the tile's click and `kite-shell-action
                                     tablet-layout`: the other layout than the
                                     one in force, kept

Costs nothing: no timer; the shell's one shell.ini watch (kiteshell/shellconf)
tells it about a change made elsewhere.
"""
import os

TITLE = "Layout"
TOOLTIP = "Desktop, tablet or automatic layout"
ICON = "input-tablet-symbolic"
KEY = "layout"
DESKTOP, TABLET, AUTO = "desktop", "tablet", "auto"
CHOICES = (DESKTOP, TABLET, AUTO)              # the switch's order
NAMES = {DESKTOP: "Desktop", TABLET: "Tablet", AUTO: "Auto"}
ICONS = {DESKTOP: "kite-layout-desktop-symbolic", TABLET: "kite-layout-tablet-symbolic",
         AUTO: "kite-layout-auto-symbolic"}
EXPLAIN = {DESKTOP: "Taskbar at the bottom, also in tablet mode",
           TABLET: "Status bar along the top, also with a keyboard",
           AUTO: "The tablet layout in tablet mode"}
SHELL_CONFIG = os.environ.get("KITE_SHELL_CONFIG_BIN", "kite-shell-config")

_auto = False           # tablet mode
_choice = None          # DESKTOP, TABLET or AUTO; None: not read from shell.ini yet
listeners = []


def parse(value):
    """shell.ini's word as a choice: anything unknown is Auto."""
    value = str(value or "").strip().lower()
    return value if value in CHOICES else AUTO


def wanted(auto, choice):
    """In force or not: the fixed choice, else tablet mode."""
    if choice == DESKTOP:
        return False
    if choice == TABLET:
        return True
    return bool(auto)


def label(choice):
    """The words under the switch."""
    return "%s layout" % NAMES[choice] if choice in (DESKTOP, TABLET) else "Auto layout"


def _load():
    global _choice
    if _choice is not None:
        return
    _choice = AUTO
    try:
        from . import shellconf
        _choice = parse(shellconf.values().get(KEY))
        shellconf.watch(_on_keys)
    except Exception as e:                      # no file, no Gio: Auto
        print("kiteshell.tabletlayout: %s: %s" % (type(e).__name__, e), flush=True)


def _on_keys(keys):
    """shell.ini changed: follow a choice made elsewhere."""
    if KEY not in keys:
        return
    from . import shellconf
    _set(parse(shellconf.values().get(KEY)))


def choice():
    _load()
    return _choice


def active():
    return wanted(_auto, choice())


def _notify():
    for fn in list(listeners):
        try:
            fn()
        except Exception as e:                  # one listener must not stop the rest
            print("kiteshell.tabletlayout: %s: %s" % (type(e).__name__, e), flush=True)


def _set(word):
    """Put WORD in force; True when the choice changed."""
    global _choice
    _load()
    word = parse(word)
    if word == _choice:
        return False
    _choice = word
    _notify()
    return True


def _save(word):
    try:
        from gi.repository import Gio, GLib
        try:
            Gio.Subprocess.new([SHELL_CONFIG, "set", "kite-shell", KEY, word],
                               Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_SILENCE)
        except GLib.Error as e:
            print("kiteshell.tabletlayout: %s" % e.message, flush=True)
    except ImportError:
        pass


def choose(word, save=True):
    """The chooser: WORD (desktop, tablet or auto) in force at once, then kept."""
    word = parse(word)
    if _set(word) and save:
        _save(word)


def set_auto(on):
    """Tablet mode came (ON) or went: it matters only on Auto."""
    global _auto
    on = bool(on)
    if on == _auto:
        return
    before = active()
    _auto = on
    if active() != before:
        _notify()


def toggle():
    """The other layout than the one in force, kept as a fixed choice."""
    choose(DESKTOP if active() else TABLET)


def reset(choice_word=AUTO):
    """Back to the start (tests): nothing read from or written to shell.ini."""
    global _auto, _choice
    _auto = False
    _choice = parse(choice_word)
    del listeners[:]
