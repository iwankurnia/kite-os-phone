"""Quick settings: the card behind the network, volume and battery icons.

    Wi-Fi tile        state, on/off, and a way into Settings > Network
                      (NetworkManager; shown only with a Wi-Fi device)
    Bluetooth tile    only with an adapter (BlueZ)
    Flight mode       only with a radio (Wi-Fi, Bluetooth or mobile): every
                      radio off and back as it was (kiteshell/flight.py); the
                      Wi-Fi and Bluetooth tiles still switch their own radio
    Mobile hotspot    only with a Wi-Fi card that can be an access point
                      (NetworkManager): on = this computer's internet shared
                      over Wi-Fi (kiteshell/hotspot.py: beside its own Wi-Fi
                      connection on cards that can do both); its ">", a long
                      press or a right click opens its page: name, password
                      (shown on request, copied with a click), band and the
                      devices connected. Flight mode turns it off.
    Cast              only with a Wi-Fi Direct (wifi-p2p) device in
                      NetworkManager: the screen on a wireless display, as
                      Windows 11's Cast (kiteshell/castui.py). A click opens
                      its page, or disconnects while casting (the tile is on
                      and named after the display); its › opens the page:
                      the displays found, the projection mode (Duplicate,
                      Extend, Second screen only). Super+K opens it too.
    VPN tile          only when a VPN connection exists (NetworkManager): a
                      click connects the last one used (or disconnects), its
                      ">" opens a chooser of the VPNs, as Wi-Fi's does
    Do not disturb    only when the shell has a `do-not-disturb` action
    Layout            always: named after the choice (Desktop, Tablet or
                      Auto layout; kiteshell/tabletlayout.py), on while the
                      tablet layout is in force; as the colour-mode tile, a
                      click switches to the other layout, its ">" opens a
                      chooser of the three (LayoutPage). Desktop and Tablet
                      stay whatever tablet mode says, Auto follows it; kept in
                      shell.ini (`layout`)
    Keyboard          always: the on-screen keyboard (kiteshell/osk.py); on,
                      it slides up when a text field gets the focus; in tablet
                      mode, or with no keyboard on a touch screen, it is on
                      by itself (Automatic; kiteshell/osk.py, tablet.py)
    Rotation lock     only with an accelerometer (kiteshell/tablet.py): on =
                      the screen stays as it is; off = it turns with the tablet
    Dark mode         always: named after the mode in use (Light, Dark or
                      Mixed mode); a click switches between light and the
                      last dark choice, its ">" opens a chooser of the three
                      (kiteshell/thememode.py, kite-shell-config mode)
    Volume            slider and mute        } through kiteshell.media;
    Brightness        slider                 } hidden when it has none
    Power mode        only with kite-power: named after the mode in force
                      (Battery saver, Balanced or Best performance); as the
                      colour-mode tile, a click switches Battery saver on and
                      off again to the last other choice, its ">" opens a
                      chooser of the three (PowerChoice); read from
                      /run/kite/power (a file monitor while the card is open,
                      so a change in Settings or at the charger shows), set
                      with `pkexec kite-power saver|balanced|full`
    Battery           percentage and time left (UPower), hidden without one
    Settings, Lock and a power menu (Sleep, Restart, Shut down, Sign out)
    Now playing       a card of its own over this one while an MPRIS player
                      plays or is paused (kiteshell.mpris), as Windows 11 has

The VPN tile listens to NetworkManager's connection list and its active
connections only while the card is open.

A Wi-Fi connection that fails says why in the chooser, in plain words, from
NetworkManager's reason for the device's failure (A2-18): wrong password, no
IP address, the network went away, timed out. A wrong password for a
network just added takes the saved connection away again, so the row asks
for the password anew.

`Status` is the small always-on part: it tells the panel which three icons
to show. It only waits for signals (NetworkManager, UPower, the volume's
`changed`). Everything else (Bluetooth, brightness, the power mode file, the
do-not-disturb state, the media players) is listened to only while the card
is open.

Costs while idle: no timer. Wakes when the network, the battery's numbers or
the volume change. The hotspot's Controller (made with the NetworkManager
client) only waits for "active connections changed"; it counts devices
(`iw event`) only while the hotspot is on and this card is open.
"""
import json
import math
import os
import sys

from . import netcheck

POWER_STATE = os.environ.get("KITE_POWER_STATE", "/run/kite/power")
KITE_POWER = os.environ.get("KITE_POWER", "/usr/sbin/kite-power")
SAVER, BALANCED, PERFORMANCE = 0, 1, 2
WANT = {SAVER: "saver", BALANCED: "balanced", PERFORMANCE: "full"}
MODES = ("saving", "balanced", "ac", "full")

BLUEZ = "org.bluez"


# ---------------------------------------------------------------- data

def wifi_icon(strength):
    """The icon for a Wi-Fi signal of STRENGTH per cent."""
    if strength is None:
        return "network-wireless-signal-none-symbolic"
    if strength >= 75:
        return "network-wireless-signal-excellent-symbolic"
    if strength >= 50:
        return "network-wireless-signal-good-symbolic"
    if strength >= 25:
        return "network-wireless-signal-ok-symbolic"
    if strength > 0:
        return "network-wireless-signal-weak-symbolic"
    return "network-wireless-signal-none-symbolic"


def network_state(has_wifi, wifi_on, kind=None, name=None, ssid=None, strength=None,
                  connecting=False, internet=None, connection=None):
    """What to show for the network. KIND is the type of the connection the
    computer is using ("802-11-wireless", "802-3-ethernet", ... or None),
    INTERNET what lies behind it (netcheck.py), CONNECTION its path."""
    state = {"wifi": bool(has_wifi), "wifi_on": bool(has_wifi and wifi_on)}
    if kind == "802-11-wireless":
        state.update(icon=wifi_icon(strength), detail=ssid or name or "Connected",
                     tooltip="Wi-Fi: %s" % (ssid or name or "connected"))
    elif kind:
        wired = kind == "802-3-ethernet"
        label = "Wired network" if wired else (name or "Connected")
        state.update(icon="network-wired-symbolic",
                     detail="On" if state["wifi_on"] else "Off", tooltip=label)
    if kind:
        state.update(internet=internet, connection=connection, ssid=ssid if kind == "802-11-wireless" else None)
        missing = netcheck.words(internet)
        if missing:
            state.update(icon="network-wireless-no-route-symbolic" if kind == "802-11-wireless"
                         else "network-wired-no-route-symbolic", tooltip="%s\n%s" % (state["tooltip"], missing))
    elif connecting:
        state.update(icon="network-wireless-acquiring-symbolic" if state["wifi_on"]
                     else "network-wired-acquiring-symbolic",
                     detail="Connecting", tooltip="Connecting")
    elif has_wifi and not wifi_on:
        state.update(icon="network-wireless-disabled-symbolic", detail="Off", tooltip="Wi-Fi is off")
    elif has_wifi:
        state.update(icon="network-wireless-offline-symbolic", detail="Not connected",
                     tooltip="Not connected")
    else:
        state.update(icon="network-offline-symbolic", detail="Not connected",
                     tooltip="Not connected")
    return state


def volume_icon(percent, muted):
    if muted or percent <= 0:
        return "audio-volume-muted-symbolic"
    if percent < 34:
        return "audio-volume-low-symbolic"
    if percent < 67:
        return "audio-volume-medium-symbolic"
    return "audio-volume-high-symbolic"


def battery_icon(percent, charging=False, full=False):
    """battery-level-N0[-charging]-symbolic, as the icon themes name them."""
    level = max(0, min(100, int(round(percent / 10.0)) * 10))
    if full or (charging and level >= 100):
        return "battery-level-100-charged-symbolic"
    return "battery-level-%d%s-symbolic" % (level, "-charging" if charging else "")


def duration_text(seconds):
    """"3 h 20 min", "45 min"; "" when there is nothing sensible to say."""
    minutes = int(round(seconds / 60.0))
    if minutes <= 0 or minutes > 60 * 99:
        return ""
    hours, minutes = divmod(minutes, 60)
    if hours and minutes:
        return "%d h %d min" % (hours, minutes)
    if hours:
        return "%d h" % hours
    return "%d min" % minutes


def battery_text(percent, state, seconds=0):
    """STATE: "charging", "discharging", "full" or anything else."""
    text = "%d %%" % int(round(percent))
    left = duration_text(seconds)
    if state == "full":
        return text + " · Fully charged"
    if state == "charging":
        return text + (" · %s until full" % left if left else " · Charging")
    if state == "discharging":
        return text + (" · %s left" % left if left else "")
    return text + " · Plugged in"


def power_mode(path=None):
    """The mode kite-power wrote, or None when this computer has none."""
    try:
        with open(path or POWER_STATE, encoding="utf-8") as f:
            mode = f.read().strip()
    except OSError:
        return None
    return mode if mode in MODES else "ac"


def mode_stop(mode):
    """Where the Batt / Bal / Pow slider stands for a mode."""
    return {"saving": SAVER, "balanced": BALANCED}.get(mode, PERFORMANCE)


def mode_name(mode):
    return {"saving": "Battery saver", "balanced": "Balanced"}.get(mode, "Best performance")


def stop_name(stop):
    return ("Battery saver", "Balanced", "Best performance")[stop]


def stop_icon(stop):
    return ("power-profile-power-saver-symbolic", "power-profile-balanced-symbolic",
            "power-profile-performance-symbolic")[stop]


STOPS = (SAVER, BALANCED, PERFORMANCE)
# The power-mode chooser's short lines (Settings > Power says it at length).
STOP_EXPLAIN = ("Everything saves power", "Devices save power, full speed", "Full speed, no savings")


def stop_explain(stop):
    return STOP_EXPLAIN[stop]


def toggle_stop(stop, last=PERFORMANCE):
    """A click on the power-mode tile, as on the colour-mode tile: Battery
    saver on, or off again to LAST (the last other choice: Balanced or Best
    performance)."""
    if stop != SAVER:
        return SAVER
    return last if last in (BALANCED, PERFORMANCE) else PERFORMANCE


class PowerChoice:
    """What the power-mode tile and chooser ask kite-power for, one pkexec at
    a time, so that no click is lost.

    kite-power takes a while (about 10 s going to Best performance in the
    test VM, as TLP applies its settings again); the tile used to ignore
    every click until it was done, so it seemed stuck after one switch. Now
    a choice made while one runs is kept (the latest wins) and run when it
    ends, unless the mode it asks for is already in force by then. No GTK:
    the card runs the commands this returns."""

    def __init__(self):
        self.running = None              # the stop kite-power is setting now
        self.wanted = None               # asked for while it runs
        self.last = PERFORMANCE          # the last stop other than Battery saver

    def shown(self, in_force):
        """The stop the tile and chooser show: the one asked for, until it is
        in force or kite-power gives up."""
        for stop in (self.wanted, self.running):
            if stop is not None:
                return stop
        return in_force

    def seen(self, in_force):
        """The mode in force as read (also after a change elsewhere)."""
        if self.running is None and self.wanted is None and in_force in (BALANCED, PERFORMANCE):
            self.last = in_force

    def choose(self, stop, in_force):
        """STOP chosen. The stop to run kite-power for now, or None (one
        runs already, or it is in force)."""
        if stop in (BALANCED, PERFORMANCE):
            self.last = stop
        if self.running is not None:
            self.wanted = None if stop == self.running else stop
            return None
        self.wanted = None
        if stop == in_force:
            return None
        self.running = stop
        return stop

    def toggle(self, in_force):
        return self.choose(toggle_stop(self.shown(in_force), self.last), in_force)

    def finished(self, in_force):
        """kite-power ended (whether it worked or not). The stop to run it
        for next, or None."""
        self.running = None
        stop, self.wanted = self.wanted, None
        if stop is None or stop == in_force:
            return None
        self.running = stop
        return stop


def bluetooth_state(objects):
    """From BlueZ's GetManagedObjects: {"adapters": [paths], "powered": bool,
    "connected": [device names]}."""
    adapters, powered, connected = [], False, []
    for path, interfaces in sorted((objects or {}).items()):
        adapter = interfaces.get("org.bluez.Adapter1")
        if adapter is not None:
            adapters.append(path)
            powered = powered or bool(adapter.get("Powered"))
        device = interfaces.get("org.bluez.Device1")
        if device is not None and device.get("Connected"):
            connected.append(device.get("Alias") or device.get("Name") or device.get("Address") or "Device")
    return {"adapters": adapters, "powered": powered, "connected": connected}


def blocked_error(text):
    """Whether BlueZ refused to power an adapter because of the kernel's
    rfkill block ("org.bluez.Error.Blocked", "Blocked through rfkill")."""
    text = (text or "").lower()
    return "blocked" in text or "rfkill" in text


def bluetooth_detail(state):
    if not state["powered"]:
        return "Off"
    if len(state["connected"]) == 1:
        return state["connected"][0]
    if state["connected"]:
        return "%d devices" % len(state["connected"])
    return "On"


VPN_TYPES = ("vpn", "wireguard")
VPN_ON, VPN_BUSY, VPN_OFF = "on", "busy", "off"


def vpn_list(conns):
    """The VPNs to offer, from CONNS ([{"uuid", "name", "type", "timestamp"
    (last used, Unix time; 0 never), "state" (VPN_ON / VPN_BUSY / VPN_OFF)}]):
    only VPN and WireGuard connections, the most recently used first, then
    by name."""
    vpns = [dict(c) for c in conns if c.get("type") in VPN_TYPES]
    vpns.sort(key=lambda c: (-int(c.get("timestamp") or 0), (c.get("name") or "").lower()))
    return vpns


def vpn_state(vpns):
    """What the VPN tile shows for VPNS (vpn_list's): None (no tile) without
    a VPN, else {"on", "busy", "name" (connected or connecting, else the
    last used), "target" (the uuid a click acts on), "action" ("connect" or
    "disconnect"), "detail"}."""
    if not vpns:
        return None
    live = [v for v in vpns if v.get("state") in (VPN_ON, VPN_BUSY)]
    if live:
        v = next((x for x in live if x["state"] == VPN_ON), live[0])
        busy = v["state"] == VPN_BUSY
        detail = "Connecting" if busy else (v.get("name") or "Connected")
        return {"on": True, "busy": busy, "name": v.get("name") or "VPN", "target": v.get("uuid"),
                "action": "disconnect", "detail": detail}
    last = vpns[0]
    return {"on": False, "busy": False, "name": last.get("name") or "VPN", "target": last.get("uuid"),
            "action": "connect", "detail": "VPN"}


def vpn_subtitle(vpn, busy_text=None):
    if busy_text:
        return busy_text
    return {VPN_ON: "Connected", VPN_BUSY: "Connecting…"}.get(vpn.get("state"), "Not connected")


# User services tied to this session's screen that outlive it otherwise: the
# user's systemd manager keeps running after a sign-out, and the GTK portal
# (file choosers, ...) then loses its display and ends "failed" ("Error
# reading events from display: Broken pipe"); so does the wlr one (screen
# sharing), which also restarts itself on failure. The portal itself goes
# too, so that the next session's reads kiteos-portals.conf afresh (an update
# that changes it needs only a sign-out). Stopped first; D-Bus starts them
# again in the next session.
DISPLAY_SERVICES = ("xdg-desktop-portal-gtk.service", "xdg-desktop-portal-wlr.service",
                    "xdg-desktop-portal.service")


def before_session_end_command():
    """Run (and waited for, briefly) before "Sign out" ends the session."""
    return ["systemctl", "--user", "stop"] + list(DISPLAY_SERVICES)


def session_end_commands(session_id):
    """What "Sign out" runs, in order, until one works."""
    commands = []
    if session_id:
        commands.append(["loginctl", "terminate-session", session_id])
    return commands


# ---- pairing: the agent BlueZ asks (the same questions as Settings > Bluetooth) ----

AGENT_PATH = "/org/kiteos/Shell/BluetoothAgent"
AGENT_XML = """<node><interface name="org.bluez.Agent1">
  <method name="Release"/>
  <method name="RequestPinCode"><arg type="o" direction="in"/><arg type="s" direction="out"/></method>
  <method name="DisplayPinCode"><arg type="o" direction="in"/><arg type="s" direction="in"/></method>
  <method name="RequestPasskey"><arg type="o" direction="in"/><arg type="u" direction="out"/></method>
  <method name="DisplayPasskey"><arg type="o" direction="in"/><arg type="u" direction="in"/><arg type="q" direction="in"/></method>
  <method name="RequestConfirmation"><arg type="o" direction="in"/><arg type="u" direction="in"/></method>
  <method name="RequestAuthorization"><arg type="o" direction="in"/></method>
  <method name="AuthorizeService"><arg type="o" direction="in"/><arg type="s" direction="in"/></method>
  <method name="Cancel"/>
</interface></node>"""
PAIR_TIMEOUT = 90000        # ms: the person may have to type a code on the device


def agent_prompt(method, args, name):
    """What to ask for a BlueZ agent call: None when it is answered at once
    (AuthorizeService, Cancel, Release), else {"kind": "confirm" | "pin" |
    "passkey" | "display", "title", "detail", "ok"} and the "code" to look at, if there is one."""
    title = "Pair with \u201c%s\u201d?" % name
    if method == "RequestConfirmation":
        return {"kind": "confirm", "title": title, "ok": "Pair",
                "detail": "Check that the device shows this code:", "code": "%06d" % args[1]}
    if method == "RequestAuthorization":
        return {"kind": "confirm", "title": title, "ok": "Pair", "detail": ""}
    if method == "RequestPinCode":
        return {"kind": "pin", "title": "Code for \u201c%s\u201d" % name, "ok": "Pair",
                "detail": "Type the code the device shows or came with (often 0000 or 1234)."}
    if method == "RequestPasskey":
        return {"kind": "passkey", "title": "Code for \u201c%s\u201d" % name, "ok": "Pair",
                "detail": "Type the number the device shows."}
    if method == "DisplayPinCode":
        return {"kind": "display", "title": name, "ok": "",
                "detail": "Type this on the device, then press Enter on it:", "code": args[1]}
    if method == "DisplayPasskey":
        return {"kind": "display", "title": name, "ok": "",
                "detail": "Type this on the device, then press Enter on it:", "code": "%06d" % args[1]}
    return None


def agent_reply(kind, accepted, text=""):
    """The answer for a prompt of KIND: (GVariant type string, tuple) to
    return, or None to reject. confirm and display: an empty reply."""
    if not accepted:
        return None
    text = (text or "").strip()
    if kind in ("confirm", "display"):
        return ("", ())
    if kind == "pin":
        return ("(s)", (text,)) if text else None
    if kind == "passkey":
        return ("(u)", (int(text),)) if text.isdigit() and int(text) <= 999999 else None
    return None


# ---- the Wi-Fi and Bluetooth choosers (data only) ----

def key_management(flags=0, wpa_flags=0, rsn_flags=0):
    """What a new connection to an access point needs, from NetworkManager's
    NM80211ApFlags / ApSecurityFlags: "" (open, or its encrypted twin is
    beside it: OWE transition), "owe" (encrypted, no password), "wpa-psk",
    "sae" (WPA3 only), "none" (WEP) or "802.1x" (a name and a password: work
    and school)."""
    both = (wpa_flags or 0) | (rsn_flags or 0)
    for bits, key in ((0x200 | 0x2000, "802.1x"), (0x100, "wpa-psk"), (0x400, "sae"), (0x800, "owe"), (0x1000, "")):
        if both & bits:
            return key
    if both:
        return "wpa-psk"
    return "none" if (flags or 0) & 0x1 else ""


def ap_secured(flags=0, wpa_flags=0, rsn_flags=0):
    """An access point that asks for a key."""
    return key_management(flags, wpa_flags, rsn_flags) not in ("", "owe")


def tile_pages(tiles, size=None):
    """TILES split into pages of SIZE (None: TILE_PAGE, 3 x 3; 0: all on one
    page, as in landscape)."""
    if size == 0:
        return [list(tiles)] if tiles else []
    size = size or TILE_PAGE
    return [tiles[i:i + size] for i in range(0, len(tiles), size)] or []


TILE_ROWS = 3                   # of tiles a page, where they fit


def tile_rows(rows, row_height, over, most=TILE_ROWS):
    """How many rows of tiles a page holds: ROWS now, each ROW_HEIGHT px, and
    the card is OVER px taller than its room (negative: that much is free)."""
    if row_height <= 0:
        return rows
    return max(1, min(most, rows - math.ceil(over / row_height)))


def screen_is_portrait():
    """Is the main screen taller than it is wide (the tablet turned)?"""
    try:
        from . import screens
        monitor = screens.main_monitor()
        if monitor is None:
            return False
        geo = monitor.get_geometry()
        return geo.height > geo.width
    except Exception:
        return False


_tiles_swiped = False


def tiles_swiped():
    """Was the touch that just ended a swipe over the tiles' pages (no tap)?"""
    return _tiles_swiped


def set_tiles_swiped(on):
    global _tiles_swiped
    _tiles_swiped = bool(on)
    return False


def swipe_started(dx, dy, least=12, ratio=1.2):
    """Has a finger moved far enough up or down over the tiles to be a page
    swipe (rather than a tap or a sideways move)?"""
    return abs(dy) >= least and abs(dy) >= ratio * abs(dx)


def page_step(dy, least=28):
    """A swipe of DY px up or down over the tiles: the next page (1, up),
    the previous one (-1, down) or none."""
    if dy <= -least:
        return 1
    if dy >= least:
        return -1
    return 0


