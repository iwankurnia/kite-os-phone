"""Backup of the home folder (owner, 2026-12-19: "Snapshots, readable"):
kiteshell/backupengine.py's choices (rsync options per filesystem, the
exclude list, retention, snapshot names, when an automatic backup runs, the
drive found by its UUID) and real runs of the engine with rsync into
tmp_path from a made-up home folder: hard links between backups, a killed
run that leaves .in-progress and is resumed, Stop, a one-copy (FAT) drive.
Nothing here reads or writes the real home folder; no screen."""
import datetime
import io
import os
import shutil
import subprocess
import sys
import time
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
SHELL = os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "shell")
sys.path.insert(0, SHELL)

from kiteshell import backupengine as E  # noqa: E402

ENGINE = os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "kite-backup")
EXCLUDES = os.path.join(ROOT, "packages", "kite-shell", "usr", "share", "kite", "backup", "excludes")
needs_rsync = pytest.mark.skipif(shutil.which("rsync") is None, reason="rsync is not installed")


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    """Every file the engine keeps goes under tmp_path."""
    for name, sub in (("XDG_CONFIG_HOME", "config"), ("XDG_STATE_HOME", "state"), ("XDG_RUNTIME_DIR", "run")):
        (tmp_path / sub).mkdir()
        monkeypatch.setenv(name, str(tmp_path / sub))
    monkeypatch.setenv("KITE_BACKUP_EXCLUDES", EXCLUDES)
    monkeypatch.setenv("KITE_POWER_STATE", str(tmp_path / "power"))
    monkeypatch.setenv("KITE_STATE_DIR", str(tmp_path / "storage"))      # what App Centre moved: nothing
    monkeypatch.delenv("KITE_BACKUP_RSYNC_EXTRA", raising=False)
    return tmp_path


def mount(target, fstype="ext4", uuid="", source="/dev/sdb1", label="", options="rw,nosuid"):
    return {"target": str(target), "source": source, "fstype": fstype, "uuid": uuid, "label": label,
            "options": options}


# ------------------------------------------------------- rsync options --
@pytest.mark.parametrize("fstype,family", [("ext4", "unix"), ("btrfs", "unix"), ("xfs", "unix"), ("f2fs", "unix"),
                                           ("ntfs3", "ntfs"), ("ntfs", "ntfs"), ("fuse.ntfs-3g", "ntfs"),
                                           ("exfat", "fat"), ("vfat", "fat"), ("cifs", "other"), ("", "other")])
def test_filesystem_families(fstype, family):
    assert E.fs_family(fstype) == family
    assert E.one_copy(family) == (family == "fat")


def test_rsync_options_unix_keeps_everything_and_links():
    opts = E.rsync_options("unix", "/d/KiteOS Backups/h u/2026-12-18 1000")
    assert "-aHAX" in opts and "--delete" in opts and "--one-file-system" in opts
    assert "--link-dest=/d/KiteOS Backups/h u/2026-12-18 1000" in opts
    assert "--info=progress2,stats2" in opts


def test_rsync_options_ntfs_links_without_unix_owners_or_permissions():
    opts = E.rsync_options("ntfs", "/d/prev")
    assert "--hard-links" in opts and "--links" in opts and "--link-dest=/d/prev" in opts
    assert {"--no-perms", "--no-owner", "--no-group"} <= set(opts)
    assert not any(o.startswith("-a") and not o.startswith("--") for o in opts)
    assert "-A" not in "".join(o for o in opts if not o.startswith("--"))


def test_rsync_options_fat_one_copy_no_links_two_second_times():
    opts = E.rsync_options("fat", "/d/prev")
    assert "--modify-window=2" in opts
    assert not any(o.startswith("--link-dest") for o in opts)
    assert "--links" not in opts and "--copy-links" not in opts and "-L" not in opts
    assert {"--no-perms", "--no-owner", "--no-group"} <= set(opts)


# ---------------------------------------------------------- exclusions --
def test_exclude_list_leaves_out_caches_and_trash_but_not_your_files():
    patterns = E.read_excludes(EXCLUDES)
    for p in ("/.cache/", "/.local/share/Trash/", "/.thumbnails/", "/.local/share/containers/cache/",
              "/.config/**/Code Cache/", "/.config/**/GPUCache/", "/.config/**/Service Worker/CacheStorage/",
              "/.config/**/ShaderCache/", "/.config/Code/CachedData/", "/.config/Code/CachedExtensionVSIXs/"):
        assert p in patterns, p
    assert not any("Downloads" in p or "Documents" in p or p.strip() in ("/", "/*") for p in patterns)
    assert all(not p.startswith("#") and p.strip() for p in patterns)


def test_exclude_args_add_your_own_list_and_a_destination_inside_home(tmp_path):
    home = tmp_path / "home"
    (home / "Backups").mkdir(parents=True)
    own = tmp_path / "config" / "kite" / "backup-exclude"
    own.parent.mkdir(parents=True)
    own.write_text("# mine\n/Videos/\n")
    args = E.exclude_args(str(home), str(home / "Backups" / E.TOP / "h u"))
    assert "--exclude=/.cache/" in args and "--exclude=/Videos/" in args
    assert args[-1] == "--exclude=/Backups/%s/" % E.TOP
    assert E.exclude_args(str(home), str(tmp_path / "elsewhere"))[-1] == "--exclude=/Videos/"


# ------------------------------------------------------------ retention --
def hourly(now, hours):
    return [(now - datetime.timedelta(hours=h), E.snapshot_name(now - datetime.timedelta(hours=h)))
            for h in range(hours)]


def test_retention_keeps_a_day_then_daily_weekly_monthly():
    now = datetime.datetime(2026, 12, 19, 12, 0)
    snaps = hourly(now, 24 * 200)                     # one every hour for 200 days
    keep = E.keep_by_age(snaps, now)
    by_name = dict((name, when) for when, name in snaps)
    kept = sorted(by_name[n] for n in keep)
    # every one of the last 24 hours
    assert sum(1 for w in kept if now - w < datetime.timedelta(days=1)) == 24
    # one a day between 1 and 14 days: the newest of its day
    daily = [w for w in kept if datetime.timedelta(days=1) <= now - w < datetime.timedelta(days=14)]
    assert len({w.date() for w in daily}) == len(daily)
    assert all(w.hour == 23 for w in daily if w.date() != (now - datetime.timedelta(days=1)).date())
    # one a week to 12 weeks, one a month after
    weekly = [w for w in kept if datetime.timedelta(days=14) <= now - w < datetime.timedelta(days=84)]
    assert len({w.isocalendar()[:2] for w in weekly}) == len(weekly)
    assert 9 <= len(weekly) <= 11
    monthly = [w for w in kept if now - w >= datetime.timedelta(days=84)]
    assert len({(w.year, w.month) for w in monthly}) == len(monthly) == 3   # June, July, August (September: its weeks)
    assert snaps[0][1] in keep                         # the newest
    assert len(keep) < 80


def test_retention_always_keeps_the_newest_even_when_old():
    now = datetime.datetime(2026, 12, 19)
    old = datetime.datetime(2025, 1, 5, 10, 0)
    snaps = [(old, E.snapshot_name(old))]
    assert E.keep_by_age(snaps, now) == {"2025-01-05 1000"}
    assert E.prune_plan(snaps, now, free=0, total=100, last_change=50) == []


def test_prune_plan_low_space_deletes_oldest_first_never_the_newest():
    now = datetime.datetime(2026, 12, 19, 12, 0)
    snaps = hourly(now, 5)
    assert E.prune_plan(snaps, now, free=50, total=100) == []
    plan = E.prune_plan(snaps, now, free=5, total=100)          # 5 % free
    assert plan == [name for _w, name in sorted(snaps)[:-1]]
    assert E.prune_plan(snaps, now, free=30, total=100, last_change=40)    # less free than the last change
    assert E.low_space(9, 100) and not E.low_space(10, 100) and E.low_space(50, 100, last_change=60)


def test_prune_plan_one_copy_keeps_only_the_newest():
    now = datetime.datetime(2026, 12, 19, 12, 0)
    snaps = hourly(now, 3)
    assert E.prune_plan(snaps, now, one=True) == [n for _w, n in sorted(snaps)[:-1]]


def test_prune_deletes_only_dated_folders_inside_the_backup_folder(tmp_path):
    root = tmp_path / "dest" / E.TOP / "host me"
    root.mkdir(parents=True)
    now = datetime.datetime(2026, 12, 19, 12, 0)
    for days in (0, 30, 31, 32):
        d = root / E.snapshot_name(now - datetime.timedelta(days=days, hours=1))
        (d / "f").mkdir(parents=True)
        os.chmod(d / "f", 0o500)                       # read-only folders are deleted too
    (root / "notes").mkdir()
    (root / E.IN_PROGRESS).mkdir()
    outside = tmp_path / "precious"
    outside.mkdir()
    os.symlink(outside, root / "2020-01-01 0000")      # a date-named link: never followed
    space = types.SimpleNamespace(f_bavail=50, f_frsize=1, f_blocks=100)
    deleted = E.prune(str(root), now=now, statvfs=lambda _p: space)
    left = sorted(os.listdir(root))
    assert deleted and all(E.parse_name(n) for n in deleted)
    assert "notes" in left and E.IN_PROGRESS in left and "2020-01-01 0000" in left and outside.is_dir()
    assert E.snapshot_name(now - datetime.timedelta(hours=1)) in left


