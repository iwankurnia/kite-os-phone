"""Battery health, for Settings > Battery: how much charge each battery holds
now against what it held when new, how many charge cycles it has done and
what it is. No GTK here; every path can be pointed elsewhere for tests.

    batteries = read()                # [{"name": "BAT0", "full": 41.2, ...}], [] without a battery
    rows = describe(batteries[0])     # the words the page shows

UPower comes first (org.freedesktop.UPower.Device: EnergyFull,
EnergyFullDesign, ChargeCycles, Vendor, Model, Technology), as it already
turns charge into energy where the firmware only gives charge. What UPower
lacks, or everything without UPower, comes from
/sys/class/power_supply/<battery>: energy_full and energy_full_design (µWh),
or only charge_full and charge_full_design (µAh: then the page says mAh, as
the battery gives no voltage to turn it into Wh), cycle_count, manufacturer,
model_name and technology.

Nothing here polls: the page reads this when it opens and again when UPower
says a battery changed.
"""
import os

UPOWER = "org.freedesktop.UPower"
UPOWER_PATH = "/org/freedesktop/UPower"
DEVICE = "org.freedesktop.UPower.Device"
BATTERY_TYPE = 2                    # UPower's Type for a laptop battery

# The UPower properties health is made of: a change in any other one (the
# charge level every half minute) does not need the health read again.
HEALTH_KEYS = frozenset(("EnergyFull", "EnergyFullDesign", "Capacity", "ChargeCycles", "IsPresent",
                         "Vendor", "Model", "Technology"))

# The verdict. 80 % is where lithium-ion batteries are counted as worn out
# by the people who make them: a cell's rated cycle life is the number of
# cycles until it holds 80 % of its design capacity, and laptop warranties
# and other systems' battery reports draw their line there too. Above it
# the battery is within the life it was made for: Good. Below 60 % a full
# charge lasts well under two thirds of what it did, and a worn battery's
# voltage sags under load, so the computer may switch off before the gauge
# reaches empty: Worn, a battery worth replacing. In between: Fair.
GOOD = 80
FAIR = 60

UPOWER_TECHNOLOGY = {1: "Lithium-ion", 2: "Lithium polymer", 3: "Lithium iron phosphate", 4: "Lead acid",
                     5: "Nickel cadmium", 6: "Nickel metal hydride"}
SYSFS_TECHNOLOGY = {"li-ion": "Lithium-ion", "li-poly": "Lithium polymer", "lipo": "Lithium polymer",
                    "life": "Lithium iron phosphate", "limn": "Lithium manganese", "nimh": "Nickel metal hydride",
                    "nicd": "Nickel cadmium"}
NOT_NAMES = ("", "unknown", "not specified", "none", "n/a", "oem", "to be filled by o.e.m.")


def _sys():
    return os.environ.get("KITE_SYS", "/sys")


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


def _number(text):
    try:
        return int(str(text).strip())
    except (TypeError, ValueError):
        return None


def _name(text):
    text = " ".join(str(text or "").split())
    return "" if text.lower() in NOT_NAMES else text


# ------------------------------------------------------------------- maths --
def health(full, design):
    """Full-charge capacity as a whole percentage of the design capacity, or
    None when either is missing or not above 0 (no dividing by zero). Some
    firmware reports a full charge above the design capacity, mostly on a
    new battery whose cells came out a little better than rated: that is
    shown as 100 %, as a battery cannot be healthier than new."""
    if not full or not design or full <= 0 or design <= 0:
        return None
    return min(100, int(round(full * 100.0 / design)))


def verdict(percent):
    """"Good", "Fair" or "Worn" for a health percentage; "" for None."""
    if percent is None:
        return ""
    if percent >= GOOD:
        return "Good"
    if percent >= FAIR:
        return "Fair"
    return "Worn"


