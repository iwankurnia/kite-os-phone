"""Putting something into the window that had the focus before a shell
pop-up took the keyboard (the clipboard history, the emoji picker).

    insert.when_focus_returns(fn)     after the pop-up's surface is gone and
                                      the compositor has given the keyboard
                                      back to the window: FN()
    insert.paste()                    Ctrl+V, or Ctrl+Shift+V in a terminal
    insert.type_text("😀")            the characters, without the clipboard

Which paste keys: terminals take Ctrl+Shift+V (Ctrl+V is a control
character there), every other app Ctrl+V. The window is known by its app id
in the compositor's list (wf.views(): the most recently focused app window,
a shell surface is never in that list).

How characters are typed (owner's brief, 2026-12-19: "without losing the
user's clipboard if possible"): while the on-screen keyboard runs, kite-osk
holds the input method (Wayfire's input-method-v1 lets one client hold it),
so it is asked to commit the text (oskmodel.type_path: a file it watches);
it commits into the text field, or types it as keys where there is no field.
Otherwise the shell types it with a virtual keyboard of its own
(kiteshell/vkbd.py), one key per code point, as wtype does. Both work in
every app that takes typed keys, the clipboard stays untouched, and no
input method has to be bound and released again.

Costs: nothing while unused. One pick: a Wayland round trip on GTK's
connection, one IPC call to the compositor, and a short-lived connection
for the keys.
"""
import os
import time

SETTLE_MS = 40              # after the round trip: the window has had its keyboard enter
TYPE_FRESH_S = 2.0          # kite-osk ignores an older request (oskmodel.type_path)

# App ids (lower case) of terminals: Ctrl+Shift+V pastes there.
TERMINALS = frozenset((
    "org.kiteos.terminal", "kite-terminal", "org.gnome.terminal", "gnome-terminal", "gnome-terminal-server",
    "org.gnome.console", "kgx", "org.gnome.ptyxis", "ptyxis", "xfce4-terminal", "org.xfce.terminal",
    "foot", "footclient", "kitty", "alacritty", "org.alacritty.alacritty", "org.wezfurlong.wezterm",
    "wezterm", "konsole", "org.kde.konsole", "terminator", "tilix", "com.gexperts.tilix", "lxterminal",
    "qterminal", "sakura", "terminology", "mate-terminal", "io.elementary.terminal", "guake", "tilda",
    "com.mitchellh.ghostty", "ghostty", "com.raggesilver.blackbox", "blackbox", "xterm", "uxterm",
    "urxvt", "rxvt", "st", "st-256color", "cool-retro-term", "deepin-terminal",
))


def log(text):
    print("kiteshell.insert: %s" % text, flush=True)


def is_terminal(app_id):
    return (app_id or "").strip().lower() in TERMINALS


def paste_keys(app_id):
    """The paste keys for the app with APP_ID, as words: "ctrl+shift+v" in a
    terminal, else "ctrl+v"."""
    return "ctrl+shift+v" if is_terminal(app_id) else "ctrl+v"


def focused_app_id():
    """The app id of the window that has (or last had) the focus, or None."""
    try:
        from . import wf
        views = wf.views() or []
    except Exception:
        return None
    return (views[0].get("app-id") or None) if views else None


def when_focus_returns(fn, settle_ms=SETTLE_MS):
    """Call FN once the shell's pop-up (already hidden) is gone from the
    compositor and the window under it has the keyboard again: a round trip
    on GTK's own connection makes sure the compositor has handled the unmap
    (Wayfire gives the focus back there and then), and a short wait lets the
    window take its keyboard-enter before the keys arrive."""
    from gi.repository import Gdk, GLib
    display = Gdk.Display.get_default()
    if display is not None:
        display.flush()
        display.sync()

    def go():
        try:
            fn()
        except Exception as e:                 # a pick must never take the shell down
            log("%s: %s" % (type(e).__name__, e))
        return GLib.SOURCE_REMOVE
    GLib.timeout_add(max(0, int(settle_ms)), go)


def paste(app_id=None):
    """Send the paste keys for APP_ID (default: the focused window's)."""
    from . import oskwl, vkbd
    if app_id is None:
        app_id = focused_app_id()
    try:
        with vkbd.VirtualKeyboard() as keys:
            keys.paste(shift=is_terminal(app_id))
        return True
    except oskwl.Unavailable as e:
        log("cannot paste: %s" % e)
        return False


def osk_running():
    try:
        from . import osk
        runner = getattr(osk, "_runner", None)
        return runner is not None and runner.running()
    except Exception:
        return False


def type_request(text, now=None):
    """What goes into kite-osk's request file for TEXT: the time, then the text."""
    return "%.3f\n%s" % (time.time() if now is None else now, text)


def ask_osk(text, env=None):
    """Hand TEXT to kite-osk (oskmodel.type_path, written whole and renamed
    into place). False when the file cannot be written."""
    from . import oskmodel
    path = oskmodel.type_path(env or os.environ)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            f.write(type_request(text))
        os.replace(path + ".tmp", path)
        return True
    except OSError as e:
        log("kite-osk: %s" % e)
        return False


def type_text(text):
    """Type TEXT into the focused window without the clipboard. True when it
    was sent."""
    if not text:
        return False
    if osk_running() and ask_osk(text):
        return True
    from . import oskwl, vkbd
    try:
        with vkbd.VirtualKeyboard() as keys:
            keys.type_text(text)
        return True
    except oskwl.Unavailable as e:
        log("cannot type: %s" % e)
        return False
