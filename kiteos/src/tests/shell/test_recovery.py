"""Always a way out of a stuck desktop (docs/notes/recovery-audit.md, tier 1):
the shell's guard, kite-desktop-restart, the Ctrl+Alt+Delete screen
(kite-safety), the lock screen's watcher, the idle watcher's guard and Task
Manager's "Restart the desktop". Nothing here touches the running session:
fake shells, a fake /proc, fake buses; no real notification is sent."""
import importlib.machinery
import importlib.util
import os
import signal
import socket
import subprocess
import sys
import threading
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
PKG = os.path.join(ROOT, "packages", "kite-shell")
SHELL = os.path.join(PKG, "usr", "lib", "kite", "shell")
BIN = os.path.join(PKG, "usr", "bin")
GUARD = os.path.join(SHELL, "kite-shell-guard")
sys.path.insert(0, SHELL)
sys.path.insert(0, HERE)

from test_existing_tasks import groups, load as load_tasks, mk, world  # noqa: E402,F401


def load_script(name, path):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def script(tmp_path, name, body):
    path = tmp_path / name
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(0o755)
    return str(path)


def lines(path):
    return path.read_text().splitlines() if path.exists() else []


# ------------------------------------------------------- kite-shell-guard --
def guard_env(tmp_path, shell, **extra):
    """The guard's world, faked: no logind session, notifications and the
    "keeps stopping" card go to log files, a back-off of one second."""
    notify = script(tmp_path, "notify", 'echo "$1" >> "%s"\n' % (tmp_path / "notices"))
    # "--locked": asked before each card (logged); locked while tmp/locked exists
    safety = script(tmp_path, "safety", 'case $1 in --locked) echo asked >> "%s"; [ -e "%s" ]; exit ;; esac\n'
                    'echo "$*" >> "%s"\n' % (tmp_path / "asked", tmp_path / "locked", tmp_path / "cards"))
    env = dict(os.environ, KITE_SHELL_BIN=shell, XDG_CACHE_HOME=str(tmp_path / "cache"),
               XDG_RUNTIME_DIR=str(tmp_path), WAYLAND_DISPLAY="", XDG_SESSION_ID="",
               KITE_GUARD_NOTIFY=notify, KITE_SAFETY_BIN=safety, KITE_GUARD_BACKOFF="1")
    env.update(extra)
    return env


def counting_shell(tmp_path, steps):
    """A fake shell that does STEPS[n] on its n-th start (sh lines)."""
    counter = tmp_path / "runs"
    body = 'n=$(cat "%s" 2>/dev/null || echo 0); n=$((n + 1)); echo $n > "%s"\ncase $n in\n' % (counter, counter)
    for i, step in enumerate(steps, 1):
        body += "  %d) %s ;;\n" % (i, step)
    body += "esac\nexit 0\n"
    return script(tmp_path, "kite-shell", body), counter


def ending(tmp_path):
    return 'mkdir -p "%s/kite"; : > "%s/kite/shell-ending"; exit 0' % (tmp_path, tmp_path)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell")
