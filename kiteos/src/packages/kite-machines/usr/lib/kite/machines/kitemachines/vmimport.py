"""Import a VMware virtual machine (.vmx + .vmdk) into KiteOS Machines (no GTK).

    vm = parse_vmx(path)        -> dict (below); raises ImportProblem with a
                                   reason for people (encrypted, no disk ...)
    spec = to_spec(vm)          -> a vmxml spec (disks still VMware's)
    name = import_vmx(manager, path, progress=None, cancel=None, name=None)
                                   converts every disk to qcow2 in the
                                   manager's images folder (qemu-img convert,
                                   PROGRESS(fraction, text)) and defines it

parse_vmx gives: name, guest_os (VMware's guestOS), os_id, os_name, windows,
memory_mib, vcpus, firmware ("uefi"/"bios"), secure_boot, tpm, disks
[{key ("scsi0:0"), path, capacity (bytes), descriptor (text or None),
extents [paths]}], cdroms [paths], nic (VMware's virtualDev), network
(connectionType), shared_folders [{path, name}], encrypted (bool), notes.

What changes on the way, and why: disks go on SATA, and Windows gets an
e1000e network card, because a guest installed on VMware has drivers for
neither virtio nor VMware's controllers once on QEMU (SATA and e1000e are in
every Windows and in nearly every Linux initramfs). Install the virtio
drivers later and switch if you like. VMware's UEFI variables and TPM are not
carried over (the TPM is encrypted by VMware): the guest sees a fresh TPM,
and BitLocker asks for its recovery key once. VMware snapshots are folded
into one disk (qemu-img follows the chain from the current .vmdk).
"""
import os
import re
import struct

from . import virt, vmxml

# VMware guestOS -> (libosinfo short id, name)
GUEST_OS = {
    "windows11-64": ("win11", "Windows 11"), "windows12-64": ("win11", "Windows 11"),
    "windows9-64": ("win10", "Windows 10"), "windows9": ("win10", "Windows 10"),
    "windows8-64": ("win8.1", "Windows 8.1"), "windows8": ("win8.1", "Windows 8.1"),
    "windows7-64": ("win7", "Windows 7"), "windows7": ("win7", "Windows 7"),
    "windows2019srv-64": ("win2k19", "Windows Server 2019"),
    "windows2019srvnext-64": ("win2k22", "Windows Server 2022"),
    "windows2022srvnext-64": ("win2k25", "Windows Server 2025"),
    "debian13-64": ("debian13", "Debian 13"), "debian12-64": ("debian12", "Debian 12"),
    "debian11-64": ("debian11", "Debian 11"), "debian10-64": ("debian10", "Debian 10"),
    "ubuntu-64": ("linux2024", "Ubuntu"), "ubuntu": ("linux2024", "Ubuntu"),
    "fedora-64": ("linux2024", "Fedora Linux"), "centos-64": ("linux2022", "CentOS"),
    "rhel9-64": ("rhel9.6", "Red Hat Enterprise Linux 9"), "rhel8-64": ("rhel8.10", "Red Hat Enterprise Linux 8"),
    "almalinux-64": ("almalinux9", "AlmaLinux"), "rockylinux-64": ("rocky9", "Rocky Linux"),
    "opensuse-64": ("opensuse15.6", "openSUSE"), "arch-64": ("archlinux", "Arch Linux"),
    "other6xlinux-64": ("linux2024", "Linux"), "other5xlinux-64": ("linux2022", "Linux"),
    "other4xlinux-64": ("linux2020", "Linux"), "other3xlinux-64": ("linux2016", "Linux"),
    "otherlinux-64": ("linux2022", "Linux"), "otherlinux": ("linux2022", "Linux"),
    "freebsd14-64": ("freebsd14.3", "FreeBSD 14"), "freebsd13-64": ("freebsd13.4", "FreeBSD 13"),
}
DISK_BUSES = ("scsi", "sata", "nvme", "ide")
CDROM_TYPES = ("cdrom-image", "atapi-cdrom", "cdrom-raw")


class ImportProblem(virt.Error):
    """The machine cannot be imported; str() says why."""


def _bool(value):
    return str(value).strip().lower() in ("true", "yes", "1", "on")


