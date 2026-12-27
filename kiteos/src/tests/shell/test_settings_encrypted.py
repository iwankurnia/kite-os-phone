"""Settings > About: "Disk encryption" (kitesettings.sysinfo.encrypted), on made-up folders of /sys."""
import os
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "lib", "kite"))
sys.path[:0] = [os.path.join(ROOT, "shell"), os.path.join(ROOT, "ui")]
pytest.importorskip("gi")
from kitesettings import sysinfo  # noqa: E402


def block(tmp_path, name, uuid=None, on=()):
    folder = tmp_path / "class" / "block" / name
    (folder / "slaves").mkdir(parents=True)
    for other in on:
        (folder / "slaves" / other).mkdir()
    if uuid:
        (folder / "dm").mkdir()
        (folder / "dm" / "uuid").write_text(uuid + "\n")


def asked(tmp_path, source):
    mounts = tmp_path / "mounts"
    mounts.write_text("proc /proc proc rw 0 0\n%s / ext4 rw 0 0\n" % source)
    return sysinfo.encrypted("/", str(tmp_path), str(mounts))


def test_plain_encrypted_and_under_lvm(tmp_path):
    block(tmp_path, "kite1")
    block(tmp_path, "kite2", "CRYPT-LUKS2-0123-luks", ["kite1"])
    block(tmp_path, "kite3", "LVM-abc", ["kite2"])
    block(tmp_path, "kite4", "LVM-def", ["kite1"])
    assert asked(tmp_path, "/dev/kite1") is False
    assert asked(tmp_path, "/dev/kite2") is True
    assert asked(tmp_path, "/dev/kite3") is True
    assert asked(tmp_path, "/dev/kite4") is False


def test_not_known_is_no_answer(tmp_path):
    assert asked(tmp_path, "overlay") is None               # a live stick, a container
    assert asked(tmp_path, "/dev/nowhere") is None
    assert sysinfo.encrypted("/", str(tmp_path), str(tmp_path / "none")) is None
