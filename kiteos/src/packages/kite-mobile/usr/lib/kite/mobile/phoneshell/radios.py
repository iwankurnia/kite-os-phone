"""Wi-Fi networks and the modem, for the shades and first start. Models only:
they say what is, and do what is asked; the pages show it.

Modem follows ModemManager's objects on the system bus (docs/MODEM.md): signals
only, nothing is asked twice. Without ModemManager or a modem `state` is None."""
from gi.repository import Gio, GLib

from . import log

MM, MM_PATH = "org.freedesktop.ModemManager1", "/org/freedesktop/ModemManager1"
MODEM, GPP, SIM = MM + ".Modem", MM + ".Modem.Modem3gpp", MM + ".Sim"
PROPS = "org.freedesktop.DBus.Properties"
# MMModemState, MMModemLock, MMModem3gppRegistrationState, MMModemStateFailedReason
STATE_FAILED, STATE_LOCKED, STATE_DISABLED = -1, 2, 3
LOCK_NONE, LOCK_PIN, LOCK_PUK = 1, 2, 4
REGISTERED = (1, 5, 6, 7, 9, 10)
TECHNOLOGY = ((1 << 15, "5G"), (1 << 14, "4G"), (1 << 9 | 1 << 8 | 1 << 7 | 1 << 6 | 1 << 5, "3G"), (1 << 1 | 1 << 2 | 1 << 3 | 1 << 4, "2G"))


def read_modem(objects):
    """What ModemManager's objects say, in plain terms: {"path", "sim": "ready"
    | "missing" | "pin" | "puk" | "failed", "registered", "operator",
    "strength", "technology", "off", "tries", "sim_path", "code" (whose card it is: "51010")}; None without a modem."""
    for path, interfaces in sorted((objects or {}).items()):
        modem = interfaces.get(MODEM)
        if modem is None:
            continue
        gpp = interfaces.get(GPP) or {}
        lock, state = modem.get("UnlockRequired", 0), modem.get("State", 0)
        sim_path = modem.get("Sim") or "/"
        sim = "ready"
        if state == STATE_FAILED:
            sim = "missing" if modem.get("StateFailedReason") == 2 else "failed"
        elif lock == LOCK_PIN:
            sim = "pin"
        elif lock == LOCK_PUK:
            sim = "puk"
        elif sim_path == "/" and state != 0:
            sim = "missing"
        quality = modem.get("SignalQuality") or (0, False)
        technologies = modem.get("AccessTechnologies", 0)
        return {"path": path, "sim": sim, "sim_path": sim_path, "registered": gpp.get("RegistrationState", 0) in REGISTERED,
                "operator": gpp.get("OperatorName") or "", "strength": int(quality[0]),
                "technology": next((name for bits, name in TECHNOLOGY if technologies & bits), ""),
                "off": state == STATE_DISABLED, "tries": dict(modem.get("UnlockRetries") or {}),
                "code": ((objects.get(sim_path) or {}).get(SIM) or {}).get("OperatorIdentifier") or gpp.get("OperatorCode") or ""}
    return None