def test_guard_starts_the_shell_after_any_end_until_signed_out(tmp_path):
    shell, counter = counting_shell(tmp_path, [
        "kill -SEGV $$",                        # a crash
        "exit 0",                               # a clean exit (a `kill` made it quit) is no longer for good
        "kill -TERM $$",                        # killed: started again (now in the back-off: 4th start in a minute)
        ending(tmp_path)])                      # signing out marks the end first
    result = subprocess.run(["sh", GUARD], env=guard_env(tmp_path, shell), capture_output=True, text=True,
                            timeout=60)
    assert result.returncode == 0
    assert counter.read_text().strip() == "4"
    crashes = lines(tmp_path / "cache" / "kite" / "shell-crash.log")
    assert any("signal 11" in c for c in crashes) and any("status 0" in c for c in crashes)
    assert any("signal 15" in c for c in crashes) and any("keeps ending" in c for c in crashes)
    # told after the first two crashes; in the back-off the card says it instead
    assert lines(tmp_path / "notices") == ["The desktop stopped and was started again"] * 2
    assert lines(tmp_path / "cards") == ["--stopped 1"]
    assert not (tmp_path / "kite" / "shell-ending").exists()        # the mark is used up


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell")
def test_guard_does_an_asked_for_restart_at_once_and_quietly(tmp_path):
    mark = 'mkdir -p "%s/kite"; : > "%s/kite/shell-restart"; kill -KILL $$' % (tmp_path, tmp_path)
    shell, counter = counting_shell(tmp_path, [mark, mark, mark, mark, ending(tmp_path)])
    start = time.monotonic()
    result = subprocess.run(["sh", GUARD], env=guard_env(tmp_path, shell, KITE_GUARD_BACKOFF="30"),
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 0 and counter.read_text().strip() == "5"
    assert time.monotonic() - start < 20                      # never in the back-off
    assert lines(tmp_path / "cache" / "kite" / "shell-crash.log") == []
    assert lines(tmp_path / "notices") == [] and lines(tmp_path / "cards") == []


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell")
def test_guard_leaves_another_running_shell_and_old_marks(tmp_path):
    shell, counter = counting_shell(tmp_path, ["exit 3"])        # "already running"
    assert subprocess.run(["sh", GUARD], env=guard_env(tmp_path, shell), timeout=30).returncode == 0
    assert counter.read_text().strip() == "1"
    # an ending mark from long ago (another session) does not stop a restart
    old = 'mkdir -p "%s/kite"; : > "%s/kite/shell-ending"; touch -d "10 minutes ago" "%s/kite/shell-ending"; exit 1' \
        % (tmp_path, tmp_path, tmp_path)
    (tmp_path / "runs").unlink()
    shell, counter = counting_shell(tmp_path, [old, ending(tmp_path)])
    assert subprocess.run(["sh", GUARD], env=guard_env(tmp_path, shell), timeout=30).returncode == 0
    assert counter.read_text().strip() == "2"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell")
def test_guard_try_now_signal_never_ends_the_shell(tmp_path):
    alive = tmp_path / "alive"
    shell = script(tmp_path, "kite-shell", 'echo $$ > "%s"\nwhile :; do sleep 0.1; done\n' % alive)
    guard = subprocess.Popen(["sh", GUARD], env=guard_env(tmp_path, shell))
    try:
        for _ in range(50):
            if alive.exists() and alive.read_text().strip():
                break
            time.sleep(0.1)
        pid = int(alive.read_text())
        guard.send_signal(signal.SIGUSR1)
        time.sleep(0.5)
        os.kill(pid, 0)                                       # the shell still runs
        assert guard.poll() is None
        assert alive.read_text().strip() == str(pid)          # not started again either
    finally:
        guard.send_signal(signal.SIGTERM)
        assert guard.wait(timeout=10) == 0


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell")
def test_guard_shows_no_card_over_the_lock_screen(tmp_path):
    """While locked the "keeps stopping" card would take the keyboard from
    the password box: not shown, asked again at the next try."""
    (tmp_path / "locked").touch()
    shell, counter = counting_shell(tmp_path, ["exit 1"] * 5 + [ending(tmp_path)])
    result = subprocess.run(["sh", GUARD], env=guard_env(tmp_path, shell), capture_output=True, text=True,
                            timeout=60)
    assert result.returncode == 0 and counter.read_text().strip() == "6"
    assert lines(tmp_path / "cards") == []
    assert len(lines(tmp_path / "asked")) == 3             # each try in the back-off asks again
    # unlocked: the card comes (once per run of crashes)
    for name in ("runs", "asked", "locked"):
        (tmp_path / name).unlink()
    shell, counter = counting_shell(tmp_path, ["exit 1"] * 5 + [ending(tmp_path)])
    assert subprocess.run(["sh", GUARD], env=guard_env(tmp_path, shell), timeout=60).returncode == 0
    assert lines(tmp_path / "cards") == ["--stopped 1"] and lines(tmp_path / "asked") == ["asked"]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell")
def test_guard_ignores_and_drops_a_stale_restart_mark(tmp_path):
    """A shell-restart mark from long ago must not make the next real crash
    silent and uncounted."""
    stale = ('mkdir -p "%s/kite"; : > "%s/kite/shell-restart"; touch -d "10 minutes ago" "%s/kite/shell-restart";'
             ' kill -SEGV $$' % (tmp_path, tmp_path, tmp_path))
    shell, counter = counting_shell(tmp_path, [stale, ending(tmp_path)])
    assert subprocess.run(["sh", GUARD], env=guard_env(tmp_path, shell), timeout=30).returncode == 0
    assert counter.read_text().strip() == "2"
    assert any("signal 11" in c for c in lines(tmp_path / "cache" / "kite" / "shell-crash.log"))
    assert lines(tmp_path / "notices") == ["The desktop stopped and was started again"]
    assert not (tmp_path / "kite" / "shell-restart").exists()


class FakeCompositor:
    """A Wayland socket file and its lock file, as libwayland leaves them; the
    lock held (a live compositor) or not (one that crashed)."""

    def __init__(self, runtime, name="wayland-t"):
        import fcntl
        self.fcntl = fcntl
        self.name = name
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.bind(os.path.join(str(runtime), name))
        self.lock_fd = os.open(os.path.join(str(runtime), name + ".lock"), os.O_RDWR | os.O_CREAT, 0o600)

    def hold(self):
        self.fcntl.flock(self.lock_fd, self.fcntl.LOCK_EX)

    def crash(self):
        self.fcntl.flock(self.lock_fd, self.fcntl.LOCK_UN)   # the socket file stays behind

    def close(self):
        os.close(self.lock_fd)
        self.sock.close()


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell")
def test_guards_see_a_crashed_compositor_by_its_lock_file(tmp_path):
    comp = FakeCompositor(tmp_path)
    try:
        comp.hold()
        shell, counter = counting_shell(tmp_path, ["kill -SEGV $$", ending(tmp_path)])
        env = guard_env(tmp_path, shell, WAYLAND_DISPLAY=comp.name)
        assert subprocess.run(["sh", GUARD], env=env, timeout=30).returncode == 0
        assert counter.read_text().strip() == "2"                 # alive: started again
        comp.crash()
        (tmp_path / "runs").unlink()
        assert subprocess.run(["sh", GUARD], env=env, timeout=30).returncode == 0
        assert counter.read_text().strip() == "1"                 # its socket is left, but it is gone
        idle, idle_runs = counting_shell(tmp_path, ["kill -SEGV $$"])
        idle_env = dict(env, KITE_POWERD_CHILD=idle)
        powerd = [sys.executable, os.path.join(SHELL, "kite-powerd")]
        (tmp_path / "runs").unlink()
        assert subprocess.run(powerd, env=idle_env, timeout=30).returncode == 0
        assert idle_runs.read_text().strip() == "1"
        comp.hold()
        (tmp_path / "runs").unlink()
        assert subprocess.run(powerd, env=idle_env, timeout=30).returncode == 0
        assert idle_runs.read_text().strip() == "2"               # alive: the crash is followed by a start
    finally:
        comp.close()


# ------------------------------------------------- kite-powerd's own guard --
POWERD = os.path.join(SHELL, "kite-powerd")


def powerd_env(tmp_path, child, **extra):
    env = dict(os.environ, KITE_POWERD_CHILD=child, XDG_CACHE_HOME=str(tmp_path / "cache"),
               XDG_RUNTIME_DIR=str(tmp_path), WAYLAND_DISPLAY="", KITE_GUARD_BACKOFF="1")
    env.update(extra)
    return env


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX")
def test_powerd_guard_restarts_a_crashed_daemon_but_not_a_stopped_one(tmp_path):
    child, counter = counting_shell(tmp_path, ["kill -SEGV $$", "kill -KILL $$", "kill -TERM $$"])
    assert subprocess.run([sys.executable, POWERD], env=powerd_env(tmp_path, child), timeout=60).returncode == 0
    assert counter.read_text().strip() == "3"           # two crashes; SIGTERM is on purpose
    crashes = lines(tmp_path / "cache" / "kite" / "shell-crash.log")
    assert len(crashes) == 2 and "signal 11" in crashes[0] and "signal 9" in crashes[1]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX")
def test_powerd_guard_gives_up_on_a_daemon_that_cannot_run(tmp_path):
    child, counter = counting_shell(tmp_path, ["exit 1"] * 9)
    env = powerd_env(tmp_path, child, KITE_POWERD_GIVE_UP="3")
    assert subprocess.run([sys.executable, POWERD], env=env, timeout=60).returncode == 1
    assert counter.read_text().strip() == "3"
    assert "left stopped" in lines(tmp_path / "cache" / "kite" / "shell-crash.log")[-1]
    # the compositor gone (status 0) or another daemon running (3): one start
    for status in ("0", "3"):
        (tmp_path / "runs").unlink()
        child, counter = counting_shell(tmp_path, ["exit " + status])
        assert subprocess.run([sys.executable, POWERD], env=powerd_env(tmp_path, child), timeout=30).returncode == 0
        assert counter.read_text().strip() == "1"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX")
def test_powerd_guard_gives_up_and_puts_a_dimmed_screen_back(tmp_path):
    panel = tmp_path / "panel"
    panel.mkdir()
    (panel / "brightness").write_text("300\n")
    (tmp_path / "kite-idle-dim").write_text("%s 800 300\n" % panel)
    child, counter = counting_shell(tmp_path, ["exit 1"] * 9)
    env = powerd_env(tmp_path, child, KITE_POWERD_GIVE_UP="2", KITE_POWERD_PAUSE="0.1")
    assert subprocess.run([sys.executable, POWERD], env=env, timeout=60).returncode == 1
    assert (panel / "brightness").read_text().strip() == "800" and not (tmp_path / "kite-idle-dim").exists()


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX")
def test_powerd_guard_looks_again_before_a_restart(tmp_path):
    """Signing out: the daemon ends (status 1) while the compositor still holds
    its lock; by the end of the pause it has gone, so nothing starts again."""
    comp = FakeCompositor(tmp_path)
    try:
        comp.hold()
        child, counter = counting_shell(tmp_path, ['rm -f "%s"; exit 1' % os.path.join(str(tmp_path), comp.name)] * 3)
        env = powerd_env(tmp_path, child, WAYLAND_DISPLAY=comp.name, KITE_POWERD_PAUSE="0.3")
        assert subprocess.run([sys.executable, POWERD], env=env, timeout=30).returncode == 0
        assert counter.read_text().strip() == "1"
    finally:
        comp.close()


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX")
def test_powerd_guard_never_restarts_into_another_compositor(tmp_path):
    """The session ended and a new one came up on the same socket name: a new
    socket (another inode), so the guard ends instead of starting a daemon."""
    comp = FakeCompositor(tmp_path)
    try:
        comp.hold()
        sock = os.path.join(str(tmp_path), comp.name)
        renew = ('rm -f "%s"; %s -c "import socket; s = socket.socket(socket.AF_UNIX); s.bind(\'%s\')"; exit 1'
                 % (sock, sys.executable, sock))
        child, counter = counting_shell(tmp_path, [renew] * 3)
        env = powerd_env(tmp_path, child, WAYLAND_DISPLAY=comp.name, KITE_POWERD_PAUSE="0.1")
        assert subprocess.run([sys.executable, POWERD], env=env, timeout=30).returncode == 0
        assert counter.read_text().strip() == "1"
    finally:
        comp.close()


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX")
def test_powerd_guard_waits_for_a_compositor_that_does_not_answer(tmp_path):
    """Status 4 (no answer) is waited for, not counted as a crash: three of
    them with a give-up limit of two still end in a running daemon."""
    child, counter = counting_shell(tmp_path, ["exit 4", "exit 4", "exit 4", "exit 0"])
    env = powerd_env(tmp_path, child, KITE_POWERD_GIVE_UP="2", KITE_POWERD_PAUSE="0.1")
    assert subprocess.run([sys.executable, POWERD], env=env, timeout=60).returncode == 0
    assert counter.read_text().strip() == "4"
    assert "did not answer" in lines(tmp_path / "cache" / "kite" / "shell-crash.log")[-1]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX")
def test_powerd_guard_giving_up_drops_the_kept_holds(tmp_path):
    (tmp_path / "kite").mkdir()
    (tmp_path / "kite" / "powerd-holds.json").write_text("{}")
    child, _counter = counting_shell(tmp_path, ["exit 1"] * 5)
    env = powerd_env(tmp_path, child, KITE_POWERD_GIVE_UP="2", KITE_POWERD_PAUSE="0.1")
    assert subprocess.run([sys.executable, POWERD], env=env, timeout=60).returncode == 1
    assert not (tmp_path / "kite" / "powerd-holds.json").exists()


def test_powerd_backoff_as_the_old_guard():
    guard = load_script("kite_powerd_guard", POWERD)
    b = guard.Backoff(first_wait=10, give_up=8)
    assert [b.wait_before_start(t) for t in (0, 1, 2)] == [0, 0, 0]
    assert b.wait_before_start(3) == 10                 # the fourth start within a minute waits
    assert b.wait_before_start(13) == 20 and b.wait_before_start(33) == 40     # each wait twice the last
    assert b.wait_before_start(150) == 0                # a quiet minute: at once again
    assert guard.Backoff().wait_before_start(500) == 0
    b = guard.Backoff(give_up=3)
    assert b.ended(128 + 15, 0, 1) == "stop" and b.ended(0, 0, 1) == "stop" and b.ended(3, 0, 1) == "stop"
    assert [b.ended(1, 0, 1) for _ in range(3)] == ["again", "again", "give-up"]
    b = guard.Backoff(give_up=3)
    assert b.ended(139, 0, 5) == "again" and b.ended(139, 0, 500) == "again" and b.short == 0
    b = guard.Backoff(give_up=8, crashes_an_hour=4)              # long runs, but a crash every stretch
    assert [b.ended(139, t, t + 300) for t in (0, 600, 1200, 1800)] == ["again", "again", "again", "give-up"]
    b = guard.Backoff(give_up=8, crashes_an_hour=4)
    assert [b.ended(139, t, t + 300) for t in (0, 4000, 8000, 12000)] == ["again"] * 4
    b = guard.Backoff(first_wait=10, give_up=2)                 # a compositor that does not answer
    assert [b.ended(4, 0, 1) for _ in range(6)] == ["wait"] * 6 and b.short == 0
    assert b.not_answering_wait() == 60
    b.waits = 1
    assert b.not_answering_wait() == 10


def test_settings_asks_the_power_daemon_to_reload(tmp_path, monkeypatch):
    """New times from Settings: kite-powerd is asked to read idle.conf again
    (it also watches the file); nothing is started while it answers."""
    from kitesettings import util
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-t")
    asked, spawned = [], []
    monkeypatch.setattr(util, "power_daemon_call", lambda m: asked.append(m) or True)
    monkeypatch.setattr(util.subprocess, "run", lambda argv, **kw: spawned.append(argv))
    assert util.restart_idle() is True
    assert asked == ["Reload"] and spawned == []


def test_settings_starts_the_power_daemon_in_a_session_from_before_it(tmp_path, monkeypatch):
    """A session that began before kite-powerd still runs the old swayidle:
    Settings ends it and starts kite-powerd as a part of the desktop, through
    kite-run-app --desktop, never waiting on its output."""
    from kitesettings import util
    helper = script(tmp_path, "kite-powerd", "exit 0\n")
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-t")
    monkeypatch.setenv("KITE_POWERD", helper)
    monkeypatch.setenv("KITE_RUN_APP", os.path.join(SHELL, "kite-run-app"))
    monkeypatch.setattr(util, "power_daemon_call", lambda m: False)
    ran, spawned = [], []
    monkeypatch.setattr(util, "run", lambda argv, **_k: ran.append(argv) or (0, ""))

    def fake_run(argv, **kw):
        spawned.append((argv, kw))
        return subprocess.CompletedProcess(argv, 0)
    monkeypatch.setattr(util.subprocess, "run", fake_run)
    assert util.restart_idle() is True
    assert ran == [["pkill", "-u", str(os.getuid()), "-x", "swayidle"]]
    argv, kw = spawned[0]
    assert argv == ["setsid", "-f", os.path.join(SHELL, "kite-run-app"), "--desktop", "--id", "kite-powerd",
                    "--", helper]
    assert kw["stdout"] is subprocess.DEVNULL and kw["stderr"] is subprocess.DEVNULL


def test_autostart_starts_the_power_daemon():
    autostart = load_script("kite_autostart_recovery", os.path.join(SHELL, "kite-autostart"))
    powerd = autostart.PARTS[1]
    # on a phone (the file is there with kite-mobile): a unit, else the program
    assert powerd[0] == (autostart.POWERD_UNIT, ["/usr/bin/systemctl", "--user", "restart", "kite-powerd.service"])
    assert powerd[1] == (autostart.POWERD, [autostart.POWERD])
    assert powerd[2][1] == ["/usr/bin/python3", autostart.POWERD]
    assert os.access(POWERD, os.X_OK)
    assert not os.path.exists(os.path.join(SHELL, "kite-idle")) and not os.path.exists(os.path.join(SHELL,
                                                                                                    "kite-idle-guard"))


# ---------------------------------------------------- kite-desktop-restart --
# SigCgt of the guard as it is now (traps TERM, INT, HUP and USR1) and of one
# from before the update (no USR1 trap): bits 1, 2, 15 (+ 10), counted from 1.
NEW_GUARD_SIGS = "%016x" % sum(1 << (n - 1) for n in (1, 2, 10, 15))
OLD_GUARD_SIGS = "%016x" % sum(1 << (n - 1) for n in (1, 2, 15))


def mkproc(proc, pid, comm, ppid, uid, argv, session="3", wayland="wayland-1", start=None, sigcgt=None):
    d = os.path.join(proc, str(pid))
    os.makedirs(d)
    with open(d + "/stat", "w") as f:
        f.write("%d (%s) S %d 0 0 0 0 0 0 0 0 0 0 0 0 0 20 0 1 0 %d 0 0" % (pid, comm, ppid, start or 1000 + pid))
    with open(d + "/status", "w") as f:
        f.write("Name:\t%s\nUid:\t%d\t%d\t%d\t%d\n" % (comm, uid, uid, uid, uid))
        if sigcgt:
            f.write("SigCgt:\t%s\n" % sigcgt)
    with open(d + "/cmdline", "w") as f:
        f.write("\0".join(argv) + "\0")
    with open(d + "/sessionid", "w") as f:
        f.write(session)
    with open(d + "/environ", "w") as f:
        f.write("HOME=/home/k\0WAYLAND_DISPLAY=%s\0" % wayland)


GUARD_ARGV = ["/bin/sh", "/usr/lib/kite/shell/kite-shell-guard"]
SHELL_ARGV = ["/usr/bin/python3", "/usr/lib/kite/shell/kite-shell"]
ME = {"uid": 1000, "session": "3", "wayland": "wayland-1"}


@pytest.fixture
def kdr(tmp_path, monkeypatch):
    proc = str(tmp_path / "proc")
    os.makedirs(proc)
    monkeypatch.setenv("KITE_PROC", proc)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "run"))
    module = load_script("kite_desktop_restart_test", os.path.join(BIN, "kite-desktop-restart"))
    module.proc_dir = proc
    return module


