"""The phone itself: when it sleeps, what wakes it, the screen's touch panel, the
battery's level. Files in /sys, which the package's rules open to the owner of
the phone (group "video", as the brightness is); no root process."""
import fcntl
import os
import re
import time

SYS = os.environ.get("KITE_SYS", "/sys")
COUNT = "/power/wakeup_count"
CLOCK = os.environ.get("KITE_RTC", "")
WAKES = os.environ.get("KITE_WAKES", "/run/kite-wakes")
TIMESYNC = os.environ.get("KITE_TIMESYNC", "/run/systemd/timesync")

# Names of wake-up sources and interrupts -> what the pages call them. First
# match wins. From the drivers in this repository (chips/, socs/) and mainline's.
WHY = (("modem", r"modem|sipc|cp($|[^a-z])|mcu.?ipc|shmem|usim"),
       ("power key", r"power.?key|pwr.?on|gpio.?keys|pwrkey|volume|acpi button|pnp0c0c|lnxpwrbn"),
       ("alarm clock", r"rtc|alarm"),
       ("charger", r"charg|s2mu|fuel|usb|typec|muic|otg|vbus|battery|bat$|ac$"),
       ("network", r"wlan|wifi|scsc|mx.?450|bt|bluetooth|hci|net"))


def read(path):
    try:
        with open(SYS + path) as f:
            return f.read().strip()
    except (OSError, UnicodeDecodeError):
        return None


def write(path, text):
    try:
        with open(SYS + path, "w") as f:
            f.write(text)
        return True
    except OSError:
        return False


def boot_clock():
    return time.clock_gettime(time.CLOCK_BOOTTIME)


def asleep_so_far():
    """Seconds the phone has slept since it started."""
    return time.clock_gettime(time.CLOCK_BOOTTIME) - time.clock_gettime(time.CLOCK_MONOTONIC)


# -------------------------------------------------------------- wake-ups --
def can_count():
    """Can a call that comes while the phone falls asleep stop the sleep?"""
    return os.access(SYS + COUNT, os.R_OK | os.W_OK)


def read_count():
    """The number of wake-up events so far. Blocks while one is being dealt
    with (a driver holds the phone awake), so never on the main loop."""
    return read(COUNT)


def write_count(count):
    """Tell the kernel that everything up to COUNT is dealt with. False: another
    event has come since, do not sleep. True: from here to the moment the
    phone is asleep the kernel gives up as soon as one comes."""
    return bool(count) and write(COUNT, count)


def rtc():
    if CLOCK:
        return CLOCK
    names = [n for n in os.listdir(SYS + "/class/rtc") if n.startswith("rtc")] if os.path.isdir(SYS + "/class/rtc") else []
    for name in sorted(names, key=lambda n: (read("/class/rtc/%s/hctosys" % n) != "1", n)):
        if read("/class/rtc/%s/wakealarm" % name) is not None:
            return name
    return None


def first_of_all(when, now=None):
    """Several people may have accounts on the phone, and a kite-powerd each, but there is one clock chip: each writes
    down here when it wants to be awake. -> the first of WHEN and what the others wrote, while they live and it is still to
    come: a time that is over, of somebody who has not looked since, would wake the phone two seconds after each time it slept."""
    now = time.time() if now is None else now
    own, wanted = str(os.getuid()), [when]
    if when is None:
        try:
            os.unlink(os.path.join(WAKES, own))
        except OSError:
            pass
    else:
        with open(os.path.join(WAKES, own), "w", encoding="ascii") as f:
            f.write("%d %d\n" % (os.getpid(), when))
            os.fchmod(f.fileno(), 0o644)
    for name in os.listdir(WAKES):
        if not name.isdigit() or name == own:
            continue
        try:
            with open(os.path.join(WAKES, name), encoding="ascii") as f:
                pid, other = map(int, f.read().split())
        except (OSError, ValueError):
            continue
        if other > now and os.path.isdir("/proc/%d" % pid):
            wanted.append(other)
    return min((w for w in wanted if w is not None), default=None)


def set_alarm(when, now=None):
    """Wake the phone at unix time WHEN (None: not for us), or before it for somebody else with an account. True when
    the clock chip holds it."""
    try:
        with open(os.path.join(WAKES, ".lock"), "a", encoding="ascii") as lock:
            try:
                os.fchmod(lock.fileno(), 0o664)
            except OSError:
                pass                    # somebody else's
            fcntl.flock(lock, fcntl.LOCK_EX)
            return _set_alarm(first_of_all(when, now), now)
    except OSError:                     # no such folder, or no room in it: only ours
        return _set_alarm(when, now)


def _set_alarm(when, now):
    """In seconds from now, so that it does not matter how the clock chip is set."""
    name = rtc()
    if name is None:
        return when is None
    path = "/class/rtc/%s/wakealarm" % name
    write(path, "0")
    if when is None:
        return True
    left = max(2, int(round(when - (time.time() if now is None else now))))
    return write(path, "+%d" % left) and bool(read(path))


