"""The mobile hotspot: this computer's internet shared over Wi-Fi, as
Windows 11's Mobile hotspot. Quick settings (a tile and a page) and
Settings > Network both drive it through `Controller`; the state is
NetworkManager's, so the two always agree.

Where the internet comes from, and so how the hotspot runs (plan()):

    Wi-Fi, on a card that can be a client and an access point at once
    (`iw phy` lists a combination with "managed" and "AP", as Intel's
    AX200/AX201 do: "#{ managed } <= 1, #{ AP, ... } <= 1, #channels <= 1")
        "share": a second interface, kiteap0, is made on the same card
        (kite-hotspot through pkexec, polkit org.kiteos.hotspot) and the
        hotspot runs on it, on the SAME channel and band as the Wi-Fi
        connection, which stays connected. kiteap0 is taken away again
        when the hotspot stops; one left behind by a crash goes when the
        shell starts or the hotspot next starts.
    a cable, a phone by USB, mobile broadband (and no shareable Wi-Fi)
        "own": the Wi-Fi card itself becomes the hotspot. If it was
        connected to a network, that connection is left, and the person is
        told so and asked before (never cut silently).
    Wi-Fi on a card that cannot do both, and nothing else
        it cannot start, and says why.

The hotspot is a NetworkManager connection named "KiteOS hotspot" (mode
"ap", WPA2 Personal, IPv4 shared: NAT and DHCP for the devices that join;
autoconnect off, so it never starts by itself). KiteOS 2.1.0's Settings
called it "Hotspot": that one is taken over and renamed the first time it
starts, with its name and password as they were. The band chosen in
Settings is kept in the connection's user data (kiteos.hotspot.band); the
band and channel it runs on are set at each start. 2.4 GHz unless 5 GHz is
chosen and the card's country rules allow an access point there.

NetworkManager's shared mode hands out addresses with dnsmasq (package
dnsmasq-base, a dependency of kite-shell since 2.1.1; without it no
hotspot, of either kind, gives a phone an address).

Not proven on a device yet (2026-12-07): NetworkManager hands kiteap0 to
wpa_supplicant, which starts every interface it is given as a client
first; on a card that allows one client interface ("#{ managed } <= 1")
that may be refused while the Wi-Fi connection runs. The hotspot then
says "The Wi-Fi card would not run a hotspot beside its Wi-Fi connection"
after START_SECONDS and kiteap0 goes again; the Wi-Fi connection is not
touched. `journalctl -b -u wpa_supplicant | grep kiteap0` tells.

Connected devices are counted while the hotspot is on AND someone looks
(quick settings open, the Settings page on screen): `iw dev X station dump`
once, then `iw event` says when a phone joins or leaves. Nothing polls.

Costs: nothing while it is off (the shell's Controller only waits for
NetworkManager's "active connections changed" signal). While it is on the
Wi-Fi card sends a network all the time: that costs battery (about what a
busy Wi-Fi connection does; only the device can tell how much) and is why
it is off by default and never starts by itself.
"""
import os
import re
import secrets

AP_IFACE = "kiteap0"
CONN_ID = "KiteOS hotspot"
OLD_IDS = ("Hotspot",)                  # Settings in KiteOS 2.1.0
BAND_KEY = "kiteos.hotspot.band"        # NM user data: the band chosen in Settings
HELPER = os.environ.get("KITE_HOTSPOT_HELPER", "/usr/lib/kite/kite-hotspot")
PKEXEC = os.environ.get("KITE_PKEXEC", "pkexec")
IW = os.environ.get("KITE_IW", "/usr/sbin/iw")
SYS_NET = os.environ.get("KITE_SYS_NET", "/sys/class/net")
START_SECONDS = 25                      # the longest a start may take
PASSWORD_LETTERS = "abcdefghjkmnpqrstuvwxyz23456789"   # no 0/O, 1/l/i: read aloud and typed on a phone
BANDS = (("bg", "2.4 GHz (reaches further)"), ("a", "5 GHz (faster, nearby)"))

OFF, STARTING, ON, STOPPING = "off", "starting", "on", "stopping"


# ---------------------------------------------------------------- data

def default_name(hostname=None):
    """The network name a new hotspot gets: the computer's name, as
    Windows does, cut to the 32 bytes Wi-Fi allows."""
    name = (hostname if hostname is not None else _hostname()).strip() or "KiteOS"
    name = re.sub(r"\s+", " ", name)
    while len(name.encode("utf-8")) > 32:
        name = name[:-1]
    return name


def _hostname():
    try:
        return os.uname().nodename.split(".")[0]
    except OSError:
        return "KiteOS"


def new_password(length=12):
    """A password for a new hotspot: 12 lower-case letters and digits that
    cannot be mistaken for one another (31 signs: about 59 bits, more than
    a WPA2 password needs against guessing, and easy to type on a phone)."""
    return "".join(secrets.choice(PASSWORD_LETTERS) for _ in range(max(8, length)))


def band_words(band):
    return {"bg": "2.4 GHz", "a": "5 GHz"}.get(band or "", "2.4 GHz")


def freq_band(mhz):
    """"bg" (2.4 GHz), "a" (5 GHz), "6" (6 GHz: no hotspot there) or None."""
    mhz = int(mhz or 0)
    if 2400 <= mhz < 2500:
        return "bg"
    if 4900 <= mhz < 5900:
        return "a"
    if 5925 <= mhz < 7200:
        return "6"
    return None


def freq_channel(mhz):
    mhz = int(mhz or 0)
    if mhz == 2484:
        return 14
    if 2407 < mhz < 2484:
        return (mhz - 2407) // 5
    if 4900 <= mhz < 5900:
        return (mhz - 5000) // 5
    if 5950 <= mhz < 7200:
        return (mhz - 5950) // 5
    return 0


