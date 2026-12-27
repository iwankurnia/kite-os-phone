#!/usr/bin/python3
"""A made-up phone for the pictures of the system's apps: networks, a SIM card, headphones, a
battery's day, apps that pause. `setup = python3 /repo/tests/mobile/data/phone.py [WORD ...]`

    no-sim, pin, puk, roaming       the SIM card
    offline                         no Wi-Fi
    data-too                        mobile data is connected beside Wi-Fi
    portal                          the Wi-Fi wants a sign-in on a page of its own
    saver                           Battery saver is on
    card                            a memory card that holds no apps yet
    no-sensors                      the sensor service has none
    new-network, fw-off             the firewall's question about a network; the firewall off

Everything is invented: names, numbers, addresses. The service names are the real ones, on the
session's own bus; inside.py points programs that look for the system bus there too."""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fakebus import Service, V, run  # noqa: E402

WORDS = set(sys.argv[1:])
HOME = os.environ["HOME"]
NOW = int(time.time())
OK = None


def strings(**values):
    return {k.replace("_", "-"): V("s", v) for k, v in values.items()}


# ------------------------------------------------------- NetworkManager --
def network_manager():
    nm = Service("org.freedesktop.NetworkManager")
    root, base = "/org/freedesktop/NetworkManager", "org.freedesktop.NetworkManager"
    nm.manage("/org/freedesktop")
    wifi, on = root + "/Devices/1", "offline" not in WORDS
    points = []
    for i, (name, strength, secure, frequency) in enumerate((
            ("Home Wi-Fi", 84, True, 5180), ("Kopi Corner", 71, False, 2437), ("Lantern", 63, True, 2412),
            ("Upstairs", 55, True, 5240), ("Station Guest", 41, False, 2462), ("Garden", 33, True, 2437),
            ("Printer-direct", 28, True, 2437), ("Studio 4", 21, True, 5745), ("Library", 14, False, 2412))):
        path = "%s/AccessPoint/%d" % (root, i + 1)
        points.append(path)
        nm.object(path, {base + ".AccessPoint": {
            "Flags": V("u", 1 if secure else 0), "WpaFlags": V("u", 0), "RsnFlags": V("u", 0x188 if secure else 0),
            "Ssid": V("ay", name.encode()), "Frequency": V("u", frequency), "HwAddress": V("s", "02:00:00:00:01:%02x" % i),
            "Mode": V("u", 2), "MaxBitrate": V("u", 270000), "Strength": V("y", strength), "LastSeen": V("i", 100)}})
    v4, v6, active = root + "/IP4Config/1", root + "/IP6Config/1", root + "/ActiveConnection/1"
    nm.object(v4, {base + ".IP4Config": {
        "AddressData": V("aa{sv}", [{"address": V("s", "192.0.2.24"), "prefix": V("u", 24)}]), "Gateway": V("s", "192.0.2.1"),
        "NameserverData": V("aa{sv}", [{"address": V("s", "192.0.2.1")}]), "RouteData": V("aa{sv}", []),
        "Domains": V("as", []), "Searches": V("as", []), "DnsOptions": V("as", []), "DnsPriority": V("i", 100),
        "WinsServerData": V("as", [])}})
    nm.object(v6, {base + ".IP6Config": {
        "AddressData": V("aa{sv}", [{"address": V("s", "2001:db8::24"), "prefix": V("u", 64)}]), "Gateway": V("s", ""),
        "Nameservers": V("aay", []), "RouteData": V("aa{sv}", []), "Domains": V("as", []), "Searches": V("as", []),
        "DnsOptions": V("as", []), "DnsPriority": V("i", 100)}})
    settings = {
        "home": {"connection": {"id": V("s", "Home Wi-Fi"), "uuid": V("s", "11111111-1111-4111-8111-111111111111"),
                                "type": V("s", "802-11-wireless"), "timestamp": V("t", NOW - 600)},
                 "802-11-wireless": {"ssid": V("ay", b"Home Wi-Fi"), "mode": V("s", "infrastructure")},
                 "ipv4": {"method": V("s", "auto")}, "ipv6": {"method": V("s", "auto")}},
        "library": {"connection": {"id": V("s", "Library"), "uuid": V("s", "22222222-2222-4222-8222-222222222222"),
                                   "type": V("s", "802-11-wireless"), "timestamp": V("t", NOW - 90000)},
                    "802-11-wireless": {"ssid": V("ay", b"Library"), "mode": V("s", "infrastructure")},
                    "ipv4": {"method": V("s", "auto")}, "ipv6": {"method": V("s", "auto")}},
        "data": {"connection": {"id": V("s", "Mobile data"), "uuid": V("s", "33333333-3333-4333-8333-333333333333"),
                                "type": V("s", "gsm"), "metered": V("i", 1)},
                 "gsm": {"apn": V("s", "internet.example"), "home-only": V("b", True)},
                 "ipv4": {"method": V("s", "auto")}, "ipv6": {"method": V("s", "auto")}},
        "hotspot": {"connection": {"id": V("s", "KiteOS hotspot"), "uuid": V("s", "44444444-4444-4444-8444-444444444444"),
                                   "type": V("s", "802-11-wireless"), "autoconnect": V("b", False)},
                    "802-11-wireless": {"ssid": V("ay", b"Alex's phone"), "mode": V("s", "ap"), "band": V("s", "bg")},
                    "802-11-wireless-security": {"key-mgmt": V("s", "wpa-psk")},
                    "ipv4": {"method": V("s", "shared")}, "ipv6": {"method": V("s", "disabled")}},
        "office": {"connection": {"id": V("s", "Office"), "uuid": V("s", "55555555-5555-4555-8555-555555555555"),
                                  "type": V("s", "wireguard"), "autoconnect": V("b", False)},
                   "wireguard": {}, "ipv4": {"method": V("s", "manual"), "address-data": V("aa{sv}", [
                       {"address": V("s", "198.51.100.7"), "prefix": V("u", 32)}])}, "ipv6": {"method": V("s", "disabled")}}}
    if WORDS & {"no-sim", "pin", "puk"}:
        del settings["data"]
    connections = {}
    full = "a{sa{sv}}"
    for i, (key, what) in enumerate(settings.items()):
        path = connections[key] = "%s/Settings/%d" % (root, i + 1)
        secret = {"802-11-wireless-security": {"psk": V("s", "maple-harbour-42")}} if key == "hotspot" else {}
        nm.object(path, {base + ".Settings.Connection": {"Unsaved": V("b", False), "Flags": V("u", 0),
                                                         "Filename": V("s", "/etc/" + key)}},
                  {base + ".Settings.Connection": {
                      "GetSettings": ("", full, V("(%s)" % full, (what,))),
                      "GetSecrets": ("s", full, V("(%s)" % full, (secret,))),
                      "Update2": (full + "ua{sv}", "a{sv}", V("(a{sv})", ({},))), "Update": (full, "", OK),
                      "Delete": ("", "", OK)}})
    device = base + ".Device"

    def common(name, kind, state, **more):
        return dict({"Udi": V("s", name), "Interface": V("s", name), "IpInterface": V("s", name), "Driver": V("s", "test"),
                     "State": V("u", state), "StateReason": V("(uu)", (state, 0)), "ActiveConnection": V("o", "/"),
                     "Ip4Config": V("o", "/"), "Ip6Config": V("o", "/"), "Managed": V("b", True), "Autoconnect": V("b", True),
                     "DeviceType": V("u", kind), "AvailableConnections": V("ao", []), "Real": V("b", True),
                     "Metered": V("u", 4), "Capabilities": V("u", 3)}, **more)
    nm.object(wifi, {device: common("wlan0", 2, 100 if on else 30, **({
        "ActiveConnection": V("o", active), "Ip4Config": V("o", v4), "Ip6Config": V("o", v6),
        "Ip4Connectivity": V("u", 2 if "portal" in WORDS else 4),
        "AvailableConnections": V("ao", [connections["home"]])} if on else {})),
        device + ".Wireless": {"HwAddress": V("s", "02:00:00:00:00:10"), "PermHwAddress": V("s", "02:00:00:00:00:10"),
                               "Mode": V("u", 2), "Bitrate": V("u", 433000), "AccessPoints": V("ao", points),
                               "ActiveAccessPoint": V("o", points[0] if on else "/"),
                               "WirelessCapabilities": V("u", 0x17ff), "LastScan": V("x", 100)}},
        {device: {"Disconnect": ("", "", OK), "Reapply": (full + "tu", "", OK)},
         device + ".Wireless": {"RequestScan": ("a{sv}", "", OK), "GetAllAccessPoints": ("", "ao", V("(ao)", (points,)))}})
    nm.object(root + "/Devices/2", {device: common("cdc-wdm0", 8, 30), device + ".Modem": {
        "ModemCapabilities": V("u", 12), "CurrentCapabilities": V("u", 12), "DeviceId": V("s", "x"),
        "OperatorCode": V("s", "00101"), "Apn": V("s", "")}})
    actives = []
    if on:
        actives.append(active)
        nm.object(active, {base + ".Connection.Active": {
            "Connection": V("o", connections["home"]), "SpecificObject": V("o", points[0]), "Id": V("s", "Home Wi-Fi"),
            "Uuid": V("s", "11111111-1111-4111-8111-111111111111"), "Type": V("s", "802-11-wireless"),
            "Devices": V("ao", [wifi]), "State": V("u", 2), "StateFlags": V("u", 0), "Default": V("b", True),
            "Ip4Config": V("o", v4), "Default6": V("b", False), "Ip6Config": V("o", v6), "Vpn": V("b", False),
            "Controller": V("o", "/"), "Dhcp4Config": V("o", "/"), "Dhcp6Config": V("o", "/")}})
    if "data-too" in WORDS:
        actives.append(root + "/ActiveConnection/2")
        nm.object(actives[-1], {base + ".Connection.Active": {
            "Connection": V("o", connections["data"]), "SpecificObject": V("o", "/"), "Id": V("s", "Mobile data"),
            "Uuid": V("s", "33333333-3333-4333-8333-333333333333"), "Type": V("s", "gsm"),
            "Devices": V("ao", [root + "/Devices/2"]), "State": V("u", 2), "StateFlags": V("u", 0), "Default": V("b", not on),
            "Ip4Config": V("o", "/"), "Default6": V("b", False), "Ip6Config": V("o", "/"), "Vpn": V("b", False),
            "Controller": V("o", "/"), "Dhcp4Config": V("o", "/"), "Dhcp6Config": V("o", "/")}})
    devices = V("ao", [wifi, root + "/Devices/2"])
    nm.object(root, {base: {
        "Devices": devices, "AllDevices": devices, "Checkpoints": V("ao", []), "NetworkingEnabled": V("b", True),
        "WirelessEnabled": V("b", True), "WirelessHardwareEnabled": V("b", True), "WwanEnabled": V("b", True),
        "WwanHardwareEnabled": V("b", True), "ActiveConnections": V("ao", actives),
        "PrimaryConnection": V("o", active if on else "/"), "PrimaryConnectionType": V("s", "802-11-wireless" if on else ""),
        "Metered": V("u", 4), "ActivatingConnection": V("o", "/"), "Startup": V("b", False), "Version": V("s", "1.52.1"),
        "Capabilities": V("au", []), "State": V("u", 70 if on else 20), "Connectivity": V("u", 2 if "portal" in WORDS and "data-too" not in WORDS else 4 if on else 1),
        "ConnectivityCheckAvailable": V("b", True), "ConnectivityCheckEnabled": V("b", True)}},
        {base: {"GetPermissions": ("", "a{ss}", V("(a{ss})", ({},))),
                "ActivateConnection": ("ooo", "o", V("(o)", (active,))),
                "AddAndActivateConnection": (full + "oo", "oo", V("(oo)", (connections["home"], active))),
                "AddAndActivateConnection2": (full + "ooa{sv}", "ooa{sv}", V("(ooa{sv})", (connections["home"], active, {}))),
                "DeactivateConnection": ("o", "", OK),
                "CheckConnectivity": ("", "u", V("(u)", (4,)))}})
    nm.object(root + "/Settings", {base + ".Settings": {
        "Connections": V("ao", list(connections.values())), "Hostname": V("s", "kite-phone"), "CanModify": V("b", True)}})
    return nm