def read_vmx(path):
    """The .vmx as a dict of lower-case keys to values (quotes removed)."""
    try:
        with open(path, "rb") as f:
            raw = f.read(4 * 1024 * 1024)
    except OSError as e:
        raise ImportProblem("Could not read %s: %s" % (os.path.basename(path), e.strerror))
    text = raw.decode("utf-8", "replace")
    enc = re.search(r'^\.encoding\s*=\s*"([^"]+)"', text, re.M)
    if enc and enc.group(1).lower() not in ("utf-8", "utf8"):
        try:
            text = raw.decode(enc.group(1))
        except (LookupError, UnicodeDecodeError):
            pass
    values = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
            value = value[1:-1]
        # VMware escapes "|22" for a quote and "|7C" for a bar
        value = re.sub(r"\|([0-9A-Fa-f]{2})", lambda m: chr(int(m.group(1), 16)), value)
        values[key.strip().lower()] = value
    return values


def read_vmdk(path):
    """(capacity bytes, descriptor text or None, [extent paths]) of a .vmdk:
    a text descriptor (split or flat disks) or a monolithic sparse file
    (with its descriptor inside)."""
    try:
        with open(path, "rb") as f:
            head = f.read(512)
            if head[:4] == b"KDMV":
                capacity = struct.unpack("<Q", head[12:20])[0] * 512
                desc_offset, desc_size = struct.unpack("<QQ", head[28:44])
                desc = None
                if desc_offset and desc_size:
                    f.seek(desc_offset * 512)
                    desc = f.read(min(desc_size * 512, 65536)).split(b"\0")[0].decode("utf-8", "replace")
                return capacity, desc, [path]
            if head[:4] == b"COWD":
                return struct.unpack("<I", head[8:12])[0] * 512, None, [path]
            f.seek(0)
            text = f.read(65536).decode("utf-8", "replace")
    except OSError as e:
        raise ImportProblem("Could not read the disk %s: %s" % (os.path.basename(path), e.strerror))
    if "Disk DescriptorFile" not in text and not re.search(r"^createType", text, re.M):
        raise ImportProblem("%s is not a VMware disk." % os.path.basename(path))
    folder = os.path.dirname(path)
    capacity, extents = 0, []
    for m in re.finditer(r'^\s*(RW|RDONLY|NOACCESS)\s+(\d+)\s+(\w+)(?:\s+"([^"]+)")?', text, re.M):
        capacity += int(m.group(2)) * 512
        if m.group(4):
            extents.append(os.path.join(folder, m.group(4)))
    return capacity, text, extents


def _disk_keys(values):
    keys = []
    for key in values:
        m = re.fullmatch(r"(%s)(\d+):(\d+)\.filename" % "|".join(DISK_BUSES), key)
        if m:
            keys.append((m.group(1), int(m.group(2)), int(m.group(3))))
    keys.sort(key=lambda k: (DISK_BUSES.index(k[0]), k[1], k[2]))
    return ["%s%d:%d" % k for k in keys]


