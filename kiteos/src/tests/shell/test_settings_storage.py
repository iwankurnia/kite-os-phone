"""Settings > Storage (owner, 2026-12-20: "like Windows' Settings > System >
Storage"): the category arithmetic, the scanner (symbolic links, other drives,
hard links, folders it cannot read, Stop), the unused-downloads filter and
what each clean-up would remove, all on made-up folders under tmp_path; then
the page itself built with HOME and XDG_* pointed at a scratch folder (needs a
display; skipped without one). Nothing here reads or writes the real home."""
import os
import stat
import sys
import threading
import time
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
PKG = os.path.join(ROOT, "packages", "kite-shell")
SHELL = os.path.join(PKG, "usr", "lib", "kite", "shell")
sys.path.insert(0, SHELL)
sys.path.insert(0, os.path.join(PKG, "usr", "lib", "kite", "ui"))

from kitesettings import storage as S  # noqa: E402


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    for name, sub in (("HOME", "home"), ("XDG_CONFIG_HOME", "home/.config"), ("XDG_DATA_HOME", "home/.local/share"),
                      ("XDG_CACHE_HOME", "home/.cache")):
        (tmp_path / sub).mkdir(parents=True, exist_ok=True)
        monkeypatch.setenv(name, str(tmp_path / sub))
    monkeypatch.setenv("KITE_APT_ARCHIVES", str(tmp_path / "apt-archives"))
    monkeypatch.setenv("KITE_STORAGE_TOOL", str(tmp_path / "no-kite-storage"))
    monkeypatch.setenv("KITE_CLEAN_APT", str(tmp_path / "no-kite-clean-apt"))
    return tmp_path


def write(path, size=0, age_days=0):
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    with open(str(path), "wb") as f:
        f.write(b"x" * size)
    if age_days:
        when = time.time() - age_days * 86400
        os.utime(str(path), (when, when))
    return str(path)


def blocks(path):
    return os.lstat(str(path)).st_blocks * 512


# ------------------------------------------------------------ arithmetic --
def test_system_is_what_is_left_and_never_negative():
    assert S.system_bytes(100, 30) == 70
    assert S.system_bytes(100, 100) == 0
    assert S.system_bytes(100, 250) == 0          # the Apps estimate can be over


def test_categories_add_up_and_order():
    m = S.Measure()
    m.drive = (1000, 600, 400)
    m.parts.update(apps_dpkg=100, apps_flatpak=50, documents=40, pictures=10, trash=5, cache=7, thumbnails=3,
                   apt=20, other=60)
    m.on_root.update(m.parts)
    sizes = m.categories()
    assert sizes["apps"] == 150 and sizes["temp"] == 35 and sizes["system"] == 0      # unknown until done
    m.done = True
    sizes = m.categories()
    assert sizes["system"] == 600 - sum(m.on_root.values())
    assert [c.key for c, _b in m.ordered()][:3] == ["system", "apps", "other"]
    # a home on another drive does not count against the system drive
    m.on_root["documents"] = 0
    assert m.categories()["system"] == 600 - (sum(m.parts.values()) - 40)


def test_every_category_has_a_title_and_symbolic_icon():
    keys = [c.key for c in S.CATEGORIES]
    assert len(keys) == len(set(keys))
    assert {"apps", "documents", "pictures", "videos", "music", "downloads", "desktop", "other", "temp",
            "system"} == set(keys)
    assert all(c.icon.endswith("-symbolic") and c.title for c in S.CATEGORIES)


def test_disk_usage_from_statvfs():
    st = types.SimpleNamespace(f_blocks=1000, f_bfree=300, f_bavail=250, f_frsize=4096)
    assert S.disk_usage("/", statvfs=lambda _p: st) == (1000 * 4096, 700 * 4096, 250 * 4096)

    def broken(_p):
        raise OSError("gone")
    assert S.disk_usage("/x", statvfs=broken) == (0, 0, 0)


