"""The logs of a session that goes on for weeks (kiteshell/logsize.py)."""
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell"))
from kiteshell import logsize  # noqa: E402


def test_it_is_shortened_under_its_writer(tmp_path):
    log = tmp_path / "session.log"
    writer = subprocess.Popen(["sh", "-c", 'exec >>"$0"; read x; echo after; read x', str(log)], stdin=subprocess.PIPE)
    while not log.exists():
        pass
    with open(log, "a") as f:
        f.writelines("line %d\n" % n for n in range(20000))
    assert logsize.shorten(str(log), most=100000, keep=5000)
    writer.stdin.write(b"\n")
    writer.stdin.flush()
    while "after" not in log.read_text():
        pass
    writer.stdin.close()
    writer.wait()
    rows = log.read_text().splitlines()
    assert "taken out" in rows[0] and rows[1].startswith("line ") and rows[-2:] == ["line 19999", "after"] and log.stat().st_size < 6000
    assert not logsize.shorten(str(log), most=100000) and not logsize.shorten(str(tmp_path / "none"))


def test_a_link_and_what_is_no_file(tmp_path):
    (tmp_path / "film").write_bytes(b"x\n" * 100000)
    os.symlink(tmp_path / "film", tmp_path / "session.log")
    os.mkfifo(tmp_path / "pipe")
    assert not logsize.shorten(str(tmp_path / "session.log"), most=1000, keep=100) and (tmp_path / "film").stat().st_size == 200000
    assert not logsize.shorten(str(tmp_path / "pipe"), most=1000)


def test_who_writes_them_appends():
    shell = os.path.dirname(os.path.dirname(logsize.__file__))
    with open(os.path.join(shell, "kite-session"), encoding="utf-8") as f:
        session = f.read()
    assert '>>"$session_log"; cat' in session and 'exec >>"$session_log" 2>&1' in session
    with open(os.path.join(shell, "kite-shell-guard"), encoding="utf-8") as f:
        assert 'exec >>"$LOG" 2>&1' in f.read()