def merge_networks(aps, active_ssid=None):
    """APS: [{"ssid", "strength", "secured", "path", "key"}], one per access point
    (several per network for meshes and 2.4/5 GHz pairs). One entry per
    network name, with the strongest access point's path, key and strength,
    secured when any of its access points is. Hidden networks (no name) are
    left out. The network in use first, then by strength, then by name."""
    best = {}
    for ap in aps:
        ssid = ap.get("ssid") or ""
        if not ssid.strip():
            continue
        strength = int(ap.get("strength") or 0)
        net = best.get(ssid)
        if net is None:
            net = best[ssid] = {"ssid": ssid, "strength": strength, "secured": bool(ap.get("secured")),
                                "path": ap.get("path"), "key": ap.get("key"), "active": False}
        else:
            net["secured"] = net["secured"] or bool(ap.get("secured"))
            if strength > net["strength"]:
                net["strength"], net["path"], net["key"] = strength, ap.get("path"), ap.get("key") or net["key"]
            net["key"] = net["key"] or ap.get("key")
    for net in best.values():
        net["active"] = active_ssid is not None and net["ssid"] == active_ssid
        net["icon"] = wifi_icon(net["strength"])
    return sorted(best.values(), key=lambda n: (not n["active"], -n["strength"], n["ssid"].casefold()))


def network_subtitle(net, connecting=False, internet=None):
    """INTERNET: what lies behind the network in use (netcheck.py)."""
    if net.get("active") and netcheck.words(internet):
        return netcheck.words(internet)
    if net.get("active"):
        return "Connected, secured" if net.get("secured") else "Connected"
    if connecting:
        return "Connecting…"
    return "Secured" if net.get("secured") else "Open"


# NetworkManager's NMDeviceStateReason, by nick, in plain words (A2-18).
WIFI_REASONS = (
    (("no-secrets", "supplicant-disconnect", "supplicant-config-failed"), "Wrong password"),
    (("supplicant-timeout",), "Timed out: the network did not answer"),
    (("ip-config-unavailable", "ip-config-expired", "dhcp-start-failed", "dhcp-error", "dhcp-failed",
      "autoip-start-failed", "autoip-error", "autoip-failed", "ip-method-unsupported",
      "ip-address-duplicate"), "No IP address from the network"),
    (("ssid-not-found", "carrier", "removed", "device-disconnected", "supplicant-available"),
     "The network went away"),
    (("rfkill", "sleeping", "unmanaged", "now-unmanaged"), "Wi-Fi was switched off"),
)
WIFI_REASON_NUMBERS = {7: "no-secrets", 8: "supplicant-disconnect", 9: "supplicant-config-failed",
                       11: "supplicant-timeout", 5: "ip-config-unavailable", 6: "ip-config-expired",
                       17: "dhcp-start-failed", 18: "dhcp-error", 19: "dhcp-failed", 53: "ssid-not-found",
                       36: "removed", 40: "carrier", 39: "device-disconnected"}
WRONG_PASSWORD = "Wrong password"


def wifi_failure_text(reason):
    """What to say when connecting failed, for NetworkManager's device
    state reason (its nick, "no-secrets", or its number). "Could not
    connect" when the reason says nothing useful."""
    nick = WIFI_REASON_NUMBERS.get(reason, "") if isinstance(reason, int) else str(reason or "")
    nick = nick.lower().replace("_", "-")
    if nick.startswith("nm-device-state-reason-"):
        nick = nick[len("nm-device-state-reason-"):]
    for nicks, text in WIFI_REASONS:
        if nick in nicks:
            return text
    return "Could not connect"


def keep_order(shown, items, key):
    """ITEMS in the order their rows stand in (SHOWN: the rows' keys), new
    ones last: a list that changes while it is pointed at does not move a
    row away from under the pointer."""
    at = {k: n for n, k in enumerate(shown)}
    return sorted(items, key=lambda item: at.get(key(item), len(at)))


def password_ok(text, secured, key="wpa-psk"):
    """WPA keys are 8 to 63 characters (or 64 hexadecimal digits); WEP's
    (KEY "none") 5 or more, WPA3's own ("sae") any."""
    if not secured:
        return True
    text = text or ""
    if key in ("none", "sae"):
        return len(text) >= (5 if key == "none" else 1)
    return 8 <= len(text) <= 63 or (len(text) == 64 and all(c in "0123456789abcdefABCDEF" for c in text))


BT_ICONS = {
    "audio-headphones": "audio-headphones-symbolic", "audio-headset": "audio-headset-symbolic",
    "audio-card": "audio-speakers-symbolic", "input-keyboard": "input-keyboard-symbolic",
    "input-mouse": "input-mouse-symbolic", "input-tablet": "input-tablet-symbolic",
    "input-gaming": "input-gaming-symbolic", "phone": "smartphone-symbolic",
    "computer": "computer-symbolic",
}


def bluetooth_devices(objects):
    """From BlueZ's GetManagedObjects: [{"path", "name", "icon", "paired",
    "connected"}], connected first, then paired, then the others, by name.
    Devices nearby without a name (only an address, which BlueZ gives as
    the Alias with dashes) are left out (owner, 2026-12-12); a paired one
    stays, named or not."""
    out = []
    for path, interfaces in (objects or {}).items():
        dev = interfaces.get("org.bluez.Device1")
        if dev is None:
            continue
        name = dev.get("Alias") or dev.get("Name") or dev.get("Address") or "Device"
        address = dev.get("Address") or ""
        alias = dev.get("Alias") or ""
        named = bool(dev.get("Name") or (alias and alias not in (address, address.replace(":", "-"))))
        if not named and not dev.get("Paired"):
            continue
        out.append({"path": path, "name": name, "named": named,
                    "icon": BT_ICONS.get(dev.get("Icon") or "", "bluetooth-symbolic"),
                    "paired": bool(dev.get("Paired")), "connected": bool(dev.get("Connected"))})
    return sorted(out, key=lambda d: (not d["connected"], not d["paired"], not d["named"],
                                      d["name"].casefold()))


def bluetooth_groups(devices):
    """(your devices, devices nearby): the paired ones, then the rest, each
    in bluetooth_devices' order."""
    return ([d for d in devices if d.get("paired")],
            [d for d in devices if not d.get("paired")])


def bluetooth_hint(nearby, searching):
    """The line under "Devices nearby" when none is listed. A search runs
    only when Refresh is pressed (owner, 2026-12-12)."""
    if nearby:
        return ""
    return "Looking for devices…" if searching else "Press Refresh to look for new devices."


def device_state_text(dev, busy=None):
    if busy:
        return busy
    if dev.get("connected"):
        return "Connected"
    if dev.get("paired"):
        return "Paired"
    return "Not paired"


def parse_sinks(listing, default=""):
    """`LC_ALL=C pactl list sinks` (plain text) and the default sink's name:
    [{"name", "label", "icon", "active"}], the one in use first, then by
    label. The plain listing keeps every name as it is; pactl's JSON writer
    turns a name with any non-ASCII letter into "(null)" (A2-29), so the
    shared parser in kitesettings/pactl.py is used, as Settings > Sound does."""
    from kitesettings import pactl
    out = []
    for sink in pactl.parse_listing(listing):
        props = sink.get("properties") or {}

        def text(value):
            value = str(value or "").strip()
            return "" if value in ("(null)", "null") else value          # A2-29
        label = (text(sink.get("description")) or text(props.get("device.description"))
                 or text(props.get("node.nick")) or sink["name"])
        kind = " ".join(str(props.get(k, "")) for k in ("device.form_factor", "device.icon_name",
                                                         "device.bus")).lower() + " " + label.lower()
        if "headphone" in kind or "headset" in kind:
            icon = "audio-headphones-symbolic"
        elif "hdmi" in kind or "displayport" in kind or "monitor" in kind:
            icon = "video-display-symbolic"
        else:
            icon = "audio-speakers-symbolic"
        out.append({"name": sink["name"], "label": label, "icon": icon,
                    "active": sink["name"] == (default or "").strip()})
    return sorted(out, key=lambda s: (not s["active"], s["label"].casefold()))


def device_action(dev):
    """The button an expanded device row offers."""
    if dev.get("connected"):
        return "Disconnect"
    if dev.get("paired"):
        return "Connect"
    return "Pair"


# ---------------------------------------------------------------- always on

class Status:
    """Network, volume and battery, for the panel's button and the card."""

    def __init__(self):
        self.listeners = []
        self.network = None             # dict from network_state(), None without NetworkManager
        self.battery = None             # {"icon", "text", "percent"}, None without a battery
        self.volume = None              # {"icon", "percent", "muted"}, None without sound
        self.client = None              # NM.Client
        self.hotspot = None             # hotspot.Controller, once NetworkManager answers
        self.nm_handlers = {}           # NM object -> [handler ids]
        self.no_internet = {"on": None, "timer": 0}     # the connection that has none, and since when it is said
        self.ap = None
        self.upower = None
        self.device = None
        self.level = None               # media.volume()
        self.level_handler = 0
        self.start_network()
        self.start_battery()
        self.start_volume()

    def listen(self, callback):
        self.listeners.append(callback)

    def unlisten(self, callback):
        if callback in self.listeners:
            self.listeners.remove(callback)

    def tell(self):
        for callback in list(self.listeners):
            try:
                callback()
            except Exception as e:
                print("kiteshell.quick: %s" % e)

    # ---- network ----
    def start_network(self):
        try:
            import gi
            gi.require_version("NM", "1.0")
            from gi.repository import NM
            NM.Client.new_async(None, self.on_client)
        except (ImportError, ValueError) as e:
            print("kiteshell.quick: no NetworkManager library (%s)" % e)

    def on_client(self, _source, result):
        from gi.repository import GLib, NM
        try:
            self.client = NM.Client.new_finish(result)
        except GLib.Error as e:
            print("kiteshell.quick: NetworkManager: %s" % e.message)
            return
        for signal in ("notify::nm-running", "notify::primary-connection",
                       "notify::activating-connection", "notify::wireless-enabled",
                       "notify::connectivity", "notify::connectivity-check-enabled",
                       "device-added", "device-removed"):
            self.client.connect(signal, lambda *_a: self.update_network())
        try:
            from . import hotspot
            # one for the shell; it takes away a kiteap0 a crash left behind
            self.hotspot = hotspot.Controller(self.client, NM, tidy_at_start=True)
        except Exception as e:
            print("kiteshell.quick: hotspot: %s" % e)
        self.update_network()

    def watch(self, obj, *signals):
        if obj in self.nm_handlers:
            return
        self.nm_handlers[obj] = [obj.connect(s, lambda *_a: self.update_network()) for s in signals]

    def unwatch(self, obj):
        for handler in self.nm_handlers.pop(obj, []):
            obj.handler_disconnect(handler)      # NM.Device has its own disconnect()

    def update_network(self):
        from gi.repository import NM
        client = self.client
        state = None
        if client is not None and client.get_nm_running():
            from .hotspot import client_wifi_devices
            wifi = client_wifi_devices(client.get_devices(), NM)        # not the hotspot's kiteap0
            for device in [o for o in self.nm_handlers if o not in wifi and o is not self.ap]:
                self.unwatch(device)
            ap = None
            for device in wifi:
                self.watch(device, "notify::active-access-point")
                if device.get_mode() != getattr(NM, "80211Mode").AP:    # not the hotspot it sends
                    ap = ap or device.get_active_access_point()
            if ap is not self.ap:
                if self.ap is not None:
                    self.unwatch(self.ap)
                self.ap = ap
                if ap is not None:
                    self.watch(ap, "notify::strength")
            ssid = strength = None
            if ap is not None:
                raw = ap.get_ssid()
                ssid = NM.utils_ssid_to_utf8(raw.get_data()) if raw is not None else None
                strength = ap.get_strength()
            primary = client.get_primary_connection()
            here = primary.get_path() if primary else None
            state = network_state(bool(wifi), client.wireless_get_enabled(),
                                  primary.get_connection_type() if primary else None,
                                  primary.get_id() if primary else None, ssid, strength,
                                  client.get_activating_connection() is not None,
                                  self.settled(netcheck.internet(client), here), here)
        if state != self.network:
            self.network = state
            self.tell()

    def settled(self, internet, here):
        """INTERNET as it is shown. Every connection is without for a moment
        as it begins: "No internet" is said when it stays so for 5 s."""
        from gi.repository import GLib
        wait = self.no_internet
        if internet != netcheck.LIMITED or here is None:
            if wait["timer"]:
                GLib.source_remove(wait["timer"])
            self.no_internet = {"on": None, "timer": 0}
            return internet
        if wait["on"] != here:
            if wait["timer"]:
                GLib.source_remove(wait["timer"])

            def over():
                self.no_internet["timer"] = 0
                self.update_network()
                return False
            self.no_internet = {"on": here, "timer": GLib.timeout_add_seconds(5, over)}
        return None if self.no_internet["timer"] else internet

    def set_wifi(self, on):
        from gi.repository import GLib, NM
        if self.client is None:
            return
        try:
            self.client.dbus_set_property(NM.DBUS_PATH, NM.DBUS_INTERFACE, "WirelessEnabled",
                                          GLib.Variant("b", bool(on)), -1, None, self.on_wifi_set)
        except (AttributeError, TypeError):
            self.client.wireless_set_enabled(bool(on))

    def on_wifi_set(self, client, result):
        from gi.repository import GLib
        try:
            client.dbus_set_property_finish(result)
        except GLib.Error as e:
            print("kiteshell.quick: Wi-Fi: %s" % e.message)
            self.tell()                 # refused: the switch goes back

    # ---- battery ----
    def start_battery(self):
        try:
            import gi
            gi.require_version("UPowerGlib", "1.0")
            from gi.repository import UPowerGlib
            UPowerGlib.Client.new_async(None, self.on_upower)
        except (ImportError, ValueError, AttributeError) as e:
            print("kiteshell.quick: no UPower library (%s)" % e)

    def on_upower(self, _source, result):
        from gi.repository import GLib, UPowerGlib
        try:
            self.upower = UPowerGlib.Client.new_finish(result)
            self.device = self.upower.get_display_device()
        except GLib.Error as e:
            print("kiteshell.quick: UPower: %s" % e.message)
            return
        if self.device is None:
            return
        self.device.connect("notify", lambda *_a: self.update_battery())
        self.update_battery()

    def update_battery(self):
        from gi.repository import UPowerGlib
        d = self.device
        state = None
        if d is not None and d.props.is_present and d.props.kind == UPowerGlib.DeviceKind.BATTERY:
            kind = d.props.state
            charging = kind in (UPowerGlib.DeviceState.CHARGING, UPowerGlib.DeviceState.PENDING_CHARGE)
            full = kind == UPowerGlib.DeviceState.FULLY_CHARGED
            if full:
                word, seconds = "full", 0
            elif kind == UPowerGlib.DeviceState.CHARGING:
                word, seconds = "charging", d.props.time_to_full
            elif kind in (UPowerGlib.DeviceState.DISCHARGING, UPowerGlib.DeviceState.PENDING_DISCHARGE,
                          UPowerGlib.DeviceState.EMPTY):
                word, seconds = "discharging", d.props.time_to_empty
            else:
                word, seconds = "plugged", 0
            percent = d.props.percentage
            state = {"icon": battery_icon(percent, charging, full), "percent": int(round(percent)),
                     "text": battery_text(percent, word, seconds)}
        if state != self.battery:
            self.battery = state
            self.tell()

    # ---- volume ----
    def start_volume(self):
        try:
            from . import media
            self.level = media.volume()
            self.level_handler = self.level.connect("changed", lambda *_a: self.update_volume())
        except Exception as e:
            self.level = None
            print("kiteshell.quick: no volume control (%s)" % e)
            return
        self.update_volume()

    def update_volume(self):
        state = None
        level = self.level
        if level is not None and level.available:
            state = {"icon": volume_icon(level.percent, level.muted), "percent": int(level.percent),
                     "muted": bool(level.muted)}
        if state != self.volume:
            self.volume = state
            self.tell()

    def tooltip(self):
        parts = []
        if self.network:
            parts.append(self.network["tooltip"])
        if self.volume:
            parts.append("Volume: muted" if self.volume["muted"] else "Volume: %d %%" % self.volume["percent"])
        if self.battery:
            parts.append("Battery: " + self.battery["text"])
        return "\n".join(parts) or "Quick settings"


_status = None


def status():
    global _status
    if _status is None:
        _status = Status()
    return _status


# ---------------------------------------------------------------- while open

