"""Join the Wi-Fi network of a code, after a person has said so. The password goes to NetworkManager over the bus and nowhere else."""
from gi.repository import GLib

TOO_LONG = 45                   # seconds until it is given up


def join(code, said):
    """SAID(words, over): how it goes; over: None while it does, then True or False."""
    import gi
    gi.require_version("NM", "1.0")
    from gi.repository import NM

    def ready(_source, result):
        try:
            client = NM.Client.new_finish(result)
        except GLib.Error:
            said("The network service does not answer.", False)
            return
        device = next((d for d in client.get_devices() if isinstance(d, NM.DeviceWifi)), None)
        if device is None or not client.wireless_get_enabled():
            said("Wi-Fi is off. Switch it on, then try again.", False)
            return
        points = [p for p in device.get_access_points() if p.get_ssid() is not None and p.get_ssid().get_data() == code.ssid.encode()]
        best = max(points, key=lambda p: p.get_strength(), default=None)
        if best is None and not code.hidden:
            said("“%s” is not in reach here." % code.title, False)
            return
        active = device.get_active_access_point()
        if active is not None and active.get_ssid() is not None and active.get_ssid().get_data() == code.ssid.encode():
            said("This phone is on “%s” already." % code.title, True)
            return
        security = code.security
        if security == "psk" and best is not None:      # one that only speaks the newer way
            flags, way = best.get_rsn_flags(), getattr(NM, "80211ApSecurityFlags")
            if flags & way.KEY_MGMT_SAE and not flags & way.KEY_MGMT_PSK:
                security = "sae"
        connection = make(NM, code, security)
        client.add_and_activate_connection_async(connection, device, best.get_path() if best is not None else None, None, begun, (client, NM))
        said("Joining “%s”" % code.title, None)

    def begun(client, result, data):
        NM = data[1]
        try:
            active = client.add_and_activate_connection_finish(result)
        except GLib.Error as e:
            said("“%s” could not be joined: %s" % (code.title, e.message), False)
            return
        watch = {"client": client}                      # libnm: without it nobody hears how it goes, and nothing can be taken back

        def over(words, fine):
            if not watch:
                return
            GLib.source_remove(watch["timer"])
            active.disconnect(watch["state"])
            made, held = active.get_connection(), watch["client"]
            watch.clear()
            if not fine and made is not None:           # a wrong password is not kept, or the phone tries it for ever
                made.delete_async(None, lambda *_a: None, held)
            said(words, fine)

        def changed(*_):
            state = active.get_state()
            if state == NM.ActiveConnectionState.ACTIVATED:
                over("Connected to “%s”" % code.title, True)
            elif state == NM.ActiveConnectionState.DEACTIVATED:
                over("“%s” did not take the phone. The password in the code may be an old one." % code.title, False)

        def late():
            watch["timer"] = GLib.timeout_add(1, lambda: False)
            over("“%s” does not answer." % code.title, False)
            return False
        watch["timer"] = GLib.timeout_add_seconds(TOO_LONG, late)
        watch["state"] = active.connect("notify::state", changed)
        changed()
    NM.Client.new_async(None, ready)


def make(NM, code, security):                           # noqa: N803 - the module
    connection = NM.SimpleConnection.new()
    about = NM.SettingConnection.new()
    about.props.id = code.title
    about.props.type = "802-11-wireless"
    wireless = NM.SettingWireless.new()
    wireless.props.ssid = GLib.Bytes.new(code.ssid.encode())
    wireless.props.hidden = code.hidden
    connection.add_setting(about)
    connection.add_setting(wireless)
    if security != "open":
        key = NM.SettingWirelessSecurity.new()
        key.set_property("key-mgmt", "sae" if security == "sae" else "wpa-psk")
        key.set_property("psk", code.password)
        connection.add_setting(key)
    return connection