def explanation(percent):
    """The health in a sentence, with what it means where it matters."""
    if percent is None:
        return ""
    if percent >= 100:
        line = "Holds as much charge as it did when new"
    else:
        line = "Holds %d %% of the charge it held when new" % percent
    if percent < FAIR:
        return line + ". A new battery would last much longer between charges."
    if percent < GOOD:
        return line + ". It runs out noticeably sooner than it did."
    return line


def amount(value, unit):
    """33.0 Wh, or 2,971 mAh."""
    if unit == "mAh":
        return "{:,} mAh".format(int(round(value)))
    return "%.1f Wh" % value


# ---------------------------------------------------------------- sources --
def from_sysfs(folder):
    """One battery from its /sys/class/power_supply folder, or None when it
    is not a battery that powers the computer (a mouse's has scope Device)
    or is not in its bay."""
    if _read(os.path.join(folder, "type")) != "Battery":
        return None
    if _read(os.path.join(folder, "scope")) == "Device":
        return None
    if _read(os.path.join(folder, "present")) == "0":
        return None
    full, design, unit = None, None, ""
    energy_full = _number(_read(os.path.join(folder, "energy_full")))
    energy_design = _number(_read(os.path.join(folder, "energy_full_design")))
    charge_full = _number(_read(os.path.join(folder, "charge_full")))
    charge_design = _number(_read(os.path.join(folder, "charge_full_design")))
    if energy_full and energy_design:
        full, design, unit = energy_full / 1e6, energy_design / 1e6, "Wh"          # µWh
    elif charge_full and charge_design:
        full, design, unit = charge_full / 1e3, charge_design / 1e3, "mAh"         # µAh
    elif energy_full:
        full, unit = energy_full / 1e6, "Wh"
    elif charge_full:
        full, unit = charge_full / 1e3, "mAh"
    technology = _read(os.path.join(folder, "technology"))
    return {"name": os.path.basename(folder.rstrip("/")), "path": "", "full": full, "design": design,
            "unit": unit, "capacity": None,
            "cycles": _number(_read(os.path.join(folder, "cycle_count"))),
            "vendor": _name(_read(os.path.join(folder, "manufacturer"))),
            "model": _name(_read(os.path.join(folder, "model_name"))),
            "technology": SYSFS_TECHNOLOGY.get(technology.lower(), "")}


def sysfs_batteries(root=None):
    base = os.path.join(root or _sys(), "class", "power_supply")
    try:
        names = sorted(os.listdir(base))
    except OSError:
        return []
    found = [from_sysfs(os.path.join(base, name)) for name in names]
    return [b for b in found if b is not None]


def from_upower(props):
    """One battery from a UPower device's properties (a dict of plain
    values), or None when it is not a present battery that powers the
    computer."""
    if props.get("Type") != BATTERY_TYPE or not props.get("PowerSupply", True):
        return None
    if not props.get("IsPresent", True):
        return None
    full = props.get("EnergyFull") or None
    design = props.get("EnergyFullDesign") or None
    cycles = props.get("ChargeCycles")
    return {"name": os.path.basename(str(props.get("NativePath") or "")), "path": props.get("path", ""),
            "full": full, "design": design, "unit": "Wh" if full else "",
            "capacity": props.get("Capacity") or None,
            "cycles": cycles if isinstance(cycles, int) else None,
            "vendor": _name(props.get("Vendor")), "model": _name(props.get("Model")),
            "technology": UPOWER_TECHNOLOGY.get(props.get("Technology"), "")}


def merge(upower, sysfs):
    """UPower's batteries, with the gaps filled from the same battery in
    /sys (matched by name); /sys's own list when UPower has none."""
    if not upower:
        return list(sysfs)
    by_name = {b["name"]: b for b in sysfs}
    merged = []
    for battery in upower:
        battery = dict(battery)
        other = by_name.get(battery["name"]) or (sysfs[0] if len(upower) == 1 and len(sysfs) == 1 else None)
        if other:
            if health(battery["full"], battery["design"]) is None and (other["full"] or other["design"]):
                # the pair goes together, so that the two are in the same unit
                battery.update(full=other["full"], design=other["design"], unit=other["unit"])
            if not usable_cycles(battery["cycles"]):
                battery["cycles"] = other["cycles"]
            for key in ("vendor", "model", "technology"):
                battery[key] = battery[key] or other[key]
        merged.append(battery)
    return merged


