"""Settings > Graphics: the graphics chips, in data. No GTK here.

The page only shows and asks, as the X11 desktop's Graphics window did:
/usr/bin/kite-gpu reads the chips and keeps the list of apps for the
dedicated chip (as the person, no password), and /usr/lib/kite/kite-nvidia
installs or removes NVIDIA's own driver as root through pkexec (polkit
org.kiteos.graphics: an administrator's password every time).

The page is in the side bar only where there is something to choose: two
graphics chips, or an NVIDIA chip (read from /sys at once: no tool runs).
"""
import glob
import os

from . import util

ONE = "This computer has one graphics chip, which does everything. There is nothing to choose."
SCREEN = ("The screen is connected to the dedicated chip, so the desktop and every app already run on it. "
          "There is nothing to choose.")
TWO = ("The desktop and ordinary apps run on the integrated chip, and the dedicated chip sleeps until it is "
       "needed: that is what keeps the battery going. Apps on this list start on the dedicated chip.")
SAVER = ("In Battery saver they stay on the integrated chip and a notice says so. Choose Balanced or Best "
         "performance in quick settings to use the dedicated chip on battery.")
NO_DRIVER = ("The dedicated chip has no driver now, so every app runs on the integrated chip. "
             "See NVIDIA's driver below for what is waiting.")
ABOUT = ("NVIDIA's own driver is faster in games and 3D programs. It is not free software; it comes from "
         "Debian's own non-free packages.")
COST = ("Installing downloads about 200 MB and uses about 0.7 GB of disk: the driver, a compiler and the "
        "kernel's headers, because the driver is built on this computer (a few minutes now, about a minute at "
        "every kernel update). Chips older than the GeForce GTX 745, or newer than the RTX 40 series, have no "
        "driver in Debian 13: Install then says so and changes nothing.")
SECURE = ("Secure Boot is on, so the driver is signed with a key made on this computer, and the computer's "
          "firmware must be told to accept it. Choose a password here (8 characters or more; it is needed "
          "once). At the next start a blue screen, \"Perform MOK management\", waits ten seconds for a key "
          "press: choose Enroll MOK, Continue, Yes, type the password, then Reboot. KiteOS cannot do that "
          "step for you. Until it is done the NVIDIA chip has no driver at all.")
LIVE = "This is the live session (the USB stick): install KiteOS on the computer first."
RESTART = "Restart the computer to finish the change."


def gpu_tool():
    return os.environ.get("KITE_GPU", "kite-gpu")


def nvidia_tool():
    return os.environ.get("KITE_NVIDIA", "/usr/lib/kite/kite-nvidia")


def sys_root():
    return os.environ.get("KITE_SYS", "/sys")


def display_chips(root=None):
    """[(vendor id, PCI address)] of the display controllers in /sys."""
    found = []
    for device in sorted(glob.glob(os.path.join(root or sys_root(), "bus/pci/devices/*"))):
        cls = util.read_text(os.path.join(device, "class")).strip()
        if cls.startswith("0x03"):
            found.append((util.read_text(os.path.join(device, "vendor")).strip(), os.path.basename(device)))
    return found


VIRTUAL = ("0x1414", "0x1af4", "0x1b36", "0x15ad", "0x80ee", "0x1234")   # Hyper-V, virtio, QXL, VMware, VirtualBox, QEMU


def worth_showing(root=None):
    """Two chips, or an NVIDIA one: the page has something to say. A
    virtual machine's made-up chips (Hyper-V gives WSL two) are no choice."""
    chips = [c for c in display_chips(root) if c[0] not in VIRTUAL]
    return len(chips) >= 2 or any(vendor == "0x10de" for vendor, _addr in chips)


def value(text, label):
    """What follows "Label: " on its line in a tool's words, or ""."""
    for line in text.splitlines():
        if line.startswith(label + ": "):
            return line[len(label) + 2:].strip()
    return ""


