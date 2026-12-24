"""The lock screen ends when it is told to (SIGTERM, SIGINT, SIGHUP).

kite-lock's screen used to register its stop handler at GLib.PRIORITY_HIGH,
like kite-greeter did: with PyGObject 3.50's Gtk.main(), a Gtk.main_quit()
from a source of higher than default priority leaves Gtk.main() waiting for
ever, so a lock screen told to stop (a sign-out or shutdown while locked,
the watcher's restart) stayed, frozen. See test_greeter_signals.py for the
mechanism and its end-to-end checks; this one reads the program.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.abspath(os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell"))
LOCK = os.path.join(SHELL, "kite-lock")
sys.path.insert(0, HERE)

from test_greeter_signals import QUIT_SIGNALS, signal_sources  # noqa: E402


def test_lock_screen_quits_from_a_default_priority_signal_source():
    sources = signal_sources(LOCK)
    assert sources, "kite-lock no longer handles any signal"
    covered = set().union(*(signals for _priority, signals in sources))
    assert QUIT_SIGNALS <= covered
    for priority, signals in sources:
        if signals & QUIT_SIGNALS:
            assert priority == "PRIORITY_DEFAULT", \
                "%s at %s: Gtk.main_quit() from there never returns" % (sorted(signals), priority)
