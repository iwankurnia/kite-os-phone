#!/usr/bin/python3
"""The firmware copier's rules, on made-up files; needs no root and mounts
nothing. With a backup of Samsung's RECOVERY or BOOT, or a TWRP image, as
arguments, also: is what the phone needs inside?"""
import gzip
import hashlib
import importlib.machinery
import importlib.util
import os
import struct
import sys
import tempfile
import tomllib

T = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
CONF = os.path.join(T, "devices/samsung-jackpotlte/package/usr/share/kite/device/firmware.conf")


def load(root):
    os.environ["KITE_ROOT"] = root
    loader = importlib.machinery.SourceFileLoader("firmware", os.path.join(T, "packages/kite-device-phone/usr/lib/kite/phone/firmware"))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("firmware", loader))
    sys.dont_write_bytecode = True
    loader.exec_module(module)
    return module


def put(path, data=b""):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


def block(root, disk, part, name, kind, ro="0"):
    d = os.path.join(root, "sys/devices", disk)
    put(os.path.join(d, "removable"), b"0\n")
    put(os.path.join(d, "device/type"), kind.encode() + b"\n")
    put(os.path.join(d, part, "uevent"), b"DEVTYPE=partition\nPARTNAME=%s\n" % name.encode())
    put(os.path.join(d, part, "ro"), ro.encode() + b"\n")
    os.makedirs(os.path.join(root, "sys/class/block"), exist_ok=True)
    os.symlink(os.path.join(d, part), os.path.join(root, "sys/class/block", part))


def refuses(what, call, *args):
    try:
        call(*args)
    except Exception as e:                          # noqa: BLE001
        assert type(e).__name__ == "Problem", (what, e)
        return
    raise AssertionError(what)


def main(images):
    with open(CONF, "rb") as f:
        conf = tomllib.load(f)
    assert conf["folder"] in open(os.path.join(T, "devices/samsung-jackpotlte/config"), encoding="utf-8").read()
    # after failed starts nothing is copied and no driver is asked to look again
    with tempfile.TemporaryDirectory() as root:
        fw = load(root)
        put(os.path.join(root, "run/kite/careful"))
        fw.boot(conf)
        with open(os.path.join(root, "run/kite/device-problem"), encoding="utf-8") as f:
            assert "leaves out" in f.read()
        assert not os.path.exists(os.path.join(root, "var/lib/kite/device"))
    with tempfile.TemporaryDirectory() as root:
        fw = load(root)
        # partitions: by name, on the built-in storage only
        block(root, "mmcblk0", "mmcblk0p3", "EFS", "MMC", ro="0")
        block(root, "mmcblk0", "mmcblk0p9", "SYSTEM", "MMC", ro="1")
        block(root, "mmcblk1", "mmcblk1p1", "VENDOR", "SD")
        assert fw.partition("system") == "mmcblk0p9"
        refuses("a partition on a memory card", fw.partition, "VENDOR")
        refuses("a partition that is not there", fw.partition, "NOTHING")
        fw.protect("mmcblk0p9")
        refuses("a partition the kernel still writes to", fw.protect, "mmcblk0p3")
        # files: links stay inside the partition
        android = os.path.join(root, "android")
        put(android + "/vendor/etc/wifi/mx140.bin", b"x")
        os.symlink("/etc/shadow", android + "/vendor/etc/wifi/evil")
        os.symlink("mx140.bin", android + "/vendor/etc/wifi/good")
        assert fw.inside(android, "vendor/etc/wifi/mx140.bin") and fw.inside(android, "vendor/etc/wifi/good")
        assert fw.inside(android, "vendor/etc/wifi/evil") is None and fw.inside(android, "../../../etc/passwd") is None
        # inside a kernel: the right one of two, plain and gzip
        data = bytes(range(256)) * 8
        entry = {"name": "a", "size": len(data), "head": data[:16].hex(), "sha256": hashlib.sha256(data).hexdigest(), "link": True}
        kernel = b"\1" * 5000 + data[:16] + b"\2" * 5000 + data + b"\3" * 100
        assert fw.find_embedded(kernel, entry) == data
        assert fw.find_embedded(kernel.replace(data, data[:-1] + b"!"), entry) is None
        packed = gzip.compress(kernel)
        head = (b"ANDROID!" + struct.pack("<10I", len(packed), 0, 0, 0, 0, 0, 0, 2048, 0, 0)).ljust(2048, b"\0")
        assert fw.kernel_of(head + packed + b"rest") == kernel
        assert fw.kernel_of(b"ANDROID!" + b"\xff" * 4096)[:8] == b"ANDROID!"
        record = {}
        fw.keep(dict(conf), entry, data, "test", record)
        assert fw.present(conf, entry, record)
        assert open(os.path.join(root, "usr/lib/firmware/a"), "rb").read() == data
        put(fw.target(conf, entry), data[:-1])      # a damaged copy is taken again
        assert not fw.present(conf, entry, record)
        # a file of a size that cannot be right is named, with what it is for
        class Here:
            def __init__(self, _name):
                pass
            __enter__ = lambda self: android        # noqa: E731
            __exit__ = lambda self, *_e: None       # noqa: E731
        fw.Mounted = Here
        odd = []
        want = {"name": "mx140.bin", "from": ["etc/wifi/mx140.bin"], "min": 100, "max": 200, "required": True, "for": "no Wi-Fi"}
        left = fw.copy_files(dict(conf, partition=[{"name": "SYSTEM", "roots": ["vendor"]}]), [want], {}, odd)
        assert left == [want] and odd == ["mx140.bin on SYSTEM has 1 bytes, not between 100 and 200, and was left out: no Wi-Fi"], odd
        for path in images:
            with open(path, "rb") as f:
                image = f.read()
            for e in conf["embedded"]:
                found = fw.find_embedded(fw.kernel_of(image), e) is not None
                print("%s: %s %s" % (os.path.basename(path), e["name"], "found" if found else "NOT found"))
                assert found
    print("test-firmware: good")


if __name__ == "__main__":
    main(sys.argv[1:])
