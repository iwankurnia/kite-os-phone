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
