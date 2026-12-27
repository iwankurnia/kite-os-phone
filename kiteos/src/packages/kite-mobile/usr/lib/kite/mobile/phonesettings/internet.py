"""Is there an internet behind the Wi-Fi the phone is on? NetworkManager finds out (50-kite-connectivity.conf); here are its
answers in words, and the way to the page that some networks show before they let anybody through. Used by Settings and by
the shell (phoneshell/weblogin.py)."""
from . import celldata

UNKNOWN, NONE, PORTAL, LIMITED, FULL = range(5)         # NM.ConnectivityState
PAGE = "http://network-test.debian.org/"                # without "https": the network answers in its place, with its own page


def level(device):
    """The better one of the two kinds of address: a network with IPv4 alone is complete."""
    import socket
    found = [int(device.get_connectivity(kind)) for kind in (socket.AF_INET, socket.AF_INET6)]
    return next((n for n in (FULL, PORTAL, UNKNOWN, LIMITED, NONE) if n in found), UNKNOWN)


def words(found):
    return {PORTAL: "Sign in to use it", LIMITED: "Connected, no internet", NONE: "Connected, no internet"}.get(found, "Connected")


def look(client):
    """Ask now, not in half an hour: somebody looks at it."""
    try:
        client.check_connectivity_async(None, None, None)
    except AttributeError:
        pass


def sign_in(client, open_uri):
    """The network's own page, in the browser. With mobile data on, that would be asked for by mobile data, where nobody has
    such a page: it waits. The shell starts it again when the network lets the phone through or is left (weblogin.py)."""
    mobile = celldata.active(client)
    if mobile is None:
        return open_uri(PAGE)
    client.deactivate_connection_async(mobile, None, lambda *_: open_uri(PAGE), None)