def parse_phy(text):
    """`iw phy NAME info` (or `iw list` for one card): {"modes": {"managed",
    "AP", ...}, "combos": [{"groups": [({"managed"}, 1), ...], "total": 3,
    "channels": 1}], "freqs": {2412: {"channel": 1, "disabled", "no_ir",
    "radar"}}}."""
    info = {"modes": set(), "combos": [], "freqs": {}}
    section = None
    combo = ""
    lines = (text or "").splitlines()

    def finish(combo_text):
        if not combo_text:
            return
        groups = [({t.strip() for t in kinds.split(",") if t.strip()}, int(n))
                  for kinds, n in re.findall(r"#\{\s*([^}]*)\}\s*<=\s*(\d+)", combo_text)]
        total = re.search(r"total\s*<=\s*(\d+)", combo_text)
        chans = re.search(r"#channels\s*<=\s*(\d+)", combo_text)
        info["combos"].append({"groups": groups, "total": int(total.group(1)) if total else 1,
                               "channels": int(chans.group(1)) if chans else 1})

    for raw in lines:
        line = raw.strip()
        indent = len(raw) - len(raw.lstrip("\t "))
        if line.endswith(":") and not line.startswith("*"):
            if section == "combos":
                finish(combo)
                combo = ""
            low = line.lower()
            if low.startswith("supported interface modes"):
                section = "modes"
            elif low.startswith("valid interface combinations"):
                section = "combos"
            elif low.startswith("frequencies"):
                section = "freqs"
            else:
                section = None
            continue
        if section == "modes":
            if line.startswith("* "):
                info["modes"].add(line[2:].strip())
            else:
                section = None
        elif section == "combos":
            if line.startswith("* "):
                finish(combo)
                combo = line[2:]
            elif combo and indent >= 2 and line:
                combo += " " + line
            else:
                finish(combo)
                combo = ""
                section = None
        elif section == "freqs":
            m = re.match(r"\*\s+(\d+)(?:\.\d+)?\s+MHz\s+\[(\d+)\]\s*(.*)$", line)
            if m:
                rest = m.group(3).lower()
                info["freqs"][int(m.group(1))] = {
                    "channel": int(m.group(2)), "disabled": "disabled" in rest,
                    "no_ir": "no ir" in rest or "passive scan" in rest or "no ibss" in rest,
                    "radar": "radar" in rest}
            elif not line.startswith("*"):
                section = None
    if section == "combos":
        finish(combo)
    return info


def can_share(info):
    """Whether the card can stay a Wi-Fi client while it is an access point:
    one interface combination with room for one of each."""
    if not info or "AP" not in info["modes"] or "managed" not in info["modes"]:
        return False
    for combo in info["combos"]:
        if combo["total"] < 2:
            continue
        managed = [n for kinds, n in combo["groups"] if "managed" in kinds]
        ap = [n for kinds, n in combo["groups"] if "AP" in kinds]
        if not managed or not ap:
            continue
        both = [n for kinds, n in combo["groups"] if "managed" in kinds and "AP" in kinds]
        separate = any("managed" in a and "AP" not in a for a, _n in combo["groups"]) and \
            any("AP" in b and "managed" not in b for b, _n in combo["groups"])
        if separate or (both and max(both) >= 2):
            return True
    return False


def channel_trouble(info, mhz):
    """Why an access point may not start on MHZ here: "disabled", "radar"
    (country rules ask to listen for radar first: not for a hotspot),
    "no-ir" (only after hearing another network there: the card may still
    allow it beside its own Wi-Fi connection on that channel) or ""."""
    freq = (info or {}).get("freqs", {}).get(int(mhz or 0))
    if not freq:
        return ""
    if freq["disabled"]:
        return "disabled"
    if freq["radar"]:
        return "radar"
    if freq["no_ir"]:
        return "no-ir"
    return ""


def ap_channels(info, band):
    """The channels of BAND where this card may start an access point on its
    own (none of disabled, radar, no-IR)."""
    out = []
    for mhz, freq in sorted((info or {}).get("freqs", {}).items()):
        if freq_band(mhz) == band and not (freq["disabled"] or freq["radar"] or freq["no_ir"]):
            out.append(freq["channel"])
    return out


def ap_bands(info):
    """The bands a hotspot of its own may use here, 2.4 GHz first. Without
    the card's facts: 2.4 GHz only."""
    if not info or not info.get("freqs"):
        return ["bg"]
    return [b for b in ("bg", "a") if ap_channels(info, b)] or ["bg"]


def pick_channel(info, band):
    """(band, channel) for a hotspot of its own: BAND if it can, else
    2.4 GHz; 6 (then 1, 11) on 2.4 GHz, the first allowed one on 5 GHz;
    channel 0 (NetworkManager chooses) without the card's facts."""
    if band not in ap_bands(info):
        band = "bg"
    channels = ap_channels(info, band)
    if not channels:
        return band, 0
    if band == "bg":
        for preferred in (6, 1, 11):
            if preferred in channels:
                return band, preferred
    return band, channels[0]


