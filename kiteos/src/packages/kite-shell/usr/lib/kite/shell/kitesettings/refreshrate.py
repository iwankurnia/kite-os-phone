"""A fast built-in screen at 60 Hz in Battery saver. No GTK here.

A built-in screen faster than 65 Hz (120 Hz laptop panels) uses noticeably
more power than at 60 Hz. While /run/kite/power says "saving", such a screen
is set to the highest rate it has between 48 and 61 Hz at the same size, and
put back afterwards. Balanced and Best performance keep the screen's own
rate. Screens at 60 Hz or below and monitors plugged in are left alone.

The change is a compositor setting (kite-shell-config set output:NAME mode
WxH@mHz); what was set before is kept in ~/.cache/kite/refresh-rate and put
back exactly (or the setting removed, when there was none). If you choose
another mode yourself meanwhile, yours stays.

The choice "Lower refresh rate in Battery saver" is REFRESH_RATE_SAVER in
~/.config/kite/display.conf (this account), else /etc/kite/display.conf
(the computer's default), else on.

Who runs it: /usr/lib/kite/desktop/kite-refresh, started by the shell when
/run/kite/power changes (kiteshell/refresh.py: a file monitor, no timer) and
by Settings > Display when the switch changes.
"""
import os
import re

from . import randr, util

FAST = 65.0                     # a screen is "fast" above this
SLOW = (48.0, 61.0)             # the rate wanted while saving: the highest in this range
SYSTEM_CONF = "/etc/kite/display.conf"


def builtin_pattern():
    # KITE_BUILTIN_OUTPUTS: for the test rig, whose screen is HEADLESS-1
    return re.compile(os.environ.get("KITE_BUILTIN_OUTPUTS", r"^(eDP|LVDS|DSI)"))


def power_state_path():
    return os.environ.get("KITE_POWER_STATE", "/run/kite/power")


def cache_path():
    return os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "kite/refresh-rate")


def user_conf():
    return os.path.join(util.config_dir(), "display.conf")


def enabled():
    for path in (user_conf(), os.environ.get("KITE_DISPLAY_CONF", SYSTEM_CONF)):
        value = util.read_conf(path).get("REFRESH_RATE_SAVER")
        if value in ("0", "1"):
            return value == "1"
    return True


def set_enabled(on):
    util.write_conf(user_conf(), REFRESH_RATE_SAVER="1" if on else "0")


def saving():
    return util.read_text(power_state_path()).strip() == "saving"


def slow_rate(rates):
    """The rate to use while saving: the highest the screen has in SLOW, or None."""
    fit = [r for r in rates if SLOW[0] <= r <= SLOW[1]]
    return max(fit) if fit else None


def fast_screens(outputs):
    """{name: (width, height, rate now, slow rate)} of the enabled built-in
    screens running above FAST that have a slower rate at the same size."""
    found = {}
    pattern = builtin_pattern()
    for out in outputs:
        if not out["enabled"] or not pattern.match(out["name"]):
            continue
        mode = randr.current_mode(out)
        if not mode:
            continue
        rates = [m["refresh"] for m in out["modes"] if (m["width"], m["height"]) == (mode["width"], mode["height"])]
        slow = slow_rate(rates)
        if mode["refresh"] > FAST and slow:
            found[out["name"]] = (mode["width"], mode["height"], mode["refresh"], slow)
    return found


def has_fast_screen(outputs):
    """Whether the switch means anything here: a built-in screen that has a
    rate above FAST (whatever it runs at now) and one near 60 Hz."""
    pattern = builtin_pattern()
    for out in outputs:
        if not pattern.match(out["name"]):
            continue
        sizes = {(m["width"], m["height"]) for m in out["modes"]}
        for w, h in sizes:
            rates = [m["refresh"] for m in out["modes"] if (m["width"], m["height"]) == (w, h)]
            if max(rates) > FAST and slow_rate(rates):
                return True
    return False


def remembered():
    """{output: (setting before or "", setting KiteOS wrote)}."""
    out = {}
    for line in util.read_text(cache_path()).splitlines():
        parts = line.split("\t")
        if len(parts) == 3:
            out[parts[0]] = (parts[1], parts[2])
    return out


def remember(entries):
    path = cache_path()
    if not entries:
        try:
            os.remove(path)
        except OSError:
            pass
        return
    util.write_atomic(path, "".join("%s\t%s\t%s\n" % (k, v[0], v[1]) for k, v in sorted(entries.items())))


def plan_saver(outputs, before, settings):
    """What to write for Battery saver: ({output: mode value}, new
    remembered). `settings` is {output: mode setting in force or ""}."""
    writes, keep = {}, dict(before)
    for name, (w, h, _now, slow) in fast_screens(outputs).items():
        value = randr.mode_value(w, h, slow)
        writes[name] = value
        if name not in keep:
            keep[name] = (settings.get(name) or "", value)
    return writes, keep


def plan_normal(before, settings):
    """What to put back: {output: setting, "" to remove it}. A setting
    someone changed since KiteOS wrote it is left as it is."""
    back = {}
    for name, (old, ours) in before.items():
        if (settings.get(name) or "") == ours:
            back[name] = old
    return back


def apply(saving_now=None, read=randr.read_outputs, get=util.wf_get, put=util.wf_set, unset=util.wf_unset):
    """Make the screens follow the power mode. Returns what was done."""
    if saving_now is None:
        saving_now = saving()
    before = remembered()
    if saving_now and enabled():
        outputs = read()
        settings = {o["name"]: get("output:%s" % o["name"], "mode") or "" for o in outputs}
        writes, keep = plan_saver(outputs, before, settings)
        for name, value in writes.items():
            if settings.get(name) != value:
                put("output:%s" % name, "mode", value)
        remember(keep)
        return ["%s at %s" % (n, v) for n, v in sorted(writes.items())]
    if not before:
        return []
    settings = {name: get("output:%s" % name, "mode") or "" for name in before}
    back = plan_normal(before, settings)
    for name, value in back.items():
        if value:
            put("output:%s" % name, "mode", value)
        else:
            unset("output:%s" % name, "mode")
    remember({})
    return ["%s back to %s" % (n, v or "its own mode") for n, v in sorted(back.items())]
