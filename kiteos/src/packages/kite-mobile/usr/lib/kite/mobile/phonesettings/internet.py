"""Is there an internet behind the Wi-Fi the phone is on? NetworkManager finds out (kite-shell's 21-kite-connectivity.conf); here are its
answers in words, and the way to the page that some networks show before they let anybody through. Used by Settings and by
the shell (phoneshell/weblogin.py)."""
from . import celldata

UNKNOWN, NONE, PORTAL, LIMITED, FULL = range(5)         # NM.ConnectivityState
WINDOW = "org.kiteos.NetworkPage.desktop"               # kite-network-page: a window of its own, that keeps nothing


def level(device):
    """The better one of the two kinds of address: a network with IPv4 alone is complete."""
    import socket
    found = [int(device.get_connectivity(kind)) for kind in (socket.AF_INET, socket.AF_INET6)]
    return next((n for n in (FULL, PORTAL, UNKNOWN, LIMITED, NONE) if n in found), UNKNOWN)


def words(found):
    return {PORTAL: "Sign in to use it", LIMITED: "Connected, no internet", NONE: "Connected, no internet"}.get(found, "Connected")


def look(client):
    """Ask now, not in an hour: somebody looks at it."""
    try:
        client.check_connectivity_async(None, None, None)
    except AttributeError:
        pass


def sign_in(client, show=None):
    """The network's own page. With mobile data on, that would be asked for by mobile data, where nobody has such a page: it
    waits. It goes on when the network lets the phone through or is left (weblogin.py), or the page is closed or left."""
    show = show or _show
    mobile = celldata.active(client)
    if mobile is None:
        return show()
    client.deactivate_connection_async(mobile, None, lambda *_: show(), None)


def _show():
    from gi.repository import Gio, GLib
    try:
        Gio.DesktopAppInfo.new(WINDOW).launch([], None)
    except (GLib.Error, TypeError) as e:        # TypeError: there is no such launcher
        print("the network's page: %s" % e, flush=True)


def at_the_door(client, NM=None):
    """The Wi-Fi's device whose network wants a page to be filled in first, or None."""
    if NM is None:
        from gi.repository import NM
    return next((d for d in client.get_devices() if isinstance(d, NM.DeviceWifi) and d.get_active_connection() is not None
                 and level(d) == PORTAL), None)


def go_on(client, done=None):
    """Mobile data that had to wait. True: it does, and DONE() when NetworkManager has heard of it."""
    conn, modem = celldata.connection(client), celldata.device(client)
    if conn is None or modem is None or not celldata.wanted(client) or celldata.active(client) is not None:
        return False
    client.activate_connection_async(conn, modem, None, None, done and (lambda *_: done()), None)
    return True
