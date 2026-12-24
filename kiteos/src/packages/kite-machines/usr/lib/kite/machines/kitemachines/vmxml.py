"""Domain XML for KiteOS Machines' virtual machines (no GTK, no libvirt).

    build(spec)                  -> str   the libvirt domain XML of a new VM
    parse(xml)                   -> dict  a spec back from a domain's XML
    spec_defaults(**kw)          -> dict  a complete spec with KiteOS defaults

Changes to an existing machine's (inactive) XML; each returns the new XML:

    set_name(xml, name)
    set_vcpus(xml, n)            set_memory(xml, mib)
    add_disk(xml, path, bus=None, fmt="qcow2")    -> (xml, target)
    set_cdrom(xml, iso_or_None)  (adds a CD/DVD drive when there is none)
    cdrom_device(xml, iso_or_None) -> (device xml, existed): for a live
                                 updateDeviceFlags of the drive
    set_forwards(xml, [{"proto", "host", "guest"}])
    set_shared_folder(xml, path_or_None, tag=SHARE_TAG)
    set_3d(xml, on)
    clone(xml, name, disk_map, nvram=None)        new name, no UUID or MAC,
                                 disks and NVRAM moved to their copies
    set_disk_path(xml, old, new)

The spec (every key optional in build except name; see spec_defaults):

    name, title         the machine's name (libvirt's) and shown title
    os_id, os_name      the libosinfo id ("http://debian.org/debian/13") and
                        name; kept in <metadata> as virt-manager and Boxes do
    windows             True: SATA disk + e1000e (the installer has no virtio
                        drivers), Hyper-V enlightenments, local-time clock
    memory_mib, vcpus
    disks               [{"path", "bus" (virtio|sata|scsi), "format" (qcow2|raw),
                          "target" (filled in), "size_gib" (creation only),
                          "readonly"}]
    iso                 path of an ISO in the CD/DVD drive (None: empty drive)
    cdrom               False: no drive at all (default True)
    firmware            "bios" | "uefi"; secure_boot, tpm (TPM 2.0, swtpm)
    nvram               the UEFI variables file (parse; clone sets it)
    network             "passt" (default) | "user" (SLIRP) | "none"
    nic_model           "virtio" | "e1000e"
    forwards            [{"proto": "tcp"|"udp", "host": 8080, "guest": 80}]
    video               "virtio" | "qxl" | "vga"; accel3d (3D, off by default)
    shared_folder       a host folder shared with virtiofs (tag SHARE_TAG)
    kvm                 True: <domain type='kvm'>, else TCG ('qemu')
    uuid                (parse only)

Every machine gets: q35, SPICE with <listen type='none'/> (the screen is
reached only through virDomainOpenGraphicsFD: no TCP port), a USB tablet
(absolute pointer, needed on Wayland), the SPICE agent and QEMU guest agent
channels, two USB redirection slots, ich9 sound through SPICE, virtio RNG,
and a balloon with free page reporting (idle guest memory goes back to the
host). With a shared folder the memory is memfd-backed and shared, which
virtiofs needs.
"""
import copy
import re
import uuid as uuid_mod
import xml.etree.ElementTree as ET

LIBOSINFO_NS = "http://libosinfo.org/xmlns/libvirt/domain/1.0"
KITE_NS = "https://kiteos.org/xmlns/machines/1.0"
ET.register_namespace("libosinfo", LIBOSINFO_NS)
ET.register_namespace("kite", KITE_NS)

SHARE_TAG = "kite-share"
SECURE_BOOT_FEATURES = ("secure-boot", "enrolled-keys")


def spec_defaults(**kw):
    spec = {
        "name": "", "title": "", "os_id": "", "os_name": "", "windows": False,
        "memory_mib": 2048, "vcpus": 2, "disks": [], "iso": None, "cdrom": True,
        "firmware": "uefi", "secure_boot": False, "tpm": False, "nvram": None,
        "network": "passt", "nic_model": None, "forwards": [],
        "video": "virtio", "accel3d": False, "shared_folder": None, "kvm": True,
    }
    spec.update({k: v for k, v in kw.items() if v is not None or k in ("iso", "shared_folder", "nvram")})
    return spec


