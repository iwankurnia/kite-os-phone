"""What an idle computer does: the times and rules kite-powerd (the power
policy daemon, kiteshell/powerd.py and powerpolicy.py) follows. No GTK.

The times (seconds; 0 means never), as KiteOS 1.x had them in
xfce4-power-manager (inactivity-on-battery 30 min then hibernate,
inactivity-on-ac never, brightness-on-battery 120 s to 30 %):

    SLEEP_ON_BATTERY = 1800     sleep after 30 min idle on battery
    SLEEP_PLUGGED_IN = 0        never while plugged in
    DIM_ON_BATTERY   = 120      dim the screen to 30 % after 2 min on battery

They follow the power source, not the chosen power mode: Battery saver,
Balanced and Best performance on battery all sleep after 30 minutes, as 1.x
did. ~/.config/kite/idle.conf may set its own (same KEY=SECONDS lines as
LOCK_AFTER; Settings > Battery writes them).

"Sleep" is hibernation where logind says it works (CanHibernate: yes), as in
1.x; else suspend. Nothing happens while something holds it awake: a
logind inhibitor that blocks idle or sleep, or a media player that is
playing (MPRIS). A video in fullscreen or an app's Wayland idle inhibitor
keep the compositor from reporting idle at all, so kite-powerd never hears
of it.

The lock (LOCK_AFTER, default 600 s, 300 s in Battery saver and Balanced)
and the screen-off times per power source (SCREEN_OFF_ON_BATTERY,
SCREEN_OFF_PLUGGED_IN: the compositor's [idle] dpms_timeout for the source
in force; without them its one time stays) are read here too. The live
session (boot=live) never locks and never sleeps: nobody trying KiteOS from
the stick knows the live account's password, and an install left running
must not stop half-way.
"""
import os
import re

DEFAULTS = {"LOCK_AFTER": None, "SLEEP_ON_BATTERY": 1800, "SLEEP_PLUGGED_IN": 0, "DIM_ON_BATTERY": 120}
SCREEN_KEYS = ("SCREEN_OFF_ON_BATTERY", "SCREEN_OFF_PLUGGED_IN")     # None while idle.conf has none
LOCK_DEFAULT = 600
LOCK_SAVING = 300                       # Battery saver and Balanced
DIM_PERCENT = 30
_LINE = re.compile(r'^\s*([A-Z_]+)\s*=\s*"?([0-9]{1,6})"?\s*(#.*)?$')


def conf_path():
    return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"),
                        "kite", "idle.conf")


def read_conf(text):
    """KEY=NUMBER lines (the last one wins); anything else is ignored. The
    file is read, never run."""
    values = {}
    for line in text.splitlines():
        m = _LINE.match(line)
        if m and (m.group(1) in DEFAULTS or m.group(1) in SCREEN_KEYS):
            values[m.group(1)] = int(m.group(2))
    return values


def settings(path=None):
    out = dict(DEFAULTS)
    out.update(dict.fromkeys(SCREEN_KEYS))
    try:
        with open(path or conf_path(), encoding="utf-8", errors="replace") as f:
            out.update(read_conf(f.read()))
    except OSError:
        pass
    return out


def sleep_after(on_battery, conf):
    """Seconds of idleness before sleep for this power source (0 = never)."""
    return int(conf["SLEEP_ON_BATTERY"] if on_battery else conf["SLEEP_PLUGGED_IN"]) or 0


def should_sleep(fired_at, on_battery, conf, inhibited):
    """swayidle's timeout of FIRED_AT seconds went off: sleep now? The
    timeouts are fixed when the session starts, so one is registered for
    each source's time and this decides by the source in force now (a
    charger plugged in or out while idle counts)."""
    wanted = sleep_after(on_battery, conf)
    return bool(wanted) and wanted <= fired_at and not inhibited


def sleep_command(can_hibernate, can_suspend):
    if can_hibernate == "yes":
        return ["systemctl", "hibernate"]
    if can_suspend in ("yes", "challenge"):
        return ["systemctl", "suspend"]
    return None


def blocking(inhibitors):
    """INHIBITORS: logind's ListInhibitors rows (what, who, why, mode, uid,
    pid). True when one blocks idle or sleep."""
    for row in inhibitors:
        what, mode = row[0], row[3]
        if mode == "block" and any(w in ("idle", "sleep") for w in what.split(":")):
            return True
    return False


def dim_target(current, top, percent=DIM_PERCENT):
    """The raw brightness to dim to, or None when the screen is already at
    or below it."""
    target = max(1, int(round(top * percent / 100.0)))
    return target if current > target else None