class Bluetooth:
    """BlueZ on the system bus, listened to only between start() and stop().
    Discovery (looking for new devices) runs only during a search of the
    Bluetooth page (scan.BluetoothScan: 20 s when Refresh is pressed; not
    when the page opens, owner 2026-12-12), never longer than the page is
    shown."""

    def __init__(self, on_change):
        self.on_change = on_change
        self.bus = None
        self.subscriptions = []
        self.objects = {}
        self.state = bluetooth_state({})
        self.devices = []
        self.active = False
        self.discovering = False
        self.reading = 0
        self.agent_id = 0
        self.prompt = None              # the question BlueZ is waiting on (see on_agent_call)
        self.on_prompt = None           # the page's function that shows it (None: nobody to ask)

    def start(self):
        from gi.repository import Gio
        self.active = True
        if self.bus is None:
            Gio.bus_get(Gio.BusType.SYSTEM, None, self.on_bus)
        else:
            self.subscribe()

    def stop(self):
        from gi.repository import GLib
        self.discover(False)
        self.unregister_agent()
        self.active = False
        for sub in self.subscriptions:
            self.bus.signal_unsubscribe(sub)
        self.subscriptions = []
        if self.reading:
            GLib.source_remove(self.reading)
            self.reading = 0

    def on_bus(self, _source, result):
        from gi.repository import Gio, GLib
        try:
            self.bus = Gio.bus_get_finish(result)
        except GLib.Error:
            return
        if self.active:
            self.subscribe()

    def subscribe(self):
        from gi.repository import Gio
        if self.subscriptions:
            return
        for iface, signal in (("org.freedesktop.DBus.ObjectManager", "InterfacesAdded"),
                              ("org.freedesktop.DBus.ObjectManager", "InterfacesRemoved"),
                              ("org.freedesktop.DBus.Properties", "PropertiesChanged")):
            self.subscriptions.append(self.bus.signal_subscribe(
                BLUEZ, iface, signal, None, None, Gio.DBusSignalFlags.NONE,
                lambda *_a: self.read_soon()))
        self.read()

    def read_soon(self):
        """While discovering, devices report their signal strength often:
        read the whole list at most every 300 ms."""
        from gi.repository import GLib
        if not self.reading:
            self.reading = GLib.timeout_add(300, self.on_read_due)

    def on_read_due(self):
        self.reading = 0
        self.read()
        return False

    def read(self):
        from gi.repository import Gio, GLib
        if self.bus is None:
            return
        self.bus.call(BLUEZ, "/", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects", None,
                      GLib.VariantType.new("(a{oa{sa{sv}}})"), Gio.DBusCallFlags.NO_AUTO_START,
                      2000, None, self.on_objects)

    def on_objects(self, bus, result):
        from gi.repository import GLib
        try:
            self.objects = bus.call_finish(result).unpack()[0]
        except GLib.Error:
            self.objects = {}                   # no BlueZ: no tile
        state = bluetooth_state(self.objects)
        devices = bluetooth_devices(self.objects)
        if state != self.state or devices != self.devices:
            self.state, self.devices = state, devices
            if self.active:
                self.on_change()

    def set_powered(self, on, retry=True):
        """Switch every adapter on or off. On first undoes the kernel's soft
        block (flight.unblock), which is how Bluetooth went off by itself
        (TLP on battery): BlueZ refuses Powered while it is there."""
        from gi.repository import Gio, GLib
        from . import flight
        if self.bus is None:
            return
        if on and flight.unblock("bluetooth") == "hard":
            print("kiteshell.quick: Bluetooth: switched off by a switch or key on the computer")
        for path in self.state["adapters"]:
            self.bus.call(BLUEZ, path, "org.freedesktop.DBus.Properties", "Set",
                          GLib.Variant("(ssv)", ("org.bluez.Adapter1", "Powered", GLib.Variant("b", bool(on)))),
                          None, Gio.DBusCallFlags.NO_AUTO_START, 5000, None, self.on_set, (on, retry))

    def on_set(self, bus, result, asked=(False, False)):
        from gi.repository import GLib
        on, retry = asked
        try:
            bus.call_finish(result)
        except GLib.Error as e:
            if on and retry and blocked_error(e.message):
                # bluetoothd may not have read the unblock from /dev/rfkill
                # yet: one more try a moment later (once, not a poll).
                GLib.timeout_add(500, self.retry_on)
                return
            print("kiteshell.quick: Bluetooth: %s" % e.message)
            if self.active:
                self.on_change()                # refused: the switch goes back
        self.read()

    def retry_on(self):
        self.set_powered(True, retry=False)
        return False

    def discover(self, on):
        """Start or stop discovery on every adapter. For on: whether it is
        running now (False: no BlueZ, no adapter, or Bluetooth is off)."""
        from gi.repository import Gio
        if self.bus is None or (on and not (self.state["powered"] and self.state["adapters"])):
            return False
        if on == self.discovering:
            return on
        self.discovering = on
        for path in self.state["adapters"]:
            self.bus.call(BLUEZ, path, "org.bluez.Adapter1", "StartDiscovery" if on else "StopDiscovery",
                          None, None, Gio.DBusCallFlags.NO_AUTO_START, 5000, None, self.on_quiet)
        return on

    @staticmethod
    def on_quiet(bus, result):
        from gi.repository import GLib
        try:
            bus.call_finish(result)
        except GLib.Error:
            pass                                # not discovering, or no adapter: nothing to do

    def device_call(self, path, method, done):
        """Connect, Disconnect or Pair a device; DONE(error text or None)."""
        from gi.repository import Gio, GLib

        if method == "Pair":
            return self.pair(path, done)

        def finish(bus, result):
            try:
                bus.call_finish(result)
                error = None
            except GLib.Error as e:
                error = e.message.split(":")[-1].strip() or "It did not work"
            self.read()
            done(error)
        self.bus.call(BLUEZ, path, "org.bluez.Device1", method, None, None,
                      Gio.DBusCallFlags.NO_AUTO_START, 30000, None, finish)

    # ---- pairing, as Settings does it: an agent, Pair, Trust, Connect ----
    def register_agent(self):
        """Answer the questions pairing asks (a code to compare or type). Without
        an agent BlueZ refuses most devices (a speaker's "just works" included),
        which is why Pair did nothing from here before."""
        from gi.repository import Gio, GLib
        if self.bus is None or self.agent_id:
            return
        try:
            info = Gio.DBusNodeInfo.new_for_xml(AGENT_XML).interfaces[0]
            self.agent_id = self.bus.register_object(AGENT_PATH, info, self.on_agent_call, None, None)
        except GLib.Error:
            self.agent_id = 0
            return
        self.bus.call(BLUEZ, "/org/bluez", "org.bluez.AgentManager1", "RegisterAgent",
                      GLib.Variant("(os)", (AGENT_PATH, "KeyboardDisplay")), None,
                      Gio.DBusCallFlags.NONE, 5000, None, self.on_quiet)

    def unregister_agent(self):
        from gi.repository import Gio, GLib
        self.answer(False)
        if self.bus is None or not self.agent_id:
            return
        self.bus.call(BLUEZ, "/org/bluez", "org.bluez.AgentManager1", "UnregisterAgent",
                      GLib.Variant("(o)", (AGENT_PATH,)), None, Gio.DBusCallFlags.NONE, 5000, None, self.on_quiet)
        self.bus.unregister_object(self.agent_id)
        self.agent_id = 0

    def device_name(self, path):
        for dev in self.devices:
            if dev["path"] == path:
                return dev["name"]
        return "the device"

    def on_agent_call(self, _bus, _sender, _path, _iface, method, params, invocation):
        args = params.unpack()
        name = self.device_name(args[0]) if args else "the device"
        wanted = agent_prompt(method, args, name)
        if method in ("Cancel", "Release"):         # the device gave up: its question goes
            self.answer(False)
            if self.on_prompt is not None:
                self.on_prompt(None)
        if wanted is None:
            invocation.return_value(None)           # AuthorizeService, Cancel, Release
            return
        if wanted["kind"] == "display":
            invocation.return_value(None)
            if self.on_prompt is not None:
                self.on_prompt(dict(wanted, invocation=None))
            return
        if self.on_prompt is None:                  # nobody is looking: refuse, as Settings does when closed
            invocation.return_dbus_error("org.bluez.Error.Rejected", "Rejected")
            return
        self.answer(False)                          # a new question replaces an old one
        self.prompt = dict(wanted, invocation=invocation)
        self.on_prompt(self.prompt)

    def answer(self, accepted, text=""):
        """Reply to the question BlueZ waits on (the page's Pair / Cancel).
        False when the answer was not usable (a code that is not a number)."""
        from gi.repository import GLib
        prompt = self.prompt
        if prompt is None or prompt.get("invocation") is None:
            self.prompt = None
            return True
        reply = agent_reply(prompt["kind"], accepted, text)
        if reply is None and accepted:
            return False                            # not a number: the question stays, to be typed again
        self.prompt = None
        if reply is None:
            prompt["invocation"].return_dbus_error("org.bluez.Error.Rejected", "Rejected")
            return True
        signature, values = reply
        prompt["invocation"].return_value(GLib.Variant(signature, values) if signature else None)
        return True

    def pair(self, path, done):
        """Pair, then Trust (it may connect by itself from now on) and Connect
        (a phone may pair and offer nothing: not an error)."""
        from gi.repository import Gio, GLib
        self.register_agent()

        def paired(bus, result):
            try:
                bus.call_finish(result)
            except GLib.Error as e:
                self.read()
                done(e.message.split(":")[-1].strip() or "It did not work")
                return
            bus.call(BLUEZ, path, "org.freedesktop.DBus.Properties", "Set",
                     GLib.Variant("(ssv)", ("org.bluez.Device1", "Trusted", GLib.Variant("b", True))),
                     None, Gio.DBusCallFlags.NO_AUTO_START, 5000, None, self.on_quiet)
            bus.call(BLUEZ, path, "org.bluez.Device1", "Connect", None, None,
                     Gio.DBusCallFlags.NO_AUTO_START, 30000, None, connected)

        def connected(bus, result):
            try:
                bus.call_finish(result)
            except GLib.Error:
                pass
            self.read()
            done(None)
        self.bus.call(BLUEZ, path, "org.bluez.Device1", "Pair", None, None,
                      Gio.DBusCallFlags.NO_AUTO_START, PAIR_TIMEOUT, None, paired)


def run(argv):
    """Start a program and forget it. False when it is not there."""
    from gi.repository import GLib
    from . import sessionend
    if sessionend.takes(argv):
        return sessionend.start(argv[1])
    try:
        GLib.spawn_async(argv, flags=GLib.SpawnFlags.SEARCH_PATH | GLib.SpawnFlags.STDOUT_TO_DEV_NULL |
                         GLib.SpawnFlags.STDERR_TO_DEV_NULL)
        return True
    except GLib.Error as e:
        print("kiteshell.quick: %s" % e.message)
        return False


def compositor_pid():
    """The compositor's process, asked of its own socket."""
    import socket
    import struct
    from . import wf
    path = wf.socket_path()
    if not path:
        return None
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(1.0)
            s.connect(path)
            raw = s.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
            pid, uid, _gid = struct.unpack("3i", raw)
    except OSError:
        return None
    return pid if pid > 1 and uid == os.getuid() else None


def sign_out():
    """End the session: logind's way, else by ending the compositor."""
    import signal
    import subprocess
    try:                    # kite-shell-guard must not start the shell again
        from . import app as shell_app
        shell_app.mark_ending()
    except Exception:       # outside the shell (tests, Settings): nothing to mark
        pass
    try:                    # "Signing out" over the screen while the desktop goes (kiteshell/cover.py)
        from . import cover
        cover.goodbye()
    except Exception as e:
        print("kiteshell.quick: cover: %s" % e)
    try:
        subprocess.run(before_session_end_command(), stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=3)
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        cover.last()
    except Exception as e:
        print("kiteshell.quick: cover: %s" % e)
    for command in session_end_commands(os.environ.get("XDG_SESSION_ID")):
        try:
            if subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=5).returncode == 0:
                return
        except (OSError, subprocess.SubprocessError):
            pass
    pid = compositor_pid()
    if pid:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError as e:
            print("kiteshell.quick: sign out: %s" % e)


_card = None
TILE_COLUMNS = 3
TILE_PAGE = TILE_COLUMNS * TILE_ROWS    # tiles a page: 3 x 3, more on the next (owner, 2026-12-13: "paginated")
SLIDE_MS = 150
GLYPH = 20                      # tile, slider and chooser-row icons
FOOT_ICON = 18                  # the bottom strip's icons
LIST_HEIGHT = 300               # the choosers' lists scroll beyond this
# The card's width with its 1 px border, whatever page it shows: three
# 102 px tiles, 12 px apart and 12 px in from each side (shell.css). A long
# network or device name ellipsizes instead of widening the card; the
# now-playing card over it takes the same width.
QUICK_WIDTH = 356
COVER = 64                      # the now-playing card's cover (radius 64 / 8)