def _sub(parent, tag, text=None, **attrs):
    el = ET.SubElement(parent, tag, {k.rstrip("_"): str(v) for k, v in attrs.items() if v is not None})
    if text is not None:
        el.text = str(text)
    return el


def _target_names(bus):
    prefix = {"virtio": "vd", "sata": "sd", "scsi": "sd", "ide": "hd"}.get(bus, "sd")
    letters = "abcdefghijklmnopqrstuvwxyz"
    return [prefix + a for a in letters] + [prefix + a + b for a in letters for b in letters]


def _free_target(used, bus):
    for name in _target_names(bus):
        if name not in used:
            used.add(name)
            return name
    raise ValueError("no free disk name on bus %s" % bus)


def _disk_bus(spec):
    return "sata" if spec.get("windows") else "virtio"


# ------------------------------------------------------------------ build --
def build(spec):
    """The domain XML (str) of a new machine from SPEC."""
    spec = spec_defaults(**spec)
    if not spec["name"]:
        raise ValueError("a machine needs a name")
    kvm = bool(spec["kvm"])
    windows = bool(spec["windows"])
    uefi = spec["firmware"] == "uefi"
    secure = uefi and bool(spec["secure_boot"])

    dom = ET.Element("domain", type="kvm" if kvm else "qemu")
    _sub(dom, "name", spec["name"])
    if spec.get("uuid"):
        _sub(dom, "uuid", spec["uuid"])
    if spec.get("title"):
        _sub(dom, "title", spec["title"])
    meta = _sub(dom, "metadata")
    if spec.get("os_id"):
        lo = ET.SubElement(meta, "{%s}libosinfo" % LIBOSINFO_NS)
        ET.SubElement(lo, "{%s}os" % LIBOSINFO_NS, id=spec["os_id"])
    km = ET.SubElement(meta, "{%s}machine" % KITE_NS)
    ET.SubElement(km, "{%s}os" % KITE_NS, name=spec.get("os_name") or "",
                  windows="yes" if windows else "no")
    _sub(dom, "memory", int(spec["memory_mib"]), unit="MiB")
    _sub(dom, "currentMemory", int(spec["memory_mib"]), unit="MiB")
    if spec.get("shared_folder"):
        mb = _sub(dom, "memoryBacking")
        _sub(mb, "source", type="memfd")
        _sub(mb, "access", mode="shared")
    _sub(dom, "vcpu", int(spec["vcpus"]), placement="static")

    os_el = _sub(dom, "os", firmware="efi" if uefi else None)
    _sub(os_el, "type", "hvm", arch="x86_64", machine="q35")
    if uefi:
        fw = _sub(os_el, "firmware")
        for feature in SECURE_BOOT_FEATURES:
            _sub(fw, "feature", enabled="yes" if secure else "no", name=feature)
        if secure:
            _sub(os_el, "loader", secure="yes")
        if spec.get("nvram"):
            _sub(os_el, "nvram", spec["nvram"])
    _sub(os_el, "bootmenu", enable="no")

    feats = _sub(dom, "features")
    _sub(feats, "acpi")
    _sub(feats, "apic")
    if secure:
        _sub(feats, "smm", state="on")
    if windows and kvm:
        hv = _sub(feats, "hyperv", mode="custom")
        for name in ("relaxed", "vapic", "vpindex", "runtime", "synic", "stimer",
                     "frequencies", "tlbflush", "ipi"):
            _sub(hv, name, state="on")
        _sub(hv, "spinlocks", state="on", retries=8191)
    if kvm and not windows:
        # the guest's own idle polling off (cpuidle-haltpoll): calmer on battery
        k = _sub(feats, "kvm")
        _sub(k, "poll-control", state="on")
    _sub(feats, "vmport", state="off")

    # host-passthrough is KVM-only; TCG gets QEMU's richest model ("max")
    _sub(dom, "cpu", mode="host-passthrough" if kvm else "maximum", check="none", migratable="on" if kvm else None)
    clock = _sub(dom, "clock", offset="localtime" if windows else "utc")
    _sub(clock, "timer", name="rtc", tickpolicy="catchup")
    _sub(clock, "timer", name="pit", tickpolicy="delay")
    _sub(clock, "timer", name="hpet", present="no")
    if windows and kvm:
        _sub(clock, "timer", name="hypervclock", present="yes")
    _sub(dom, "on_poweroff", "destroy")
    _sub(dom, "on_reboot", "restart")
    _sub(dom, "on_crash", "destroy")
    pm = _sub(dom, "pm")
    _sub(pm, "suspend-to-mem", enabled="no")
    _sub(pm, "suspend-to-disk", enabled="no")

    dev = _sub(dom, "devices")
    used = set()
    boot = 1
    for disk in spec["disks"]:
        bus = disk.get("bus") or _disk_bus(spec)
        fmt = disk.get("format") or "qcow2"
        d = _sub(dev, "disk", type="file", device="disk")
        _sub(d, "driver", name="qemu", type=fmt, discard="unmap", detect_zeroes="unmap")
        _sub(d, "source", file=disk["path"])
        target = disk.get("target") or _free_target(used, bus)
        used.add(target)
        disk["target"] = target
        _sub(d, "target", dev=target, bus=bus)
        if disk.get("readonly"):
            _sub(d, "readonly")
        _sub(d, "boot", order=boot)
        boot += 1
    if spec.get("cdrom", True) or spec.get("iso"):
        # after the disks: an empty disk has nothing to boot, so the firmware
        # goes on to the installer; once installed, the disk boots first
        d = _sub(dev, "disk", type="file", device="cdrom")
        _sub(d, "driver", name="qemu", type="raw")
        if spec.get("iso"):
            _sub(d, "source", file=spec["iso"])
        _sub(d, "target", dev=_free_target(used, "sata"), bus="sata")
        _sub(d, "readonly")
        _sub(d, "boot", order=boot)

    _sub(dev, "controller", type="usb", model="qemu-xhci", ports=15)
    _sub(dev, "controller", type="virtio-serial", index=0)

    if spec["network"] != "none":
        iface = _sub(dev, "interface", type="user")
        if spec["network"] == "passt":
            _sub(iface, "backend", type="passt")
            _add_forwards(iface, spec.get("forwards") or [])
        model = spec.get("nic_model") or ("e1000e" if windows else "virtio")
        _sub(iface, "model", type=model)

    if spec.get("shared_folder"):
        _add_share(dev, spec["shared_folder"])

    # the pointer is a USB tablet (absolute: no grab, right on Wayland); the
    # keyboard stays QEMU's PS/2 one, which every firmware, installer and
    # initramfs can read (a USB keyboard takes the keys from it, and an
    # early boot without usbhid then hears nothing)
    _sub(dev, "input", type="tablet", bus="usb")
    g = _sub(dev, "graphics", type="spice")
    _sub(g, "listen", type="none")
    _sub(g, "image", compression="off")
    _sub(g, "gl", enable="yes" if spec.get("accel3d") else "no")
    video = _sub(dev, "video")
    vm = _sub(video, "model", type=spec.get("video") or "virtio", heads=1, primary="yes")
    if spec.get("accel3d") and (spec.get("video") or "virtio") == "virtio":
        _sub(vm, "acceleration", accel3d="yes")
    ch = _sub(dev, "channel", type="spicevmc")
    _sub(ch, "target", type="virtio", name="com.redhat.spice.0")
    ch = _sub(dev, "channel", type="unix")
    _sub(ch, "target", type="virtio", name="org.qemu.guest_agent.0")
    for _ in range(2):
        _sub(dev, "redirdev", bus="usb", type="spicevmc")
    snd = _sub(dev, "sound", model="ich9")
    _sub(snd, "audio", id=1)
    _sub(dev, "audio", id=1, type="spice")
    if spec.get("tpm"):
        tpm = _sub(dev, "tpm", model="tpm-crb")
        _sub(tpm, "backend", type="emulator", version="2.0")
    rng = _sub(dev, "rng", model="virtio")
    _sub(rng, "backend", "/dev/urandom", model="random")
    _sub(dev, "memballoon", model="virtio", freePageReporting="on")
    _indent(dom)
    return ET.tostring(dom, encoding="unicode")


