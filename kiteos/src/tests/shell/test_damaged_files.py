"""Settings that a power cut, a full disk or another program left damaged, and a home that cannot be written to, never
keep the desktop from starting."""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
USR = os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr")
CONFIG = os.path.join(USR, "bin", "kite-shell-config")
JUNK = (b"", b"\x00" * 300, b"\xff\xfe\x80[kite-shell\n= =\n[[]\n\\", b"[core]\nplugins = \xe9\xff\n")


def run(home, *args):
    env = dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(home / ".config"), PYTHONDONTWRITEBYTECODE="1",
               KITE_SHELL_DATA=os.path.join(USR, "share", "kite", "shell"), KITE_SHELL_LIB=os.path.join(USR, "lib", "kite", "shell"),
               KITE_ACCENT="/bin/true")
    return subprocess.run([sys.executable, CONFIG] + list(args), env=env, capture_output=True, text=True, timeout=30)


def test_the_compositors_file_is_made_from_any_damage(tmp_path):
    folder = tmp_path / ".config" / "kite"
    folder.mkdir(parents=True)
    for junk in JUNK:
        for name in ("wayfire.ini", "look.ini", "keys", "shortcuts.json") + (("shell.ini",) if b"core" not in junk else ()):
            (folder / name).write_bytes(junk)
        done = run(tmp_path, "build")
        assert done.returncode == 0, done.stderr
        text = (folder / "wayfire.ini").read_text(encoding="utf-8")
        assert "[autostart]" in text and "kite-autostart" in text
        assert run(tmp_path, "set", "kite-shell", "taskbar_size", "large").returncode == 0
        assert "taskbar_size = large" in (folder / "shell.ini").read_text(encoding="utf-8")


def test_a_failed_write_leaves_nothing_behind(tmp_path):
    folder = tmp_path / ".config" / "kite"
    folder.mkdir(parents=True)
    (folder / "shell.ini").mkdir()                          # cannot be replaced by a file
    assert run(tmp_path, "set", "kite-shell", "taskbar_size", "large").returncode != 0
    assert not [n for n in os.listdir(folder) if n.startswith(".kite-")]


def test_the_guard_starts_the_shell_without_a_log(tmp_path):
    ran = tmp_path / "ran"
    shell = tmp_path / "shell"
    shell.write_text("#!/bin/sh\necho hello\necho x >>%s\nexit 3\n" % ran)      # 3: another shell runs, the guard ends
    shell.chmod(0o755)
    cache = tmp_path / "cache"
    cache.write_text("a file where the folder should be")
    env = dict(os.environ, HOME=str(tmp_path), XDG_CACHE_HOME=str(cache), XDG_RUNTIME_DIR=str(tmp_path), KITE_SHELL_BIN=str(shell),
               WAYLAND_DISPLAY="", XDG_SESSION_ID="")
    subprocess.run(["/bin/sh", os.path.join(USR, "lib", "kite", "shell", "kite-shell-guard")], env=env, timeout=20,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    assert ran.exists()


def test_damaged_choices_do_not_stop_idle_locking(tmp_path, monkeypatch):
    sys.path.insert(0, os.path.join(USR, "lib", "kite", "shell"))
    from kiteshell import idlepolicy
    path = tmp_path / "idle.conf"
    for junk in JUNK:
        path.write_bytes(junk)
        assert idlepolicy.settings(str(path))["SLEEP_ON_BATTERY"] == idlepolicy.DEFAULTS["SLEEP_ON_BATTERY"]


def test_a_full_disk_under_the_log_changes_nothing():
    code = ("import sys; sys.path.insert(0, %r)\nfrom kiteshell import quietlog\nquietlog.install()\n"
            "print('a'); print('b', file=sys.stderr, flush=True); sys.stdout.write('no line end')")
    code %= os.path.join(USR, "lib", "kite", "shell")
    with open("/dev/full", "w") as full:
        assert subprocess.run([sys.executable, "-c", code], stdout=full, stderr=full).returncode == 0
    said = subprocess.run([sys.executable, "-c", code + "; sys.stdout.flush()"], capture_output=True, text=True)
    assert said.stdout == "a\nno line end" and said.stderr == "b\n"
    lock = open(os.path.join(USR, "lib", "kite", "shell", "kite-lock"), encoding="utf-8").read()
    assert lock.index("quietlog.install()") < lock.index("return watch(fd)")