# --------------------------------------------------------- ModemManager --
def modem_manager():
    mm = Service("org.freedesktop.ModemManager1")
    root = "/org/freedesktop/ModemManager1"
    base = "org.freedesktop.ModemManager1"
    locked = "pin" in WORDS or "puk" in WORDS
    lock = 4 if "puk" in WORDS else 2 if "pin" in WORDS else 1
    state = 2 if locked else -1 if "no-sim" in WORDS else 8
    sim = root + "/SIM/0"
    mm.manage(root)
    mm.object(root + "/Modem/0", {
        base + ".Modem": {
            "Sim": V("o", "/" if "no-sim" in WORDS else sim), "State": V("i", state),
            "StateFailedReason": V("u", 2 if "no-sim" in WORDS else 0), "UnlockRequired": V("u", lock),
            "UnlockRetries": V("a{uu}", {2: 3, 4: 10}), "AccessTechnologies": V("u", 0 if state != 8 else 1 << 14),
            "SignalQuality": V("(ub)", (68, True)), "EquipmentIdentifier": V("s", "001010000000000"),
            "OwnNumbers": V("as", [] if state != 8 else ["+1 555 0100"]),
            "SupportedModes": V("a(uu)", [(2, 0), (4, 0), (8, 0), (6, 4), (14, 8), (12, 8)]),
            "CurrentModes": V("(uu)", (14, 8)), "Manufacturer": V("s", "Example"), "Model": V("s", "Modem")},
        base + ".Modem.Modem3gpp": {
            "OperatorName": V("s", "Example Mobile" if state == 8 else ""), "OperatorCode": V("s", "00101"),
            "RegistrationState": V("u", 0 if state != 8 else 5 if "roaming" in WORDS else 1),
            "EnabledFacilityLocks": V("u", 1)}},
        {base + ".Modem": {"SetCurrentModes": ("(uu)", "", OK)},
         base + ".Modem.Modem3gpp": {
             "Scan": ("", "aa{sv}", V("(aa{sv})", ([
                 {"status": V("u", 2), "operator-long": V("s", "Example Mobile"), "operator-code": V("s", "00101")},
                 {"status": V("u", 1), "operator-long": V("s", "Lantern Telecom"), "operator-code": V("s", "00102")},
                 {"status": V("u", 3), "operator-long": V("s", "Harbour"), "operator-code": V("s", "00103")}],))),
             "Register": ("s", "", OK)}})
    del mm.objects[root + "/Modem/0"][base + ".Modem"]["Manufacturer"]
    mm.object(sim, {base + ".Sim": {"SimIdentifier": V("s", "8900000000000000000"), "Imsi": V("s", "001010000000000"),
                                    "OperatorIdentifier": V("s", "00101"), "OperatorName": V("s", "Example Mobile")}},
              {base + ".Sim": {"SendPin": ("s", "", OK), "SendPuk": ("ss", "", OK), "EnablePin": ("sb", "", OK),
                               "ChangePin": ("ss", "", OK)}})
    return mm


