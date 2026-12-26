#!/usr/bin/python3
"""Stands in for the sign-in screen (phonelock/dark.py): SIGUSR1 darkens it, SIGUSR2 lights it. All that others see
of it is the power button, which it takes from logind while it is dark."""
import os
import signal

from gi.repository import Gio, GLib

bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
held = []


def say(what):
    with open("/run/greeter", "w") as f:
        f.write(what)


def dark():
    if not held:
        _a, fds = bus.call_with_unix_fd_list_sync(
            "org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager", "Inhibit", GLib.Variant(
                "(ssss)", ("handle-power-key", "Sign-in", "The button lights the screen", "block")), None, 0, 5000, None, None)
        held.append(fds.get(0))
    say("dark")
    return True


def lit():
    while held:
        os.close(held.pop())
    say("lit")
    return True


GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR1, dark)
GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR2, lit)
lit()
GLib.MainLoop().run()