def gpu_state(text):
    """kite-gpu's words as a dict: the chips, whether there is a dedicated
    one to choose, the power mode's rule, the apps on the list."""
    chips = [dict(zip(("name", "kind", "driver", "power", "role"), (p.strip() for p in line[6:].split("|"))))
             for line in text.splitlines() if line.startswith("Chip: ")]
    apps = [tuple(p.strip() for p in line[5:].split("|")) for line in text.splitlines() if line.startswith("App: ")]
    target = value(text, "Dedicated chip")
    return {"chips": chips,
            "choice": target[:5] != "none " and not target.startswith("the screen") and bool(target),
            "screen": target.startswith("the screen"),
            "no_driver": ", no driver" in target,
            "asleep": ", asleep" in target,
            "saving": "stay on the integrated chip" in value(text, "Power mode"),
            "apps": [(a[0], a[1] if len(a) > 1 else a[0], a[2] if len(a) > 2 else "ok") for a in apps]}


def nvidia_state(text):
    """kite-nvidia's words as a dict."""
    chip = value(text, "NVIDIA chip")
    return {"chip": bool(chip) and chip != "none",
            "installed": value(text, "NVIDIA's own driver").startswith("installed"),
            "loaded": value(text, "Driver in use").startswith("nvidia "),
            "open": value(text, "Driver in use").startswith("nouveau"),
            "secure_boot": value(text, "Secure Boot") == "on",
            "key": value(text, "Signing key"),
            "live": value(text, "Live session") == "yes",
            "restart": value(text, "Restart needed") == "yes"}


def needs_password(state):
    """Installing (or enrolling again) must hand the firmware a password."""
    return state["secure_boot"] and state["key"] != "enrolled"


def driver_words(state):
    """Which driver drives the NVIDIA chip now, and what changes at the next start."""
    if state["loaded"]:
        return ("NVIDIA's own driver drives this chip." if state["installed"] else
                "NVIDIA's own driver still drives this chip until the next start; then the open driver "
                "(nouveau) takes over again.")
    if state["installed"]:
        if state["restart"] and state["open"]:
            return "The open driver (nouveau) drives this chip until the next start; then NVIDIA's own driver takes over."
        return ("NVIDIA's own driver is installed but not running, so this chip has no driver now%s."
                % (": the computer's firmware has not accepted its key yet" if needs_password(state) else ""))
    if state["open"]:
        return "KiteOS drives this chip with the open driver (nouveau)."
    return "This chip has no driver now; KiteOS normally drives it with the open driver (nouveau)."


def summary(state):
    chips = state["chips"]
    if not chips:
        return "No graphics chip was found"
    if len(chips) == 1:
        return "One graphics chip"
    if state["choice"]:
        return "Two graphics chips: the dedicated one is %s" % (
            "asleep" if state["asleep"] else "without a driver" if state["no_driver"] else "awake")
    return "%d graphics chips" % len(chips)


def about(state):
    if state["choice"] and state["no_driver"]:
        return NO_DRIVER
    if state["choice"]:
        return TWO
    return SCREEN if state["screen"] else ONE


def chip_line(chip):
    return ", ".join(w for w in (chip.get("kind", ""), "driver " + chip.get("driver", "") if chip.get("driver") else "",
                                 chip.get("power", ""), chip.get("role", "")) if w and w != "other")


def suggested(text):
    """kite-gpu apps suggest: the menu entries that ask for a dedicated chip."""
    return [line[11:].split("|")[0].strip() for line in text.splitlines() if line.startswith("Suggested: ")]


def read_all():
    """Both tools' words (off the main loop)."""
    util.run([gpu_tool(), "apps", "refresh"], timeout=30)   # entries of apps updated or removed since
    _rc, gpu_text = util.run([gpu_tool()], timeout=30)
    _rc, nvidia_text = util.run([nvidia_tool()], timeout=60) if os.path.exists(nvidia_tool()) else (1, "")
    _rc, wanted = util.run([gpu_tool(), "apps", "suggest"], timeout=30)
    return {"gpu": gpu_state(gpu_text), "nvidia": nvidia_state(nvidia_text), "nvidia_text": nvidia_text,
            "suggested": suggested(wanted)}
