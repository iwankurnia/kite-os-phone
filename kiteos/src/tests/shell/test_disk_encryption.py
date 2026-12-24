"""Full-disk encryption ("Encrypt" in the installer): what the ISO
carries, the installer's order and settings (its back end's --dry-run,
tests/install-dry-run.py), the installer step that keeps or
lets go of cryptsetup, kite-system's postinst for machines already installed,
GRUB's pointer on the EFI partition, and the tools that look for the disk the
system is on. Nothing here touches the real system: every path is in tmp_path
and apt-mark, dpkg-query, grub-probe, findmnt and lsblk are stand-ins."""
import importlib.machinery
import importlib.util
import os
import re
import stat
import subprocess
import sys

import pytest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
LIVE = os.path.join(REPO, "live", "config")
DRY = os.path.join(REPO, "tests", "install-dry-run.py")
INSTALLER = os.path.join(LIVE, "includes.chroot", "usr", "lib", "kite", "installer")
STEP = os.path.join(INSTALLER, "disk-encryption")
FINISH = os.path.join(INSTALLER, "finish-install")
POSTINST = os.path.join(REPO, "packages", "kite-system", "DEBIAN", "postinst")
STORAGE = os.path.join(REPO, "packages", "kite-storage", "usr", "sbin", "kite-storage")
APP_CENTRE = os.path.join(REPO, "packages", "kite-storage", "usr", "bin", "kite-app-centre")
TASKS = os.path.join(REPO, "packages", "kite-shell", "usr", "bin", "kite-tasks")

HEADER = """# /etc/crypttab: mappings for encrypted partitions.
#
# <name>               <device>                         <password> <options>
"""
ENTRY = ("luks-0b7e6c1e-8f0a-4f43-9d55-0c9a8c1a2b3c UUID=0b7e6c1e-8f0a-4f43-9d55-0c9a8c1a2b3c     "
         "/crypto_keyfile.bin luks,discard,keyscript=/bin/cat\n")


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def load(path, name):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


_DRY = {}


def dry_run(*flags):
    """The installer back end's lines for a fresh install (an empty disk,
    nothing run), as (step id, line) pairs: "$ <command>" for a command,
    "write <path> ..." and the file's lines for a file it writes."""
    if flags not in _DRY:
        r = subprocess.run([sys.executable, "-I", "-B", DRY] + list(flags), capture_output=True, text=True, timeout=120)
        assert r.returncode == 0, r.stderr
        out, step = [], ""
        for line in r.stdout.splitlines():
            if line.startswith("STEP "):
                step = line.split()[1]
            elif line.startswith("LOG "):
                out.append((step, line[4:]))
        _DRY[flags] = out
    return _DRY[flags]


def steps_of(lines):
    order = []
    for step, _ in lines:
        if step not in order:
            order.append(step)
    return order


def first(lines, pred):
    """Index of the first line that PRED accepts (it must be there)."""
    hits = [i for i, (step, text) in enumerate(lines) if pred(step, text)]
    assert hits, "not in the dry run"
    return hits[0]


NOTED = "   (a failure is only noted)"


def stubs(tmp_path, installed=("cryptsetup", "cryptsetup-initramfs"), apt_mark_rc=0):
    """A bin folder with dpkg-query (the named packages are installed) and an
    apt-mark that logs its arguments to tmp_path/calls."""
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    (tmp_path / "installed").write_text("".join(p + "\n" for p in installed))
    (b / "dpkg-query").write_text(
        '#!/bin/sh\nfor p in "$@"; do :; done\n'
        'if grep -qx "$p" "%s"; then printf "ii "; exit 0; fi\nexit 1\n' % (tmp_path / "installed"))
    (b / "apt-mark").write_text('#!/bin/sh\necho "apt-mark $*" >> "%s"\nexit %d\n' % (tmp_path / "calls", apt_mark_rc))
    for f in b.iterdir():
        f.chmod(0o755)
    return dict(os.environ, PATH="%s:%s" % (b, os.environ["PATH"]))