def test_prune_for_space_stops_once_there_is_room(tmp_path):
    root = tmp_path / "r"
    now = datetime.datetime(2026, 12, 19, 12, 0)
    for h in range(4):
        (root / E.snapshot_name(now - datetime.timedelta(minutes=10 * h))).mkdir(parents=True)
    free = {"n": 5}

    def statvfs(_p):
        return types.SimpleNamespace(f_bavail=free["n"], f_frsize=1, f_blocks=100)

    def remove(path):
        shutil.rmtree(path)
        free["n"] += 3                               # each deletion frees 3 %

    deleted = E.prune(str(root), now=now, statvfs=statvfs, remove=remove)
    assert len(deleted) == 2                          # 5 -> 8 -> 11 %: enough
    assert len(os.listdir(root)) == 2


def test_prune_for_space_stops_when_a_deletion_frees_next_to_nothing(tmp_path):
    """Review 2026-12-19: hard-linked backups free almost nothing when
    deleted; one large change (or a drive full of other data) must not wipe
    the whole history."""
    root = tmp_path / "r"
    now = datetime.datetime(2026, 12, 19, 12, 0)
    for d in range(6):
        (root / E.snapshot_name(now - datetime.timedelta(minutes=10 * d))).mkdir(parents=True)
    gib = 1024 ** 3

    def statvfs(_p):                                   # 1 TB drive, 50 GB free, nothing ever freed
        return types.SimpleNamespace(f_bavail=50 * gib, f_frsize=1, f_blocks=1000 * gib)

    deleted = E.prune(str(root), now=now, last_change=60 * gib, statvfs=statvfs)
    assert len(deleted) == 1
    assert len(os.listdir(root)) == 5


# ----------------------------------------------------------------- names --
def test_snapshot_names():
    when = datetime.datetime(2026, 12, 19, 10, 30, 59)
    assert E.snapshot_name(when) == "2026-12-19 1030"
    assert E.parse_name("2026-12-19 1030") == datetime.datetime(2026, 12, 19, 10, 30)
    assert E.parse_name("2026-12-19 1030 (2)") == datetime.datetime(2026, 12, 19, 10, 30)
    for bad in ("2026-13-01 1030", "2026-12-19 2460", ".in-progress", "2026-12-19", "x2026-12-19 1030", ""):
        assert E.parse_name(bad) is None, bad


def test_unique_name_and_listing(tmp_path):
    when = datetime.datetime(2026, 12, 19, 10, 30)
    assert E.unique_name(str(tmp_path), when) == "2026-12-19 1030"
    (tmp_path / "2026-12-19 1030").mkdir()
    assert E.unique_name(str(tmp_path), when) == "2026-12-19 1030 (2)"
    (tmp_path / "2026-12-19 1030 (2)").mkdir()
    (tmp_path / "2026-12-18 0900").mkdir()
    (tmp_path / "2026-12-17 0900").write_text("a file, not a backup")
    (tmp_path / E.IN_PROGRESS).mkdir()
    assert [n for _w, n in E.list_snapshots(str(tmp_path))] == ["2026-12-18 0900", "2026-12-19 1030",
                                                                "2026-12-19 1030 (2)"]


def test_backup_root_is_per_computer_and_account():
    assert E.backup_root("/media/me/STICK", "kitebook", "eyvan") == "/media/me/STICK/KiteOS Backups/kitebook eyvan"


# ------------------------------------------------------- when to run --
def test_due_after_a_day():
    now = 1_000_000.0
    assert E.due({}, now)
    assert not E.due({"last_ok": now - 3600}, now)
    assert E.due({"last_ok": now - E.DAY}, now)
    assert E.due({"last_ok": now + 7200}, now)            # a clock that went back


@pytest.mark.parametrize("config,state,power,present,running,answer", [
    ({"uuid": "A", "auto": True}, {}, "balanced", True, False, True),
    ({"uuid": "A", "auto": True}, {}, "ac", True, False, True),
    ({"uuid": "A", "auto": True}, {}, "saving", True, False, False),
    ({"uuid": "A", "auto": False}, {}, "ac", True, False, False),
    ({"uuid": "A", "auto": True}, {"last_ok": 1_000_000.0 - 60}, "ac", True, False, False),
    ({"uuid": "A", "auto": True}, {}, "ac", False, False, False),
    ({"uuid": "A", "auto": True}, {}, "ac", True, True, False),
    ({"uuid": "", "folder": "", "auto": True}, {}, "ac", True, False, False),
    ({"folder": "/srv/b", "auto": True}, {"last_ok": 1_000_000.0 - 2 * 86400}, "full", True, False, True),
])
def test_should_run(config, state, power, present, running, answer):
    assert E.should_run(config, state, power, present, running, now_ts=1_000_000.0)[0] is answer


def test_shell_starts_only_for_the_chosen_drive():
    from kiteshell import backup as B
    assert B.wanted_for_mount({"uuid": "1234-ABCD", "auto": True}, "1234-ABCD")
    assert not B.wanted_for_mount({"uuid": "1234-ABCD", "auto": True}, "9999-0000")
    assert not B.wanted_for_mount({"uuid": "1234-ABCD", "auto": False}, "1234-ABCD")
    assert not B.wanted_for_mount({"uuid": "", "folder": "/x", "auto": True}, "")


def test_shell_consider_checks_before_starting(tmp_path, monkeypatch):
    from kiteshell import backup as B
    part = B.Backup.__new__(B.Backup)
    part.proc = None
    started = []
    part.start = lambda auto: started.append(auto)
    E.write_config(uuid="AAAA", auto=True)
    (tmp_path / "power").write_text("saving\n")
    part.consider()
    assert started == []
    (tmp_path / "power").write_text("balanced\n")
    E.write_state(last_ok=time.time() - 60)
    part.consider()
    assert started == []
    E.write_state(last_ok=time.time() - 2 * E.DAY)
    part.consider()
    assert started == [True]
    E.write_config(auto=False)
    part.consider()
    assert started == [True]


# ------------------------------------------------------------- the drive --
def test_destination_found_by_uuid_wherever_it_is_mounted(tmp_path):
    a = tmp_path / "media" / "STICK"
    a.mkdir(parents=True)
    config = {"uuid": "1234-ABCD", "subpath": "Backups", "folder": ""}
    mounts = [mount("/", uuid="root-uuid", source="/dev/nvme0n1p2"),
              mount(a, fstype="exfat", uuid="1234-ABCD", source="/dev/sdb1")]
    dest = E.find_destination(config, mounts)
    assert dest["path"] == os.path.join(str(a), "Backups") and dest["family"] == "fat"
    b = tmp_path / "elsewhere"
    b.mkdir()
    mounts[1]["target"] = str(b)
    assert E.find_destination(config, mounts)["path"] == os.path.join(str(b), "Backups")
    assert E.find_destination(config, mounts[:1]) is None              # not plugged in
    assert E.find_destination({"uuid": "", "folder": str(b)}, mounts)["path"] == str(b)
    assert E.find_destination({"uuid": "", "folder": str(tmp_path / "gone")}, mounts) is None


def test_candidate_drives_leave_out_the_systems_own(tmp_path):
    mounts = [mount("/", uuid="r", source="/dev/nvme0n1p2"),
              mount("/boot/efi", fstype="vfat", uuid="E", source="/dev/nvme0n1p1"),
              mount("/home", uuid="h", source="/dev/nvme0n1p3"),
              mount("/media/me/STICK", fstype="exfat", uuid="S", source="/dev/sdb1", label="STICK"),
              mount("/media/me/STICK2", fstype="exfat", uuid="S", source="/dev/sdb1"),
              mount("/media/me/CD", fstype="iso9660", uuid="C", source="/dev/sr0", options="ro"),
              mount("/media/me/RO", fstype="ext4", uuid="R", source="/dev/sdc1", options="ro,nosuid"),
              mount("/run/live/medium", fstype="vfat", uuid="L", source="/dev/sdd1"),
              mount("/mnt/data", fstype="ext4", uuid="D", source="/dev/sda1"),
              mount("/run/user/1000/gvfs", fstype="fuse.gvfsd-fuse", source="gvfsd-fuse")]
    found = E.candidate_drives(mounts, home="/home/me")
    assert [m["uuid"] for m in found] == ["S", "D"]
    assert E.drive_label(found[0]) == "STICK" and E.drive_label(found[1]) == "data"