def plan(facts):
    """How the hotspot can run now. FACTS: {"wifi": a Wi-Fi card,
    "ap": NetworkManager says it can be an access point, "radio": Wi-Fi is
    on, "flight": flight mode, "client_freq": the frequency of the Wi-Fi
    network it is connected to (None: not connected), "client_ssid",
    "other": words for an internet connection that is not Wi-Fi ("the wired
    connection", ...; None), "spare": one that takes over once Wi-Fi is left
    (a modem's or a phone's by Bluetooth, connected beside Wi-Fi: the default
    route is Wi-Fi's meanwhile), "phy": parse_phy() of the card (None: not known), "band": the band chosen in Settings}.

    -> {"ok", "mode": "share" | "own" | None, "reason": why not, "warn":
    what turning it on will do that needs a yes, "band", "channel",
    "source": where the internet comes from, in words}"""
    out = {"ok": False, "mode": None, "reason": "", "warn": "", "band": "bg", "channel": 0, "source": ""}
    phy = facts.get("phy")
    if not facts.get("wifi"):
        out["reason"] = "There is no Wi-Fi card here."
        return out
    if not facts.get("ap") or (phy is not None and "AP" not in phy["modes"]):
        out["reason"] = "This computer's Wi-Fi card cannot be a hotspot."
        return out
    if facts.get("flight"):
        out["reason"] = "Flight mode is on."
        return out
    if not facts.get("radio"):
        out["reason"] = "Turn Wi-Fi on to share a connection."
        return out
    freq = facts.get("client_freq")
    ssid = facts.get("client_ssid") or "your Wi-Fi network"
    other = facts.get("other")
    if freq and facts.get("pending"):
        return out                              # the card's facts are being read
    if freq:
        why = ""
        band = freq_band(freq)
        trouble = channel_trouble(phy, freq)
        if phy is None or not can_share(phy):
            why = ("This Wi-Fi card cannot share the Wi-Fi network it is connected to. "
                   "Connect a cable, or a phone by USB, to share that instead.")
        elif band == "6":
            why = "“%s” is on 6 GHz, where this computer cannot start a hotspot." % ssid
        elif band is None or trouble in ("disabled", "radar"):
            why = ("“%s” is on a channel where this country's rules do not let this computer "
                   "start a hotspot." % ssid)
        if not why:
            out.update(ok=True, mode="share", band=band, channel=freq_channel(freq),
                       source=other or "Wi-Fi (%s)" % ssid)
            return out
        other = other or facts.get("spare")
        if other:
            band, channel = pick_channel(phy, facts.get("band"))
            out.update(ok=True, mode="own", band=band, channel=channel, source=other,
                       warn="Turning the hotspot on disconnects Wi-Fi from “%s”: this Wi-Fi card cannot "
                            "do both. The internet will come from %s." % (ssid, other))
            return out
        out["reason"] = why
        return out
    if other:
        band, channel = pick_channel(phy, facts.get("band"))
        out.update(ok=True, mode="own", band=band, channel=channel, source=other)
        return out
    out["reason"] = "There is no internet connection to share."
    return out


def other_words(kind, name=None):
    """An internet connection that is not Wi-Fi, in words."""
    if kind == "802-3-ethernet":
        return "the wired connection"
    if kind in ("gsm", "cdma"):
        return "mobile broadband"
    if kind == "bluetooth":
        return "the phone (Bluetooth)"
    return "“%s”" % name if name else "the other connection"


def count_words(n):
    if n is None:
        return ""
    return "1 device" if n == 1 else "%d devices" % n


def tile_text(view):
    """The words under the tile."""
    if view["phase"] == STARTING:
        return "Starting…"
    if view["phase"] == STOPPING:
        return "Turning off…"
    if view["phase"] == ON:
        return "Hotspot: %s" % count_words(view["devices"]) if view.get("devices") else "Hotspot on"
    return "Hotspot: did not start" if view.get("error") else "Mobile hotspot"


def state_words(view):
    """One line for the details page and Settings."""
    if view["phase"] == STARTING:
        return "Starting…"
    if view["phase"] == STOPPING:
        return "Turning off…"
    if view["phase"] == ON:
        n = view.get("devices")
        joined = ("No devices connected" if n == 0 else "%s connected" % count_words(n)) if n is not None else "On"
        return "%s. Sharing %s." % (joined, view.get("source") or "this computer's internet")
    if view.get("error"):
        return view["error"]
    if view.get("reason"):
        return view["reason"]
    return "Off. Share this computer's internet connection with phones and other devices."


def nick_words(nick, band=None):
    """NetworkManager's reason a hotspot failed (a device state reason or an
    active connection state reason, by nick), in plain words."""
    nick = str(nick or "").lower().replace("_", "-")
    for prefix in ("nm-device-state-reason-", "nm-active-connection-state-reason-"):
        if nick.startswith(prefix):
            nick = nick[len(prefix):]
    if nick in ("rfkill", "sleeping", "device-disconnected", "user-disconnected", "removed"):
        return "Wi-Fi was turned off, so the hotspot stopped."
    if nick in ("shared-start-failed", "shared-failed"):
        return "The part that gives the joining devices their addresses (dnsmasq) could not start."
    if nick in ("supplicant-failed", "supplicant-config-failed", "supplicant-timeout",
                "supplicant-disconnect", "no-secrets", "device-realize-failed", "ip-config-unavailable",
                "connection-assumed", "unknown", "none", ""):
        words = "The Wi-Fi card did not start the hotspot."
    else:
        words = "The hotspot could not start (%s)." % nick.replace("-", " ")
    if band == "a":
        words += " This country's rules may not allow a hotspot on 5 GHz here: try 2.4 GHz."
    return words


def helper_words(rc, err=""):
    """kite-hotspot's (or pkexec's) failure, in plain words."""
    err = (err or "").strip().splitlines()[-1] if (err or "").strip() else ""
    if rc in (126, 127):
        return "Permission to start the hotspot was refused."
    if rc == 3:
        return "The Wi-Fi card was not found."
    if rc == 5:
        return "A part of KiteOS is missing (the program iw)."
    if "busy" in err.lower() or "not supported" in err.lower() or "invalid argument" in err.lower():
        return "The Wi-Fi card would not add a hotspot beside its Wi-Fi connection."
    return "The hotspot could not start." + (" (%s)" % err if err else "")


def parse_station_dump(text):
    """The MAC addresses in `iw dev X station dump`."""
    return set(re.findall(r"^Station\s+([0-9a-fA-F:]{17})", text or "", re.M))


