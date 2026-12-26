"""Fills the stand-ins (python3-dbusmock) for NetworkManager, UPower, BlueZ and
logind: ordinary things and awkward ones (32-character networks, many devices)."""
import time

import dbus

bus = dbus.SystemBus()
MOCK = "org.freedesktop.DBus.Mock"


def mock(name, path, iface=MOCK):
    return dbus.Interface(bus.get_object(name, path), iface)


def put(name, path, iface, props):
    obj = mock(name, path)
    for key, value in props.items():
        try:
            obj.UpdateProperties(iface, {key: value})
        except dbus.exceptions.DBusException:
            obj.AddProperty(iface, key, value)


for name in ("org.freedesktop.NetworkManager", "org.freedesktop.UPower", "org.bluez", "org.freedesktop.login1"):
    end = time.monotonic() + 8
    while not bus.name_has_owner(name) and time.monotonic() < end:
        time.sleep(0.05)

NM = "org.freedesktop.NetworkManager"
WIRELESS = NM + ".Device.Wireless"
PSK = 0x100
nm = mock(NM, "/org/freedesktop")
dev = nm.AddWiFiDevice("wlp1s0", "wlp1s0", 100)
home = nm.AddAccessPoint(dev, "home", "Home", "A4:2B:B0:10:20:30", 2, 5180, 866000, 80, PSK)
others = ["Corner Cafe", "Neighbour-5G", "HUAWEI-B535-F3A1-5GHz-extended-2", "Perpustakaan Nasional RI Lantai 12", "日本語のネットワーク", "x", "FBI van"]
for n, ssid in enumerate(others):
    nm.AddAccessPoint(dev, "ap%d" % n, ssid[:32], "A4:2B:B0:10:20:%02X" % (0x31 + n), 2, 2437 if n % 2 else 5500, 144000, 70 - 8 * n, 0 if n == 0 else PSK)
conn = nm.AddWiFiConnection(dev, "home", "Home", "wpa-psk")
active = nm.AddActiveConnection([dev], conn, home, "home", 2)
put(NM, dev, WIRELESS, {"ActiveAccessPoint": dbus.ObjectPath(home)})
ip4 = "/org/freedesktop/NetworkManager/IP4Config/1"
nm.AddObject(ip4, NM + ".IP4Config", {
    "AddressData": dbus.Array([{"address": "192.168.1.42", "prefix": dbus.UInt32(24)}], signature="a{sv}"),
    "Addresses": dbus.Array([dbus.Array([dbus.UInt32(0x2a01a8c0), dbus.UInt32(24), dbus.UInt32(0x0101a8c0)], signature="u")], signature="au"),
    "Gateway": "192.168.1.1", "NameserverData": dbus.Array([{"address": "192.168.1.1"}], signature="a{sv}"),
    "Nameservers": dbus.Array([dbus.UInt32(0x0101a8c0)], signature="u"), "Domains": dbus.Array([], signature="s"),
    "Searches": dbus.Array([], signature="s"), "RouteData": dbus.Array([], signature="a{sv}")}, dbus.Array([], signature="(ssss)"))
put(NM, dev, NM + ".Device", {"Ip4Config": dbus.ObjectPath(ip4)})
put(NM, active, NM + ".Connection.Active", {"Ip4Config": dbus.ObjectPath(ip4)})
put(NM, "/org/freedesktop/NetworkManager", NM, {
    "PrimaryConnection": dbus.ObjectPath(active), "PrimaryConnectionType": "802-11-wireless", "ActivatingConnection": dbus.ObjectPath("/"),
    "Metered": dbus.UInt32(4), "ConnectivityCheckAvailable": True, "ConnectivityCheckEnabled": True})
nm.SetGlobalConnectionState(70)
nm.SetConnectivity(4)

UP = "org.freedesktop.UPower"
DEVICE = UP + ".Device"
LEFT = 15120
up = mock(UP, "/org/freedesktop/UPower")
ac = up.AddAC("line_power_AC", "Mains")
put(UP, ac, DEVICE, {"Online": False, "Type": dbus.UInt32(1), "NativePath": "AC"})
bat = up.AddDischargingBattery("battery_BAT0", "Laptop battery", 76.0, LEFT)
put(UP, bat, DEVICE, {
    "NativePath": "BAT0", "Vendor": "KiteOS desk", "Energy": 38.0, "EnergyFull": 50.0, "EnergyFullDesign": 56.0, "EnergyRate": 9.0, "Voltage": 11.4,
    "Capacity": 89.3, "Technology": dbus.UInt32(1), "IsRechargeable": True, "IconName": "battery-good-symbolic", "WarningLevel": dbus.UInt32(1), "Online": False})
up.SetupDisplayDevice(2, 2, 76.0, 38.0, 50.0, 9.0, LEFT, 0, True, "battery-good-symbolic", 1)

bz = mock("org.bluez", "/", "org.bluez.Mock")
adapter = bz.AddAdapter("hci0", "kite-desk")
put("org.bluez", adapter, "org.bluez.Adapter1", {"Powered": True})
for n, (words, icon) in enumerate((("Headphones", "audio-headphones"), ("Sony WH-1000XM5 of somebody with a long name", "audio-headphones"), ("Mouse", "input-mouse"))):
    address = "40:ED:98:1A:2B:%02X" % (0x3c + n)
    device = bz.AddDevice("hci0", address, words)
    bz.PairDevice("hci0", address)
    put("org.bluez", device, "org.bluez.Device1", {"Icon": icon, "Trusted": True})
