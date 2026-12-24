"""Touch mode: on a computer with a touch screen, the touch screen works as
a touch screen ("touchscreen", the default) or as a laptop touchpad
("touchpad": one finger moves the pointer, a tap clicks, two fingers tap =
right click and slide = scroll, tap and slide = drag).

The choice is `touch_mode` in the [kite-shell] section of
~/.config/kite/shell.ini, written by `kite-shell-config set kite-shell
touch_mode touchscreen|touchpad`. kite-shell-config lists the compositor
plug-in kite-touchpad on a computer with a touch screen and hands it the mode
([kite-touchpad] mode): touchpad as above; touchscreen passes touches to the
apps and turns a long press (one finger held still for 500 ms) into a right
click, as in Windows. Without a touch screen it is not loaded and costs
nothing. A pen is not affected.

Nothing here runs by itself: the quick settings tile asks `available()` (one
read of /proc/bus/input/devices, kept) and `mode()` when it is shown.
"""
import subprocess

KEY = "touch_mode"
TOUCHSCREEN, TOUCHPAD = "touchscreen", "touchpad"
TITLE = "Touchpad mode"
TOOLTIP = ("Use the touch screen like a laptop touchpad: slide to move the pointer, tap to click, "
           "two fingers to scroll or right-click")
ICON = "input-touchpad-symbolic"

_available = None


def has_touch_screen(devices=None):
    """A touch screen is there (an input with INPUT_PROP_DIRECT that reports
    finger positions; tablet.touch_screens). DEVICES: parsed
    /proc/bus/input/devices, read when None."""
    from . import tablet
    try:
        return bool(tablet.touch_screens(tablet.devices_now() if devices is None else devices))
    except OSError:
        return False


def available():
    """Whether the Touch mode tile is shown. Read once: a touch screen is
    built in (one that is plugged in later shows up after the shell restarts)."""
    global _available
    if _available is None:
        _available = has_touch_screen()
    return _available


def normalise(value):
    return TOUCHPAD if str(value or "").strip().lower() == TOUCHPAD else TOUCHSCREEN


def mode(values=None):
    """"touchscreen" (anything else, or no choice) or "touchpad"."""
    if values is not None:
        return normalise(values.get(KEY))
    from . import shellconf
    return normalise(shellconf.get(KEY))


def is_touchpad(values=None):
    return available() and mode(values) == TOUCHPAD


def switch(new=None):
    """Choose NEW ("touchscreen", "touchpad"), or the other one when None;
    the shell.ini watch refreshes the tile."""
    if not available():
        return
    new = normalise(new) if new is not None else (TOUCHSCREEN if mode() == TOUCHPAD else TOUCHPAD)
    subprocess.Popen(["kite-shell-config", "set", "kite-shell", KEY, new],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