# --------------------------------------------------------------- scanner --
def test_scan_buckets_and_symlinks_not_followed(tmp_path):
    root = tmp_path / "home"
    a = write(root / "Documents" / "a.txt", 10000)
    b = write(root / "notes.txt", 5000)
    big = write(tmp_path / "outside" / "big.bin", 200000)
    os.symlink(str(tmp_path / "outside"), str(root / "link-to-outside"))
    os.symlink(big, str(root / "Documents" / "link.bin"))
    t = S.scan(str(root), {str(root / "Documents"): "documents"}, default="other")
    assert t.bytes["documents"] >= blocks(a) and t.bytes["documents"] < 200000
    assert t.bytes["other"] >= blocks(b) and t.bytes["other"] < 200000
    assert t.files == 4                           # two files and two links (as links)


def test_scan_counts_a_hard_link_once(tmp_path):
    a = write(tmp_path / "d" / "a.bin", 64000)
    os.link(a, str(tmp_path / "d" / "b.bin"))
    seen = set()
    t = S.scan(str(tmp_path / "d"), seen=seen)
    # the file once (the folder's own blocks may or may not be counted, as the
    # file system reports them: overlayfs in CI differs from ext4 here)
    assert blocks(a) <= t.bytes[""] <= blocks(a) + blocks(tmp_path / "d") < 2 * blocks(a)
    # a second scan sharing SEEN does not count it again
    t2 = S.scan(str(tmp_path / "d"), seen=seen)
    assert t2.files == 0


def scan_as_nobody(folder):
    """S.scan(FOLDER) run by an account that cannot read everything: this
    one, or nobody when the tests run as root (CI), in a child process that
    enters FOLDER first (its parents may be closed to nobody) and drops root."""
    if os.geteuid() != 0:
        return S.scan(folder)
    import json
    import pwd
    who = pwd.getpwnam("nobody")
    read, write_end = os.pipe()
    pid = os.fork()
    if pid == 0:                                    # the child: never returns
        try:
            os.close(read)
            os.chdir(folder)
            os.setgroups([])
            os.setgid(who.pw_gid)
            os.setuid(who.pw_uid)
            t = S.scan(".")
            os.write(write_end, json.dumps([t.unreadable, t.files]).encode())
        finally:
            os._exit(0)
    os.close(write_end)
    with os.fdopen(read) as f:
        data = f.read()
    os.waitpid(pid, 0)
    unreadable, files = json.loads(data)
    return types.SimpleNamespace(unreadable=unreadable, files=files)


def test_scan_skips_unreadable_folders(tmp_path):
    write(tmp_path / "d" / "ok.txt", 100)
    locked = tmp_path / "d" / "locked"
    write(locked / "secret.txt", 100)
    os.chmod(str(tmp_path / "d"), 0o755)
    os.chmod(str(tmp_path / "d" / "ok.txt"), 0o644)
    os.chmod(str(locked), 0)
    try:
        t = scan_as_nobody(str(tmp_path / "d"))
    finally:
        os.chmod(str(locked), 0o755)
    assert t.unreadable == 1 and t.files == 1


def test_scan_does_not_enter_another_drive(tmp_path, monkeypatch):
    """A folder whose device differs (a drive mounted inside) is not entered."""
    write(tmp_path / "d" / "mnt" / "huge.bin", 300000)
    write(tmp_path / "d" / "mine.txt", 1000)
    real_scandir = os.scandir
    mount = str(tmp_path / "d" / "mnt")

    class Entry:
        def __init__(self, e):
            self._e, self.name, self.path = e, e.name, e.path

        def stat(self, follow_symlinks=True):
            st = self._e.stat(follow_symlinks=follow_symlinks)
            if self.path == mount:
                return types.SimpleNamespace(st_mode=st.st_mode, st_dev=st.st_dev + 1, st_ino=st.st_ino,
                                             st_nlink=st.st_nlink, st_blocks=st.st_blocks, st_size=st.st_size,
                                             st_mtime=st.st_mtime, st_atime=st.st_atime)
            return st

    class Wrapper:
        def __init__(self, path):
            self._it = real_scandir(path)

        def __enter__(self):
            return (Entry(e) for e in self._it)

        def __exit__(self, *a):
            self._it.close()

        def __iter__(self):
            return (Entry(e) for e in self._it)

    monkeypatch.setattr(S.os, "scandir", Wrapper)
    t = S.scan(str(tmp_path / "d"))
    assert t.files == 1 and t.bytes[""] < 300000


