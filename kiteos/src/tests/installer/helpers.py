"""Recorded tool output (fixtures/*.json) served as if from the computer."""
import json
import os

from kiteinstall import probe

FIXTURES = os.path.join(os.path.dirname(os.path.realpath(__file__)), "fixtures")


def fixture(name):
    with open(os.path.join(FIXTURES, name + ".json"), encoding="utf-8") as f:
        return json.load(f)


class FakeTools:
    """probe.Tools with the answers of a fixture; notes every call."""

    def __init__(self, fx):
        self.fx = fx
        self.calls = []

    def run(self, argv, timeout=120):
        self.calls.append(list(argv))
        tool, last = argv[0], argv[-1]
        fx = self.fx
        if tool == "lsblk":
            return 0, json.dumps(fx["lsblk"])
        if tool == "blkid":
            return 0, fx["blkid"]
        if tool == "findmnt":
            return (0, fx["findmnt"]) if fx["findmnt"].strip() else (1, "")
        if tool == "sfdisk":
            table = fx["sfdisk"].get(last)
            if table is None:
                return 1, "sfdisk: %s: does not contain a recognized partition table\n" % last
            return 0, json.dumps(table)
        if tool == "ntfsresize":
            rc, out = fx["ntfsresize"].get(last, [1, "ERROR: no NTFS here\n"])
            return rc, out
        if tool == "dumpe2fs":
            out = fx["dumpe2fs"].get(last)
            return (0, out) if out else (1, "dumpe2fs: Bad magic number\n")
        if tool == "resize2fs":
            out = fx["resize2fs"].get(last)
            return (0, out) if out else (1, "")
        raise AssertionError("unexpected tool %s" % argv)

    def read(self, path, binary=False):
        if path == "/proc/meminfo":
            return self.fx["meminfo"]
        if path.endswith(probe.EFIVAR_SECURE_BOOT):
            if self.fx["firmware"] != "uefi":
                return None
            return b"\x06\x00\x00\x00" + (b"\x01" if self.fx["secure_boot"] else b"\x00")
        return None

    def exists(self, path):
        return path == "/sys/firmware/efi" and self.fx["firmware"] == "uefi"

    def inspect(self, dev, fstype, mountpoint):
        self.calls.append(["inspect", dev])
        return self.fx["inside"].get(dev)


def probe_of(name):
    return probe.gather(FakeTools(fixture(name)))


def renamed(data, old, new):
    """The same probe with a disk under another name (the fake runs use
    names no computer has)."""
    return json.loads(json.dumps(data).replace(old, new))


class FakeRT:
    """Enough of the runner for describe()."""

    def __init__(self, target="/target"):
        self.target = target

    def in_target(self, path):
        return self.target + path


def flat(steps, rt=None):
    """{step id: [describe lines]}"""
    rt = rt or FakeRT()
    return {s.id: [a.describe(rt) for a in s.actions] for s in steps}


def text(steps, rt=None):
    return "\n".join("\n".join(v) for v in flat(steps, rt).values())
