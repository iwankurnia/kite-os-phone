"""The login screen ends when it is told to (SIGTERM, SIGINT, SIGHUP).

At Shut down or Restart systemd sends SIGTERM to the greeter's session scope
and waits up to 90 s (DefaultTimeoutStopSec) before it kills what is left.
kite-greeter used to register its signal handler at GLib.PRIORITY_HIGH: with
PyGObject 3.50's Gtk.main(), a Gtk.main_quit() from a source of higher than
default priority leaves Gtk.main() waiting for ever, so the login screen
stayed and every shutdown from it took 90 s longer (the Fujitsu's journal,
2026-12-12: "session-5.scope: Stopping timed out. Killing ... kite-greeter").

The first test reads the program and needs nothing; the other two need GTK
and a display and skip themselves without them (tests/test-shell.sh runs
with no display).
"""
import ast
import os
import signal
import subprocess
import sys
import textwrap
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.abspath(os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell"))
GREETER = os.path.join(SHELL, "kite-greeter")
sys.path.insert(0, HERE)

from test_greeter_mockgreetd import MockGreetd  # noqa: E402

QUIT_SIGNALS = {"SIGTERM", "SIGINT", "SIGHUP"}


def signal_sources(path):
    """(priority, signals) of every GLib.unix_signal_add in the program at
    PATH: the priority as written (GLib.PRIORITY_x -> "PRIORITY_x") and the
    signals it is called for (a literal signal.SIGx, or each name of the
    tuple a `for` loop around it walks)."""
    tree = ast.parse(open(path, encoding="utf-8").read(), path)
    loops = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.For) and isinstance(node.target, ast.Name) \
                and isinstance(node.iter, (ast.Tuple, ast.List)):
            names = {e.attr for e in node.iter.elts if isinstance(e, ast.Attribute)}
            for inner in ast.walk(node):
                loops[id(inner)] = (node.target.id, names)
    found = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "unix_signal_add"):
            continue
        prio, sig = node.args[0], node.args[1]
        priority = prio.attr if isinstance(prio, ast.Attribute) else ast.dump(prio)
        if isinstance(sig, ast.Attribute):
            signals = {sig.attr}
        elif isinstance(sig, ast.Name) and id(node) in loops and loops[id(node)][0] == sig.id:
            signals = loops[id(node)][1]
        else:
            signals = {ast.dump(sig)}
        found.append((priority, signals))
    return found


def test_greeter_quits_from_a_default_priority_signal_source():
    sources = signal_sources(GREETER)
    assert sources, "kite-greeter no longer handles any signal"
    covered = set().union(*(signals for _priority, signals in sources))
    assert QUIT_SIGNALS <= covered
    for priority, signals in sources:
        if signals & QUIT_SIGNALS:
            assert priority == "PRIORITY_DEFAULT", \
                "%s at %s: Gtk.main_quit() from there never returns" % (sorted(signals), priority)


def test_signal_sources_reads_loops_and_literals(tmp_path):
    program = tmp_path / "prog"
    program.write_text(textwrap.dedent("""
        for signum in (signal.SIGTERM, signal.SIGINT):
            GLib.unix_signal_add(GLib.PRIORITY_HIGH, signum, quit)
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR1, menu)
    """))
    assert sorted(signal_sources(str(program)), key=str) == sorted(
        [("PRIORITY_HIGH", {"SIGTERM", "SIGINT"}), ("PRIORITY_DEFAULT", {"SIGUSR1"})], key=str)


# ------------------------------------------------- with GTK and a display --
_display = []


def need_display():
    """Skip the calling test unless GTK 3 can open a display here."""
    if not _display:
        _display.append(have_display())
    if not _display[0]:
        pytest.skip("needs GTK 3 and a display")


def have_display():
    if not (os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY")):
        return False
    probe = "import gi; gi.require_version('Gtk', '3.0'); from gi.repository import Gtk; " \
            "raise SystemExit(0 if Gtk.init_check()[0] else 1)"
    try:
        return subprocess.run([sys.executable, "-c", probe], timeout=20,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


# Gtk.main() with the greeter's way of quitting; it SIGTERMs itself once
# the loop runs and prints "returned" if Gtk.main() comes back.
PATTERN = """
import os, signal
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk
GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, lambda: Gtk.main_quit() or False)
GLib.timeout_add(300, lambda: os.kill(os.getpid(), signal.SIGTERM) and False)
Gtk.main()
print("returned", flush=True)
"""


def test_gtk_main_returns_after_sigterm_at_default_priority():
    need_display()
    done = subprocess.run([sys.executable, "-c", PATTERN], stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, universal_newlines=True, timeout=15)
    assert "returned" in done.stdout


def test_greeter_ends_on_sigterm_while_asking_for_a_password(tmp_path):
    """The case of the slow shutdown: a person chosen, greetd asking for the
    password, then SIGTERM. The greeter cancels the attempt and exits."""
    need_display()
    mock = MockGreetd(str(tmp_path / "greetd.sock")).start()
    env = dict(os.environ, GREETD_SOCK=mock.path, XDG_CACHE_HOME=str(tmp_path / "cache"),
               PYTHONDONTWRITEBYTECODE="1")
    proc = subprocess.Popen([sys.executable, GREETER, "--window"], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + 20
        while not any(kind == "create_session" for kind, _fields in mock.log):
            assert proc.poll() is None, "kite-greeter ended before asking greetd"
            if time.monotonic() > deadline:
                pytest.skip("kite-greeter chose nobody here (no account to sign in)")
            time.sleep(0.1)
        proc.send_signal(signal.SIGTERM)
        assert proc.wait(timeout=10) == 0
        assert ("cancel_session", {}) in mock.log
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        mock.stop()