def test_scan_stops_when_cancelled_and_reports_progress(tmp_path):
    for i in range(30):
        write(tmp_path / "d" / ("f%d" % i) / "x.txt", 10)
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(S.Cancelled):
        S.scan(str(tmp_path / "d"), cancel=cancel)
    calls = []
    S.scan(str(tmp_path / "d"), progress=lambda t: calls.append(t.files), every=0)
    assert calls and calls[-1] <= 30


def test_measure_fills_categories_from_a_made_up_home(sandbox):
    home = sandbox / "home"
    (home / ".config" / "user-dirs.dirs").write_text('XDG_DOCUMENTS_DIR="$HOME/Docs"\nXDG_DESKTOP_DIR="$HOME/"\n')
    write(home / "Docs" / "report.odt", 40000)
    write(home / "Pictures" / "cat.jpg", 30000)
    write(home / "Downloads" / "setup.deb", 20000)
    write(home / "project" / "code.py", 10000)
    write(home / ".cache" / "app" / "blob", 8000)
    write(home / ".cache" / "thumbnails" / "large" / "t.png", 4000)
    write(home / ".local" / "share" / "Trash" / "files" / "old.txt", 4000)
    write(sandbox / "apt-archives" / "x_1.0_all.deb", 12000)
    status = sandbox / "status"
    status.write_text("Package: a\nStatus: install ok installed\nInstalled-Size: 100\n\n"
                      "Package: b\nStatus: deinstall ok config-files\nInstalled-Size: 999\n\n"
                      "Package: c\nStatus: install ok installed\nInstalled-Size: 50\n")
    seen = []
    m = S.measure(progress=lambda mm: seen.append(mm.done), status_file=str(status), flatpak=[], every=0)
    sizes = m.categories()
    assert m.done and seen[-1] is True
    assert m.parts["apps_dpkg"] == 150 * 1024
    assert sizes["documents"] >= blocks(home / "Docs" / "report.odt")
    assert sizes["pictures"] >= blocks(home / "Pictures" / "cat.jpg")
    assert sizes["downloads"] >= blocks(home / "Downloads" / "setup.deb")
    assert sizes["desktop"] == 0                  # Desktop set to the home itself: not a category
    assert sizes["other"] >= blocks(home / "project" / "code.py")
    assert m.parts["thumbnails"] >= 4000 and m.parts["cache"] >= 8000 and m.parts["trash"] >= 4000
    assert m.parts["apt"] >= 12000
    assert sizes["temp"] == m.parts["cache"] + m.parts["thumbnails"] + m.parts["trash"] + m.parts["apt"]
    assert sizes["system"] >= 0


def test_user_dirs_parsing(tmp_path):
    dirs = S.parse_user_dirs('# x\nXDG_MUSIC_DIR="$HOME/Muziek"\nXDG_VIDEOS_DIR="/data/Films"\nBAD\n', "/home/u")
    assert dirs == {"XDG_MUSIC_DIR": "/home/u/Muziek", "XDG_VIDEOS_DIR": "/data/Films"}


def test_children_biggest_first_and_excludes(tmp_path):
    write(tmp_path / "h" / "big" / "a.bin", 90000)
    write(tmp_path / "h" / "small.txt", 100)
    write(tmp_path / "h" / "Documents" / "d.txt", 500000)
    items = S.children(str(tmp_path / "h"), exclude=[str(tmp_path / "h" / "Documents")])
    assert [i.name for i in items] == ["big", "small.txt"]
    assert items[0].folder and not items[1].folder


# ---------------------------------------------------------------- mounts --
MOUNTINFO = """\
31 1 259:2 / / rw,noatime shared:1 - ext4 /dev/nvme0n1p2 rw
40 31 259:1 / /boot/efi rw - vfat /dev/nvme0n1p1 rw
41 31 259:3 / /mnt/My\\040Data rw - ext4 /dev/nvme0n1p3 rw
42 31 259:2 /home/x /srv/bind rw - ext4 /dev/nvme0n1p2 rw
43 31 8:1 / /media/u/STICK rw - vfat /dev/sda1 rw
44 31 8:17 / /data rw - ntfs3 /dev/sdb1 rw
45 28 0:25 / /run/user/1000 rw - tmpfs tmpfs rw
46 31 259:2 / /home rw - ext4 /dev/nvme0n1p2 rw
"""


