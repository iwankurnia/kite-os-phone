"""Mobile hotspot and flight mode for Settings > Network. No GTK and no
NetworkManager here, so all of it is tested without either (the libnm side
is nmconn.hotspot_connection(); turning it on and off is the shell's
kiteshell.hotspot.Controller, which quick settings uses too).

    default_name("kite-laptop")       -> "kite-laptop" (a name people can find)
    new_password()                    -> 12 easy-to-read letters and digits
    check_hotspot(form)               -> "" or what is wrong, in plain words
    BANDS                             -> the band choices of the form
    flight_mode()                     -> True, False, or None when the shell has not said
    set_flight_mode(on)               -> (ok, why): through the shell's action

Flight mode belongs to the shell (it switches Wi-Fi, Bluetooth and mobile
broadband off together and remembers what was on): Settings asks it with
`kite-shell-action flight-mode on|off` and reads the state the shell keeps
with `kite-shell-config get kite-shell flight_mode`.
"""
import os

from kiteshell.hotspot import (BANDS, CONN_ID, PASSWORD_LETTERS, band_words,  # noqa: F401
                               default_name, new_password)

from . import util

HOTSPOT_ID = CONN_ID                # the NetworkManager connection's name ("KiteOS hotspot")


def check_hotspot(form):
    """"" when the hotspot's name and password can be used."""
    name = form.get("ssid") or ""
    if not name.strip():
        return "Give the hotspot a name."
    if len(name.encode("utf-8")) > 32:
        return "The name is too long: Wi-Fi allows 32 letters at most."
    password = form.get("password") or ""
    if len(password) < 8:
        return "The password needs at least 8 characters."
    if len(password) > 63:
        return "The password can be 63 characters at most."
    if any(ord(c) < 32 or ord(c) > 126 for c in password):
        return "Use letters, digits and ordinary signs in the password (no accented letters)."
    if (form.get("band") or "") not in [""] + [b for b, _label in BANDS]:
        return "Choose a band."
    return ""


# ------------------------------------------------------------------ flight mode --
def action_program():
    return os.environ.get("KITE_SHELL_ACTION") or "kite-shell-action"


def flight_mode():
    """True when the shell says flight mode is on, False when off, None when
    it has never said (an older shell, or none)."""
    value = util.wf_get("kite-shell", "flight_mode")
    if value is None or not value.strip():
        return None
    return value.strip().lower() in ("on", "true", "1", "yes")


def set_flight_mode(on):
    """Ask the shell to switch flight mode on or off: (True, "") or
    (False, why). Blocking: call it off the main loop."""
    rc, _out = util.run([action_program(), "flight-mode", "on" if on else "off"], timeout=10)
    if rc == 0:
        return True, ""
    if rc == 127:
        return False, "the desktop's shell cannot be reached"
    return False, "the desktop's shell did not take it (is it running?)"


def shell_ini():
    """The file the shell keeps its choices in (flight_mode among them);
    the page watches it while it is on screen."""
    return os.path.join(util.config_dir(), "shell.ini")
