"""Helpers the Settings pages share. Nothing here needs GTK.

Paths are worked out when a function is called, not when the module is
loaded, so tests can point them elsewhere through the environment.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

_UI = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))), "ui")
if _UI not in sys.path:
    sys.path.append(_UI)

import kitetime  # noqa: E402, F401  (util.kitetime: the clock of 12 or 24 hours for the pages)


def config_dir():
    """~/.config/kite: where the desktop keeps this account's choices."""
    return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "kite")


def which(name):
    return shutil.which(name)


def run(argv, timeout=15, env=None, errors=False):
    """(exit status, output) of a command; (127, "") when it cannot be run.
    ERRORS: with what it says on its error output. The output is decoded as UTF-8, a broken byte replaced, never raised."""
    try:
        r = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT if errors else subprocess.DEVNULL, timeout=timeout, env=env)
        return r.returncode, r.stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return 127, ""


def read_text(path, default=""):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return default


def write_atomic(path, text):
    """Whole file or nothing: written beside the file, then renamed over it."""
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".kite-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


# ------------------------------------------------------------ desktop.json --
def desktop_path():
    return os.path.join(config_dir(), "desktop.json")


def read_desktop():
    """What the shell draws (wallpaper, removable drives ...), {} when unset."""
    try:
        with open(desktop_path(), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_desktop(**changes):
    """Merge CHANGES into desktop.json (a value of None removes the key) and
    rename the whole file into place; the shell watches it."""
    data = read_desktop()
    for key, value in changes.items():
        if value is None:
            data.pop(key, None)
        else:
            data[key] = value
    write_atomic(desktop_path(), json.dumps(data, indent=2, sort_keys=True) + "\n")
    return data


# --------------------------------------------------- KEY=VALUE files (sh) --
def read_conf(path):
    """A shell-style settings file as {KEY: value}; quotes are dropped."""
    out = {}
    for line in read_text(path).splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.split(" #", 1)[0].strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        out[key.strip()] = value
    return out


def write_conf(path, **changes):
    """Set KEY=value lines in a shell-style file; comments and the other
    lines stay as they are."""
    lines, seen = [], set()
    for line in read_text(path).splitlines():
        key = line.split("=", 1)[0].strip() if "=" in line and not line.lstrip().startswith("#") else None
        if key in changes:
            if key not in seen:
                lines.append("%s=%s" % (key, changes[key]))
                seen.add(key)
            continue
        lines.append(line)
    for key, value in changes.items():
        if key not in seen:
            lines.append("%s=%s" % (key, value))
    write_atomic(path, "\n".join(lines) + "\n")


def idle_path():
    return os.path.join(config_dir(), "idle.conf")


def lock_after(default=300):
    """Seconds without input before the screen locks; 0 is never."""
    try:
        return max(0, int(read_conf(idle_path()).get("LOCK_AFTER", default)))
    except ValueError:
        return default


def set_lock_after(seconds):
    write_conf(idle_path(), LOCK_AFTER=int(seconds))


# ------------------------------------------------- the compositor's settings --
def shell_config():
    return os.environ.get("KITE_SHELL_CONFIG") or "kite-shell-config"


def wf_get(section, key, default=None):
    """The compositor setting in force (kite-shell-config get)."""
    rc, out = run([shell_config(), "get", section, key])
    return out.strip() if rc == 0 else default


def wf_read(*pairs):
    """{(section, key): value in force, or None} for several settings at once:
    each question to kite-shell-config starts a program (a page of fourteen
    settings took over a second to fill in)."""
    if len(pairs) == 1:
        return {pairs[0]: wf_get(*pairs[0])}
    rc, out = run([shell_config(), "get"] + [word for pair in pairs for word in pair])
    try:
        values = json.loads(out) if rc == 0 else []
    except ValueError:
        values = []
    if not isinstance(values, list) or len(values) != len(pairs):
        values = [None] * len(pairs)
    return dict(zip(pairs, values))


def truthy(value, default=False):
    """A setting's words as on or off; DEFAULT when it is not set."""
    if value is None:
        return default
    return value.strip().lower() in ("true", "1", "yes", "on")


def bus_error(error):
    """What a service answered, without D-Bus's own prefix."""
    text = getattr(error, "message", None) or str(error)
    return re.sub(r"^GDBus\.Error:[^\s:]+:\s*", "", text).strip().rstrip(".")


def wf_set(section, key, value):
    """Choose a compositor setting; Wayfire applies it at once."""
    return run([shell_config(), "set", section, key, str(value)])[0] == 0


def wf_unset(section, key):
    return run([shell_config(), "unset", section, key])[0] == 0


def wf_bool(section, key, default=False):
    return truthy(wf_get(section, key), default)


def wf_keys(style=None):
    """The window keys in use ("chromebook" or "standard"); with STYLE
    ("chromebook", "standard" or "auto") choose them first."""
    rc, out = run([shell_config(), "keys"] + ([style] if style else []))
    return out.strip().rsplit(" ", 1)[-1] if rc == 0 and out.strip() else None


def keys_chosen():
    """The saved choice of window keys: "chromebook", "standard" or "auto"."""
    saved = read_text(os.path.join(config_dir(), "keys")).strip()
    return saved if saved in ("chromebook", "standard") else "auto"


def power_daemon_call(method):
    """Call METHOD (no arguments) on kite-powerd (org.kiteos.Power1); True
    when it answered. Never starts anything."""
    try:
        from gi.repository import Gio
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        bus.call_sync("org.kiteos.Power1", "/org/kiteos/Power1", "org.kiteos.Power1", method, None, None,
                      Gio.DBusCallFlags.NO_AUTO_START, 3000, None)
        return True
    except Exception:
        return False


def restart_idle():
    """Make new times from idle.conf count now. kite-powerd reads idle.conf
    again by itself when it changes (a file monitor); this asks it to at once.
    In a session that began before kite-powerd came (the old swayidle still
    runs there until the next sign-in), it ends that watcher and starts
    kite-powerd in its place. Nothing is started outside a KiteOS session."""
    if not os.environ.get("WAYLAND_DISPLAY"):
        return False
    if power_daemon_call("Reload"):
        return True
    helper = os.environ.get("KITE_POWERD", "/usr/lib/kite/shell/kite-powerd")
    if not os.access(helper, os.X_OK):
        return False
    # the old kite-idle-guard leaves a swayidle ended by SIGTERM alone and exits
    run(["pkill", "-u", str(os.getuid()), "-x", "swayidle"], timeout=5)
    # setsid -f: the daemon is nobody's child here, so it outlives Settings
    # and nothing waits to reap it. It is a part of the desktop, not of
    # Settings: kite-run-app --desktop takes it out of Settings' app scope
    # and gives it the desktop's out-of-memory score (0, not Settings' 200),
    # else a shell line does the score at least.
    run_app = os.environ.get("KITE_RUN_APP", "/usr/lib/kite/shell/kite-run-app")
    if os.access(run_app, os.X_OK):
        cmd = [run_app, "--desktop", "--id", os.path.basename(helper), "--", helper]
    else:
        cmd = ["sh", "-c", 'echo 0 2>/dev/null >/proc/self/oom_score_adj; exec "$0"', helper]
    # Not run(): its output pipe would be held open by the daemon, and
    # waiting for it to close would only end with the time limit.
    try:
        return subprocess.run(["setsid", "-f"] + cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=5).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def display_off_path():
    return os.path.join(config_dir(), "display-off.json")


def read_display_off():
    """{output name: the mode it had before Settings switched it off}."""
    try:
        with open(display_off_path(), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_display_off(data):
    write_atomic(display_off_path(), json.dumps(data, indent=2, sort_keys=True) + "\n")


# ---------------------------------------------- where a second screen is --
def places_path():
    return os.path.join(config_dir(), "screen-places.json")


def read_places():
    """{which screen (randr.screen_id): the side it is on}, the last chosen last."""
    try:
        with open(places_path(), encoding="utf-8") as f:
            data = json.load(f)
        return {k: v for k, v in data.items() if v in ("right", "left", "above", "below")}
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


def write_places(data, most=40):
    write_atomic(places_path(), json.dumps(dict(list(data.items())[-most:]), indent=2) + "\n")