def parse_event(line, iface):
    """("new" | "del", MAC) from a line of `iw event` about IFACE, else None.
    The line reads "kiteap0: new station aa:bb:cc:dd:ee:ff" (tests/wifi, iw 6.9), or
    has " (phy #0)" after the name: iw writes that when the kernel sends the card's number too."""
    m = re.match(r"^(?:\d+\.\d+:\s*)?(\S+?):?\s.*?\b(new|del) station ([0-9a-fA-F:]{17})", line or "")
    if not m or m.group(1) != iface:
        return None
    return m.group(2), m.group(3).lower()


def phy_of(iface, sys_net=None):
    """The card's name (phy0) for a network interface, None without one."""
    try:
        with open(os.path.join(sys_net or SYS_NET, iface, "phy80211", "name")) as f:
            return f.read().strip() or None
    except OSError:
        return None


# ---------------------------------------------------------------- doing

def spawn(argv, done):
    """Run ARGV without waiting; DONE(rc, stdout, stderr) afterwards."""
    from gi.repository import Gio, GLib
    try:
        proc = Gio.Subprocess.new(argv, Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE)
    except GLib.Error as e:
        done(127, "", e.message)
        return

    def finished(p, result):
        try:
            _ok, out, err = p.communicate_utf8_finish(result)
        except GLib.Error as e:
            out, err = "", e.message
        done(p.get_exit_status() if p.get_if_exited() else 1, out or "", err or "")

    proc.communicate_utf8_async(None, None, finished)


class LineStream:
    """A long-running program read line by line (`iw event`): ON_LINE(text)
    for each, nothing in between (it sleeps in the kernel until one comes).
    stop() ends it."""

    def __init__(self, argv, on_line):
        from gi.repository import Gio, GLib
        self.on_line = on_line
        self.cancel = Gio.Cancellable()
        try:
            self.proc = Gio.Subprocess.new(argv, Gio.SubprocessFlags.STDOUT_PIPE
                                           | Gio.SubprocessFlags.STDERR_SILENCE)
        except GLib.Error as e:
            print("kiteshell.hotspot: %s" % e.message)
            self.proc = None
            return
        self.reader = Gio.DataInputStream.new(self.proc.get_stdout_pipe())
        self.reader.read_line_async(GLib.PRIORITY_DEFAULT, self.cancel, self.on_read)

    def on_read(self, reader, result):
        from gi.repository import GLib
        try:
            line, _length = reader.read_line_finish_utf8(result)
        except GLib.Error:
            return                              # stopped
        if line is None:
            return                              # the program ended
        self.on_line(line)
        if not self.cancel.is_cancelled():
            reader.read_line_async(GLib.PRIORITY_DEFAULT, self.cancel, self.on_read)

    def stop(self):
        self.cancel.cancel()
        if self.proc is not None:
            self.proc.force_exit()
            self.proc = None


class Stations:
    """The devices on the hotspot: one station dump, then `iw event`."""

    def __init__(self, on_change, run=None, stream=None):
        self.on_change = on_change
        self.run = run or spawn
        self.stream = stream or LineStream
        self.iface = None
        self.macs = set()
        self.live = None
        self.counted = False

    def start(self, iface):
        if self.iface == iface and self.live is not None:
            return
        self.stop()
        self.iface = iface
        self.live = self.stream([IW, "event"], self.on_line)
        self.run([IW, "dev", iface, "station", "dump"], self.on_dump)

    def on_dump(self, rc, out, _err):
        if self.live is None:
            return
        if rc == 0:
            self.macs |= parse_station_dump(out)
        self.counted = True
        self.on_change()

    def on_line(self, line):
        event = parse_event(line, self.iface)
        if event is None:
            return
        kind, mac = event
        if kind == "new":
            self.macs.add(mac)
        else:
            self.macs.discard(mac)
        self.counted = True
        self.on_change()

    def stop(self):
        if self.live is not None:
            self.live.stop()
        self.live = None
        self.iface = None
        self.macs = set()
        self.counted = False

    def count(self):
        return len(self.macs) if self.counted else None


def our_connection(connections):
    """The hotspot connection to use: "KiteOS hotspot", else 2.1.0's
    "Hotspot" (an access point too); None when neither is there."""
    found = {}
    for conn in connections or []:
        wifi = conn.get_setting_wireless()
        if wifi is not None and wifi.get_mode() == "ap" and conn.get_id() in (CONN_ID,) + OLD_IDS:
            found.setdefault(conn.get_id(), conn)
    for name in (CONN_ID,) + OLD_IDS:
        if name in found:
            return found[name]
    return None


def is_hotspot(conn):
    wifi = conn.get_setting_wireless() if conn is not None else None
    return wifi is not None and wifi.get_mode() == "ap"


def chosen_band(conn):
    """The band chosen in Settings: the user data, else the old band field."""
    if conn is None:
        return ""
    user = conn.get_setting_by_name("user") if hasattr(conn, "get_setting_by_name") else None
    if user is not None:
        value = user.get_data(BAND_KEY)
        if value in ("bg", "a"):
            return value
    wifi = conn.get_setting_wireless()
    return (wifi.get_band() or "") if wifi is not None else ""


