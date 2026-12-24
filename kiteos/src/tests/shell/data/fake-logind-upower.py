#!/usr/bin/python3
"""A stand-in logind and UPower on a private "system" bus, for
test_powerd_session.py: the calls kite-powerd makes are written to the file
in $FAKE_LOG (one JSON line each), and org.kiteos.Test on /test lets the test
send PrepareForSleep, change OnBattery and see whether an inhibitor's fd is
still held. Nothing here touches the real system."""
import json
import os
import select
import sys

from gi.repository import Gio, GLib

LOG = os.environ["FAKE_LOG"]
XML = """
<node>
  <interface name="org.freedesktop.login1.Manager">
    <method name="Inhibit"><arg type="s" direction="in"/><arg type="s" direction="in"/>
      <arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="h" direction="out"/></method>
    <method name="ListInhibitors"><arg type="a(ssssuu)" direction="out"/></method>
    <method name="GetSession"><arg type="s" direction="in"/><arg type="o" direction="out"/></method>
    <method name="CanHibernate"><arg type="s" direction="out"/></method>
    <method name="CanSuspend"><arg type="s" direction="out"/></method>
    <signal name="PrepareForSleep"><arg type="b"/></signal>
    <property name="InhibitDelayMaxUSec" type="t" access="read"/>
  </interface>
  <interface name="org.freedesktop.login1.Session">
    <signal name="Lock"/>
  </interface>
  <interface name="org.freedesktop.UPower">
    <property name="OnBattery" type="b" access="read"/>
    <property name="LidIsClosed" type="b" access="read"/>
  </interface>
  <interface name="org.kiteos.Test">
    <method name="EmitPrepare"><arg type="b" direction="in"/></method>
    <method name="EmitLock"/>
    <method name="SetBattery"><arg type="b" direction="in"/></method>
    <method name="Held"><arg type="s" direction="in"/><arg type="b" direction="out"/></method>
  </interface>
</node>
"""
NODE = Gio.DBusNodeInfo.new_for_xml(XML)
IFACES = {i.name: i for i in NODE.interfaces}
state = {"battery": True, "inhibitors": []}       # [what, who, why, mode, read end, open]


def note(**what):
    with open(LOG, "a") as f:
        f.write(json.dumps(what) + "\n")


def still_open(entry):
    if not entry[5]:
        return False
    ready, _, _ = select.select([entry[4]], [], [], 0)
    if ready and os.read(entry[4], 1) == b"":
        entry[5] = False
        os.close(entry[4])
        note(call="released", what=entry[0], who=entry[1])
    return entry[5]


def on_call(bus, sender, path, iface, method, params, invocation):
    args = params.unpack()
    if method == "Inhibit":
        r, w = os.pipe()
        state["inhibitors"].append([args[0], args[1], args[2], args[3], r, True])
        note(call="Inhibit", args=list(args))
        fds = Gio.UnixFDList.new()
        index = fds.append(w)
        os.close(w)
        invocation.return_value_with_unix_fd_list(GLib.Variant("(h)", (index,)), fds)
        return
    if method == "ListInhibitors":
        rows = [(e[0], e[1], e[2], e[3], 1000, 1) for e in state["inhibitors"] if still_open(e)]
        invocation.return_value(GLib.Variant("(a(ssssuu))", (rows,)))
        return
    if method == "GetSession":
        invocation.return_value(GLib.Variant("(o)", ("/org/freedesktop/login1/session/_31",)))
        return
    if method in ("CanHibernate", "CanSuspend"):
        invocation.return_value(GLib.Variant("(s)", ("no" if method == "CanHibernate" else "yes",)))
        return
    if method == "EmitPrepare":
        bus.emit_signal(None, "/org/freedesktop/login1", "org.freedesktop.login1.Manager", "PrepareForSleep",
                        GLib.Variant("(b)", (args[0],)))
    elif method == "EmitLock":
        bus.emit_signal(None, "/org/freedesktop/login1/session/_31", "org.freedesktop.login1.Session", "Lock", None)
    elif method == "SetBattery":
        state["battery"] = args[0]
        bus.emit_signal(None, "/org/freedesktop/UPower", "org.freedesktop.DBus.Properties", "PropertiesChanged",
                        GLib.Variant("(sa{sv}as)", ("org.freedesktop.UPower",
                                                    {"OnBattery": GLib.Variant("b", args[0])}, [])))
    elif method == "Held":
        held = any(still_open(e) for e in state["inhibitors"] if e[0] == args[0] or e[1] == args[0])
        invocation.return_value(GLib.Variant("(b)", (held,)))
        return
    invocation.return_value(None)


def on_get(bus, sender, path, iface, prop):
    if prop == "InhibitDelayMaxUSec":
        return GLib.Variant("t", int(os.environ.get("FAKE_DELAY_USEC", "5000000")))
    if prop == "OnBattery":
        return GLib.Variant("b", state["battery"])
    if prop == "LidIsClosed":
        return GLib.Variant("b", False)
    return None


def main():
    bus = Gio.DBusConnection.new_for_address_sync(
        os.environ["FAKE_SYSTEM_BUS"], Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT
        | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)
    for path, name in (("/org/freedesktop/login1", "org.freedesktop.login1.Manager"),
                       ("/org/freedesktop/login1/session/_31", "org.freedesktop.login1.Session"),
                       ("/org/freedesktop/UPower", "org.freedesktop.UPower"),
                       ("/test", "org.kiteos.Test")):
        bus.register_object(path, IFACES[name], on_call, on_get, None)
    for name in ("org.freedesktop.login1", "org.freedesktop.UPower"):
        bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName",
                      GLib.Variant("(su)", (name, 4)), None, Gio.DBusCallFlags.NONE, 5000, None)
    note(call="ready")
    GLib.MainLoop().run()


if __name__ == "__main__":
    sys.exit(main())