def upower_devices(bus=None):
    """Property dicts of every UPower device, each with its object path as
    "path"; [] without UPower. Blocks: call it off the main loop."""
    import gi
    gi.require_version("Gio", "2.0")
    from gi.repository import Gio, GLib
    try:
        bus = bus or Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        paths = bus.call_sync(UPOWER, UPOWER_PATH, UPOWER, "EnumerateDevices", None, GLib.VariantType("(ao)"),
                              Gio.DBusCallFlags.NO_AUTO_START, 2000, None).unpack()[0]
    except GLib.Error:
        return []
    devices = []
    for path in paths:
        try:
            props = bus.call_sync(UPOWER, path, "org.freedesktop.DBus.Properties", "GetAll",
                                  GLib.Variant("(s)", (DEVICE,)), GLib.VariantType("(a{sv})"),
                                  Gio.DBusCallFlags.NO_AUTO_START, 2000, None).unpack()[0]
        except GLib.Error:
            continue
        props["path"] = path
        devices.append(props)
    return devices


def read(root=None, devices=None):
    """Every battery that powers the computer, UPower first and /sys for
    the gaps; [] on a computer without one. DEVICES: UPower's devices as
    upower_devices() gives them (asked for when None)."""
    if devices is None:
        devices = upower_devices()
    upower = [b for b in (from_upower(d) for d in devices) if b is not None]
    return merge(upower, sysfs_batteries(root))


# ------------------------------------------------------------------- words --
def usable_cycles(cycles):
    """A cycle count worth showing: many batteries say 0 or -1 for "not
    known", so only a count above 0 is shown."""
    return isinstance(cycles, int) and cycles > 0


def percent_of(battery):
    """The battery's health: from its two capacities, or UPower's own
    Capacity when it gives only that."""
    percent = health(battery.get("full"), battery.get("design"))
    if percent is None and battery.get("capacity"):
        percent = min(100, int(round(battery["capacity"]))) if battery["capacity"] > 0 else None
    return percent


def maker_words(battery):
    """("Fujitsu CP785375-03", "Lithium-ion"): what the battery is."""
    vendor, model = battery.get("vendor", ""), battery.get("model", "")
    if vendor and model.lower().startswith(vendor.lower()):
        vendor = ""                                     # "SMP SMP-L19M3PF6" would say SMP twice
    return " ".join(p for p in (vendor, model) if p), battery.get("technology", "")


def describe(battery):
    """What the page shows for one battery: a dict with
        health       (value, explanation) or None: "Good, 87 %"
        capacity     (value, subtitle) or None: "33.0 Wh of 38.0 Wh"
        cycles       "169" or None
        percent      87 or None
        maker        (title, value, subtitle) or None: ("Model", "Fujitsu CP785375-03", "Lithium-ion")
    """
    percent = percent_of(battery)
    out = {"health": None, "capacity": None, "cycles": None, "maker": None, "percent": percent}
    if percent is not None:
        out["health"] = ("%s, %d %%" % (verdict(percent), percent), explanation(percent))
    full, design, unit = battery.get("full"), battery.get("design"), battery.get("unit")
    if full and design and unit:
        out["capacity"] = ("%s of %s" % (amount(full, unit), amount(design, unit)),
                           "A full charge now, against when it was new")
    elif full and unit:
        out["capacity"] = (amount(full, unit), "A full charge now; the battery does not say what it held new")
    if usable_cycles(battery.get("cycles")):
        out["cycles"] = str(battery["cycles"])
    name, technology = maker_words(battery)
    if name:
        out["maker"] = ("Model", name, technology)
    elif technology:
        out["maker"] = ("Type", technology, "")
    return out
