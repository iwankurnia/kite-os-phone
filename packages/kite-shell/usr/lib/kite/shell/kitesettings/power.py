"""The power mode, as kite-power (kite-system) keeps it. No GTK here.

The mode follows the charger (Battery saver on battery, Best performance
plugged in); a choice made here holds until the charger is plugged in or
unplugged, or the computer restarts. /run/kite/power says "ac", "saving",
"balanced" or "full"; `kite-power saver|balanced|full` through pkexec
changes it (polkit action org.kiteos.power lets the person at the computer
do so without a password).
"""
import json
import os

from . import util

UNTIL = "Chosen: until you plug in or unplug the charger, or restart."
# mode -> (title, line when the mode follows the charger, line when it was chosen)
TEXT = {
    "ac": ("Best performance", "Plugged in. Battery saver comes on when you unplug.", ""),
    "saving": ("Battery saver", "On battery. Everything Battery saver does is in force.",
               UNTIL + " Everything Battery saver does is in force."),
    "balanced": ("Balanced", "", UNTIL + " The devices and the screen save power as in Battery saver; "
                 "the processor and graphics run at full speed."),
    "full": ("Best performance", "", UNTIL),
}
STOPS = (("saver", "Battery saver"), ("balanced", "Balanced"), ("full", "Best performance"))
CPU_SAVING = "The processor stays at its base speed (no turbo) and prefers to save energy."
CPU_LOW_END = ("The processor keeps its boost, as a low-end processor needs it for the web, "
               "and leans towards saving energy.")
SAVING = (
    None,                       # CPU_SAVING or CPU_LOW_END, see saving_lines()
    "On laptops with performance and efficiency cores, system services run on the efficiency cores.",
    "The graphics chip's top speed is lowered; video still plays smoothly.",
    "Wi-Fi, PCI Express links and idle devices (webcam, card reader, USB, touchpad and sensor buses) "
    "sleep when not in use.",
    "The screen refreshes itself while the picture is still, where the panel can, so the graphics chip rests.",
    "Bluetooth is switched off when you unplug, if nothing is connected.",
    "Brave's energy saver runs: background tabs and video frame rates are throttled.",
    "The screen switches off and locks sooner when idle.",
)
BALANCED_DOES = ("Balanced keeps the savings of the devices and the screen (Wi-Fi, PCI Express, idle devices, "
                 "the screen's self refresh) and leaves the processor and graphics at full speed. "
                 "Choose it here; the charger never selects it.")


def state_file():
    return os.environ.get("KITE_POWER_STATE", "/run/kite/power")


def kite_power():
    return os.environ.get("KITE_POWER", "/usr/sbin/kite-power")


def offered():
    """Is kite-power on this computer at all?"""
    return os.access(kite_power(), os.X_OK)


def mode():
    m = util.read_text(state_file()).strip()
    return m if m in TEXT else "ac"


def stop(m):
    """Which of the three stops a mode stands on."""
    return {"saving": "saver", "balanced": "balanced"}.get(m, "full")


def chosen():
    """Was the mode chosen by hand (rather than following the charger)?"""
    folder = os.path.dirname(state_file())
    return any(os.path.exists(os.path.join(folder, n)) for n in ("power-full", "power-balanced", "power-saver"))


def describe(m=None):
    """(title, line under it) for the mode in force."""
    m = m or mode()
    title, auto, by_hand = TEXT[m]
    return title, (by_hand if chosen() else auto)


def saving_lines():
    boost = os.environ.get("KITE_TLP_BOOST", "/etc/tlp.d/61-kite-boost.conf")
    return [(line or (CPU_LOW_END if os.path.exists(boost) else CPU_SAVING)) for line in SAVING]


def choose(stop_name):
    """Switch to "saver", "balanced" or "full"; True when kite-power agreed."""
    return util.run(["pkexec", kite_power(), stop_name], timeout=120)[0] == 0


def charge_limit():
    """(offered on this computer, on) from `kite-power charge-limit`."""
    rc, out = util.run([kite_power(), "charge-limit"], timeout=10)
    return rc == 0, out.startswith("Charge limit: on")


def set_charge_limit(on):
    util.run(["pkexec", kite_power(), "charge-limit", "on" if on else "off"], timeout=120)
    return charge_limit()[1]


def wake_devices():
    """What may wake this computer from sleep: [{"key", "name", "kind", "on"}] from `kite-power wake`."""
    rc, out = util.run([kite_power(), "wake"], timeout=10)
    try:
        return json.loads(out) if rc == 0 else []
    except ValueError:
        return []