# ---------------------------------------------------------------- BlueZ --
def bluez():
    bz = Service("org.bluez")
    bz.manage("/")
    adapter = "/org/bluez/hci0"
    bz.object(adapter, {"org.bluez.Adapter1": {
        "Address": V("s", "02:00:00:00:00:20"), "Name": V("s", "kite-phone"), "Alias": V("s", "Alex's phone"),
        "Powered": V("b", True), "Discovering": V("b", True), "Discoverable": V("b", False), "Pairable": V("b", True)}},
        {"org.bluez.Adapter1": {"StartDiscovery": ("", "", OK), "StopDiscovery": ("", "", OK), "RemoveDevice": ("o", "", OK)}})
    for i, (name, icon, paired, connected, battery) in enumerate((
            ("Buds Pro", "audio-headphones", True, True, 70), ("Kitchen speaker", "audio-card", True, False, None),
            ("Alex's laptop", "computer", True, False, None), ("Fold-up keyboard", "input-keyboard", False, False, None),
            ("Lamp 12", "", False, False, None))):
        address = "02:00:00:00:02:%02X" % i
        interfaces = {"org.bluez.Device1": {
            "Address": V("s", address), "Name": V("s", name), "Alias": V("s", name), "Paired": V("b", paired),
            "Connected": V("b", connected), "Trusted": V("b", paired), "Adapter": V("o", adapter)}}
        if icon:
            interfaces["org.bluez.Device1"]["Icon"] = V("s", icon)
        if battery:
            interfaces["org.bluez.Battery1"] = {"Percentage": V("y", battery)}
        bz.object("%s/dev_%s" % (adapter, address.replace(":", "_")), interfaces,
                  {"org.bluez.Device1": {"Connect": ("", "", OK), "Disconnect": ("", "", OK), "Pair": ("", "", OK)}})
    bz.object("/org/bluez", {}, {"org.bluez.AgentManager1": {
        "RegisterAgent": ("os", "", OK), "RequestDefaultAgent": ("o", "", OK), "UnregisterAgent": ("o", "", OK)}})
    return bz


