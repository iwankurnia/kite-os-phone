"""osinfo: what is on an ISO, the picker's list, defaults for this computer."""
import os

from kitemachines import osinfo

GiB = 1024 ** 3


def _iso(path, label):
    pvd = bytearray(2048)
    pvd[0] = 1
    pvd[1:6] = b"CD001"
    pvd[40:72] = label.encode("ascii").ljust(32)
    with open(path, "wb") as f:
        f.write(b"\0" * 16 * 2048 + bytes(pvd))


def test_volume_id_and_guess(tmp):
    path = os.path.join(tmp, "win.iso")
    _iso(path, "CCCOMA_X64FRE_EN-GB_DV9")
    assert osinfo.volume_id(path) == "CCCOMA_X64FRE_EN-GB_DV9"
    entry = osinfo.guess_from_label(osinfo.volume_id(path))
    assert entry and entry["windows"] and entry["tpm"]
    plain = os.path.join(tmp, "x.bin")
    with open(plain, "wb") as f:
        f.write(b"nothing")
    assert osinfo.volume_id(plain) == ""
    assert osinfo.identify(plain) is None


def test_defaults_on_a_small_laptop():
    win = osinfo.generic("windows")
    small = {"memory_bytes": 4 * GiB, "cpus": 2, "kvm": True}
    d = osinfo.defaults(win, small)
    assert d["memory_mib"] == 2048                         # half the computer, never more
    assert d["vcpus"] == 1
    assert d["firmware"] == "uefi" and d["secure_boot"] and d["tpm"]
    assert any("needs" in w and "memory" in w for w in d["warnings"])
    assert d["disk_gib"] >= 64


def test_defaults_linux_and_no_kvm():
    linux = osinfo.generic("linux")
    big = {"memory_bytes": 32 * GiB, "cpus": 16, "kvm": False, "kvm_reason": "Switched off."}
    d = osinfo.defaults(linux, big)
    assert d["memory_mib"] == 2048 and d["vcpus"] == 2 and not d["tpm"] and not d["secure_boot"]
    assert any("full speed" in w for w in d["warnings"])


def test_known_list_and_lookup():
    entries = osinfo.known()
    assert entries
    names = [e["name"] for e in entries]
    assert any("Debian" in n for n in names) and any("Windows" in n for n in names)
    deb = osinfo.get("debian13")
    assert deb and deb["family"] == "linux" and deb["virtio"]
    if osinfo.available():
        assert deb["id"] == "http://debian.org/debian/13"
        win = osinfo.get("http://microsoft.com/win/11")
        assert win["windows"] and win["tpm"] and win["efi"] == "yes" and win["ram_min"] >= 4 * GiB
        assert osinfo.known("debian 13")[0]["short_id"] == "debian13"
    else:
        print("     libosinfo missing: the built-in table was used")


def test_pick_from_sums():
    sums = """aa  debian-edu-13.2.0-amd64-netinst.iso
%s  debian-13.2.0-amd64-netinst.iso
%s  debian-13.10.0-amd64-netinst.iso
""" % ("1" * 64, "2" * 64)
    fname, digest = osinfo.pick_from_sums(sums, osinfo.DOWNLOADS[0]["pattern"])
    assert fname == "debian-13.10.0-amd64-netinst.iso" and digest == "2" * 64
    assert osinfo.pick_from_sums("", "x") is None


def test_download_checks_the_sum(tmp):
    src = os.path.join(tmp, "src.bin")
    with open(src, "wb") as f:
        f.write(b"x" * 3000)
    import hashlib
    good = hashlib.sha256(b"x" * 3000).hexdigest()
    seen = []
    out = osinfo.download("file://" + src, os.path.join(tmp, "a", "out.bin"),
                          progress=lambda d, t: seen.append(d), sha256=good)
    assert os.path.getsize(out) == 3000 and seen[-1] == 3000
    try:
        osinfo.download("file://" + src, os.path.join(tmp, "b.bin"), sha256="0" * 64)
    except OSError:
        assert not os.path.exists(os.path.join(tmp, "b.bin.part"))
    else:
        raise AssertionError("a wrong checksum must fail")


def test_windows_11_gets_its_minimum_on_8_gb():
    d = osinfo.defaults(osinfo.generic("windows"), {"memory_bytes": 8 * GiB - 512 * 1024 ** 2, "cpus": 8,
                                                    "kvm": True})
    assert d["memory_mib"] == 4096                       # its installer refuses less
    assert d["notes"] and not any("TPM" in w for w in d["warnings"])
