"""Sizes, partition types and input checks shared by the probe and the planner."""
import re

KiB = 1024
MiB = 1024 ** 2
GiB = 1024 ** 3
TiB = 1024 ** 4

# The smallest disk space KiteOS is put on (the installer app shows it too).
MIN_SIZE = 20 * GiB
# The EFI partition an erased disk gets (Calamares' recommendedSize).
ESP_SIZE = 300 * MiB
# Every partition the installer makes starts and ends on a whole MiB.
ALIGN = MiB
# What an EFI partition that is reused must still have free (shim, GRUB
# and the key manager take about 5 MB, the fallback copy as much again).
ESP_MIN_FREE = 16 * MiB
# A BIOS (MBR) disk above this cannot be addressed by a dos table.
DOS_LIMIT = 2 * TiB

# What the shrunk system keeps on top of what it needs today.
HEADROOM_WINDOWS = 10 * GiB
HEADROOM_LINUX = 4 * GiB

# GPT partition types (upper case, as sfdisk prints them).
GPT_ESP = "C12A7328-F81F-11D2-BA4B-00A0C93EC93B"
GPT_LINUX = "0FC63DAF-8483-4772-8E79-3D69D8477DE4"
GPT_BIOS_BOOT = "21686148-6449-6E6F-744E-656564454649"
GPT_MSR = "E3C9E316-0B5C-4DB8-817D-F92DF00215AE"
GPT_WINDOWS_RECOVERY = "DE94BBA4-06D1-4D40-A16A-BFD50179D6AC"
# dos (MBR) partition types, as sfdisk prints them (hex without 0x).
DOS_LINUX = "83"
DOS_ESP = "ef"
DOS_EXTENDED = ("5", "f", "85")

# The live system's start-up medium.
LIVE_MEDIUM = "/run/live/medium"
SQUASHFS = LIVE_MEDIUM + "/live/filesystem.squashfs"
# live-boot's mount of the same image (also there with "toram").
LIVE_ROOTFS = "/run/live/rootfs/filesystem.squashfs"

# Packages of the live system that leave the installed one (Calamares'
# packages.conf try_remove list; names not installed are skipped).
LIVE_PACKAGES = (
    "live-boot", "live-boot-doc", "live-config", "live-config-doc",
    "live-config-systemd", "live-tools", "live-task-localisation",
    "live-task-recommended", "calamares-settings-debian", "calamares",
    "user-setup", "squashfs-tools", "qml6-module-qtquick",
    "qml6-module-qtquick-window", "qt6-wayland", "qt6-gtk-platformtheme",
)


def align_up(value, step=ALIGN):
    return -(-value // step) * step


def align_down(value, step=ALIGN):
    return value // step * step


def gib(value):
    """A size in words for messages: '20 GB', '512 MB'."""
    if value >= GiB:
        text = "%.1f" % (value / GiB)
        return (text[:-2] if text.endswith(".0") else text) + " GB"
    return "%d MB" % (value // MiB)


def part_path(disk, number):
    """/dev/sda + 2 = /dev/sda2; /dev/nvme0n1 + 2 = /dev/nvme0n1p2."""
    return "%s%s%d" % (disk, "p" if disk[-1:].isdigit() else "", number)


def part_number(path):
    m = re.search(r"(\d+)$", path or "")
    return int(m.group(1)) if m else None


class PlanError(Exception):
    """A plan that cannot be carried out; the message is for people."""


_LANG = re.compile(r"^(C|POSIX|[a-z]{2,3}(_[A-Z]{2})?)(\.(UTF-8|utf8))?(@[a-z]+)?$")
_XKB = re.compile(r"^[A-Za-z0-9_,:+().-]*$")
_DEV = re.compile(r"^/dev/[A-Za-z0-9/_.:-]+$")


def check_language(value):
    if not isinstance(value, str) or not _LANG.match(value):
        raise PlanError("The language %r is not one KiteOS knows." % (value,))
    return value


def check_keyboard(value):
    value = value or {}
    if not isinstance(value, dict):
        raise PlanError("The keyboard settings are not readable.")
    out = {}
    for key, default in (("model", "pc105"), ("layout", "us"), ("variant", ""), ("options", "")):
        v = value.get(key)
        v = default if v is None else v
        if not isinstance(v, str) or not _XKB.match(v) or len(v) > 200:
            raise PlanError("The keyboard %s %r is not one KiteOS knows." % (key, v))
        out[key] = v
    if not out["layout"]:
        out["layout"] = "us"
    return out


def check_device(value, what):
    if not isinstance(value, str) or not _DEV.match(value) or ".." in value:
        raise PlanError("The %s %r is not a device." % (what, value))
    return value