def profile(NM, GLib, form, conn=None):
    """A hotspot connection (shared, WPA2 Personal) from FORM {"ssid",
    "password", "band"}; with CONN, that one is changed in place. Never
    connects by itself."""
    import uuid
    if conn is None:
        conn = NM.SimpleConnection.new()
        s_con = NM.SettingConnection.new()
        s_con.set_property(NM.SETTING_CONNECTION_ID, CONN_ID)
        s_con.set_property(NM.SETTING_CONNECTION_UUID, str(uuid.uuid4()))
        s_con.set_property(NM.SETTING_CONNECTION_TYPE, "802-11-wireless")
        conn.add_setting(s_con)
    s_con = conn.get_setting_connection()
    s_con.set_property(NM.SETTING_CONNECTION_AUTOCONNECT, False)
    s_wifi = conn.get_setting_wireless()
    if s_wifi is None:
        s_wifi = NM.SettingWireless.new()
        conn.add_setting(s_wifi)
    s_wifi.set_property(NM.SETTING_WIRELESS_SSID, GLib.Bytes.new(form["ssid"].encode("utf-8")))
    s_wifi.set_property(NM.SETTING_WIRELESS_MODE, "ap")
    band = form.get("band") if form.get("band") in ("bg", "a") else "bg"
    if s_wifi.get_band() is None:
        s_wifi.set_property(NM.SETTING_WIRELESS_BAND, band)
    s_user = conn.get_setting_by_name("user")
    if s_user is None:
        s_user = NM.SettingUser.new()
        conn.add_setting(s_user)
    s_user.set_data(BAND_KEY, band)
    s_sec = conn.get_setting_wireless_security()
    if s_sec is None:
        s_sec = NM.SettingWirelessSecurity.new()
        conn.add_setting(s_sec)
    s_sec.set_property(NM.SETTING_WIRELESS_SECURITY_KEY_MGMT, "wpa-psk")
    s_sec.set_property(NM.SETTING_WIRELESS_SECURITY_PSK, form["password"])
    # WPA2 (RSN, CCMP) only: every phone joins it. (WPA3 alone would shut out
    # older phones, and NetworkManager's hotspot cannot offer both at once.)
    s_sec.set_property(NM.SETTING_WIRELESS_SECURITY_PROTO, ["rsn"])
    s_sec.set_property(NM.SETTING_WIRELESS_SECURITY_PAIRWISE, ["ccmp"])
    s_sec.set_property(NM.SETTING_WIRELESS_SECURITY_GROUP, ["ccmp"])
    s4 = conn.get_setting_ip4_config()
    if s4 is None:
        s4 = NM.SettingIP4Config.new()
        conn.add_setting(s4)
    s4.set_property(NM.SETTING_IP_CONFIG_METHOD, "shared")       # NAT + DHCP for the devices that join
    s6 = conn.get_setting_ip6_config()
    if s6 is None:
        s6 = NM.SettingIP6Config.new()
        conn.add_setting(s6)
    s6.set_property(NM.SETTING_IP_CONFIG_METHOD, "ignore")
    return conn


def for_this_start(NM, conn, how):
    """What a start changes in the saved connection: KiteOS's name, the
    band and channel of HOW (plan()), the interface's own address kept
    (kite-hotspot gives kiteap0 one of its own), any interface."""
    s_con = conn.get_setting_connection()
    s_con.set_property(NM.SETTING_CONNECTION_ID, CONN_ID)
    s_con.set_property(NM.SETTING_CONNECTION_AUTOCONNECT, False)
    s_con.set_property(NM.SETTING_CONNECTION_INTERFACE_NAME, None)
    s_wifi = conn.get_setting_wireless()
    s_wifi.set_property(NM.SETTING_WIRELESS_MODE, "ap")
    s_wifi.set_property(NM.SETTING_WIRELESS_BAND, how["band"])
    s_wifi.set_property(NM.SETTING_WIRELESS_CHANNEL, int(how["channel"] or 0))
    s_wifi.set_property(NM.SETTING_WIRELESS_CLONED_MAC_ADDRESS, "preserve")
    return conn