class FakeBus:
    def __init__(self, owner=(None, None), answers=False, goes=False):
        self.own, self.answers, self.goes = owner, answers, goes
        self.asked = 0

    def owner(self):
        return self.own

    def ask_restart(self):
        self.asked += 1
        return self.answers

    def wait_gone(self, unique, seconds=5.0):
        return self.goes


def test_restart_finds_only_this_sessions_shell(kdr):
    p = kdr.proc_dir
    mkproc(p, 10, "sh", 1, 1000, GUARD_ARGV, session="2")                  # another session of mine
    mkproc(p, 11, "kite-shell", 10, 1000, SHELL_ARGV, session="2")
    mkproc(p, 20, "sh", 1, 1001, GUARD_ARGV)                               # someone else's
    mkproc(p, 21, "kite-shell", 20, 1001, SHELL_ARGV)
    mkproc(p, 30, "sh", 1, 1000, GUARD_ARGV, wayland="wayland-9")          # another display
    mkproc(p, 31, "kite-shell", 30, 1000, SHELL_ARGV, wayland="wayland-9")
    assert kdr.find(mine=ME) == (None, None)
    mkproc(p, 40, "sh", 1, 1000, GUARD_ARGV)
    mkproc(p, 41, "kite-shell", 40, 1000, SHELL_ARGV)
    mkproc(p, 42, "kite-tasks", 41, 1000, ["/usr/bin/python3", "/usr/bin/kite-tasks"])
    guard, shell = kdr.find(mine=ME)
    assert guard["pid"] == 40 and shell["pid"] == 41