def calls(tmp_path):
    p = tmp_path / "calls"
    return p.read_text().splitlines() if p.exists() else []


# ------------------------------------------------------ what the ISO carries --
def test_iso_lists_cryptsetup_and_its_initramfs_part():
    """On the list, so they are installed by hand in the new system; before,
    cryptsetup came only with calamares-settings-debian and the installer's
    own autoremove purged it (2026-12-13)."""
    lines = [x.strip() for x in read(os.path.join(LIVE, "package-lists", "kite-base.list.chroot")).splitlines()]
    assert "cryptsetup" in lines and "cryptsetup-initramfs" in lines


def test_nothing_the_installer_removes_is_needed_to_open_the_disk():
    """The live packages the back end removes leave cryptsetup and busybox
    alone; only disk-encryption (apt-mark) decides whether autoremove takes
    cryptsetup, and no other step in the new system touches it."""
    lines = dry_run("--encrypt")
    remove = [t for s, t in lines if s == "cleanup" and "apt-get --purge -q -y remove" in t]
    assert len(remove) == 1
    words = re.findall(r"for p in (.*?); do", remove[0])[0].split()
    assert "live-boot" in words
    assert not [w for w in words if w.startswith(("cryptsetup", "busybox", "initramfs-tools"))], words
    for step, text in lines:
        if text.startswith("$ chroot /target ") and "disk-encryption" not in text:
            assert "cryptsetup" not in text and "apt-mark" not in text, (step, text)


def test_luks1_and_the_key_file_in_crypttab():
    """GRUB opens the root (/boot is in it): LUKS1 (GRUB has no Argon2); the
    start-up image reads the key file with keyscript=/bin/cat; discard lets
    the weekly fstrim reach the disk."""
    lines = dry_run("--encrypt")
    fmt = [t for s, t in lines if s == "format" and " luksFormat " in t]
    assert len(fmt) == 1 and "--type luks1" in fmt[0], fmt
    entries = [t for s, t in lines if s == "fstab" and t.startswith("luks-")]
    assert len(entries) == 1, entries
    assert entries[0].split()[2:] == ["/crypto_keyfile.bin", "luks,discard,keyscript=/bin/cat"], entries


def test_no_crypttab_entry_and_no_key_without_encryption():
    """crypttab gets only its commented header (so disk-encryption lets
    cryptsetup go); no key file, no LUKS, no GRUB_ENABLE_CRYPTODISK."""
    lines = dry_run()
    assert "keyfile" not in steps_of(lines)
    assert not [t for s, t in lines if "cryptsetup" in t or "GRUB_ENABLE_CRYPTODISK" in t or "crypto_keyfile" in t]
    start = first(lines, lambda s, t: s == "fstab" and t.startswith("write /target/etc/crypttab"))
    body = []
    for step, text in lines[start + 1:]:
        if step != "fstab" or text.startswith("write "):
            break
        body.append(text)
    assert body and all(not x.strip() or x.startswith("#") for x in body), body


# ------------------------------------------------------- the installer order --
def test_key_file_is_made_before_crypttab_is_written():
    """crypttab names /crypto_keyfile.bin and the start-up image takes the
    file in: it is added to the LUKS slot right after the copy, before the
    fstab step writes crypttab (Calamares' luksbootkeyfile before fstab)."""
    lines = dry_run("--encrypt")
    order = steps_of(lines)
    assert order.index("copy") < order.index("keyfile") < order.index("fstab")
    made = first(lines, lambda s, t: s == "keyfile" and t.startswith("write ") and "/target/crypto_keyfile.bin" in t)
    added = first(lines, lambda s, t: s == "keyfile" and t.startswith("$ cryptsetup luksAddKey ")
                  and t.endswith(" /target/crypto_keyfile.bin < (passphrase)"))
    hook = first(lines, lambda s, t: s == "keyfile" and t.startswith("write /target/usr/share/initramfs-tools/hooks/"))
    crypttab = first(lines, lambda s, t: s == "fstab" and t.startswith("write /target/etc/crypttab"))
    assert made < added < crypttab and hook < crypttab