def _make_card(app):
    """The card, after Windows 11's quick settings. Main page: a grid of
    tiles (three a row, the label under each), the brightness and volume
    sliders. The ">" of the Wi-Fi and Bluetooth tiles slides to a chooser
    page inside the card. Under every page a strip with the battery on the
    left and Settings, Lock and Power on the right."""
    import gi
    gi.require_version("Gdk", "3.0")
    gi.require_version("Gtk", "3.0")
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango
    from . import tips
    from . import appicon, appscope, mpris, popup

    def image(name, size=16):
        img = Gtk.Image.new_from_icon_name(name, Gtk.IconSize.MENU)
        img.set_pixel_size(size)
        img.set_property("use-fallback", True)
        return img

    def css(widget, *names):
        for name in names:
            widget.get_style_context().add_class(name)
        return widget

    def label(text="", *classes, **props):
        lab = Gtk.Label(label=text, **props)
        if props.get("wrap"):
            tips.long_words(lab)
        css(lab, *classes)
        return lab

    # ------------------------------------------------------------ main page parts
    class Tile(Gtk.Box):
        """102 x 40: the icon (a click switches) and, for Wi-Fi and Bluetooth,
        a ">" part that opens the chooser (a long press or a right click on
        the tile does too); the name under it, on two centred lines when it
        needs them."""

        def __init__(self, title, on_toggle, on_more=None, more_tip=None):
            super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            css(self, "tile")
            self.title = title
            self.face = css(Gtk.Box(), "tile-face")
            self.main = css(Gtk.Button(), "tile-main")
            self.icon = image("image-missing", GLYPH)
            self.main.add(self.icon)
            self.main.connect("clicked", lambda _b: None if tiles_swiped() else on_toggle())
            self.face.pack_start(self.main, True, True, 0)
            if on_more is not None:
                css(self.face, "split")
                more = css(Gtk.Button(), "tile-more")
                more.add(image("pan-end-symbolic", GLYPH))
                more.set_tooltip_text(more_tip or "Choose a %s" % ("network" if title == "Wi-Fi" else "device"))
                more.connect("clicked", lambda _b: None if tiles_swiped() else on_more())
                self.face.pack_start(more, False, False, 0)    # the › at the right, no line before it
                # As Windows 11: a long press (finger) or a right click on
                # the tile opens what its › opens, and does not switch it.
                self.long_press = Gtk.GestureLongPress.new(self.main)
                self.long_press.set_touch_only(True)       # a slow mouse click still switches it
                self.long_press.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
                from . import hold
                hold.long_press(self.long_press, lambda _x, _y: self.on_long_press(on_more))
                self.main.connect("button-press-event", self.on_button, on_more)
            # Wrapped to the tile's width (a small natural width, so a name
            # never widens its column); "…" only past the second line.
            self.label = label(title, "tile-title", wrap=True,
                               lines=2, ellipsize=Pango.EllipsizeMode.END, max_width_chars=8,
                               justify=Gtk.Justification.CENTER)
            self.pack_start(self.face, False, False, 0)
            self.pack_start(self.label, False, False, 0)
            # The name is under the tile: a tooltip only while it is cut.
            tips.when_cut(self, self.label)

        def on_long_press(self, on_more):
            self.long_press.set_state(Gtk.EventSequenceState.CLAIMED)     # no click after it
            on_more()

        @staticmethod
        def on_button(_button, event, on_more):
            if event.type == Gdk.EventType.BUTTON_PRESS and event.button == 3:
                on_more()
                return True
            return False

        def set(self, icon, text, on):
            self.icon.set_from_icon_name(icon, Gtk.IconSize.MENU)
            self.icon.set_pixel_size(GLYPH)
            self.label.set_text(text)
            self.main.get_accessible().set_name("%s, %s" % (
                self.title if text == self.title else "%s: %s" % (self.title, text), "on" if on else "off"))
            ctx = self.face.get_style_context()
            if on:
                ctx.add_class("on")
            else:
                ctx.remove_class("on")

    # ------------------------------------------------------------ chooser parts
    class Row(Gtk.Box):
        """One network or device: a button-like line that expands to show
        what can be done with it."""

        def __init__(self, page):
            super().__init__(orientation=Gtk.Orientation.VERTICAL)
            css(self, "chooser-row")
            self.page = page
            self.head = css(Gtk.Button(), "row-head")
            line = Gtk.Box(spacing=12)
            self.icon = image("image-missing", GLYPH)
            self.icon.set_valign(Gtk.Align.CENTER)
            text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
            self.name = label("", "row-name", xalign=0, ellipsize=Pango.EllipsizeMode.END)
            tips.when_cut(self, self.name)
            self.sub = label("", "row-sub", xalign=0, wrap=True, lines=2,
                             ellipsize=Pango.EllipsizeMode.END, max_width_chars=20)
            text.pack_start(self.name, False, False, 0)
            text.pack_start(self.sub, False, False, 0)
            self.badge = image("locked-symbolic", 12)
            self.badge.set_no_show_all(True)
            self.badge.set_valign(Gtk.Align.CENTER)
            line.pack_start(self.icon, False, False, 0)
            line.pack_start(text, True, True, 0)
            line.pack_end(self.badge, False, False, 0)
            self.head.add(line)
            tips.when_cut(self.head, self.name)          # a long network or device name (A2-6)
            self.head.connect("clicked", lambda _b: page.toggle_row(self))
            self.pack_start(self.head, False, False, 0)
            from . import motion
            self.revealer = Gtk.Revealer(transition_type=motion.revealer(Gtk.RevealerTransitionType.SLIDE_DOWN),
                                         transition_duration=SLIDE_MS)
            self.body = css(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8), "row-body")
            self.revealer.add(self.body)
            self.revealer.connect("notify::child-revealed", lambda *_a: self.expanded() and page.bring(self))
            self.pack_start(self.revealer, False, False, 0)

        def mark(self, chosen):
            """The one in use, of a list to choose from."""
            ctx = self.get_style_context()
            (ctx.add_class if chosen else ctx.remove_class)("current")
            self.head.get_accessible().set_description("Chosen" if chosen else "")

        def expanded(self):
            return self.revealer.get_reveal_child()

        def expand(self, on):
            self.revealer.set_reveal_child(on)
            ctx = self.get_style_context()
            if on:
                ctx.add_class("expanded")
            else:
                ctx.remove_class("expanded")

    class Page(Gtk.Box):
        """A chooser page: back arrow, title, switch; a list; a link into
        Settings at the bottom."""

        def __init__(self, card, title, settings_page, settings_text, switch=True, on_refresh=None,
                     settings_argv=None, settings_app=None):
            super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            css(self, "chooser")
            self.card = card
            self.rows = {}
            self.headings = {}                  # title -> its label (show_grouped)
            head = css(Gtk.Box(spacing=8), "chooser-head")
            back = css(Gtk.Button(), "round", "flat-round")
            back.add(image("go-previous-symbolic"))
            back.set_tooltip_text("Back")
            back.connect("clicked", lambda _b: card.show_page("main"))
            head.pack_start(back, False, False, 0)
            head.pack_start(label(title, "chooser-title", xalign=0), True, True, 0)
            self.switch = Gtk.Switch(valign=Gtk.Align.CENTER)
            self.switch.get_accessible().set_name(title)
            self.switch_busy = False
            self.switch.connect("notify::active", self.on_switch)
            if switch:
                head.pack_end(self.switch, False, False, 0)
            # Refresh: one search for networks or devices (kiteshell.scan);
            # a spinner on the button, which cannot be pressed meanwhile.
            self.refresher = None
            if on_refresh is not None:
                self.refresher = css(Gtk.Button(valign=Gtk.Align.CENTER), "round", "flat-round", "refresh")
                self.refresher.set_tooltip_text("Refresh")
                self.refresh_stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.NONE)
                self.refresh_spin = Gtk.Spinner(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
                self.refresh_spin.set_size_request(16, 16)
                self.refresh_stack.add_named(image("view-refresh-symbolic"), "icon")
                self.refresh_stack.add_named(self.refresh_spin, "spin")
                self.refresher.add(self.refresh_stack)
                self.refresher.connect("clicked", lambda _b: on_refresh())
                self.refresher.show_all()
                self.refresher.set_no_show_all(True)
                head.pack_end(self.refresher, False, False, 0)
            self.pack_start(head, False, False, 0)
            self.scroller = Gtk.ScrolledWindow()
            self.scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            self.scroller.set_propagate_natural_height(True)
            self.scroller.set_max_content_height(LIST_HEIGHT)
            self.list_height = 0
            self.scroller.connect("size-allocate", self.on_list_height)
            self.list = css(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2), "chooser-list")
            self.scroller.add(self.list)
            self.pack_start(self.scroller, True, True, 0)
            self.empty = label("", "chooser-empty", xalign=0, wrap=True, max_width_chars=36)
            self.empty.set_no_show_all(True)
            self.pack_start(self.empty, False, False, 0)
            more = css(Gtk.Button(), "link-row")
            more.add(label(settings_text, xalign=0))
            if settings_app:
                more.connect("clicked", lambda _b: card.launch_app(settings_app))
            else:
                more.connect("clicked", lambda _b: card.launch(settings_argv or ["kite-settings", settings_page]))
            self.pack_end(more, False, False, 0)
            self.more = more

        def searching(self, on):
            """The Refresh button while a search runs: spinner, not pressable."""
            if self.refresher is None:
                return
            self.refresh_stack.set_visible_child_name("spin" if on else "icon")
            (self.refresh_spin.start if on else self.refresh_spin.stop)()
            self.refresher.set_sensitive(not on)
            self.refresher.set_tooltip_text("Searching…" if on else "Refresh")

        def offer_refresh(self, on):
            """Refresh only while there is a radio to search with (off: none)."""
            if self.refresher is not None:
                self.refresher.set_visible(on)

        def set_switch(self, on):
            self.switch_busy = True
            self.switch.set_active(on)
            self.switch_busy = False

        def on_switch(self, switch, _pspec):
            if not self.switch_busy:
                self.switched(switch.get_active())

        def toggle_row(self, row):
            opening = not row.expanded()
            for other in self.rows.values():
                if other is not row and other.expanded():
                    other.expand(False)
            row.expand(opening)
            if opening:
                row.shows = None
                self.fill_body(row)

        def fit_list(self):
            """The list scrolls sooner (LIST_HEIGHT) where the whole page would
            not fit above the bar: a small screen at 150 %, or Cast's
            projection modes under the list. With the on-screen keyboard on such
            a screen the way to Settings gives its place to the list as well."""
            self.more.show()
            others = 20 + self.get_spacing() * 4             # the page's padding, the gaps between its parts
            for child in self.get_children():
                if child is not self.scroller and child.get_visible():
                    others += child.get_preferred_height()[1]
            others += self.card.foot.get_preferred_height()[1]
            if self.card.free_room() - others < 2 * 44:
                others -= self.more.get_preferred_height()[1] + self.get_spacing()
                self.more.hide()
            self.scroller.set_max_content_height(max(2 * 44, min(LIST_HEIGHT, self.card.free_room() - others)))

        def bring(self, row):
            """ROW, open, all in view: its buttons were below the list's edge."""
            spot = row.translate_coordinates(self.list, 0, 0)
            if spot is not None:
                self.scroller.get_vadjustment().clamp_page(spot[1], spot[1] + row.get_allocated_height())

        def on_list_height(self, _scroller, alloc):
            """The on-screen keyboard took the list's room: the open row, with
            the password field typed in, stays in view."""
            if alloc.height != self.list_height:
                self.list_height = alloc.height
                for row in self.rows.values():
                    if row.expanded():
                        GLib.idle_add(self.bring, row)

        @staticmethod
        def body_shows(row, what):
            """Whether ROW's body was built for WHAT already. Each refresh asks
            (every few hundred ms during a search): one built again took the
            password being typed, or the button under the pointer, with it."""
            if getattr(row, "shows", None) == what:
                return True
            row.shows = what
            return False

        def hold(self, items, key):
            """ITEMS for show_rows, in their own order; in the rows' while the
            list is pointed at or a row is open (keep_order)."""
            if any(row.expanded() for row in self.rows.values()) or self.pointed_at():
                shown = sorted(self.rows, key=lambda k: self.list.child_get_property(self.rows[k], "position"))
                return keep_order(shown, items, key)
            return items

        def pointed_at(self):
            top = self.get_toplevel()
            spot = self.scroller.translate_coordinates(top, 0, 0)
            if spot is None or top.get_window() is None:
                return False
            pointer = top.get_display().get_default_seat().get_pointer()
            if pointer is None:
                return False
            _window, x, y, _mask = top.get_window().get_device_position(pointer)
            return (0 <= x - spot[0] < self.scroller.get_allocated_width() and
                    0 <= y - spot[1] < self.scroller.get_allocated_height())

        def show_rows(self, keys):
            """Keep one Row per key, in this order; drop the others."""
            for key in [k for k in self.rows if k not in keys]:
                self.rows.pop(key).destroy()
            for position, key in enumerate(keys):
                row = self.rows.get(key)
                if row is None:
                    row = self.rows[key] = Row(self)
                    row.key = key
                    self.list.pack_start(row, False, False, 0)
                    row.show_all()
                    row.revealer.set_reveal_child(False)
                self.list.reorder_child(row, position)
            return [self.rows[k] for k in keys]

        def show_grouped(self, groups):
            """GROUPS: [(title, keys, show the title)]: one Row per key as
            show_rows, each group under its title. Titles not named are
            hidden. The rows, in order."""
            rows = self.show_rows([k for _title, keys, _show in groups for k in keys])
            by_key = dict(zip([k for _title, keys, _show in groups for k in keys], rows))
            named = set()
            position = 0
            for title, keys, show in groups:
                named.add(title)
                head = self.headings.get(title)
                if head is None:
                    head = self.headings[title] = label(title, "chooser-section", xalign=0)
                    head.set_no_show_all(True)
                    self.list.pack_start(head, False, False, 0)
                head.set_visible(show)
                self.list.reorder_child(head, position)
                position += 1
                for key in keys:
                    self.list.reorder_child(by_key[key], position)
                    position += 1
            for title, head in self.headings.items():
                if title not in named:
                    head.set_visible(False)
            return rows

        def clear(self):
            for row in self.rows.values():
                row.destroy()
            self.rows = {}
            for head in self.headings.values():
                head.destroy()
            self.headings = {}

        def message(self, text):
            self.empty.set_text(text or "")
            self.empty.set_visible(bool(text))

    class WifiPage(Page):
        def __init__(self, card):
            super().__init__(card, "Wi-Fi", "network", "More Wi-Fi settings", on_refresh=self.search)
            from . import scan
            self.scan = scan.WifiScan(self.searching, GLib.timeout_add_seconds, GLib.source_remove)
            self.device = None
            self.handlers = []
            self.nets = {}
            self.busy = {}                      # ssid -> "Connecting…"
            self.errors = {}                    # ssid -> what went wrong
            self.added = {}                     # ssid -> the connection just made for it
            self.ask_again = set()              # ssids whose password was wrong: ask for it
            self.due = 0
            self.offered = False

        # ---- while shown ----
        def entered(self):
            self.offered = False
            client = self.card.status.client
            self.device = None
            if client is not None and client.get_nm_running():
                from .hotspot import client_wifi_devices
                wifi = client_wifi_devices(client.get_devices(), self.card.NM)
                self.device = wifi[0] if wifi else None
            if self.device is not None:
                for signal in ("access-point-added", "access-point-removed", "notify::active-access-point",
                               "notify::state"):
                    self.handlers.append(self.device.connect(signal, lambda *_a: self.refresh_soon()))
                # Why a connection failed: NetworkManager's reason (A2-18).
                self.handlers.append(self.device.connect("state-changed", self.on_device_state))
            self.card.status.listen(self.refresh_soon)
            self.refresh()
            self.search()                       # one scan as the page opens, as before

        def search(self):
            network = self.card.status.network
            if self.device is not None and network and network["wifi_on"]:
                self.scan.start([self.device])

        def left(self):
            self.scan.stop()
            for handler in self.handlers:
                self.device.handler_disconnect(handler)   # NM.Device has its own disconnect()
            self.handlers = []
            self.card.status.unlisten(self.refresh_soon)
            if self.due:
                GLib.source_remove(self.due)
                self.due = 0
            self.device = None
            self.busy, self.errors, self.added, self.ask_again = {}, {}, {}, set()
            self.clear()

        def on_device_state(self, _device, new, _old, reason):
            """The Wi-Fi device failed while we were connecting: the reason,
            in plain words, on the network's row."""
            from gi.repository import NM
            if new != NM.DeviceState.FAILED or not self.busy:
                return
            try:
                nick = NM.DeviceStateReason(reason).value_nick
            except (ValueError, TypeError, AttributeError):
                nick = reason
            for ssid in list(self.busy):
                self.failed(ssid, "device failed: %s" % nick, wifi_failure_text(nick))

        def refresh_soon(self):
            if not self.due:
                self.due = GLib.timeout_add(200, self.on_due)

        def on_due(self):
            self.due = 0
            self.refresh()
            return False

        # ---- the list ----
        def refresh(self):
            network = self.card.status.network
            on = bool(network and network["wifi_on"])
            self.set_switch(on)
            self.offer_refresh(self.device is not None and on)
            if self.device is None or not on:
                self.scan.stop()
                self.show_rows([])
                self.message("Wi-Fi is off." if self.device is not None else "There is no Wi-Fi here.")
                return
            active = self.device.get_active_access_point()
            active_ssid = self.ssid_of(active) if active is not None else None
            aps = []
            for ap in self.device.get_access_points() or []:
                flags = int(ap.get_flags()), int(ap.get_wpa_flags()), int(ap.get_rsn_flags())
                aps.append({"ssid": self.ssid_of(ap), "strength": ap.get_strength(), "path": ap.get_path(),
                            "secured": ap_secured(*flags), "key": key_management(*flags)})
            nets = self.hold(merge_networks(aps, active_ssid), lambda n: n["ssid"])
            self.nets = {n["ssid"]: n for n in nets}
            for ssid in [s for s in self.busy if self.nets.get(s, {}).get("active")]:
                del self.busy[ssid]
            self.message("" if nets else "Looking for networks…")
            for row, net in zip(self.show_rows([n["ssid"] for n in nets]), nets):
                row.icon.set_from_icon_name(net["icon"], Gtk.IconSize.MENU)
                row.name.set_text(net["ssid"])
                row.sub.set_text(self.errors.get(net["ssid"]) or
                                 network_subtitle(net, bool(self.busy.get(net["ssid"])), network.get("internet")
                                                  if network.get("ssid") == net["ssid"] else None))
                row.badge.set_visible(net["secured"])
                if net["active"] and network.get("internet") == netcheck.PORTAL and not self.offered:
                    self.offered = True             # "Sign in" is what somebody comes for: open, once a visit
                    if not row.expanded():
                        self.toggle_row(row)
                if row.expanded():
                    self.fill_body(row)

        @staticmethod
        def ssid_of(ap):
            from gi.repository import NM
            raw = ap.get_ssid()
            return NM.utils_ssid_to_utf8(raw.get_data()) if raw is not None else ""

        def saved(self, ssid):
            client = self.card.status.client
            out = []
            for conn in (client.get_connections() if client is not None else []) or []:
                wifi = conn.get_setting_wireless()
                if wifi is not None and wifi.get_ssid() is not None:
                    from gi.repository import NM
                    if NM.utils_ssid_to_utf8(wifi.get_ssid().get_data()) == ssid:
                        out.append(conn)
            return out

        def fill_body(self, row):
            net = self.nets.get(row.key)
            body = row.body
            known = net is not None and not net["active"] and bool(self.saved(net["ssid"]))
            wants = bool(net and net["active"] and (self.card.status.network or {}).get("internet") == netcheck.PORTAL)
            what = net and (wants, net["active"], net["secured"], net["key"], known, net["ssid"] in self.ask_again,
                            self.errors.get(net["ssid"]), bool(self.busy.get(net["ssid"])))
            if self.body_shows(row, what):
                return
            for child in body.get_children():
                child.destroy()
            if net is None:
                return
            buttons = Gtk.Box(spacing=8)
            if net["active"]:
                disconnect = css(Gtk.Button(label="Disconnect"), "action")
                disconnect.connect("clicked", lambda _b: self.disconnect())
                if wants:
                    from . import netsignin
                    sign_in = css(Gtk.Button(label="Sign in"), "action", "suggested")
                    sign_in.connect("clicked", lambda _b: (self.card.close(), netsignin.sign_in()))
                    buttons.pack_end(sign_in, False, False, 0)
                buttons.pack_end(disconnect, False, False, 0)
            elif net["key"] == "802.1x" and not known:
                body.pack_start(label("This network asks for a user name too. Connect to it in Settings.",
                                      xalign=0, wrap=True, max_width_chars=30), False, False, 0)
                settings = css(Gtk.Button(label="Open Settings"), "action", "suggested")
                settings.connect("clicked", lambda _b: self.card.launch(["kite-settings", "network"]))
                buttons.pack_end(settings, False, False, 0)
            else:
                entry = None
                if net["secured"] and (not known or net["ssid"] in self.ask_again):
                    entry = css(Gtk.Entry(visibility=False, placeholder_text="Network password"), "field")
                    entry.set_input_purpose(Gtk.InputPurpose.PASSWORD)
                    entry.get_accessible().set_name("Network password")
                    body.pack_start(entry, False, False, 0)
                auto = css(Gtk.CheckButton(label="Connect automatically", active=True), "check")
                if not known:
                    body.pack_start(auto, False, False, 0)
                error = self.errors.get(net["ssid"])
                if error:
                    body.pack_start(label(error, "row-error", xalign=0, wrap=True, max_width_chars=30),
                                    False, False, 0)
                go = css(Gtk.Button(label="Connect"), "action", "suggested")
                go.connect("clicked", lambda _b: self.connect_to(net, entry, auto))
                go.set_sensitive(entry is None and not self.busy.get(net["ssid"]))
                if entry is not None:
                    entry.connect("changed", lambda e: go.set_sensitive(password_ok(e.get_text(), True, net["key"])))
                    entry.connect("activate", lambda e: go.get_sensitive() and self.connect_to(net, e, auto))
                buttons.pack_end(go, False, False, 0)
                if entry is not None:
                    GLib.idle_add(lambda: entry.grab_focus() and False)
            body.pack_start(buttons, False, False, 0)
            body.show_all()

        def connect_to(self, net, entry, auto):
            from gi.repository import NM
            client = self.card.status.client
            if client is None or self.device is None:
                return
            ssid = net["ssid"]
            net = self.nets.get(ssid, net)              # its strongest access point now
            self.busy[ssid] = "Connecting…"
            netcheck.joining(ssid)                      # by hand: a sign-in page may open by itself
            self.errors.pop(ssid, None)
            known = self.saved(ssid)
            try:
                if known and ssid in self.ask_again and entry is not None:
                    # A saved network whose password changed: the new one
                    # goes into the saved connection, then it connects.
                    self.ask_again.discard(ssid)
                    conn = known[0]
                    sec = conn.get_setting_wireless_security()
                    if sec is not None:
                        sec.set_property(NM.SETTING_WIRELESS_SECURITY_PSK, entry.get_text())
                    conn.commit_changes_async(True, None, lambda c, r: self.after_commit(c, r, net, ssid))
                elif known:
                    client.activate_connection_async(known[0], self.device, net["path"], None,
                                                     self.on_connected, ssid)
                else:
                    conn = NM.SimpleConnection.new()
                    s_con = NM.SettingConnection.new()
                    s_con.set_property(NM.SETTING_CONNECTION_ID, ssid)
                    s_con.set_property(NM.SETTING_CONNECTION_TYPE, "802-11-wireless")
                    s_con.set_property(NM.SETTING_CONNECTION_AUTOCONNECT, auto.get_active())
                    conn.add_setting(s_con)
                    s_wifi = NM.SettingWireless.new()
                    s_wifi.set_property(NM.SETTING_WIRELESS_SSID, GLib.Bytes.new(ssid.encode("utf-8")))
                    conn.add_setting(s_wifi)
                    if net["key"]:
                        s_sec = NM.SettingWirelessSecurity.new()
                        s_sec.set_property(NM.SETTING_WIRELESS_SECURITY_KEY_MGMT, net["key"])
                        if entry is not None:
                            s_sec.set_property(NM.SETTING_WIRELESS_SECURITY_WEP_KEY0 if net["key"] == "none" else
                                               NM.SETTING_WIRELESS_SECURITY_PSK, entry.get_text())
                        conn.add_setting(s_sec)
                    client.add_and_activate_connection_async(conn, self.device, net["path"], None,
                                                             self.on_added, ssid)
            except (GLib.Error, TypeError) as e:
                self.failed(ssid, str(e))
                return
            for row in self.rows.values():
                row.expand(False)
            self.refresh()

        def on_connected(self, client, result, ssid):
            try:
                client.activate_connection_finish(result)
            except GLib.Error as e:
                self.failed(ssid, e.message)

        def after_commit(self, conn, result, net, ssid):
            try:
                conn.commit_changes_finish(result)
            except GLib.Error as e:
                self.failed(ssid, e.message)
                return
            client = self.card.status.client
            if client is not None and self.device is not None:
                client.activate_connection_async(conn, self.device, net["path"], None, self.on_connected, ssid)

        def on_added(self, client, result, ssid):
            try:
                active = client.add_and_activate_connection_finish(result)
                conn = active.get_connection() if active is not None else None
                if conn is not None:
                    self.added[ssid] = conn
            except GLib.Error as e:
                self.failed(ssid, e.message)

        def failed(self, ssid, text, words=None):
            print("kiteshell.quick: Wi-Fi %s: %s" % (ssid, text))
            self.busy.pop(ssid, None)
            words = words or "Could not connect"
            self.errors[ssid] = words
            if words == WRONG_PASSWORD:
                self.ask_again.add(ssid)
                conn = self.added.pop(ssid, None)
                if conn is not None:
                    # Just made with the wrong password: not kept, so the row
                    # asks for it as for a new network.
                    try:
                        conn.delete_async(None, None, None)
                    except (AttributeError, TypeError, GLib.Error):
                        pass
            if self.card.is_open:
                self.refresh()
                row = self.rows.get(ssid)
                if row is not None and words == WRONG_PASSWORD and not row.expanded():
                    self.toggle_row(row)          # open, with the password field, as Windows asks again

        def disconnect(self):
            if self.device is None:
                return
            try:
                self.device.disconnect_async(None, self.on_disconnected)
            except (AttributeError, TypeError):
                pass

        def on_disconnected(self, device, result):
            try:
                device.disconnect_finish(result)
            except GLib.Error as e:
                print("kiteshell.quick: Wi-Fi: %s" % e.message)
            self.refresh_soon()

        def switched(self, on):
            self.card.status.set_wifi(on)

    class BluetoothPage(Page):
        def __init__(self, card):
            super().__init__(card, "Bluetooth", "bluetooth", "More Bluetooth settings", on_refresh=self.search)
            from . import scan
            self.scan = scan.BluetoothScan(card.bluetooth.discover, self.searching,
                                           GLib.timeout_add_seconds, GLib.source_remove)
            self.busy = {}                      # path -> "Connecting…"
            self.errors = {}
            self.busy_word = ""
            self.build_prompt()

        def build_prompt(self):
            """The question pairing asks (compare a code, type a code), above
            the list: a title, a line, a field for a typed code, Pair and
            Cancel. Shown only while BlueZ waits for the answer."""
            self.ask = css(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6), "chooser-empty")
            self.ask_title = label("", "row-name", "ask-title", xalign=0, wrap=True, max_width_chars=36)
            self.ask_line = label("", xalign=0, wrap=True, max_width_chars=36)
            self.ask_code = label("", "ask-code", xalign=0, selectable=False)
            self.ask_entry = Gtk.Entry()
            self.ask_entry.connect("activate", lambda _e: self.reply(True))
            buttons = Gtk.Box(spacing=8)
            cancel = css(Gtk.Button(label="Cancel"), "action")
            cancel.connect("clicked", lambda _b: self.reply(False))
            self.ask_ok = css(Gtk.Button(label="Pair"), "action", "suggested")
            self.ask_ok.connect("clicked", lambda _b: self.reply(True))
            buttons.pack_end(self.ask_ok, False, False, 0)
            buttons.pack_end(cancel, False, False, 0)
            self.ask_buttons = buttons
            for w in (self.ask_title, self.ask_line, self.ask_code, self.ask_entry, buttons):
                self.ask.pack_start(w, False, False, 0)
            self.ask.show_all()
            self.ask.set_no_show_all(True)
            self.ask.set_visible(False)
            self.pack_start(self.ask, False, False, 0)
            self.reorder_child(self.ask, 1)

        def on_prompt(self, req):
            """BlueZ asks something (Bluetooth.on_agent_call), or no longer does (None)."""
            if req is None:
                self.hide_prompt()
                return
            self.ask_title.set_text(req["title"])
            self.ask_line.set_text(req["detail"])
            self.ask_line.set_visible(bool(req["detail"]))
            self.ask_code.set_text(req.get("code", ""))
            self.ask_code.set_visible(bool(req.get("code")))
            self.kind = req["kind"]
            typed = req["kind"] in ("pin", "passkey")
            self.ask_entry.set_text("")
            self.ask_entry.set_visible(typed)
            self.ask_buttons.set_visible(req["kind"] != "display")
            self.ask.set_visible(True)
            if typed:
                self.ask_entry.grab_focus()
            elif req["kind"] == "confirm":
                self.ask_ok.grab_focus()

        def reply(self, accepted):
            if not self.card.bluetooth.answer(accepted, self.ask_entry.get_text()):
                self.ask_line.set_text("Type the code first." if self.kind == "pin" or not self.ask_entry.get_text().strip()
                                       else "That is not the number. Type the digits the device shows, six at most.")
                self.ask_line.set_visible(True)
                self.ask_entry.grab_focus()
                return
            self.hide_prompt()

        def hide_prompt(self):
            self.ask.set_visible(False)

        def entered(self):
            # No search as the page opens (owner, 2026-12-12): the devices
            # BlueZ already knows are listed, Refresh looks for new ones
            # for 20 s (kiteshell.scan).
            self.card.bluetooth.on_prompt = self.on_prompt      # pairing asks here
            self.card.bluetooth.register_agent()
            self.refresh()

        def search(self):
            self.scan.start()

        def searching(self, on):
            """The Refresh button, and the line under "Devices nearby"."""
            super().searching(on)
            if self.card.page == "bluetooth":
                self.refresh()

        def left(self):
            self.scan.stop()
            self.card.bluetooth.discover(False)
            self.card.bluetooth.answer(False)           # a question left open is refused
            self.card.bluetooth.on_prompt = None
            self.card.bluetooth.unregister_agent()
            self.hide_prompt()
            self.busy, self.errors = {}, {}
            self.clear()

        def refresh(self):
            bt = self.card.bluetooth
            on = bt.state["powered"]
            self.set_switch(on)
            self.offer_refresh(on)
            if not on:
                self.scan.stop()
                self.show_grouped([])
                self.message("Bluetooth is off.")
                return
            devices = bt.devices
            self.devs = {d["path"]: d for d in devices}
            mine, nearby = (self.hold(group, lambda d: d["path"]) for group in bluetooth_groups(devices))
            self.message(bluetooth_hint(nearby, self.scan.busy))
            rows = self.show_grouped([("Your devices", [d["path"] for d in mine], bool(mine)),
                                      ("Devices nearby", [d["path"] for d in nearby], True)])
            for row, dev in zip(rows, mine + nearby):
                row.icon.set_from_icon_name(dev["icon"], Gtk.IconSize.MENU)
                row.name.set_text(dev["name"])
                row.sub.set_text(self.errors.get(dev["path"]) or device_state_text(dev, self.busy.get(dev["path"])))
                if row.expanded():
                    self.fill_body(row)

        def fill_body(self, row):
            dev = self.devs.get(row.key)
            if self.body_shows(row, dev and (device_action(dev), bool(self.busy.get(dev["path"])))):
                return
            for child in row.body.get_children():
                child.destroy()
            if dev is None:
                return
            buttons = Gtk.Box(spacing=8)
            word = device_action(dev)
            act = css(Gtk.Button(label=word), "action")
            if word != "Disconnect":
                css(act, "suggested")
            act.set_sensitive(not self.busy.get(dev["path"]))
            act.connect("clicked", lambda _b: self.act(dev, word))
            buttons.pack_end(act, False, False, 0)
            row.body.pack_start(buttons, False, False, 0)
            row.body.show_all()

        def act(self, dev, word):
            path = dev["path"]
            self.busy_word = word
            self.busy[path] = {"Connect": "Connecting…", "Disconnect": "Disconnecting…",
                               "Pair": "Pairing…"}[word]
            self.errors.pop(path, None)
            self.card.bluetooth.device_call(path, word, lambda error: self.done(path, error))
            self.refresh()

        def done(self, path, error):
            self.busy.pop(path, None)
            self.hide_prompt()
            if error:
                print("kiteshell.quick: Bluetooth: %s" % error)
                self.errors[path] = "Could not %s" % self.busy_word.lower()
            if self.card.is_open:
                self.refresh()

        def switched(self, on):
            self.card.bluetooth.set_powered(on)

    class VpnPage(Page):
        """The VPNs, the last used first; a row opens to Connect or
        Disconnect. No switch: a VPN is not a radio to turn on."""

        def __init__(self, card):
            super().__init__(card, "VPN", "vpn", "More VPN settings", switch=False)
            self.busy = {}                      # uuid -> "Connecting…"
            self.errors = {}
            self.vpns = {}

        def entered(self):
            self.refresh()

        def left(self):
            self.busy, self.errors = {}, {}
            self.clear()

        def refresh(self):
            vpns = self.card.vpns
            self.vpns = {v["uuid"]: v for v in vpns}
            for uuid in [u for u in self.busy if self.vpns.get(u, {}).get("state") == VPN_ON]:
                del self.busy[uuid]
            self.message("" if vpns else "There is no VPN connection.")
            vpns = self.hold(vpns, lambda v: v["uuid"])
            for row, vpn in zip(self.show_rows([v["uuid"] for v in vpns]), vpns):
                row.icon.set_from_icon_name("network-vpn-acquiring-symbolic" if vpn["state"] == VPN_BUSY
                                            else "network-vpn-symbolic", Gtk.IconSize.MENU)
                row.name.set_text(vpn["name"])
                row.sub.set_text(self.errors.get(vpn["uuid"]) or vpn_subtitle(vpn, self.busy.get(vpn["uuid"])))
                if row.expanded():
                    self.fill_body(row)

        def fill_body(self, row):
            vpn = self.vpns.get(row.key)
            if self.body_shows(row, vpn and (vpn["state"], bool(self.busy.get(vpn["uuid"])))):
                return
            for child in row.body.get_children():
                child.destroy()
            if vpn is None:
                return
            buttons = Gtk.Box(spacing=8)
            live = vpn["state"] in (VPN_ON, VPN_BUSY)
            act = css(Gtk.Button(label="Disconnect" if live else "Connect"), "action")
            if not live:
                css(act, "suggested")
            act.set_sensitive(not self.busy.get(vpn["uuid"]))
            act.connect("clicked", lambda _b: self.act(vpn, live))
            buttons.pack_end(act, False, False, 0)
            row.body.pack_start(buttons, False, False, 0)
            row.body.show_all()

        def act(self, vpn, live):
            uuid = vpn["uuid"]
            self.errors.pop(uuid, None)
            if not live:
                self.busy[uuid] = "Connecting…"
            self.card.vpn_switch(uuid, not live, lambda error: self.done(uuid, error))
            for row in self.rows.values():
                row.expand(False)
            self.refresh()

        def done(self, uuid, error):
            self.busy.pop(uuid, None)
            if error:
                print("kiteshell.quick: VPN: %s" % error)
                self.errors[uuid] = "Could not connect"
            if self.card.is_open and self.card.page == "vpn":
                self.refresh()

        def switched(self, on):
            pass

    class OutputPage(Page):
        """Where the sound goes: the sound server's outputs, a click picks
        one. Read once each time the page is shown (two short pactl runs)."""

        def __init__(self, card):
            super().__init__(card, "Sound output", "sound", "More sound settings", switch=False)
            self.sinks = {}

        def entered(self):
            self.message("")
            try:
                proc = Gio.Subprocess.new(["sh", "-c", "LC_ALL=C pactl list sinks; printf '\\036';"
                                           " pactl get-default-sink"],
                                          Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
            except GLib.Error:
                self.message("There is no sound server.")
                return
            proc.communicate_utf8_async(None, None, self.on_read)

        def on_read(self, proc, result):
            try:
                _ok, out, _err = proc.communicate_utf8_finish(result)
            except GLib.Error:
                out = ""
            if self.card.page != "output":
                return
            listing, _sep, default = (out or "").partition("\x1e")
            sinks = parse_sinks(listing, default)
            self.sinks = {s["name"]: s for s in sinks}
            self.message("" if sinks else "There are no sound outputs.")
            for row, sink in zip(self.show_rows([s["name"] for s in sinks]), sinks):
                row.icon.set_from_icon_name(sink["icon"], Gtk.IconSize.MENU)
                row.name.set_text(sink["label"])
                row.sub.set_text("In use" if sink["active"] else "")
                row.sub.set_visible(sink["active"])
                row.mark(sink["active"])

        def left(self):
            self.clear()

        def toggle_row(self, row):
            """A click picks that output at once (nothing to expand)."""
            sink = self.sinks.get(row.key)
            if sink is None or sink["active"]:
                return
            try:
                proc = Gio.Subprocess.new(["pactl", "set-default-sink", sink["name"]],
                                          Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_SILENCE)
                proc.wait_async(None, lambda *_a: self.card.page == "output" and self.entered())
            except GLib.Error as e:
                print("kiteshell.quick: sound output: %s" % e.message)

    class ThemePage(Page):
        """Light, dark or mixed mode (kiteshell.thememode): a click picks one
        at once; the one in use is marked, as the sound outputs are."""

        def __init__(self, card):
            super().__init__(card, "Colour mode", "appearance", "More appearance settings", switch=False)

        def entered(self):
            self.refresh()

        def left(self):
            self.clear()

        def refresh(self):
            from . import thememode
            now = thememode.current()
            for row, mode in zip(self.show_rows(list(thememode.MODES)), thememode.MODES):
                row.icon.set_from_icon_name(thememode.ICONS[mode], Gtk.IconSize.MENU)
                row.icon.set_pixel_size(GLYPH)
                row.name.set_text(thememode.NAMES[mode])
                row.sub.set_text(thememode.EXPLAIN[mode])
                row.mark(mode == now)

        def toggle_row(self, row):
            from . import thememode
            if row.key != thememode.current():
                thememode.switch(row.key)

    class LayoutPage(Page):
        """Desktop, Tablet or Auto layout (kiteshell/tabletlayout.py), as the
        colour-mode page: a click picks one at once; the choice is marked."""

        def __init__(self, card):
            super().__init__(card, "Layout", "appearance", "More appearance settings", switch=False)

        def entered(self):
            self.refresh()

        def left(self):
            self.clear()

        def refresh(self):
            from . import tabletlayout
            now = tabletlayout.choice()
            for row, word in zip(self.show_rows(list(tabletlayout.CHOICES)), tabletlayout.CHOICES):
                row.icon.set_from_icon_name(tabletlayout.ICONS[word], Gtk.IconSize.MENU)
                row.icon.set_pixel_size(GLYPH)
                row.name.set_text(tabletlayout.NAMES[word])
                row.sub.set_text(tabletlayout.EXPLAIN[word])
                row.mark(word == now)

        def toggle_row(self, row):
            from . import tabletlayout
            tabletlayout.choose(row.key)

    class PhonesPage(Page):
        """KiteOS Phone's phones (owner, 2026-12-08: several phones, one
        connected at a time): the switch is the phone link, a click on a
        phone takes it into use; the one in use is marked."""

        def __init__(self, card):
            # Through its .desktop file: the app lives in /usr/lib/kite/phone,
            # not on PATH (a bare "kite-phone" opened nothing).
            super().__init__(card, "Phone", "", "Open Phone", settings_app="org.kiteos.Phone.desktop")

        def entered(self):
            self.refresh()

        def left(self):
            self.clear()

        def refresh(self):
            phone = self.card.phone
            link = phone.link
            self.set_switch(bool(link and link["on"]))
            phones = phone.phones or phone.phones_from_files()
            self.message("" if phones else "No phone is paired. Open Phone to pair one.")
            for row, ph in zip(self.show_rows([p["id"] for p in phones]), phones):
                row.icon.set_from_icon_name("phone-symbolic", Gtk.IconSize.MENU)
                row.icon.set_pixel_size(GLYPH)
                row.name.set_text(ph.get("name") or "Phone")
                if ph.get("active"):
                    connected = ph.get("state") == "device"
                    row.sub.set_text("In use · " + ("Connected" if connected else
                                                    "Not connected" if link and link["on"] else "Phone link off"))
                else:
                    row.sub.set_text("Paired")
                row.mark(ph.get("active"))

        def switched(self, on):
            self.card.phone.switch_link(on)

        def toggle_row(self, row):
            phones = self.card.phone.phones or self.card.phone.phones_from_files()
            if not any(p["id"] == row.key and p.get("active") for p in phones):
                self.card.phone.use_phone(row.key)

    class PowerPage(Page):
        """Battery saver, Balanced or Best performance (kite-power): a click
        picks one at once; the one in force (or asked for) is marked, as on
        the colour-mode page."""

        def __init__(self, card):
            super().__init__(card, "Power mode", "battery", "More power settings", switch=False)

        def entered(self):
            self.refresh()

        def left(self):
            self.clear()

        def refresh(self):
            now = self.card.power_shown()
            for row, stop in zip(self.show_rows(list(STOPS)), STOPS):
                row.icon.set_from_icon_name(stop_icon(stop), Gtk.IconSize.MENU)
                row.icon.set_pixel_size(GLYPH)
                row.name.set_text(stop_name(stop))
                row.sub.set_text(stop_explain(stop))
                row.mark(stop == now)

        def toggle_row(self, row):
            self.card.choose_power(row.key)

    class HotspotPage(Page):
        """The mobile hotspot (kiteshell.hotspot): the switch in the head;
        what it is doing (or why it cannot start); the question when
        turning it on would leave a Wi-Fi network; the network's name, its
        password (dots until asked, a copy button), the band and the
        devices connected; a link into Settings > Network."""

        def __init__(self, card):
            super().__init__(card, "Mobile hotspot", "network", "More hotspot settings")
            self.secret = None                  # the password, read when the page opens
            self.reveal = False
            self.copied = 0
            # above the list (always in view): what it is doing, the question
            top = css(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8), "hotspot-body")
            self.state = label("", "hotspot-state", xalign=0, wrap=True, max_width_chars=36)
            top.pack_start(self.state, False, False, 0)
            # the question (Windows asks too): Wi-Fi will be left
            self.ask = css(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8), "hotspot-ask")
            self.ask_text = label("", xalign=0, wrap=True, max_width_chars=36)
            buttons = Gtk.Box(spacing=8)
            yes = css(Gtk.Button(label="Turn on"), "action", "suggested")
            yes.connect("clicked", lambda _b: self.answer(True))
            no = css(Gtk.Button(label="Cancel"), "action")
            no.connect("clicked", lambda _b: self.answer(False))
            buttons.pack_end(yes, False, False, 0)
            buttons.pack_end(no, False, False, 0)
            self.ask.pack_start(self.ask_text, False, False, 0)
            self.ask.pack_start(buttons, False, False, 0)
            self.ask.show_all()
            self.ask.set_no_show_all(True)
            self.ask.hide()
            top.pack_start(self.ask, False, False, 0)
            top.show_all()
            self.pack_start(top, False, False, 0)
            self.reorder_child(top, 1)                      # under the head, as Bluetooth's question
            body = css(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8), "hotspot-body")
            grid = css(Gtk.Grid(column_spacing=12, row_spacing=2), "hotspot-details")
            self.name = self.detail(grid, 0, "Network name")
            self.secret_label = self.detail(grid, 1, "Password")
            self.tools = tools = Gtk.Box(spacing=2, valign=Gtk.Align.CENTER)
            self.eye = css(Gtk.Button(), "round", "flat-round", "hotspot-tool")
            self.eye.add(image("view-reveal-symbolic"))
            self.eye.set_tooltip_text("Show the password")
            self.eye.connect("clicked", lambda _b: self.show_secret(not self.reveal))
            self.copy = css(Gtk.Button(), "round", "flat-round", "hotspot-tool")
            self.copy.add(image("edit-copy-symbolic"))
            self.copy.set_tooltip_text("Copy the password")
            self.copy.connect("clicked", lambda _b: self.copy_secret())
            tools.pack_start(self.eye, False, False, 0)
            tools.pack_start(self.copy, False, False, 0)
            tools.show_all()
            tools.set_no_show_all(True)
            grid.attach(tools, 2, 1, 1, 1)
            self.band = self.detail(grid, 2, "Band")
            self.devices_key = None
            self.devices = self.detail(grid, 3, "Devices")
            body.pack_start(grid, False, False, 0)
            self.list.pack_start(body, False, False, 0)
            body.show_all()
            for part in (self.devices, self.devices_key):      # only while it is on
                part.set_no_show_all(True)
                part.hide()

        def detail(self, grid, line, key):
            name = label(key, "hotspot-key", xalign=0)
            value = label("", "hotspot-value", xalign=0, wrap=True, lines=2,
                          ellipsize=Pango.EllipsizeMode.END, max_width_chars=12, hexpand=True)
            tips.when_cut(value, value)
            grid.attach(name, 0, line, 1, 1)
            # the password's line has its two buttons in a third column
            grid.attach(value, 1, line, 1 if key == "Password" else 2, 1)
            if key == "Devices":
                self.devices_key = name
            return value

        @property
        def hs(self):
            return self.card.status.hotspot

        def entered(self):
            self.secret, self.reveal = None, False
            if self.hs is not None:
                self.hs.password(self.got_secret)
            self.refresh()

        def left(self):
            self.secret, self.reveal = None, False         # not kept once the page is left
            if self.copied:
                GLib.source_remove(self.copied)
                self.copied = 0
            self.copy.get_child().set_from_icon_name("edit-copy-symbolic", Gtk.IconSize.MENU)

        def got_secret(self, value):
            if self.card.page != "hotspot":
                return
            self.secret = value
            self.refresh()

        def refresh(self):
            hs = self.hs
            if hs is None:
                self.set_switch(False)
                self.switch.set_sensitive(False)
                self.state.set_text("The network service is not running.")
                return
            from . import hotspot
            view = hs.view()
            on = view["phase"] in (hotspot.ON, hotspot.STARTING)
            self.set_switch(on)
            self.switch.set_sensitive(view["phase"] != hotspot.STOPPING)
            self.state.set_text(hotspot.state_words(view))
            ctx = self.state.get_style_context()
            (ctx.add_class if view["error"] and view["phase"] == hotspot.OFF else ctx.remove_class)("row-error")
            self.ask_text.set_text(view["ask"])
            self.ask.set_visible(bool(view["ask"]))
            self.name.set_text(view["ssid"])
            if self.secret:
                self.secret_label.set_text(self.secret if self.reveal else "•" * len(self.secret))
            else:
                self.secret_label.set_text("Made when you first turn it on" if not view["saved"] else "…")
            self.tools.set_visible(bool(self.secret))       # else its room is for the words
            band = hotspot.band_words(view["band"])
            if view["channel"] and (view["mode"] == "share" or view["phase"] != hotspot.OFF):
                band += ", channel %d" % view["channel"]   # sharing Wi-Fi: that network's
            self.band.set_text(band)
            counted = view["phase"] == hotspot.ON and view["devices"] is not None
            self.devices.set_text("%d connected" % view["devices"] if counted else "")
            self.devices.set_visible(counted)
            self.devices_key.set_visible(counted)

        def show_secret(self, on):
            self.reveal = on
            self.eye.get_child().set_from_icon_name("view-conceal-symbolic" if on else "view-reveal-symbolic",
                                                    Gtk.IconSize.MENU)
            self.eye.set_tooltip_text("Hide the password" if on else "Show the password")
            self.refresh()

        def copy_secret(self):
            if not self.secret:
                return
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(self.secret, -1)
            self.copy.get_child().set_from_icon_name("object-select-symbolic", Gtk.IconSize.MENU)
            self.copy.set_tooltip_text("Copied")
            if self.copied:
                GLib.source_remove(self.copied)
            self.copied = GLib.timeout_add(1500, self.copy_done)

        def copy_done(self):
            self.copied = 0
            self.copy.get_child().set_from_icon_name("edit-copy-symbolic", Gtk.IconSize.MENU)
            self.copy.set_tooltip_text("Copy the password")
            return False

        def answer(self, yes):
            if self.hs is not None:
                self.hs.answer(yes)

        def switched(self, on):
            if self.hs is None:
                return
            # no refresh here: the Controller tells (a switch set again inside
            # its own notify would come back as a second, opposite click)
            if on:
                self.hs.start()
            else:
                self.hs.stop()

    class CastPage(Page):
        """Cast (kiteshell/castui.py), as Windows 11's Cast pane: the
        wireless displays found, a click on one connects ("Connecting…",
        then "Connected" with Disconnect), "Searching for displays…" with a
        spinner while the engine looks, a hint when nothing turned up after
        a while; the three projection modes under the list (the one marked
        is used for the next connection, or switched to while casting); a
        sentence instead when this computer cannot cast."""

        def __init__(self, card):
            super().__init__(card, "Cast", "display", "More display settings", switch=False)
            from . import castui
            self.cast = castui.controller()
            self.precheck = None
            # under the displays: the search, in the icons' column, and the hint
            self.status_line = css(Gtk.Box(spacing=12), "cast-status")
            spin_box = Gtk.Box()
            spin_box.set_size_request(GLYPH, -1)
            self.spinner = Gtk.Spinner(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
            self.spinner.set_size_request(16, 16)
            spin_box.pack_start(self.spinner, True, False, 0)
            self.status_line.pack_start(spin_box, False, False, 0)
            self.status_line.pack_start(label(castui.SEARCHING, "cast-status-text", xalign=0), True, True, 0)
            self.hint = label("", "cast-hint", xalign=0, wrap=True, max_width_chars=34)
            for part in (self.status_line, self.hint):
                part.show_all()
                part.set_no_show_all(True)
                part.hide()
                self.list.pack_start(part, False, False, 0)
            # no list at all when there is nothing to list (else its empty
            # room stood between the title and the sentence)
            self.scroller.show_all()
            self.scroller.set_no_show_all(True)
            # when Wi-Fi is off: a way to turn it on under the sentence
            self.wifi_box = css(Gtk.Box(), "cast-actions")
            wifi_on = css(Gtk.Button(label="Turn on Wi-Fi"), "action", "suggested")
            wifi_on.connect("clicked", lambda _b: self.card.status.set_wifi(True))
            self.wifi_box.pack_start(wifi_on, False, False, 0)
            # the projection modes, as the power mode page's choices
            self.modes = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            self.modes.pack_start(label("Projection mode", "chooser-section", xalign=0), False, False, 0)
            self.mode_rows = {}
            for mode in castui.MODES:
                row = Row(self)
                row.key = "mode:" + mode
                row.icon.set_from_icon_name(castui.MODE_ICONS[mode], Gtk.IconSize.MENU)
                row.icon.set_pixel_size(GLYPH)
                row.name.set_text(castui.MODE_NAMES[mode])
                row.sub.set_text(castui.MODE_EXPLAIN[mode])
                self.mode_rows[mode] = row
                self.modes.pack_start(row, False, False, 0)
            for part in (self.wifi_box, self.modes):
                part.show_all()
                for row in self.mode_rows.values():
                    row.revealer.set_reveal_child(False)
                part.set_no_show_all(True)
                part.hide()
                self.pack_start(part, False, False, 0)

        def entered(self):
            self.cast.listen(self.on_change)
            self.precheck = self.card.cast_precheck()
            self.cast.view(True, self.precheck)
            self.refresh()

        def left(self):
            self.cast.unlisten(self.on_change)
            self.cast.view(False)
            self.clear()

        def recheck(self):
            """Wi-Fi or NetworkManager changed while the page is open."""
            precheck = self.card.cast_precheck()
            if precheck != self.precheck:
                self.precheck = precheck
                self.cast.view(True, precheck)
            self.refresh()

        def on_change(self):
            if self.card.page == "cast":
                self.refresh()

        def refresh(self):
            from . import castui
            cast = self.cast
            model = cast.model
            view = castui.page_view(model, self.precheck, cast.searching, cast.hint_due, cast.failed)
            self.message(view["message"])
            self.wifi_box.set_visible(view["wifi_button"])
            displays = view["displays"]
            for row, display in zip(self.show_rows([d["id"] for d in displays]), displays):
                active = model.busy and display["id"] == model.id
                row.icon.set_from_icon_name(castui.ICON if active and model.casting else castui.DISPLAY_ICON,
                                            Gtk.IconSize.MENU)
                row.icon.set_pixel_size(GLYPH)
                row.name.set_text(display["name"])
                text, _error = castui.display_subtitle(display["id"], model)     # the why is in the body, in red
                row.sub.set_text(text)
                row.sub.set_visible(bool(text))
                row.mark(active)
                self.fill_body(row, display, active)
            self.scroller.set_visible(bool(displays) or view["searching"])
            self.fit_list()
            self.status_line.set_visible(view["searching"])
            (self.spinner.start if view["searching"] else self.spinner.stop)()
            self.hint.set_text(view["hint"])
            self.hint.set_visible(bool(view["hint"]))
            self.modes.set_visible(view["modes"])
            shown = cast.shown_mode()
            for mode, row in self.mode_rows.items():
                row.mark(mode == shown)
            # The whole page drawn again, not only the labels that changed: at
            # a fractional scale (125 %) the partial redraws of a row whose
            # words and icon change in place left 1 px lines through it until
            # something redrew it whole (seen in a headless Wayfire, with and
            # without kite-damage). Only on the engine's events: no cost idle.
            self.queue_draw()

        def fill_body(self, row, display, active):
            """The display in use: Disconnect (Cancel while connecting); one
            that failed: why, and Try again. Built again only when that changes."""
            model = self.cast.model
            failed = not active and model.error is not None and display["id"] == model.error_id
            kind = ("active", model.state) if active else ("failed", model.error) if failed else None
            if getattr(row, "body_kind", None) == kind:
                return
            row.body_kind = kind
            for child in row.body.get_children():
                child.destroy()
            if kind is None:
                row.expand(False)
                return
            if failed:
                row.body.pack_start(label(model.error, "row-error", xalign=0, wrap=True, max_width_chars=30),
                                    False, False, 0)
            buttons = Gtk.Box(spacing=8)
            if active:
                word = "Cancel" if model.state in ("connecting", "negotiating") else "Disconnect"
                act = css(Gtk.Button(label=word), "action")
                act.set_sensitive(model.state != "disconnecting")
                act.connect("clicked", lambda _b: self.cast.disconnect())
            else:
                act = css(Gtk.Button(label="Try again"), "action", "suggested")
                act.connect("clicked", lambda _b, key=display["id"]: self.cast.connect(key))
            buttons.pack_end(act, False, False, 0)
            row.body.pack_start(buttons, False, False, 0)
            row.body.show_all()
            row.expand(True)

        def toggle_row(self, row):
            """A projection mode is chosen at once; a click on a display
            connects to it (the one in use stays as it is)."""
            if row.key.startswith("mode:"):
                self.cast.choose_mode(row.key[5:])
                return
            model = self.cast.model
            if model.busy and row.key == model.id:
                return
            self.cast.connect(row.key)

        def switched(self, on):
            pass

    class Body(Gtk.Box):
        """The card's contents at QUICK_WIDTH (wider only if what is inside
        cannot shrink to it), so every page is the same width."""

        def do_get_preferred_width(self):
            least, _natural = Gtk.Box.do_get_preferred_width(self)
            return least, max(least, QUICK_WIDTH)

    class SliderRow:
        """One line of the sliders grid (icon | track | trailing button), shown
        and hidden together."""

        def __init__(self, grid, line, first, scale, last):
            self.parts = (first, scale, last)
            for column, part in enumerate(self.parts):
                grid.attach(part, column, line, 1, 1)

        def set_visible(self, on):
            for part in self.parts:
                part.set_visible(on)

    # ------------------------------------------------------------ the phone
    class PhoneCard(Gtk.Box):
        """At the top of quick settings, above the tiles, while KiteOS Phone's
        phone is connected: its name and the link, and its Wi-Fi, mobile
        network and battery as in Android's status bar. Asked of the phone agent only while quick
        settings is open (it reads the phone when asked, at most every 10 s);
        nothing at all without a paired phone. A click opens the Phone app."""

        PHONES = os.path.expanduser("~/.local/state/kite/phone/phones.json")
        SETTINGS = os.path.expanduser("~/.config/kite/phone.json")
        EVERY = 15

        def __init__(self):
            # a row at the top of quick settings' own card (above the tiles),
            # as the Phone app's header: name and link | the status pill;
            # its line under it shows and hides with it (self.line)
            super().__init__(orientation=Gtk.Orientation.VERTICAL)
            self.set_no_show_all(True)
            self.proxy = None
            self.sub = 0
            self.timer = 0
            self.phone_id = None
            # the Phone tile (owner, 2026-12-08: the phone link on and off):
            # {"on", "connected", "name"} or None without a paired phone;
            # on_link_change() is told when it changes
            self.link = None
            self.on_link_change = lambda: None
            self.phones = []              # GetState's phones, the one in use first
            row = css(Gtk.Box(spacing=12), "phone-row")
            row.pack_start(image("phone", 20), False, False, 0)
            text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1, valign=Gtk.Align.CENTER)
            self.name = label("", "media-title", xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=1)
            self.link_line = label("", "media-artist", xalign=0, ellipsize=Pango.EllipsizeMode.END,
                                   max_width_chars=1)
            # the link, its delay and the frame rate: on two lines when one is
            # too short (owner, 2026-12-08: it was cut)
            tips.long_words(self.link_line)
            self.link_line.set_lines(2)
            text.pack_start(self.name, False, False, 0)
            text.pack_start(self.link_line, False, False, 0)
            row.pack_start(text, True, True, 0)
            self.pill = css(Gtk.Box(spacing=6, valign=Gtk.Align.CENTER), "phone-status")
            self.wifi_icon = image("network-wireless-offline-symbolic", 16)
            # shown only with a mobile network (kitephone.status.mobile_icon sets it)
            self.mobile_icon = image("network-cellular-signal-%s-symbolic" % "none", 16)
            self.battery_icon = image("battery-missing-symbolic", 16)
            self.battery_text = label("", "media-artist")
            for w in (self.wifi_icon, self.mobile_icon, self.battery_icon, self.battery_text):
                self.pill.pack_start(w, False, False, 0)
            row.pack_start(self.pill, False, False, 0)
            row.show_all()
            self.pill.set_no_show_all(True)
            self.mobile_icon.set_no_show_all(True)
            click = Gtk.EventBox()
            click.add(row)
            click.show()
            click.connect("button-release-event", self.on_click)
            self.pack_start(click, False, False, 0)
            # what the phone plays (owner, 2026-12-08): its app's icon, the
            # title and artist, previous / play-pause / next; read with the
            # status, so nothing more is asked of the phone
            self.media = css(Gtk.Box(spacing=10), "phone-media")
            self.media_icon = Gtk.Image()
            self.media.pack_start(self.media_icon, False, False, 0)
            words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
            self.media_title = label("", "media-title", xalign=0, ellipsize=Pango.EllipsizeMode.END,
                                     max_width_chars=1)
            self.media_artist = label("", "media-artist", xalign=0, ellipsize=Pango.EllipsizeMode.END,
                                      max_width_chars=1)
            words.pack_start(self.media_title, False, False, 0)
            words.pack_start(self.media_artist, False, False, 0)
            self.media.pack_start(words, True, True, 0)
            self.media_play = None
            for icon, tip, key in (("media-skip-backward-symbolic", "Previous", "previous"),
                                   ("media-playback-start-symbolic", "Play", "play-pause"),
                                   ("media-skip-forward-symbolic", "Next", "next")):
                b = css(Gtk.Button(valign=Gtk.Align.CENTER), "media-button")
                b.add(image(icon, 16))
                b.set_tooltip_text(tip)
                b.connect("clicked", lambda _b, k=key: self.media_key(k))
                self.media.pack_start(b, False, False, 0)
                if key == "play-pause":
                    self.media_play = b
            self.media.show_all()
            self.media.set_no_show_all(True)
            self.media.hide()
            self.pack_start(self.media, False, False, 0)
            self.line = css(Gtk.Box(), "quick-line")
            self.line.set_no_show_all(True)

        def hide(self):
            super().hide()
            self.line.hide()

        def paired(self):
            """A phone is paired and KiteOS Phone is installed (phonelink.paired)."""
            from . import phonelink
            return phonelink.paired(self.PHONES)

        def link_from_files(self):
            """The tile with no agent to ask (it ends a while after the link is
            switched off): what the settings file says, not connected."""
            if not self.paired():
                return None
            on = True
            try:
                with open(self.SETTINGS, encoding="utf-8") as f:
                    on = json.load(f).get("link", True) is not False
            except (OSError, ValueError, AttributeError):
                pass
            return {"on": on, "connected": False, "name": "Phone"}

        def phones_from_files(self):
            """The paired phones with no agent to ask: phones.json, the one
            chosen (phone.json's "active", else the first) in use."""
            try:
                with open(self.PHONES, encoding="utf-8") as f:
                    phones = json.load(f).get("phones") or {}
            except (OSError, ValueError, AttributeError):
                return []
            try:
                with open(self.SETTINGS, encoding="utf-8") as f:
                    active = json.load(f).get("active") or ""
            except (OSError, ValueError, AttributeError):
                active = ""
            ids = list(phones) if isinstance(phones, dict) else []
            if active not in ids:
                active = ids[0] if ids else ""
            ids.sort(key=lambda pid: pid != active)
            return [{"id": pid, "name": (phones[pid] or {}).get("name") or "Phone", "active": pid == active,
                     "state": "away"} for pid in ids]

        def use_phone(self, phone_id):
            """Take another paired phone into use (the agent starts if need be)."""
            def got(_src, res):
                try:
                    conn = Gio.bus_get_finish(res)
                except GLib.Error:
                    return
                conn.call("org.kiteos.Phone1", "/org/kiteos/Phone1", "org.kiteos.Phone1", "SetActivePhone",
                          GLib.Variant("(s)", (phone_id,)), None, Gio.DBusCallFlags.NONE, 10000, None,
                          lambda *_a: GLib.timeout_add(500, lambda: (self.ask(), False)[1]))
            Gio.bus_get(Gio.BusType.SESSION, None, got)

        def set_link_view(self, view):
            if view != self.link:
                self.link = view
                self.on_link_change()

        def switch_link(self, on):
            """The Phone tile: the link on or off. Starts the agent if it is
            not running (switching on), unlike everything else here."""
            if self.link is None:
                return
            self.set_link_view(dict(self.link, on=on, connected=self.link["connected"] and on))

            def got(_src, res):
                try:
                    conn = Gio.bus_get_finish(res)
                except GLib.Error:
                    return
                conn.call("org.kiteos.Phone1", "/org/kiteos/Phone1", "org.kiteos.Phone1", "SetSetting",
                          GLib.Variant("(ss)", ("link", "true" if on else "false")), None,
                          Gio.DBusCallFlags.NONE, 10000, None, None)
            Gio.bus_get(Gio.BusType.SESSION, None, got)

        def start(self):
            self.set_link_view(self.link_from_files())
            if not self.paired():
                self.hide()
                return

            def got(_src, res):
                try:
                    self.proxy = Gio.DBusProxy.new_for_bus_finish(res)
                except GLib.Error:
                    return
                self.sub = self.proxy.connect("g-signal", self.on_signal)
                self.ask()
            Gio.DBusProxy.new_for_bus(Gio.BusType.SESSION, Gio.DBusProxyFlags.DO_NOT_LOAD_PROPERTIES |
                                      Gio.DBusProxyFlags.DO_NOT_AUTO_START, None,  # only looks: never starts the agent
                                      "org.kiteos.Phone1", "/org/kiteos/Phone1", "org.kiteos.Phone1",
                                      None, got)
            self.timer = GLib.timeout_add_seconds(self.EVERY, lambda: (self.ask(), True)[1])

        def stop(self):
            if self.timer:
                GLib.source_remove(self.timer)
                self.timer = 0
            if self.proxy and self.sub:
                self.proxy.disconnect(self.sub)
            self.proxy, self.sub = None, 0

        def on_signal(self, _proxy, _sender, signal, _params):
            if signal == "Changed":
                self.ask()

        def call(self, method, args, done):
            if not self.proxy:
                return

            def finish(proxy, res):
                try:
                    done(proxy.call_finish(res).unpack()[0])
                except GLib.Error:
                    self.hide()                 # no agent (it starts at sign-in with a phone paired)
                    self.set_link_view(self.link_from_files())
            self.proxy.call(method, args, Gio.DBusCallFlags.NO_AUTO_START, 5000, None, finish)

        def ask(self):
            self.call("GetState", None, self.on_state)

        def on_state(self, text):
            state = json.loads(text)
            phones = state.get("phones") or []
            if phones != self.phones:
                self.phones = phones
                self.on_link_change()
            if not phones:
                self.hide()
                self.set_link_view(None)
                return
            self.set_link_view({"on": (state.get("settings") or {}).get("link", True) is not False,
                                "connected": phones[0].get("state") == "device",
                                "name": phones[0].get("name") or "Phone"})
            self.phone_id = phones[0]["id"]
            self.call("GetPhoneStatus", GLib.Variant("(s)", (self.phone_id,)), self.on_status)

        def on_status(self, text):
            st = json.loads(text)
            try:
                if "/usr/lib/kite/phone" not in sys.path:
                    sys.path.insert(0, "/usr/lib/kite/phone")
                from kitephone import status
            except ImportError:
                self.hide()
                return
            link = st.get("link") or {}
            # only while the phone is connected (owner, 2026-12-08), and only
            # with a KiteOS Phone new enough to give the icons
            if not link.get("connected") or st.get("battery") is None or not hasattr(status, "wifi_icon"):
                self.hide()
                return
            self.name.set_text(st.get("name") or "Phone")
            self.link_line.set_text(status.link_words(link))
            self.wifi_icon.set_from_icon_name(status.wifi_icon(st), Gtk.IconSize.MENU)
            self.wifi_icon.set_tooltip_text("Wi-Fi %s" % st["wifi"] if st.get("wifi") else "No Wi-Fi")
            self.mobile_icon.set_from_icon_name(status.mobile_icon(st), Gtk.IconSize.MENU)
            self.mobile_icon.set_tooltip_text(st.get("mobile") or "")
            self.mobile_icon.set_visible(bool(st.get("mobile")))
            self.battery_icon.set_from_icon_name(status.battery_icon(st), Gtk.IconSize.MENU)
            self.battery_text.set_text("%d %%" % st["battery"])
            self.pill.show()
            self.show_media(st.get("media"))
            self.show()
            self.line.show()

        def show_media(self, media):
            if not media or not media.get("title"):
                self.media.hide()
                return
            self.media_title.set_text(media["title"])
            self.media_artist.set_text(" · ".join(x for x in (media.get("artist"), media.get("album")) if x))
            icon = os.path.expanduser("~/.local/share/kite/phone/icons/%s/%s.png"
                                      % (self.phone_id, media.get("package", "")))
            try:
                self.media_icon.set_from_surface(appicon.pictures().file_surface(
                    icon, 28, self.media_icon.get_scale_factor()))
            except (GLib.Error, TypeError):
                self.media_icon.set_from_icon_name("audio-x-generic-symbolic", Gtk.IconSize.MENU)
                self.media_icon.set_pixel_size(20)
            playing = bool(media.get("playing"))
            self.media_play.get_child().set_from_icon_name(
                "media-playback-pause-symbolic" if playing else "media-playback-start-symbolic", Gtk.IconSize.MENU)
            self.media_play.set_tooltip_text("Pause" if playing else "Play")
            self.media.show()

        def media_key(self, key):
            if self.proxy and self.phone_id:
                self.proxy.call("MediaKey", GLib.Variant("(ss)", (self.phone_id, key)),
                                Gio.DBusCallFlags.NO_AUTO_START, 10000, None,
                                lambda proxy, res: self.after_key(proxy, res))

        def after_key(self, proxy, res):
            try:
                proxy.call_finish(res)
            except GLib.Error:
                return
            # the agent reads the phone again a moment after the key
            GLib.timeout_add(1200, lambda: (self.ask(), False)[1])

        def on_click(self, *_a):
            try:
                from gi.repository import Gio as _Gio
                info = _Gio.DesktopAppInfo.new("org.kiteos.Phone.desktop")
                if info:
                    info.launch([], appscope.launch_context(info))
            except (GLib.Error, TypeError):
                pass
            return True

    # ------------------------------------------------------------ now playing
    class MediaCard(Gtk.Box):
        """Over quick settings while something plays or is paused (as
        Windows 11's): the player's icon and name, the cover, the title and
        the artist, previous / play-pause / next. Follows mpris.Players only
        while quick settings is open."""

        def __init__(self):
            super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            css(self, "kite-subcard", "media-card")
            self.set_no_show_all(True)
            self.players = mpris.Players(self.refresh)
            self.player = None
            self.art_uri = None
            self.art = None                     # the cover as a pixbuf, or None
            self.loading = None                 # Gio.Cancellable of the cover being read

            head = Gtk.Box(spacing=6)
            self.app_icon = image("audio-x-generic-symbolic", 16)
            self.app_label = label("", "media-app", xalign=0, ellipsize=Pango.EllipsizeMode.END,
                                   max_width_chars=1)
            head.pack_start(self.app_icon, False, False, 0)
            head.pack_start(self.app_label, True, True, 0)
            self.pack_start(head, False, False, 0)

            body = Gtk.Box(spacing=12)
            self.cover = Gtk.DrawingArea()
            self.cover.set_size_request(COVER, COVER)
            self.cover.set_valign(Gtk.Align.START)
            self.cover.connect("draw", self.on_draw)
            body.pack_start(self.cover, False, False, 0)
            column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            self.title = label("", "media-title", xalign=0, ellipsize=Pango.EllipsizeMode.END,
                               max_width_chars=1)
            self.artist = label("", "media-artist", xalign=0, ellipsize=Pango.EllipsizeMode.END,
                                max_width_chars=1)
            tips.when_cut(self.title, self.title)
            tips.when_cut(self.artist, self.artist)
            column.pack_start(self.title, False, False, 0)
            column.pack_start(self.artist, False, False, 0)
            buttons = Gtk.Box(spacing=4, valign=Gtk.Align.END, vexpand=True)
            self.previous = self.button("media-skip-backward-symbolic", "Previous", "Previous")
            self.play = self.button("media-playback-start-symbolic", "Play", "PlayPause")
            self.next = self.button("media-skip-forward-symbolic", "Next", "Next")
            for button in (self.previous, self.play, self.next):
                buttons.pack_start(button, False, False, 0)
            column.pack_start(buttons, True, True, 0)
            body.pack_start(column, True, True, 0)
            self.pack_start(body, False, False, 0)
            for child in self.get_children():
                child.show_all()

        def button(self, icon, tip, method):
            button = css(Gtk.Button(), "media-button")
            button.add(image(icon, 16))
            button.set_tooltip_text(tip)
            button.connect("clicked", lambda _b: self.players.command(method))
            return button

        def start(self):
            self.players.start()
            self.refresh()

        def stop(self):
            self.players.stop()
            self.set_cover(None)
            self.player = None
            self.hide()

        def refresh(self):
            player = self.players.current()
            self.player = player
            if player is None:
                self.hide()
                return
            name = player["identity"] or mpris.app_name(player["name"]).capitalize()
            self.app_label.set_text(name)
            self.set_app_icon(player)
            self.title.set_text(player["title"])
            self.artist.set_text(player["artist"])
            self.artist.set_visible(bool(player["artist"]))
            playing = player["status"] == "Playing"
            self.play.get_child().set_from_icon_name(
                "media-playback-pause-symbolic" if playing else "media-playback-start-symbolic", Gtk.IconSize.MENU)
            self.play.get_child().set_pixel_size(16)
            self.play.set_tooltip_text("Pause" if playing else "Play")
            self.play.set_sensitive(player["can_pause"] if playing else player["can_play"])
            self.previous.set_sensitive(player["can_previous"])
            self.next.set_sensitive(player["can_next"])
            self.set_cover(player["art"])
            self.show()

        def set_app_icon(self, player):
            gicon = None
            if player["desktop"]:
                try:
                    info = Gio.DesktopAppInfo.new(player["desktop"] + ".desktop")
                except TypeError:
                    info = None
                gicon = appicon.of(info)
            if gicon is not None:
                self.app_icon.set_from_gicon(gicon, Gtk.IconSize.MENU)
            else:
                guess = player["desktop"] or mpris.app_name(player["name"]).lower()
                theme = Gtk.IconTheme.get_default()
                self.app_icon.set_from_icon_name(guess if theme.has_icon(guess) else "audio-x-generic-symbolic",
                                                 Gtk.IconSize.MENU)
            self.app_icon.set_pixel_size(16)

        # ---- the cover ----
        def set_cover(self, uri):
            if uri == self.art_uri:
                return
            self.art_uri = uri
            self.art = None
            if self.loading is not None:
                self.loading.cancel()
                self.loading = None
            self.cover.queue_draw()
            if not uri or not uri.startswith(("file://", "http://", "https://")):
                return
            self.loading = Gio.Cancellable()
            Gio.File.new_for_uri(uri).load_contents_async(self.loading, self.on_cover, uri)

        def on_cover(self, gfile, result, uri):
            try:
                _ok, data, _etag = gfile.load_contents_finish(result)
            except GLib.Error:
                return                          # cancelled, or no such picture: the placeholder stays
            if uri != self.art_uri:
                return
            self.loading = None
            try:
                loader = GdkPixbuf.PixbufLoader()
                loader.write(data)
                loader.close()
                pixbuf = loader.get_pixbuf()
            except GLib.Error:
                return
            if pixbuf is None:
                return
            scale = self.get_scale_factor()
            side = COVER * scale
            ratio = max(side / pixbuf.get_width(), side / pixbuf.get_height())
            width = max(side, int(round(pixbuf.get_width() * ratio)))
            height = max(side, int(round(pixbuf.get_height() * ratio)))
            scaled = pixbuf.scale_simple(width, height, GdkPixbuf.InterpType.BILINEAR)
            self.art = scaled.new_subpixbuf((width - side) // 2, (height - side) // 2, side, side)
            self.cover.queue_draw()

        def on_draw(self, widget, cr):
            size = COVER
            radius = COVER / 8.0
            cr.new_sub_path()
            for x, y, start in ((size - radius, radius, -0.5), (size - radius, size - radius, 0.0),
                                (radius, size - radius, 0.5), (radius, radius, 1.0)):
                cr.arc(x, y, radius, start * 3.14159265, (start + 0.5) * 3.14159265)
            cr.close_path()
            cr.clip()
            if self.art is not None:
                scale = widget.get_scale_factor()
                cr.scale(1.0 / scale, 1.0 / scale)
                Gdk.cairo_set_source_pixbuf(cr, self.art, 0, 0)
                cr.paint()
                return False
            fg = widget.get_style_context().get_color(widget.get_state_flags())
            cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.08)
            cr.paint()
            scale = widget.get_scale_factor()
            info = Gtk.IconTheme.get_default().lookup_icon_for_scale("audio-x-generic-symbolic", 24, scale, 0)
            if info is not None:
                try:
                    pixbuf, _was = info.load_symbolic_for_context(widget.get_style_context())
                    cr.scale(1.0 / scale, 1.0 / scale)
                    Gdk.cairo_set_source_pixbuf(cr, pixbuf, (size * scale - pixbuf.get_width()) / 2.0,
                                                (size * scale - pixbuf.get_height()) / 2.0)
                    cr.paint_with_alpha(0.55)
                except GLib.Error:
                    pass
            return False

    # ------------------------------------------------------------ the card
    class Card(popup.Popup):
        name = "quick"

        def __init__(self, app):
            super().__init__(app)
            self.status = status()
            self.bluetooth = Bluetooth(self.refresh_bluetooth)
            self.busy = False
            self.brightness = None
            self.brightness_handler = 0
            self.power_monitor = None
            self.dnd_handler = 0
            self.power = PowerChoice()
            self.laid_out = None
            self.page = "main"
            self.vpns = []                      # vpn_list(), read while the card is open
            self.vpn_client = None
            self.vpn_handlers = []              # (object, handler id)
            try:
                gi.require_version("NM", "1.0")
                from gi.repository import NM
                self.NM = NM
            except (ImportError, ValueError):
                self.NM = None

        # ---- the card ----
        def build(self):
            # Two cards in one pop-up (as the calendar's): now playing, 12 px
            # gap, quick settings; they grow upwards from the bar.
            self.card.get_style_context().add_class("kite-stack")
            cards = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
            self.phone = PhoneCard()
            self.phone.on_link_change = self.on_phone_change
            self.media = MediaCard()
            cards.pack_start(self.media, False, False, 0)
            card = css(Body(orientation=Gtk.Orientation.VERTICAL), "kite-subcard", "quick-main")
            cards.pack_start(card, False, False, 0)
            self.cards_box, self.main_card = cards, card
            for part in (self.media, self.phone):       # they come and go: more or less room for the tiles
                part.connect("notify::visible", lambda *_a: self.is_open and GLib.idle_add(self.refit))
            self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.SLIDE_LEFT_RIGHT,
                                   transition_duration=SLIDE_MS, hhomogeneous=True, vhomogeneous=False,
                                   interpolate_size=True)
            card.pack_start(self.stack, False, False, 0)

            # Main page: tiles | line | sliders (the lines run the card's width).
            body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            # Pages of 3 x 3 tiles (owner, 2026-12-13: "paginated quick setting
            # into 3*3", the taskbar's card too), turning up and down ("make the
            # pagination vertical", as Windows 11's): a swipe up or down, the
            # wheel or a dot turns the page; the dots stand in a column at the
            # tiles' right edge; every page as tall as a full one.
            self.tiles = css(Gtk.Overlay(), "quick-tiles-holder")
            tiles_box = css(Gtk.Box(orientation=Gtk.Orientation.VERTICAL), "quick-tiles")
            self.tiles.add(tiles_box)
            self.tile_pages = Gtk.Stack(transition_type=Gtk.StackTransitionType.SLIDE_UP_DOWN,
                                        transition_duration=SLIDE_MS * 2, hhomogeneous=True, vhomogeneous=True)
            # Its own window (visible_window, see-through by shell.css): GTK 3
            # puts an input-only event box's window BELOW its children, so the
            # wheel over a tile never reached it (the calendar's month had the
            # same, 2026-12-07).
            pages_events = Gtk.EventBox()
            pages_events.set_visible_window(True)
            pages_events.get_style_context().add_class("quick-pages-events")
            pages_events.add_events(Gdk.EventMask.SCROLL_MASK | Gdk.EventMask.SMOOTH_SCROLL_MASK)
            pages_events.connect("scroll-event", self.on_tiles_scroll)
            pages_events.add(self.tile_pages)
            self.tile_pages_events = pages_events
            tiles_box.pack_start(pages_events, False, False, 0)
            self.tile_dots = css(Gtk.Box(orientation=Gtk.Orientation.VERTICAL,
                                         halign=Gtk.Align.END, valign=Gtk.Align.CENTER), "quick-dots")
            self.tile_dots.set_no_show_all(True)
            self.tiles.add_overlay(self.tile_dots)
            self.tiles.set_focus_chain([tiles_box, self.tile_dots])     # Tab: the tiles first
            self.tile_page = 0
            self.tile_scroll = 0.0
            self.page_size = TILE_PAGE              # landscape; every tile on one page in portrait (arrange)
            # A finger's swipe, as the calendar's month: watched in the capture
            # phase and never claimed, so a tile under the finger keeps its own
            # touch (a claim halfway lost to the tile's own); the page turns
            # when the finger lifts, and that touch is no tap on a tile.
            self.tile_swipe = Gtk.GestureDrag.new(pages_events)
            self.tile_swipe.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
            self.tile_swipe.connect("drag-begin", self.on_tiles_swipe_begin)
            self.tile_swipe.connect("drag-update", self.on_tiles_swipe_update)
            self.tile_swipe.connect("drag-end", self.on_tiles_swipe_end)
            self.tile_swipe.connect("cancel", lambda *_a: setattr(self, "tile_swiping", False))
            self.tile_swiping = False
            self.wifi = Tile("Wi-Fi", self.toggle_wifi, lambda: self.show_page("wifi"))
            self.bt = Tile("Bluetooth", self.toggle_bluetooth, lambda: self.show_page("bluetooth"))
            self.flight = Tile("Flight mode", self.toggle_flight)
            self.hotspot = Tile("Mobile hotspot", self.toggle_hotspot, lambda: self.show_page("hotspot"),
                                "Hotspot details")
            self.hotspot_viewing = False
            self.vpn = Tile("VPN", self.toggle_vpn, lambda: self.show_page("vpn"), "Choose a VPN")
            # Cast (kiteshell/castui.py), only with a Wi-Fi Direct device: a
            # click opens its page, or disconnects while casting
            self.cast_tile = Tile("Cast", self.toggle_cast, lambda: self.show_page("cast"), "Choose a display")
            self.dnd = Tile("Do not disturb", self.toggle_dnd)
            # KiteOS Phone's link (owner, 2026-12-08), only with a phone paired;
            # its › opens the Phone app
            self.phone_tile = Tile("Phone", self.toggle_phone, lambda: self.show_page("phones"), "Choose a phone")
            from . import osk
            self.osk = Tile(osk.TITLE, self.toggle_osk)       # On-screen keyboard
            self.osk.set_tooltip_text(osk.TOOLTIP)
            osk.listeners.append(self.on_tablet_change)       # Automatic (a keyboard attached or not, tablet mode) switches it by itself
            from . import tabletlayout
            # Desktop <-> Tablet; its › picks Desktop, Tablet or Auto (as Dark mode).
            self.layout_tile = Tile(tabletlayout.TITLE, self.toggle_layout, lambda: self.show_page("layout"),
                                    "Choose a layout")
            self.layout_tile.set_tooltip_text(tabletlayout.TOOLTIP)
            tabletlayout.listeners.append(self.on_tablet_change)
            from . import tablet
            self.rotation = Tile(tablet.TITLE, self.toggle_rotation)    # only with an accelerometer
            self.autobright = Tile("Auto brightness", self.toggle_autobright)    # only with a light sensor
            self.rotation.set_tooltip_text(tablet.TOOLTIP)
            self.rotation_listening = False
            from . import touchmode
            self.touchmode = Tile(touchmode.TITLE, self.toggle_touchmode)    # only with a touch screen
            self.touchmode.set_tooltip_text(touchmode.TOOLTIP)
            # Light <-> the last dark choice; its › picks light, dark or mixed.
            self.theme = Tile("Dark mode", self.toggle_theme, lambda: self.show_page("theme"), "Choose a mode")
            # Battery saver <-> the last other choice; its › picks one of the three.
            self.mode = Tile("Power mode", self.toggle_power, lambda: self.show_page("power"),
                             "Choose a power mode")
            body.pack_start(self.phone, False, False, 0)
            body.pack_start(self.phone.line, False, False, 0)
            body.pack_start(self.tiles, False, False, 0)
            self.tiles_line = css(Gtk.Box(), "quick-line")
            body.pack_start(self.tiles_line, False, False, 0)

            # One grid, icon | track | trailing button, so both tracks start
            # and end at the same x: the brightness line's trailing cell is
            # empty and as wide as the volume line's sound-output button.
            self.sliders = css(Gtk.Grid(column_spacing=8, row_spacing=12), "quick-sliders")
            sun = css(Gtk.Box(), "slider-icon")
            sun.pack_start(image("display-brightness-symbolic", GLYPH), True, True, 0)
            sun.set_tooltip_text("Brightness")
            self.bright = self.scale("Brightness", 1, 100, 2)
            self.bright.connect("value-changed", self.on_brightness)
            self.bright_row = SliderRow(self.sliders, 0, sun, self.bright, Gtk.Box())
            self.mute = css(Gtk.Button(), "slider-icon", "slider-button")
            self.mute_icon = image("audio-volume-high-symbolic", GLYPH)
            self.mute.add(self.mute_icon)
            self.mute.set_tooltip_text("Mute")
            self.mute.connect("clicked", self.on_mute)
            self.volume = self.scale("Volume", 0, 100, 2)
            self.volume.connect("value-changed", self.on_volume)
            # The sound output chooser, as Windows has it at the volume's end.
            self.output = css(Gtk.Button(), "slider-button", "output-button")
            out = Gtk.Box(spacing=2)
            out.pack_start(image("audio-speakers-symbolic", GLYPH), False, False, 0)
            out.pack_start(image("pan-end-symbolic", 12), False, False, 0)
            self.output.add(out)
            self.output.set_tooltip_text("Sound output")
            self.output.connect("clicked", lambda _b: self.show_page("output"))
            self.volume_row = SliderRow(self.sliders, 1, self.mute, self.volume, self.output)
            body.pack_start(self.sliders, False, False, 0)
            self.body = body
            self.stack.add_named(body, "main")

            self.wifi_page = WifiPage(self)
            self.bt_page = BluetoothPage(self)
            self.out_page = OutputPage(self)
            self.vpn_page = VpnPage(self)
            self.theme_page = ThemePage(self)
            self.stack.add_named(self.theme_page, "theme")
            self.layout_page = LayoutPage(self)
            self.stack.add_named(self.layout_page, "layout")
            self.power_page = PowerPage(self)
            self.stack.add_named(self.power_page, "power")
            self.stack.add_named(self.wifi_page, "wifi")
            self.stack.add_named(self.bt_page, "bluetooth")
            self.stack.add_named(self.vpn_page, "vpn")
            self.stack.add_named(self.out_page, "output")
            self.hotspot_page = HotspotPage(self)
            self.stack.add_named(self.hotspot_page, "hotspot")
            self.phones_page = PhonesPage(self)
            self.stack.add_named(self.phones_page, "phones")
            self.cast_page = CastPage(self)
            self.stack.add_named(self.cast_page, "cast")

            foot = css(Gtk.Box(spacing=0), "quick-foot")
            self.battery_box = Gtk.Box(spacing=4, valign=Gtk.Align.CENTER)
            self.battery_icon = image("battery-level-100-symbolic", FOOT_ICON)
            self.battery_label = label("", "quick-value", xalign=0, ellipsize=Pango.EllipsizeMode.END)
            self.battery_box.pack_start(self.battery_icon, False, False, 0)
            self.battery_box.pack_start(self.battery_label, True, True, 0)
            self.battery_box.show()
            # The battery line opens Settings > Battery, as on Windows.
            self.battery_button = css(Gtk.Button(valign=Gtk.Align.CENTER), "foot-button", "battery-button")
            self.battery_button.add(self.battery_box)
            self.battery_button.connect("clicked", lambda _b: self.launch(["kite-settings", "battery"]))
            for signal, name in (("enter-notify-event", "pointer"), ("leave-notify-event", None)):
                self.battery_button.connect(signal, self.on_battery_hover, name)
            self.battery_button.set_no_show_all(True)
            foot.pack_start(self.battery_button, False, False, 0)
            # packed from the right: Settings, Lock, Power from left to right
            for icon, tip, handler in (("system-shutdown-symbolic", "Power", self.on_power_menu),
                                       ("system-lock-screen-symbolic", "Lock", lambda _b: self.launch(["kite-lock"])),
                                       ("kite-shell-settings-symbolic", "Settings",
                                        lambda _b: self.launch(["kite-settings"]))):
                button = css(Gtk.Button(valign=Gtk.Align.CENTER), "foot-button")
                button.add(image(icon, FOOT_ICON))
                button.set_tooltip_text(tip)
                button.connect("clicked", handler)
                foot.pack_end(button, False, False, 0)
                if tip == "Power":
                    self.power_button = button
            card.pack_start(foot, False, False, 0)
            self.foot = foot

            self.menu = css(Gtk.Popover.new(self.power_button), "kite-popover")
            self.menu.set_position(Gtk.PositionType.TOP)
            rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            for icon, text, action in (
                    ("system-suspend-symbolic", "Sleep", lambda: run(["systemctl", "suspend"])),
                    ("system-reboot-symbolic", "Restart", lambda: run(["systemctl", "reboot"])),
                    ("system-shutdown-symbolic", "Shut down", lambda: run(["systemctl", "poweroff"])),
                    ("system-log-out-symbolic", "Sign out", sign_out)):
                item = css(Gtk.Button(), "menu-row")
                inner = Gtk.Box(spacing=10)
                inner.pack_start(image(icon), False, False, 0)
                inner.pack_start(Gtk.Label(label=text, xalign=0), True, True, 0)
                item.add(inner)
                item.connect("clicked", self.on_power_item, action)
                rows.pack_start(item, False, False, 0)
            rows.show_all()
            self.menu.add(rows)
            return cards

        @staticmethod
        def scale(name, low, high, step):
            scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, low, high, 1)
            scale.set_draw_value(False)
            scale.set_increments(step, step * 2)
            scale.set_hexpand(True)
            scale.get_accessible().set_name(name)
            return scale

        # ---- pages ----
        def show_page(self, name, animate=True):
            if name == self.page:
                return
            old = self.page
            self.page = name
            if old == "wifi":
                self.wifi_page.left()
            elif old == "bluetooth":
                self.bt_page.left()
            elif old == "output":
                self.out_page.left()
            elif old == "vpn":
                self.vpn_page.left()
            elif old == "theme":
                self.theme_page.left()
            elif old == "layout":
                self.layout_page.left()
            elif old == "power":
                self.power_page.left()
            elif old == "hotspot":
                self.hotspot_page.left()
            elif old == "phones":
                self.phones_page.left()
            elif old == "cast":
                self.cast_page.left()
            T = Gtk.StackTransitionType
            from . import motion
            how = motion.stack(T.SLIDE_LEFT if name != "main" else T.SLIDE_RIGHT) if animate else T.NONE
            self.stack.set_visible_child_full(name, how)
            if name == "wifi":
                self.wifi_page.entered()
            elif name == "bluetooth":
                self.bt_page.entered()
            elif name == "output":
                self.out_page.entered()
            elif name == "vpn":
                self.vpn_page.entered()
            elif name == "theme":
                self.theme_page.entered()
            elif name == "layout":
                self.layout_page.entered()
            elif name == "power":
                self.power_page.entered()
            elif name == "hotspot":
                self.hotspot_page.entered()
            elif name == "phones":
                self.phones_page.entered()
            elif name == "cast":
                self.cast_page.entered()
            else:
                self.refresh()
            self.fit_page()

        def on_key(self, window, event):
            if event.keyval == Gdk.KEY_Escape and self.page != "main":
                self.show_page("main")
                return True
            if event.keyval in (Gdk.KEY_Page_Up, Gdk.KEY_Page_Down) and self.page == "main":
                self.show_tile_page(self.tile_page + (1 if event.keyval == Gdk.KEY_Page_Down else -1))
                return True
            return popup.Popup.on_key(self, window, event)

        # ---- opening and closing ----
        def shown(self):
            self.show_page("main", animate=False)
            self.show_tile_page(0, animate=False)      # opens on the first page of tiles
            self.status.listen(self.refresh)
            if netcheck.words((self.status.network or {}).get("internet")):
                from . import netsignin
                netsignin.check(self.status.client)     # somebody looks: is it still so?
            self.bluetooth.start()
            self.watch_vpns()
            try:
                from . import media
                # The sound server may have restarted while nobody listened:
                # look again now, so the slider comes back (A1-24).
                media.volume()._usable()
            except Exception as e:
                print("kiteshell.quick: volume: %s" % e)
            try:
                self.brightness = media.brightness()
                self.brightness_handler = self.brightness.connect("changed", lambda *_a: self.refresh_sliders())
            except Exception:
                self.brightness = None
            if os.access(KITE_POWER, os.X_OK):
                # kite-power writes the file whenever the mode changes: from
                # here, Settings, or the charger (udev runs `kite-power apply`)
                try:
                    self.power_monitor = Gio.File.new_for_path(POWER_STATE).monitor_file(
                        Gio.FileMonitorFlags.NONE, None)
                    self.power_monitor.connect("changed", self.on_power_file)
                except GLib.Error:
                    self.power_monitor = None
            if self.app.lookup_action("do-not-disturb") is not None:
                self.dnd_handler = self.app.connect("action-state-changed::do-not-disturb",
                                                    lambda *_a: self.refresh_tiles())
            self.media.start()
            self.phone.start()
            from . import shellconf
            shellconf.watch(self.on_choices)
            self.view_hotspot(True)
            from . import castui
            castui.controller().listen(self.on_cast)
            self.refresh()

        def hidden(self):
            self.closed_page = self.page                   # (show_cast: a click that closed it)
            self.show_page("main", animate=False)          # closing resets the card
            self.media.stop()
            self.phone.stop()
            from . import shellconf
            shellconf.unwatch(self.on_choices)
            self.status.unlisten(self.refresh)
            from . import castui
            castui.controller().unlisten(self.on_cast)
            self.view_hotspot(False)
            self.bluetooth.stop()
            self.unwatch_vpns()
            if self.brightness is not None and self.brightness_handler:
                self.brightness.disconnect(self.brightness_handler)
            self.brightness = None
            self.brightness_handler = 0
            if self.power_monitor is not None:
                self.power_monitor.cancel()
                self.power_monitor = None
            if self.dnd_handler:
                self.app.disconnect(self.dnd_handler)
                self.dnd_handler = 0
            self.menu.popdown()

        # ---- showing what is ----
        def refresh(self):
            self.refresh_tiles()
            self.refresh_sliders()
            self.fit_tiles()
            battery = self.status.battery
            self.battery_button.set_visible(bool(battery))
            if battery:
                self.battery_icon.set_from_icon_name(battery["icon"], Gtk.IconSize.MENU)
                self.battery_label.set_text(battery["text"])
                self.battery_icon.show()
                self.battery_label.show()
            if self.page == "wifi":
                self.wifi_page.refresh_soon()
            elif self.page == "cast":
                self.cast_page.recheck()

        def refresh_bluetooth(self):
            self.refresh_tiles()
            if self.page == "bluetooth":
                self.bt_page.refresh()

        def dnd_state(self):
            """None when the shell has no do-not-disturb, else whether it is on."""
            if self.app.lookup_action("do-not-disturb") is None:
                return None
            state = self.app.get_action_state("do-not-disturb")
            return bool(state.unpack()) if state is not None and state.is_of_type(GLib.VariantType.new("b")) else False

        def mode_usable(self):
            return power_mode() is not None and os.access(KITE_POWER, os.X_OK)

        def refresh_tiles(self):
            wanted = []
            network = self.status.network
            if network and network["wifi"]:
                on = network["wifi_on"]
                text = network["detail"] if on and network["detail"] not in ("On", "Not connected") else "Wi-Fi"
                if on and network.get("ssid"):
                    text = netcheck.words(network.get("internet")) or text
                self.wifi.set(network["icon"] if on else "network-wireless-disabled-symbolic", text, on)
                wanted.append(self.wifi)
            bluetooth = self.bluetooth.state
            if bluetooth["adapters"]:
                on = bluetooth["powered"]
                text = ((bluetooth_detail(bluetooth) if bluetooth["connected"] else "Not connected")
                    if on else "Bluetooth")
                self.bt.set("bluetooth-active-symbolic" if on else "bluetooth-disabled-symbolic", text, on)
                wanted.append(self.bt)
            link = self.phone.link
            if link is not None:
                text = link["name"] if link["connected"] else ("Not connected" if link["on"] else "Phone")
                self.phone_tile.set("phone-symbolic", text, link["on"])
                self.phone_tile.set_tooltip_text("Phone link: %s" % ("on" if link["on"] else "off"))
                wanted.append(self.phone_tile)
            if self.has_radios(network, bluetooth):
                from . import flight
                on = flight.is_on()
                self.flight.set("airplane-mode-symbolic", "Flight mode", on)
                wanted.append(self.flight)
            hs = self.status.hotspot
            if hs is not None and self.is_open and not self.hotspot_viewing:
                self.view_hotspot(True)         # NetworkManager answered after the card opened
            if hs is not None and hs.available():
                from . import hotspot
                view = hs.view()
                self.hotspot.set("network-wireless-hotspot-symbolic", hotspot.tile_text(view),
                                 view["phase"] in (hotspot.ON, hotspot.STARTING))
                why = view["error"] or view["reason"]
                self.hotspot.set_tooltip_text(why or None)
                wanted.append(self.hotspot)
            if self.cast_available():
                from . import castui
                model = castui.controller().model
                icon, text, on = castui.tile_view(model)
                self.cast_tile.set(icon, text, on)
                self.cast_tile.set_tooltip_text(castui.tile_tip(model))
                wanted.append(self.cast_tile)
            vpn = vpn_state(self.vpns)
            if vpn is not None:
                icon = "network-vpn-acquiring-symbolic" if vpn["busy"] else "network-vpn-symbolic"
                self.vpn.set(icon, vpn["detail"], vpn["on"])
                wanted.append(self.vpn)
            dnd = self.dnd_state()
            if dnd is not None:
                self.dnd.set("notifications-disabled-symbolic" if dnd else "notifications-symbolic",
                             "Do not disturb", dnd)
                wanted.append(self.dnd)
            from . import osk
            self.osk.set(osk.ICON, osk.TITLE, osk.is_on())
            wanted.append(self.osk)
            from . import tabletlayout
            layout = tabletlayout.choice()
            self.layout_tile.set(tabletlayout.ICONS[layout], tabletlayout.label(layout), tabletlayout.active())
            wanted.append(self.layout_tile)
            from . import tablet
            if tablet.available():
                if not self.rotation_listening:
                    self.rotation_listening = True
                    tablet.listen(self.on_tablet_change)
                locked = tablet.locked()
                self.rotation.set("rotation-locked-symbolic" if locked else "rotation-allowed-symbolic",
                                  tablet.TITLE, locked)
                wanted.append(self.rotation)
            from . import touchmode
            if touchmode.available():
                self.touchmode.set(touchmode.ICON, touchmode.TITLE, touchmode.is_touchpad())
                wanted.append(self.touchmode)
            from . import autobright
            if autobright.available():
                self.autobright.set("kite-brightness-auto-symbolic", "Auto brightness", autobright.enabled())
                wanted.append(self.autobright)
            from . import thememode
            theme = thememode.current()
            self.theme.set(thememode.ICONS[theme], thememode.TILE_TEXT[theme], theme != "light")
            wanted.append(self.theme)
            if self.mode_usable():
                self.power.seen(self.power_in_force())     # what the click goes back to
                stop = self.power_shown()
                self.mode.set(stop_icon(stop), stop_name(stop), stop == SAVER)
                wanted.append(self.mode)
            if wanted != self.laid_out:
                self.laid_out = wanted
                self.lay_out_pages(wanted)
            self.tiles.set_visible(bool(wanted))
            self.tiles_line.set_visible(bool(wanted))

        def fit_room(self):
            super().fit_room()
            self.refit()

        def refit(self):
            if self.is_open and self.page == "main":
                self.fit_tiles()
            elif self.is_open:
                self.fit_page()

        def fit_page(self):
            page = self.stack.get_visible_child()       # (none before the card has been shown once)
            if page is not None and self.page != "main":
                page.fit_list()
            return False

        def free_room(self):
            """The height quick settings may fill: what the card has, less Now playing."""
            room = (getattr(self, "shade_room", 0) if self.shade else self.room) or 600
            if self.media.get_visible():
                room -= self.media.get_preferred_height()[1] + self.cards_box.get_spacing()
            return room

        def fit_tiles(self):
            """Fewer rows of tiles a page where three would push the sliders and
            the strip under them off a small screen (720 px at 150 %)."""
            rows = self.page_size // TILE_COLUMNS
            pages = self.tile_pages.get_children()
            if not rows or not pages or self.shade:
                return
            row = (self.tile_pages.get_preferred_height()[1] + 12) / min(rows, -(-len(self.laid_out) // TILE_COLUMNS))
            over = self.body.get_preferred_height()[1] + self.foot.get_preferred_height()[1] + 2 - self.free_room()
            want = tile_rows(rows, row, over)
            if want != rows:
                self.page_size = want * TILE_COLUMNS
                self.lay_out_pages(self.laid_out)

        # ---- the tiles' pages ----
        def lay_out_pages(self, wanted):
            """WANTED tiles on pages of TILE_PAGE (tile_pages), with a dot
            a page when there is more than one."""
            for page in self.tile_pages.get_children():
                for child in page.get_children():
                    page.remove(child)                  # the tiles live on; only the pages go
                self.tile_pages.remove(page)
                page.destroy()
            for dot in self.tile_dots.get_children():
                dot.destroy()
            chunks = tile_pages(wanted, self.page_size)
            for n, chunk in enumerate(chunks):
                grid = Gtk.Grid(column_spacing=12, row_spacing=12, column_homogeneous=True)
                grid.set_valign(Gtk.Align.START)
                for i, tile in enumerate(chunk):
                    grid.attach(tile, i % TILE_COLUMNS, i // TILE_COLUMNS, 1, 1)
                    tile.show_all()
                # three columns always: a lone tile sits in the first
                for i in range(len(chunk), TILE_COLUMNS):
                    filler = Gtk.Box()
                    grid.attach(filler, i, 0, 1, 1)
                    filler.show()
                grid.show()
                self.tile_pages.add_named(grid, "page%d" % n)
                dot = css(Gtk.Button(), "quick-dot")
                dot.add(css(Gtk.Box(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER), "mark"))
                dot.set_tooltip_text("Page %d" % (n + 1))
                dot.connect("clicked", lambda _b, k=n: self.show_tile_page(k))
                self.tile_dots.pack_start(dot, False, False, 0)
                dot.show_all()
            self.tile_dots.set_visible(len(chunks) > 1)
            self.show_tile_page(min(self.tile_page, max(0, len(chunks) - 1)), animate=False)

        def show_tile_page(self, n, animate=True):
            pages = self.tile_pages.get_children()
            if not pages:
                return
            n = max(0, min(int(n), len(pages) - 1))
            self.tile_page = n
            if not animate:
                kind = self.tile_pages.get_transition_type()
                self.tile_pages.set_transition_type(Gtk.StackTransitionType.NONE)
            self.tile_pages.set_visible_child(pages[n])
            if not animate:
                self.tile_pages.set_transition_type(kind)
            for i, dot in enumerate(self.tile_dots.get_children()):
                ctx = dot.get_style_context()
                (ctx.add_class if i == n else ctx.remove_class)("current")

        def on_tiles_swipe_begin(self, _gesture, _x, _y):
            self.tile_swiping = False
            set_tiles_swiped(False)

        def on_tiles_swipe_update(self, gesture, dx, dy):
            if not self.tile_swiping and swipe_started(dx, dy) and len(self.tile_pages.get_children()) > 1:
                self.tile_swiping = True
                set_tiles_swiped(True)                  # no tile tap from this touch

        def on_tiles_swipe_end(self, _gesture, _dx, dy):
            if self.tile_swiping:
                self.tile_swiping = False
                step = page_step(dy)
                if step:
                    self.show_tile_page(self.tile_page + step)
                GLib.idle_add(lambda: set_tiles_swiped(False))    # after the tile's own release

        def on_tiles_scroll(self, _widget, event):
            """The wheel or two fingers on a touchpad: a page a notch or a gesture."""
            if len(self.tile_pages.get_children()) < 2:
                return False
            step = 0
            if event.direction == Gdk.ScrollDirection.DOWN:
                step = 1
            elif event.direction == Gdk.ScrollDirection.UP:
                step = -1
            elif event.direction == Gdk.ScrollDirection.SMOOTH:
                ok, sx, sy = event.get_scroll_deltas()
                self.tile_scroll += sy if ok else 0.0
                if abs(self.tile_scroll) >= 1.0:
                    step = 1 if self.tile_scroll > 0 else -1
                    self.tile_scroll = 0.0
                if event.is_scroll_stop_event():
                    self.tile_scroll = 0.0
            if step:
                self.show_tile_page(self.tile_page + step)
            return True

        def refresh_sliders(self):
            self.busy = True
            volume = self.status.volume
            self.volume_row.set_visible(bool(volume))
            if volume:
                self.mute_icon.set_from_icon_name(volume["icon"], Gtk.IconSize.MENU)
                self.mute.set_tooltip_text("Unmute" if volume["muted"] else "Mute")
                self.volume.set_value(volume["percent"])
            level = self.brightness
            usable = bool(level is not None and level.available)
            self.bright_row.set_visible(usable)
            if usable:
                self.bright.set_value(level.percent)
            self.sliders.set_visible(bool(volume) or usable)
            self.busy = False

        # ---- doing ----
        def launch(self, argv):
            self.close()
            run(argv)

        def launch_app(self, desktop_id):
            """Start an app by its .desktop file, as Start does."""
            self.close()
            try:
                info = Gio.DesktopAppInfo.new(desktop_id)
                if info:
                    info.launch([], appscope.launch_context(info))
                else:
                    print("kiteshell.quick: no %s" % desktop_id)
            except (GLib.Error, TypeError) as e:
                print("kiteshell.quick: %s" % e)

        def toggle_wifi(self):
            network = self.status.network
            client = self.status.client
            if network and not network["wifi_on"] and client is not None and not client.wireless_hardware_get_enabled():
                self.say("Wi-Fi is switched off at the computer", "Press the key with the aeroplane or the aerial on it, or use the computer's switch.")
            elif network:
                self.status.set_wifi(not network["wifi_on"])

        # ---- the mobile hotspot (kiteshell.hotspot; the Controller is Status's) ----
        def view_hotspot(self, on):
            """While the card is open: follow the hotspot and count its devices."""
            hs = self.status.hotspot
            if hs is None or on == self.hotspot_viewing:
                return
            self.hotspot_viewing = on
            if on:
                hs.listen(self.on_hotspot)
                hs.add_viewer()
            else:
                hs.unlisten(self.on_hotspot)
                hs.remove_viewer()

        def on_hotspot(self):
            if not self.is_open:
                return
            hs = self.status.hotspot
            if hs is not None and hs.view()["ask"] and self.page != "hotspot":
                self.show_page("hotspot")       # the question is asked there
            self.refresh_tiles()
            if self.page == "hotspot":
                self.hotspot_page.refresh()

        def toggle_hotspot(self):
            hs = self.status.hotspot
            if hs is None:
                return
            from . import hotspot
            view = hs.view()
            if view["phase"] == hotspot.OFF and view["reason"]:
                self.show_page("hotspot")       # says why it cannot start
                return
            hs.toggle()

        # ---- VPN (NetworkManager; listened to only while the card is open) ----
        def watch_vpns(self):
            client = self.status.client
            if client is None or self.vpn_client is client:
                return
            self.unwatch_vpns()
            self.vpn_client = client
            for signal in ("connection-added", "connection-removed", "notify::active-connections"):
                self.vpn_handlers.append((client, client.connect(signal, lambda *_a: self.vpns_changed())))
            self.read_vpns()

        def unwatch_vpns(self):
            for obj, handler in self.vpn_handlers:
                try:
                    obj.handler_disconnect(handler)
                except TypeError:
                    pass
            self.vpn_handlers = []
            self.vpn_client = None
            self.vpns = []

        def vpns_changed(self):
            self.read_vpns()
            self.refresh_tiles()
            if self.page == "vpn":
                self.vpn_page.refresh()

        def read_vpns(self):
            NM = self.NM
            client = self.vpn_client
            if NM is None or client is None or not client.get_nm_running():
                self.vpns = []
                return
            # The active ones say "connecting" -> "connected" on their own
            # objects: follow those too (dropped and made again each read).
            keep = [(o, h) for o, h in self.vpn_handlers if o is client]
            for obj, handler in self.vpn_handlers:
                if obj is not client:
                    obj.handler_disconnect(handler)
            self.vpn_handlers = keep
            states = {}
            for active in client.get_active_connections() or []:
                if active.get_connection_type() not in VPN_TYPES:
                    continue
                state = active.get_state()
                if state == NM.ActiveConnectionState.ACTIVATED:
                    states[active.get_uuid()] = VPN_ON
                elif state == NM.ActiveConnectionState.ACTIVATING:
                    states[active.get_uuid()] = VPN_BUSY
                self.vpn_handlers.append((active, active.connect("notify::state",
                                                                 lambda *_a: self.vpns_changed())))
            conns = []
            for conn in client.get_connections() or []:
                setting = conn.get_setting_connection()
                conns.append({"uuid": conn.get_uuid(), "name": conn.get_id(), "type": conn.get_connection_type(),
                              "timestamp": setting.get_timestamp() if setting is not None else 0,
                              "state": states.get(conn.get_uuid(), VPN_OFF)})
            self.vpns = vpn_list(conns)

        def toggle_vpn(self):
            state = vpn_state(self.vpns)
            if state is not None and state["target"]:
                self.vpn_switch(state["target"], state["action"] == "connect",
                                lambda error: error and self.say("The VPN did not connect", error))

        def say(self, title, text):
            """What went wrong with a tile: the tile itself has no room for it, and the card may be closed by now."""
            note = Gio.Notification.new(title)
            note.set_category("x-kite.answer")
            note.set_body(text)
            self.app.send_notification("quick-settings", note)

        def follow_vpn(self, active):
            """NetworkManager has begun; whether it gets anywhere shows later."""
            NM = self.NM

            def changed(connection, state, reason):
                if state == NM.ActiveConnectionState.ACTIVATED or state == NM.ActiveConnectionState.DEACTIVATED:
                    connection.disconnect(handler)
                if state == NM.ActiveConnectionState.DEACTIVATED and reason != NM.ActiveConnectionStateReason.USER_DISCONNECTED:
                    words = {NM.ActiveConnectionStateReason.LOGIN_FAILED: "The name or the password was refused.",
                             NM.ActiveConnectionStateReason.NO_SECRETS: "It needs a password: connect it in Settings > VPN.",
                             NM.ActiveConnectionStateReason.CONNECT_TIMEOUT: "The server did not answer."}
                    self.say("The VPN did not connect", words.get(reason, "Settings > VPN has its details."))
            handler = active.connect("state-changed", changed)

        def vpn_switch(self, uuid, on, done=None):
            """Connect (ON) or disconnect the VPN UUID; DONE(error text or
            None) once NetworkManager has answered."""
            client = self.vpn_client or self.status.client

            def finish(result, how):
                error = None
                try:
                    active = how(result)
                    if on and active is not None and hasattr(active, "get_state_flags"):
                        self.follow_vpn(active)
                except GLib.Error as e:
                    error = e.message
                    print("kiteshell.quick: VPN: %s" % error)
                if done is not None:
                    done(error)

            if client is None:
                return
            try:
                if on:
                    conn = client.get_connection_by_uuid(uuid)
                    if conn is not None:
                        client.activate_connection_async(conn, None, None, None,
                                                         lambda c, r: finish(r, c.activate_connection_finish))
                else:
                    for active in client.get_active_connections() or []:
                        if active.get_uuid() == uuid:
                            client.deactivate_connection_async(
                                active, None, lambda c, r: finish(r, c.deactivate_connection_finish))
            except (GLib.Error, TypeError) as e:
                if done is not None:
                    done(str(e))

        # ---- Cast (kiteshell/castui.py; the engine runs only while its page is open or a cast is on) ----
        def p2p_present(self):
            client = self.status.client
            if self.NM is None or client is None or not client.get_nm_running():
                return False
            from . import castui
            return bool(castui.p2p_devices(client.get_devices(), self.NM))

        def cast_available(self):
            """The tile: only where NetworkManager has a Wi-Fi Direct device
            (or while a cast is on, so it can always be stopped here)."""
            from . import castui
            return self.p2p_present() or castui.controller().model.busy

        def cast_precheck(self):
            """Why the page cannot cast, as NetworkManager shows it (None: ask the engine)."""
            from . import castui
            client = self.status.client
            network = self.status.network
            running = bool(client is not None and client.get_nm_running())
            return castui.p2p_reason(running, bool(network and network["wifi"]), self.p2p_present(),
                                     bool(network and network["wifi_on"]))

        def on_cast(self):
            if self.is_open:
                self.refresh_tiles()

        def toggle_cast(self):
            from . import castui
            cast = castui.controller()
            if cast.model.busy:
                cast.disconnect()
            else:
                self.show_page("cast")

        @staticmethod
        def has_radios(network, bluetooth):
            """A Flight mode tile only where there is a radio to switch off."""
            from . import flight
            return bool((network and network["wifi"]) or bluetooth["adapters"] or flight.has_radios())

        def toggle_flight(self):
            from . import flight
            flight.switch("toggle")

        def on_choices(self, keys):
            if ("flight_mode" in keys or "theme_mode" in keys or "osk" in keys or "osk_auto" in keys
                    or "auto_brightness" in keys or "touch_mode" in keys or "layout" in keys) and self.is_open:
                self.refresh_tiles()
            if "theme_mode" in keys and self.is_open and self.page == "theme":
                self.theme_page.refresh()
            if "layout" in keys and self.is_open and self.page == "layout":
                self.layout_page.refresh()

        def toggle_theme(self):
            from . import thememode
            thememode.switch("toggle")

        def toggle_osk(self):
            from . import osk
            osk.switch("toggle")

        def arrange(self, shade, portrait):
            """The shade (the tablet layout), and the card a click on the
            status bar drops down, put the sliders above the tiles and Now
            playing under the card, as on Android; the taskbar's card keeps
            Windows 11's order (Now playing above, tiles first)."""
            # Every tile at once in portrait, where the card is wide (owner,
            # 2026-12-13: "disable pagination ... in potrait"); pages of 3 x 3
            # in landscape, the taskbar's card too.
            size = 0 if (portrait or screen_is_portrait()) else TILE_PAGE
            if size != self.page_size:
                self.page_size = size
                self.laid_out = None                    # laid out again by the next refresh
            body = self.body
            if shade or getattr(self, "from_top", False):     # the shade, or dropped from the status bar
                order = [self.phone, self.phone.line, self.sliders, self.tiles_line, self.tiles]
                self.cards_box.reorder_child(self.media, 1)
            else:
                order = [self.phone, self.phone.line, self.tiles, self.tiles_line, self.sliders]
                self.cards_box.reorder_child(self.media, 0)
            for i, child in enumerate(order):
                body.reorder_child(child, i)

        def shade_own_swipes(self):
            """In the shade a swipe up over the tiles turns their page (when
            there is more than one) instead of lifting the shade away."""
            return [self.tile_pages_events] if len(self.tile_pages.get_children()) > 1 else []

        def toggle_layout(self):
            from . import tabletlayout
            tabletlayout.toggle()

        def toggle_touchmode(self):
            from . import touchmode
            touchmode.switch()

        def toggle_autobright(self):
            from . import autobright
            autobright.toggle()

        def toggle_rotation(self):
            from . import tablet
            tablet.toggle()

        def on_tablet_change(self):
            """Tablet mode came or went, or the lock changed: the Keyboard and
            Rotation lock tiles show what is in force now."""
            if self.is_open:
                self.refresh_tiles()

        def toggle_bluetooth(self):
            self.bluetooth.set_powered(not self.bluetooth.state["powered"])

        def on_phone_change(self):
            self.refresh_tiles()
            if self.page == "phones":
                self.phones_page.refresh()

        def toggle_phone(self):
            if self.phone.link is not None:
                self.phone.switch_link(not self.phone.link["on"])

        def toggle_dnd(self):
            if self.app.lookup_action("do-not-disturb") is None:
                return
            if self.app.get_action_parameter_type("do-not-disturb") is None:
                self.app.activate_action("do-not-disturb", None)        # it toggles itself
            else:
                self.app.change_action_state("do-not-disturb", GLib.Variant("b", not self.dnd_state()))
            self.refresh_tiles()

        def on_mute(self, _button):
            if self.status.level is not None:
                self.status.level.toggle_mute()

        def on_volume(self, scale):
            if not self.busy and self.status.level is not None:
                value = int(round(scale.get_value()))
                if not self.status.volume or value != self.status.volume["percent"]:
                    self.status.level.set_percent(value)

        def on_brightness(self, scale):
            if not self.busy and self.brightness is not None:
                value = int(round(scale.get_value()))
                if value != self.brightness.percent:
                    self.brightness.set_percent(value)

        # ---- the power mode (PowerChoice: one kite-power at a time, no click lost) ----
        def power_in_force(self):
            return mode_stop(power_mode())

        def power_shown(self):
            return self.power.shown(self.power_in_force())

        def toggle_power(self):
            self.run_power(self.power.toggle(self.power_in_force()))

        def choose_power(self, stop):
            self.run_power(self.power.choose(stop, self.power_in_force()))

        def show_power(self):
            if not self.is_open:
                return
            self.refresh_tiles()
            if self.page == "power":
                self.power_page.refresh()

        def on_power_file(self, _monitor, _file, _other, event):
            # kite-power truncates and writes the file: read it once it is
            # whole, not at the first CHANGED (it may still be empty then)
            if event in (Gio.FileMonitorEvent.CHANGES_DONE_HINT, Gio.FileMonitorEvent.CREATED,
                         Gio.FileMonitorEvent.DELETED):
                self.show_power()

        def run_power(self, stop):
            """pkexec kite-power for STOP (None: nothing to run now); the tile
            and chooser show the choice at once either way."""
            if stop is not None:
                try:
                    process = Gio.Subprocess.new(["pkexec", KITE_POWER, WANT[stop]],
                                                 Gio.SubprocessFlags.STDOUT_SILENCE
                                                 | Gio.SubprocessFlags.STDERR_SILENCE)
                    process.wait_async(None, self.on_power_done)
                except GLib.Error as e:
                    print("kiteshell.quick: power mode: %s" % e.message)
                    self.run_power(self.power.finished(self.power_in_force()))
            self.show_power()

        def on_power_done(self, process, result):
            asked = self.power.running
            try:
                process.wait_finish(result)
            except GLib.Error:
                pass
            if process.get_if_exited() and process.get_exit_status() not in (0, 126) and asked != self.power_in_force():     # (126: closed)
                self.say("The power mode did not change", "The computer refused it. Settings > Troubleshoot > System log says more.")
            # a choice made meanwhile runs now, even with the card closed
            self.run_power(self.power.finished(self.power_in_force()))

        def on_battery_hover(self, button, _event, name):
            """A pointing hand over the battery line (it is a link to Settings)."""
            surface = button.get_toplevel().get_window()
            if surface is not None:
                surface.set_cursor(Gdk.Cursor.new_from_name(button.get_display(), name) if name else None)
            return False

        def on_power_menu(self, _button):
            self.menu.popup()

        def on_power_item(self, _button, action):
            self.menu.popdown()
            self.close(animate=False)
            action()

    return Card(app)


def card(app):
    global _card
    if _card is None:
        _card = _make_card(app)
    return _card


def toggle(app, anchor=None):
    """Open or close quick settings (by its button when the panel is there)."""
    if anchor is None:
        panel = getattr(app, "parts", {}).get("panel")
        anchor = getattr(panel, "quick_button", None)
    card(app).toggle(anchor)


def show_cast(app):
    """Quick settings on the Cast page (Super+K, the tray's cast sign);
    closed when it shows that page already."""
    from . import popup
    c = card(app)
    if c.is_open and c.page == "cast":
        c.close()
        return
    if popup._closed_by_press is c and getattr(c, "closed_page", None) == "cast":
        return                                  # the press on the bar (the sign) just closed it
    was_open = c.is_open
    if not was_open:
        panel = getattr(app, "parts", {}).get("panel")
        c.open(getattr(panel, "quick_button", None))
    c.show_page("cast", animate=was_open)


def start(app):
    """Run alone (python3 -m kiteshell.quick): just the card."""
    toggle(app)
    return card(app)


if __name__ == "__main__":
    import sys
    from kiteshell import app as _app
    sys.exit(_app.run_alone("quick"))