# --------------------------------------------- battery, sensors, the clock --
def upower():
    up = Service("org.freedesktop.UPower")
    device = {"IsPresent": V("b", True), "Percentage": V("d", 82.0), "State": V("u", 2), "Type": V("u", 2),
              "TimeToEmpty": V("x", 34800), "TimeToFull": V("x", 0), "PowerSupply": V("b", True),
              "IconName": V("s", "battery-good-symbolic"), "Energy": V("d", 9.4), "EnergyFull": V("d", 10.6),
              "EnergyFullDesign": V("d", 11.55), "Capacity": V("d", 91.0), "ChargeCycles": V("i", 214),
              "Voltage": V("d", 3.85), "Technology": V("u", 2), "Vendor": V("s", ""), "Model": V("s", "battery"),
              "NativePath": V("s", "battery")}
    for path in ("DisplayDevice", "battery_battery"):
        up.object("/org/freedesktop/UPower/devices/" + path, {"org.freedesktop.UPower.Device": dict(device)})
    up.object("/org/freedesktop/UPower", {"org.freedesktop.UPower": {
        "OnBattery": V("b", True), "LidIsPresent": V("b", False)}}, {"org.freedesktop.UPower": {
            "EnumerateDevices": ("", "ao", V("(ao)", (["/org/freedesktop/UPower/devices/battery_battery"],)))}})
    return up


def sensors():
    proxy = Service("net.hadess.SensorProxy")
    here = "no-sensors" not in WORDS
    proxy.object("/net/hadess/SensorProxy", {"net.hadess.SensorProxy": {
        "HasAccelerometer": V("b", here), "AccelerometerOrientation": V("s", "normal"), "HasAmbientLight": V("b", here),
        "LightLevelUnit": V("s", "lux"), "LightLevel": V("d", 180.0), "HasProximity": V("b", here),
        "ProximityNear": V("b", False)}}, {"net.hadess.SensorProxy": {
            verb + what: ("", "", OK) for verb in ("Claim", "Release") for what in ("Accelerometer", "Light", "Proximity")}})
    proxy.object("/net/hadess/SensorProxy/Compass", {"net.hadess.SensorProxy.Compass": {"HasCompass": V("b", False)}})
    return proxy


def timedated():
    clock = Service("org.freedesktop.timedate1")
    clock.object("/org/freedesktop/timedate1", {"org.freedesktop.timedate1": {
        "Timezone": V("s", "Asia/Jakarta"), "CanNTP": V("b", True), "NTP": V("b", True), "NTPSynchronized": V("b", True)}},
        {"org.freedesktop.timedate1": {"SetNTP": ("bb", "", OK), "SetTimezone": ("sb", "", OK), "SetTime": ("xbb", "", OK)}})
    return clock


# ------------------------------------------------------------ KiteOS's own --
APPS = (("brave-browser", "paused", "paused", 412), ("org.example.Chat", "paused", "checkin", 310),
        ("kite-music", "running", "paused", 96), ("kite-files", "paused", "paused", 58), ("kite-clock", "paused", "paused", 41),
        ("org.example.Mail", "paused", "checkin", 120), ("org.example.Drive", "running", "always", 74))