def parse_vmx(path):
    values = read_vmx(path)
    folder = os.path.dirname(os.path.abspath(path))
    if any(k.startswith("encryption.") for k in values) or values.get("dataFileKey".lower()):
        raise ImportProblem("This machine is encrypted by VMware. Remove its encryption in VMware "
                            "(VM > Settings > Options > Access Control) and import it again.")
    guest = values.get("guestos", "").lower()
    short, os_name = GUEST_OS.get(guest, (None, None))
    windows = guest.startswith("win")
    if short is None:
        if windows:
            short, os_name = "win10", "Windows"
        elif "linux" in guest or guest.startswith(("ubuntu", "debian", "fedora", "rhel", "centos")):
            short, os_name = "linux2022", "Linux"
        else:
            short, os_name = None, guest or "Unknown system"
    try:
        from . import osinfo
        entry = osinfo.get(short) if short else None
    except Exception:                       # libosinfo is optional here
        entry = None
    os_id = entry["id"] if entry else ""
    if entry and os_name in ("Linux", "Windows", "Ubuntu"):
        os_name = entry["name"] if os_name != "Ubuntu" else os_name
    try:
        memory = int(values.get("memsize", "1024"))
    except ValueError:
        memory = 1024
    try:
        vcpus = int(values.get("numvcpus", "1"))
    except ValueError:
        vcpus = 1
    disks, cdroms = [], []
    for key in _disk_keys(values):
        if values.get(key + ".present", "TRUE").lower() == "false":
            continue
        fname = values.get(key + ".filename", "")
        dtype = values.get(key + ".devicetype", "").lower()
        if dtype in CDROM_TYPES or fname.lower().endswith(".iso"):
            if fname and dtype == "cdrom-image":
                cdroms.append(fname if os.path.isabs(fname) else os.path.join(folder, fname))
            continue
        if not fname:
            continue
        disk_path = fname if os.path.isabs(fname) else os.path.join(folder, fname)
        if not os.path.isfile(disk_path):
            raise ImportProblem("The disk %s is missing next to the .vmx file." % fname)
        capacity, desc, extents = read_vmdk(disk_path)
        missing = [e for e in extents if not os.path.isfile(e)]
        if missing:
            raise ImportProblem("Part of the disk %s is missing: %s." % (fname, os.path.basename(missing[0])))
        disks.append({"key": key, "path": disk_path, "capacity": capacity, "descriptor": desc,
                      "extents": extents})
    if not disks:
        raise ImportProblem("This machine has no disk to import.")
    shared = []
    for key, value in values.items():
        m = re.fullmatch(r"sharedfolder(\d+)\.hostpath", key)
        if m and value:
            n = m.group(1)
            if values.get("sharedfolder%s.enabled" % n, "TRUE").lower() != "false":
                shared.append({"path": value, "name": values.get("sharedfolder%s.guestname" % n, "")})
    secure = _bool(values.get("uefi.securebootenabled", values.get("uefi.secureboot.enabled", "false")))
    return {
        "name": values.get("displayname") or os.path.splitext(os.path.basename(path))[0],
        "guest_os": guest, "os_id": os_id, "os_name": os_name or "", "windows": windows,
        "memory_mib": max(128, memory), "vcpus": max(1, vcpus),
        "firmware": "uefi" if values.get("firmware", "").lower() == "efi" else "bios",
        "secure_boot": secure, "tpm": _bool(values.get("vtpm.present", "false")),
        "disks": disks, "cdroms": cdroms,
        "nic": values.get("ethernet0.virtualdev", ""), "network": values.get("ethernet0.connectiontype", ""),
        "shared_folders": shared, "encrypted": False,
    }


def to_spec(vm, kvm=None):
    """A vmxml spec for the parsed machine VM (disk paths still the .vmdk)."""
    spec = vmxml.spec_defaults(
        name=vmxml.safe_name(vm["name"]), os_id=vm["os_id"], os_name=vm["os_name"], windows=vm["windows"],
        memory_mib=vm["memory_mib"], vcpus=vm["vcpus"], firmware=vm["firmware"],
        secure_boot=vm["secure_boot"] and vm["firmware"] == "uefi",
        tpm=vm["tpm"] or (vm["windows"] and vm["os_id"].endswith("/11")),
        nic_model="e1000e" if vm["windows"] else "virtio",
        video="virtio", kvm=virt.kvm_usable() if kvm is None else kvm)
    spec["disks"] = [{"path": d["path"], "bus": "sata", "format": "vmdk"} for d in vm["disks"]]
    spec["iso"] = None
    spec["cdrom"] = True
    share = next((s["path"] for s in vm["shared_folders"] if os.path.isdir(s["path"])), None)
    spec["shared_folder"] = share
    return spec


def import_vmx(manager, path, progress=None, cancel=None, name=None):
    """Convert and define the VMware machine at PATH; returns its name."""
    vm = parse_vmx(path)
    spec = to_spec(vm)
    spec["name"] = manager.unique_name(name or spec["name"])
    stem = vmxml.file_stem(spec["name"])
    total = float(sum(max(1, d["capacity"]) for d in vm["disks"]))
    done = 0.0
    made = []
    step = progress or (lambda _f, _t: None)
    try:
        for i, d in enumerate(vm["disks"]):
            dst = virt.unique_path(manager.images_dir, stem if i == 0 else "%s-%d" % (stem, i + 1))
            share = max(1, d["capacity"]) / total
            label = "Converting %s (%d of %d)" % (os.path.basename(d["path"]), i + 1, len(vm["disks"]))

            def on(fraction, base=done, share=share, label=label):
                step(base + fraction * share, label)
            on(0.0)
            virt.img_convert(d["path"], dst, src_fmt="vmdk", dst_fmt="qcow2", progress=on, cancel=cancel)
            made.append(dst)
            spec["disks"][i] = {"path": dst, "bus": "sata", "format": "qcow2"}
            done += share
        step(1.0, "Adding the machine")
        manager.create(spec)
    except BaseException:
        for p in made:
            try:
                os.remove(p)
            except OSError:
                pass
        raise
    return spec["name"]