def test_encryption_step_between_crypttab_and_the_clean_up():
    lines = dry_run("--encrypt")
    order = steps_of(lines)
    step = first(lines, lambda s, t: t == "$ chroot /target /usr/lib/kite/installer/disk-encryption" + NOTED)
    assert lines[step][0] == "cleanup"
    remove = first(lines, lambda s, t: s == "cleanup" and "apt-get --purge -q -y remove" in t)
    autoremove = first(lines, lambda s, t: s == "cleanup" and "apt-get --purge -q -y autoremove" in t)
    initramfs = first(lines, lambda s, t: t == "$ chroot /target update-initramfs -u -k all")
    assert order.index("fstab") < order.index("cleanup")
    assert step < remove < autoremove < initramfs
    # GRUB_ENABLE_CRYPTODISK before GRUB is installed
    cryptodisk = first(lines, lambda s, t: s == "bootloader" and t.endswith("GRUB_ENABLE_CRYPTODISK=y"))
    assert cryptodisk < first(lines, lambda s, t: t.startswith("$ chroot /target grub-install "))
    # the swap file and resume= are in place before the boot files are made
    hibernate = first(lines, lambda s, t: t.startswith("$ chroot /target /usr/sbin/kite-hibernate-setup --apply"))
    assert hibernate < cryptodisk < initramfs
    assert os.stat(STEP).st_mode & stat.S_IXUSR


# --------------------------------------------- the installer step itself --
def run_step(tmp_path, crypttab, **kw):
    env = stubs(tmp_path, **kw)
    root = tmp_path / "root"
    (root / "etc").mkdir(parents=True, exist_ok=True)
    if crypttab is not None:
        (root / "etc" / "crypttab").write_text(crypttab)
    env["KITE_ROOT"] = str(root)
    r = subprocess.run(["sh", STEP], env=env, capture_output=True, text=True)
    return r, root / "etc" / "initramfs-tools" / "conf.d" / "kite-encryption"


def test_step_encrypted_keeps_both_and_hides_the_start_up_image(tmp_path):
    r, umask = run_step(tmp_path, HEADER + ENTRY)
    assert r.returncode == 0
    assert calls(tmp_path) == ["apt-mark manual cryptsetup cryptsetup-initramfs"]
    assert re.search(r"^UMASK=0077$", umask.read_text(), re.M)
    assert "encrypted: keeping cryptsetup cryptsetup-initramfs" in r.stdout


@pytest.mark.parametrize("crypttab", [HEADER, "", None, "   \n#luks-x UUID=y none luks\n"])
def test_step_not_encrypted_leaves_them_to_the_clean_up(tmp_path, crypttab):
    """No entry (a commented header, an empty file or none): both go back to
    "automatic" and the clean-up step's autoremove takes them, as before
    KiteOS listed them."""
    r, umask = run_step(tmp_path, crypttab)
    assert r.returncode == 0
    assert calls(tmp_path) == ["apt-mark auto cryptsetup cryptsetup-initramfs"]
    assert not umask.exists()


def test_step_marks_only_what_is_installed(tmp_path):
    r, _ = run_step(tmp_path, HEADER, installed=("cryptsetup",))
    assert r.returncode == 0 and calls(tmp_path) == ["apt-mark auto cryptsetup"]


def test_step_encrypted_without_the_tools_warns_and_does_not_fail(tmp_path):
    r, umask = run_step(tmp_path, ENTRY, installed=())
    assert r.returncode == 0 and calls(tmp_path) == [] and "WARNING" in r.stdout
    assert umask.exists()


def test_step_never_fails_the_install(tmp_path):
    r, _ = run_step(tmp_path, ENTRY, apt_mark_rc=1)
    assert r.returncode == 0 and "could not mark" in r.stdout
    r, _ = run_step(tmp_path, HEADER, apt_mark_rc=100)
    assert r.returncode == 0


