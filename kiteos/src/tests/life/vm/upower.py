#!/usr/bin/python3
"""Stands in for UPower: on battery unless /run/life-plugged exists; SIGHUP: look again."""
import os
import signal

from gi.repository import Gio, GLib

XML = """<node><interface name="org.freedesktop.UPower"><property name="OnBattery" type="b" access="read"/>
<property name="LidIsClosed" type="b" access="read"/></interface></node>"""


def value(*args):
    return GLib.Variant("b", args[-1] == "OnBattery" and not os.path.exists("/run/life-plugged"))


bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
bus.register_object("/org/freedesktop/UPower", Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0], None, value, None)
Gio.bus_own_name_on_connection(bus, "org.freedesktop.UPower", 0, None, None)


def again():
    bus.emit_signal(None, "/org/freedesktop/UPower", "org.freedesktop.DBus.Properties", "PropertiesChanged",
                    GLib.Variant("(sa{sv}as)", ("org.freedesktop.UPower", {"OnBattery": value("OnBattery")}, [])))
    return True


GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGHUP, again)
GLib.MainLoop().run()