def test_restart_asks_first_and_kills_only_a_stuck_shell(kdr, monkeypatch, tmp_path):
    p = kdr.proc_dir
    mkproc(p, 40, "sh", 1, 1000, GUARD_ARGV)
    mkproc(p, 41, "kite-shell", 40, 1000, SHELL_ARGV)
    killed = []
    monkeypatch.setattr(os, "kill", lambda pid, sig: killed.append((pid, sig)))
    # it answers and lets go of its name: a clean restart, nothing killed
    bus = FakeBus(owner=(":1.5", 41), answers=True, goes=True)
    assert kdr.restart(bus=bus, mine=ME) == 0 and bus.asked == 1 and killed == []
    # it answers but never quits, or does not answer at all: SIGKILL, marked as asked for
    for bus in (FakeBus(owner=(":1.5", 41), answers=True, goes=False), FakeBus(owner=(":1.5", 41))):
        killed.clear()
        assert kdr.restart(bus=bus, mine=ME) == 0
        assert killed == [(41, signal.SIGKILL)]
        assert (tmp_path / "run" / "kite" / "shell-restart").exists()
    # the number now belongs to another process (a different start time): never hit
    killed.clear()
    procs = kdr.processes()
    os.unlink(os.path.join(p, "41", "stat"))
    with open(os.path.join(p, "41", "stat"), "w") as f:
        f.write("41 (kite-shell) S 40 0 0 0 0 0 0 0 0 0 0 0 0 0 20 0 1 0 99999 0 0")
    assert kdr.restart(bus=FakeBus(owner=(":1.5", 41)), procs=procs, mine=ME) == 1
    assert killed == []


