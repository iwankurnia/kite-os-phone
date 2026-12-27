"""Sticky keys and slow keys (Settings > Accessibility), without GTK.

The compositor's kite-a11y-keys plug-in does the work (compositor/kite-wayfire);
Settings only talks to it through kite-shell-config:

    kite-shell-config plugin on|off kite-a11y-keys      loaded while one of
                                                    sticky, slow, shortcut_sticky is on
    kite-shell-config set kite-a11y-keys sticky true|false
    kite-shell-config set kite-a11y-keys slow true|false
    kite-shell-config set kite-a11y-keys slow_delay MS  (100 to 1000 here; 300)
    kite-shell-config set kite-a11y-keys shortcut_sticky true|false
                                                    (Shift five times; true)
    kite-shell-config set kite-a11y-keys off_on_two_keys true|false
                                                    (two keys together: off; true)
    kite-shell-config set kite-a11y-keys sound true|false   (ticks; true)

The plug-in is loaded only while sticky keys, slow keys or the Shift-five-
times shortcut is on (the shortcut must be listening to turn sticky keys on),
so with all three off it costs nothing. kite-shell-config has it in its
default plug-in list (DEFAULT_PLUGINS) when it is installed, so on a fresh
account Shift five times works, as in Windows; switched off here it stays off. With the plug-in off, those three
read as off, whatever shell.ini still says. The two-keys and sound options
only matter while sticky keys are on.
"""
import glob
import os

from . import util

PLUGIN = "kite-a11y-keys"
DELAY_MIN, DELAY_MAX, DELAY_DEFAULT = 100, 1000, 300
DEFAULTS = {"sticky": False, "slow": False, "slow_delay": DELAY_DEFAULT, "shortcut_sticky": True,
            "off_on_two_keys": True, "sound": True}
SWITCHES = ("sticky", "slow", "shortcut_sticky", "off_on_two_keys", "sound")
LOADERS = ("sticky", "slow", "shortcut_sticky")     # the plug-in is loaded while one of these is on


def installed():
    """True when the compositor has the plug-in (as the follow-focus and
    magnifier switches check theirs)."""
    pattern = os.environ.get("KITE_WAYFIRE_PLUGINS", "/usr/lib/*/wayfire")
    return any(os.path.isfile(os.path.join(d, "lib%s.so" % PLUGIN)) for d in glob.glob(pattern))


def clamp_delay(ms):
    try:
        ms = int(round(float(ms)))
    except (TypeError, ValueError):
        return DELAY_DEFAULT
    return max(DELAY_MIN, min(DELAY_MAX, ms))


def _bool(text, default):
    if text is None:
        return default
    return text.strip().lower() in ("true", "1", "yes", "on")


def read_state():
    """{"installed", "on" (the plug-in loaded), "sticky", "slow", "slow_delay",
    "shortcut_sticky", "off_on_two_keys", "sound"}: what the page shows. Runs
    kite-shell-config: call it off the main loop."""
    state = dict(DEFAULTS, installed=installed(), on=False)
    if not state["installed"]:
        return state
    rc, out = util.run([util.shell_config(), "plugin", "list"])
    state["on"] = rc == 0 and PLUGIN in out.split()
    values = util.wf_read(*[(PLUGIN, key) for key in SWITCHES + ("slow_delay",)])
    for key in SWITCHES:
        state[key] = _bool(values[PLUGIN, key], DEFAULTS[key])
    state["slow_delay"] = clamp_delay(values[PLUGIN, "slow_delay"])
    if not state["on"]:
        for key in LOADERS:
            state[key] = False
    return state


def commands(state, option, value):
    """The kite-shell-config calls (argv lists, without the program) that make
    OPTION (one of SWITCHES, or "slow_delay") VALUE, given the page's STATE:
    the option first, then the plug-in on when one of LOADERS has just come
    on, off when all three are now off. Loading the plug-in also writes
    sticky and slow keys as off unless one is the option itself, so an old
    choice left in shell.ini does not come back unseen."""
    if option == "slow_delay":
        return [["set", PLUGIN, "slow_delay", str(clamp_delay(value))]]
    text = "true" if value else "false"
    calls = [["set", PLUGIN, option, text]]
    if option not in LOADERS:
        return calls
    others = [key for key in LOADERS if key != option]
    wanted = bool(value) or any(state.get(key) for key in others)
    if wanted and not state.get("on"):
        for key in ("sticky", "slow"):
            if key != option and not state.get(key):
                calls.append(["set", PLUGIN, key, "false"])
        calls.append(["plugin", "on", PLUGIN])
    elif not wanted and state.get("on"):
        calls.append(["plugin", "off", PLUGIN])
    return calls


def apply(state, option, value):
    """Run commands() and return the new state (STATE is not changed). Runs
    kite-shell-config: call it off the main loop."""
    new = dict(state)
    ok = True
    for argv in commands(state, option, value):
        ok = util.run([util.shell_config()] + argv)[0] == 0 and ok
        if argv[0] == "plugin":
            new["on"] = argv[1] == "on"
    new[option] = clamp_delay(value) if option == "slow_delay" else bool(value)
    new["ok"] = ok
    return new
