"""Is there an internet behind the network? What NetworkManager's own check
says (its Connectivity property), in KiteOS's words. Used by the panel and
Quick settings, the notification (netsignin.py) and Settings > Network. No
GTK here, nothing runs by itself.

NetworkManager asks http://network-test.debian.org/nm at each connection
(/usr/lib/NetworkManager/conf.d/21-kite-connectivity.conf says how often
after that) and calls the answer full, limited (no internet) or portal (a
page of the network's own came back: hotels, airports, trains).

A network joined by hand is written down for a moment ($XDG_RUNTIME_DIR/kite/
joined, by Quick settings and Settings): its sign-in page is opened at once.
One joined by itself only gets a notification.
"""
import os
import time

PORTAL, LIMITED, FULL = "portal", "limited", "full"
# NMConnectivityState: 0 unknown (or not checked), 1 none, 2 portal, 3 limited, 4 full
STATES = {1: LIMITED, 2: PORTAL, 3: LIMITED, 4: FULL}
WORDS = {PORTAL: "Sign-in needed", LIMITED: "No internet"}
BY_HAND_S = 120             # a password, a slow address: a network joined longer ago was not just now
SIGN_IN = "/usr/lib/kite/shell/kite-wifi-signin"
RUN_APP = "/usr/lib/kite/shell/kite-run-app"
WINDOW = "brave-network-test.debian.org__nm-Default.desktop"


def internet(client, proxy=None):
    """PORTAL, LIMITED, FULL, or None when nobody knows: the check is
    switched off, or a proxy is set, as PROXY() (proxy_set) says: the check
    does not go through it, so "no internet" would be wrong where only the
    proxy leads out."""
    try:
        if not client.connectivity_check_get_available() or not client.connectivity_check_get_enabled():
            return None
        state = STATES.get(int(client.get_connectivity()))
    except (AttributeError, TypeError, ValueError):
        return None
    return None if state == LIMITED and (proxy or proxy_set)() else state


def proxy_set():
    """Settings has a proxy for the apps."""
    from gi.repository import Gio
    source = Gio.SettingsSchemaSource.get_default()
    if source is None or source.lookup("org.gnome.system.proxy", True) is None:
        return False
    return Gio.Settings.new("org.gnome.system.proxy").get_string("mode") != "none"


def words(state):
    """"Sign-in needed", "No internet", or "" when there is nothing to say."""
    return WORDS.get(state, "")


# ---------------------------------------------------------- joined by hand --
def _note():
    return os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/run/user/%d" % os.getuid(), "kite", "joined")


def joining(ssid):
    """The person has just told this computer to join SSID."""
    try:
        os.makedirs(os.path.dirname(_note()), exist_ok=True)
        with open(_note(), "w", encoding="utf-8") as f:
            f.write(ssid or "")
    except OSError:
        pass


def joined():
    """That joining has had its page."""
    try:
        os.unlink(_note())
    except OSError:
        pass


def joined_by_hand(ssid, now=None):
    try:
        age = (time.time() if now is None else now) - os.stat(_note()).st_mtime
        with open(_note(), encoding="utf-8") as f:
            return -5 <= age <= BY_HAND_S and bool(ssid) and f.read() == ssid
    except (OSError, ValueError):
        return False


def sign_in(done=None):
    """Open the network's sign-in page; DONE() when its window is closed."""
    from gi.repository import Gio, GLib
    argv = [os.environ.get("KITE_WIFI_SIGNIN", SIGN_IN)]
    if os.access(RUN_APP, os.X_OK):             # a browser: in a scope of its own, not the desktop's
        argv = [RUN_APP, "--id", WINDOW, "--"] + argv
    try:
        process = Gio.Subprocess.new(argv, Gio.SubprocessFlags.NONE)
    except GLib.Error as e:
        print("kiteshell.netcheck: %s" % e.message, flush=True)
        return None
    process.wait_async(None, lambda p, r: (p.wait_finish(r), done and done()))
    return process