def timeouts(conf):
    """The distinct sleep times swayidle must watch for (seconds, sorted)."""
    return sorted({t for t in (conf["SLEEP_ON_BATTERY"], conf["SLEEP_PLUGGED_IN"]) if t and t > 0})


def power_source(on_battery_upower, supplies=None):
    """On battery? UPower's OnBattery when it answered; else the sysfs power
    supplies [(type, online)]: a battery and no mains online."""
    if on_battery_upower is not None:
        return bool(on_battery_upower)
    supplies = supplies or []
    has_battery = any(t == "Battery" for t, _ in supplies)
    mains = any((t == "Mains" or t.startswith("USB")) and online for t, online in supplies)
    if has_battery:
        return not mains
    return False


def lock_after(conf, power_state=None):
    """Seconds before the screen locks (0 never): idle.conf's LOCK_AFTER, or
    300 in Battery saver and Balanced (/run/kite/power: saving, balanced),
    600 otherwise."""
    if conf.get("LOCK_AFTER") is not None:
        return max(0, int(conf["LOCK_AFTER"]))
    return LOCK_SAVING if power_state in ("saving", "balanced") else LOCK_DEFAULT


def screen_off_for(on_battery, times):
    """The compositor's dpms_timeout (-1 never) for the power source in
    force, or None when idle.conf keeps no time per source. TIMES:
    {"SCREEN_OFF_ON_BATTERY", "SCREEN_OFF_PLUGGED_IN"}: seconds, 0 never, or None."""
    battery, plugged = times.get("SCREEN_OFF_ON_BATTERY"), times.get("SCREEN_OFF_PLUGGED_IN")
    if battery is None and plugged is None:
        return None
    value = battery if on_battery else plugged
    if value is None:
        return None
    return int(value) if int(value) > 0 else -1


def is_live(cmdline):
    """The live session: boot=live on the kernel's command line (as
    kite-shell-config reads it)."""
    return " boot=live " in " %s " % (cmdline or "").replace("\n", " ")


def read_cmdline(path=None):
    try:
        with open(path or os.environ.get("KITE_CMDLINE", "/proc/cmdline")) as f:
            return f.read()
    except OSError:
        return ""


def read_power_state(path=None):
    """/run/kite/power: saving, balanced, ac, full, or "" when unknown."""
    try:
        with open(path or os.environ.get("KITE_POWER_STATE", "/run/kite/power")) as f:
            return f.read().strip()
    except OSError:
        return ""


def compositor_id(env=None):
    """Which compositor this is: its socket's path, inode and change time, or
    "" without one. A new session's compositor makes a new socket, so a guard
    can tell its own session's compositor from the next one's."""
    env = os.environ if env is None else env
    display = env.get("WAYLAND_DISPLAY")
    if not display:
        return ""
    path = display if display.startswith("/") else os.path.join(env.get("XDG_RUNTIME_DIR") or "/tmp", display)
    try:
        st = os.stat(path)
    except OSError:
        return ""
    return "%s:%d:%d" % (path, st.st_ino, int(st.st_ctime))


def compositor_there(env=None):
    """Is the compositor still running? libwayland leaves the socket file
    behind when the compositor crashes, but its lock file is held only while
    it lives."""
    env = os.environ if env is None else env
    display = env.get("WAYLAND_DISPLAY")
    if not display:
        return True
    sock = display if display.startswith("/") else os.path.join(env.get("XDG_RUNTIME_DIR") or "/tmp", display)
    if not os.path.exists(sock):
        return False
    try:
        import fcntl
        fd = os.open(sock + ".lock", os.O_RDONLY)
    except OSError:
        return True
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False                                # nobody holds it
    except OSError:
        return True
    finally:
        os.close(fd)


def undim_file(path=None):
    """Put back a brightness the idle dim lowered ("folder before target" in
    $XDG_RUNTIME_DIR/kite-idle-dim), unless someone changed it since, and
    remove the file. For kite-powerd's guard when it gives up (no GLib here).
    True when the brightness was put back."""
    path = path or os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp", "kite-idle-dim")
    try:
        with open(path) as f:
            folder, before, target = f.read().split()
        os.unlink(path)
        before, target = int(before), int(target)
    except (OSError, ValueError):
        return False
    try:
        with open(os.path.join(folder, "brightness")) as f:
            now = int(f.read().strip())
    except (OSError, ValueError):
        return False
    if now != target:
        return False
    try:
        with open(os.path.join(folder, "brightness"), "w") as f:
            f.write("%d\n" % before)
        return True
    except OSError:
        pass
    import subprocess
    try:
        return subprocess.run(["brightnessctl", "-q", "-c", "backlight", "-d", os.path.basename(folder),
                               "set", str(before)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=5).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False