def test_choice_for_a_folder_remembers_the_drive_by_uuid(tmp_path):
    stick = tmp_path / "media" / "STICK"
    (stick / "Backups").mkdir(parents=True)
    mounts = [mount("/", uuid="r", source="/dev/nvme0n1p2"),
              mount(stick, fstype="ntfs3", uuid="0123ABCD", source="/dev/sdb1", label="STICK")]
    choice = E.choice_for_path(str(stick / "Backups"), mounts, home="/home/me")
    assert choice["uuid"] == "0123ABCD" and choice["subpath"] == "Backups" and choice["folder"] == ""
    assert E.choice_for_path(str(stick), mounts, home="/home/me")["subpath"] == ""
    plain = E.choice_for_path("/srv", mounts, home="/home/me")       # on the system's disk: a folder
    assert plain["uuid"] == "" and plain["folder"] == "/srv"


def test_config_round_trip_and_defaults(tmp_path):
    assert E.read_config() == E.CONFIG_DEFAULTS and not E.configured(E.read_config())
    E.write_config(uuid="X", label="My drive")
    data = E.read_config()
    assert data["uuid"] == "X" and data["auto"] is True and E.configured(data)
    assert (tmp_path / "config" / "kite" / "backup.json").is_file()


# ------------------------------------------------------------ rsync output --
def test_parse_progress_and_stats():
    assert E.parse_progress("      3,000,000  99%  943.26MB/s    0:00:00 (xfr#1, to-chk=2/6)") == (3000000, 99)
    assert E.parse_progress("         32,768   1%    0.00kB/s    0:00:00  ") == (32768, 1)
    assert E.parse_progress("Number of files: 6 (reg: 2, dir: 3, link: 1)") is None
    stats = E.parse_stats(["Total file size: 3,000,008 bytes", "Total transferred file size: 1,024 bytes"])
    assert stats == {"total": 3000008, "changed": 1024}


def test_words():
    now = datetime.datetime(2026, 12, 19, 18, 0)
    assert E.when_words(datetime.datetime(2026, 12, 19, 10, 30), now) == "today at 10:30"
    assert E.when_words(datetime.datetime(2026, 12, 18, 9, 5), now) == "yesterday at 09:05"
    assert E.when_words(datetime.datetime(2026, 12, 2, 14, 0), now) == "2 December at 14:00"
    assert E.when_words(datetime.datetime(2025, 12, 2, 14, 0), now) == "2 December 2025 at 14:00"
    info = {"configured": True, "present": True, "config": {"label": "STICK"},
            "state": {"last_ok": time.time() - 60, "last_size": 2_100_000_000, "last_result": "ok"}}
    head, line = E.summary(info)
    assert head.startswith("Last backup: today at") and head.endswith("(2.1 GB)")
    info["state"].update(last_result="removed", last_attempt=time.time(), last_error="The drive was removed")
    assert E.summary(info)[1] == "The drive was removed"
    assert E.summary({"running": True, "progress": {"phase": "copying", "percent": 45, "bytes": 1500}})[0] \
        == "Backing up… 45 %"
    assert E.summary({"configured": False})[0] == "Not set up"


# --------------------------------------------------------- real runs --
def fake_home(tmp_path):
    home = tmp_path / "home"
    for rel, text in (("Documents/letter.txt", "dear owner\n"), ("Downloads/big.bin", "x" * 4096),
                      ("Pictures/a.png", "png"), (".bashrc", "alias ll='ls -l'\n"),
                      (".cache/thumbs/t.png", "cache"), (".local/share/Trash/files/old.txt", "rubbish"),
                      (".config/BraveSoftware/Brave-Browser/Default/Cache/data_0", "c"),
                      (".config/BraveSoftware/Brave-Browser/Default/Code Cache/js/x", "c"),
                      (".config/BraveSoftware/Brave-Browser/Default/GPUCache/data_1", "c"),
                      (".config/BraveSoftware/Brave-Browser/Default/Service Worker/CacheStorage/a", "c"),
                      (".config/BraveSoftware/Brave-Browser/Default/Bookmarks", "{}"),
                      (".config/Code/CachedData/x", "c"), (".config/Code/User/settings.json", "{}")):
        path = home / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    os.symlink("Documents/letter.txt", home / "letter-link")
    return home


def snapshots_of(dest):
    root = E.backup_root(str(dest))
    return root, [n for _w, n in E.list_snapshots(root)]


@needs_rsync
def test_end_to_end_two_runs_share_unchanged_files(tmp_path):
    home, dest = fake_home(tmp_path), tmp_path / "dest"
    dest.mkdir()
    E.write_config(folder=str(dest), label="dest")
    out = io.StringIO()
    t1 = datetime.datetime(2026, 12, 18, 10, 30)
    assert E.Run(source=str(home), out=out, now=t1)() == E.OK
    root, names = snapshots_of(dest)
    assert names == ["2026-12-18 1030"] and not os.path.exists(os.path.join(root, E.IN_PROGRESS))
    first = os.path.join(root, names[0])
    for rel in ("Documents/letter.txt", "Downloads/big.bin", ".bashrc", ".config/Code/User/settings.json",
                ".config/BraveSoftware/Brave-Browser/Default/Bookmarks"):
        assert os.path.isfile(os.path.join(first, rel)), rel
    for rel in (".cache", ".local/share/Trash", ".config/BraveSoftware/Brave-Browser/Default/Cache",
                ".config/BraveSoftware/Brave-Browser/Default/Code Cache",
                ".config/BraveSoftware/Brave-Browser/Default/GPUCache",
                ".config/BraveSoftware/Brave-Browser/Default/Service Worker/CacheStorage",
                ".config/Code/CachedData"):
        assert not os.path.exists(os.path.join(first, rel)), rel
    assert os.path.islink(os.path.join(first, "letter-link"))
    lines = out.getvalue().splitlines()
    assert lines[0].startswith("start ") and lines[-1].startswith("done ")
    state = E.read_state()
    assert state["last_result"] == "ok" and state["last_size"] > 4096 and state["last_snapshot"] == names[0]

    (home / "Documents" / "letter.txt").write_text("dear owner, again\n")
    t2 = datetime.datetime(2026, 12, 19, 10, 30)
    assert E.Run(source=str(home), out=io.StringIO(), now=t2)() == E.OK
    root, names = snapshots_of(dest)
    assert names == ["2026-12-18 1030", "2026-12-19 1030"]
    a, b = (os.path.join(root, n) for n in names)
    same = os.stat(os.path.join(a, "Downloads/big.bin")), os.stat(os.path.join(b, "Downloads/big.bin"))
    assert same[0].st_ino == same[1].st_ino                  # unchanged: one file, two names
    changed = os.stat(os.path.join(a, "Documents/letter.txt")), os.stat(os.path.join(b, "Documents/letter.txt"))
    assert changed[0].st_ino != changed[1].st_ino
    with open(os.path.join(a, "Documents/letter.txt")) as f:
        assert f.read() == "dear owner\n"                     # the old version is still there
    assert E.read_state()["last_change"] < E.read_state()["last_size"]

    info = E.status(mounts=[])
    assert info["present"] and [s["name"] for s in info["snapshots"]] == ["2026-12-19 1030", "2026-12-18 1030"]


@needs_rsync
def test_end_to_end_destination_inside_home_is_left_out(tmp_path):
    home = fake_home(tmp_path)
    E.write_config(folder=str(home / "Backups"))
    (home / "Backups").mkdir()
    assert E.Run(source=str(home), out=io.StringIO(), now=datetime.datetime(2026, 12, 19, 9, 0))() == E.OK
    root, names = snapshots_of(home / "Backups")
    assert names and not os.path.exists(os.path.join(root, names[0], "Backups", E.TOP))


def test_exclude_args_leave_out_only_the_backup_folder_never_its_neighbours(tmp_path):
    """Review 2026-12-19: a backup kept in ~/Documents/Backups left out the
    whole of ~/Documents. Only the "KiteOS Backups" folder itself goes."""
    home = tmp_path / "home"
    args = E.exclude_args(str(home), str(home / "Documents" / "Backups" / E.TOP / "h u"))
    assert args[-1] == "--exclude=/Documents/Backups/%s/" % E.TOP
    assert "--exclude=/Documents/" not in args
    assert E.exclude_args(str(home), str(home / "a[1]*" / E.TOP / "h u"))[-1] == "--exclude=/a\\[1]\\*/%s/" % E.TOP


@needs_rsync
def test_end_to_end_backup_in_documents_still_backs_up_documents(tmp_path):
    home = fake_home(tmp_path)
    (home / "Documents" / "Backups").mkdir()
    E.write_config(folder=str(home / "Documents" / "Backups"))
    assert E.Run(source=str(home), out=io.StringIO(), now=datetime.datetime(2026, 12, 19, 9, 0))() == E.OK
    root, names = snapshots_of(home / "Documents" / "Backups")
    snap = os.path.join(root, names[0])
    assert open(os.path.join(snap, "Documents", "letter.txt")).read() == "dear owner\n"
    assert not os.path.exists(os.path.join(snap, "Documents", "Backups", E.TOP))