def set_wake(key, on):
    """One device's choice; the list as it is then."""
    rc, out = util.run(["pkexec", kite_power(), "wake", key, "on" if on else "off"], timeout=120)
    if rc not in (0, 126):              # (126: the question was closed)
        raise RuntimeError("The device is no longer connected." if rc == 3 else out.strip() or "It was not taken.")
    return wake_devices()


def sleep_cost():
    """What sleeping with the lid closed costs, or ""."""
    rc, out = util.run([kite_power(), "sleep"], timeout=10)
    return out.strip() if rc == 0 else ""


# ------------------------------------------------------------- idle times --
LOCK_CHOICES = ((60, "1 minute"), (120, "2 minutes"), (300, "5 minutes"), (600, "10 minutes"),
                (900, "15 minutes"), (1800, "30 minutes"), (0, "Never"))
SCREEN_OFF_CHOICES = ((60, "1 minute"), (120, "2 minutes"), (300, "5 minutes"), (600, "10 minutes"),
                      (900, "15 minutes"), (1800, "30 minutes"), (-1, "Never"))


def nearest(choices, value):
    """The choice whose time is closest to VALUE (so a hand-written 400 s
    shows as 5 minutes); "never" values match the Never choice."""
    never = next(v for v, _ in choices if v <= 0)
    if value is None or value <= 0:
        return never
    times = [v for v, _ in choices if v > 0]
    return min(times, key=lambda v: abs(v - value))


def screen_off():
    """Seconds before the compositor switches the screen off; -1 is never."""
    try:
        return int(float(util.wf_get("idle", "dpms_timeout", "-1")))
    except ValueError:
        return -1


def set_screen_off(seconds):
    return util.wf_set("idle", "dpms_timeout", int(seconds))


# ------------------------------------------------- sleep, dim, screen off --
# ~/.config/kite/idle.conf (KEY=SECONDS, 0 is never), read by kite-powerd
# (kiteshell/powerd.py, the rules in kiteshell/idlepolicy.py), which follows
# a change at once and gives the compositor the screen-off time for the power
# source in force whenever the charger is plugged in or out.
SLEEP_CHOICES = ((300, "5 minutes"), (600, "10 minutes"), (900, "15 minutes"), (1800, "30 minutes"),
                 (3600, "1 hour"), (7200, "2 hours"), (0, "Never"))
IDLE_DEFAULTS = {"SLEEP_ON_BATTERY": 1800, "SLEEP_PLUGGED_IN": 0, "DIM_ON_BATTERY": 120}
DIM_AFTER = 120


def idle_settings():
    """The idle times in force: {SLEEP_ON_BATTERY, SLEEP_PLUGGED_IN,
    DIM_ON_BATTERY, SCREEN_OFF_ON_BATTERY, SCREEN_OFF_PLUGGED_IN}; the
    screen-off keys are None while the file has none (one time for both,
    the compositor's own)."""
    conf = util.read_conf(util.idle_path())
    out = {}
    for key, default in list(IDLE_DEFAULTS.items()) + [("SCREEN_OFF_ON_BATTERY", None),
                                                       ("SCREEN_OFF_PLUGGED_IN", None)]:
        try:
            out[key] = max(0, int(conf[key])) if key in conf else default
        except ValueError:
            out[key] = default
    return out


def set_idle(**values):
    """Write idle.conf keys (seconds, 0 never); kite-powerd uses the new
    times at once."""
    util.write_conf(util.idle_path(), **{k: int(v) for k, v in values.items()})
    util.restart_idle()


def screen_off_value(seconds):
    """idle.conf's seconds (0 never) as the compositor's dpms_timeout (-1 never)."""
    return int(seconds) if seconds and int(seconds) > 0 else -1


def set_screen_off_times(on_battery_time, plugged_in_time, on_battery_now):
    """Keep a screen-off time per power source and give the compositor the
    one for the source in force now. Times in seconds; 0 or less is never."""
    util.write_conf(util.idle_path(), SCREEN_OFF_ON_BATTERY=max(0, int(on_battery_time)),
                    SCREEN_OFF_PLUGGED_IN=max(0, int(plugged_in_time)))
    return set_screen_off(screen_off_value(on_battery_time if on_battery_now else plugged_in_time))


# ------------------------------------------- what keeps the computer awake --
# kite-powerd's Holders property: (cookie, kind, app id, reason, due). Kinds:
# screen (KeepScreenOn, ScreenSaver.Inhibit, the portal's idle flag), awake
# (StayAwake), suspend (the portal's suspend flag), wake (WakeAt: not shown).
HOLD_WORDS = {"screen": "Keeps the screen on", "awake": "Keeps the computer awake",
              "suspend": "Keeps the computer awake"}