def test_internal_drives_leave_out_boot_removable_binds_and_the_system(tmp_path):
    info = tmp_path / "mountinfo"
    info.write_text(MOUNTINFO)
    sys_root = tmp_path / "sys"
    for dev, real in (("259:3", "devices/pci/nvme/nvme0n1/nvme0n1p3"), ("8:17", "devices/pci/usb2/2-1/sdb/sdb1"),
                      ("8:1", "devices/pci/ata1/sda/sda1")):
        target = sys_root / real
        target.mkdir(parents=True)
        (sys_root / "dev" / "block").mkdir(parents=True, exist_ok=True)
        os.symlink(str(target), str(sys_root / "dev" / "block" / dev))
    (sys_root / "devices/pci/nvme/nvme0n1/removable").write_text("0\n")
    (sys_root / "devices/pci/ata1/sda/removable").write_text("1\n")
    drives = S.internal_drives(str(info), str(sys_root), str(tmp_path / "no-labels"))
    assert [d["point"] for d in drives] == ["/mnt/My Data"]
    assert drives[0]["label"] == "My Data"


def test_swap_files(tmp_path):
    swaps = tmp_path / "swaps"
    swaps.write_text("Filename Type Size Used Priority\n/swapfile file 1024 0 -2\n/dev/sda2 partition 9 0 -3\n")
    assert S.swap_files(str(swaps)) == [("/swapfile", 1024 * 1024)]


# --------------------------------------------------------------- clean-up --
def test_downloads_plan_lists_only_old_things_unticked(sandbox):
    """Looked at from 40 days on: what came now is old by then, what has a
    (future) change time is not."""
    dl = sandbox / "home" / "Downloads"
    later = time.time() + 40 * 86400
    write(dl / "old.iso", 50000)
    fresh = write(dl / "new.pdf", 1000)
    os.utime(fresh, (later, later - 2 * 86400))
    write(dl / "old-folder" / "a.txt", 3000)
    write(dl / "mixed" / "old.txt", 3000)
    recent = write(dl / "mixed" / "fresh.txt", 3000)
    os.utime(recent, (later, later - 86400))
    plans = S.downloads_plan(str(dl), now=later)
    assert [p.title for p in plans] == ["old.iso", "old-folder"]
    assert not any(p.ticked for p in plans)
    assert all(p.when and not p.needs_root for p in plans)
    # moved to the Trash, never deleted
    moved = []
    S.run_plans(plans, trash=moved.append)
    assert moved == [str(dl / "old.iso"), str(dl / "old-folder")]
    assert os.path.exists(str(dl / "old.iso"))


def test_downloads_age_is_when_it_changed_or_came_never_when_it_was_read(sandbox):
    """KiteOS mounts its drives noatime: the access time is about when a
    file was made, so it cannot say "not opened". A file downloaded today
    with an old date of its own (wget keeps the server's) is new; a file
    read today but unchanged for 45 days is old."""
    dl = sandbox / "home" / "Downloads"
    kept_date = write(dl / "server-dated.tar", 1000)
    long_ago = time.time() - 100 * 86400
    os.utime(kept_date, (long_ago, long_ago))           # its ctime is now: it arrived today
    assert S.downloads_plan(str(dl)) == []
    later = time.time() + 45 * 86400
    os.utime(kept_date, (later, long_ago))              # "read" on the day we look from
    assert [p.title for p in S.downloads_plan(str(dl), now=later)] == ["server-dated.tar"]