class Modem:
    def __init__(self, on_change):
        self.on_change = on_change
        self.state, self.objects = None, {}
        self.bus = None
        self._due = 0
        Gio.bus_get(Gio.BusType.SYSTEM, None, self._on_bus)

    def _on_bus(self, _source, result):
        try:
            self.bus = Gio.bus_get_finish(result)
        except GLib.Error:
            return
        for interface, member in (("org.freedesktop.DBus.ObjectManager", None), (PROPS, "PropertiesChanged")):
            self.bus.signal_subscribe(MM, interface, member, None, None, Gio.DBusSignalFlags.NONE, self._signal)
        Gio.bus_watch_name_on_connection(self.bus, MM, Gio.BusNameWatcherFlags.NONE, lambda *_a: self.read(),
                                         lambda *_a: self._take({}))

    def _signal(self, _bus, _sender, path, _interface, member, params, *_data):
        if member == "PropertiesChanged":
            interface, changed, _gone = params.unpack()
            known = self.objects.get(path, {}).get(interface)
            if known is None:
                return
            known.update(changed)
            self._soon()
        else:
            self.read()

    def _soon(self):
        # the signal's strength comes in bursts: one look for all of them
        if not self._due:
            self._due = GLib.timeout_add(250, self._look)

    def _look(self):
        self._due = 0
        self._take(self.objects)
        return False

    def read(self):
        if self.bus is not None:
            self.bus.call(MM, MM_PATH, "org.freedesktop.DBus.ObjectManager", "GetManagedObjects", None, None,
                          Gio.DBusCallFlags.NO_AUTO_START, 5000, None, self._read)

    def _read(self, bus, result):
        try:
            self._take(bus.call_finish(result).unpack()[0])
        except GLib.Error:
            self._take({})

    def _take(self, objects):
        self.objects = objects
        state = read_modem(objects)
        if state != self.state:
            self.state = state
            self.on_change()

    def _ask(self, path, interface, method, args, done):
        def finished(bus, result):
            try:
                bus.call_finish(result)
                done(None)
            except GLib.Error as e:
                done(e)
            self.read()
        self.bus.call(MM, path, interface, method, args, None, Gio.DBusCallFlags.NONE, 30000, None, finished)

    def send_pin(self, pin, done):
        """done(None) when it was right, else done(the error)."""
        self._ask(self.state["sim_path"], SIM, "SendPin", GLib.Variant("(s)", (pin,)), done)

    def send_puk(self, puk, new_pin, done):
        self._ask(self.state["sim_path"], SIM, "SendPuk", GLib.Variant("(ss)", (puk, new_pin)), done)


def data_words(state, enabled):
    """The second line of the mobile data tile."""
    if state is None:
        return "Not available"
    if state["sim"] != "ready":
        return {"missing": "No SIM", "pin": "SIM locked", "puk": "SIM blocked"}.get(state["sim"], "Not available")
    if not enabled:
        return "Off"
    return state["operator"] or ("On" if state["registered"] else "No network")