def test_restart_without_a_shell_wakes_or_starts_the_guard(kdr, monkeypatch):
    p = kdr.proc_dir
    mkproc(p, 40, "sh", 1, 1000, GUARD_ARGV, sigcgt=NEW_GUARD_SIGS)       # waiting out its back-off
    mkproc(p, 39, "sh", 40, 1000, GUARD_ARGV, start=1)                    # its notice subshell (looks alike)
    sent = []
    monkeypatch.setattr(os, "kill", lambda pid, sig: sent.append((pid, sig)))
    started = []
    monkeypatch.setattr(kdr, "start_guard", lambda: started.append(1) or True)
    assert kdr.restart(bus=FakeBus(), mine=ME) == 0
    assert sent == [(40, signal.SIGUSR1)] and started == []
    # no guard either (an older session lost it): a new one is started
    os.system("rm -rf '%s'/40 '%s'/39" % (p, p))
    assert kdr.restart(bus=FakeBus(), mine=ME) == 0 and started == [1]


def test_restart_never_sends_sigusr1_to_an_older_guard(kdr, monkeypatch):
    """A guard from before the update (files installed without signing out)
    has no USR1 trap: SIGUSR1 would end it and leave no shell, no guard. It
    is ended with SIGTERM, which it catches, and a new guard starts."""
    p = kdr.proc_dir
    mkproc(p, 40, "sh", 1, 1000, GUARD_ARGV, sigcgt=OLD_GUARD_SIGS)
    sent, started = [], []
    monkeypatch.setattr(os, "kill", lambda pid, sig: sent.append((pid, sig)))
    monkeypatch.setattr(kdr, "start_guard", lambda: started.append(1) or True)
    assert kdr.catches(kdr.read_proc(40), signal.SIGTERM) and not kdr.catches(kdr.read_proc(40), signal.SIGUSR1)
    assert kdr.restart(bus=FakeBus(), mine=ME) == 0
    assert sent == [(40, signal.SIGTERM)] and started == [1]
    # nothing known about its signals (no SigCgt line): nothing sent at all
    os.system("rm -rf '%s'/40" % p)
    mkproc(p, 40, "sh", 1, 1000, GUARD_ARGV)
    sent[:] = []
    assert kdr.restart(bus=FakeBus(), mine=ME) == 0 and sent == [] and started == [1, 1]


def test_restart_reads_the_real_signal_masks():
    """SigCgt as the kernel writes it: a sh with a USR1 trap has bit 10."""
    module = load_script("kite_desktop_restart_live", os.path.join(BIN, "kite-desktop-restart"))
    module.PROC = "/proc"
    trapping = subprocess.Popen(["sh", "-c", "trap : USR1 TERM; while :; do sleep 0.1; done"])
    plain = subprocess.Popen(["sh", "-c", "trap : TERM; while :; do sleep 0.1; done"])
    try:
        time.sleep(0.3)
        assert module.catches({"pid": trapping.pid}, signal.SIGUSR1)
        assert not module.catches({"pid": plain.pid}, signal.SIGUSR1)
        assert module.catches({"pid": plain.pid}, signal.SIGTERM)
    finally:
        for child in (trapping, plain):
            child.kill()
            child.wait(timeout=5)


def test_a_guard_started_from_an_app_becomes_part_of_the_desktop(kdr, tmp_path):
    """From Settings or Task Manager (score 200, their app scope) the guard
    goes back to the desktop's score and out of the app's scope."""
    kdr.RUN_APP = os.path.join(SHELL, "kite-run-app")
    cmd = kdr.guard_command()
    assert cmd == [kdr.RUN_APP, "--desktop", "--id", "kite-shell-guard", "--", "/bin/sh", kdr.GUARD]
    # without kite-run-app: the score at least, in the guard's own process
    kdr.RUN_APP = str(tmp_path / "missing")
    cmd = kdr.guard_command()
    assert cmd[-1] == kdr.GUARD and "oom_score_adj" in cmd[2]
    if subprocess.run(["sh", "-c", "echo 200 > /proc/self/oom_score_adj; echo 0 > /proc/self/oom_score_adj"], stderr=subprocess.DEVNULL).returncode:
        pytest.skip("nobody may lower the out-of-memory killer's score here (a container without real root)")
    probe = script(tmp_path, "probe", 'cat /proc/self/oom_score_adj > "%s"\n' % (tmp_path / "score"))
    subprocess.run(["sh", "-c", 'echo 200 > /proc/self/oom_score_adj; exec "$@"', "sh"] + cmd[:-1] + [probe],
                   timeout=10, check=True)
    assert (tmp_path / "score").read_text().strip() == "0"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell")
