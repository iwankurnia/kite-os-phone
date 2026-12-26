"""KiteOS Files: special places and pseudo file systems (kitefiles/places.py),
and that a search never walks into /proc, /sys or /dev and always ends."""
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "apps"))

from kitefiles import places, search  # noqa: E402

MOUNTS = """\
overlay / overlay rw,relatime 0 0
proc /proc proc rw,nosuid 0 0
sysfs /sys sysfs ro 0 0
cgroup /sys/fs/cgroup cgroup2 ro 0 0
tmpfs /dev tmpfs rw 0 0
devpts /dev/pts devpts rw 0 0
/dev/sda1 /media/kite/My\\040Stick vfat rw 0 0
tmpfs /run/user/1000 tmpfs rw 0 0
binfmt_misc /proc/sys/fs/binfmt_misc binfmt_misc rw 0 0
"""


def test_special_locations():
    for arg, want in (("computer:", "computer:"), ("computer:///", "computer:"), ("trash:///", "trash:"),
                      ("recent:", "recent:"), ("computer:///x", None), ("/home", None), ("file:///", None),
                      ("", None), (None, None)):
        assert places.special_location(arg) == want, arg


def test_parse_mounts_decodes_spaces():
    m = places.parse_mounts(MOUNTS)
    assert ("/media/kite/My Stick", "vfat") in m and ("/proc", "proc") in m


def test_pseudo_mounts_and_paths():
    pseudo = places.pseudo_mounts(places.parse_mounts(MOUNTS))
    assert {"/proc", "/sys", "/sys/fs/cgroup", "/dev", "/dev/pts"} <= pseudo
    assert "/run/user/1000" not in pseudo and "/" not in pseudo
    for p in ("/proc", "/proc/1/task", "/sys/class/power_supply", "/dev/pts/0", "/dev"):
        assert places.is_pseudo(p, pseudo), p
    for p in ("/", "/home/kite", "/process", "/system", "/devices", "/media/kite/My Stick", "trash:", ""):
        assert not places.is_pseudo(p, pseudo), p


def test_unreadable_mounts_still_know_proc_sys_dev(tmp_path):
    got = places.system_pseudo(str(tmp_path / "missing"), refresh=True)
    assert {"/proc", "/sys", "/dev"} <= set(got)
    places.system_pseudo(refresh=True)


def test_search_never_enters_pseudo_folders(tmp_path):
    (tmp_path / "proc" / "1" / "task").mkdir(parents=True)
    (tmp_path / "proc" / "1" / "task" / "match-deep").write_text("x")
    (tmp_path / "proc" / "match-top").write_text("x")
    (tmp_path / "home").mkdir()
    (tmp_path / "home" / "match.txt").write_text("x")
    skip = {str(tmp_path / "proc")}
    found = [p for b in search.walk(str(tmp_path), "match", skip=skip) for p in b]
    assert found == [str(tmp_path / "home" / "match.txt")]
    # Searching inside a pseudo folder itself lists its own names, nothing deeper.
    inside = [p for b in search.walk(str(tmp_path / "proc"), "match", skip=skip) for p in b]
    assert inside == [str(tmp_path / "proc" / "match-top")]


def test_search_always_ends(tmp_path):
    for i in range(30):
        (tmp_path / ("d%02d" % i) / "sub").mkdir(parents=True)
    found = [p for b in search.walk(str(tmp_path), "nothing-matches", max_folders=10) for p in b]
    assert found == []
    seen = [p for b in search.walk(str(tmp_path), "d", max_folders=1) for p in b]
    assert len(seen) == 30          # the root's own names, no folder below it


def test_which_drive_a_folder_is_on(tmp_path):
    info = tmp_path / "mountinfo"
    info.write_text("22 1 8:2 / / rw - ext4 /dev/sda2 rw\n"
                    "40 22 8:17 / /media/k/MY\\040STICK rw shared:9 - vfat /dev/sdb1 rw\n"
                    "41 22 0:50 / /media/k/MY\\040STICK/inside rw - fuseblk /dev/sdc1 rw\n")
    m = lambda p: places.mount_of(p, str(info))                 # noqa: E731
    assert m("/home/k") == ("/", "ext4", "/dev/sda2")
    assert m("/media/k/MY STICK/a/b") == ("/media/k/MY STICK", "vfat", "/dev/sdb1")
    assert m("/media/k/MY STICKER") == ("/", "ext4", "/dev/sda2")
    assert m("/media/k/MY STICK/inside") == ("/media/k/MY STICK/inside", "fuseblk", "/dev/sdc1")
    assert places.mount_of("/home", str(tmp_path / "missing")) == ("/", "", "")


def test_which_drives_can_be_pulled_out(tmp_path, monkeypatch):
    sys_, blocks = tmp_path / "sys", tmp_path / "sys" / "class" / "block"
    blocks.mkdir(parents=True)
    for name, path, files in (("nvme0n1p2", "pci/nvme/nvme0n1/nvme0n1p2", {}),
                              ("sdb1", "pci/usb1/1-2/sdb/sdb1", {}),
                              ("mmcblk0p1", "pci/mmc0/mmcblk0/mmcblk0p1", {"../removable": "0", "../device/type": "MMC"}),
                              ("mmcblk1p1", "pci/mmc1/mmcblk1/mmcblk1p1", {"../removable": "0", "../device/type": "SD"}),
                              ("dm-0", "virtual/dm-0", {"slaves/sdb1": ""}), ("dm-1", "virtual/dm-1", {"slaves/nvme0n1p2": ""})):
        d = sys_ / "devices" / path
        d.mkdir(parents=True)
        for file, text in files.items():
            (d / file).parent.mkdir(parents=True, exist_ok=True)
            (d / file).write_text(text + "\n")
        (blocks / name).symlink_to(d)
    monkeypatch.setattr(places, "SYS", str(sys_))
    got = {}
    for name in ("nvme0n1p2", "sdb1", "mmcblk0p1", "mmcblk1p1", "dm-0", "dm-1"):
        monkeypatch.setattr(places, "mount_of", lambda _p, n=name: ("/x", "ext4", "/dev/" + n))
        got[name] = places.can_be_pulled_out("/x")
    assert got == {"nvme0n1p2": False, "sdb1": True, "mmcblk0p1": False, "mmcblk1p1": True, "dm-0": True, "dm-1": False}


def test_where_a_tab_goes_when_its_folder_is_gone(tmp_path):
    (tmp_path / "a").mkdir()
    assert places.nearest(str(tmp_path / "a" / "b" / "c")) == str(tmp_path / "a")
    assert places.nearest("/nothing-like-this/deep") is None and places.nearest("/media/nobody-x/STICK/dir") is None