def test_temporary_plan_and_running_apps(sandbox, tmp_path):
    cache = sandbox / "home" / ".cache"
    write(cache / "thumbnails" / "normal" / "a.png", 4000)
    write(cache / "busyapp" / "db", 6000)
    write(cache / "pip" / "blob", 9000)                        # known to be made again: ticked
    write(cache / "idleapp" / "blob", 9000)                    # not known: listed, not ticked
    write(cache / "kite" / "icons", 9000)                      # the desktop's own: never offered
    write(cache / "fontconfig" / "x.cache", 9000)
    write(sandbox / "apt-archives" / "pkg_1_all.deb", 5000)
    write(sandbox / "apt-archives" / "lock", 0)
    # a made-up /proc: one process of ours holds busyapp's file open
    proc = tmp_path / "proc"
    (proc / "123" / "fd").mkdir(parents=True)
    os.symlink(str(cache / "busyapp" / "db"), str(proc / "123" / "fd" / "3"))
    (proc / "123" / "maps").write_text("7f00-7f01 r--p 0 08:02 1 /usr/lib/libc.so.6\n")
    plans = {p.key: p for p in S.temporary_plan(proc=str(proc), uid=os.getuid())}
    assert set(plans) == {"thumbnails", "cache:busyapp", "cache:pip", "cache:idleapp", "apt"}
    assert plans["cache:busyapp"].busy and not plans["cache:busyapp"].ticked
    assert plans["cache:pip"].ticked and plans["thumbnails"].ticked and not plans["cache:idleapp"].ticked
    assert plans["apt"].needs_root and plans["apt"].paths == [str(sandbox / "apt-archives" / "pkg_1_all.deb")]
    problems = S.run_plans([plans["thumbnails"], plans["cache:pip"], plans["apt"]])
    assert problems == []
    assert os.path.isdir(str(cache / "thumbnails")) and not os.listdir(str(cache / "thumbnails"))
    assert not os.path.exists(str(cache / "pip")) and os.path.exists(str(cache / "idleapp" / "blob"))
    assert os.path.exists(str(cache / "busyapp" / "db")) and os.path.exists(str(cache / "kite" / "icons"))
    assert os.path.exists(str(sandbox / "apt-archives" / "pkg_1_all.deb"))     # the root step is separate


def test_only_known_caches_are_ticked_and_the_search_index_is_kept(sandbox, tmp_path):
    cache = sandbox / "home" / ".cache"
    for name in ("JetBrains", "huggingface", "ms-playwright", "BraveSoftware", "mesa_shader_cache", "tracker3",
                 "localsearch", "localsearch-3", "kite-start"):
        write(cache / name / "data", 5000)
    (tmp_path / "proc").mkdir()
    plans = {p.key[6:]: p for p in S.temporary_plan(proc=str(tmp_path / "proc")) if p.key.startswith("cache:")}
    assert set(plans) == {"JetBrains", "huggingface", "ms-playwright", "BraveSoftware", "mesa_shader_cache"}
    assert {n for n, p in plans.items() if p.ticked} == {"BraveSoftware", "mesa_shader_cache"}
    assert "Not known to be safe" in plans["huggingface"].detail


@pytest.mark.parametrize("where", ["home", "outside", "link"])
def test_a_cache_folder_that_is_not_inside_the_home_is_not_cleaned(sandbox, tmp_path, monkeypatch, where):
    """XDG_CACHE_HOME set to the home (or outside it, or a link) would offer
    every folder there as an app cache."""
    home = sandbox / "home"
    write(home / "Documents" / "thesis.odt", 5000)
    write(home / "Projects" / "code.py", 5000)
    outside = tmp_path / "elsewhere"
    write(outside / "Photos" / "a.jpg", 5000)
    target = {"home": home, "outside": outside, "link": home / "cache-link"}[where]
    if where == "link":
        os.symlink(str(outside), str(target))
    monkeypatch.setenv("XDG_CACHE_HOME", str(target))
    (tmp_path / "proc").mkdir()
    plans = S.temporary_plan(proc=str(tmp_path / "proc"))
    assert [p for p in plans if p.key.startswith("cache:") or p.key == "thumbnails"] == []
    assert not S.cache_folder_ok(str(target)) and S.cache_folder_ok(str(sandbox / "home" / ".cache"))
    if where == "home":
        m = S.measure(status_file=str(tmp_path / "no-status"), flatpak=[], every=0)
        assert m.parts["cache"] == 0 and m.parts["documents"] > 0 and m.parts["other"] > 0


def test_trash_plan_and_emptying(sandbox):
    trash = sandbox / "home" / ".local" / "share" / "Trash"
    write(trash / "files" / "a.txt", 3000)
    write(trash / "files" / "dir" / "b.txt", 3000)
    write(trash / "info" / "a.txt.trashinfo", 10)
    plan = S.trash_plan()
    assert plan.count == 2 and plan.bytes >= 6000
    assert S.run_plans([plan]) == []
    assert os.listdir(str(trash / "files")) == [] and os.listdir(str(trash / "info")) == []


