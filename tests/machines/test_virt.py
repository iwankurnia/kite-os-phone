"""virt: the manager, against libvirt's in-memory test driver (test:///default)
where libvirt is installed; the pure parts everywhere."""
import json
import os
import struct
import zlib

from kitemachines import virt, vmxml


def _libvirt():
    try:
        import libvirt  # noqa: F401
        return True
    except ImportError:
        print("     skipped: python3-libvirt is not installed here")
        return False


def test_default_uri_refused_in_tests():
    try:
        virt.Manager()
    except virt.Unavailable as e:
        assert str(e)
    else:
        raise AssertionError("KITE_MACHINES_NO_ENGINES must refuse qemu:///session")


def test_progress_parsing():
    assert virt.parse_progress("    (0.00/100%)\r    (12.50/100%)\r") == 0.125
    assert virt.parse_progress("nothing") is None


def test_ppm_to_png():
    w, h = 8, 4
    pixels = bytes([10, 20, 30]) * (w * h)
    ppm = b"P6\n# comment\n%d %d\n255\n" % (w, h) + pixels
    width, height, data = virt.parse_ppm(ppm)
    assert (width, height, data) == (w, h, pixels)
    png = virt.png_rgb(w, h, data, max_width=4)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    ihdr = png[16:24]
    assert struct.unpack(">II", ihdr) == (4, 2)
    idat_len = struct.unpack(">I", png[33:37])[0]
    raw = zlib.decompress(png[41:41 + idat_len])
    assert raw[:4] == b"\x00\x0a\x14\x1e"


def test_host_and_kvm_available():
    info = virt.host()
    assert info["memory_bytes"] > 0 and info["cpus"] >= 1
    ok, why = virt.kvm_available()
    assert ok == info["kvm"] and (ok or why)


def test_paused_file_round_trip():
    virt._write_paused({"uuids": ["a"], "uri": "x"})
    assert json.load(open(virt.paused_file()))["uuids"] == ["a"]
    assert virt._read_paused()["uuids"] == ["a"]
    os.remove(virt.paused_file())
    assert virt._read_paused() == {}


def _test_xml(name, disk=None):
    spec = dict(name=name, memory_mib=256, vcpus=1, firmware="bios", kvm=False,
                disks=[{"path": disk}] if disk else [], network="none")
    xml = vmxml.build(spec)
    # the test driver knows only domain type 'test' and no SPICE extras
    return xml.replace('type="qemu"', 'type="test"', 1)


def test_manager_on_the_test_driver(tmp):
    if not _libvirt():
        return
    m = virt.Manager("test:///default", events=False, images_dir=tmp)
    name = m.define_xml(_test_xml("kite-t1"))
    assert name == "kite-t1"
    names = [v["name"] for v in m.list()]
    assert "kite-t1" in names
    info = m.info("kite-t1")
    assert info["state"] == "off" and info["state_text"] == "Off" and info["memory_mib"] == 256
    m.start("kite-t1")
    assert m.state("kite-t1") == "running"
    m.pause("kite-t1")
    assert m.state("kite-t1") == "paused"
    m.resume("kite-t1")
    m.suspend("kite-t1")
    assert m.state("kite-t1") == "suspended" and m.info("kite-t1")["has_saved_state"]
    m.start("kite-t1")
    assert m.state("kite-t1") == "running"
    # Battery saver: pause what runs, remember it, resume only those
    paused = m.pause_all()
    assert "kite-t1" in paused and m.state("kite-t1") == "paused"
    assert os.path.isfile(virt.paused_file())
    assert "kite-t1" in m.resume_paused_by_us()
    assert m.state("kite-t1") == "running" and not os.path.exists(virt.paused_file())
    # settings wait for the next start while it runs
    assert m.set_vcpus("kite-t1", 2) is True
    assert m.set_memory("kite-t1", 512) is True
    m.force_off("kite-t1")
    assert m.spec("kite-t1")["vcpus"] == 2 and m.spec("kite-t1")["memory_mib"] == 512
    assert m.rename("kite-t1", "kite-t2") == "kite-t2"
    assert m.unique_name("kite-t2") == "kite-t2 2"
    m.delete("kite-t2")
    assert "kite-t2" not in [v["name"] for v in m.list()]
    try:
        m.info("kite-t2")
    except virt.Error as e:
        assert "kite-t2" in str(e)
    else:
        raise AssertionError("a deleted machine is gone")
    m.close()


def test_save_running_on_the_test_driver(tmp):
    if not _libvirt():
        return
    m = virt.Manager("test:///default", events=False, images_dir=tmp)
    m.define_xml(_test_xml("kite-s1"))
    m.start("kite-s1")
    saved = m.save_running()
    assert "kite-s1" in saved and m.state("kite-s1") == "suspended"
    m.delete("kite-s1")


def test_delete_leaves_a_disk_another_machine_needs(tmp):
    if not _libvirt():
        return
    def qcow2(name, backing=b""):
        path = os.path.join(tmp, name)
        with open(path, "wb") as f:
            f.write(b"QFI\xfb" + (3).to_bytes(4, "big") + (32 if backing else 0).to_bytes(8, "big") + len(backing).to_bytes(4, "big") + b"\0" * 12 + backing)
        return path
    base, top, both, own = qcow2("base.qcow2"), qcow2("top.qcow2", b"base.qcow2"), qcow2("both.qcow2"), qcow2("own.qcow2")
    assert virt.backing_file(top) == base and virt.backing_file(own) is None and virt.backing_file(os.path.join(tmp, "no")) is None
    m = virt.Manager("test:///default", events=False, images_dir=tmp)

    def make(name, *disks):
        spec = dict(name=name, memory_mib=256, vcpus=1, firmware="bios", kvm=False, disks=[{"path": d} for d in disks], network="none")
        return m.define_xml(vmxml.build(spec).replace('type="qemu"', 'type="test"', 1))
    make("kite-d1", base, both, own)
    make("kite-d2", top, both)
    assert m.owned_files("kite-d1") == [own]
    m.delete("kite-d1")
    assert sorted(os.listdir(tmp)) == ["base.qcow2", "both.qcow2", "top.qcow2"]
    assert m.owned_files("kite-d2") == [top, both]
    m.delete("kite-d2")
    assert os.listdir(tmp) == ["base.qcow2"]
    m.close()