def app_name(app_id, lookup=None):
    """A readable name for APP_ID: its .desktop entry's name where there is
    one (LOOKUP(id) -> name or None), else the id's last part ("Video" for
    org.kiteos.Video), else the id."""
    app_id = (app_id or "").strip()
    if not app_id:
        return "An app"
    if lookup is not None:
        name = lookup(app_id)
        if name:
            return name
    if "." in app_id and " " not in app_id:
        last = app_id.rsplit(".", 1)[-1]
        if last:
            return last[:1].upper() + last[1:]
    return app_id


def awake_rows(holders, lookup=None):
    """[(title, subtitle)] for Settings' card, one per app and kind, in the
    order they asked; the wake times (WakeAt) are left out."""
    rows, seen = [], set()
    for row in holders or []:
        try:
            _cookie, kind, app_id, reason = row[0], row[1], row[2], row[3]
        except (IndexError, TypeError):
            continue
        if kind not in HOLD_WORDS:
            continue
        title = app_name(app_id, lookup)
        subtitle = HOLD_WORDS[kind] + (": " + reason if reason else "")
        if (title, subtitle) in seen:
            continue
        seen.add((title, subtitle))
        rows.append((title, subtitle))
    return rows


# ----------------------------------------------- the power button, the lid --
# ~/.config/kite/buttons.conf, read by the shell (kiteshell/power.py) when
# the button is pressed or the lid closes. A press, two presses and a hold
# offer the same choices; two presses and a hold do nothing until chosen.
# POWER_TWICE_SEEN=yes and POWER_HOLD_SEEN=yes are written by the shell once
# the button has shown it passes on two presses in a row and reports how long
# it is held; only then are "When I press it twice" and "When I hold it"
# shown. Many buttons cannot: ACPI's Power Button and intel-hid send down and
# up together, and the owner's Fujitsu passes on one press every 1.8 s or so.
POWER_BUTTON_CHOICES = (("ask", "Ask me"), ("sleep", "Sleep"), ("hibernate", "Hibernate"),
                        ("poweroff", "Shut down"), ("lock", "Lock and switch the screen off"),
                        ("nothing", "Do nothing"))
LID_CHOICES = (("sleep", "Sleep"), ("hibernate", "Hibernate"), ("poweroff", "Shut down"),
               ("nothing", "Do nothing"))
BUTTON_DEFAULTS = {"POWER_BUTTON": "ask", "POWER_TWICE": "nothing", "POWER_HOLD": "nothing",
                   "LID_CLOSE": "sleep"}
BUTTON_CHOICES = {"POWER_BUTTON": POWER_BUTTON_CHOICES, "POWER_TWICE": POWER_BUTTON_CHOICES,
                  "POWER_HOLD": POWER_BUTTON_CHOICES, "LID_CLOSE": LID_CHOICES}


def buttons_path():
    return os.path.join(util.config_dir(), "buttons.conf")


def buttons():
    """{"POWER_BUTTON", "POWER_TWICE", "POWER_HOLD", "LID_CLOSE": the choice,
    unknown values as the default; "POWER_TWICE_SEEN", "POWER_HOLD_SEEN": bool}."""
    conf = util.read_conf(buttons_path())
    out = {}
    for key, default in BUTTON_DEFAULTS.items():
        allowed = [c for c, _ in BUTTON_CHOICES[key]]
        out[key] = conf.get(key) if conf.get(key) in allowed else default
    out["POWER_TWICE_SEEN"] = conf.get("POWER_TWICE_SEEN") == "yes"
    out["POWER_HOLD_SEEN"] = conf.get("POWER_HOLD_SEEN") == "yes"
    return out


def set_button(key, value):
    util.write_conf(buttons_path(), **{key: value})


SEEN_KEYS = {"twice": "POWER_TWICE_SEEN", "hold": "POWER_HOLD_SEEN"}


def set_seen(what):
    """The button can do WHAT: "twice" (the shell saw two presses close
    together) or "hold" (one press lasted long enough)."""
    util.write_conf(buttons_path(), **{SEEN_KEYS[what]: "yes"})


def choices_offered(choices, can_hibernate):
    """Hibernate only where logind says it really works (CanHibernate yes)."""
    return [(c, label) for c, label in choices if c != "hibernate" or can_hibernate == "yes"]