def test_restart_ends_a_stuck_shell_and_the_guard_brings_it_back(tmp_path):
    """The real guard and kite-desktop-restart, a fake shell that ignores
    SIGTERM, no session bus: only the two test processes are visible (a
    /proc of links to them), so nothing else can be hit."""
    if os.getuid() == 0:
        pytest.skip("run as root: kite-desktop-restart is the signed-in person's, never root's")
    runs = tmp_path / "runs"
    shell = script(tmp_path, "kite-shell", 'trap "" TERM\necho $$ >> "%s"\nwhile :; do sleep 0.1; done\n' % runs)
    env = guard_env(tmp_path, shell)
    guard = subprocess.Popen(["sh", GUARD], env=env)
    try:
        for _ in range(50):
            if lines(runs):
                break
            time.sleep(0.1)
        first = int(lines(runs)[0])
        proc = tmp_path / "proc"
        proc.mkdir()
        for pid in (guard.pid, first):
            os.symlink("/proc/%d" % pid, str(proc / str(pid)))
        r = subprocess.run([sys.executable, os.path.join(BIN, "kite-desktop-restart")], timeout=30,
                           env=dict(env, KITE_PROC=str(proc), DBUS_SESSION_BUS_ADDRESS="unix:path=/nonexistent"),
                           capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        for _ in range(50):
            if len(lines(runs)) >= 2:
                break
            time.sleep(0.1)
        assert len(lines(runs)) == 2                              # started again
        with pytest.raises(OSError):
            os.kill(first, 0)                                     # the stuck one is gone
        assert lines(tmp_path / "cache" / "kite" / "shell-crash.log") == []   # asked for, not a crash
        assert lines(tmp_path / "notices") == []
    finally:
        guard.send_signal(signal.SIGTERM)
        for pid in lines(runs):                  # the fake shells ignore SIGTERM: end them for good
            try:
                os.kill(int(pid), signal.SIGKILL)
            except OSError:
                pass
        guard.wait(timeout=10)


def test_restart_is_never_run_as_root(kdr, monkeypatch):
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    assert kdr.main([]) == 1
    assert kdr.main(["--nonsense"]) == 2


# ------------------------------------------------- the shell's own marks --
def test_shell_marks_its_end_and_reports_signals(tmp_path, monkeypatch):
    pytest.importorskip("gi")
    from kiteshell import app
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    assert app.mark_ending()
    assert (tmp_path / "kite" / "shell-ending").exists()

    class Fake:
        exit_status = 0
        quitted = False

        def quit(self):
            self.quitted = True
    fake = Fake()
    app.Shell.on_signal(fake, signal.SIGTERM)
    assert fake.quitted and fake.exit_status == 128 + 15          # the guard starts it again
    assert app.ALREADY == 3


def test_power_menu_sign_out_marks_the_end_first():
    with open(os.path.join(SHELL, "kiteshell", "power.py"), encoding="utf-8") as f:
        text = f.read()
    body = text[text.index("    def sign_out(self):"):text.index("    # ---- the card ----")]
    assert body.index("mark_ending()") < body.index("quick.sign_out()")


# ------------------------------------------------------------ kite-safety --
@pytest.fixture
def safety(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    return load_script("kite_safety_test", os.path.join(SHELL, "kite-safety"))


def test_safety_choices(safety):
    assert [r[2] for r in safety.rows()] == ["Task Manager", "Restart the desktop", "Lock", "Sign out"]
    assert [r[2] for r in safety.rows(stopped=True)][0] == "Try again now"
    assert safety.command_for("tasks") == ["kite-tasks"]
    assert safety.command_for("desktop") == safety.command_for("retry") == ["kite-desktop-restart"]
    assert safety.command_for("lock") == ["kite-lock"]                      # as Super+L
    for choice in ("reboot", "poweroff"):       # as the power menu: kiteshell/sessionend.py asks systemctl, and says why not
        program, script, action = safety.command_for(choice)
        assert (program, action) == ("python3", choice) and os.path.isfile(script)
    assert safety.command_for("signout") is None and safety.command_for("cancel") is None
    assert "20 seconds" in safety.heading(True, 20)[1]


def test_safety_on_a_phone(safety, monkeypatch):
    titles = [r[2] for r in safety.rows(phone=True)]
    assert titles == ["Task Manager", "Restart Home", "Lock"]                # nobody signs out there
    assert [r[2] for r in safety.rows(stopped=True, phone=True)] == ["Try again now", "Task Manager"]
    said = " ".join(" ".join(r[2:]) for s in (True, False) for r in safety.rows(s, True)) + " ".join(safety.heading(True, 5, True) + safety.heading(phone=True))
    assert not [w for w in ("taskbar", "desktop", "Ctrl", "Start start") if w in said]
    assert all(safety.command_for(r[0]) for s in (True, False) for r in safety.rows(s, True))
    monkeypatch.setenv("KITE_MOBILE_DIR", "/nonexistent")
    assert safety.on_phone() is False


def test_safety_power_row_follows_logind(safety):
    pytest.importorskip("gi")
    assert [c[2] for c in safety.power_choices({"CanReboot": "yes", "CanPowerOff": "yes"})] == ["Restart", "Shut down"]
    assert [c[2] for c in safety.power_choices({"CanReboot": "no", "CanPowerOff": "no"})] == ["Shut down"]


def test_safety_sign_out_marks_the_end_then_asks_logind(safety, monkeypatch, tmp_path):
    pytest.importorskip("gi")
    monkeypatch.setenv("XDG_SESSION_ID", "7")
    ran = []

    class Done:
        returncode = 0
    assert safety.sign_out(run=lambda cmd, **_k: ran.append(cmd) or Done())
    assert ran == [["loginctl", "terminate-session", "7"]]
    assert (tmp_path / "kite" / "shell-ending").exists()
    # nothing worked: the mark goes again, so a crash is still followed by a restart
    (tmp_path / "kite" / "shell-ending").unlink()
    monkeypatch.delenv("XDG_SESSION_ID")
    monkeypatch.setattr(safety, "compositor_pid", lambda: None)
    assert not safety.sign_out(run=lambda cmd, **_k: Done())
    assert not (tmp_path / "kite" / "shell-ending").exists()


def test_safety_is_one_copy_at_a_time(safety):
    first = safety.only_copy()
    assert first is not None and first >= 0
    assert safety.only_copy() is None                     # a second Ctrl+Alt+Delete does nothing
    os.close(first)
    again = safety.only_copy()
    assert again is not None
    os.close(again)


def test_safety_knows_the_screen_is_locked_without_the_bus(safety, tmp_path):
    lock = load_script("kite_lock_watch_lock", os.path.join(SHELL, "kite-lock"))
    assert lock.watch_lock_path() == safety.watch_lock_path() == str(tmp_path / "kite" / "lock-watch.lock")
    assert not safety.watcher_holds()                             # no watcher ever ran
    fd = lock.hold_watch_lock()
    try:
        assert fd is not None and lock.hold_watch_lock() is None  # one watcher at a time
        assert safety.watcher_holds()
        assert safety.screen_locked(running=lambda: False) is True
    finally:
        os.close(fd)                                              # the watcher ends: the lock goes with it
    assert not safety.watcher_holds()
    # the lock screen on the bus (or hung on it) counts; "not known" does not
    assert safety.screen_locked(holds=lambda: False, running=lambda: True) is True
    assert safety.screen_locked(holds=lambda: False, running=lambda: False) is False
    assert safety.screen_locked(holds=lambda: False, running=lambda: None) is False


def run_safety(tmp_path, *args, bus="unix:path=/nonexistent"):
    env = dict(os.environ, XDG_RUNTIME_DIR=str(tmp_path), DBUS_SESSION_BUS_ADDRESS=bus)
    env.pop("WAYLAND_DISPLAY", None)
    env.pop("DISPLAY", None)
    start = time.monotonic()
    r = subprocess.run([sys.executable, os.path.join(SHELL, "kite-safety")] + list(args), env=env,
                       capture_output=True, text=True, timeout=30)
    return r, time.monotonic() - start


def test_safety_never_comes_up_over_the_lock_screen(tmp_path):
    pytest.importorskip("gi")
    lock = load_script("kite_lock_watch_lock2", os.path.join(SHELL, "kite-lock"))
    r, _t = run_safety(tmp_path, "--locked")
    assert r.returncode == 1                                      # no watcher, no bus: not locked
    os.environ["XDG_RUNTIME_DIR"], saved = str(tmp_path), os.environ.get("XDG_RUNTIME_DIR")
    try:
        fd = lock.hold_watch_lock()
    finally:
        if saved is None:
            os.environ.pop("XDG_RUNTIME_DIR")
        else:
            os.environ["XDG_RUNTIME_DIR"] = saved
    try:
        assert run_safety(tmp_path, "--locked")[0].returncode == 0
        for args in ((), ("--stopped", "10")):                    # both ways: out at once, before any window
            r, took = run_safety(tmp_path, *args)
            assert r.returncode == 0 and "locked" in r.stderr and "no display" not in r.stderr, r.stderr
            assert took < 10
    finally:
        os.close(fd)


def test_safety_lock_question_has_a_time_limit(tmp_path):
    """A session bus that takes connections but never answers (stuck) makes
    the answer "not known" within the limit, so the card still opens."""
    pytest.importorskip("gi")
    path = str(tmp_path / "bus")
    stuck = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    stuck.bind(path)
    stuck.listen(4)                                               # never accepts, never answers
    try:
        r, took = run_safety(tmp_path, "--locked", bus="unix:path=" + path)
        assert r.returncode == 1 and took < 8, (r.returncode, took)
    finally:
        stuck.close()


def test_safety_closes_when_the_screen_gets_locked():
    with open(os.path.join(SHELL, "kite-safety"), encoding="utf-8") as f:
        text = f.read()
    assert 'LOCK_NAME = "org.kiteos.Lock"' in text
    assert "self.follow_lock()" in text and "Gio.bus_unwatch_name(self.lock_watch)" in text
    main = text[text.index("def main(args):"):]
    assert main.index("screen_locked()") < main.index("only_copy()") < main.index("Gtk.init_check")


def test_lock_watcher_holds_its_lock_for_its_life():
    with open(os.path.join(SHELL, "kite-lock"), encoding="utf-8") as f:
        text = f.read()
    main = text[text.index("def main(args):"):]
    assert main.index("hold_watch_lock()") < main.index("return watch(fd)")


def parse(path):
    """A Wayfire ini file as {section: {key: value}}."""
    out, section = {}, None
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("[") and line.endswith("]"):
                section = out.setdefault(line[1:-1], {})
            elif "=" in line and section is not None:
                k, v = line.split("=", 1)
                section[k.strip()] = v.strip()
    return out


def test_safety_key_and_files():
    data = os.path.join(PKG, "usr", "share", "kite", "shell")
    command = parse(os.path.join(data, "wayfire.ini"))["command"]
    assert command["binding_safety"] == "<ctrl> <alt> KEY_DELETE"
    assert command["command_safety"] == "/usr/lib/kite/shell/kite-safety"
    assert os.access(os.path.join(SHELL, "kite-safety"), os.X_OK)
    assert os.access(os.path.join(BIN, "kite-desktop-restart"), os.X_OK)
    assert os.path.isfile(os.path.join(data, "safety.css"))
    # no other built-in key takes Ctrl+Alt+Delete
    for name in os.listdir(data):
        if name.startswith("wayfire") and name.endswith(".ini"):
            for section in parse(os.path.join(data, name)).values():
                hits = [k for k, v in section.items() if v == "<ctrl> <alt> KEY_DELETE"]
                assert hits in ([], ["binding_safety"])


# ------------------------------------------------------------ the lock screen --
@pytest.fixture
def lock():
    return load_script("kite_lock_recovery", os.path.join(SHELL, "kite-lock"))


def test_lock_watcher_never_gives_up_and_counts_afresh(lock):
    restarts = 0
    waits = []
    for _ in range(12):                       # twelve quick deaths in a row: always started again
        step = lock.next_step(1, True, True, 2.0, restarts)
        assert step[0] == "again"
        _, wait, restarts = step
        waits.append(wait)
    assert waits[0] == 0.5 and max(waits) == 10.0 and waits == sorted(waits)
    # a minute of steady running: the count starts again (the old lifetime cap of 5 is gone)
    assert lock.next_step(1, True, True, 61.0, restarts) == ("again", 0.5, 1)
    assert lock.next_step(lock.TERMINATED, False, True, 0.1, 0)[0] == "again"
    # refused by the compositor (another lock holds the screen): slower, never unlocked
    step = lock.next_step(lock.REFUSED, False, True, 0.1, 20)
    assert step[0] == "again" and step[1] == lock.REFUSED_MAX
    assert lock.next_step(lock.UNLOCKED, True, True, 5, 3) == ("done", lock.UNLOCKED)
    assert lock.next_step(lock.CANNOT, False, False, 0.2, 0) == ("done", lock.CANNOT)       # no lock to be had here
    assert lock.next_step(lock.REFUSED, False, False, 0.2, 0) == ("done", lock.CANNOT)
    # a fault before it had locked: the screen is open, so it is tried again, soon and not for ever
    restarts, waited = 0, 0
    for code in (1, -9, -11, 1):
        step = lock.next_step(code, False, False, 0.2, restarts)
        assert step[0] == "again"
        waited, restarts = waited + step[1], step[2]
    assert waited < 10 and lock.next_step(1, False, False, 0.2, 0)[1] <= 0.2
    assert lock.next_step(1, False, False, 0.2, restarts) == ("done", lock.CANNOT)
    assert not hasattr(lock, "RESTARTS")


FAKE_SCREEN = r'''
import os, sys, time
notify, ping = int(sys.argv[1]), int(sys.argv[2])
state = os.environ["FAKE_DIR"]
runs = os.path.join(state, "runs")
n = int(open(runs).read()) + 1 if os.path.exists(runs) else 1
open(runs, "w").write(str(n))
os.write(notify, b"locked\n")
open(os.path.join(state, "ready-%d" % n), "w").close()
if n == 1:
    sys.exit(1)                     # a crash while locked
asked = os.read(ping, 1)            # wait for the hang check
if n == 2:
    time.sleep(60)                  # hung: never answers
os.write(notify, b"pong\n")
time.sleep(0.2)
sys.exit(0)                         # unlocked
'''


class FakeKeys:
    """The compositor's Ctrl+Alt+Delete, from a socket pair."""

    def __init__(self):
        self.ours, self.theirs = socket.socketpair()

    def fileno(self):
        return self.ours.fileno()

    def pressed(self):
        return bool(self.ours.recv(1))

    def press(self):
        self.theirs.send(b"k")


def test_lock_watcher_restarts_a_dead_and_a_hung_lock_screen(lock, tmp_path, monkeypatch):
    fake = tmp_path / "screen.py"
    fake.write_text(FAKE_SCREEN)
    monkeypatch.setenv("FAKE_DIR", str(tmp_path))
    monkeypatch.setattr(lock, "BACKOFF", (0.05, 0.05, 0.05))
    monkeypatch.setattr(lock, "PONG_WAIT", 0.5)
    keys = FakeKeys()

    done = threading.Event()

    def presser():
        # Ctrl+Alt+Delete again and again while the second and third lock
        # screens are up (a press before the watcher saw "locked" is ignored).
        for _ in range(400):
            if done.is_set():
                return
            if (tmp_path / "ready-2").exists():
                keys.press()
            time.sleep(0.2)
    threading.Thread(target=presser, daemon=True).start()
    caller_read, caller_write = os.pipe()
    saved = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)}
    try:
        status = lock.watch(caller_write, screen_cmd=[sys.executable, str(fake)], hang_check=keys)
    finally:
        done.set()
        for s, handler in saved.items():
            signal.signal(s, handler)
    assert status == lock.UNLOCKED
    assert (tmp_path / "runs").read_text() == "3"           # dead, hung (ended), then answered and unlocked
    assert os.read(caller_read, 64).startswith(b"locked")


