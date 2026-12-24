"""KiteOS Files: the copy / move engine (kitefiles.engine). Every test works
on a temporary tree; the point is that no file is ever lost or half-written."""
import os
import stat
import sys
import threading

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..",
                                "packages", "kite-shell", "usr", "lib", "kite", "apps"))
from kitefiles import engine  # noqa: E402

ROOT_USER = os.geteuid() == 0


def write(path, data=b"x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    return path


def read(path):
    with open(path, "rb") as f:
        return f.read()


def leftovers(root):
    out = []
    for folder, dirs, files in os.walk(root):
        out += [os.path.join(folder, n) for n in files + dirs if engine.PART in n]
    return out


@pytest.fixture
def tree(tmp_path):
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    dst.mkdir()
    write(str(src / "a.txt"), b"alpha")
    write(str(src / "folder" / "b.txt"), b"bravo")
    write(str(src / "folder" / "deep" / "c.bin"), os.urandom(3 * engine.CHUNK + 17))
    write(str(src / "Résumé ünïcode ✓.txt"), "naïve".encode())
    os.symlink("folder", str(src / "link-to-folder"))
    os.symlink("..", str(src / "folder" / "loop"))      # a link loop
    return tmp_path


@pytest.fixture
def plain_copy(monkeypatch):
    """The read/write path (the tests patch os.read and os.write)."""
    monkeypatch.setattr(engine, "KERNEL_COPY", False)


def job(op, sources, dest, conflict=None, error=None, cancel=None):
    return engine.Job(op, [str(s) for s in sources], None if dest is None else str(dest),
                      ask_conflict=conflict, ask_error=error, cancel=cancel)


# ------------------------------------------------------------------ copy --

def test_copy_tree_bytes_links_and_names(tree):
    src, dst = tree / "src", tree / "dst"
    res = job("copy", [src], dst).run()
    assert res.ok, res.failed
    out = dst / "src"
    assert read(str(out / "a.txt")) == b"alpha"
    assert read(str(out / "folder" / "deep" / "c.bin")) == read(str(src / "folder" / "deep" / "c.bin"))
    assert read(str(out / "Résumé ünïcode ✓.txt")) == "naïve".encode()
    # Links are copied as links, never followed (the loop did not explode).
    assert os.path.islink(str(out / "link-to-folder"))
    assert os.readlink(str(out / "link-to-folder")) == "folder"
    assert os.path.islink(str(out / "folder" / "loop"))
    assert res.created == [str(out)]
    assert not leftovers(str(tree))
    # The source is untouched.
    assert read(str(src / "a.txt")) == b"alpha"


def test_copy_keeps_mode_and_mtime(tree):
    f = tree / "src" / "a.txt"
    os.chmod(str(f), 0o640)
    os.utime(str(f), (1_000_000_000, 1_000_000_000))
    res = job("copy", [f], tree / "dst").run()
    assert res.ok
    st = os.stat(str(tree / "dst" / "a.txt"))
    assert stat.S_IMODE(st.st_mode) == 0o640
    assert int(st.st_mtime) == 1_000_000_000


def test_progress_reaches_total(tree):
    j = job("copy", [tree / "src"], tree / "dst")
    j.run()
    p = j.progress
    assert p.phase == "done"
    assert p.total_bytes > 3 * engine.CHUNK
    assert p.done_bytes == p.total_bytes
    assert p.fraction() == 1.0


def test_paste_into_same_folder_keeps_both(tree):
    src = tree / "src"
    res = job("copy", [src / "a.txt"], src).run()
    assert res.ok
    assert res.created == [str(src / "a (2).txt")]
    assert read(str(src / "a (2).txt")) == b"alpha"
    res = job("copy", [src / "a.txt"], src).run()
    assert res.created == [str(src / "a (3).txt")]


def test_duplicate_folder(tree):
    src = tree / "src"
    res = job("copy", [src / "folder"], None).run()
    assert res.ok
    assert res.created == [str(src / "folder (2)")]
    assert read(str(src / "folder (2)" / "b.txt")) == b"bravo"


def test_refuses_folder_into_itself(tree):
    src = tree / "src"
    msg = engine.check_sources("copy", [str(src)], str(src / "folder"))
    assert msg and "into itself" in msg
    assert engine.check_sources("move", [str(src)], str(src)) is not None
    res = job("move", [src], src / "folder" / "deep").run()
    assert not res.ok
    assert res.failed and "into itself" in res.failed[0][1]
    assert os.path.isdir(str(src / "folder" / "deep"))
    assert read(str(src / "a.txt")) == b"alpha"


def test_link_into_its_target_is_fine(tree):
    # Copying the LINK into the folder it points at is not "into itself".
    src = tree / "src"
    res = job("copy", [src / "link-to-folder"], src / "folder").run()
    assert res.ok
    assert os.path.islink(str(src / "folder" / "link-to-folder"))


# -------------------------------------------------------------- conflicts --

def clash_tree(tree):
    dst = tree / "dst"
    write(str(dst / "a.txt"), b"OLD")
    write(str(dst / "folder" / "b.txt"), b"OLD-B")
    write(str(dst / "folder" / "only-here.txt"), b"keep me")
    return dst


def test_conflict_skip_leaves_target(tree):
    dst = clash_tree(tree)
    asked = []

    def ask(c):
        asked.append((c.name, c.kind, tuple(c.choices)))
        return engine.SKIP, False
    res = job("copy", [tree / "src" / "a.txt"], dst, conflict=ask).run()
    assert asked == [("a.txt", "file", (engine.REPLACE, engine.KEEP, engine.SKIP))]
    assert read(str(dst / "a.txt")) == b"OLD"
    assert res.skipped and res.ok


def test_conflict_replace_file(tree):
    dst = clash_tree(tree)
    res = job("copy", [tree / "src" / "a.txt"], dst, conflict=lambda c: (engine.REPLACE, False)).run()
    assert res.ok
    assert read(str(dst / "a.txt")) == b"alpha"
    assert not leftovers(str(tree))


def test_conflict_keep_both(tree):
    dst = clash_tree(tree)
    res = job("copy", [tree / "src" / "a.txt"], dst, conflict=lambda c: (engine.KEEP, False)).run()
    assert res.created == [str(dst / "a (2).txt")]
    assert read(str(dst / "a.txt")) == b"OLD"
    assert read(str(dst / "a (2).txt")) == b"alpha"


def test_conflict_merge_folder_asks_inside(tree):
    dst = clash_tree(tree)
    asked = []

    def ask(c):
        asked.append((c.name, c.kind))
        if c.kind == "folder":
            return engine.MERGE, False
        return engine.REPLACE, False
    res = job("copy", [tree / "src" / "folder"], dst, conflict=ask).run()
    assert res.ok, res.failed
    assert asked == [("folder", "folder"), ("b.txt", "file")]
    assert read(str(dst / "folder" / "b.txt")) == b"bravo"
    assert read(str(dst / "folder" / "only-here.txt")) == b"keep me"
    assert read(str(dst / "folder" / "deep" / "c.bin"))


def test_apply_to_all(tree):
    dst = tree / "dst"
    for n in ("1", "2", "3"):
        write(str(tree / "src2" / (n + ".txt")), b"new" + n.encode())
        write(str(dst / (n + ".txt")), b"old")
    calls = []

    def ask(c):
        calls.append(c.name)
        return engine.KEEP, True
    srcs = [tree / "src2" / (n + ".txt") for n in ("1", "2", "3")]
    res = job("copy", srcs, dst, conflict=ask).run()
    assert calls == ["1.txt"]
    assert sorted(os.path.basename(p) for p in res.created) == ["1 (2).txt", "2 (2).txt", "3 (2).txt"]


def test_file_over_folder_cannot_replace(tree):
    dst = tree / "dst"
    os.mkdir(str(dst / "a.txt"))
    seen = []

    def ask(c):
        seen.append(c.choices)
        return engine.REPLACE, False          # not offered: treated as Skip
    res = job("copy", [tree / "src" / "a.txt"], dst, conflict=ask).run()
    assert seen == [[engine.KEEP, engine.SKIP]]
    assert os.path.isdir(str(dst / "a.txt"))
    assert res.skipped


def test_cancel_from_conflict(tree):
    dst = clash_tree(tree)
    res = job("copy", [tree / "src" / "a.txt", tree / "src" / "folder"], dst,
              conflict=lambda c: (engine.CANCEL, False)).run()
    assert res.cancelled
    assert read(str(dst / "a.txt")) == b"OLD"


def test_name_taken_during_copy_is_never_overwritten(tree, monkeypatch):
    """A file appears under the final name while the copy runs: the copy
    must keep both, not overwrite it."""
    dst = tree / "dst"
    real = engine.Job._copy_file

    def racing(self, src, target, st, replace):
        if os.path.basename(target) == "a.txt" and not os.path.exists(target):
            write(target, b"SOMEONE ELSE")
        return real(self, src, target, st, replace)
    monkeypatch.setattr(engine.Job, "_copy_file", racing)
    res = job("copy", [tree / "src" / "a.txt"], dst).run()
    assert res.ok
    assert read(str(dst / "a.txt")) == b"SOMEONE ELSE"
    assert read(str(dst / "a (2).txt")) == b"alpha"


# ---------------------------------------------------------- cancel, errors --

def test_cancel_mid_file_leaves_no_partial(tree, plain_copy):
    cancel = threading.Event()
    src = tree / "src" / "folder" / "deep" / "c.bin"
    real_read = os.read
    count = {"n": 0}

    def slow_read(fd, n):
        count["n"] += 1
        if count["n"] == 2:
            cancel.set()
        return real_read(fd, n)
    os.read = slow_read
    try:
        res = job("copy", [src], tree / "dst", cancel=cancel).run()
    finally:
        os.read = real_read
    assert res.cancelled
    assert not os.path.exists(str(tree / "dst" / "c.bin"))
    assert not leftovers(str(tree))
    assert os.path.getsize(str(src)) == 3 * engine.CHUNK + 17


def test_failed_write_leaves_no_partial_and_asks(tree, monkeypatch, plain_copy):
    real_write = os.write
    state = {"n": 0}

    def failing_write(fd, data):
        state["n"] += 1
        if state["n"] == 2:
            raise OSError(28, "No space left on device")
        return real_write(fd, data)
    monkeypatch.setattr(os, "write", failing_write)
    errors = []

    def ask_error(path, message):
        errors.append((os.path.basename(path), message))
        return engine.SKIP
    res = job("copy", [tree / "src" / "folder" / "deep" / "c.bin"], tree / "dst", error=ask_error).run()
    assert errors == [("c.bin", "There is no space left on the drive.")]
    assert res.failed
    assert not os.path.exists(str(tree / "dst" / "c.bin"))
    assert not leftovers(str(tree))


def test_retry_after_error(tree, monkeypatch):
    real_open = os.open
    state = {"n": 0}

    def flaky_open(path, flags, *a):
        if os.fsdecode(path).endswith("a.txt") and state["n"] == 0:
            state["n"] += 1
            raise PermissionError(13, "Permission denied")
        return real_open(path, flags, *a)
    monkeypatch.setattr(os, "open", flaky_open)
    answers = iter([engine.RETRY])
    res = job("copy", [tree / "src" / "a.txt"], tree / "dst", error=lambda p, m: next(answers)).run()
    assert res.ok
    assert read(str(tree / "dst" / "a.txt")) == b"alpha"


@pytest.mark.skipif(ROOT_USER, reason="root ignores permissions")
def test_read_only_target_folder(tree):
    ro = tree / "ro"
    ro.mkdir()
    os.chmod(str(ro), 0o555)
    try:
        msgs = []
        res = job("copy", [tree / "src" / "a.txt"], ro, error=lambda p, m: msgs.append(m) or engine.SKIP).run()
        assert msgs == ["You do not have permission."]
        assert res.failed and os.listdir(str(ro)) == []
    finally:
        os.chmod(str(ro), 0o755)


@pytest.mark.skipif(ROOT_USER, reason="root ignores permissions")
def test_unreadable_file_is_reported_rest_copied(tree):
    secret = tree / "src" / "folder" / "secret.txt"
    write(str(secret), b"s")
    os.chmod(str(secret), 0)
    try:
        msgs = []
        res = job("copy", [tree / "src"], tree / "dst", error=lambda p, m: msgs.append(p) or engine.SKIP).run()
        assert msgs == [str(secret)]
        assert read(str(tree / "dst" / "src" / "folder" / "b.txt")) == b"bravo"
        assert not os.path.exists(str(tree / "dst" / "src" / "folder" / "secret.txt"))
        assert stat.S_IMODE(os.stat(str(secret)).st_mode) == 0   # the source is not changed
    finally:
        os.chmod(str(secret), 0o644)


def test_skip_all_errors(tree, monkeypatch):
    real_open = os.open

    def deny(path, flags, *a):
        if os.fsdecode(path).endswith(".txt") and not flags & os.O_CREAT:
            raise PermissionError(13, "Permission denied")
        return real_open(path, flags, *a)
    monkeypatch.setattr(os, "open", deny)
    asked = []
    res = job("copy", [tree / "src"], tree / "dst",
              error=lambda p, m: asked.append(p) or engine.SKIP_ALL).run()
    assert len(asked) == 1
    assert len(res.failed) == 3
    assert read(str(tree / "dst" / "src" / "folder" / "deep" / "c.bin"))


# ------------------------------------------------------------------ move --

def test_move_same_drive_is_a_rename(tree):
    src, dst = tree / "src", tree / "dst"
    ino = os.lstat(str(src / "folder")).st_ino
    res = job("move", [src / "folder", src / "a.txt"], dst).run()
    assert res.ok
    assert os.lstat(str(dst / "folder")).st_ino == ino
    assert not os.path.exists(str(src / "folder"))
    assert read(str(dst / "a.txt")) == b"alpha"


def test_move_into_same_folder_does_nothing(tree):
    src = tree / "src"
    res = job("move", [src / "a.txt"], src).run()
    assert res.ok and res.created == []
    assert read(str(src / "a.txt")) == b"alpha"


def test_move_conflict_skip_keeps_source(tree):
    dst = clash_tree(tree)
    res = job("move", [tree / "src" / "a.txt"], dst, conflict=lambda c: (engine.SKIP, False)).run()
    assert read(str(tree / "src" / "a.txt")) == b"alpha"
    assert read(str(dst / "a.txt")) == b"OLD"
    assert res.skipped


def test_move_merge_keeps_skipped_sources(tree):
    dst = clash_tree(tree)

    def ask(c):
        return (engine.MERGE, False) if c.kind == "folder" else (engine.SKIP, False)
    res = job("move", [tree / "src" / "folder"], dst, conflict=ask).run()
    assert res.ok
    # b.txt was skipped: still in the source, which therefore still exists.
    assert read(str(tree / "src" / "folder" / "b.txt")) == b"bravo"
    assert read(str(dst / "folder" / "b.txt")) == b"OLD-B"
    assert os.path.exists(str(dst / "folder" / "deep" / "c.bin"))
    assert not os.path.exists(str(tree / "src" / "folder" / "deep"))


def test_move_across_drives_copies_then_deletes(tree, monkeypatch):
    monkeypatch.setattr(engine, "_same_device", lambda a, b: False)
    src, dst = tree / "src", tree / "dst"
    data = read(str(src / "folder" / "deep" / "c.bin"))
    res = job("move", [src / "folder"], dst).run()
    assert res.ok, res.failed
    assert read(str(dst / "folder" / "deep" / "c.bin")) == data
    assert os.path.islink(str(dst / "folder" / "loop"))
    assert not os.path.exists(str(src / "folder"))


def test_move_across_drives_failure_keeps_source(tree, monkeypatch, plain_copy):
    monkeypatch.setattr(engine, "_same_device", lambda a, b: False)
    real_write = os.write

    def failing(fd, data):
        if len(data) > 1000:
            raise OSError(28, "No space left on device")
        return real_write(fd, data)
    monkeypatch.setattr(os, "write", failing)
    src = tree / "src"
    res = job("move", [src / "folder"], tree / "dst", error=lambda p, m: engine.SKIP).run()
    assert res.failed
    # c.bin failed: it is still at the source, and so is its folder.
    assert os.path.getsize(str(src / "folder" / "deep" / "c.bin")) == 3 * engine.CHUNK + 17
    assert not os.path.exists(str(tree / "dst" / "folder" / "deep" / "c.bin"))
    # b.txt made it and was moved.
    assert read(str(tree / "dst" / "folder" / "b.txt")) == b"bravo"
    assert not os.path.exists(str(src / "folder" / "b.txt"))
    assert not leftovers(str(tree))


def test_unfinished_parts_are_never_carried(tree):
    write(str(tree / "src" / (".x.txt" + engine.PART + "abcdef")), b"half")
    res = job("copy", [tree / "src"], tree / "dst").run()
    assert res.ok
    assert not leftovers(str(tree / "dst"))


# -------------------------------------------------------- delete for ever --

def test_remove_tree_never_follows_links(tree):
    keep = tree / "keep"
    write(str(keep / "precious.txt"), b"precious")
    victim = tree / "victim"
    victim.mkdir()
    os.symlink(str(keep), str(victim / "link-to-keep"))
    os.symlink(str(keep / "precious.txt"), str(victim / "file-link"))
    engine.remove_tree(str(victim))
    assert not os.path.exists(str(victim))
    assert read(str(keep / "precious.txt")) == b"precious"


def test_remove_tree_on_a_link_removes_only_the_link(tree):
    keep = tree / "keep"
    write(str(keep / "precious.txt"), b"precious")
    os.symlink(str(keep), str(tree / "link"))
    res = engine.DeleteJob([str(tree / "link")]).run()
    assert res.ok
    assert not os.path.lexists(str(tree / "link"))
    assert read(str(keep / "precious.txt")) == b"precious"


@pytest.mark.skipif(ROOT_USER, reason="root ignores permissions")
def test_remove_tree_read_only_folder(tree):
    ro = tree / "ro"
    write(str(ro / "inner" / "f.txt"), b"f")
    os.chmod(str(ro / "inner"), 0o555)
    os.chmod(str(ro), 0o555)
    engine.remove_tree(str(ro))
    assert not os.path.exists(str(ro))


# ----------------------------------------------------------- name helpers --

def test_rename_noreplace(tmp_path):
    a = write(str(tmp_path / "a"), b"a")
    b = write(str(tmp_path / "b"), b"b")
    with pytest.raises(FileExistsError):
        engine.rename_noreplace(a, b)
    assert read(b) == b"b" and read(a) == b"a"
    engine.rename_noreplace(a, str(tmp_path / "c"))
    assert read(str(tmp_path / "c")) == b"a"


def test_place_noreplace(tmp_path):
    t = write(str(tmp_path / ".t"), b"new")
    b = write(str(tmp_path / "b"), b"old")
    with pytest.raises(FileExistsError):
        engine.place_noreplace(t, b)
    assert read(b) == b"old" and os.path.exists(t)


# ------------------------------------------------------------ kernel copy --

def test_kernel_copy_falls_back_when_refused(tree, monkeypatch):
    calls = []

    def refuse(*a):
        calls.append(a)
        raise OSError(18, "Invalid cross-device link")
    monkeypatch.setattr(os, "copy_file_range", refuse, raising=False)
    src = tree / "src" / "folder" / "deep" / "c.bin"
    res = job("copy", [src], tree / "dst").run()
    assert res.ok and calls
    assert read(str(tree / "dst" / "c.bin")) == read(str(src))


def test_kernel_copy_error_midway_leaves_no_partial(tree, monkeypatch):
    real = os.copy_file_range
    state = {"n": 0}

    def fail_second(fd_in, fd_out, count, *a):
        state["n"] += 1
        if state["n"] == 2:
            raise OSError(28, "No space left on device")
        return real(fd_in, fd_out, min(count, 1024 * 1024), *a)
    monkeypatch.setattr(os, "copy_file_range", fail_second)
    msgs = []
    src = tree / "src" / "folder" / "deep" / "c.bin"
    res = job("copy", [src], tree / "dst", error=lambda p, m: msgs.append(m) or engine.SKIP).run()
    assert msgs == ["There is no space left on the drive."]
    assert res.failed
    assert not os.path.exists(str(tree / "dst" / "c.bin"))
    assert not leftovers(str(tree))


def test_progress_weighs_items():
    p = engine.Progress()
    p.phase = "working"
    p.total_bytes, p.total_items = 1000, 100
    p.done_items = 50
    assert 0.45 < p.fraction() < 0.55


def test_apply_to_all_crosses_kinds_where_possible(tree):
    dst = clash_tree(tree)          # a.txt (file) and folder/ (folder) clash
    asked = []

    def ask(c):
        asked.append(c.kind)
        return engine.KEEP, True
    res = job("copy", [tree / "src" / "folder", tree / "src" / "a.txt"], dst, conflict=ask).run()
    assert asked == ["folder"]                       # Keep both carried over to the file
    assert sorted(os.path.basename(p) for p in res.created) == ["a (2).txt", "folder (2)"]


def test_merge_for_all_still_asks_about_files(tree):
    dst = clash_tree(tree)
    asked = []

    def ask(c):
        asked.append(c.kind)
        return (engine.MERGE, True) if c.kind == "folder" else (engine.SKIP, False)
    job("copy", [tree / "src" / "folder", tree / "src" / "a.txt"], dst, conflict=ask).run()
    assert asked == ["folder", "file", "file"]       # b.txt inside, then a.txt
    assert read(str(dst / "a.txt")) == b"OLD"


# ------------------------------------------------- renaming by the person --
def test_rename_item_never_takes_another_files_place(tmp_path):
    """photo.jpg to Photo.jpg on a drive that tells them apart, where both are."""
    small, big = write(str(tmp_path / "photo.jpg"), b"small"), write(str(tmp_path / "Photo.jpg"), b"big")
    with pytest.raises(FileExistsError):
        engine.rename_item(small, big)
    assert read(small) == b"small" and read(big) == b"big"
    os.unlink(big)
    engine.rename_item(small, big)
    assert os.listdir(tmp_path) == ["Photo.jpg"]


def test_rename_item_hard_links_are_two_files(tmp_path):
    small, big = write(str(tmp_path / "a.txt")), str(tmp_path / "A.txt")
    os.link(small, big)
    assert not engine.same_entry(small, big)
    with pytest.raises(FileExistsError):
        engine.rename_item(small, big)


def test_rename_item_on_a_drive_that_ignores_case(tmp_path, monkeypatch):
    """As FAT does it: every spelling finds the file, and a name cannot be
    renamed to itself in other letters."""
    small, big = write(str(tmp_path / "photo.jpg"), b"data"), str(tmp_path / "Photo.jpg")
    real_lstat, calls = os.lstat, []

    def find(path):
        folder, name = os.path.split(os.fspath(path))
        return next((os.path.join(folder, n) for n in os.listdir(folder) if n.lower() == name.lower()), path)

    def rename(src, dst):
        calls.append(os.path.basename(dst))
        if os.path.exists(find(dst)):
            raise FileExistsError(17, "File exists", dst)
        os.rename(find(src), dst)
    monkeypatch.setattr(engine, "rename_noreplace", rename)
    monkeypatch.setattr(engine.os, "lstat", lambda p, **k: real_lstat(find(p), **k))
    assert engine.same_entry(small, big)
    engine.rename_item(small, big)
    monkeypatch.undo()
    assert os.listdir(tmp_path) == ["Photo.jpg"] and read(big) == b"data" and len(calls) == 3


def test_a_name_taken_during_the_copy_is_reported_right(tree, monkeypatch):
    """Undo gets the copy's real name, not the file that took it."""
    real = engine.place_noreplace

    def late(tmp, dst):
        if not os.path.exists(dst) and dst.endswith("a.txt"):
            write(dst, b"somebody else")
        return real(tmp, dst)
    monkeypatch.setattr(engine, "place_noreplace", late)
    result = job("copy", [tree / "src" / "a.txt"], tree / "dst").run()
    ((_src, made),) = result.pairs
    assert os.path.basename(made) == "a (2).txt" and read(made) == b"alpha"
