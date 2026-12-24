"""vmimport: reading VMware machines (.vmx, .vmdk) and converting them."""
import os
import shutil
import struct
import subprocess

from kitemachines import vmimport

VMX = """.encoding = "UTF-8"
config.version = "8"
displayName = "Ubuntu |22Dev|22"
guestOS = "ubuntu-64"
memsize = "4096"
numvcpus = "2"
firmware = "efi"
uefi.secureBoot.enabled = "TRUE"
sata0.present = "TRUE"
sata0:0.present = "TRUE"
sata0:0.fileName = "disk.vmdk"
sata0:1.present = "TRUE"
sata0:1.deviceType = "cdrom-image"
sata0:1.fileName = "/isos/ubuntu.iso"
ethernet0.virtualDev = "vmxnet3"
ethernet0.connectionType = "nat"
sharedFolder0.present = "TRUE"
sharedFolder0.enabled = "TRUE"
sharedFolder0.hostPath = "%s"
sharedFolder0.guestName = "work"
"""

DESCRIPTOR = """# Disk DescriptorFile
version=1
CID=fffffffe
parentCID=ffffffff
createType="twoGbMaxExtentSparse"

# Extent description
RW 4192256 SPARSE "disk-s001.vmdk"
RW 4192256 SPARSE "disk-s002.vmdk"
"""


def _write(path, text, mode="w"):
    with open(path, mode) as f:
        f.write(text)


def test_parse_vmx_with_split_disk(tmp):
    _write(os.path.join(tmp, "m.vmx"), VMX % tmp)
    _write(os.path.join(tmp, "disk.vmdk"), DESCRIPTOR)
    for part in ("disk-s001.vmdk", "disk-s002.vmdk"):
        _write(os.path.join(tmp, part), b"KDMV", "wb")
    vm = vmimport.parse_vmx(os.path.join(tmp, "m.vmx"))
    assert vm["name"] == 'Ubuntu "Dev"'
    assert vm["memory_mib"] == 4096 and vm["vcpus"] == 2
    assert vm["firmware"] == "uefi" and vm["secure_boot"] and not vm["windows"]
    assert len(vm["disks"]) == 1 and vm["disks"][0]["capacity"] == 2 * 4192256 * 512
    assert [os.path.basename(e) for e in vm["disks"][0]["extents"]] == ["disk-s001.vmdk", "disk-s002.vmdk"]
    assert vm["cdroms"] == ["/isos/ubuntu.iso"]
    assert vm["shared_folders"] == [{"path": tmp, "name": "work"}]
    spec = vmimport.to_spec(vm, kvm=False)
    assert spec["disks"][0]["bus"] == "sata" and spec["nic_model"] == "virtio"
    assert spec["shared_folder"] == tmp and spec["name"] == "Ubuntu Dev"


def test_missing_extent_is_named(tmp):
    _write(os.path.join(tmp, "m.vmx"), VMX % tmp)
    _write(os.path.join(tmp, "disk.vmdk"), DESCRIPTOR)
    _write(os.path.join(tmp, "disk-s001.vmdk"), b"KDMV", "wb")
    try:
        vmimport.parse_vmx(os.path.join(tmp, "m.vmx"))
    except vmimport.ImportProblem as e:
        assert "disk-s002.vmdk" in str(e)
    else:
        raise AssertionError("a missing part must be refused")


def test_encrypted_machine_is_refused(tmp):
    _write(os.path.join(tmp, "m.vmx"), VMX % tmp + 'encryption.keySafe = "vmware:key/list/..."\n')
    try:
        vmimport.parse_vmx(os.path.join(tmp, "m.vmx"))
    except vmimport.ImportProblem as e:
        assert "encrypted" in str(e)
    else:
        raise AssertionError("encrypted machines cannot be imported")


def test_monolithic_sparse_header(tmp):
    path = os.path.join(tmp, "mono.vmdk")
    header = b"KDMV" + struct.pack("<II", 1, 3) + struct.pack("<Q", 2097152) + struct.pack("<Q", 128)
    header += struct.pack("<QQ", 0, 0)
    _write(path, header + b"\0" * (512 - len(header)), "wb")
    capacity, desc, extents = vmimport.read_vmdk(path)
    assert capacity == 2097152 * 512 and extents == [path]


def test_windows_gets_sata_and_e1000e(tmp):
    vmx = VMX.replace('"ubuntu-64"', '"windows11-64"') % tmp
    _write(os.path.join(tmp, "w.vmx"), vmx + 'vtpm.present = "TRUE"\n')
    _write(os.path.join(tmp, "disk.vmdk"), DESCRIPTOR)
    for part in ("disk-s001.vmdk", "disk-s002.vmdk"):
        _write(os.path.join(tmp, part), b"KDMV", "wb")
    vm = vmimport.parse_vmx(os.path.join(tmp, "w.vmx"))
    assert vm["windows"] and vm["tpm"]
    spec = vmimport.to_spec(vm, kvm=True)
    assert spec["nic_model"] == "e1000e" and spec["disks"][0]["bus"] == "sata" and spec["tpm"]


def test_real_vmdk_converts_with_progress(tmp):
    if not shutil.which("qemu-img"):
        print("     skipped: no qemu-img here")
        return
    from kitemachines import virt
    vmdk = os.path.join(tmp, "disk.vmdk")
    subprocess.run(["qemu-img", "create", "-q", "-f", "vmdk", "-o", "subformat=twoGbMaxExtentSparse",
                    vmdk, "3G"], check=True)
    _write(os.path.join(tmp, "m.vmx"), VMX % tmp)
    vm = vmimport.parse_vmx(os.path.join(tmp, "m.vmx"))
    assert vm["disks"][0]["capacity"] == 3 * 1024 ** 3
    seen = []
    out = os.path.join(tmp, "out.qcow2")
    virt.img_convert(vmdk, out, src_fmt="vmdk", progress=seen.append)
    assert seen and seen[-1] == 1.0
    assert virt.img_info(out)["format"] == "qcow2"
