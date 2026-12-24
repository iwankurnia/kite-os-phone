"""vmxml: domain XML for new machines, parsing it back, changes."""
import xml.etree.ElementTree as ET

from kitemachines import vmxml


def _linux(**kw):
    spec = dict(name="Debian 13", os_id="http://debian.org/debian/13", os_name="Debian 13",
                memory_mib=2048, vcpus=2, disks=[{"path": "/vm/debian.qcow2"}], iso="/isos/debian.iso",
                firmware="uefi", kvm=True)
    spec.update(kw)
    return spec


def test_linux_machine_has_the_kite_devices():
    xml = vmxml.build(_linux())
    dom = ET.fromstring(xml)
    assert dom.get("type") == "kvm"
    assert dom.find("os").get("firmware") == "efi"
    assert dom.find("os/type").get("machine") == "q35"
    assert dom.find("cpu").get("mode") == "host-passthrough"
    disk = dom.find("devices/disk[@device='disk']")
    assert disk.find("target").get("bus") == "virtio" and disk.find("target").get("dev") == "vda"
    assert disk.find("driver").get("discard") == "unmap"
    cd = dom.find("devices/disk[@device='cdrom']")
    assert cd.find("source").get("file") == "/isos/debian.iso"
    assert cd.find("target").get("bus") == "sata"
    # the disk boots first, the installer after (an empty disk falls through)
    assert int(disk.find("boot").get("order")) < int(cd.find("boot").get("order"))
    iface = dom.find("devices/interface")
    assert iface.get("type") == "user" and iface.find("backend").get("type") == "passt"
    assert iface.find("model").get("type") == "virtio"
    g = dom.find("devices/graphics")
    assert g.get("type") == "spice" and g.find("listen").get("type") == "none"
    assert dom.find("devices/video/model").get("type") == "virtio"
    assert dom.find("devices/input[@type='tablet']").get("bus") == "usb"
    names = {c.find("target").get("name") for c in dom.findall("devices/channel")}
    assert names == {"com.redhat.spice.0", "org.qemu.guest_agent.0"}
    assert len(dom.findall("devices/redirdev")) == 2
    assert dom.find("devices/sound").get("model") == "ich9"
    assert dom.find("devices/audio").get("type") == "spice"
    assert dom.find("devices/rng").get("model") == "virtio"
    assert dom.find("devices/memballoon").get("freePageReporting") == "on"
    assert dom.find("features/kvm/poll-control").get("state") == "on"
    assert dom.find("devices/tpm") is None
    assert dom.find("memoryBacking") is None


def test_windows_11_gets_sata_e1000e_secure_boot_and_tpm():
    spec = dict(name="Windows 11", os_id="http://microsoft.com/win/11", windows=True, memory_mib=4096,
                vcpus=2, disks=[{"path": "/vm/w.qcow2"}], iso="/isos/win.iso", firmware="uefi",
                secure_boot=True, tpm=True, kvm=True)
    dom = ET.fromstring(vmxml.build(spec))
    assert dom.find("devices/disk[@device='disk']/target").get("bus") == "sata"
    assert dom.find("devices/disk[@device='disk']/target").get("dev") == "sda"
    assert dom.find("devices/disk[@device='cdrom']/target").get("dev") == "sdb"
    assert dom.find("devices/interface/model").get("type") == "e1000e"
    feats = {f.get("name"): f.get("enabled") for f in dom.findall("os/firmware/feature")}
    assert feats == {"secure-boot": "yes", "enrolled-keys": "yes"}
    assert dom.find("features/smm").get("state") == "on"
    assert dom.find("features/hyperv").get("mode") == "custom"
    assert dom.find("clock").get("offset") == "localtime"
    tpm = dom.find("devices/tpm")
    assert tpm.get("model") == "tpm-crb" and tpm.find("backend").get("version") == "2.0"


def test_without_kvm_it_is_tcg_and_has_no_kvm_only_parts():
    dom = ET.fromstring(vmxml.build(_linux(kvm=False, windows=True)))
    assert dom.get("type") == "qemu"
    assert dom.find("cpu").get("mode") == "maximum"
    assert dom.find("features/hyperv") is None
    assert dom.find("features/kvm") is None


def test_bios_machine_has_no_firmware_element():
    dom = ET.fromstring(vmxml.build(_linux(firmware="bios")))
    assert dom.find("os").get("firmware") is None
    assert dom.find("os/firmware") is None


def test_parse_round_trip():
    spec = _linux(forwards=[{"proto": "tcp", "host": 2222, "guest": 22}, {"proto": "udp", "host": 5353}],
                  shared_folder="/home/me/Shared", accel3d=True, tpm=True, secure_boot=True)
    back = vmxml.parse(vmxml.build(spec))
    assert back["name"] == "Debian 13"
    assert back["os_id"] == "http://debian.org/debian/13" and back["os_name"] == "Debian 13"
    assert back["memory_mib"] == 2048 and back["vcpus"] == 2
    assert back["firmware"] == "uefi" and back["secure_boot"] and back["tpm"]
    assert back["disks"][0]["path"] == "/vm/debian.qcow2" and back["disks"][0]["format"] == "qcow2"
    assert back["iso"] == "/isos/debian.iso"
    assert back["forwards"] == [{"proto": "tcp", "host": 2222, "guest": 22},
                                {"proto": "udp", "host": 5353, "guest": 5353}]
    assert back["shared_folder"] == "/home/me/Shared" and back["share_tag"] == vmxml.SHARE_TAG
    assert back["accel3d"] and back["kvm"] and not back["windows"]
    dom = ET.fromstring(vmxml.build(spec))
    assert dom.find("memoryBacking/source").get("type") == "memfd"
    assert dom.find("memoryBacking/access").get("mode") == "shared"