# ---------------------------------------- kite-system postinst (installed) --
def postinst_function(tmp_path):
    """keep_disk_encryption() and its CRYPTTAB, cut out of the postinst, with
    crypttab moved into tmp_path."""
    text = read(POSTINST)
    m = re.search(r"^CRYPTTAB=/etc/crypttab\nkeep_disk_encryption\(\) \{\n.*?^\}\n", text, re.M | re.S)
    assert m, "keep_disk_encryption() not found in the postinst"
    script = tmp_path / "fn.sh"
    script.write_text(m.group(0).replace("CRYPTTAB=/etc/crypttab", "CRYPTTAB=%s" % (tmp_path / "crypttab"))
                      + "keep_disk_encryption\nkeep_disk_encryption\necho done\n")
    return script


def run_postinst_fn(tmp_path, crypttab, **kw):
    env = stubs(tmp_path, **kw)
    if crypttab is not None:
        (tmp_path / "crypttab").write_text(crypttab)
    # sh -e, as the postinst runs: nothing in it may end the script
    return subprocess.run(["sh", "-e", str(postinst_function(tmp_path))], env=env, capture_output=True, text=True)


def test_postinst_is_called_on_configure():
    text = read(POSTINST)
    configure = re.search(r"^    configure\)\n(.*?)^        ;;", text, re.M | re.S).group(1)
    assert re.search(r"^        keep_disk_encryption$", configure, re.M)
    assert subprocess.run(["sh", "-n", POSTINST]).returncode == 0


def test_postinst_encrypted_marks_both_by_hand_every_time(tmp_path):
    r = run_postinst_fn(tmp_path, HEADER + ENTRY)
    assert r.returncode == 0 and r.stdout.strip() == "done"
    # idempotent: the same mark again on the next update, nothing else
    assert calls(tmp_path) == ["apt-mark manual cryptsetup cryptsetup-initramfs"] * 2


@pytest.mark.parametrize("crypttab", [HEADER, "", None])
def test_postinst_not_encrypted_changes_nothing(tmp_path, crypttab):
    r = run_postinst_fn(tmp_path, crypttab)
    assert r.returncode == 0 and r.stdout.strip() == "done" and calls(tmp_path) == []


def test_postinst_marks_only_installed_ones_and_never_fails(tmp_path):
    r = run_postinst_fn(tmp_path, ENTRY, installed=("cryptsetup",))
    assert r.returncode == 0 and calls(tmp_path) == ["apt-mark manual cryptsetup"] * 2
    (tmp_path / "calls").unlink()
    r = run_postinst_fn(tmp_path, ENTRY, installed=())
    assert r.returncode == 0 and calls(tmp_path) == []
    r = run_postinst_fn(tmp_path, ENTRY, apt_mark_rc=1)
    assert r.returncode == 0 and r.stdout.strip() == "done"


# --------------------------------------------- GRUB's pointer on the ESP --
def pointer(tmp_path, cryptodisk):
    b = tmp_path / "bin"
    b.mkdir()
    (b / "grub-probe").write_text('#!/bin/sh\ncase "$1" in --target=fs_uuid) echo 1234-ABCD ;; '
                                  '--target=cryptodisk_uuid) [ -n "%s" ] && echo %s ;; esac\nexit 0\n'
                                  % (cryptodisk, cryptodisk))
    (b / "grub-mkrelpath").write_text("#!/bin/sh\necho /boot/grub\n")
    for f in b.iterdir():
        f.chmod(0o755)
    efi = tmp_path / "efi"
    (efi / "KiteOS").mkdir(parents=True)
    (efi / "KiteOS" / "grubx64.efi").write_text("grub")
    (efi / "KiteOS" / "shimx64.efi").write_text("shim")
    env = dict(os.environ, PATH="%s:%s" % (b, os.environ["PATH"]), KITE_EFI_DIR=str(efi))
    assert subprocess.run(["sh", FINISH], env=env).returncode == 0
    return (efi / "debian" / "grub.cfg").read_text().splitlines()


