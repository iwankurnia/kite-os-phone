"""Mobile data, on and off, for Settings and for Quick settings' tile: NetworkManager's connection "Mobile data"
(MOBILE-SYSTEM.md). Off, it does not start by itself and what runs of it ends. The modem stays on: NetworkManager's
own switch (WwanEnabled) takes it off the network, calls and texts with it, and is flight mode's."""
import kiteui
from gi.repository import GLib

from . import bus, modem

CONNECTION = "Mobile data"
_adding = []


def _nm():
    from gi.repository import NM
    return NM


def connection(client):
    """KiteOS's own, else the first there is, or None."""
    if client is None:
        return None
    found = [c for c in client.get_connections() if c.get_connection_type() in ("gsm", "cdma")]
    return next((c for c in found if c.get_id() == CONNECTION), found[0] if found else None)


def device(client):
    return next((d for d in client.get_devices() if isinstance(d, _nm().DeviceModem)), None) if client is not None else None


def active(client):
    return next((a for a in client.get_active_connections() if a.get_connection_type() == "gsm"), None) if client is not None else None


OUTSIDE = "The internet away from Wi-Fi"


def words(on, running, starting, failed, abroad):
    """The line under the switch. NetworkManager answers "yes" as soon as it begins to connect; whether the network then lets the
    phone in is only in the device's state. ABROAD: roaming, and not allowed to."""
    if running:
        return "In use now"
    if not on:
        return OUTSIDE
    if abroad:
        return "Off while roaming"
    if starting:
        return "Connecting…"
    return "Did not start. The access point (APN) may be wrong: your mobile provider knows it" if failed else OUTSIDE


def wanted(client):
    """Is it switched on?"""
    conn = connection(client)
    return conn is not None and conn.get_setting_connection().get_autoconnect()


def save(conn, change, done):
    """CHANGE(settings) and store the connection, its secret kept; DONE(error or None)."""
    def store(*_):
        change(conn)

        def saved(which, result, _data):
            try:
                which.commit_changes_finish(result)
            except GLib.Error as e:
                return done(e)
            done(None)
        conn.commit_changes_async(True, None, saved, None)

    def secrets(which, result, _data):
        try:
            found = which.get_secrets_finish(result)
            if found is not None:
                which.update_secrets("gsm", found)
        except GLib.Error:
            pass                                # none are stored
        store()
    conn.get_secrets_async("gsm", None, secrets, None)


def switch(client, on, code, done):
    """On or off. CODE: the SIM card's network ("51010"), for the access point when it is switched on for the first
    time. DONE(a sentence, "" when it is as wished)."""
    conn = connection(client)

    def said(e, words="Mobile data did not start: %s."):
        done(words % bus.reason(e) if e is not None else "")

    def started(finish):
        def finished(source, result, _data):
            _adding.clear()
            try:
                getattr(source, finish)(result)
            except GLib.Error as e:
                return said(e)
            said(None)
        return finished

    def add(found):
        modem_device = device(client)
        if modem_device is None:
            _adding.clear()
            return done("The network service does not see the modem yet. Try again in a moment.")
        client.add_and_activate_connection_async(new(found[0] if found else None), modem_device, None, None,
                                                 started("add_and_activate_connection_finish"), None)

    def stored(e):
        if e is not None:
            return said(e, "Not saved: %s.")
        runs, modem_device = active(client), device(client)
        if on and modem_device is not None:
            client.activate_connection_async(conn, modem_device, None, None, started("activate_connection_finish"), None)
        else:
            if not on and runs is not None:
                client.deactivate_connection_async(runs, None, None, None)
            said(None)
    if conn is not None:
        save(conn, lambda c: c.get_setting_connection().set_property("autoconnect", on), stored)
    elif on and not _adding:                    # tapped again while the first one is being made: one is enough
        _adding.append(True)
        kiteui.run_async(lambda: modem.read_apns(code), add, lambda _e: add([]))


def after_the_pin(client):
    """The SIM card was opened just now. NetworkManager begins again by itself, unless it had waited for the PIN for two minutes."""
    conn, modem_device = connection(client), device(client)
    if wanted(client) and modem_device is not None and active(client) is None:
        def started(source, result, _data):
            try:
                source.activate_connection_finish(result)
            except GLib.Error as e:
                print("mobile data after the PIN: %s" % e.message, flush=True)
        client.activate_connection_async(conn, modem_device, None, None, started, None)


def new(apn=None):
    """The connection as it is first made: not abroad, and counted as costing money."""
    NM = _nm()
    conn = NM.SimpleConnection.new()
    base = NM.SettingConnection.new()
    for name, value in (("id", CONNECTION), ("type", "gsm"), ("uuid", NM.utils_uuid_generate()), ("autoconnect", True),
                        ("metered", NM.Metered.YES)):
        base.set_property(name, value)
    gsm = NM.SettingGsm.new()
    gsm.set_property("home-only", True)
    if apn:
        put_apn(gsm, apn)
    else:
        gsm.set_property("auto-config", True)
    conn.add_setting(base)
    conn.add_setting(gsm)
    return conn


def put_apn(gsm, apn):
    gsm.set_property("auto-config", False)
    gsm.set_property("apn", apn["apn"])
    gsm.set_property("username", apn.get("user") or None)
    gsm.set_property("password", apn.get("password") or None)