class Controller:
    """The hotspot for one process (the shell, or Settings while its page
    is on screen). listen(fn) -> fn() after any change; view() says what
    is; start() / stop() do. NetworkManager's client is shared with the
    caller. SPAWN(argv, done(rc, out, err)) and TIMERS ((add(seconds, fn),
    remove(id))) are GLib's unless a test gives its own."""

    def __init__(self, client, NM, spawn_fn=None, timers=None, stations=None, flight=None,
                 tidy_at_start=False):
        self.client = client
        self.NM = NM
        self.spawn = spawn_fn or spawn
        if timers is None:
            from gi.repository import GLib
            timers = (GLib.timeout_add_seconds, GLib.source_remove)
        self.add_timer, self.remove_timer = timers
        self.flight = flight or _flight_on
        self.stations = stations or Stations(self.tell)
        self.listeners = []
        self.handlers = []                      # (object, handler id)
        self.phase = OFF
        self.error = ""
        self.how = None                         # plan() of the run
        self.active = None                      # NM.ActiveConnection of the hotspot
        self.active_handler = 0
        self.device = None                      # the NM device it runs on
        self.watch_device = None                # (device, handler): the one waited for, or the client Wi-Fi
        self.made_iface = False                 # kiteap0 was made by this start
        self.timer = 0
        self.viewers = 0
        self.phy = None                         # parse_phy() of the card
        self.phy_name = None
        self.reading_phy = False
        self.after_phy = []
        self.pending_conn = None                # waiting for NetworkManager to see kiteap0
        self.asking = ""                        # a warning waiting for a yes (plan()["warn"])
        self.again = False                      # start again once it has stopped (restart())
        self.attach(tidy_at_start)

    # ---- listening ----
    def listen(self, fn):
        if fn not in self.listeners:
            self.listeners.append(fn)

    def unlisten(self, fn):
        if fn in self.listeners:
            self.listeners.remove(fn)

    def tell(self):
        for fn in list(self.listeners):
            try:
                fn()
            except Exception as e:
                print("kiteshell.hotspot: %s" % e)

    def attach(self, tidy):
        if self.client is None:
            return
        for signal in ("notify::active-connections", "device-added", "device-removed"):
            self.handlers.append((self.client, self.client.connect(signal, self.on_nm)))
        self.sync()
        if tidy and self.phase == OFF and self.ap_iface_exists():
            # left behind by a crash or a restart of the shell
            self.remove_iface()

    def detach(self):
        """Settings' page left the screen: stop listening (a hotspot that is
        on stays on: the shell looks after it). A start still under way with
        no active connection yet is given up (its interface removed): nothing
        would finish it once these handlers are gone."""
        if self.phase == STARTING and self.active is None:
            self.fail("")
        for obj, handler in self.handlers:
            try:
                obj.handler_disconnect(handler)
            except (TypeError, AttributeError):
                pass
        self.handlers = []
        self.unwatch_active()
        self.unwatch_device()
        self.stations.stop()
        self.cancel_timer()
        self.listeners = []

    def add_viewer(self):
        """Someone shows the hotspot: read the card's facts once, and count
        the devices while it is on."""
        self.viewers += 1
        self.need_phy()
        self.follow_stations()

    def remove_viewer(self):
        self.viewers = max(0, self.viewers - 1)
        self.follow_stations()

    def follow_stations(self):
        if self.phase == ON and self.viewers and self.device is not None:
            self.stations.start(self.device.get_iface())
        else:
            self.stations.stop()

    # ---- what is ----
    def wifi_devices(self):
        NM = self.NM
        if self.client is None or not self.client.get_nm_running():
            return []
        return [d for d in self.client.get_devices() or []
                if d.get_device_type() == NM.DeviceType.WIFI and d.get_iface() != AP_IFACE]

    def client_wifi(self):
        devices = self.wifi_devices()
        return devices[0] if devices else None

    def available(self):
        wifi = self.client_wifi()
        return wifi is not None and bool(int(wifi.get_capabilities()) & int(self.NM.DeviceWifiCapabilities.AP))

    def connection(self):
        return our_connection(self.client.get_connections() if self.client is not None else [])

    def facts(self):
        NM = self.NM
        wifi = self.client_wifi()
        out = {"wifi": wifi is not None, "ap": self.available(), "flight": self.flight(),
               "radio": bool(self.client is not None and self.client.wireless_get_enabled()
                             and self.client.wireless_hardware_get_enabled()),
               "client_freq": None, "client_ssid": None, "other": None, "spare": None, "phy": self.phy,
               "band": chosen_band(self.connection()),
               "pending": self.reading_phy}
        if wifi is not None and wifi.get_state() == NM.DeviceState.ACTIVATED \
                and wifi.get_mode() != getattr(NM, "80211Mode").AP:
            ap = wifi.get_active_access_point()
            if ap is not None:
                out["client_freq"] = ap.get_frequency()
                raw = ap.get_ssid()
                out["client_ssid"] = NM.utils_ssid_to_utf8(raw.get_data()) if raw is not None else None
        for active in (self.client.get_active_connections() or []) if self.client is not None else []:
            kind = active.get_connection_type()
            if kind in ("802-11-wireless", "loopback", "vpn", "wireguard", "bridge") or \
                    active.get_state() != NM.ActiveConnectionState.ACTIVATED:
                continue
            if active.get_default() or active.get_default6():
                out["other"] = other_words(kind, active.get_id())
                break
            if kind in ("gsm", "cdma", "bluetooth"):
                out["spare"] = other_words(kind, active.get_id())
        return out

    def plan(self):
        return plan(self.facts())

    def view(self):
        conn = self.connection()
        ssid = default_name()
        if conn is not None:
            wifi = conn.get_setting_wireless()
            raw = wifi.get_ssid() if wifi is not None else None
            if raw is not None:
                ssid = self.NM.utils_ssid_to_utf8(raw.get_data())
        how = self.plan()
        running = self.how if self.phase in (ON, STARTING, STOPPING) and self.how else how
        return {"available": self.available(), "phase": self.phase, "error": self.error,
                "reason": "" if how["ok"] or self.phase != OFF else how["reason"],
                "warn": how["warn"] if self.phase == OFF else "", "ask": self.asking,
                "ssid": ssid, "saved": conn is not None, "band": running["band"],
                "channel": running["channel"], "mode": running["mode"], "source": running["source"],
                "devices": self.stations.count() if self.phase == ON else None,
                "bands": ap_bands(self.phy), "chosen_band": chosen_band(conn) or "bg"}

    # ---- the card's facts (one `iw phy` run, kept) ----
    def need_phy(self, then=None):
        wifi = self.client_wifi()
        name = phy_of(wifi.get_iface()) if wifi is not None else None
        if name is None or name == self.phy_name:             # read once (even when it failed)
            if name is None:
                self.phy_name = ""      # read: no phy (start() must not ask again and recurse)
            if then is not None:
                then()
            return
        if then is not None:
            self.after_phy.append(then)
        if self.reading_phy:
            return
        self.reading_phy = True

        def read(rc, out, _err):
            self.reading_phy = False
            self.phy_name = name
            self.phy = parse_phy(out) if rc == 0 and out.strip() else None
            waiting, self.after_phy = self.after_phy, []
            for fn in waiting:
                fn()
            self.tell()

        self.spawn([IW, "phy", name, "info"], read)

    # ---- NetworkManager's signals ----
    def on_nm(self, *_args):
        self.on_nm_device()
        self.sync()

    def find_active(self):
        for active in (self.client.get_active_connections() or []) if self.client is not None else []:
            if is_hotspot(active.get_connection()):
                return active
        return None

    def sync(self):
        """Follow the hotspot's active connection, whoever started it."""
        NM = self.NM
        active = self.find_active()
        if active is not None:
            if active is not self.active:
                self.unwatch_active()
                self.active = active
                self.active_handler = active.connect("notify::state", self.on_nm)
            devices = active.get_devices() or []
            self.device = devices[0] if devices else self.device
            state = active.get_state()
            if state == NM.ActiveConnectionState.ACTIVATED:
                if self.phase not in (ON, STOPPING):
                    self.phase = ON
                    self.error = ""
                    self.cancel_timer()
                    self.how = self.how or self.running_plan()
                    self.watch_client_wifi()
            elif state == NM.ActiveConnectionState.ACTIVATING:
                if self.phase == OFF:
                    self.phase = STARTING
                    self.how = self.how or self.running_plan()
            elif state in (NM.ActiveConnectionState.DEACTIVATING, NM.ActiveConnectionState.DEACTIVATED):
                if state == NM.ActiveConnectionState.DEACTIVATED:
                    self.ended(active)
                    return
                self.phase = STOPPING
        elif self.active is not None or self.phase in (ON, STOPPING):
            self.ended(None)
            return
        self.follow_stations()
        self.tell()

    def running_plan(self):
        """A hotspot found running (started by the other window, or before
        a restart): its band and channel as NetworkManager has them."""
        how = dict(self.plan())
        device = self.device
        conn = self.active.get_connection() if self.active is not None else None
        wifi = conn.get_setting_wireless() if conn is not None else None
        if wifi is not None:
            how["band"] = wifi.get_band() or how["band"]
            how["channel"] = wifi.get_channel() or how["channel"]
        how["mode"] = "share" if device is not None and device.get_iface() == AP_IFACE else "own"
        return how

    def ended(self, active):
        """The hotspot's connection went away (turned off, flight mode, the
        Wi-Fi it shared lost, a failure)."""
        was_starting = self.phase == STARTING
        if was_starting and not self.error and active is not None:
            reason = None
            try:
                reason = self.NM.ActiveConnectionStateReason(active.get_state_reason()).value_nick
            except (AttributeError, TypeError, ValueError):
                pass
            self.error = nick_words(reason, (self.how or {}).get("band"))
        device = self.device
        self.unwatch_active()
        self.unwatch_device()
        self.stations.stop()
        self.cancel_timer()
        self.phase = OFF
        self.device = None
        self.how = None
        if ((device is not None and device.get_iface() == AP_IFACE) or self.made_iface) and not self.again:
            self.remove_iface()                 # (a restart's `add` replaces it instead)
        self.made_iface = False
        if self.again:
            self.again = False
            self.add_timer(1, lambda: self.start(True) and False)
        self.tell()

    def unwatch_active(self):
        if self.active is not None and self.active_handler:
            try:
                self.active.handler_disconnect(self.active_handler)
            except (TypeError, AttributeError):
                pass
        self.active = None
        self.active_handler = 0

    def unwatch_device(self):
        if self.watch_device is not None:
            device, handler = self.watch_device
            try:
                device.handler_disconnect(handler)
            except (TypeError, AttributeError):
                pass
        self.watch_device = None

    def watch_client_wifi(self):
        """Sharing Wi-Fi: when that connection ends the hotspot has nothing
        to share and the card must be free to join another channel."""
        self.unwatch_device()
        if not self.how or self.how.get("mode") != "share":
            return
        wifi = self.client_wifi()
        if wifi is not None:
            self.watch_device = (wifi, wifi.connect("state-changed", self.on_client_wifi))

    def on_client_wifi(self, _device, new, _old, _reason):
        if self.phase == ON and int(new) < int(self.NM.DeviceState.ACTIVATED):
            self.stop("The Wi-Fi connection it shared ended, so the hotspot was turned off.")

    # ---- doing ----
    def toggle(self, confirmed=False):
        if self.phase in (ON, STARTING):
            self.stop()
            return None
        return self.start(confirmed)

    def start(self, confirmed=False):
        """Turn it on. Returns the warning to ask about first (nothing done
        yet) when turning it on would leave a Wi-Fi network; else None."""
        if self.phase != OFF or self.client is None:
            return None
        if self.phy_name is None and self.client_wifi() is not None and not self.reading_phy:
            # the card's facts first (one `iw phy` run), then start
            self.need_phy(lambda: self.start(confirmed))
        if self.reading_phy:
            if not self.after_phy:      # a tap while `iw phy` runs: start once it is read
                self.after_phy.append(lambda: self.start(confirmed))
            return None
        how = self.plan()
        if not how["ok"]:
            self.error = how["reason"]
            self.tell()
            return None
        if how["warn"] and not confirmed:
            self.asking = how["warn"]           # the pages ask, then start(True)
            self.tell()
            return how["warn"]
        self.asking = ""
        self.how = how
        self.error = ""
        self.phase = STARTING
        self.made_iface = False
        self.timer = self.add_timer(START_SECONDS, self.on_too_long)
        self.tell()
        conn = self.connection()
        if conn is None:
            form = {"ssid": default_name(), "password": new_password(), "band": "bg"}
            try:
                from gi.repository import GLib
                new = profile(self.NM, GLib, form)
                self.client.add_connection_async(new, True, None, self.on_added, None)
            except Exception as e:
                self.fail("The hotspot settings could not be saved: %s" % e)
            return None
        self.with_connection(conn)
        return None

    def on_added(self, client, result, _data):
        try:
            conn = client.add_connection_finish(result)
        except Exception as e:
            self.fail("The hotspot settings could not be saved: %s" % getattr(e, "message", e))
            return
        if self.phase == STARTING:
            self.with_connection(conn)

    def with_connection(self, conn):
        if self.how["mode"] == "share":
            wifi = self.client_wifi()
            if wifi is None:
                self.fail("The Wi-Fi card was not found.")
                return
            self.spawn([PKEXEC, HELPER, "add", wifi.get_iface()], lambda rc, out, err: self.on_iface(rc, err, conn))
        else:
            self.commit(conn, self.client_wifi())

    def on_iface(self, rc, err, conn):
        if self.phase != STARTING:
            if rc == 0:
                self.remove_iface()             # turned off meanwhile
            return
        if rc != 0:
            self.fail(helper_words(rc, err), tidy=False)
            return
        self.made_iface = True
        self.wait_for_iface(conn)

    def ap_device(self):
        for device in (self.client.get_devices() or []) if self.client is not None else []:
            if device.get_iface() == AP_IFACE:
                return device
        return None

    def wait_for_iface(self, conn):
        """NetworkManager notices kiteap0 a moment after it is made: wait for
        it to be ready (device-added, then its state), then start."""
        NM = self.NM
        device = self.ap_device()
        if device is None:
            self.pending_conn = conn            # on_nm -> device-added comes back here
            return
        self.pending_conn = None
        state = int(device.get_state())
        if state == int(NM.DeviceState.UNMANAGED):
            try:
                device.set_managed(True)
            except Exception as e:
                print("kiteshell.hotspot: managed: %s" % e)
        if state < int(NM.DeviceState.DISCONNECTED):
            if self.watch_device is None:
                self.watch_device = (device, device.connect("state-changed",
                                                            lambda *_a: self.wait_for_iface(conn)))
            return
        self.unwatch_device()
        self.commit(conn, device)

    def on_nm_device(self):
        conn = getattr(self, "pending_conn", None)
        if conn is not None and self.phase == STARTING:
            self.wait_for_iface(conn)

    def commit(self, conn, device):
        if device is None:
            self.fail("The Wi-Fi card was not found.")
            return
        self.device = device
        try:
            for_this_start(self.NM, conn, self.how)
            conn.commit_changes_async(True, None, lambda c, r, _d=None: self.on_committed(c, r, device))
        except Exception as e:
            self.fail("The hotspot settings could not be saved: %s" % getattr(e, "message", e))

    def on_committed(self, conn, result, device):
        try:
            conn.commit_changes_finish(result)
        except Exception as e:
            self.fail("The hotspot settings could not be saved: %s" % getattr(e, "message", e))
            return
        if self.phase != STARTING:
            return
        self.client.activate_connection_async(conn, device, None, None, self.on_activated, None)

    def on_activated(self, client, result, _data):
        try:
            client.activate_connection_finish(result)
        except Exception as e:
            words = "The hotspot could not start: %s." % str(getattr(e, "message", e)).rstrip(".")
            if (self.how or {}).get("band") == "a":
                words += " This country's rules may not allow a hotspot on 5 GHz here: try 2.4 GHz."
            self.fail(words)
            return
        self.sync()

    def on_too_long(self):
        self.timer = 0
        if self.phase != STARTING:
            return False
        ap = self.ap_device() if self.made_iface else None
        if self.made_iface and (ap is None or int(ap.get_state()) < int(self.NM.DeviceState.DISCONNECTED)):
            # NetworkManager never got kiteap0 ready: its Wi-Fi service
            # (wpa_supplicant) could not take a second interface on this card
            self.fail("The Wi-Fi card would not run a hotspot beside its Wi-Fi connection.")
        else:
            self.fail("The hotspot did not start in time. %s" % (
                "Try 2.4 GHz." if (self.how or {}).get("band") == "a" else "Try again in a moment."))
        return False

    def cancel_timer(self):
        if self.timer:
            self.remove_timer(self.timer)
            self.timer = 0

    def fail(self, words, tidy=True):
        if words:
            print("kiteshell.hotspot: %s" % words)
        active = self.active or self.find_active()
        self.error = words
        if active is not None:
            try:
                self.client.deactivate_connection_async(active, None, None, None)
            except Exception:
                pass
        self.unwatch_active()
        self.unwatch_device()
        self.cancel_timer()
        self.pending_conn = None
        self.phase = OFF
        self.device = None
        self.how = None
        if tidy and self.made_iface:
            self.remove_iface()
        self.made_iface = False
        self.tell()

    def stop(self, why=""):
        """Turn it off (WHY: said afterwards, when it stopped by itself)."""
        if self.phase == OFF:
            return
        self.error = why
        if self.phase == STARTING and self.active is None:
            self.fail(why)                      # not started yet: undo what was done
            return
        active = self.active or self.find_active()
        self.phase = STOPPING
        self.tell()
        if active is None:
            self.ended(None)
            return
        self.client.deactivate_connection_async(active, None, self.on_deactivated, None)

    def on_deactivated(self, client, result, _data):
        try:
            client.deactivate_connection_finish(result)
        except Exception as e:
            print("kiteshell.hotspot: off: %s" % getattr(e, "message", e))
            if self.phase == STOPPING and self.find_active() is not None:
                self.phase = ON                 # still on: say so
                self.error = "The hotspot could not be turned off."
        self.sync()

    def restart(self):
        """Stop and start again (new name or password in Settings)."""
        if self.phase == ON:
            self.again = True
            self.stop()

    def answer(self, yes):
        """The question asked (asking) was answered."""
        self.asking = ""
        if yes:
            self.start(True)
        else:
            self.tell()

    # ---- kiteap0 ----
    def ap_iface_exists(self):
        return os.path.exists(os.path.join(SYS_NET, AP_IFACE))

    def remove_iface(self):
        self.spawn([PKEXEC, HELPER, "remove"], self.on_removed)

    @staticmethod
    def on_removed(rc, _out, err):
        if rc != 0:
            print("kiteshell.hotspot: removing %s: %s" % (AP_IFACE, (err or "").strip()))

    # ---- the password (for the details page) ----
    def password(self, done):
        """DONE(password or None), read from NetworkManager's secrets."""
        conn = self.connection()
        if conn is None:
            done(None)
            return
        NM = self.NM

        def got(c, result, _data=None):
            try:
                secrets_ = c.get_secrets_finish(result)
                value = secrets_.unpack().get(NM.SETTING_WIRELESS_SECURITY_SETTING_NAME, {}).get("psk")
                if hasattr(value, "unpack"):
                    value = value.unpack()
            except Exception as e:
                print("kiteshell.hotspot: password: %s" % getattr(e, "message", e))
                value = None
            done(value)

        conn.get_secrets_async(NM.SETTING_WIRELESS_SECURITY_SETTING_NAME, None, got, None)


def _flight_on():
    try:
        from . import flight
        return flight.is_on()
    except Exception:
        return False


def client_wifi_devices(devices, NM):
    """The Wi-Fi devices people connect with: not kiteap0."""
    return [d for d in devices or [] if d.get_device_type() == NM.DeviceType.WIFI and d.get_iface() != AP_IFACE]