@needs_rsync
def test_end_to_end_fat_drive_keeps_one_copy_and_skips_links(tmp_path):
    home, dest = fake_home(tmp_path), tmp_path / "stick"
    dest.mkdir()
    mounts = [mount(dest, fstype="vfat", uuid="1234-ABCD", source="/dev/sdz1", label="STICK")]
    E.write_config(uuid="1234-ABCD", label="STICK")
    for day in (17, 18, 19):
        run = E.Run(source=str(home), out=io.StringIO(), now=datetime.datetime(2026, 12, day, 8, 0), mounts=mounts)
        assert run() == E.OK
    root, names = snapshots_of(dest)
    assert names == ["2026-12-19 0800"]
    assert not os.path.lexists(os.path.join(root, names[0], "letter-link"))
    assert os.path.isfile(os.path.join(root, names[0], "Documents/letter.txt"))
    assert E.read_state()["skipped_links"] == 1
    assert E.status(mounts=mounts)["one_copy"]


def engine_env(tmp_path, home, extra=None):
    env = dict(os.environ, HOME=str(home), KITE_SHELL_LIB=SHELL, PYTHONDONTWRITEBYTECODE="1")
    if extra:
        env["KITE_BACKUP_RSYNC_EXTRA"] = extra
    return env


def wait_for(check, seconds=20):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.05)
    return False


