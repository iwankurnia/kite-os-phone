"""The real obexd as KiteOS starts it, with a BlueZ that only writes down what is registered: "send a file to this computer" is there."""
import os
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
CONF = os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "systemd", "user", "obex.service.d", "kite.conf")
OBEXD = "/usr/libexec/bluetooth/obexd"
PUSH = "00001105-0000-1000-8000-00805f9b34fb"
BLUEZ = """
import os, shlex, subprocess, sys
from gi.repository import Gio, GLib
node = Gio.DBusNodeInfo.new_for_xml('<node><interface name="org.bluez.ProfileManager1"><method name="RegisterProfile">'
    '<arg type="o" direction="in"/><arg type="s" direction="in"/><arg type="a{sv}" direction="in"/></method></interface></node>')
bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
def called(_c, _s, _p, _i, _m, args, call):
    print(args.unpack()[1], flush=True)
    call.return_value(None)
bus.register_object("/org/bluez", node.interfaces[0], called, None, None)
loop = GLib.MainLoop()
def start(*_):
    env = dict(os.environ, DBUS_SYSTEM_BUS_ADDRESS=os.environ["DBUS_SESSION_BUS_ADDRESS"])
    child = subprocess.Popen(shlex.split(sys.argv[1]), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    GLib.timeout_add_seconds(4, lambda: child.terminate() or loop.quit())
Gio.bus_own_name_on_connection(bus, "org.bluez", 0, start, None)
loop.run()
"""
needed = pytest.mark.skipif(not os.path.exists(OBEXD) or shutil.which("dbus-run-session") is None, reason="needs bluez-obexd and dbus")


def registered(tmp_path, command):
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "XDG_RUNTIME_DIR": str(tmp_path), "LANG": "C.UTF-8"}
    return set(subprocess.run(["dbus-run-session", "--", sys.executable, "-c", BLUEZ, command], env=env, capture_output=True, text=True,
                              timeout=60).stdout.split())


def started():
    with open(CONF, encoding="utf-8") as f:
        return [line.split("=", 1)[1].strip() for line in f if line.startswith("ExecStart=")][-1]


@needed
def test_a_file_can_be_sent_here(tmp_path):
    found = registered(tmp_path, started())
    assert PUSH in found
    assert not found & {"00001106-0000-1000-8000-00805f9b34fb", "00001132-0000-1000-8000-00805f9b34fb"}     # and nothing else to look through


@needed
def test_debians_own_way_offers_nothing(tmp_path):
    """The day this fails, obexd has been mended and the drop-in can go."""
    assert PUSH not in registered(tmp_path, OBEXD)