def test_pointer_opens_an_encrypted_boot_first(tmp_path):
    lines = pointer(tmp_path, "0b7e6c1e8f0a4f439d550c9a8c1a2b3c")
    assert lines[0] == "cryptomount -u 0b7e6c1e8f0a4f439d550c9a8c1a2b3c"
    assert lines[1:] == ["search.fs_uuid 1234-ABCD root", "set prefix=($root)'/boot/grub'", "configfile $prefix/grub.cfg"]


def test_pointer_unencrypted_is_as_before(tmp_path):
    assert pointer(tmp_path, "") == ["search.fs_uuid 1234-ABCD root", "set prefix=($root)'/boot/grub'",
                                     "configfile $prefix/grub.cfg"]


# ------------------------------- the disk the system is on, through dm-crypt --
LSBLK_CRYPT = "luks-0b7e6c1e crypt\nnvme0n1p2      part\nnvme0n1        disk\n"


def test_app_centre_finds_the_disk_under_an_encrypted_root():
    ac = load(APP_CENTRE, "ac_crypt")
    assert ac.stack_disk(LSBLK_CRYPT) == "nvme0n1"
    assert ac.stack_disk("mmcblk0p2 part\nmmcblk0   disk\n") == "mmcblk0"
    assert ac.stack_disk("") == "" and ac.stack_disk(None) == ""


def test_app_centre_never_offers_the_system_disk_when_encrypted(monkeypatch):
    ac = load(APP_CENTRE, "ac_crypt2")
    lsblk_json = ('{"blockdevices": ['
                  '{"name": "/dev/nvme0n1", "type": "disk", "pkname": null, "tran": "nvme", "rm": false, "hotplug": true},'
                  '{"name": "/dev/nvme0n1p1", "size": "300M", "fstype": "vfat", "type": "part", "pkname": "/dev/nvme0n1"},'
                  '{"name": "/dev/nvme0n1p2", "size": "31G", "fstype": "crypto_LUKS", "type": "part", "pkname": "/dev/nvme0n1"},'
                  '{"name": "/dev/mapper/luks-0b7e6c1e", "size": "31G", "fstype": "ext4", "type": "crypt", "pkname": "/dev/nvme0n1p2"}]}')

    def run(argv, timeout=120, env=None):
        if argv[:2] == ["findmnt", "-n"]:
            return 0, ("/dev/mapper/luks-0b7e6c1e\n" if argv[-1] == "/" else ""), ""
        if argv[:2] == ["lsblk", "-nslo"]:
            return 0, LSBLK_CRYPT, ""
        if argv[:2] == ["lsblk", "-J"]:
            return 0, lsblk_json, ""
        return 1, "", ""
    monkeypatch.setattr(ac, "run", run)
    # an NVMe disk that says "hot-plug" would otherwise be offered: the root
    # disk is known, through the encryption, and left out
    assert ac.find_partitions() == []


def first_block_device():
    for name in sorted(os.listdir("/dev")):
        path = os.path.join("/dev", name)
        try:
            if stat.S_ISBLK(os.stat(path).st_mode):
                return path
        except OSError:
            pass
    return None


def test_kite_storage_root_disk_through_dm_crypt(tmp_path):
    dev = first_block_device()
    if not dev:
        pytest.skip("no block device in /dev to stand for the root (root_disk checks [ -b ])")
    b = tmp_path / "bin"
    b.mkdir()
    (b / "findmnt").write_text("#!/bin/sh\necho %s\n" % dev)
    (b / "lsblk").write_text('#!/bin/sh\necho "$*" >> "%s"\nprintf "%s"\n' % (tmp_path / "lsblk.args", LSBLK_CRYPT))
    for f in b.iterdir():
        f.chmod(0o755)
    env = dict(os.environ, PATH="%s:%s" % (b, os.environ["PATH"]))
    r = subprocess.run(["bash", "-c", '. "$1"; root_disk', "_", STORAGE], env=env, capture_output=True, text=True)
    assert r.stdout.strip() == "nvme0n1", r
    assert (tmp_path / "lsblk.args").read_text().split() == ["-nslo", "NAME,TYPE", dev]