class Wifi:
    """The networks here, while somebody looks: open() ... close()."""

    def __init__(self, status, on_change):
        self.status, self.on_change = status, on_change
        self.device, self.handlers = None, []
        self.networks = []                      # kiteshell.quick.merge_networks' dicts
        self.busy, self.errors, self.added = None, {}, {}
        self.searching = False
        self._due = self._scan = 0

    def open(self):
        from gi.repository import NM
        from kiteshell.hotspot import client_wifi_devices
        client = self.status.client
        devices = client_wifi_devices(client.get_devices(), NM) if client is not None and client.get_nm_running() else []
        self.device = devices[0] if devices else None
        if self.device is not None:
            for signal in ("access-point-added", "access-point-removed", "notify::active-access-point", "notify::state"):
                self.handlers.append(self.device.connect(signal, lambda *_a: self._soon()))
            self.handlers.append(self.device.connect("state-changed", self._state))
        self.status.listen(self._soon)
        self.look()
        self.search()

    def close(self):
        for handler in self.handlers:
            self.device.handler_disconnect(handler)
        self.handlers = []
        self.status.unlisten(self._soon)
        for name in ("_due", "_scan"):
            if getattr(self, name):
                GLib.source_remove(getattr(self, name))
                setattr(self, name, 0)
        self.device, self.searching = None, False

    def is_on(self):
        return bool(self.status.network and self.status.network["wifi_on"])

    def search(self):
        """One scan; the radio is not kept looking."""
        if self.device is None or not self.is_on() or self._scan:
            return
        self.searching = True
        try:
            self.device.request_scan_async(None, lambda d, r: self._quiet(d.request_scan_finish, r))
        except (AttributeError, TypeError, GLib.Error) as e:
            log("Wi-Fi: %s" % e)

        def over():
            self._scan, self.searching = 0, False
            self._soon()
            return False
        self._scan = GLib.timeout_add_seconds(8, over)

    @staticmethod
    def _quiet(finish, result):
        try:
            finish(result)
        except GLib.Error:
            pass                                # asked too soon after the last one: the list is fresh then

    def _soon(self):
        if not self._due:
            self._due = GLib.timeout_add(200, self._look_now)

    def _look_now(self):
        self._due = 0
        self.look()
        return False

    @staticmethod
    def _ssid(ap):
        from gi.repository import NM
        raw = ap.get_ssid() if ap is not None else None
        return NM.utils_ssid_to_utf8(raw.get_data()) if raw is not None else ""

    def look(self):
        from kiteshell import quick
        found = []
        if self.device is not None and self.is_on():
            active = self._ssid(self.device.get_active_access_point()) or None
            found = quick.merge_networks([
                {"ssid": self._ssid(ap), "strength": ap.get_strength(), "path": ap.get_path(),
                 "secured": quick.ap_secured(int(ap.get_flags()), int(ap.get_wpa_flags()), int(ap.get_rsn_flags()))}
                for ap in self.device.get_access_points() or []], active)
        for net in found:
            net["known"] = bool(self.saved(net["ssid"]))
            if net["active"] and self.busy == net["ssid"]:
                self.busy = None
        self.networks = found
        self.on_change()

    def saved(self, ssid):
        from gi.repository import NM
        out = []
        for conn in self.status.client.get_connections() or []:
            wifi = conn.get_setting_wireless()
            if wifi is not None and wifi.get_ssid() is not None and \
                    NM.utils_ssid_to_utf8(wifi.get_ssid().get_data()) == ssid:
                out.append(conn)
        return out

    def _state(self, _device, new, _old, reason):
        from gi.repository import NM
        from kiteshell import quick
        if new != NM.DeviceState.FAILED or not self.busy:
            return
        try:
            nick = NM.DeviceStateReason(reason).value_nick
        except (ValueError, TypeError, AttributeError):
            nick = reason
        self._failed(self.busy, quick.wifi_failure_text(nick))

    def _failed(self, ssid, text):
        self.busy = None
        self.errors[ssid] = text
        made = self.added.pop(ssid, None)
        if made is not None:                    # made with a wrong password: ask again as for a new one
            try:
                made.delete_async(None, None, None)
            except (AttributeError, TypeError, GLib.Error):
                pass
        self.on_change()

    def connect(self, net, password=None):
        from gi.repository import NM
        from kiteshell import netcheck
        client, ssid = self.status.client, net["ssid"]
        netcheck.joining(ssid)                  # by hand: a sign-in page may open by itself
        self.errors.pop(ssid, None)
        self.busy = ssid
        known = self.saved(ssid)

        def done(finish):
            def finished(source, result):
                try:
                    active = getattr(source, finish)(result)
                    if finish.startswith("add") and active is not None:
                        self.added[ssid] = active.get_connection()
                except GLib.Error as e:
                    log("Wi-Fi: %s" % e.message)
                    self._failed(ssid, "Could not connect")
            return finished
        try:
            if known and password is None:
                client.activate_connection_async(known[0], self.device, net["path"], None, done("activate_connection_finish"))
            else:
                for old in known:
                    old.delete_async(None, None, None)
                conn = NM.SimpleConnection.new()
                base = NM.SettingConnection.new()
                base.set_property(NM.SETTING_CONNECTION_ID, ssid)
                base.set_property(NM.SETTING_CONNECTION_TYPE, "802-11-wireless")
                conn.add_setting(base)
                wifi = NM.SettingWireless.new()
                wifi.set_property(NM.SETTING_WIRELESS_SSID, GLib.Bytes.new(ssid.encode("utf-8")))
                conn.add_setting(wifi)
                if net["secured"]:
                    security = NM.SettingWirelessSecurity.new()
                    security.set_property(NM.SETTING_WIRELESS_SECURITY_KEY_MGMT, "wpa-psk")
                    security.set_property(NM.SETTING_WIRELESS_SECURITY_PSK, password or "")
                    conn.add_setting(security)
                client.add_and_activate_connection_async(conn, self.device, net["path"], None,
                                                         done("add_and_activate_connection_finish"))
        except (GLib.Error, TypeError) as e:
            log("Wi-Fi: %s" % e)
            self._failed(ssid, "Could not connect")
        self.on_change()

    def disconnect(self):
        if self.device is not None:
            self.device.disconnect_async(None, lambda d, r: self._quiet(d.disconnect_finish, r))

    def forget(self, ssid):
        for conn in self.saved(ssid):
            conn.delete_async(None, None, None)
        self._soon()