def _add_forwards(iface, forwards):
    for f in forwards:
        proto = (f.get("proto") or "tcp").lower()
        pf = _sub(iface, "portForward", proto=proto)
        host, guest = int(f["host"]), int(f.get("guest") or f["host"])
        if host == guest:
            _sub(pf, "range", start=host)
        else:
            _sub(pf, "range", start=host, to=guest)


def _add_share(dev, path, tag=SHARE_TAG):
    fs = _sub(dev, "filesystem", type="mount", accessmode="passthrough")
    _sub(fs, "driver", type="virtiofs")
    _sub(fs, "source", dir=path)
    _sub(fs, "target", dir=tag)
    return fs


def _indent(elem, level=0):
    pad = "\n" + "  " * level
    if len(elem):
        if not (elem.text or "").strip():
            elem.text = pad + "  "
        for child in elem:
            _indent(child, level + 1)
        if not (child.tail or "").strip():
            child.tail = pad
    if level and not (elem.tail or "").strip():
        elem.tail = pad


# ------------------------------------------------------------------ parse --
def _mib(el):
    if el is None or not (el.text or "").strip():
        return 0
    value = int(el.text.strip())
    unit = (el.get("unit") or "KiB").lower()
    factor = {"b": 1, "bytes": 1, "kb": 1000, "k": 1024, "kib": 1024, "mb": 10 ** 6, "m": 1024 ** 2,
              "mib": 1024 ** 2, "gb": 10 ** 9, "g": 1024 ** 3, "gib": 1024 ** 3}.get(unit, 1024)
    return int(value * factor // (1024 ** 2))


def parse(xml):
    """A spec from a domain's XML (see the module's docstring)."""
    dom = ET.fromstring(xml)
    spec = spec_defaults()
    spec["name"] = dom.findtext("name") or ""
    spec["uuid"] = dom.findtext("uuid") or ""
    spec["title"] = dom.findtext("title") or ""
    spec["kvm"] = dom.get("type") == "kvm"
    lo = dom.find("metadata/{%s}libosinfo/{%s}os" % (LIBOSINFO_NS, LIBOSINFO_NS))
    spec["os_id"] = lo.get("id") if lo is not None else ""
    km = dom.find("metadata/{%s}machine/{%s}os" % (KITE_NS, KITE_NS))
    spec["os_name"] = km.get("name", "") if km is not None else ""
    windows = km is not None and km.get("windows") == "yes"
    if km is None:
        windows = "microsoft.com/win" in spec["os_id"] or dom.find("features/hyperv") is not None
    spec["windows"] = windows
    spec["memory_mib"] = _mib(dom.find("memory"))
    vcpu = dom.find("vcpu")
    spec["vcpus"] = int(vcpu.get("current") or vcpu.text) if vcpu is not None else 1
    os_el = dom.find("os")
    loader = os_el.find("loader") if os_el is not None else None
    uefi = os_el is not None and (os_el.get("firmware") == "efi" or
                                  (loader is not None and loader.get("type") == "pflash"))
    spec["firmware"] = "uefi" if uefi else "bios"
    secure = False
    if os_el is not None:
        for feat in os_el.findall("firmware/feature"):
            if feat.get("name") == "secure-boot" and feat.get("enabled") == "yes":
                secure = True
        if loader is not None and loader.get("secure") == "yes":
            secure = True
        spec["nvram"] = os_el.findtext("nvram") or None
    spec["secure_boot"] = uefi and secure
    spec["shared_folder"] = None
    disks, iso, has_cdrom = [], None, False
    dev = dom.find("devices")
    if dev is None:
        dev = ET.Element("devices")
    for d in dev.findall("disk"):
        src = d.find("source")
        path = None
        if src is not None:
            path = src.get("file") or src.get("dev") or src.get("name")
        tgt = d.find("target")
        drv = d.find("driver")
        if d.get("device") == "cdrom":
            has_cdrom = True
            if iso is None:
                iso = path
            continue
        if d.get("device", "disk") != "disk":
            continue
        disks.append({"path": path, "bus": tgt.get("bus") if tgt is not None else None,
                      "target": tgt.get("dev") if tgt is not None else None,
                      "format": drv.get("type") if drv is not None else "raw",
                      "readonly": d.find("readonly") is not None,
                      "shareable": d.find("shareable") is not None})
    spec["disks"] = disks
    spec["iso"] = iso
    spec["cdrom"] = has_cdrom
    forwards, network, nic = [], "none", None
    iface = dev.find("interface")
    if iface is not None:
        backend = iface.find("backend")
        if iface.get("type") == "user":
            network = "passt" if backend is not None and backend.get("type") == "passt" else "user"
        else:
            network = iface.get("type")
        model = iface.find("model")
        nic = model.get("type") if model is not None else None
        for pf in iface.findall("portForward"):
            for r in pf.findall("range"):
                start = int(r.get("start"))
                forwards.append({"proto": pf.get("proto", "tcp"), "host": start,
                                 "guest": int(r.get("to") or start)})
    spec["network"], spec["nic_model"], spec["forwards"] = network, nic, forwards
    for fs in dev.findall("filesystem"):
        drv = fs.find("driver")
        if drv is not None and drv.get("type") == "virtiofs":
            src = fs.find("source")
            spec["shared_folder"] = src.get("dir") if src is not None else None
            tgt = fs.find("target")
            spec["share_tag"] = tgt.get("dir") if tgt is not None else SHARE_TAG
            break
    video = dev.find("video/model")
    spec["video"] = video.get("type") if video is not None else "none"
    accel = dev.find("video/model/acceleration")
    gl = dev.find("graphics/gl")
    spec["accel3d"] = bool((accel is not None and accel.get("accel3d") == "yes") or
                           (gl is not None and gl.get("enable") == "yes"))
    spec["tpm"] = dev.find("tpm") is not None
    graphics = dev.find("graphics")
    spec["graphics"] = graphics.get("type") if graphics is not None else None
    return spec


# ---------------------------------------------------------------- changes --
def _tree(xml):
    return ET.fromstring(xml)


def _str(dom):
    return ET.tostring(dom, encoding="unicode")


def _devices(dom):
    dev = dom.find("devices")
    if dev is None:
        dev = ET.SubElement(dom, "devices")
    return dev


def set_name(xml, name):
    dom = _tree(xml)
    el = dom.find("name")
    el.text = name
    return _str(dom)


def set_vcpus(xml, n):
    dom = _tree(xml)
    el = dom.find("vcpu")
    if el is None:
        el = ET.SubElement(dom, "vcpu")
    el.text = str(int(n))
    el.attrib.pop("current", None)
    # a fixed topology from an import or virt-manager would contradict it
    cpu = dom.find("cpu")
    if cpu is not None:
        topo = cpu.find("topology")
        if topo is not None:
            cpu.remove(topo)
    return _str(dom)


def set_memory(xml, mib):
    dom = _tree(xml)
    for tag in ("memory", "currentMemory"):
        el = dom.find(tag)
        if el is None:
            el = ET.SubElement(dom, tag)
        el.text = str(int(mib))
        el.set("unit", "MiB")
    max_el = dom.find("maxMemory")
    if max_el is not None:
        dom.remove(max_el)
    return _str(dom)


def _used_targets(dev):
    return {t.get("dev") for t in dev.findall("disk/target") if t.get("dev")}


def _insert_disk(dev, disk_el):
    """Put a <disk> after the last one (libvirt keeps devices in order)."""
    kids = list(dev)
    last = max((i for i, el in enumerate(kids) if el.tag == "disk"), default=-1)
    dev.insert(last + 1, disk_el)


def add_disk(xml, path, bus=None, fmt="qcow2"):
    dom = _tree(xml)
    dev = _devices(dom)
    if bus is None:
        spec = parse(xml)
        buses = [d["bus"] for d in spec["disks"] if d.get("bus")]
        bus = buses[0] if buses else _disk_bus(spec)
    target = _free_target(_used_targets(dev), bus)
    d = ET.Element("disk", type="file", device="disk")
    _sub(d, "driver", name="qemu", type=fmt, discard="unmap", detect_zeroes="unmap")
    _sub(d, "source", file=path)
    _sub(d, "target", dev=target, bus=bus)
    _insert_disk(dev, d)
    return _str(dom), target


def remove_disk(xml, target):
    dom = _tree(xml)
    dev = _devices(dom)
    for d in dev.findall("disk"):
        t = d.find("target")
        if t is not None and t.get("dev") == target:
            dev.remove(d)
    return _str(dom)


def _cdrom_el(dev):
    for d in dev.findall("disk"):
        if d.get("device") == "cdrom":
            return d
    return None


def _set_cdrom_source(d, iso):
    src = d.find("source")
    if iso:
        if src is None:
            src = ET.Element("source")
            # <source> goes after <driver> (order matters to nobody but readers)
            d.insert(1 if d.find("driver") is not None else 0, src)
        src.attrib.clear()
        src.set("file", iso)
    elif src is not None:
        d.remove(src)


def set_cdrom(xml, iso):
    """ISO (a path) in the CD/DVD drive, or the drive emptied (None). A
    drive is added (SATA) when the machine has none."""
    dom = _tree(xml)
    dev = _devices(dom)
    d = _cdrom_el(dev)
    if d is None:
        if not iso:
            return _str(dom)
        d = ET.Element("disk", type="file", device="cdrom")
        _sub(d, "driver", name="qemu", type="raw")
        _sub(d, "target", dev=_free_target(_used_targets(dev), "sata"), bus="sata")
        _sub(d, "readonly")
        _insert_disk(dev, d)
    d.set("type", "file")
    _set_cdrom_source(d, iso)
    return _str(dom)


def cdrom_device(xml, iso):
    """The <disk device='cdrom'> element with ISO in it (or empty), as XML
    for virDomainUpdateDeviceFlags; and whether the machine had a drive."""
    dom = _tree(xml)
    d = _cdrom_el(_devices(dom))
    if d is None:
        return None, False
    d = copy.deepcopy(d)
    d.set("type", "file")
    _set_cdrom_source(d, iso)
    for drop in ("alias", "address"):
        el = d.find(drop)
        if el is not None and drop == "alias":
            d.remove(el)
    d.tail = None
    return ET.tostring(d, encoding="unicode"), True


def set_forwards(xml, forwards):
    dom = _tree(xml)
    dev = _devices(dom)
    iface = dev.find("interface")
    if iface is None:
        raise ValueError("this machine has no network")
    backend = iface.find("backend")
    if iface.get("type") != "user" or backend is None or backend.get("type") != "passt":
        if forwards:
            raise ValueError("port forwarding needs the machine's network to be passt")
    for pf in iface.findall("portForward"):
        iface.remove(pf)
    # portForward comes after backend and before model in libvirt's schema order;
    # libvirt reorders on define, but keep it tidy
    holder = ET.Element("x")
    _add_forwards(holder, forwards)
    pos = list(iface).index(backend) + 1 if backend is not None else 0
    for i, pf in enumerate(list(holder)):
        iface.insert(pos + i, pf)
    return _str(dom)


def set_shared_folder(xml, path, tag=SHARE_TAG):
    """Share PATH with the guest (virtiofs, mount tag TAG), or stop sharing
    (None). memfd shared memory goes with it: virtiofs cannot work without."""
    dom = _tree(xml)
    dev = _devices(dom)
    for fs in dev.findall("filesystem"):
        drv = fs.find("driver")
        if drv is not None and drv.get("type") == "virtiofs":
            dev.remove(fs)
    mb = dom.find("memoryBacking")
    if path:
        if mb is None:
            mb = ET.Element("memoryBacking")
            pos = [el.tag for el in dom].index("currentMemory") + 1 if dom.find("currentMemory") is not None else 3
            dom.insert(pos, mb)
        for tag_name in ("source", "access"):
            el = mb.find(tag_name)
            if el is not None:
                mb.remove(el)
        _sub(mb, "source", type="memfd")
        _sub(mb, "access", mode="shared")
        fs = _add_share(ET.Element("x"), path, tag)
        kids = list(dev)
        last = max((i for i, el in enumerate(kids) if el.tag in ("disk", "controller", "interface")), default=-1)
        dev.insert(last + 1, fs)
    elif mb is not None:
        for tag_name in ("source", "access"):
            el = mb.find(tag_name)
            if el is not None:
                mb.remove(el)
        if not len(mb):
            dom.remove(mb)
    return _str(dom)


def set_3d(xml, on):
    dom = _tree(xml)
    dev = _devices(dom)
    g = dev.find("graphics")
    if g is not None and g.get("type") == "spice":
        gl = g.find("gl")
        if gl is None:
            gl = ET.SubElement(g, "gl")
        gl.attrib.clear()
        gl.set("enable", "yes" if on else "no")
        if on:
            # GL needs the local display, never a port
            for listen in g.findall("listen"):
                listen.attrib.clear()
                listen.set("type", "none")
    model = dev.find("video/model")
    if model is not None:
        if on and model.get("type") != "virtio":
            model.attrib.clear()
            model.set("type", "virtio")
            model.set("heads", "1")
            model.set("primary", "yes")
        accel = model.find("acceleration")
        if accel is not None:
            model.remove(accel)
        if on:
            ET.SubElement(model, "acceleration", accel3d="yes")
    return _str(dom)


def set_disk_path(xml, old, new):
    dom = _tree(xml)
    for src in dom.findall("devices/disk/source"):
        if src.get("file") == old:
            src.set("file", new)
    return _str(dom)


def clone(xml, name, disk_map, nvram=None):
    """The XML of a copy of a machine: NAME, a new UUID (libvirt gives one),
    new MAC addresses, DISK_MAP {old path: new path, or (new path, format)}
    applied, the NVRAM file
    NVRAM (None: libvirt makes a fresh one from the template). Live-only
    parts (aliases, PCI addresses stay) are left to libvirt."""
    dom = _tree(xml)
    dom.find("name").text = name
    for tag in ("uuid", "title"):
        el = dom.find(tag)
        if el is not None:
            dom.remove(el)
    dom.attrib.pop("id", None)
    for iface in dom.findall("devices/interface"):
        mac = iface.find("mac")
        if mac is not None:
            iface.remove(mac)
    for disk in dom.findall("devices/disk"):
        src = disk.find("source")
        path = src.get("file") if src is not None else None
        if path in disk_map:
            new = disk_map[path]
            fmt = None
            if isinstance(new, tuple):
                new, fmt = new
            src.set("file", new)
            drv = disk.find("driver")
            if fmt and drv is not None:
                drv.set("type", fmt)
    os_el = dom.find("os")
    if os_el is not None:
        nv = os_el.find("nvram")
        if nv is not None:
            os_el.remove(nv)
        if nvram:
            _sub(os_el, "nvram", nvram)
    for el in dom.iter():
        for child in list(el):
            if child.tag == "alias":
                el.remove(child)
    return _str(dom)


# ---------------------------------------------------------------- helpers --
_NAME_OK = re.compile(r"[^A-Za-z0-9._ -]+")


def safe_name(text, fallback="Virtual machine"):
    """A machine name libvirt and file names accept: letters, digits, space,
    dot, dash and underscore; at most 60 characters."""
    name = _NAME_OK.sub("", (text or "").replace("/", "-")).strip(" .-")
    return name[:60].strip() or fallback


def file_stem(name):
    """NAME as a file name without spaces ("Debian 13" -> "Debian-13")."""
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("-.")
    return stem or "machine"


def new_uuid():
    return str(uuid_mod.uuid4())