def slow_run(tmp_path):
    home, dest = fake_home(tmp_path), tmp_path / "dest"
    dest.mkdir()
    with open(home / "Videos.bin", "wb") as f:
        f.write(os.urandom(600_000))
    E.write_config(folder=str(dest))
    proc = subprocess.Popen([sys.executable, ENGINE, "run"], env=engine_env(tmp_path, home, "--bwlimit=40"),
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    work = os.path.join(E.backup_root(str(dest)), E.IN_PROGRESS)
    assert wait_for(lambda: os.path.isfile(E.progress_path()) and os.path.isdir(work))
    assert wait_for(lambda: E.running_pid() == proc.pid)
    time.sleep(0.5)
    return home, dest, proc, work


def rsync_gone(work):
    """No rsync is writing into WORK any more (read from /proc)."""
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open("/proc/%s/cmdline" % pid, "rb") as f:
                args = f.read().split(b"\0")
        except OSError:
            continue
        if args and os.path.basename(args[0]) == b"rsync" and any(work.encode() in a for a in args):
            return False
    return True


@needs_rsync
def test_killed_run_leaves_in_progress_and_the_next_run_resumes(tmp_path):
    home, dest, proc, work = slow_run(tmp_path)
    proc.kill()                                           # as a pulled plug or a crash would
    proc.wait(10)
    assert wait_for(lambda: rsync_gone(work), 10), "rsync outlived the engine"
    root, names = snapshots_of(dest)
    assert names == [] and os.path.isdir(work)            # nothing that looks complete
    assert E.running_pid() == 0
    done = subprocess.run([sys.executable, ENGINE, "run"], env=engine_env(tmp_path, home),
                          stdout=subprocess.PIPE, timeout=60)
    assert done.returncode == E.OK
    root, names = snapshots_of(dest)
    assert len(names) == 1 and not os.path.exists(work)
    assert os.path.getsize(os.path.join(root, names[0], "Videos.bin")) == 600_000


@needs_rsync
def test_stop_ends_the_run_cleanly(tmp_path):
    home, dest, proc, work = slow_run(tmp_path)
    assert E.stop()
    assert proc.wait(15) == E.STOPPED
    assert wait_for(lambda: rsync_gone(work), 10)
    root, names = snapshots_of(dest)
    assert names == [] and os.path.isdir(work)
    state = E.read_state()
    assert state["last_result"] == "stopped" and "next time" in state["last_error"]
    assert not os.path.exists(E.progress_path()) and not E.stop()


def test_only_one_run_at_a_time(tmp_path):
    lock = E.Lock()
    assert lock.acquire()
    try:
        assert E.running_pid() == os.getpid()
        E.write_config(folder=str(tmp_path))
        assert E.Run(source=str(tmp_path), out=io.StringIO())() == E.RUNNING
    finally:
        lock.release()
    assert E.running_pid() == 0


def test_not_plugged_in_and_auto_not_due(tmp_path):
    E.write_config(uuid="NOPE", label="STICK")
    out = io.StringIO()
    assert E.Run(source=str(tmp_path), out=out, mounts=[])() == E.NO_DESTINATION
    assert "STICK is not plugged in" in out.getvalue()
    assert E.Run(source=str(tmp_path), out=io.StringIO(), mounts=[])(auto=True) == E.NOT_DUE


def test_cli_help_and_wrong_use(tmp_path):
    env = engine_env(tmp_path, tmp_path)
    r = subprocess.run([sys.executable, ENGINE, "--help"], env=env, stdout=subprocess.PIPE, text=True)
    assert r.returncode == 0 and "kite-backup run" in r.stdout
    assert subprocess.run([sys.executable, ENGINE, "fly"], env=env, stderr=subprocess.DEVNULL).returncode == E.USAGE
    r = subprocess.run([sys.executable, ENGINE, "status"], env=env, stdout=subprocess.PIPE, text=True)
    assert r.returncode == 0 and '"configured": false' in r.stdout


class FakeApp:
    def __init__(self):
        self.actions = {}

    def add_action(self, action):
        self.actions[action.get_name()] = action

    def get_dbus_connection(self):
        return None


def run_shell_part(tmp_path, monkeypatch, script, auto):
    """The shell's part with a stand-in engine: what it notifies."""
    from gi.repository import GLib
    from kiteshell import backup as B
    engine = tmp_path / "fake-kite-backup"
    engine.write_text("#!/bin/sh\n" + script)
    engine.chmod(0o755)
    monkeypatch.setattr(B, "ENGINE", str(engine))
    part = B.Backup(FakeApp())
    said = []
    part.notify = lambda title, body, **kw: said.append((title, body, kw))
    try:
        assert {"backup-now", "backup-stop"} <= set(part.app.actions)
        part.start(auto=auto)
        context = GLib.MainContext.default()
        assert wait_for(lambda: (context.iteration(False), part.proc is None)[1], 10)
        for _ in range(20):
            context.iteration(False)
    finally:
        part.close()
    return said


def test_shell_part_notifies_quietly_when_done(tmp_path, monkeypatch):
    E.write_config(uuid="AAAA", label="STICK")
    E.write_state(last_size=2_100_000_000)
    said = run_shell_part(tmp_path, monkeypatch, "echo start unix /media/x\nexit 0\n", auto=True)
    titles = [s[0] for s in said]
    assert titles == ["Backing up to STICK…", "Backup finished"]
    assert said[0][2] == {"transient": True} and said[1][2] == {"quiet": True}
    assert "2.1 GB" in said[1][1]


def test_shell_part_says_when_it_failed_and_not_when_not_due(tmp_path, monkeypatch):
    E.write_config(uuid="AAAA", label="STICK")
    E.write_state(last_error="The drive is full.")
    said = run_shell_part(tmp_path, monkeypatch, "echo start unix /media/x\nexit 1\n", auto=True)
    assert said[-1] == ("Backup failed", "The drive is full.", {"failed": True})
    assert run_shell_part(tmp_path, monkeypatch, "echo skipped not due\nexit 7\n", auto=True) == []
    # started by hand: no "Backing up" card (Settings shows it)
    said = run_shell_part(tmp_path, monkeypatch, "echo start unix /media/x\nexit 0\n", auto=False)
    assert [s[0] for s in said] == ["Backup finished"]


# ------------------------------------- containers, partial runs, networks --
@needs_rsync
def test_container_volumes_are_backed_up_images_are_not(tmp_path):
    home, dest = tmp_path / "home", tmp_path / "usb"
    dest.mkdir()
    for store in (".local/share/containers/storage", ".local/share/docker"):
        for sub in ("volumes/db/_data/table", "overlay/ab/diff/bin", "vfs/dir/x", "image/y"):
            path = home / store / sub
            path.parent.mkdir(parents=True)
            path.write_text("x")
    E.write_config(folder=str(dest), auto=False)
    assert E.Run(source=str(home), out=io.StringIO(), mounts=[mount(tmp_path)])(auto=False) == E.OK
    root = E.backup_root(str(dest))
    kept = os.path.join(root, E.list_snapshots(root)[-1][1])
    for store in (".local/share/containers/storage", ".local/share/docker"):
        assert os.listdir(os.path.join(kept, store)) == ["volumes"]
        assert os.path.isfile(os.path.join(kept, store, "volumes/db/_data/table"))


@needs_rsync
@pytest.mark.skipif(os.geteuid() == 0, reason="root reads everything")
def test_a_backup_that_left_something_out_says_so(tmp_path):
    home, dest = tmp_path / "home", tmp_path / "usb"
    dest.mkdir()
    (home / "shut").mkdir(parents=True)
    (home / "a.txt").write_text("a")
    (home / "shut").chmod(0)
    E.write_config(folder=str(dest), auto=False)
    try:
        assert E.Run(source=str(home), out=io.StringIO(), mounts=[mount(tmp_path)])(auto=False) == E.OK
    finally:
        (home / "shut").chmod(0o700)
    state = E.read_state()
    assert state["problems"] == 1 and state["problem_names"] == ["shut"]
    words = E.summary({"configured": True, "present": True, "state": state, "config": {}})[1]
    assert "“shut”" in words and "Your files are backed up" not in words


@needs_rsync
@pytest.mark.skipif(os.geteuid() == 0, reason="root reads everything")
def test_a_closed_volume_does_not_stop_the_tidying(tmp_path):
    """rsync takes a folder it cannot read for a disk fault and then deletes
    nothing, so on a drive with one copy deleted files came back for ever."""
    home, dest = tmp_path / "home", tmp_path / "usb"
    dest.mkdir()
    volumes = home / ".local/share/containers/storage/volumes"
    data = volumes / "pg [1]" / "_data"
    (volumes / "web" / "_data").mkdir(parents=True)
    (volumes / "web" / "_data" / "page").write_text("x")
    data.mkdir(parents=True)
    (data / "table").write_text("x")
    (home / "old.txt").write_text("old")
    E.write_config(folder=str(dest), auto=False)

    def back_up(day):
        assert E.Run(source=str(home), out=io.StringIO(), mounts=[mount(tmp_path, "exfat")],
                     now=datetime.datetime(2026, 12, day, 10, 0))(auto=False) == E.OK
        root = E.backup_root(str(dest))
        (_when, name), = E.list_snapshots(root)
        return os.path.join(root, name)
    back_up(1)
    assert not E.read_state()["problems"]
    (home / "old.txt").unlink()
    data.chmod(0)
    try:
        assert E.closed_volumes(str(home)) == [".local/share/containers/storage/volumes/pg [1]/_data"]
        kept = back_up(2)
    finally:
        data.chmod(0o700)
    state = E.read_state()
    assert state["problems"] == 1 and state["problem_names"] == ["pg [1]"]
    assert not os.path.exists(os.path.join(kept, "old.txt"))
    there = os.path.join(kept, ".local/share/containers/storage/volumes")
    assert os.path.isfile(os.path.join(there, "web/_data/page"))
    assert os.path.isfile(os.path.join(there, "pg [1]/_data/table"))        # from when it could be read


def test_rsync_literal():
    assert E.rsync_literal("a\\b") == "a\\b"            # no wildcard: a backslash is itself
    assert E.rsync_literal("a[1]*\\") == "a\\[1]\\*\\\\"


def test_problem_words():
    assert E.problem_words({"problems": 1, "problem_names": ["a"]}) == \
        "1 file or folder could not be copied (“a”)."
    assert E.problem_words({"problems": 5, "problem_names": ["a", "b", "c"]}) == \
        "5 files or folders could not be copied (“a”, “b” and 3 more)."


def test_a_network_folder_that_is_not_connected_is_not_written_to(tmp_path):
    """Its mount point stays behind as an empty folder on this computer."""
    nas = tmp_path / "nas"
    (nas / "backups").mkdir(parents=True)
    home = tmp_path / "home"
    home.mkdir()
    here, there = mount(tmp_path, source="/dev/sda1"), mount(nas, "cifs", source="//nas/share")
    choice = E.choice_for_path(str(nas / "backups"), [here, there], home=str(home))
    assert choice["mount"] == str(nas)
    E.write_config(auto=False, **choice)
    assert E.find_destination(E.read_config(), [here, there])["path"] == str(nas / "backups")
    assert E.find_destination(E.read_config(), [here]) is None
    out = io.StringIO()
    assert E.Run(source=str(home), out=out, mounts=[here])(auto=False) == E.NO_DESTINATION
    assert "not connected" in out.getvalue() and os.listdir(nas / "backups") == []


@needs_rsync
def test_a_network_folder_chosen_earlier_is_remembered_at_the_next_run(tmp_path):
    nas, home = tmp_path / "nas", tmp_path / "home"
    nas.mkdir()
    home.mkdir()
    E.write_config(folder=str(nas), auto=False)                 # as written before 2026.12.16
    mounts = [mount(tmp_path, source="/dev/sda1"), mount(nas, "nfs4", source="nas:/x")]
    assert E.Run(source=str(home), out=io.StringIO(), mounts=mounts)(auto=False) == E.OK
    assert E.read_config()["mount"] == str(nas)


# ---------------------------------- what App Centre moved to the external disk --
def external(tmp_path, home, *folders, user="u"):
    """FOLDERS of HOME moved to an external disk as kite-storage does it."""
    disk = tmp_path / "ext"
    state = tmp_path / "storage"
    state.mkdir(exist_ok=True)
    with open(state / "moved.tsv", "a", encoding="utf-8") as f:
        for rel in folders:
            there = disk / "kite" / "home" / user / rel
            there.parent.mkdir(parents=True, exist_ok=True)
            os.rename(home / rel, there)
            os.symlink(there, home / rel)
            f.write("data\tfolder\t%s\t%s\t%s\n" % (user, home / rel, there))
    return disk


def two_drives(tmp_path, fstype="ext4", dest="usb"):
    """The mounts: the home's disk, the external one, the backup's."""
    return [mount("/", source="/dev/sda1", uuid="ROOT"), mount(tmp_path / "ext", source="/dev/sdb1", uuid="EXT"),
            mount(tmp_path / dest, fstype=fstype, source="/dev/sdc1", uuid="USB")]


def backup(home, day, mounts):
    now = datetime.datetime(2026, 12, day, 10, 0)
    assert E.Run(source=str(home), out=io.StringIO(), now=now, mounts=mounts)() == E.OK, E.read_state()
    root, names = snapshots_of(E.find_destination(E.read_config(), mounts)["path"])
    return os.path.join(root, names[-1])


def text(*parts):
    with open(os.path.join(*parts)) as f:
        return f.read()


@needs_rsync
def test_a_moved_folder_is_in_the_backup_at_its_place(tmp_path):
    home, dest = fake_home(tmp_path), tmp_path / "usb"
    dest.mkdir()
    (home / "Holiday [2026] *").mkdir()
    (home / "Holiday [2026] *" / "film.txt").write_text("film")
    disk = external(tmp_path, home, "Pictures", ".config/BraveSoftware", "Holiday [2026] *")
    mounts = two_drives(tmp_path)
    E.write_config(uuid="USB", label="STICK")
    snap = backup(home, 18, mounts)
    assert not os.path.islink(os.path.join(snap, "Pictures")) and text(snap, "Pictures/a.png") == "png"
    assert text(snap, "Holiday [2026] *", "film.txt") == "film"
    brave = os.path.join(snap, ".config/BraveSoftware/Brave-Browser/Default")
    assert sorted(os.listdir(brave)) == ["Bookmarks", "Service Worker"]     # its caches stay out there too
    assert text(snap, "Documents/letter.txt") == "dear owner\n" and os.path.islink(os.path.join(snap, "letter-link"))
    assert os.path.isfile(os.path.join(snap, ".config/Code/User/settings.json"))
    state = E.read_state()
    assert state["elsewhere"] == {} and state["problems"] == 0
    assert state["last_size"] >= 4096 + 3 + 4
    assert E.summary({"configured": True, "present": True, "config": {}, "state": state})[1] == \
        "Your files are backed up."

    # the day after: unchanged files are shared, what was deleted is gone, what is new is there
    (disk / "kite/home/u/Pictures/b.png").write_text("new")
    os.unlink(disk / "kite/home/u/Holiday [2026] */film.txt")
    second = backup(home, 19, mounts)
    assert second != snap
    assert os.stat(os.path.join(snap, "Pictures/a.png")).st_ino == os.stat(os.path.join(second, "Pictures/a.png")).st_ino
    assert text(second, "Pictures/b.png") == "new" and os.listdir(os.path.join(second, "Holiday [2026] *")) == []
    assert E.read_state()["last_change"] < 100

    # brought back to the home: as any folder
    os.unlink(home / "Pictures")
    os.rename(disk / "kite/home/u/Pictures", home / "Pictures")
    third = backup(home, 20, mounts)
    assert os.stat(os.path.join(snap, "Pictures/a.png")).st_ino == os.stat(os.path.join(third, "Pictures/a.png")).st_ino


@needs_rsync
def test_a_moved_folder_when_its_disk_is_not_connected(tmp_path):
    home, dest = fake_home(tmp_path), tmp_path / "usb"
    dest.mkdir()
    disk = external(tmp_path, home, "Pictures")
    E.write_config(uuid="USB", label="STICK")
    mounts = two_drives(tmp_path)
    os.rename(disk, tmp_path / "away")
    snap = backup(home, 17, mounts)
    assert not os.path.lexists(os.path.join(snap, "Pictures"))              # no link that leads nowhere
    state = E.read_state()
    assert state["elsewhere"] == {"off": ["Pictures"]}
    line = E.summary({"configured": True, "present": True, "config": {}, "state": state})[1]
    assert line == ("“Pictures” is on the external disk, which was not connected, and is not in this backup. "
                    "Everything else is backed up.")
    os.rename(tmp_path / "away", disk)
    first = backup(home, 18, mounts)
    os.rename(disk, tmp_path / "away")
    second = backup(home, 19, mounts)                                        # as it was, for no room
    assert os.stat(os.path.join(first, "Pictures/a.png")).st_ino == os.stat(os.path.join(second, "Pictures/a.png")).st_ino
    assert E.read_state()["elsewhere"] == {"before": ["Pictures"]}
    assert "has it as it was before" in E.elsewhere_words(E.read_state())[0]


@needs_rsync
def test_a_drive_with_one_copy_keeps_a_moved_folder_while_its_disk_is_away(tmp_path):
    home, dest = fake_home(tmp_path), tmp_path / "usb"
    dest.mkdir()
    disk = external(tmp_path, home, "Pictures")
    E.write_config(uuid="USB", label="STICK")
    mounts = two_drives(tmp_path, fstype="exfat")
    snap = backup(home, 18, mounts)
    assert text(snap, "Pictures/a.png") == "png"
    assert E.read_state()["skipped_links"] == 1                             # letter-link, and not Pictures
    os.rename(disk, tmp_path / "away")
    snap = backup(home, 19, mounts)
    assert text(snap, "Pictures/a.png") == "png"
    assert E.read_state()["elsewhere"] == {"before": ["Pictures"]}


@needs_rsync
def test_a_backup_on_the_disk_the_moved_folders_are_on(tmp_path):
    """It is made, it says what that is worth, and never holds itself or a
    file that is the very file in use (a hard link through an older backup's
    link)."""
    home = fake_home(tmp_path)
    disk = external(tmp_path, home, "Pictures", ".config/BraveSoftware")
    pictures = disk / "kite/home/u/Pictures"
    (pictures / "Backups").mkdir()
    mounts = two_drives(tmp_path, dest="none")
    E.write_config(**E.choice_for_path(str(home / "Pictures" / "Backups"), mounts, str(home)))
    assert E.read_config()["uuid"] == "EXT"
    # a backup from before: the folder went in as the link
    old = os.path.join(E.backup_root(str(pictures / "Backups")), "2026-12-10 1000")
    os.makedirs(old)
    os.symlink(pictures, os.path.join(old, "Pictures"))
    os.mkdir(os.path.join(old, ".config"))
    os.symlink(disk / "kite/home/u/.config/BraveSoftware", os.path.join(old, ".config/BraveSoftware"))
    for day in (18, 19):
        snap = backup(home, day, mounts)
        assert text(snap, "Pictures/a.png") == "png" and not os.path.islink(os.path.join(snap, "Pictures"))
        assert os.stat(os.path.join(snap, "Pictures/a.png")).st_ino != os.stat(pictures / "a.png").st_ino
        assert os.listdir(os.path.join(snap, "Pictures/Backups")) == []
        brave = os.path.join(snap, ".config/BraveSoftware")
        assert os.listdir(brave) == ["Brave-Browser"] and not os.path.islink(brave)
        assert os.path.isfile(os.path.join(snap, ".config/Code/User/settings.json"))
        assert E.read_state()["last_size"] > 4096 and E.read_state()["problems"] == 0
    assert os.path.islink(os.path.join(old, "Pictures"))                    # the older one is as it was
    state = E.read_state()
    assert state["elsewhere"] == {"same": ["Pictures", ".config/BraveSoftware"]}
    assert E.summary({"configured": True, "present": True, "config": {}, "state": state})[1] == (
        "Your files are backed up. “Pictures” and “.config/BraveSoftware” are kept on the same drive as this backup: "
        "if that drive fails, both are lost.")


@needs_rsync
def test_an_interrupted_older_backup_with_the_link_in_it_is_carried_on(tmp_path):
    home, dest = fake_home(tmp_path), tmp_path / "usb"
    dest.mkdir()
    disk = external(tmp_path, home, "Pictures", ".config/BraveSoftware")
    work = os.path.join(E.backup_root(str(dest)), E.IN_PROGRESS)
    os.makedirs(os.path.join(work, ".config"))
    os.symlink(disk / "kite/home/u/Pictures", os.path.join(work, "Pictures"))
    os.symlink(disk / "kite/home/u/.config/BraveSoftware", os.path.join(work, ".config/BraveSoftware"))
    E.write_config(uuid="USB", label="STICK")
    snap = backup(home, 18, two_drives(tmp_path))
    assert text(snap, "Pictures/a.png") == "png" and not os.path.islink(os.path.join(snap, "Pictures"))
    assert not os.path.islink(os.path.join(snap, ".config/BraveSoftware"))
    assert sorted(os.listdir(disk / "kite/home/u/Pictures")) == ["a.png"]


@needs_rsync
def test_what_is_elsewhere_is_named_and_not_called_backed_up(tmp_path):
    home, dest = fake_home(tmp_path), tmp_path / "usb"
    dest.mkdir()
    os.symlink("/mnt/data/Music", home / "Music")
    os.symlink("/srv/work", home / "Work")
    os.symlink("/usr/share/themes", home / ".themes")                       # the system's: nobody's files
    os.symlink("/mnt/data/old", home / "Old")
    os.symlink(str(home / "Documents"), home / "Papers")                    # stays in the home
    own = tmp_path / "config" / "kite" / "backup-exclude"
    own.parent.mkdir(parents=True, exist_ok=True)
    own.write_text("/Old\n/Cloud2/\n")                                       # left out on purpose
    for name in ("Cloud", "Cloud2", ".cache/doc"):
        (home / name).mkdir(exist_ok=True)
    mounts = two_drives(tmp_path) + [
        mount(home / "Cloud", fstype="fuse.rclone", source="onedrive:"),
        mount(home / "Cloud2", fstype="fuse.rclone", source="other:"),
        mount(home / ".cache/doc", fstype="fuse.portal", source="portal"),
        mount(home / "Documents", source="/dev/sda1[/elsewhere]", uuid="ROOT")]     # the same disk: is copied
    E.write_config(uuid="USB", label="STICK")
    backup(home, 18, mounts)
    state = E.read_state()
    assert state["elsewhere"] == {"out": ["Music", "Cloud"], "link": ["Work"]}
    head, line = E.summary({"configured": True, "present": True, "config": {}, "state": state})
    assert line == ("“Music” and “Cloud” are on other drives and are not in this backup. “Work” leads to a place "
                    "outside your home folder and is not in this backup. Everything else is backed up.")
    assert "Your files are backed up" not in line


def test_elsewhere_words():
    assert E.elsewhere_words({}) == [] and E.elsewhere_words({"elsewhere": "?"}) == []
    assert E.elsewhere_words({"elsewhere": {"out": ["Pictures"]}}) == \
        ["“Pictures” is on another drive and is not in this backup."]
    assert E.elsewhere_words({"elsewhere": {"out": ["A", "B", "C", "D"]}}) == \
        ["“A”, “B” and 2 more are on other drives and are not in this backup."]


def test_shell_part_names_what_is_elsewhere(tmp_path, monkeypatch):
    E.write_config(uuid="AAAA", label="STICK")
    E.write_state(elsewhere={"out": ["Pictures"]})
    said = run_shell_part(tmp_path, monkeypatch, "echo start unix /media/x\nexit 0\n", auto=False)
    assert said[0][:2] == ("Backup finished", "“Pictures” is on another drive and is not in this backup. "
                                              "Everything else is on STICK.")


def test_a_drive_whose_top_belongs_to_the_system(tmp_path, monkeypatch):
    E.write_config(folder=str(tmp_path), label="KITE-EXT")

    def refused(*_a, **_k):
        raise PermissionError(13, "Permission denied")
    real = os.makedirs
    monkeypatch.setattr(E.os, "makedirs", lambda path, *a, **k: refused() if E.TOP in path else real(path, *a, **k))
    assert E.Run(source=str(tmp_path), out=io.StringIO(), mounts=[])() == E.FAILED
    assert E.read_state()["last_error"] == ("KiteOS may not write in “KITE-EXT”. Choose a folder of your own on that "
                                            "drive instead.")


def moved_away(tmp_path, first):
    """A folder kept on the external disk is backed up as FIRST(folder) leaves it; then the disk is away: the page's words and what the backup has."""
    home = fake_home(tmp_path)
    (home / "Videos").mkdir()
    for n in range(6):
        (home / "Videos" / ("f%d" % n)).write_text("x" * n)
    disk = external(tmp_path, home, "Videos")
    (tmp_path / "usb").mkdir()
    E.write_config(uuid="USB", label="STICK")
    mounts = two_drives(tmp_path)
    done = first(disk / "kite/home/u/Videos")
    assert run_backup(home, mounts, day=18) == 0
    done()
    os.rename(disk, tmp_path / "away")
    assert run_backup(home, mounts, day=19) == 0
    root, names = snapshots_of(tmp_path / "usb")
    return " ".join(E.elsewhere_words(E.read_state())), len(os.listdir(os.path.join(root, names[-1], "Videos")))


def run_backup(home, mounts, day):
    return E.Run(source=str(home), out=io.StringIO(), now=datetime.datetime(2026, 12, day, 10, 0), mounts=mounts)()


def test_a_part_of_a_folder_is_not_called_the_folder(tmp_path, sandbox):
    if os.geteuid() == 0:
        pytest.skip("root reads everything")

    def refuse(folder):
        for name in ("f1", "f2"):
            (folder / name).chmod(0)
        return lambda: [(folder / name).chmod(0o600) for name in ("f1", "f2")]
    words, count = moved_away(tmp_path, refuse)
    assert count == 4 and "only a part of it is in this backup" in words and "as it was before" not in words


def test_a_whole_one_is_and_says_since_when(tmp_path, sandbox):
    words, count = moved_away(tmp_path, lambda _folder: lambda: None)
    assert count == 6 and "this backup has it as it was before (copied " in words


def test_a_link_that_is_a_folder_now_shares_nothing(tmp_path, sandbox):
    """The last backup has a link to a folder on the backup's own drive, the home a real copy of it now."""
    home = fake_home(tmp_path)
    dest = tmp_path / "usb"
    (dest / "films").mkdir(parents=True)
    (dest / "films" / "one").write_text("one")
    os.symlink(dest / "films", home / "Films")
    E.write_config(uuid="USB", label="STICK")
    mounts = two_drives(tmp_path)
    assert run_backup(home, mounts, day=18) == 0
    os.unlink(home / "Films")
    subprocess.run(["cp", "-a", str(dest / "films"), str(home / "Films")], check=True)
    assert run_backup(home, mounts, day=19) == 0
    root, names = snapshots_of(dest)
    kept = os.path.join(root, names[-1], "Films", "one")
    assert os.path.isdir(os.path.dirname(kept)) and not os.path.samefile(kept, dest / "films" / "one")
    (dest / "films" / "one").write_text("TWO")
    with open(kept, encoding="utf-8") as f:
        assert f.read() == "one"


def test_whole_is_said_of_the_drive_that_has_it(tmp_path, sandbox, monkeypatch):
    """Two drives by turns; and one with a single copy, whose run was stopped in the middle."""
    home = fake_home(tmp_path)
    (home / "Videos").mkdir()
    (home / "Videos" / "one").write_text("1")
    disk = external(tmp_path, home, "Videos")
    (tmp_path / "usb").mkdir()
    mounts = two_drives(tmp_path, fstype="exfat")
    E.write_config(uuid="USB", label="STICK")
    assert run_backup(home, mounts, day=18) == 0
    state = E.read_state()
    assert list(state["whole_on"]) == ["USB"] and list(state["whole"]) == ["Videos"]
    other = dict(state["whole_on"], OTHER={"Videos": 5.0})
    E.write_state(whole_on=other)

    run = E.Run(source=str(home), out=io.StringIO(), now=datetime.datetime(2026, 12, 19, 10, 0), mounts=mounts)
    seen = []

    def stopped(_argv):
        seen.append(E.read_state()["whole_on"])
        run.stopping = True
        return 20, [], []
    monkeypatch.setattr(run, "rsync", stopped)
    assert run() == E.STOPPED
    assert seen == [{"USB": {}, "OTHER": {"Videos": 5.0}}]           # written down before anything is changed
    os.rename(disk, tmp_path / "away")
    assert run_backup(home, mounts, day=20) == 0
    assert "only a part of it is in this backup" in " ".join(E.elsewhere_words(E.read_state()))
    assert E.read_state()["whole_on"]["OTHER"] == {"Videos": 5.0}


def test_every_place_has_a_memory_of_its_own():
    places = [{"uuid": "USB"}, {"uuid": "USB", "subpath": "f1"}, {"uuid": "USB", "subpath": "f2"}, {"folder": "/srv/a"}, {"folder": "/srv/b"},
              {"folder": "/srv/a", "mount": "nas:/x"}]
    assert E.place_key(places[0]) == "USB" and len({E.place_key(p) for p in places}) == len(places)


# ------------------------------------------------ links deeper in the home, and what is there no more --
def usb(tmp_path):
    (tmp_path / "usb").mkdir(exist_ok=True)
    E.write_config(uuid="USB", label="STICK")
    return two_drives(tmp_path)


def page(state=None):
    return E.summary({"configured": True, "present": True, "config": {}, "state": state or E.read_state()})[1]


@needs_rsync
def test_links_deeper_in_the_home_that_lead_elsewhere_are_named(tmp_path, monkeypatch):
    monkeypatch.setattr(E, "NOT_FILES", tuple(n for n in E.NOT_FILES if n != "/tmp"))
    home, mounts = fake_home(tmp_path), usb(tmp_path)
    work = tmp_path / "work"
    work.mkdir()
    (home / "Documents/deep").mkdir()
    (home / "Videos").mkdir()
    os.symlink(work, home / "Documents/deep/Work")
    os.symlink("/mnt/data/old", home / "Documents/Old [1]")                 # its drive is away
    os.symlink(work, home / ".cache/thumbs/x")                              # left out anyway
    os.symlink(work, home / ".config/Code/CachedData/y")
    os.symlink("/no/such/place", home / ".config/lock")                     # nobody's files
    os.symlink("/usr/bin/python3", home / ".config/python")
    os.symlink("/", home / ".config/root")
    os.symlink("../../Pictures", home / "Documents/deep/inside")
    os.symlink(work, home / "Videos/far")                                   # in a folder on the external disk
    os.symlink(home / "Videos", home / "Documents/films")                   # is in the backup, where it is
    external(tmp_path, home, "Videos")
    snap = backup(home, 18, mounts)
    assert E.read_state()["elsewhere"] == {"out": ["Documents/Old [1]"], "link": ["Documents/deep/Work", "Videos/far"]}
    assert "“Documents/deep/Work” and “Videos/far” lead to places outside your home folder" in page()
    assert os.path.islink(os.path.join(snap, "Documents/deep/Work"))


@needs_rsync
def test_the_disk_is_there_and_only_the_folder_is_not(tmp_path):
    home, mounts = fake_home(tmp_path), usb(tmp_path)
    disk = external(tmp_path, home, "Pictures", "Downloads")
    (disk / "kite/.kite-storage").write_text("machine=x\n")
    os.rename(disk / "kite/home/u/Downloads", tmp_path / "gone1")
    backup(home, 17, mounts)
    os.rename(disk / "kite/home/u/Pictures", tmp_path / "gone2")
    snap = backup(home, 18, mounts)
    assert text(snap, "Pictures/a.png") == "png"                            # it stays in the backup
    assert E.read_state()["elsewhere"] == {"gone": ["Downloads"], "gonebefore": ["Pictures"]}
    assert "not connected" not in page()
    assert "“Downloads” is missing from the external disk and is not in this backup." in page()
    assert "“Pictures” is missing from the external disk: this backup has it as it was before (copied " in page()


@needs_rsync
@pytest.mark.parametrize("absolute", (True, False))
@pytest.mark.parametrize("older", ("none", "link", "folder"))
def test_a_moved_folder_under_a_folder_that_is_a_link(tmp_path, absolute, older):
    """~/.config leads to ~/dots/config, and a folder in it is on the external disk: rsync would go
    through the backup's own ~/.config, which leads into the home."""
    home, mounts = fake_home(tmp_path), usb(tmp_path)
    if older == "folder":
        backup(home, 16, mounts)
    (home / "dots").mkdir()
    os.rename(home / ".config", home / "dots/config")
    os.symlink(home / "dots/config" if absolute else "dots/config", home / ".config")
    if older == "link":
        backup(home, 17, mounts)
    disk = external(tmp_path, home, ".config/BraveSoftware")
    live = disk / "kite/home/u/.config/BraveSoftware/Brave-Browser/Default/Bookmarks"
    before = os.stat(live)
    for day in (18, 19):
        snap = backup(home, day, mounts)
        assert os.path.islink(os.path.join(snap, ".config"))
        kept = os.path.join(snap, "dots/config/BraveSoftware")
        assert not os.path.islink(kept) and text(kept, "Brave-Browser/Default/Bookmarks") == "{}"
        assert not os.path.samefile(live, os.path.join(kept, "Brave-Browser/Default/Bookmarks"))
        assert text(snap, "dots/config/Code/User/settings.json") == "{}"
        assert E.read_state()["elsewhere"] == {}
    after = os.stat(live)
    assert (before.st_ino, before.st_ctime_ns) == (after.st_ino, after.st_ctime_ns)      # nobody touched it
    assert sorted(os.listdir(home / "dots/config")) == ["BraveSoftware", "Code"]
    assert not [n for n in os.listdir(E.tempfile.gettempdir()) if n.startswith("kite-backup-")]
    live.write_text("TWO")
    assert text(snap, "dots/config/BraveSoftware/Brave-Browser/Default/Bookmarks") == "{}"


@needs_rsync
def test_the_same_on_a_drive_with_one_copy(tmp_path):
    home, mounts = fake_home(tmp_path), usb(tmp_path)
    os.rename(home / ".config", home / "config")
    os.symlink(home / "config", home / ".config")
    external(tmp_path, home, ".config/BraveSoftware")
    mounts = two_drives(tmp_path, fstype="exfat")
    for day in (18, 19):
        snap = backup(home, day, mounts)
        assert text(snap, "config/BraveSoftware/Brave-Browser/Default/Bookmarks") == "{}"
        assert not os.path.lexists(os.path.join(snap, ".config"))


@needs_rsync
def test_without_a_look_at_the_home_no_older_backup_is_compared_with(tmp_path, monkeypatch):
    home, mounts = fake_home(tmp_path), usb(tmp_path)
    films = tmp_path / "usb" / "films"
    films.mkdir()
    (films / "one").write_text("one")
    os.symlink(films, home / "Documents/Films")
    backup(home, 18, mounts)
    os.unlink(home / "Documents/Films")
    subprocess.run(["cp", "-a", str(films), str(home / "Documents/Films")], check=True)
    monkeypatch.setattr(E.Run, "look", lambda self, _argv: b"")               # find is not there, or was killed
    snap = backup(home, 19, mounts)
    assert text(snap, "Documents/Films/one") == "one" and not os.path.samefile(films / "one", os.path.join(snap, "Documents/Films/one"))


@needs_rsync
def test_a_folder_above_that_leads_out_of_the_home_is_named_itself(tmp_path, monkeypatch):
    monkeypatch.setattr(E, "NOT_FILES", tuple(n for n in E.NOT_FILES if n != "/tmp"))
    home, mounts = fake_home(tmp_path), usb(tmp_path)
    os.rename(home / ".config", tmp_path / "config-away")
    os.symlink(tmp_path / "config-away", home / ".config")
    external(tmp_path, home, ".config/BraveSoftware")
    snap = backup(home, 18, mounts)
    assert E.read_state()["elsewhere"] == {"link": [".config"]}
    assert os.path.islink(os.path.join(snap, ".config"))
    assert text(snap, "Documents/letter.txt") == "dear owner\n"


@needs_rsync
@pytest.mark.parametrize("moved", (False, True))
def test_a_deep_link_that_is_a_folder_now_shares_nothing(tmp_path, moved):
    """The last backup has a link deep in the home to a folder on the backup's own drive."""
    home, mounts = fake_home(tmp_path), usb(tmp_path)
    films = tmp_path / "usb" / "films"
    (films / "sub").mkdir(parents=True)
    (films / "one").write_text("one")
    (films / "sub" / "two").write_text("two")
    (home / "Videos/2026 [a]").mkdir(parents=True)
    os.symlink(films, home / "Videos/2026 [a]/Films")
    (home / "Videos/2026 [a]/three").write_text("three")
    where = external(tmp_path, home, "Videos") / "kite/home/u" if moved else home
    first = backup(home, 18, mounts)
    os.unlink(where / "Videos/2026 [a]/Films")
    subprocess.run(["cp", "-a", str(films), str(where / "Videos/2026 [a]/Films")], check=True)
    second = backup(home, 19, mounts)
    kept = os.path.join(second, "Videos/2026 [a]/Films")
    assert not os.path.islink(kept) and text(kept, "one") == "one" and text(kept, "sub/two") == "two"
    for name in ("one", "sub/two"):
        assert not os.path.samefile(os.path.join(kept, name), films / name), name
    assert os.path.samefile(os.path.join(first, "Videos/2026 [a]/three"), os.path.join(second, "Videos/2026 [a]/three"))
    third = backup(home, 20, mounts)                                        # from here on as any other
    assert os.path.samefile(os.path.join(kept, "one"), os.path.join(third, "Videos/2026 [a]/Films/one"))


def disturbed(tmp_path, monkeypatch, words):
    """An rsync beside which WORDS (shell) happen when it has made its list."""
    fake = tmp_path / "rsync"
    fake.write_text("#!/bin/sh\ncase \"$*\" in *progress2*) (%s) & ;; esac\nexec rsync \"$@\"\n" % words)
    fake.chmod(0o755)
    monkeypatch.setenv("KITE_BACKUP_RSYNC", str(fake))
    monkeypatch.setenv("KITE_BACKUP_RSYNC_EXTRA", "--bwlimit=1000")


@needs_rsync
def test_files_that_vanish_are_counted_and_are_no_fault(tmp_path, monkeypatch):
    home, mounts = fake_home(tmp_path), usb(tmp_path)
    (home / "Videos").mkdir()
    (home / "Videos/0").write_bytes(b"x" * 1500000)
    for n in ("é 1", "é 2", "é 3"):
        (home / "Videos" / n).write_text(n)
    disk = external(tmp_path, home, "Videos")
    disturbed(tmp_path, monkeypatch, "sleep 0.6; rm '%s'/é*" % (disk / "kite/home/u/Videos"))
    backup(home, 18, mounts)
    state = E.read_state()
    assert state["vanished"] == 3 and state["problems"] == 0 and state["last_result"] == "ok"
    assert page() == "3 files were gone before they could be copied. Everything else is backed up."
    assert list(state["whole"]) == ["Videos"]                               # they are nowhere: nothing is missing
    monkeypatch.delenv("KITE_BACKUP_RSYNC")
    monkeypatch.delenv("KITE_BACKUP_RSYNC_EXTRA")
    backup(home, 19, mounts)
    assert E.read_state()["vanished"] == 0 and page() == "Your files are backed up."
    assert E.vanished_words({"vanished": 1}) == ["1 file was gone before it could be copied."]


@needs_rsync
def test_a_folder_that_was_renamed_under_the_backup_is_not_whole(tmp_path, monkeypatch):
    home, mounts = fake_home(tmp_path), usb(tmp_path)
    (home / "Videos/a").mkdir(parents=True)
    (home / "Videos/0").write_bytes(b"x" * 1500000)
    (home / "Videos/a/film").write_text("film")
    v = external(tmp_path, home, "Videos") / "kite/home/u/Videos"
    disturbed(tmp_path, monkeypatch, "sleep 0.6; mv '%s/a' '%s/b'" % (v, v))
    backup(home, 18, mounts)
    assert E.read_state()["vanished"] == 1 and E.read_state()["whole"] == {}


@needs_rsync
def test_a_name_with_an_accent_in_a_fault(tmp_path):
    if os.geteuid() == 0:
        pytest.skip("root reads everything")
    home, mounts = fake_home(tmp_path), usb(tmp_path)
    (home / "Café.txt").write_text("x")
    (home / "Café.txt").chmod(0)
    backup(home, 18, mounts)
    assert "“Café.txt”" in page()


def test_everything_and_everything_else():
    assert E.everything({"elsewhere": {"same": ["A"]}}) and E.everything({})
    for state in ({"problems": 1}, {"vanished": 2}, {"elsewhere": {"out": ["A"]}}, {"skipped_links": 1}):
        assert not E.everything(state), state


@needs_rsync
def test_a_file_system_of_its_own_in_the_home_is_named(tmp_path, monkeypatch):
    """A btrfs subvolume is in no list of mounts, and rsync passes over it."""
    home, mounts = fake_home(tmp_path), usb(tmp_path)
    real = E.Run.look
    monkeypatch.setattr(E.Run, "look", lambda self, argv: __import__("re").sub(
        rb"d\d+\0Documents\0", b"d999\0Documents\0", real(self, argv)))
    backup(home, 18, mounts)
    assert E.read_state()["elsewhere"] == {"volume": ["Documents"]}
    assert "“Documents” is kept apart from the rest of your home folder on the disk and is not in this backup." in page()


def test_what_is_lost_comes_first_and_all_names_are_there():
    names = ["folder %d" % n for n in range(40)]
    state = {"last_result": "ok", "last_ok": time.time(), "vanished": 2, "problems": 5, "problem_names": ["a", "b", "c", "d", "e"],
             "elsewhere": {"link": names, "same": ["Films"], "gone": ["Videos"], "out": ["Cloud"], "before": ["Music"]}}
    info = {"configured": True, "present": True, "config": {}, "state": state}
    _head, line, notes = E.report(info)
    assert [n.lost for n in notes] == [True, True] + [False] * 5 and line == "Everything else is backed up."
    assert notes[0].names == ["a", "b", "c", "d", "e"] and "“Videos” is missing" in notes[1].words
    assert next(n for n in notes if "outside your home" in n.words).names == names
    assert "file system" not in " ".join(n.words for n in notes)
    assert all(n.words.endswith(".") and "{" not in n.words for n in notes)
    assert E.report(dict(info, state=dict(state, last_result="stopped", last_attempt=time.time())))[2] == []


def test_thousands_of_links_take_no_time(tmp_path):
    newest = tmp_path / "newest"
    (newest / "d0").mkdir(parents=True)
    dirs = ["d0"]
    for n in range(3000):
        os.symlink("/", newest / ("l%d" % n))
        dirs += ["l%d" % n, "l%d/sub" % n]
    begun = time.monotonic()
    turned = E.turned_real(dirs, str(newest))
    assert len(turned) == E.TURNED_MOST + 1 and not [t for t in turned if "/" in t]
    home = tmp_path / "home"
    home.mkdir()
    links = {"a/%d" % n: "/mnt/data/%d" % n for n in range(30000)}
    links.update({"b": "/usr/bin/x", "c": str(home) + "/d", "e": "/run/media/u/stick"})
    out = E.links_out(str(home), links)
    assert len(out) == 30001 and "e" in out and "b" not in out and "c" not in out
    assert time.monotonic() - begun < 5
    assert E.not_excluded([], list(links), [], stop=lambda: True) == set()