def life():
    service = Service("org.kiteos.Life1")
    name, path = "org.kiteos.Life1", "/org/kiteos/Life1"
    apps = {}
    for app, state, policy, memory in APPS:
        apps[app] = {"id": V("s", app), "state": V("s", state), "policy": V("s", policy), "chosen": V("b", policy != "paused"),
                     "reasons": V("as", ["Playing sound"] if app == "kite-music" else ["Set to always run"]
                                  if policy == "always" else []),
                     "memory": V("t", memory << 20), "since": V("t", NOW - 720), "windows": V("au", [])}
    apps["org.example.Chat"]["shared-with"] = V("s", "brave-browser")

    def usage(_args):
        levels, level = [], 96.0
        for i in range(97):
            when = NOW - 86400 + i * 900
            hour = i / 4.0
            level = min(100.0, level + 9) if 14 <= hour < 16 else level - (0.12 if 4 < hour < 12 else 0.85)
            levels.append({"time": V("t", when), "percent": V("d", max(5.0, level))})
        used = [("system", 21, 0, 0), ("brave-browser", 12, 4200, 720), ("kite-music", 5, 900, 3900),
                ("kite-camera", 3, 720, 0), ("org.example.Chat", 2, 2520, 180), ("org.example.Mail", 1.4, 540, 60),
                ("kite-files", 0.8, 360, 0), ("kite-clock", 0.3, 60, 0), ("kite-calc", 0.2, 45, 0)]
        totals = {"screen": 22800, "dark": 3900, "asleep": 59700, "charging": 7200, "drop": 50}
        return V("(a{sv})", ({
            "totals": V("a{sv}", {k: V("d", v) for k, v in totals.items()}), "saved": V("d", 9.0),
            "levels": V("aa{sv}", levels), "apps": V("aa{sv}", [
                {"app": V("s", a), "percent": V("d", p), "open": V("d", o), "background": V("d", b)} for a, p, o, b in used])},))
    morning = NOW - NOW % 86400
    begin, end = morning - 7 * 3600 - 3000, morning - 600
    parts, at = [], begin
    for i, why in enumerate(["check-in"] * 6 + ["modem"] + ["check-in"] * 5 + ["modem", "alarm"]):
        until = begin + (end - begin) * (i + 1) // 14
        parts.append({"from": V("t", at), "to": V("t", until - 60), "why": V("s", why), "app": V("s", "")})
        at = until
    settings = {"checkins": V("s", "normal"), "charging": V("b", False), "pause": V("b", True)}

    def put(args):
        settings[args[0]] = V("b" if isinstance(args[1], bool) else "s", args[1])
        service.set(path, name, "Settings", V("a{sv}", settings))

    def policy(args):
        apps[args[0]]["policy"] = V("s", args[1])
        service.bus.emit_signal(None, path, name, "AppsChanged", V("(as)", ([args[0]],)))
    awake = [("sound", "kite-music", "Playing sound"), ("always", "org.example.Drive", "Set to always run")]
    service.object(path, {name: {
        "Running": V("a(sss)", [(b, a, c) for a, b, c in awake]), "Awake": V("a(sss)", awake), "SleepState": V("s", "awake"),
        "NextCheckIn": V("t", NOW + 540), "Settings": V("a{sv}", settings), "MemoryFree": V("t", 1300 << 20),
        "MemoryTotal": V("t", 3700 << 20)}}, {name: {
            "ListApps": ("", "aa{sv}", lambda _a: V("(aa{sv})", (list(apps.values()),))),
            "GetApp": ("s", "a{sv}", lambda a: V("(a{sv})", (apps.get(a[0], {"id": V("s", a[0]), "state": V("s", "closed")}),))),
            "SetPolicy": ("ss", "", policy), "SetSetting": ("sv", "", put), "Stop": ("s", "", OK), "Thaw": ("s", "", OK),
            "KeptAwake": ("", "a(sss)", V("(a(sss))", (awake,))), "Usage": ("u", "a{sv}", usage),
            "LastNight": ("", "a{sv}", V("(a{sv})", ({
                "from": V("t", begin), "to": V("t", end), "asleep": V("d", float(end - begin - 840)), "used": V("d", 3.0),
                "parts": V("aa{sv}", parts), "woke": V("a{sv}", {"check-in": V("t", 11), "modem": V("t", 2),
                                                               "alarm": V("t", 1)})},)))}})
    return service


def calls():
    """The calls service, as far as Settings asks it: how the phone rings."""
    service = Service("org.kiteos.Calls1")
    name, path = "org.kiteos.Calls1", "/org/kiteos/Calls1"
    service.object(path, {name: {"Settings": V("a{sv}", {
        "ring_mode": V("s", "ring"), "ringtone": V("s", "breeze"), "ring_volume": V("i", 60), "vibrate": V("b", True),
        "rising": V("b", True), "flip_silences": V("b", True), "text_sound": V("b", True)})}},
                   {name: {"Set": ("sv", "", OK), "Try": ("s", "", OK)}})
    return service