STUMBLES = r"""
import os, sys, time
runs = os.path.join(os.environ["FAKE_DIR"], "stumbles")
n = 1 + (int(open(runs).read()) if os.path.exists(runs) else 0)
open(runs, "w").write(str(n))
if n == 1:
    os.kill(os.getpid(), 11)                    # as a fault in a library would
if n == 2:
    time.sleep(60)                              # stands still before it has locked
os.write(int(sys.argv[1]), b"locked\n")
time.sleep(.3)
"""


def test_a_lock_screen_that_ends_before_it_locked_is_tried_again(lock, tmp_path, monkeypatch):
    """The phone was asked to lock and stayed open, with a line in a log (27 December 2026)."""
    fake = tmp_path / "screen.py"
    fake.write_text(STUMBLES)
    monkeypatch.setenv("FAKE_DIR", str(tmp_path))
    monkeypatch.setattr(lock, "FIRST_WAIT", 1.5)
    caller_read, caller_write = os.pipe()
    saved = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)}
    try:
        status = lock.watch(caller_write, screen_cmd=[sys.executable, str(fake)], hang_check=FakeKeys())
    finally:
        for s, handler in saved.items():
            signal.signal(s, handler)
    assert status == lock.UNLOCKED and (tmp_path / "stumbles").read_text() == "3"
    assert os.read(caller_read, 64) == b"locked\n"