def sources():
    """{name: how often it held or woke the phone} of all wake-up sources."""
    out, folder = {}, SYS + "/class/wakeup"
    try:
        names = os.listdir(folder)
    except OSError:
        return out
    for entry in names:
        base = "/class/wakeup/" + entry
        name, count = read(base + "/name"), read(base + "/event_count")
        if name and count and count.isdigit():
            out[name] = out.get(name, 0) + int(count)
    return out


def classify(names):
    text = " ".join(names).lower()
    for why, pattern in WHY:
        if re.search(r"(^|[^a-z])(%s)" % pattern, text):
            return why
    return "unknown"


def wake_reason(before, after):
    """(why, the names it was told from): the interrupt the kernel remembers
    first, then the sources that counted up."""
    names = []
    irq = read("/power/pm_wakeup_irq")
    if irq and irq.isdigit():
        names.append("%s %s" % (read("/kernel/irq/%s/actions" % irq) or "", read("/kernel/irq/%s/name" % irq) or ""))
        why = classify(names)
        if why != "unknown":
            return why, names[0].strip()
    names += [n for n, count in after.items() if count > before.get(n, 0)]
    return classify(names), ", ".join(n.strip() for n in names)


def last_failure():
    """What refused the last sleep, as the kernel noted it."""
    base = "/power/suspend_stats/"
    return " ".join(filter(None, (read(base + "last_failed_dev"), read(base + "last_failed_step"))))


# ----------------------------------------------------------------- clock --
def _watch_clock(fd):
    os.timerfd_settime(fd, flags=os.TFD_TIMER_ABSTIME | os.TFD_TIMER_CANCEL_ON_SET, initial=8e9)      # the year 2223


def clock_changes():
    """A file that can be read once somebody has set the clock, or None. Nothing
    runs for it."""
    try:
        fd = os.timerfd_create(time.CLOCK_REALTIME, flags=os.TFD_NONBLOCK | os.TFD_CLOEXEC)
        _watch_clock(fd)
        return fd
    except (OSError, AttributeError):
        return None


def wall_offset():
    """What the clock on the wall says more than the time since the start, sleep included: another figure
    only when somebody has set the clock (the file above can be read after each sleep as well)."""
    return time.time() - time.clock_gettime(time.CLOCK_BOOTTIME)


def clock_unsure():
    """Has the network not said yet what time it is? (systemd-timesyncd makes the file)"""
    return os.path.isdir(TIMESYNC) and not os.path.exists(TIMESYNC + "/synchronized")


def clock_was_set(fd):
    try:
        os.read(fd, 8)
        return False
    except BlockingIOError:
        return False
    except OSError:                     # ECANCELED
        _watch_clock(fd)
        return True


# --------------------------------------------------------- touch, battery --
def touch_panels():
    """Input devices one touches where the picture is (INPUT_PROP_DIRECT): the
    touch screen and its pen."""
    out, folder = [], SYS + "/class/input"
    try:
        names = os.listdir(folder)
    except OSError:
        return out
    for name in names:
        if name.startswith("input") and int((read("/class/input/%s/properties" % name) or "0").split()[-1], 16) & 2:
            out.append(name)
    return out


def set_touch(on):
    """A touch screen that nobody can see goes on scanning unless told not to."""
    for name in touch_panels():
        path = "/class/input/%s/inhibited" % name
        if read(path) != ("0" if on else "1"):
            write(path, "0" if on else "1")


def _battery():
    folder = SYS + "/class/power_supply"
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return None
    for name in names:
        base = "/class/power_supply/" + name
        if read(base + "/type") == "Battery" and read(base + "/scope") != "Device":
            return base
    return None


def battery():
    """(percent or None, joules when full or None, charging)."""
    base = _battery()
    if base is None:
        return None, None, False
    percent, full = None, None
    volts = read(base + "/voltage_min_design") or read(base + "/voltage_now") or "3850000"
    for name, scale in (("energy", 3600e-6), ("charge", 3600e-12 * (int(volts) if volts.isdigit() else 3850000))):
        now, top = read(base + "/%s_now" % name), read(base + "/%s_full" % name)
        if now and top and now.isdigit() and top.isdigit() and int(top) > 0:
            percent, full = 100.0 * int(now) / int(top), int(top) * scale
            break
    capacity = read(base + "/capacity")
    if capacity and capacity.isdigit() and (percent is None or abs(percent - int(capacity)) > 5):
        percent = float(capacity)
    return percent, full, read(base + "/status") in ("Charging", "Full", "Not charging")


def cpu_seconds():
    """Processor time of everything since the start (the root control group)."""
    from . import cgroups
    m = re.search(r"^usage_usec (\d+)", cgroups.read(cgroups.ROOT + "/cpu.stat"), re.M)
    return int(m.group(1)) / 1e6 if m else 0.0