def test_task_manager_system_disk_through_dm_crypt(tmp_path, monkeypatch):
    kt = load(TASKS, "kt_crypt")
    sys_ = tmp_path / "sys"
    proc = tmp_path / "proc"
    (proc / "self").mkdir(parents=True)
    (proc / "self" / "mounts").write_text("/dev/mapper/luks-0b7e6c1e / ext4 rw 0 0\n"
                                          "/dev/nvme0n1p1 /boot/efi vfat rw 0 0\n")
    disk = sys_ / "block" / "nvme0n1"
    for p in ("nvme0n1p1", "nvme0n1p2"):
        (disk / p).mkdir(parents=True)
        (disk / p / "partition").write_text("1\n")
    (disk / "size").write_text("67108864\n")
    (sys_ / "block" / "dm-0").mkdir()
    (sys_ / "block" / "dm-0" / "size").write_text("67000000\n")
    cls = sys_ / "class" / "block"
    cls.mkdir(parents=True)
    for p in ("nvme0n1p1", "nvme0n1p2"):
        os.symlink(disk / p, cls / p)
    os.symlink(disk, cls / "nvme0n1")
    # the mapper volume (luks-..., dm-0 on a real system) sits on nvme0n1p2
    for name in ("luks-0b7e6c1e", "dm-0"):
        (cls / name / "slaves").mkdir(parents=True)
        (cls / name / "slaves" / "nvme0n1p2").write_text("")
    monkeypatch.setattr(kt, "SYS", str(sys_))
    monkeypatch.setattr(kt, "PROC", str(proc))
    assert kt.block_name("/dev/mapper/luks-0b7e6c1e") == "nvme0n1p2"
    assert kt.block_name("/dev/nvme0n1p1") == "nvme0n1p1"
    assert kt.root_disk() == "nvme0n1"
    d = kt.disks()
    assert [(x["dev"], x["kind"]) for x in d] == [("nvme0n1", "system")]
    assert sorted(d[0]["mounts"]) == ["/", "/boot/efi"]


# ------------------------------------------------- the VM test's encrypted run --
def test_vm_test_has_an_encrypted_run_on_request_only():
    """workflow_dispatch input "encrypted" on both workflows; a tag build
    never runs it (its release waits for the VM test before it is Latest)."""
    vm = read(os.path.join(REPO, ".github", "workflows", "vm-test.yml"))
    assert re.search(r"^      encrypted:\n        description: .+\n        type: boolean\n        default: false$", vm, re.M)
    assert re.search(r"^      encrypted:\n        required: false\n        type: boolean\n        default: false$", vm, re.M)
    assert "KITE_VM_ENCRYPTED: ${{ inputs.encrypted && '1' || '0' }}" in vm
    iso = read(os.path.join(REPO, ".github", "workflows", "build-iso.yml"))
    assert re.search(r"^  workflow_dispatch:\n    inputs:\n      encrypted:\n", iso, re.M)
    assert "encrypted: ${{ github.event_name == 'workflow_dispatch' && inputs.encrypted == true }}" in iso
    ci = os.path.join(REPO, "tests", "vm", "ci-vm-test.sh")
    assert subprocess.run(["bash", "-n", ci]).returncode == 0
    text = read(ci)
    assert 'if [ "${KITE_VM_ENCRYPTED:-0}" = 1 ]; then' in text
    # the passphrase can be typed at GRUB (US layout, no shift)
    assert re.search(r"^CRYPT_PASSPHRASE=[a-z0-9]+$", text, re.M)
    # the encrypted part runs in a subshell and only ends itself on trouble
    assert "( crypt_phase ); left=$?" in text and 'if [ "$PHASE" = crypt ]; then' in text