def test_remove_paths_never_follows_a_link(tmp_path):
    keep = write(tmp_path / "precious" / "keep.txt", 10)
    write(tmp_path / "cache" / "x", 10)
    os.symlink(str(tmp_path / "precious"), str(tmp_path / "cache" / "link"))
    assert S.remove_paths([str(tmp_path / "cache")]) == []
    assert os.path.exists(keep)


def test_flatpak_only_with_the_tool_and_flatpak(sandbox):
    tool = sandbox / "kite-storage"
    assert not S.flatpak_available(str(tool), which=lambda _n: "/usr/bin/flatpak")
    tool.write_text("#!/bin/sh\n[ \"$1\" = flatpak-unused-size ] && echo 123456789\n")
    tool.chmod(0o755)
    assert not S.flatpak_available(str(tool), which=lambda _n: None)
    assert S.flatpak_available(str(tool), which=lambda _n: "/usr/bin/flatpak")
    assert S.flatpak_unused_size(str(tool)) == 123456789
    tool.write_text("#!/bin/sh\necho oops\n")
    assert S.flatpak_unused_size(str(tool)) is None
    tool.write_text("#!/bin/sh\necho unknown command >&2\nexit 2\n")
    assert S.flatpak_unused_size(str(tool)) is None


def test_apt_clean_helper_and_policy():
    helper = os.path.join(PKG, "usr", "lib", "kite", "kite-clean-apt")
    text = open(helper).read()
    assert os.stat(helper).st_mode & stat.S_IXUSR
    assert "exec apt-get clean" in text and '"$#" -ne 0' in text
    policy = open(os.path.join(PKG, "usr", "share", "polkit-1", "actions", "org.kiteos.clean-apt.policy")).read()
    assert "/usr/lib/kite/kite-clean-apt" in policy and "<allow_active>auth_admin_keep</allow_active>" in policy
    assert "<allow_any>auth_admin</allow_any>" in policy and "<allow_inactive>auth_admin</allow_inactive>" in policy
    import subprocess
    r = subprocess.run(["sh", helper, "extra"], capture_output=True)
    assert r.returncode == 2


# ------------------------------------------------------------------ page --
def test_page_builds_and_measures_a_scratch_home(sandbox, monkeypatch):
    gi = pytest.importorskip("gi")
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk
    if not Gtk.init_check()[0]:
        pytest.skip("no display")
    write(sandbox / "home" / "Pictures" / "a.png", 20000)
    write(sandbox / "home" / "Downloads" / "old.zip", 20000)
    real_time = time.time
    monkeypatch.setattr(S.time, "time", lambda: real_time() + 40 * 86400)     # looked at 40 days on
    from kitesettings.pages import storage as P
    page = P.Page(None)
    body = page.build()
    assert isinstance(body, Gtk.Widget)
    page.on_screen = True
    page.shown()
    deadline = time.time() + 30
    while page.result is None and time.time() < deadline:
        Gtk.main_iteration_do(False)
    assert page.result is not None and page.result.done
    titles = [r.title.get_text() for r in page.cat_card.get_children() if isinstance(r, P.SizeRow)]
    assert len(titles) == S.SHOWN                    # the rest behind "Show more categories"
    page.toggle_more()
    titles = [r.title.get_text() for r in page.cat_card.get_children() if isinstance(r, P.SizeRow)]
    assert len(titles) == len(S.CATEGORIES)
    assert "1 in Downloads" in page.unused_row.subtitle.get_text()
    # a category's detail, and back
    page.open_category("pictures")
    deadline = time.time() + 10
    while page.detail_path not in page.detail_cache and time.time() < deadline:
        Gtk.main_iteration_do(False)
    for _ in range(20):
        Gtk.main_iteration_do(False)
    rows = [r for r in page.detail_card.get_children() if isinstance(r, P.SizeRow)]
    assert [r.title.get_text() for r in rows] == ["a.png"]
    page.crumb(0)
    assert page.stack.get_visible_child_name() == "overview"
    page.on_screen = False
    page.hidden()
