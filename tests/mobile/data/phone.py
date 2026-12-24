#!/usr/bin/python3
"""A made-up phone for the pictures of the system's apps: networks, a SIM card, headphones, a
battery's day, apps that pause. `setup = python3 /repo/tests/mobile/data/phone.py [WORD ...]`

    no-sim, pin, puk, roaming       the SIM card
    offline                         no Wi-Fi
    no-sensors                      the sensor service has none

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
    devices = V("ao", [wifi, root + "/Devices/2"])
    nm.object(root, {base: {
        "Devices": devices, "AllDevices": devices, "Checkpoints": V("ao", []), "NetworkingEnabled": V("b", True),
        "WirelessEnabled": V("b", True), "WirelessHardwareEnabled": V("b", True), "WwanEnabled": V("b", True),
        "WwanHardwareEnabled": V("b", True), "ActiveConnections": V("ao", actives),
        "PrimaryConnection": V("o", active if on else "/"), "PrimaryConnectionType": V("s", "802-11-wireless" if on else ""),
        "Metered": V("u", 4), "ActivatingConnection": V("o", "/"), "Startup": V("b", False), "Version": V("s", "1.52.1"),
        "Capabilities": V("au", []), "State": V("u", 70 if on else 20), "Connectivity": V("u", 4 if on else 1)}},
        {base: {"GetPermissions": ("", "a{ss}", V("(a{ss})", ({},))),
                "ActivateConnection": ("ooo", "o", V("(o)", (active,))),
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
        "Powered": V("b", True), "Discovering": V("b", True), "Discoverable": V("b", True), "Pairable": V("b", True)}},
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
    write("fake/updates.json", json.dumps({
        "checked": NOW - 5400, "count": 4, "security": 1, "packages": [
            {"name": n, "version": "1.2", "security": False} for n in ("Browser", "Text Editor", "libexample", "Maps")],
        "flatpak": {"checked": NOW - 5400, "packages": [{"name": "Drive", "runtime": False}]}}))
    write("fake/update.conf", "REPO=example/kite-os-phone\n")
    for name, value in (("type", "Battery"), ("capacity", "82"), ("status", "Discharging"), ("present", "1"),
                        ("cycle_count", "214"), ("charge_full", "2730000"), ("charge_full_design", "3000000"),
                        ("charge_now", "2238000"), ("voltage_now", "3850000"), ("technology", "Li-ion")):
        write("fake/sys/class/power_supply/battery/" + name, value + "\n")
    write("fake/sys/class/backlight/panel/max_brightness", "255\n")
    write("fake/sys/class/backlight/panel/brightness", "140\n")
    if "no-sensors" not in WORDS:
        write("fake/sys/bus/iio/devices/iio:device0/name", "light\n")
        write("fake/sys/bus/iio/devices/iio:device0/in_illuminance_raw", "180\n")


if __name__ == "__main__":
    files()
    run(lambda: [network_manager(), modem_manager(), bluez(), upower(), sensors(), timedated(), life()])
