#!/usr/bin/python3
"""As much of logind as NetworkManager asks for: locks against sleep, and the word that the computer sleeps or is
awake again. It says "sleep" and "wake" when a line of that comes on its standard input, and writes down who
has taken a lock."""
import os
import sys

from gi.repository import Gio, GLib

NAME, PATH, KIND = "org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager"
XML = """<node><interface name="%s"><method name="Inhibit"><arg type="s" direction="in"/><arg type="s" direction="in"/>
<arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="h" direction="out"/></method>
<signal name="PrepareForSleep"><arg type="b"/></signal></interface></node>""" % KIND
bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
kept = []


def called(_bus, _sender, _path, _kind, _method, args, call):
    what, who, _why, _mode = args.unpack()
    print("lock: %s %s" % (who, what), flush=True)
    mine, theirs = os.pipe()
    kept.append(mine)
    fds = Gio.UnixFDList.new()
    call.return_value_with_unix_fd_list(GLib.Variant("(h)", (fds.append(theirs),)), fds)
    os.close(theirs)


def said(*_):
    word = sys.stdin.readline().strip()
    if word:
        bus.emit_signal(None, PATH, KIND, "PrepareForSleep", GLib.Variant("(b)", (word == "sleep",)))
        print("said: " + word, flush=True)
    return bool(word)


bus.register_object(PATH, Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0], called, None, None)
got = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName", GLib.Variant("(su)", (NAME, 4)), None, 0, 5000, None)
assert got.unpack() == (1,)
GLib.io_add_watch(0, GLib.PRIORITY_DEFAULT, GLib.IOCondition.IN | GLib.IOCondition.HUP, said)
GLib.MainLoop().run()