FAULTS = r"""
import os, sys
if not os.environ.get("KITE_LOCK_PLAIN"):
    raise ValueError("the phone's own page")
os.write(int(sys.argv[1]), b"locked\n")
"""


def test_a_lock_screen_that_always_fails_gives_way_to_the_plain_one(lock, tmp_path, monkeypatch):
    """A fault in the phone's page left the phone open, or shut with nothing to open it."""
    fake = tmp_path / "screen.py"
    fake.write_text(FAULTS)
    monkeypatch.delenv("KITE_LOCK_PLAIN", raising=False)
    caller_read, caller_write = os.pipe()
    saved = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)}
    try:
        status = lock.watch(caller_write, screen_cmd=[sys.executable, str(fake)], hang_check=FakeKeys())
    finally:
        for s, handler in saved.items():
            signal.signal(s, handler)
    assert status == lock.UNLOCKED and os.read(caller_read, 64) == b"locked\n"
    monkeypatch.setenv("KITE_LOCK_PLAIN", "1")
    assert lock.phone_ui() is None


# ------------------------------------------------------------- Task Manager --
def test_task_manager_offers_restart_on_the_shell_row(world):
    kt = load_tasks()
    g = groups(kt)
    shell = next(v for v in g.values() if 100 in v["pids"] and v["pids"][0] == 100)
    assert shell["endable"] is False                                # still protected
    assert shell["restart"] == ["kite-desktop-restart"]
    assert all(v["restart"] is None for v in g.values() if v is not shell)
    # not from the administrator's window (root would restart nobody's shell)
    admin = {n: v for n, v in groups(kt, admin=True).items()}
    assert all(v["restart"] is None for v in admin.values())
    assert "kite-powerd" in kt.DESKTOP_SHELL and "kite-idle-guard" in kt.DESKTOP_SHELL


def test_task_manager_knows_scripts_by_their_name(tmp_path, monkeypatch):
    """Current kernels name a script's process after its interpreter
    ("python3", "sh"): the shell and its guard are still the desktop's."""
    proc = str(tmp_path / "proc")
    mk(proc, 1, "systemd", 0, 0, "/usr/lib/systemd/systemd", ["/sbin/init"])
    mk(proc, 40, "systemd", 1, 1000, "/usr/lib/systemd/systemd", ["/usr/lib/systemd/systemd", "--user"])
    mk(proc, 90, "sh", 40, 1000, "/usr/bin/dash", ["/bin/sh", "/usr/lib/kite/shell/kite-shell-guard"])
    mk(proc, 100, "python3", 90, 1000, "/usr/bin/python3.13", ["/usr/bin/python3", "/usr/lib/kite/shell/kite-shell"])
    mk(proc, 110, "kite-powerd", 40, 1000, "/usr/bin/python3.13", ["/usr/bin/python3",
                                                                   "/usr/lib/kite/shell/kite-powerd"])
    mk(proc, 111, "kite-powerd", 110, 1000, "/usr/bin/python3.13", ["/usr/bin/python3",
                                                                    "/usr/lib/kite/shell/kite-powerd"])
    mk(proc, 200, "mousepad", 100, 1000, "/usr/bin/mousepad", ["mousepad"])
    monkeypatch.setenv("KITE_PROC", proc)
    monkeypatch.setenv("KITE_APP_DIRS", str(tmp_path / "apps"))
    monkeypatch.setenv("WAYFIRE_SOCKET", str(tmp_path / "no-compositor.socket"))
    kt = load_tasks()
    by_root = {g["pids"][0]: g for g in kt.group_processes(kt.list_procs(), 1000, kt.AppIndex(), None)}
    assert by_root[100]["pids"] == [100] and not by_root[100]["endable"]
    assert by_root[100]["restart"] == ["kite-desktop-restart"]
    assert not by_root[90]["endable"] and by_root[90]["restart"] is None      # the guard: protected
    assert not by_root[110]["endable"] and not by_root[111]["endable"]
    assert by_root[200]["endable"]                                            # an app the shell started


def test_guard_restart_notice_call_is_well_formed():
    """gdbus reads a bare -1 (the notice's expiry) as an option and refuses the
    call, so the "started again" notice never showed (found on the Fujitsu,
    2026-12-07): the arguments come after "--", the empty actions and hints
    carry their types."""
    import re
    guard = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "lib",
                         "kite", "shell", "kite-shell-guard")
    with open(guard, encoding="utf-8") as f:
        text = f.read()
    call = text[text.index("Notifications.Notify"):]
    call = call[:call.index("\n", call.index("-1"))]
    assert re.search(r"Notifications\.Notify -- ", call), call
    assert '"@as []"' in call and '"@a{sv} {}"' in call, call
