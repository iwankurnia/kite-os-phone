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