def test_parse_reads_units_and_libvirt_loader():
    xml = """<domain type='kvm'><name>old</name><uuid>1234</uuid>
      <memory unit='KiB'>1048576</memory><vcpu current='2'>4</vcpu>
      <os><type>hvm</type><loader readonly='yes' secure='yes' type='pflash'>/x/OVMF_CODE.fd</loader>
      <nvram>/n/old_VARS.fd</nvram></os><features><hyperv/></features>
      <devices><disk type='file' device='disk'><driver name='qemu' type='raw'/>
      <source file='/a.img'/><target dev='sda' bus='sata'/></disk></devices></domain>"""
    spec = vmxml.parse(xml)
    assert spec["memory_mib"] == 1024 and spec["vcpus"] == 2
    assert spec["firmware"] == "uefi" and spec["secure_boot"] and spec["nvram"] == "/n/old_VARS.fd"
    assert spec["windows"]                    # Hyper-V features say Windows
    assert spec["disks"][0]["format"] == "raw" and not spec["cdrom"]


def test_changes():
    xml = vmxml.build(_linux())
    xml = vmxml.set_vcpus(xml, 4)
    xml = vmxml.set_memory(xml, 3072)
    xml, target = vmxml.add_disk(xml, "/vm/data.qcow2")
    assert target == "vdb"
    xml = vmxml.set_cdrom(xml, None)
    xml = vmxml.set_forwards(xml, [{"proto": "tcp", "host": 8080, "guest": 80}])
    xml = vmxml.set_shared_folder(xml, "/srv/share")
    xml = vmxml.set_3d(xml, True)
    spec = vmxml.parse(xml)
    assert spec["vcpus"] == 4 and spec["memory_mib"] == 3072
    assert [d["path"] for d in spec["disks"]] == ["/vm/debian.qcow2", "/vm/data.qcow2"]
    assert spec["iso"] is None and spec["cdrom"]
    assert spec["forwards"] == [{"proto": "tcp", "host": 8080, "guest": 80}]
    assert spec["shared_folder"] == "/srv/share" and spec["accel3d"]
    xml = vmxml.set_shared_folder(xml, None)
    xml = vmxml.set_3d(xml, False)
    xml = vmxml.set_cdrom(xml, "/isos/other.iso")
    dom = ET.fromstring(xml)
    assert dom.find("memoryBacking") is None and dom.find("devices/filesystem") is None
    assert dom.find("devices/video/model/acceleration") is None
    assert dom.find("devices/graphics/gl").get("enable") == "no"
    assert vmxml.parse(xml)["iso"] == "/isos/other.iso"


def test_cdrom_added_when_missing_and_device_xml():
    xml = vmxml.build(_linux(cdrom=False, iso=None))
    assert ET.fromstring(xml).find("devices/disk[@device='cdrom']") is None
    device, existed = vmxml.cdrom_device(xml, "/x.iso")
    assert device is None and not existed
    xml = vmxml.set_cdrom(xml, "/x.iso")
    device, existed = vmxml.cdrom_device(xml, None)
    assert existed
    el = ET.fromstring(device)
    assert el.get("device") == "cdrom" and el.find("source") is None and el.find("target") is not None


def test_forwards_need_passt():
    xml = vmxml.build(_linux(network="user"))
    try:
        vmxml.set_forwards(xml, [{"proto": "tcp", "host": 1, "guest": 2}])
    except ValueError:
        pass
    else:
        raise AssertionError("SLIRP has no portForward")


def test_clone_drops_identity_and_moves_files():
    xml = vmxml.build(_linux(uuid="11111111-2222-3333-4444-555555555555", nvram="/n/a_VARS.fd"))
    dom = ET.fromstring(xml)
    ET.SubElement(dom.find("devices/interface"), "mac", address="52:54:00:aa:bb:cc")
    out = vmxml.clone(ET.tostring(dom, encoding="unicode"), "Copy",
                      {"/vm/debian.qcow2": ("/vm/copy.qcow2", "qcow2")}, "/n/copy_VARS.fd")
    dom = ET.fromstring(out)
    assert dom.findtext("name") == "Copy" and dom.find("uuid") is None
    assert dom.find("devices/interface/mac") is None
    assert dom.find("devices/disk[@device='disk']/source").get("file") == "/vm/copy.qcow2"
    assert dom.findtext("os/nvram") == "/n/copy_VARS.fd"
    # the ISO is shared, not copied
    assert dom.find("devices/disk[@device='cdrom']/source").get("file") == "/isos/debian.iso"


def test_names():
    assert vmxml.safe_name("  Win/11: test*  ") == "Win-11 test"
    assert vmxml.safe_name("***") == "Virtual machine"
    assert vmxml.file_stem("Debian 13 (copy)") == "Debian-13-copy"