# ------------------------------------------------------------------ files --
def write(path, text):
    path = os.path.join(HOME, path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def files():
    for app, name, icon, more in (
            ("brave-browser", "Browser", "web-browser", "MimeType=x-scheme-handler/http;x-scheme-handler/https;text/html;\n"),
            ("org.example.Chat", "Chat", "internet-chat", ""), ("org.example.Mail", "Mail", "internet-mail",
                                                                "MimeType=x-scheme-handler/mailto;\n"),
            ("org.example.Drive", "Drive", "folder-remote", "X-Flatpak=org.example.Drive\n")):
        write(".local/share/applications/%s.desktop" % app,
              "[Desktop Entry]\nType=Application\nName=%s\nExec=true\nIcon=%s\n%s" % (name, icon, more))
    write(".config/mimeapps.list", "[Default Applications]\nx-scheme-handler/http=brave-browser.desktop\n"
          "x-scheme-handler/mailto=org.example.Mail.desktop\ninode/directory=kite-files.desktop\n")
    write(".config/kite/notifications.conf", "")
    try:
        sys.path.insert(0, "/usr/lib/kite/shell")
        from kiteshell import notifyprefs
        notifyprefs.write([{"name": n, "icon": i, "on": on} for n, i, on in (
            ("Chat", "internet-chat", True), ("Mail", "internet-mail", True), ("Drive", "folder-remote", False),
            ("Clock", "kite-clock", True))])
    except Exception as e:
        print("no notification settings: %s" % e)
    kernel = {"state": "ready", "version": "7.3.11+20261225.0900", "new": "7.3.12+20270103.1130", "former": "",
              "second": "7.3.11-kite20261225.0900"} if "kernel" in WORDS else \
        {"state": "damaged", "version": "7.3.11+20261225.0900", "new": "7.3.12+20270103.1130", "former": "7.3.11+20261225.0900"} \
        if "damaged" in WORDS else \
        {"state": "current", "version": "7.3.12+20270103.1130", "new": "7.3.12+20270103.1130", "former": "7.3.11+20261225.0900"}
    program("kite-kernel", "echo '%s'" % json.dumps(kernel))
    write("fake/updates.json", json.dumps({
        "kiteos": {"state": "updates", "tag": "v2027.1.3", "checked": NOW - 5400, "packages": [["kite-shell", "2.1.85", "2.1.86"]]},
        "checked": NOW - 5400, "count": 4, "security": 1, "packages": [
            {"name": n, "version": "1.2", "security": False} for n in ("Browser", "Text Editor", "libexample", "Maps")],
        "flatpak": {"checked": NOW - 5400, "packages": [{"name": "Drive", "runtime": False}]}}))
    write("fake/run/power", "saving\n" if "saver" in WORDS else "balanced\n")
    write("fake/run/power-balanced", "")
    if "card" in WORDS:
        def disk(name, kind, parent=None, **more):
            return dict({"name": "/dev/" + name, "type": kind, "pkname": parent, "size": "59.5G", "fstype": None, "label": None,
                         "tran": "usb", "rm": True, "hotplug": True}, **more)
        write("fake/lsblk.json", json.dumps({"blockdevices": [disk("sdy", "disk"), disk("sdy1", "part", "/dev/sdy",
                                                                                      fstype="vfat")]}))
        program("lsblk", 'case "$*" in *-J*) cat "$HOME/fake/lsblk.json" ;; esac')
    write("fake/update.conf", "REPO=example/kite-os-phone\n")
    for name, value in (("type", "Battery"), ("capacity", "82"), ("status", "Discharging"), ("present", "1"),
                        ("cycle_count", "214"), ("charge_full", "2730000"), ("charge_full_design", "3000000"),
                        ("charge_now", "2238000"), ("voltage_now", "3850000"), ("technology", "Li-ion")):
        write("fake/sys/class/power_supply/battery/" + name, value + "\n")
    write("fake/sys/class/backlight/panel/max_brightness", "255\n")
    write("fake/sys/class/backlight/panel/brightness", "140\n")
    for name in ("wlan0", "rmnet0"):
        write("fake/sys/class/net/%s/statistics/rx_bytes" % name, "48213377\n")
        write("fake/sys/class/net/%s/statistics/tx_bytes" % name, "3120045\n")
        write("fake/sys/class/net/%s/operstate" % name, "up\n")
    for path in ("sys/class/net/wlan0/uevent", "sys/class/net/rmnet0/uevent", "sys/class/bluetooth/hci0/uevent",
                 "sys/class/sound/card0/id", "sys/class/drm/renderD128/uevent"):
        write("fake/" + path, "")                       # Settings > Drivers: what answers (KITE_ROOT)
    for name in ("mx140.bin", "mx140_wlan.hcf", "calliope_sram.bin", "calliope_dram.bin", "exynos7885_acpm_fvp.fw"):
        write("fake/usr/lib/firmware/kite/samsung-jackpotlte/" + name, "")
    write("fake/cgroup/cgroup.controllers", "cpu memory\n")
    if "no-sensors" not in WORDS:
        write("fake/sys/bus/iio/devices/iio:device0/name", "light\n")
        write("fake/sys/bus/iio/devices/iio:device0/in_illuminance_raw", "180\n")


def firewall():
    home, office = "11111111-1111-4111-8111-111111111111", "66666666-6666-4666-8666-666666666666"
    on = "fw-off" not in WORDS
    write("fake/firewall.json", json.dumps({
        "enabled": on, "networks": {} if "new-network" in WORDS else {home: "private", office: "private"},
        "wifi_only": ["org.example.Drive"], "allowed": [
            {"name": "File sharing (Samba)", "proto": "tcp", "ports": "445", "where": "private"},
            {"name": "Remote login (SSH)", "proto": "tcp", "ports": "22", "where": "private"}]}))
    write("fake/firewall/state.json", json.dumps({"enabled": on, "error": None, "interfaces": [
        {"uuid": home, "name": "Home Wi-Fi", "kind": "wifi", "device": "wlan0",
         "profile": "public" if "new-network" in WORDS else "private"},
        {"uuid": "33333333-3333-4333-8333-333333333333", "name": "Mobile data", "kind": "mobile", "device": "rmnet0",
         "profile": "public"}]}))
    write("fake/firewall/blocked.json", json.dumps({"seq": 2, "entries": [
        {"seq": 1, "proto": "tcp", "port": 22000, "app": "syncthing", "label": "Syncthing", "source": "192.0.2.23",
         "device": "wlan0", "count": 4, "last": NOW - 720},
        {"seq": 2, "proto": "tcp", "port": 23, "app": None, "source": "198.51.100.9", "device": "rmnet0", "count": 2,
         "last": NOW - 3700}]}))
    known = ((home, "802-11-wireless", "Home Wi-Fi"), ("33333333-3333-4333-8333-333333333333", "gsm", "Mobile data"),
             (office, "802-11-wireless", "Office"))
    program("nmcli", "case \"$*\" in\n*UUID,NAME*) printf '%%s\\n' %s ;;\n*--active*) printf '%%s\\n' "
            "'11111111-1111-4111-8111-111111111111:802-11-wireless:wlan0' '33333333-3333-4333-8333-333333333333:gsm:rmnet0' ;;\n*) printf '%%s\\n' %s ;;\nesac" % (
        " ".join("'%s:%s'" % (u, n) for u, _t, n in known), " ".join("'%s:%s:%s'" % (u, t, NOW) for u, t, _n in known)))


def helpers():
    """Root's side, for does.py: what would run through pkexec is written down; the firewall's helper really runs, on
    the made-up settings. And a program that somebody may want to end."""
    program("pkexec", '''log="$HOME/fake/asked.log"
echo "pkexec $*" >> "$log"
case "$1" in
*/kite-firewall-helper|*/kite-firewall-metered)
	KITE_NFT=/bin/true "$@"; status=$?
	echo "firewall.json $(tr -d '\\n' < "$HOME/fake/firewall.json")" >> "$log"
	exit $status ;;
esac''')
    program("nightjob", '''trap 'echo "nightjob was asked to end" >> "$HOME/fake/asked.log"; kill $!; exit 0' TERM
sleep 600 & wait''')


DEVICE = """%(kind)s #%(number)d
\tState: RUNNING
\tName: %(name)s
\tDescription: %(words)s
\tMute: no
\tVolume: front-left: %(raw)d / %(percent)d%% / -9.00 dB,   front-right: %(raw)d / %(percent)d%% / -9.00 dB
\t        balance 0.00
\tBase Volume: 65536 / 100%% / 0.00 dB
\tProperties:
\t\tdevice.description = "%(words)s"
\t\tnode.name = "%(name)s"
"""


def sound():
    """pactl's words about a phone with earbuds; nothing plays, nothing is recorded."""
    def device(kind, number, name, words, percent):
        return DEVICE % {"kind": kind, "number": number, "name": name, "words": words, "percent": percent,
                         "raw": 65536 * percent // 100}
    write("fake/pactl.sinks", "\n".join((device("Sink", 50, "alsa_output.phone.speaker", "Speaker", 60),
                                         device("Sink", 58, "bluez_output.02_00_00_00_02_01.1", "Buds Pro", 45))))
    write("fake/pactl.sources", "\n".join((device("Source", 51, "alsa_input.phone.mic", "Microphone", 80),
                                           device("Source", 59, "bluez_input.02_00_00_00_02_01.0", "Buds Pro", 70))))
    write("fake/pactl.inputs", """Sink Input #90
\tDriver: PipeWire
\tSink: 50
\tCorked: no
\tMute: no
\tVolume: front-left: 52429 /  80% / -5.81 dB,   front-right: 52429 /  80% / -5.81 dB
\tProperties:
\t\tapplication.name = "Music"
\t\tapplication.icon_name = "kite-music"
\t\tmedia.name = "Harbour Lights"
""")
    program("pactl", """here=$HOME/fake
case "$*" in
*info*) echo '{"default_sink_name": "alsa_output.phone.speaker", "default_source_name": "alsa_input.phone.mic"}' ;;
*"list sinks"*) cat "$here/pactl.sinks" ;;
*"list sources"*) cat "$here/pactl.sources" ;;
*"list sink-inputs"*) cat "$here/pactl.inputs" ;;
*subscribe*) exec sleep 600 ;;
esac""")
    program("parec", "exec sleep 600")
    program("wlsunset", "exec sleep 600")
    # CUPS: one printer with a queue, one that only says on the Wi-Fi that it is there
    program("lpstat", '''case "$*" in
*-e*) echo "Hall_printer permanent ipp://localhost/printers/Hall_printer ipps://hall.example/ipp/print"
      [ -n "$KITE_NO_PRINTER" ] || echo "Study_LaserJet network none ipps://study.example/ipp/print" ;;
*) printf 'printer Hall_printer is idle.  enabled since Mon\\n\\tDescription: Hall printer\\n\\tLocation: Hall\\nsystem default destination: Hall_printer\\n' ;;
esac''')
    program("lpoptions", 'echo "lpoptions $*" >> "$HOME/fake/asked.log"')


def program(name, script):
    """A stand-in for a system program, in fake/bin (and fake/ for those named by a variable)."""
    for path in ("fake/" + name, "fake/bin/" + name):
        write(path, "#!/bin/sh\n%s\n" % script)
        os.chmod(os.path.join(HOME, path), 0o755)


APPSTREAM = """<?xml version="1.0" encoding="UTF-8"?>
<components version="1.0" origin="made-up">%s</components>
"""
CATALOGUE = (           # id, name, line, category, what it says of the screen, icon
    ("FieldNotes", "Field Notes", "Write down what you see, with places and pictures", "Office", "phone",
     "accessories-text-editor"),
    ("Tides", "Tides", "When the sea comes and goes, for 4,000 harbours", "Utility", "phone", "weather-few-clouds"),
    ("Lantern", "Lantern Radio", "Listen to stations from everywhere", "AudioVideo", "phone", "multimedia-player"),
    ("Recipes", "Kitchen Table", "Your recipes, with a timer for each step", "Utility", "phone", "accessories-dictionary"),
    ("Trails", "Trails", "Footpaths and contour lines, also offline", "Science", "phone", "applications-science"),
    ("Ledger", "Pocket Ledger", "What comes in, what goes out", "Office", "phone", "accessories-calculator"),
    ("Studio", "Print Studio", "Lay out books and posters", "Graphics", "wide", "applications-graphics"),
    ("Sheets", "Long Sheets", "Large tables with formulas", "Office", "", "x-office-spreadsheet"),
    ("Notebook", "Lab Notebook", "Notes with formulas for the laboratory", "Science", "", "applications-science"),
)


def catalogue():
    says = {"phone": "<requires><display_length compare='ge'>360</display_length></requires>"
                     "<recommends><control>keyboard</control><control>touch</control></recommends>",
            "wide": "<requires><display_length compare='ge'>1024</display_length></requires>", "": ""}
    machine = os.uname().machine
    write("fake/catalogue/made-up.xml", APPSTREAM % "".join(
        "<component type='desktop-application'><id>org.example.%s</id><name>%s</name><summary>%s</summary><project_license>"
        "GPL-3.0-or-later</project_license><icon type='stock'>%s</icon><description><p>%s. It works without an account and "
        "keeps everything on your phone.</p><p>Made up for a picture.</p></description><categories><category>%s</category>"
        "</categories>%s<bundle type='flatpak'>app/org.example.%s/%s/stable</bundle></component>"
        % (i, name, line, icon, line, category, says[screen], i, machine) for i, name, line, category, screen, icon in CATALOGUE))
    rows = [("Tides", "Tides", "2.1", "18.4 MB"), ("Lantern", "Lantern Radio", "1.6", "9.7 MB"),
            ("Sheets", "Long Sheets", "7.0", "412.0 MB")]
    for i, name, _v, _s in rows:
        line, icon = next((e[2], e[5]) for e in CATALOGUE if e[0] == i)
        write("fake/flatpak-dir/exports/share/applications/org.example.%s.desktop" % i,
              "[Desktop Entry]\nType=Application\nName=%s\nComment=%s\nExec=true\nIcon=%s\n" % (name, line, icon))
    listed = "\n".join("org.example.%s\t%s\t%s\tstable\tflathub\tsystem\t%s\tapp/org.example.%s/%s/stable" % (
        i, name, version, size, i, machine) for i, name, version, size in rows)
    newer = "org.example.Tides\t2.2\tstable\tflathub\tapp/org.example.Tides/%s/stable" % machine
    program("flatpak", "case \"$1\" in\nlist) cat <<'L'\n%s\nL\n;;\nremote-ls) cat <<'L'\n%s\nL\n;;\nremote-info) printf "
            "'Download: 12.3 MB\\nInstalled: 31.0 MB\\nVersion: 3.4\\nLicense: GPL-3.0-or-later\\n' ;;\noverride) echo \"flatpak $*\" "
            ">> \"$HOME/fake/asked.log\" ;;\ninfo) printf "
            "'[Context]\\nshared=network;ipc;\\nsockets=wayland;pulseaudio;\\nfilesystems=home;\\ndevices=all;\\n' ;;\nesac" % (listed, newer))
    program("apt", "printf 'Listing...\\nkite-example/trixie 2.0-1 all [upgradable from: 1.9-1]\\nlibexample/trixie-security "
            "1.2-3 arm64 [upgradable from: 1.2-2]\\n'")


if __name__ == "__main__":
    files()
    firewall()
    sound()
    catalogue()
    helpers()
    run(lambda: [network_manager(), modem_manager(), bluez(), upower(), sensors(), timedated(), life(), calls()])
