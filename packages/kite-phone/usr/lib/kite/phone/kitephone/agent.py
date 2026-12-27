"""kite-phoned: the one process that talks to phones (org.kiteos.Phone1 on the
session bus). The Phone app and phonectl are thin clients of it.

It is started by D-Bus on first use, and at login only when a phone is
paired (phonectl start, from XDG autostart). With a phone paired it stays,
so it sees the phone come and go: Start lists the phone's apps only while
the phone is connected. With no phone paired it ends itself after five
minutes with nothing to do (one minute in Battery saver), and the adb server
it started ends with it, so nothing about phones runs on a computer that has
none. While it runs it waits on events: `adb track-devices` prints a new
list only when a phone comes, goes or changes state, and the adb server
waits on its sockets and on the phone's mDNS announcements. The only timed
loop is the pairing window (an mDNS look every second for at most two
minutes).

One phone at a time (owner, 2026-12-07): a second phone is refused until the
first is forgotten. Its id is still in every app id and file name, so a later
version can lift the limit.
"""
import json
import os
import signal
import sys
import threading
import time

import gi
gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

from . import adb as adbmod  # noqa: E402
from . import companion, encoder, extras, pairing, registry, sessions, sidecard, status  # noqa: E402

BUS_NAME = "org.kiteos.Phone1"
PATH = "/org/kiteos/Phone1"
ERR = "org.kiteos.Phone1.Error."
IDLE = int(os.environ.get("KITE_PHONE_IDLE", "300"))
IDLE_SAVING = 60
# A launch for a phone not connected yet waits this long for it: the agent
# was just started by a click in Start (adb has not listed the phones yet),
# or a Wi-Fi phone is still reconnecting.
LAUNCH_WAIT = 15
# The keep-awake screen on the phone (companion.awake_args) closes itself
# AWAKE_FOR s after it was last renewed; the agent renews it every
# AWAKE_RENEW s while windows are open (one adb call, 2 minutes apart).
AWAKE_FOR = 300
# A phone that did not say which companion it has is asked once more after
# this many seconds (ensure_companion).
COMPANION_AGAIN = 2
# A stream that ended this soon (s) after the phone's "Capture/encoding
# error" ended because of it: one it got over is long past by then.
ENCODE_ERROR_FOR = 10.0
AWAKE_RENEW = 120
SPLASH = "/usr/lib/kite/phone/kite-phone-splash"
SPLASH_MAX = 10         # the launch window goes after this many seconds at most
SPLASH_AFTER_MS = 150   # ...and this long after the app's own window took its place
SPLASH_LOOK_MS = 250    # looked for this often, only while the launch window is up
MEASURE_AFTER = 0.5     # s between asking for low-latency Wi-Fi and measuring the link for a window
ON_PHONE_CHECK = 2      # s between looks at an app moved to the phone's screen for a protected video
ON_PHONE_MAX = 15 * 60  # s it is looked at, then left on the phone
FPS_FRESH = 5           # s a window's frame rate counts after scrcpy last printed it
SOUND_RETRY = 30        # the phone's sound tried again after this many seconds when it ended at once
QUALITY_FRESH = 60      # the link is measured again for a new window after this many seconds
STATUS_FRESH = 10      # GetPhoneStatus reads the phone again after this many seconds
LINK_FOR = 75           # the companion's lock service: connected for this long...
LINK_RENEW = 30         # ...renewed this often (it closes its lock when the word lapses)
# A paired Wi-Fi phone that is away: adb is asked every AWAY_CHECK s (60 in
# Battery saver) whether it announces Wireless debugging again, and connected
# to it if so (adb has no event for that). Only while a paired phone is away;
# each look is one question to the local adb server, no network traffic.
WIFI_PORT = 5555        # adb tcpip: the phone's adb on Wi-Fi, switched from the cable
AWAY_FIRST = 3          # the first look, soon after the phone went away
AWAY_CHECK = 15
AWAY_CHECK_SAVING = 60
SHELL_LIB = "/usr/lib/kite/shell"

XML = """
<node>
  <interface name="org.kiteos.Phone1">
    <method name="GetState"><arg type="s" direction="out"/></method>
    <method name="Ping"/>
    <method name="StartPairing"><arg type="s" direction="out"/></method>
    <method name="CancelPairing"/>
    <method name="PairWithCode"><arg name="address" type="s"/><arg name="code" type="s"/></method>
    <method name="ConnectAddress"><arg name="address" type="s"/></method>
    <method name="ListApps"><arg name="phone" type="s"/><arg type="s" direction="out"/></method>
    <method name="RefreshApps"><arg name="phone" type="s"/></method>
    <method name="LaunchApp"><arg name="phone" type="s"/><arg name="package" type="s"/></method>
    <method name="CloseApp"><arg name="phone" type="s"/><arg name="package" type="s"/></method>
    <method name="Forget"><arg name="phone" type="s"/></method>
    <method name="Disconnect"><arg name="phone" type="s"/></method>
    <method name="SetSetting"><arg name="name" type="s"/><arg name="value" type="s"/></method>
    <method name="GetPhoneStatus"><arg name="phone" type="s"/><arg type="s" direction="out"/></method>
    <method name="Reconnect"><arg name="phone" type="s"/></method>
    <method name="SwitchToWifi"><arg name="phone" type="s"/></method>
    <method name="MirrorScreen"><arg name="phone" type="s"/></method>
    <method name="MediaKey"><arg name="phone" type="s"/><arg name="key" type="s"/></method>
    <method name="ToggleFit"><arg name="phone" type="s"/><arg name="package" type="s"/><arg type="s" direction="out"/></method>
    <method name="KeysMenu"><arg name="phone" type="s"/><arg name="package" type="s"/></method>
    <method name="QualityMenu"><arg name="phone" type="s"/><arg name="package" type="s"/></method>
    <method name="SetRinger"><arg name="phone" type="s"/><arg name="mode" type="s"/></method>
    <method name="SetVolume"><arg name="phone" type="s"/><arg name="level" type="s"/></method>
    <method name="SetActivePhone"><arg name="phone" type="s"/></method>
    <signal name="Changed"/>
    <signal name="Message"><arg name="kind" type="s"/><arg name="text" type="s"/></signal>
  </interface>
</node>
"""


class Failure(Exception):
    def __init__(self, name, text):
        super().__init__(text)
        self.name = name


def idle(func, *args, **kwargs):
    """Run FUNC on the main loop (from a worker thread)."""
    GLib.idle_add(lambda: (func(*args, **kwargs), False)[1])


class Session:
    def __init__(self, phone_id, package, label, serial):
        self.phone_id, self.package, self.label, self.serial = phone_id, package, label, serial
        self.proc = None
        self.started = 0.0
        self.restarted = False
        self.encoder_options = True     # sessions.ENCODER_OPTIONS (off when the phone refused them)
        self.closing = False
        self.log = ""
        self.splash = None      # the launch window (kite-phone-splash) until the app shows
        self.awaited = None     # the compositor's events until the app's window opens (await_window)
        self.codec = None       # the video codec this window streams in
        self.splash_until = 0.0
        self.audio = True
        self.reopen = False     # closed to open again the other way (ToggleFit, a quality step)
        self.on_phone = None    # {"task", "display"} while a protected video sends it to the phone's screen
        self.handing = False    # moving it there or back now
        self.fps = None         # frames shown in the last second (scrcpy --print-fps)
        self.own = False        # in KiteOS Phone's own window (sessions.OWN_WINDOW), not scrcpy
        self.quality = None     # its picture quality in per cent (sessions.QUALITY_STEPS; None: the default)
        self.fps_at = 0.0
        self.lines = None       # its output, read line by line (on_session_line)
        self.max_fps = 0        # the most frames a second this stream was started with
        self.asked = None       # the size in pixels the phone is asked for now, (w, h)
        self.encode_error = None    # (when, size) of the phone's last "Capture/encoding error"
        self.shrunk = 0         # how often it was opened smaller because the phone's encoder failed


class Agent(extras.PhoneExtras):
    failure = Failure       # for extras.PhoneExtras

    def __init__(self, loop, adb=None, reg=None, bus=None):
        self.loop = loop
        self.adb = adb or adbmod.Adb()
        self.reg = reg or registry.Registry()
        self.bus = bus
        self.live = {}            # phone id -> {"serial", "state", "wifi"}
        self.devices = []         # newest device list from adb
        self.identifying = set()  # serials being asked who they are
        self.unknown = {}         # serial -> reason it is not used (second phone)
        self.sessions = {}        # (phone id, package) -> Session
        self.sound = {}           # phone id -> the sound-only scrcpy (sessions.sound_args) while it is connected
        self.sound_retry = {}     # phone id -> GLib source trying the sound again (it ended at once)
        self.drop_watch = {}      # phone id -> the logcat watching for input Android drops (protected videos)
        self.pairing = None       # {"name", "payload", "status", "cancel": Event}
        self.refreshing = set()
        self.tracker = None
        self.track_parser = adbmod.TrackParser()
        self.last_call = time.monotonic()
        self.reg_id = 0
        self.remote_server = bool(os.environ.get("ADB_SERVER_SOCKET"))
        self.waiting = {}         # (phone id, package) -> when the wait ends (monotonic)
        self.settings = sessions.load_settings()
        self.shown = {}           # phone id -> its launchers are in Start
        self.keepers = {}         # phone id -> GLib source renewing its keep-awake screen
        self.awake_connected = set()  # phones kept awake while connected (auto-connect on)
        self.away_id = 0          # GLib source looking for a paired phone that is away
        self.away_looked = False  # the first, early look is done
        self.linked = {}          # phone id -> GLib source renewing "connected" (companion lock)
        self.just_paired = set()  # phones to open the companion's setup on
        self.rechecks = set()     # phones whose companion state is asked again in a minute
        self.status = {}          # phone id -> the last phone status read (GetPhoneStatus)
        self.quality = {}         # phone id -> the link as last measured (measure_link)
        self.host_link = None     # this computer's own Wi-Fi as last read (sessions.host_wifi), None over a cable
        self.own_window = {}      # codec -> whether KiteOS Phone's own window can show it here
        self.timeout_held = set()  # phone ids whose screen timeout is held (hold_screen_timeout)
        self.timeout_restoring = set()
        self.link_history = {}    # phone id -> [(time, ping's figures)] for the video buffer (pooled_quality)
        self.measuring = set()    # phone ids whose link is being measured now
        self.reading = set()      # phones whose status is being read
        self.auto_checked = {}    # phone id -> the serial its auto-connect was read for
        self.encoder_less = {}    # (phone id, codec) -> encoder.Limits under what the phone says (smaller)
        self.reading_limits = set()   # phones whose encoder limits are being read
        self.companion_silent = set()   # serials that did not say which companion they have (ensure_companion)
        self.init_extras()        # notifications, clipboard (extras.PhoneExtras)

    # ---------------------------------------------------------------- D-Bus
    def export(self, bus):
        self.bus = bus
        info = Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0]
        self.reg_id = bus.register_object(PATH, info, self.on_call, None, None)

    def emit(self, name, params=None):
        if self.bus:
            self.bus.emit_signal(None, PATH, BUS_NAME, name, params)

    def changed(self):
        self.emit("Changed")

    def message(self, kind, text, notify=False):
        """To the Phone app; with NOTIFY also a desktop notification: an app
        opened from Start or the taskbar has nobody else to tell."""
        self.emit("Message", GLib.Variant("(ss)", (kind, text)))
        if notify:
            try:
                Gio.Subprocess.new(["notify-send", "-a", "Phone", "-i", "phone", "Phone", GLib.markup_escape_text(text)],
                                   Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_SILENCE)
            except GLib.Error:
                pass

    def on_call(self, _conn, _sender, _path, _iface, method, params, invocation):
        self.last_call = time.monotonic()
        args = params.unpack()
        try:
            result = getattr(self, "m_" + method)(*args)
        except Failure as e:
            invocation.return_dbus_error(ERR + e.name, str(e))
            return
        except Exception as e:      # never take the agent down for one call
            invocation.return_dbus_error(ERR + "Failed", "%s: %s" % (type(e).__name__, e))
            return
        if result is None:
            invocation.return_value(None)
        else:
            invocation.return_value(GLib.Variant("(s)", (result,)))

    # ------------------------------------------------------------- methods
    def state(self):
        phones = []
        active = self.active_phone()
        # the phone in use first: everything that shows one phone (the
        # taskbar, quick settings, phonectl) shows that one
        order = sorted(self.reg.phones, key=lambda pid: pid != active)
        for pid in order:
            rec = self.reg.phones[pid]
            live = self.live.get(pid, {})
            phones.append({"id": pid, "name": rec.get("name", "Phone"), "android": rec.get("android", ""),
                           "state": live.get("state", "away"), "wifi": live.get("wifi", False),
                           "address": live.get("serial", "") if live.get("wifi") else "",
                           # for the Phone app's Photos and Manage (they use adb themselves)
                           "serial": live.get("serial", "") if live.get("state") == "device" else "",
                           "refreshing": pid in self.refreshing,
                           "active": pid == active,
                           "wallpaper": registry.wallpaper_path(pid)
                           if os.path.isfile(registry.wallpaper_path(pid)) else ""})
        sess = [{"phone": s.phone_id, "package": s.package, "label": s.label}
                for s in self.sessions.values()]
        pair = None
        if self.pairing:
            pair = {k: self.pairing[k] for k in ("payload", "status", "error") if k in self.pairing}
        waiting = [{"serial": s, "why": why} for s, why in self.unknown.items()]
        return {"installed": adbmod.installed(), "phones": phones, "sessions": sess,
                "pairing": pair, "other": waiting, "power": sessions.power_mode(),
                "settings": dict(self.settings)}

    def m_GetPhoneStatus(self, phone_id):
        """The phone's battery, Wi-Fi and mobile network and the link, as last
        read; a read older than STATUS_FRESH s starts a new one in the
        background (Changed follows). Only asked while the Phone app or Quick
        settings is open: nothing reads the phone otherwise."""
        self.need_phone(phone_id)
        serial = self.serial_of(phone_id)
        live = self.live.get(phone_id) or {}
        known = self.status.get(phone_id, {})
        out = dict(known.get("phone") or {})
        out["link"] = {"connected": bool(serial), "how": "wifi" if live.get("wifi") else "cable",
                       "ms": known.get("ms") if serial else None, "fps": self.stream_fps(phone_id)}
        out["name"] = self.reg.phones[phone_id].get("name", "Phone")
        vol = self.volume_known.get(phone_id)
        out["volume"], out["volume_max"] = vol if vol else (None, None)
        if serial and phone_id not in self.reading and \
                time.monotonic() - known.get("time", -STATUS_FRESH) >= STATUS_FRESH:
            self.reading.add(phone_id)
            threading.Thread(target=self.status_worker, args=(phone_id, serial, bool(live.get("wifi"))),
                             daemon=True).start()
        return json.dumps(out)

    def stream_fps(self, phone_id):
        """The frame rate shown by the phone's busiest window now (scrcpy
        --print-fps, once a second), or None without a window streaming.
        Several windows: the highest (a still screen sends few frames)."""
        now = time.monotonic()
        rates = [s.fps for (pid, _p), s in self.sessions.items()
                 if pid == phone_id and s.fps is not None and now - s.fps_at < FPS_FRESH]
        return max(rates) if rates else None

    def status_worker(self, phone_id, serial, wifi=False):
        """The phone's status, and the link's response time: over Wi-Fi one
        ping to the phone (one packet; the time of the status read itself is
        mostly the phone's dumpsys, not the link), on a cable the read's own
        time."""
        start = time.monotonic()
        rc, out, _ = self.adb.run("shell", status.COMMAND, serial=serial, timeout=15)
        ms = int((time.monotonic() - start) * 1000)
        if wifi:
            rtt = self.ping_once(phone_id)
            ms = rtt if rtt is not None else ms
        idle(self.status_done, phone_id, status.parse(out) if rc == 0 else None, ms)

    def ping_once(self, phone_id):
        """One ping to the phone's Wi-Fi address: its round trip in ms, or None."""
        import subprocess
        host = ((self.reg.phones.get(phone_id) or {}).get("address") or "").rsplit(":", 1)[0]
        if not host:
            return None
        try:
            p = subprocess.run(["ping", "-n", "-q", "-c", "1", "-W", "1", host], env=sessions.english(),
                               capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            return None
        q = sessions.parse_ping(p.stdout)
        return round(q["rtt"]) if q and q["loss"] < 100 else None

    def status_done(self, phone_id, phone, ms):
        self.reading.discard(phone_id)
        if phone is not None and phone_id in self.ringer_known:
            # the events stream says each change as it happens: a read that
            # started before it is not allowed to bring the old one back
            phone["ringer"] = self.ringer_known[phone_id]
        if phone is not None:
            self.status[phone_id] = {"phone": phone, "ms": ms, "time": time.monotonic()}
        self.changed()

    def m_GetState(self):
        return json.dumps(self.state())

    def m_Ping(self):
        return None

    def need_tools(self):
        if not adbmod.installed():
            raise Failure("NotInstalled", "The phone tools are not installed yet.")

    def need_phone(self, phone_id):
        if not registry.valid_id(phone_id) or phone_id not in self.reg.phones:
            raise Failure("NoPhone", "No paired phone with that name.")

    def m_StartPairing(self):
        self.need_tools()
        self.want_link()       # pairing or connecting by hand: the link is wanted
        if self.pairing and self.pairing.get("status") in ("waiting", "pairing", "connecting"):
            return self.pairing["payload"]
        name, pw = pairing.make_name(), pairing.make_password()
        cancel = threading.Event()
        self.pairing = {"name": name, "payload": pairing.qr_payload(name, pw), "status": "waiting",
                        "cancel": cancel}
        self.ensure_tracking()
        threading.Thread(target=self.pair_worker, args=(name, pw, cancel), daemon=True).start()
        self.changed()
        return self.pairing["payload"]

    def m_CancelPairing(self):
        if self.pairing:
            self.pairing["cancel"].set()
            self.pairing = None
            self.changed()

    def m_PairWithCode(self, address, code):
        self.need_tools()
        self.want_link()       # pairing or connecting by hand: the link is wanted
        address, code = address.strip(), code.strip()
        if not adbmod.valid_address(address):
            raise Failure("BadAddress", "Type the address as the phone shows it, like 192.168.1.20:37123.")
        if not (code.isdigit() and len(code) == 6):
            raise Failure("BadCode", "The pairing code is the six digits the phone shows.")
        cancel = threading.Event()
        self.pairing = {"name": "", "payload": "", "status": "pairing", "cancel": cancel}
        self.ensure_tracking()
        threading.Thread(target=self.code_worker, args=(address, code, cancel), daemon=True).start()
        self.changed()

    def m_ConnectAddress(self, address):
        self.need_tools()
        self.want_link()       # pairing or connecting by hand: the link is wanted
        address = address.strip()
        if not adbmod.valid_address(address):
            raise Failure("BadAddress", "Type the address as the phone shows it, like 192.168.1.20:37123.")
        self.ensure_tracking()

        def work():
            ok = self.adb.connect(address)
            idle(self.message, "info" if ok else "error",
                 "Connected." if ok else "Could not reach the phone at %s. Is Wireless debugging on?" % address)
        threading.Thread(target=work, daemon=True).start()

    def m_ListApps(self, phone_id):
        self.need_phone(phone_id)
        apps = self.reg.apps(phone_id)
        folder = registry.icons_dir(phone_id)
        for a in apps:
            icon = os.path.join(folder, a["package"] + ".png")
            a["icon"] = icon if os.path.isfile(icon) else ""
        return json.dumps(apps)

    def m_RefreshApps(self, phone_id):
        self.need_phone(phone_id)
        self.need_tools()
        serial = self.serial_of(phone_id)
        if not serial:
            raise Failure("Away", "%s is not connected." % self.reg.phones[phone_id].get("name", "The phone"))
        if phone_id in self.refreshing:
            return
        self.refreshing.add(phone_id)
        self.changed()
        threading.Thread(target=self.apps_worker, args=(phone_id, serial), daemon=True).start()

    def m_LaunchApp(self, phone_id, package):
        self.need_phone(phone_id)
        self.need_tools()
        if not registry.valid_package(package):
            raise Failure("BadPackage", "That is not an app name.")
        key = (phone_id, package)
        if key in self.sessions:
            self.focus(phone_id, package)
            return
        serial = self.serial_of(phone_id)
        if not serial and not self.link_on():
            raise Failure("LinkOff", "The phone link is off. Switch Phone on in Quick settings first.")
        if not serial:
            if key not in self.waiting:
                self.waiting[key] = time.monotonic() + LAUNCH_WAIT
                self.ensure_tracking()
                GLib.timeout_add_seconds(LAUNCH_WAIT, self.give_up_waiting, key)
            return
        self.start_session(phone_id, package, serial)

    def away_text(self, phone_id):
        return ("%s is not connected. Unlock it and check that it is on the same Wi-Fi, or plug it in."
                % self.reg.phones.get(phone_id, {}).get("name", "The phone"))

    def give_up_waiting(self, key):
        if self.waiting.pop(key, None) is not None and key not in self.sessions:
            self.message("error", self.away_text(key[0]), notify=True)
        return False

    def start_waiting(self):
        """A phone came: open the apps that were waiting for it."""
        for key in list(self.waiting):
            serial = self.serial_of(key[0])
            if serial and key[0] in self.reg.phones:
                del self.waiting[key]
                if key not in self.sessions:
                    self.start_session(key[0], key[1], serial)

    def start_session(self, phone_id, package, serial, quality=None):
        """QUALITY: the window's picture quality when it reopens (the quality
        menu, the fit switch); a window opened anew starts at the default."""
        key = (phone_id, package)
        label = package
        for a in self.reg.apps(phone_id):
            if a["package"] == package:
                label = a["label"]
        sessions.write_desktop(phone_id, package, label, self.reg.phones[phone_id].get("name", "Phone"))
        s = Session(phone_id, package, label, serial)
        s.quality = quality
        # the sound comes from a session of its own (sound_on), never a
        # window: closing a window then leaves it where it is
        s.audio = False
        self.sessions[key] = s
        self.sound_on(phone_id, serial)
        # every launch wakes the phone (it may have been put to sleep since)
        self.wake(serial)
        self.check_unlocked(phone_id, serial)
        self.keep_awake(phone_id)
        self.hold_screen_timeout(phone_id)
        if phone_id in self.linked:
            self.renew_link(phone_id)   # streaming now: low-latency Wi-Fi on the phone (over Wi-Fi only)
        self.splash(s)
        self.spawn_measured(s)
        self.watch_drops(phone_id, serial)
        self.changed()

    def m_CloseApp(self, phone_id, package):
        s = self.sessions.get((phone_id, package))
        if s and s.proc:
            s.closing = True
            s.proc.send_signal(signal.SIGTERM)

    def m_MediaKey(self, phone_id, key):
        """Play/pause, next or previous for what the phone plays (the Phone
        app's and Quick settings' buttons); its status is read again a
        moment later so the title follows."""
        self.need_phone(phone_id)
        argv = status.media_key_args(key)
        if argv is None:
            raise Failure("BadKey", "No media key called %s." % key)
        serial = self.serial_of(phone_id)
        if not serial:
            raise Failure("Away", self.away_text(phone_id))

        def work():
            self.adb.run("shell", *argv, serial=serial, timeout=10)
            time.sleep(0.6)                     # the app takes a moment to change its state
            self.status_worker(phone_id, serial, bool((self.live.get(phone_id) or {}).get("wifi")))
        self.reading.add(phone_id)
        threading.Thread(target=work, daemon=True).start()

    def close_on_phone(self, serial, package, handed_over=False):
        """A window closed here: its app is paused if it is what the phone
        plays (owner, 2026-12-08: the music went on on the phone after its
        window closed), then taken off the phone's recent apps. HANDED_OVER
        (on the phone's screen for a protected video): closed there too, and
        the phone locked again (on_session_end says DARK)."""
        rc, out, _ = self.adb.run("shell", status.COMMAND, serial=serial, timeout=15)
        media = status.parse(out).get("media") if rc == 0 else None
        if media and media.get("playing") and media.get("package") == package:
            self.adb.run("shell", "cmd", "media_session", "dispatch", "pause", serial=serial, timeout=10)
        self.adb.run("shell", sessions.close_task_command(package, even_in_use=handed_over),
                     serial=serial, timeout=15)
        if handed_over:
            self.adb.run("shell", *companion.mirror_args(False), serial=serial, timeout=10)

    def m_MirrorScreen(self, phone_id):
        """The phone's own screen in a window (a click on the phone in the
        Phone app, or Start's "Phone screen"); the companion closes its
        lock meanwhile (MIRROR) and shows it again when the window closes.
        With managed sleep a locked phone shows its lock screen there and
        can be unlocked in the window while the phone itself stays dark;
        closing the window locks it and puts it dark again."""
        self.need_phone(phone_id)
        self.need_tools()
        key = (phone_id, sessions.SCREEN)
        if key in self.sessions:
            self.focus(phone_id, sessions.SCREEN)
            return
        serial = self.serial_of(phone_id)
        if not serial:
            raise Failure("Away", self.away_text(phone_id))
        name = self.reg.phones[phone_id].get("name", "Phone")
        s = Session(phone_id, sessions.SCREEN, name, serial)
        s.audio = False
        self.sessions[key] = s
        self.wake(serial)
        self.adb.run("shell", *companion.mirror_args(True), serial=serial, timeout=10)
        self.keep_awake(phone_id)
        self.hold_screen_timeout(phone_id)
        self.sound_on(phone_id, serial)
        if phone_id in self.linked:
            self.renew_link(phone_id)
        self.spawn_measured(s)
        self.changed()

    def m_ToggleFit(self, phone_id, package):
        """The title bar's fit switch (kite-decor): the app follows its
        window, or keeps the phone's own size; remembered, and an open
        window reopens the new way. Returns "window" or "phone"."""
        self.need_phone(phone_id)
        if not registry.valid_package(package):
            raise Failure("BadPackage", "That is not an app name.")
        keep = package not in sessions.kept_phone_size()
        sessions.keep_phone_size(package, keep)
        s = self.sessions.get((phone_id, package))
        if s and s.proc:
            s.closing = s.reopen = True
            s.proc.send_signal(signal.SIGTERM)
        return "phone" if keep else "window"

    def m_KeysMenu(self, phone_id, package):
        """The title bar's keyboard button (kite-decor): the window's mapped
        keys menu, which its own window (sessions.OWN_WINDOW) shows when
        sent SIGUSR1. scrcpy's windows have no mapped keys."""
        self.need_phone(phone_id)
        s = self.sessions.get((phone_id, package))
        if not s or not s.proc:
            raise Failure("NotOpen", "That app is not open.")
        if not s.own:
            self.message("info", "Mapped keys need KiteOS Phone's own window, which this computer cannot show.")
            return
        s.proc.send_signal(signal.SIGUSR1)

    def m_QualityMenu(self, phone_id, package):
        """The title bar's quality button (kite-decor): the window's menu of
        quality steps, which its own window shows when sent SIGUSR2; a step
        chosen comes back as a line (session_line). scrcpy's windows draw at
        the screen's pixels and have no quality menu."""
        self.need_phone(phone_id)
        s = self.sessions.get((phone_id, package))
        if not s or not s.proc:
            raise Failure("NotOpen", "That app is not open.")
        if not s.own:
            self.message("info", "Picture quality needs KiteOS Phone's own window, which this computer cannot show.")
            return
        s.proc.send_signal(signal.SIGUSR2)

    def m_Forget(self, phone_id):
        self.need_phone(phone_id)
        for (pid, _pkg), s in list(self.sessions.items()):
            if pid == phone_id and s.proc:
                s.closing = True
                s.proc.send_signal(signal.SIGTERM)
        serial = self.serial_of(phone_id)
        self.unlink(phone_id, serial)
        if serial and adbmod.is_wifi(serial):
            self.adb.disconnect(serial)
        was_active = phone_id == self.active_phone()
        gone = set(self.reg.phones.get(phone_id, {}).get("serials", [])) | ({serial} if serial else set())
        self.reg.forget(phone_id)
        self.shown.pop(phone_id, None)
        self.live.pop(phone_id, None)
        self.unknown.clear()
        if was_active:
            self.settings = sessions.save_settings({"active": ""})    # the next one, if any
            # (not the forgotten phone again, still in adb's list a moment)
            self.on_devices([d for d in self.devices if d["serial"] not in gone])
            self.away_looked = False
            self.watch_away()
        self.changed()
        self.message("info", "Forgotten. To take this computer's access away on the phone too: Developer "
                     "options > Wireless debugging > Paired devices, and Revoke USB debugging authorisations.")

    def m_Disconnect(self, phone_id):
        """Close the phone's windows and drop a Wi-Fi connection (a cable
        stays connected while it is plugged in)."""
        self.need_phone(phone_id)
        for (pid, _pkg), s in list(self.sessions.items()):
            if pid == phone_id and s.proc:
                s.closing = True
                s.proc.send_signal(signal.SIGTERM)
        self.unlink(phone_id, self.serial_of(phone_id))
        live = self.live.get(phone_id)
        if live and live["wifi"]:
            threading.Thread(target=self.adb.disconnect, args=(live["serial"],), daemon=True).start()

    def m_SwitchToWifi(self, phone_id):
        """Connected by cable: carry on over Wi-Fi without pairing again. The
        phone's adb listens on Wi-Fi (`adb tcpip`, trusted through the
        cable's authorisation) until it restarts; Wireless debugging and
        auto-connect take over after that."""
        self.need_phone(phone_id)
        live = self.live.get(phone_id) or {}
        if not live or live.get("wifi") or live.get("state") != "device":
            raise Failure("NotCable", "Switching to Wi-Fi works while the phone is connected by cable.")
        serial = live["serial"]

        def work():
            rc, out, _ = self.adb.run("shell", "ip -f inet addr show wlan0", serial=serial, timeout=10)
            ip = sessions.parse_wlan_ip(out) if rc == 0 else None
            if not ip:
                idle(self.message, "error", "The phone is not on Wi-Fi. Connect it to the same Wi-Fi "
                     "as this computer first.")
                return
            self.adb.run("tcpip", str(WIFI_PORT), serial=serial, timeout=15)
            address = "%s:%d" % (ip, WIFI_PORT)
            for _ in range(5):
                time.sleep(1.5)             # adb on the phone restarts to listen on Wi-Fi
                if self.adb.connect(address):
                    idle(self.switched_to_wifi, phone_id, address)
                    return
            idle(self.message, "error", "The phone did not answer on Wi-Fi at %s. Check that it is on "
                 "the same Wi-Fi as this computer." % address)
        threading.Thread(target=work, daemon=True).start()

    def switched_to_wifi(self, phone_id, address):
        self.reg.set_address(phone_id, address)
        self.settings = sessions.save_settings({"prefer_cable": False})
        self.message("info", "Now connected by Wi-Fi: you can unplug the cable.")
        self.changed()

    def m_SetSetting(self, name, value):
        if name not in sessions.DEFAULTS:
            raise Failure("BadSetting", "No setting called %s." % name)
        choices = sessions.number_choices(name)
        if choices:
            # the windows opened from now on (open ones keep theirs)
            chosen = int(value) if value.isdigit() else -1
            if chosen not in choices:
                raise Failure("BadSetting", "%s is 0 (automatic) or one of %s."
                              % ({"quality": "Picture quality", "max_fps": "Maximum frame rate"}[name],
                                 ", ".join(str(q) for q in choices if q)))
            self.settings = sessions.save_settings({name: chosen})
            self.changed()
            return
        if value not in ("true", "false"):
            raise Failure("BadSetting", "A setting is true or false.")
        self.settings = sessions.save_settings({name: value == "true"})
        if name == "sound":
            # at once, for the phones connected now
            for pid in list(self.live):
                if value == "true" and self.serial_of(pid):
                    self.sound_on(pid, self.serial_of(pid))
                else:
                    self.sound_off(pid)
        if name == "prefer_cable":
            self.on_devices(self.devices)     # the other connection may carry it now
        if name in ("notifications", "clipboard", "vibrate"):
            self.extras_setting(name, value == "true")
        if name == "link":
            self.link_switched(value == "true")
        self.changed()

    # ------------------------------------------------- Start's phone apps
    def update_launchers(self):
        """Start lists a phone's apps only while the phone is connected: a
        phone that drops off takes them away at once (owner, 2026-12-07; no
        grace for Wi-Fi blips)."""
        for pid in list(self.reg.phones):
            if self.serial_of(pid):
                if not self.shown.get(pid):
                    self.show_launchers(pid)
            elif self.shown.get(pid, True):
                self.hide_launchers(pid)

    def show_launchers(self, pid):
        apps = self.reg.apps(pid)
        if apps:
            try:
                sessions.sync_launchers(pid, apps, self.reg.phones[pid].get("name", "Phone"))
            except OSError:
                return
        self.shown[pid] = True

    def hide_launchers(self, pid):
        try:
            sessions.sync_launchers(pid, [], "")
        except (OSError, ValueError):
            pass
        self.shown[pid] = False

    # ------------------------------------------------- keeping it awake
    def wake(self, serial):
        """Wake the phone (it may be asleep: Android switches every display
        off then, and the window would stay black)."""
        threading.Thread(target=self.adb.run, args=("shell", "input", "keyevent", "KEYCODE_WAKEUP"),
                         kwargs={"serial": serial, "timeout": 10}, daemon=True).start()

    def check_unlocked(self, phone_id, serial):
        """After a restart Android runs no ordinary app until the phone has
        been unlocked once (its storage is still encrypted): the window would
        stay empty. Say so instead of leaving a blank window."""
        def work():
            rc, out, _ = self.adb.run("shell", sessions.USER_STATE_COMMAND, serial=serial, timeout=10)
            if rc == 0 and out.strip() == "RUNNING_LOCKED":
                name = self.reg.phones.get(phone_id, {}).get("name", "the phone")
                idle(self.message, "error", "Unlock %s once: after a restart its apps cannot open until "
                     "it has been unlocked." % name, True)
        threading.Thread(target=work, daemon=True).start()

    def away_phones(self):
        """The phone in use, when it was connected over Wi-Fi and is not now
        (the other paired phones are not looked for)."""
        active = self.active_phone()
        return [pid for pid, rec in self.reg.phones.items() if pid == active and not self.serial_of(pid)
                and any(("." + pairing.CONNECT_TYPE) in s or ":" in s for s in rec.get("serials", []))]

    def watch_away(self):
        if self.away_phones() and adbmod.installed() and self.link_on():
            if not self.away_id:
                secs = AWAY_CHECK_SAVING if sessions.power_mode() == "saving" else AWAY_CHECK
                if not self.away_looked:
                    secs = AWAY_FIRST          # just gone (or the agent just started): look soon
                self.away_looked = True
                self.away_id = GLib.timeout_add_seconds(secs, self.on_away_check)
        else:
            self.away_looked = False
            if self.away_id:
                GLib.source_remove(self.away_id)
                self.away_id = 0

    def on_away_check(self):
        self.away_id = 0
        threading.Thread(target=self.away_worker, daemon=True).start()
        return False

    def away_worker(self, only=None):
        """Reach a paired phone that is away: by its announced name when the
        laptop's adb hears it, else at its last address (Wireless debugging
        keeps its port while it stays on; a restarted adb server does not
        always hear the announcement again, found 2026-12-08). ONLY: just
        that phone (Reconnect)."""
        live = {pid for pid in self.reg.phones if self.serial_of(pid)}
        found = set()
        for pid, name in pairing.away_targets(self.adb.mdns(), self.reg.phones, live):
            if only in (None, pid):
                found.add(pid)
                self.adb.connect(name)
        for pid in self.away_phones():
            address = self.reg.phones.get(pid, {}).get("address")
            if only in (None, pid) and pid not in found and address:
                self.adb.connect(address)
        idle(self.watch_away)

    def m_Reconnect(self, phone_id):
        """The Phone app's Reconnect: try now; say so if the phone cannot be reached."""
        self.need_phone(phone_id)
        if self.serial_of(phone_id):
            return

        def work():
            self.away_worker(only=phone_id)
            time.sleep(2)               # adb lists a new connection a moment later
            idle(self.reconnected, phone_id)
        threading.Thread(target=work, daemon=True).start()

    def reconnected(self, phone_id):
        if not self.serial_of(phone_id):
            name = self.reg.phones.get(phone_id, {}).get("name", "The phone")
            self.message("error", "%s could not be reached. Check that Wireless debugging is on and that it "
                         "is on the same Wi-Fi, or plug it in." % name)

    def check_auto_connect(self):
        """Once per connection: with auto-connect on (the companion's KiteOS
        tile) the phone is kept awake the whole time it is connected, not
        only while a window is open, so it neither sleeps nor locks by
        itself. A phone that went away is let go."""
        for pid in list(self.auto_checked):
            if not self.serial_of(pid):
                self.auto_checked.pop(pid)
                self.awake_connected.discard(pid)
                source = self.linked.pop(pid, None)
                if source is not None:
                    GLib.source_remove(source)
                if not any(p == pid for p, _ in self.sessions):
                    source = self.keepers.pop(pid, None)
                    if source is not None:
                        GLib.source_remove(source)
                self.sound_off(pid)             # the phone went: its sound with it
                self.unwatch_drops(pid)
                self.extras_off(pid)            # its notifications' stream, its clipboard
        for pid in self.live:
            serial = self.serial_of(pid)
            if serial and self.auto_checked.get(pid) != serial:
                self.auto_checked[pid] = serial
                # the connection moved (Wi-Fi to the cable or back): the
                # phone's sound, notifications and clipboard move with it
                # (found 2026-12-08: the sound stayed on Wi-Fi with the cable
                # in, and stuttered while the picture was smooth)
                if (self.sound.get(pid) or {}).get("serial") not in (None, serial):
                    self.sound_off(pid)
                self.extras_moved(pid, serial)
                if not self.reg.apps(pid) and pid not in self.refreshing:
                    # a phone taken into use for the first time: its apps
                    self.refreshing.add(pid)
                    threading.Thread(target=self.apps_worker, args=(pid, serial), daemon=True).start()
                threading.Thread(target=self.auto_connect_worker, args=(pid, serial), daemon=True).start()
                self.sound_on(pid, serial)      # the phone's sound here for the whole connection

    def auto_connect_worker(self, phone_id, serial):
        # its address for later (see away_worker): from the serial when it is
        # one, else as announced now
        rec = self.reg.phones.get(phone_id, {})
        address = serial if adbmod.valid_address(serial) else pairing.address_of(self.adb.mdns(), phone_id, rec)
        if address:
            idle(self.reg.set_address, phone_id, address)
        # the companion as new as this KiteOS Phone needs (owner, 2026-12-08:
        # an update of KiteOS Phone updates the phone's companion when it next
        # connects): one read of its version; installed only when older
        if self.ensure_companion(serial):
            # notifications (the companion as their listener, or no longer)
            # and the clipboard, as the settings say (extras.PhoneExtras)
            self.adb.run("shell", *companion.listener_args(self.settings.get("notifications", True)),
                         serial=serial, timeout=15)
            idle(self.extras_on, phone_id, serial)
        # the companion's state: auto-connect, its lock, who switches USB debugging
        rc, data, _ = self.adb.shell(serial, "content", "read", "--uri", companion.STATE_URI,
                                     timeout=15, binary=True)
        state = companion.read_state(data if rc == 0 else b"")
        # USB debugging on (owner, 2026-12-08: plugging in should move the
        # connection to the cable; with it off the phone offers only MTP on
        # the cable). Its first USB connection asks "Allow USB debugging?" on
        # the phone, once ("Always allow from this computer"). A companion
        # that switches it on with the cable itself is left to it (owner,
        # 2026-12-08: off when no cable is in).
        if adbmod.is_wifi(serial) and not state["usb_on_demand"]:
            rc, out, _ = self.adb.run("shell", "settings get global adb_enabled", serial=serial, timeout=10)
            if rc == 0 and out.strip() == "0":
                self.adb.run("shell", "settings put global adb_enabled 1", serial=serial, timeout=10)
        # the wallpaper, once per connection, for the phone's picture in the
        # Phone app (companion 1.0.26+; nothing on an older one or a live wallpaper)
        rc, data, _ = self.adb.shell(serial, "content", "read", "--uri", companion.WALLPAPER_URI,
                                     timeout=20, binary=True)
        if rc == 0 and companion.good_jpeg(data):
            path = registry.wallpaper_path(phone_id)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path + ".tmp", "wb") as f:
                f.write(data)
            os.replace(path + ".tmp", path)
            idle(self.changed)
        # the phone's own screen in dp, once per phone (its windows take its shape)
        if "screen" not in rec:
            rc, out, _ = self.adb.run("shell", "wm size; wm density", serial=serial, timeout=10)
            screen = sessions.parse_phone_screen(out) if rc == 0 else None
            if screen:
                idle(self.reg.set_screen, phone_id, list(screen))
        # the best codec, once per phone (its hardware encoders)
        if "codec" not in rec:
            codec = sessions.best_codec(sessions.parse_encoders(self.run_scrcpy_encoders(serial)))
            idle(self.reg.set_codec, phone_id, codec)
        # how large a picture its encoders take, once per phone; on its own,
        # so a phone slow to say it holds up nothing below
        if "encoder_limits" not in rec:
            threading.Thread(target=self.limits_worker, args=(phone_id, serial), daemon=True).start()
        # the link's delay, jitter and loss for the first window (six pings)
        if adbmod.is_wifi(serial):
            self.measure_link(phone_id)
        # the phone's Wi-Fi sending speed for the first app's bit rate (one read)
        if phone_id not in self.reading:
            self.reading.add(phone_id)
            self.status_worker(phone_id, serial)
        if state["lock"]:
            idle(self.link, phone_id)               # the companion keeps it awake itself
            if serial in self.companion_silent:
                idle(self.recheck_later, phone_id)  # its notifications and clipboard are still to start
            return
        if state["auto_connect"]:
            idle(self.keep_connected_awake, phone_id)
        # not linked yet (setup on the phone not finished, e.g. right after
        # pairing): ask again in a minute while it stays connected
        idle(self.recheck_later, phone_id)

    def recheck_later(self, phone_id):
        if phone_id in self.rechecks:
            return

        def again():
            self.rechecks.discard(phone_id)
            serial = self.serial_of(phone_id)
            if serial and (phone_id not in self.linked or serial in self.companion_silent):
                self.auto_checked.pop(phone_id, None)
                self.check_auto_connect()
            return False
        self.rechecks.add(phone_id)
        GLib.timeout_add_seconds(LINK_RENEW, again)

    def limits_worker(self, phone_id, serial):
        """The phone's encoder limits (encoder.py), kept with the phone: one
        read of about a second. A phone that does not answer is asked again
        when it next connects; one that answers without them is not."""
        if phone_id in self.reading_limits:
            return
        self.reading_limits.add(phone_id)
        try:
            rc, out, _ = self.adb.run("shell", "dumpsys", "media.player", serial=serial, timeout=20)
            if rc != 0 or "Media type" not in out:
                return
            found = {codec: encoder.parse(out, codec) for codec in ("h264", "h265")}
            idle(self.reg.set_encoder_limits, phone_id, {c: x.text() for c, x in found.items() if x})
        finally:
            self.reading_limits.discard(phone_id)

    def link(self, phone_id):
        """Tell the companion this computer is connected, and keep saying so."""
        if phone_id in self.linked or not self.serial_of(phone_id):
            return
        self.linked[phone_id] = GLib.timeout_add_seconds(LINK_RENEW, self.renew_link, phone_id)
        self.renew_link(phone_id)
        # managed sleep needs the companion's service (it holds the screen
        # while the phone is dark) and a companion new enough (extras_on)
        serial = self.serial_of(phone_id)
        if phone_id in self.companion_ok and serial:
            self.screen_on(phone_id, serial)

    def unlink(self, phone_id, serial):
        """Tell the companion this computer is going (its lock closes; a
        dark phone goes to sleep for real)."""
        source = self.linked.pop(phone_id, None)
        if source is not None:
            GLib.source_remove(source)
            self.screen_off(phone_id)
            if serial:
                self.adb.run("shell", *companion.disconnected_args(), serial=serial, timeout=5)

    def renew_link(self, phone_id):
        if phone_id not in self.linked:
            return False
        serial = self.serial_of(phone_id)
        if serial:
            import socket
            streaming = any(pid == phone_id for pid, _ in self.sessions)
            args = companion.connected_args(LINK_FOR, socket.gethostname(), streaming,
                                            vibrate=self.settings.get("vibrate", True),
                                            wifi_link=adbmod.is_wifi(serial), dark=phone_id in self.dark)
            threading.Thread(target=self.adb.run, args=("shell", *args),
                             kwargs={"serial": serial, "timeout": 15}, daemon=True).start()
        return True

    def keep_connected_awake(self, phone_id):
        if self.serial_of(phone_id):
            self.awake_connected.add(phone_id)
            self.keep_awake(phone_id)

    def keep_awake(self, phone_id):
        """While a window of the phone is open, the companion's keep-awake
        screen keeps the phone from sleeping (a locked phone sleeps about
        10 s after it is woken, and a sleeping one shows nothing). It is
        opened with the first window and renewed every AWAKE_RENEW s; it
        closes itself AWAKE_FOR s after the last renewal, so a crashed agent
        or a phone that went away cannot leave it up. Back on the phone
        closes it too, and renewing never opens it again: the person is
        using the phone."""
        serial = self.serial_of(phone_id)
        if not serial or phone_id in self.keepers or phone_id in self.linked:
            return                  # linked: the companion's lock keeps it awake
        if not any(pid == phone_id for pid, _ in self.sessions) and phone_id not in self.awake_connected:
            return
        self.keepers[phone_id] = GLib.timeout_add_seconds(AWAKE_RENEW, self.renew_awake, phone_id)
        self.awake_command(serial, "start")

    def renew_awake(self, phone_id):
        if phone_id not in self.keepers:
            return False
        serial = self.serial_of(phone_id)
        if serial:                  # away for now: it may come back in time
            self.awake_command(serial, "renew")
        return True

    def release_awake(self, phone_id):
        """No window of the phone is open: the keep-awake screen closes,
        unless the phone is kept awake while connected (auto-connect)."""
        if any(pid == phone_id for pid, _ in self.sessions) or phone_id in self.awake_connected:
            return
        source = self.keepers.pop(phone_id, None)
        if source is None:
            return
        GLib.source_remove(source)
        serial = self.serial_of(phone_id)
        if serial:
            self.awake_command(serial, "stop")

    # ------------------------------------------ the phone's screen timeout
    def hold_screen_timeout(self, phone_id):
        """The first window of the phone: its screen timeout at the longest
        (sessions.HELD_SCREEN_TIMEOUT), its own value kept on disk first.
        Not under managed sleep (owner, 2026-12-14: the phone keeps its own
        timeout): there the companion's ScreenBridge keeps the app displays
        from timing out (companion 1.0.42), so this is only for a phone whose
        companion setup is not finished."""
        serial = self.serial_of(phone_id)
        if not serial or phone_id in self.timeout_held or self.managed(phone_id):
            return
        if phone_id in self.timeout_restoring:      # the last value still going back: then
            GLib.timeout_add(500, lambda: (self.hold_screen_timeout(phone_id), False)[1])
            return
        self.timeout_held.add(phone_id)
        threading.Thread(target=self.run_hold_timeout, args=(phone_id, serial), daemon=True).start()

    def run_hold_timeout(self, phone_id, serial):
        path = sessions.held_timeout_file(phone_id)
        if not os.path.exists(path):            # (one left by a crash is the true one)
            rc, out, _ = self.adb.run("shell", "settings", "get", "system", "screen_off_timeout",
                                      serial=serial, timeout=15)
            own = sessions.parse_timeout(out) if rc == 0 else None
            if own is None or own == sessions.HELD_SCREEN_TIMEOUT:
                return
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as f:
                f.write("%d\n" % own)
        self.adb.run("shell", "settings", "put", "system", "screen_off_timeout",
                     str(sessions.HELD_SCREEN_TIMEOUT), serial=serial, timeout=15)

    def release_screen_timeout(self, phone_id, wait=False, managed=False):
        """No window of the phone is open (or after a crash, it connects
        again, or MANAGED: ScreenBridge took over with windows open): its own
        screen timeout back."""
        if phone_id in self.timeout_restoring:
            return
        if not managed and any(pid == phone_id for pid, _ in self.sessions):
            return
        self.timeout_held.discard(phone_id)
        serial = self.serial_of(phone_id)
        if not serial or not os.path.exists(sessions.held_timeout_file(phone_id)):
            return
        if wait:
            self.run_release_timeout(phone_id, serial, timeout=5)
            return
        self.timeout_restoring.add(phone_id)
        threading.Thread(target=self.run_release_timeout, args=(phone_id, serial), daemon=True).start()

    def run_release_timeout(self, phone_id, serial, timeout=15):
        path = sessions.held_timeout_file(phone_id)
        try:
            with open(path) as f:
                own = sessions.parse_timeout(f.read())
            if own is not None:
                rc, _, _ = self.adb.run("shell", "settings", "put", "system", "screen_off_timeout", str(own),
                                        serial=serial, timeout=timeout)
                if rc == 0:
                    os.remove(path)
        except OSError:
            pass
        finally:
            GLib.idle_add(self.timeout_restoring.discard, phone_id)

    def awake_command(self, serial, what):
        """Runs off the main loop: adb may take seconds on a slow link."""
        threading.Thread(target=self.run_awake, args=(serial, what), daemon=True).start()

    def run_awake(self, serial, what, timeout=15):
        if what == "start":
            self.ensure_companion(serial)   # without it the phone may sleep; nothing else breaks
        self.adb.run("shell", *companion.awake_args(what, AWAKE_FOR), serial=serial, timeout=timeout)

    # ----------------------------------------------------------- tracking
    def ensure_tracking(self):
        if self.tracker or not adbmod.installed() or not self.link_on():
            return
        if not self.remote_server:
            self.adb.start_server()
        try:
            launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDOUT_PIPE
                                                  | Gio.SubprocessFlags.STDERR_SILENCE)
            launcher.set_environ(["%s=%s" % kv for kv in self.adb.env.items()])
            self.tracker = launcher.spawnv([self.adb.path, "track-devices", "-l"])
        except GLib.Error as e:
            self.message("error", "adb would not start: %s" % e.message)
            return
        self.track_stream = Gio.DataInputStream.new(self.tracker.get_stdout_pipe())
        self.track_stream.read_bytes_async(4096, GLib.PRIORITY_DEFAULT, None, self.on_track)
        self.tracker.wait_async(None, self.on_tracker_end)

    def on_track(self, stream, res):
        try:
            data = stream.read_bytes_finish(res)
        except GLib.Error:
            return
        if not data or data.get_size() == 0:
            return
        devices = self.track_parser.feed(data.get_data().decode("utf-8", "replace"))
        if devices is not None:
            self.on_devices(devices)
        stream.read_bytes_async(4096, GLib.PRIORITY_DEFAULT, None, self.on_track)

    def on_tracker_end(self, proc, res):
        try:
            proc.wait_finish(res)
        except GLib.Error:
            pass
        if self.tracker is proc:
            self.tracker = None
            self.track_parser = adbmod.TrackParser()
            # adb server went away (killed, crashed): start again in a while if
            # anything still needs it
            if self.busy():
                GLib.timeout_add_seconds(5, lambda: (self.ensure_tracking(), False)[1])

    def on_devices(self, devices):
        self.devices = devices
        live = {}
        present = set()
        ask = []
        active = self.active_phone()
        for d in devices:
            present.add(d["serial"])
            pid = self.reg.find_by_serial(d["serial"])
            if pid is not None and pid != active:
                continue            # another paired phone: not in use now (one at a time)
            if pid is None:
                if d["state"] == "device":
                    # allowed on the phone since: ask who it is (a known
                    # second phone is not asked again until one is forgotten)
                    if self.unknown.get(d["serial"]) != "second-phone":
                        self.unknown.pop(d["serial"], None)
                        if d["serial"] not in self.identifying:
                            self.identifying.add(d["serial"])
                            ask.append(d)
                elif d["state"] == "unauthorized":
                    self.unknown[d["serial"]] = "unauthorized"
                elif d["state"] == "no-permissions":
                    self.unknown[d["serial"]] = "no-permissions"
                continue
            best = live.get(pid)
            # USB beats Wi-Fi (unless the owner chose Wi-Fi with the cable in);
            # a working connection beats an offline one
            cable_first = self.settings.get("prefer_cable", True)

            def rank_of(x):
                return (x["state"] == "device", (not x["wifi"]) if cable_first else x["wifi"])
            rank = rank_of(d)
            if best is None or rank > rank_of(best):
                live[pid] = {"serial": d["serial"], "state": d["state"], "wifi": d["wifi"]}
        for s in list(self.unknown):
            if s not in present:
                self.unknown.pop(s)
        self.live = live
        # a timeout held when the agent last ended badly goes back now
        for pid, d in live.items():
            if d["state"] == "device" and pid not in self.timeout_held and \
                    os.path.exists(sessions.held_timeout_file(pid)):
                self.release_screen_timeout(pid)
        self.check_auto_connect()
        self.watch_away()
        self.update_launchers()
        self.changed()
        if self.waiting:
            self.start_waiting()
        for d in ask:
            threading.Thread(target=self.identify_worker, args=(d,), daemon=True).start()

    def identify_worker(self, dev):
        serial = dev["serial"]
        rc, out, _ = self.adb.run("shell", "getprop ro.serialno; getprop ro.product.model; "
                                  "getprop ro.build.version.release; settings get global device_name",
                                  serial=serial, timeout=15)
        lines = (out.splitlines() + ["", "", "", ""])[:4] if rc == 0 else ["", "", "", ""]
        idle(self.identified, dev, [x.strip() for x in lines])

    def identified(self, dev, props):
        serial = dev["serial"]
        self.identifying.discard(serial)
        serialno, model, android, devname = props
        if not serialno and not model:
            return              # it went away while we asked; the next list tries again
        pid = registry.phone_id_for(serialno, serial)
        name = devname if devname and devname != "null" else model
        guid = ""
        if self.pairing and self.pairing.get("guid"):
            guid = self.pairing["guid"]
        new = pid not in self.reg.phones
        pairing_now = bool(self.pairing and self.pairing.get("status") in ("waiting", "connecting", "pairing"))
        self.reg.add(pid, name, serial, android, guid)
        if new and (pairing_now or len(self.reg.phones) == 1):
            # paired just now (or the first phone): the one in use
            self.just_paired.add(pid)               # open the companion's setup there
            if pid != self.active_phone():
                self.use_phone(pid)
        elif new:
            # a phone that allowed this computer over its cable while another
            # is in use: paired, not taken into use (one at a time)
            self.message("info", "%s is paired too. Choose it in Quick settings or the Phone app to use "
                         "it." % (name or "A phone"), True)
            self.changed()
            return
        if self.pairing and self.pairing.get("status") in ("connecting", "pairing"):
            self.pairing["status"] = "done"
            self.message("paired", name or "Phone")
            GLib.timeout_add_seconds(3, self.clear_pairing)
        self.on_devices(self.devices)
        # A new phone's app list straight away (installs the companion)
        if not self.reg.apps(pid) and pid not in self.refreshing:
            self.refreshing.add(pid)
            threading.Thread(target=self.apps_worker, args=(pid, serial), daemon=True).start()

    def clear_pairing(self):
        if self.pairing and self.pairing.get("status") in ("done", "failed"):
            self.pairing = None
            self.changed()
        return False

    def serial_of(self, phone_id):
        live = self.live.get(phone_id)
        return live["serial"] if live and live["state"] == "device" else None

    # ------------------------------------------------------------ pairing
    def pair_fail(self, text):
        if self.pairing:
            self.pairing["status"] = "failed"
            self.pairing["error"] = text
        self.changed()
        GLib.timeout_add_seconds(30, self.clear_pairing)

    def pair_status(self, status, **extra):
        if self.pairing:
            self.pairing["status"] = status
            self.pairing.update(extra)
            self.changed()

    def pair_worker(self, name, pw, cancel):
        deadline = time.monotonic() + pairing.TIMEOUT
        addr = None
        while not cancel.is_set() and time.monotonic() < deadline:
            addr = pairing.find_service(self.adb.mdns(), name)
            if addr:
                break
            cancel.wait(1.0)
        if cancel.is_set():
            return
        if not addr:
            idle(self.pair_fail, "The phone was not found. Both need to be on the same Wi-Fi network, "
                                 "and the network must let devices see each other.")
            return
        idle(self.pair_status, "pairing")
        guid = self.adb.pair(addr, pw)
        if not guid:
            idle(self.pair_fail, "The phone refused to pair. Try again with a new code.")
            return
        idle(self.pair_status, "connecting", guid=guid if guid != "paired" else "")
        self.connect_after_pair(guid, addr.rsplit(":", 1)[0], cancel)

    def code_worker(self, address, code, cancel):
        guid = self.adb.pair(address, code)
        if cancel.is_set():
            return
        if not guid:
            idle(self.pair_fail, "The phone refused the code. Codes change each time: use the one showing now.")
            return
        idle(self.pair_status, "connecting", guid=guid if guid != "paired" else "")
        self.connect_after_pair(guid, address.rsplit(":", 1)[0], cancel)

    def connect_after_pair(self, guid, host, cancel):
        """After pairing the phone offers a connection under the same name
        (adb usually connects by itself; this makes sure)."""
        deadline = time.monotonic() + 30
        while not cancel.is_set() and time.monotonic() < deadline:
            for inst, addr in pairing.connect_services(self.adb.mdns()).items():
                if (guid != "paired" and inst.startswith(guid)) or addr.rsplit(":", 1)[0] == host:
                    if any(d["serial"] in (addr, inst) or d["serial"].startswith(inst)
                           for d in self.devices if d["state"] == "device"):
                        return
                    if self.adb.connect(addr):
                        return
            cancel.wait(1.0)
        if not cancel.is_set():
            idle(self.pair_fail, "Paired, but the phone did not connect. On the phone: Wireless debugging "
                                 "> IP address & Port, then Connect by address here.")

    # ---------------------------------------------------------- app lists
    def apps_worker(self, phone_id, serial):
        apps, source, icons = None, "", {}
        try:
            apps, icons = self.catalog_from_companion(phone_id, serial)
            source = "companion"
        except Failure:
            apps = None
            if serial in self.companion_silent and self.reg.apps(phone_id):
                # the link dropped for a moment: the list it has is better
                # than one without the companion's names and icons
                idle(self.apps_kept, phone_id)
                return
        if apps is None:
            rc, out, err = self.run_scrcpy_list(serial)
            apps = sessions.parse_list_apps(out + "\n" + err) if rc == 0 else []
            source = "scrcpy"
        idle(self.apps_done, phone_id, apps, source, icons)

    def apps_kept(self, phone_id):
        """Refreshing ended without an answer: the apps stay as they were."""
        self.refreshing.discard(phone_id)
        if phone_id in self.reg.phones:
            self.message("error", "The phone did not answer. Try again in a moment.")
        self.changed()

    def ensure_companion(self, serial):
        """The companion is on the phone and new enough, installing it if
        not. False when it is not there and cannot be installed, and when the
        phone did not say (then its serial is in companion_silent: to be
        asked again later). Never on the main loop: it may wait."""
        def ask(*more):
            return self.adb.run("shell", "pm", "list", "packages", "--show-versioncode", *more, companion.PACKAGE,
                                serial=serial, timeout=15)
        rc, out, err = ask()
        if rc != 0:
            time.sleep(COMPANION_AGAIN)     # the link was only just up, or dropped for a moment
            # (a phone may refuse to list a second user's apps: only the owner's)
            rc, out, err = ask("--user", "0")
        if rc != 0:
            # not known is not "not installed": nothing is installed over a
            # link that does not answer
            self.companion_silent.add(serial)
            print("kite-phoned: companion: the phone did not say its version (%s)"
                  % registry.clean_text(err or out), file=sys.stderr, flush=True)
            return False
        self.companion_silent.discard(serial)
        version = companion.parse_version(out)
        ok = version >= companion.MIN_VERSION or (
            os.path.isfile(companion.APK) and self.adb.install(serial, companion.APK))
        if ok:
            # auto-connect (the KiteOS tile); harmless when already granted,
            # refused by a companion too old to ask for it
            self.adb.run("shell", *companion.grant_args(), serial=serial, timeout=15)
            # the wallpaper, for the phone's picture in the Phone app
            self.adb.run("shell", *companion.wallpaper_grant_args(), serial=serial, timeout=15)
        return ok

    def catalog_from_companion(self, phone_id, serial):
        if not self.ensure_companion(serial):
            raise Failure("NoCompanion", "no companion")
        if phone_id in self.just_paired:
            # first pairing: the companion is installed and allowed; its setup
            # opens now, not after the icons (minutes over Wi-Fi)
            self.just_paired.discard(phone_id)
            self.adb.run("shell", *companion.setup_args(), serial=serial, timeout=15)
        rc, data, _ = self.adb.shell(serial, "content", "read", "--uri", companion.CATALOG_URI,
                                     timeout=30, binary=True)
        apps = companion.parse_catalog(data) if rc == 0 else None
        if apps is None:
            raise Failure("NoCompanion", "no catalogue")
        old = {a["package"]: a.get("icon_hash", "") for a in self.reg.apps(phone_id)}
        folder = registry.icons_dir(phone_id)
        need = [a["package"] for a in apps if registry.valid_package(a["package"]) and not (
            old.get(a["package"]) == a["icon_hash"] and a["icon_hash"] and
            os.path.isfile(os.path.join(folder, a["package"] + ".png")))]
        icons = {}
        bundles = True
        for i in range(0, len(need), companion.ICONS_AT_ONCE):
            part = need[i:i + companion.ICONS_AT_ONCE]
            if bundles:
                # many icons in one read (one round trip, one start of the reader on the phone)
                rc, data, _ = self.adb.shell(serial, "content", "read", "--uri", companion.icons_uri(part),
                                             timeout=60, binary=True)
                got = companion.parse_icon_bundle(data) if rc == 0 else {}
                icons.update({p: png for p, png in got.items() if p in part})
                if got:
                    continue
                bundles = False         # an older companion: one icon a read
            for pkg in part:
                rc, png, _ = self.adb.shell(serial, "content", "read", "--uri", companion.icon_uri(pkg),
                                            timeout=10, binary=True)
                if rc == 0 and companion.good_png(png):
                    icons[pkg] = png
        return apps, icons

    def run_scrcpy_encoders(self, serial):
        import subprocess
        env = sessions.scrcpy_env(os.environ, "x", "x.x", self.adb.path,
                                  server_path=adbmod.tool("scrcpy-server"))
        env.pop("SDL_APP_ID", None)
        try:
            p = subprocess.run([adbmod.tool("scrcpy"), "--serial=" + serial, "--list-encoders"],
                               capture_output=True, timeout=60, env=env)
        except (OSError, subprocess.TimeoutExpired):
            return ""
        return p.stdout.decode("utf-8", "replace") + p.stderr.decode("utf-8", "replace")

    def run_scrcpy_list(self, serial):
        import subprocess
        env = sessions.scrcpy_env(os.environ, "x", "x.x", self.adb.path)
        env.pop("SDL_APP_ID", None)
        try:
            p = subprocess.run([adbmod.tool("scrcpy"), "--serial=" + serial, "--list-apps"],
                               capture_output=True, timeout=60, env=env)
        except (OSError, subprocess.TimeoutExpired) as e:
            return 1, "", str(e)
        return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")

    def apps_done(self, phone_id, apps, source, icons):
        self.refreshing.discard(phone_id)
        if phone_id not in self.reg.phones:
            return                  # forgotten meanwhile
        if apps:
            folder = registry.icons_dir(phone_id)
            os.makedirs(folder, exist_ok=True)
            for pkg, png in icons.items():
                tmp = os.path.join(folder, ".%s.tmp" % pkg)
                with open(tmp, "wb") as f:
                    f.write(png)
                os.replace(tmp, os.path.join(folder, pkg + ".png"))
            saved = self.reg.save_apps(phone_id, apps, source)
            # every app gets a launcher: Start's "Apps on <phone>" section
            sessions.sync_launchers(phone_id, saved, self.reg.phones[phone_id].get("name", "Phone"))
        else:
            self.message("error", "The phone's apps could not be read. Unlock the phone and try again.")
        self.changed()

    # ----------------------------------------------------------- sessions
    def spawn(self, s):
        if s.codec is None:
            s.codec = self.reg.phones.get(s.phone_id, {}).get("codec", "h264")
        follow = s.package not in sessions.kept_phone_size()
        s.own = self.own_window_for(s.codec)
        program = sessions.OWN_WINDOW if s.own else adbmod.tool("scrcpy")
        env = sessions.scrcpy_env(os.environ, s.phone_id, s.package, self.adb.path,
                                  server_path=adbmod.tool("scrcpy-server"))
        scale, room = sessions.screen()
        # managed sleep runs the phone's panel; a window's own "screen off"
        # would switch it on again when the window closes
        screen_off = self.settings["screen_off"] and not self.managed(s.phone_id)
        if s.own:
            # the phone draws fewer pixels (the window's quality); the window
            # keeps its size in points
            if s.quality is None:
                s.quality = sessions.default_quality(scale, self.settings.get("quality", 0))
            scale = sessions.own_draw_scale(scale, s.quality)
            env["KITE_PHONE_DRAW"] = "%.4f" % scale
            env["KITE_PHONE_QUALITY"] = "%d" % s.quality
        how = self.stream_settings(s.phone_id)
        phone = self.phone_screen(s.phone_id)
        size, window = sessions.new_display(phone, scale, room, follow=follow and s.package != sessions.SCREEN)
        # no more pixels than the phone's encoder takes at this frame rate;
        # the own window opens as large in points, and works its size out
        # again from the same limits at every resize
        limits = encoder.for_power(self.limits_of(s.phone_id, s.codec), sessions.power_mode())
        s.max_fps, s.encode_error = how.get("fps", 0), None
        s.asked = sessions.pixels(size, window)
        if limits:
            env["KITE_PHONE_LIMITS"] = limits.text()
            wanted = s.asked
            if window:
                window = limits.largest(*window, s.max_fps, turns=True)
            else:
                size = encoder.capped_display(size, limits, s.max_fps)
            s.asked = sessions.pixels(size, window)
            if s.asked != wanted:
                env["KITE_PHONE_POINTS"] = "%dx%d" % tuple(max(1, round(v / scale)) for v in wanted)
        if window and max(window) > max(phone[:2]):
            s.asked = tuple(phone[:2])          # the phone's own picture is never enlarged
        if s.package == sessions.SCREEN and not window:
            # a phone that did not say its screen's size: at most what fits
            # of a usual shape
            s.asked = None
            env.pop("KITE_PHONE_POINTS", None)
            window = limits.largest(2160, 3840, s.max_fps, turns=True) if limits else None
        if s.package == sessions.SCREEN:
            argv = [program] + sessions.mirror_args(
                s.serial, s.label, sessions.power_mode(), window=window, screen_off=screen_off,
                codec=s.codec, encoder_options=s.encoder_options, **how)
        else:
            argv = [program] + sessions.scrcpy_args(
                s.serial, s.package, s.label, sessions.power_mode(), audio=s.audio, restart=s.restarted,
                size=size, window=window, screen_off=screen_off,
                codec=s.codec, encoder_options=s.encoder_options, **how)
        # into a pipe scrcpy keeps its lines until 4 KB are full: the frame
        # rate (once a second) came minutes late; line by line instead
        argv = sessions.line_buffered(argv)
        launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_MERGE)
        launcher.set_environ(["%s=%s" % kv for kv in env.items()])
        self.await_window(s)
        try:
            s.proc = launcher.spawnv(argv)
        except GLib.Error as e:
            self.await_no_more(s)
            self.sessions.pop((s.phone_id, s.package), None)
            self.message("error", "The app could not be opened: %s" % e.message)
            return
        s.started = time.monotonic()
        s.log = ""
        stream = Gio.DataInputStream.new(s.proc.get_stdout_pipe())
        s.lines = stream
        stream.read_line_async(GLib.PRIORITY_DEFAULT, None, self.on_session_line, s)
        s.proc.wait_async(None, self.on_session_end, s)

    def limits_of(self, phone_id, codec):
        """encoder.Limits for a window of the phone: what its encoder says, or
        less once it failed at that (smaller); None when it has not said."""
        return self.encoder_less.get((phone_id, codec)) or self.reg.encoder_limits(phone_id, codec)

    def smaller(self, s):
        """The stream ended: did the phone's encoder fail at the picture's
        size? Then every window of the phone asks for at most three quarters
        of that load from now on (until the agent ends), and True: open this
        one again. False when it was something else (a pulled cable leaves no
        encoder's words), the picture was small already, or it was made
        smaller encoder.SHRINK_MOST times."""
        if s.encode_error is None or s.shrunk >= encoder.SHRINK_MOST or s.on_phone is not None or s.handing:
            return False
        when, size = s.encode_error
        if time.monotonic() - when > ENCODE_ERROR_FOR or not size or encoder.blocks(*size) <= encoder.SMALL_BLOCKS:
            return False
        s.shrunk += 1
        limits = self.limits_of(s.phone_id, s.codec) or encoder.UNKNOWN
        self.encoder_less[(s.phone_id, s.codec)] = limits.below(*size, s.max_fps)
        print("kite-phoned: %s: the phone could not encode %dx%d (%s): smaller now"
              % (s.package, size[0], size[1], s.codec), file=sys.stderr, flush=True)
        return True

    def own_window_for(self, codec):
        """Whether CODEC opens in KiteOS Phone's own window: asked once
        (about half a second), then known until the agent ends."""
        if codec not in self.own_window:
            self.own_window[codec] = sessions.own_window_works(codec)
        return self.own_window[codec]

    def spawn_measured(self, s):
        """Over Wi-Fi: the link measured again just before the stream starts
        (about a second, while the launch window shows), now that the phone's
        Wi-Fi saves no power (renew_link asked the companion): measured
        while it saved power, a 390 Mbit/s 5 GHz link pinged 12 to 777 ms and
        got a fair link's settings. A cable starts at once."""
        if not (self.live.get(s.phone_id) or {}).get("wifi"):
            self.spawn(s)
            return

        def work():
            time.sleep(MEASURE_AFTER)           # the companion's low-latency Wi-Fi takes a moment
            self.measure_link(s.phone_id)
            idle(lambda: self.sessions.get((s.phone_id, s.package)) is s and self.spawn(s))
        threading.Thread(target=work, daemon=True).start()

    # ---- the launch window (kite-phone-splash) ----
    def splash(self, s):
        """The app's icon at once, with a turning ring and no window round it:
        the phone takes a second or more to start the app, and a click should
        never be met with nothing. Ended when the app's own window opens
        (window_opened), by scrcpy ending, or after SPLASH_MAX s."""
        icon = os.path.join(registry.icons_dir(s.phone_id), s.package + ".png")
        # the size the app's window will have: the icon comes up in its middle
        argv = [SPLASH, "--size=%dx%d" % tuple(self.phone_dp(s.phone_id) or sessions.PHONE_DP),
                sessions.app_id(s.phone_id, s.package), s.label]
        if os.path.isfile(icon):
            argv.append(icon)
        try:
            s.splash = Gio.Subprocess.new(argv, Gio.SubprocessFlags.NONE)
        except GLib.Error:
            s.splash = None
            return
        s.splash_until = time.monotonic() + SPLASH_MAX
        GLib.timeout_add(SPLASH_LOOK_MS, self.look_for_window, s)

    def is_app_window(self, s, view):
        """Is VIEW the app's own window? It has the launch window's app id,
        from another process."""
        mine = str(s.splash.get_identifier() or "") if s.splash else ""
        return view.get("app-id") == sessions.app_id(s.phone_id, s.package) and str(view.get("pid")) != mine

    def await_window(self, s):
        """The app's window goes to the right side of the screen the moment
        it opens (sidecard.py). Not the phone's own screen (SCREEN)."""
        self.await_no_more(s)
        if s.package == sessions.SCREEN:
            return
        try:
            s.awaited = sidecard.first(sidecard.compositor(), lambda v: self.is_app_window(s, v),
                                       lambda v: self.window_opened(s, v))
        except Exception:               # no compositor IPC: it opens where Wayfire puts it
            s.awaited = None

    @staticmethod
    def await_no_more(s):
        watch, s.awaited = s.awaited, None
        if watch is not None:
            watch.close()

    def window_opened(self, s, view):
        """The app's own window is there: to its place, and the launch
        window ends."""
        self.await_no_more(s)
        try:
            wf = sidecard.compositor()
            sidecard.put(wf, view)
            getattr(wf, "order", wf.call)("window-rules/focus-view", {"id": view["id"]})     # (order: from kite-shell 2.1.89)
        except Exception:
            pass
        self.end_splash(s, delay_ms=SPLASH_AFTER_MS)

    def look_for_window(self, s):
        """While the launch window is up (only then): has the app's own
        window opened without await_window hearing of it?"""
        proc = s.splash
        if proc is None:
            return False
        if time.monotonic() > s.splash_until:
            self.end_splash(s)
            return False
        try:
            app = next((v for v in sidecard.compositor().views() if self.is_app_window(s, v)), None)
            if app:
                self.window_opened(s, app)
                return False
        except Exception:               # no compositor IPC: the time limit ends it
            pass
        return True

    def end_splash(self, s, delay_ms=0):
        proc, s.splash = getattr(s, "splash", None), None
        if proc is None:
            return
        if delay_ms:
            # the window maps a moment after its first texture
            GLib.timeout_add(delay_ms, lambda: (proc.send_signal(signal.SIGTERM), False)[1])
        else:
            proc.send_signal(signal.SIGTERM)

    def phone_screen(self, phone_id):
        sc = (self.reg.phones.get(phone_id) or {}).get("screen")
        return tuple(sc) if isinstance(sc, list) and len(sc) == 3 else None

    def phone_dp(self, phone_id):
        sc = self.phone_screen(phone_id)
        return sessions.phone_screen_dp(sc) if sc else None

    def stream_settings(self, phone_id):
        """Frame rate, bit rate and video buffer for the connection as last
        measured (sessions.stream_profile); a measurement older than
        QUALITY_FRESH s is taken again for the next window."""
        live = self.live.get(phone_id) or {}
        how = "wifi" if live.get("wifi") else "cable"
        phone = (self.status.get(phone_id) or {}).get("phone") or {}
        q = self.quality.get(phone_id)
        if how == "wifi" and (not q or time.monotonic() - q["time"] > QUALITY_FRESH):
            threading.Thread(target=self.measure_link, args=(phone_id,), daemon=True).start()
        mode = sessions.power_mode()
        # the slower Wi-Fi leg: the phone's or this computer's own (owner, 2026-12-12)
        host = self.host_link if how == "wifi" else None
        fps, rate, buffer_ms = sessions.stream_profile(mode, how, phone.get("wifi_link"), q, host,
                                                       self.settings.get("max_fps", 0))
        audio_rate, audio_buffer_ms = sessions.audio_settings(
            how, sessions.slower_link(phone.get("wifi_link"), host), q, buffer_ms, mode)
        return {"fps": fps, "rate": rate, "buffer_ms": buffer_ms,
                "audio_rate": audio_rate, "audio_buffer_ms": audio_buffer_ms}

    def measure_link(self, phone_id):
        """Six pings to the phone over Wi-Fi (about a second): its delay,
        jitter and loss for stream_profile, and each round trip, kept with
        the last few minutes' for the video buffer (pooled_quality). This
        computer's own Wi-Fi link is read with it (sessions.host_wifi, one
        `iw` call): the pings cross it, its speed and band are not in them."""
        import subprocess
        idle(setattr, self, "host_link", sessions.host_wifi())
        address = (self.reg.phones.get(phone_id) or {}).get("address") or ""
        host = address.rsplit(":", 1)[0]
        if not host:
            return
        try:
            p = subprocess.run(["ping", "-n", "-c", "6", "-i", "0.2", "-W", "1", host], env=sessions.english(),
                               capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            return
        q = sessions.parse_ping(p.stdout)
        if q:
            idle(self.keep_link_measure, phone_id, q, time.monotonic())

    def keep_link_measure(self, phone_id, q, now):
        history = [(t, x) for t, x in self.link_history.get(phone_id, [])
                   if now - t <= sessions.LINK_MEMORY] + [(now, q)]
        self.link_history[phone_id] = history
        pooled = sessions.pooled_quality(history, now)
        pooled["time"] = now
        self.quality[phone_id] = pooled

    def measure_while_streaming(self, s):
        """While a window streams over Wi-Fi, the link is measured again once
        it is QUALITY_FRESH s old (six pings a minute: the radio is busy with
        the stream anyway), so the next window's buffer follows what the
        link did lately. Driven by scrcpy's frame-rate lines, no timer."""
        pid = s.phone_id
        if pid in self.measuring or not (self.live.get(pid) or {}).get("wifi"):
            return
        q = self.quality.get(pid)
        if q and time.monotonic() - q["time"] <= QUALITY_FRESH:
            return
        self.measuring.add(pid)

        def work():
            try:
                self.measure_link(pid)
            finally:
                idle(self.measuring.discard, pid)
        threading.Thread(target=work, daemon=True).start()

    def on_session_line(self, stream, res, s):
        try:
            line, _len = stream.read_line_finish_utf8(res)
        except GLib.Error:
            return
        if line is None or s.lines is not stream:
            return                      # ended, or opened again: its old words are not the new one's
        self.session_line(s, line)
        stream.read_line_async(GLib.PRIORITY_DEFAULT, None, self.on_session_line, s)

    def session_line(self, s, line):
        """One line from a window: its frame rate, a quality step chosen in
        its menu (the window reopens at it, as the fit switch does), or
        anything else for the log."""
        fps = sessions.fps_of(line)
        quality = sessions.quality_of(line)
        size = sessions.size_of(line)
        if fps is not None:
            s.fps, s.fps_at = fps, time.monotonic()     # not kept in the log: it would push errors out
            self.measure_while_streaming(s)
        elif quality is not None:
            if quality != s.quality and s.proc and not s.closing:
                s.quality = quality
                s.closing = s.reopen = True
                s.proc.send_signal(signal.SIGTERM)
        elif size is not None:
            s.asked = size
        else:
            if sessions.ENCODE_ERROR in line:
                # the size it failed at: the largest of its tries just now
                # (the window may be asking for a smaller one already)
                now, sizes = time.monotonic(), [s.asked] if s.asked else []
                if s.encode_error and s.encode_error[1] and now - s.encode_error[0] <= ENCODE_ERROR_FOR:
                    sizes.append(s.encode_error[1])
                s.encode_error = (now, max(sizes, key=lambda x: encoder.blocks(*x), default=None))
            s.log = (s.log + line + "\n")[-8192:]

    def on_session_end(self, proc, res, s):
        try:
            proc.wait_finish(res)
        except GLib.Error:
            pass
        ok = proc.get_if_exited() and proc.get_exit_status() == 0
        if (s.own and not s.closing and proc.get_if_exited()
                and proc.get_exit_status() == sessions.OWN_WINDOW_NO_PICTURE):
            # the graphics chip could not show it: scrcpy, now and from now on
            self.own_window[s.codec] = False
            s.serial = self.serial_of(s.phone_id) or s.serial
            self.spawn(s)
            return
        self.await_no_more(s)
        self.end_splash(s)
        quick = time.monotonic() - s.started < sessions.QUICK_FAIL
        key = (s.phone_id, s.package)
        if not ok and not s.closing and self.serial_of(s.phone_id) and self.smaller(s):
            # its size was too much for the phone, not its codec or options
            s.serial = self.serial_of(s.phone_id)
            self.spawn(s)
            return
        if not ok and not s.closing and quick and s.encoder_options and self.serial_of(s.phone_id):
            # the phone's encoder may refuse sessions.ENCODER_OPTIONS: once
            # without them, before anything else is given up
            s.encoder_options = False
            s.serial = self.serial_of(s.phone_id)
            self.spawn(s)
            return
        if not ok and not s.closing and quick and not s.restarted and self.serial_of(s.phone_id):
            s.restarted = True
            s.serial = self.serial_of(s.phone_id)
            if s.codec == "h265":
                # the phone's H.265 did not work: H.264 now, and from now on
                s.codec = "h264"
                self.reg.set_codec(s.phone_id, "h264")
            self.spawn(s)
            return
        if self.sessions.get(key) is s:
            del self.sessions[key]
            self.release_awake(s.phone_id)
            self.release_screen_timeout(s.phone_id)
            # closed here: closed on the phone too, not left in its recent apps
            serial = self.serial_of(s.phone_id)
            if serial and s.package == sessions.SCREEN:
                # the mirror closed: the companion's lock comes back
                threading.Thread(target=self.adb.run, args=("shell", *companion.mirror_args(False)),
                                 kwargs={"serial": serial, "timeout": 15}, daemon=True).start()
                self.screen_say(s.phone_id, companion.SCREEN_DARK)     # locked and dark again
            elif serial and not s.reopen:
                threading.Thread(target=self.close_on_phone, args=(serial, s.package, s.on_phone is not None),
                                 daemon=True).start()
                if s.on_phone is not None:
                    self.screen_say(s.phone_id, companion.SCREEN_DARK)     # it was lit for the protected video
            if not any(p == s.phone_id and pkg != sessions.SCREEN for p, pkg in self.sessions):
                self.unwatch_drops(s.phone_id)
            if s.on_phone is not None:
                self.message("info", "%s is closed." % s.label)
            if not any(p == s.phone_id for p, _ in self.sessions):
                if s.phone_id in self.linked:
                    self.renew_link(s.phone_id)     # the last window went: the phone's Wi-Fi may save power
        if not ok and not s.closing:
            self.message("error", "%s: %s" % (s.label, sessions.failure_reason(s.log)), notify=True)
        if s.reopen and key not in self.sessions and self.serial_of(s.phone_id):
            self.start_session(s.phone_id, s.package, self.serial_of(s.phone_id), quality=s.quality)
        self.last_call = time.monotonic()
        self.changed()

    # --------------------------------------------- protected videos (DRM)
    def watch_drops(self, phone_id, serial):
        """While any app window of the phone is open: the phone's log, only
        InputDispatcher's warnings, to hear when Android drops our input to
        a protected window (sessions.DROPPED_RE). Battery: an idle logcat on
        the phone, which wakes only for such a warning; no polling."""
        if phone_id in self.drop_watch:
            return
        argv = [self.adb.path, "-s", serial, "logcat", "-T", "1", "-v", "brief", "InputDispatcher:W", "*:S"]
        env = dict(adbmod.own_server(os.environ))
        try:
            launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
            launcher.set_environ(["%s=%s" % kv for kv in env.items()])
            proc = launcher.spawnv(argv)
        except (GLib.Error, TypeError):
            return
        entry = {"proc": proc, "lines": 0}
        self.drop_watch[phone_id] = entry
        stream = Gio.DataInputStream.new(proc.get_stdout_pipe())

        def on_line(src, res):
            try:
                line, _len = src.read_line_finish_utf8(res)
            except GLib.Error:
                line = None
            if line is None or self.drop_watch.get(phone_id) is not entry:
                if self.drop_watch.get(phone_id) is entry:
                    del self.drop_watch[phone_id]
                return
            entry["lines"] += 1
            # (-T 1 starts with the newest line already in the log: an old one)
            pkg = sessions.dropped_package(line) if entry["lines"] > 1 else None
            if pkg:
                self.to_phone(phone_id, pkg)
            src.read_line_async(GLib.PRIORITY_DEFAULT, None, on_line)
        stream.read_line_async(GLib.PRIORITY_DEFAULT, None, on_line)

    def unwatch_drops(self, phone_id):
        entry = self.drop_watch.pop(phone_id, None)
        if entry:
            try:
                entry["proc"].send_signal(signal.SIGTERM)
            except GLib.Error:
                pass

    def to_phone(self, phone_id, package):
        """The app shows a protected video and Android drops our input: it
        goes to the phone's own screen (lit, to be unlocked there) so the
        owner scrolls on there; back here when it is no longer protected
        (owner, 2026-12-08)."""
        s = self.sessions.get((phone_id, package))
        serial = self.serial_of(phone_id)
        if s is None or s.on_phone is not None or s.handing or not serial:
            return
        s.handing = True

        def work():
            rc, out, _ = self.adb.run("shell", "dumpsys input", serial=serial, timeout=15)
            wins = [w for w in sessions.app_windows(out if rc == 0 else "", package) if w["display"] != 0]
            if not wins:
                idle(setattr, s, "handing", False)
                return
            task, display = wins[0]["task"], wins[0]["display"]
            self.adb.run("shell", *companion.mirror_args(True), serial=serial, timeout=10)
            self.adb.run("shell", "input keyevent KEYCODE_WAKEUP; am display move-stack %d 0" % task,
                         serial=serial, timeout=15)
            idle(self.screen_say, phone_id, companion.SCREEN_LIGHT)     # the owner must see it there
            idle(self.on_phone_now, s, task, display)
        threading.Thread(target=work, daemon=True).start()

    def on_phone_now(self, s, task, display):
        s.handing = False
        s.on_phone = {"task": task, "display": display, "since": time.monotonic()}
        self.message("info", "%s is showing a protected video, which cannot be shown here: unlock your "
                     "phone and carry on there. It comes back here when the next video can be." % s.label,
                     notify=True)
        GLib.timeout_add_seconds(ON_PHONE_CHECK, self.check_on_phone, s)

    def check_on_phone(self, s):
        """Every ON_PHONE_CHECK s while the app is on the phone's screen:
        back to its window here once it is no longer protected. After
        ON_PHONE_MAX s it is left on the phone (and looked at no more)."""
        if s.on_phone is None or self.sessions.get((s.phone_id, s.package)) is not s:
            return False
        serial = self.serial_of(s.phone_id)
        if not serial:
            return False
        if time.monotonic() - s.on_phone["since"] > ON_PHONE_MAX:
            s.on_phone = None
            return False
        if s.handing:
            return True
        s.handing = True

        def work():
            rc, out, _ = self.adb.run("shell", "dumpsys input", serial=serial, timeout=15)
            wins = sessions.app_windows(out if rc == 0 else "", s.package)
            if rc != 0 or any(w["sensitive"] for w in wins) or s.on_phone is None:
                idle(setattr, s, "handing", False)
                return
            self.adb.run("shell", "am display move-stack %d %d" % (s.on_phone["task"], s.on_phone["display"]),
                         serial=serial, timeout=15)
            self.adb.run("shell", *companion.mirror_args(False), serial=serial, timeout=10)
            idle(self.screen_say, s.phone_id, companion.SCREEN_DARK)     # locked and dark again
            idle(self.back_here, s)
        threading.Thread(target=work, daemon=True).start()
        return True

    def back_here(self, s):
        s.handing = False
        s.on_phone = None
        self.message("info", "%s is back here." % s.label)
        self.focus(s.phone_id, s.package)

    # ------------------------------------------------------------- sound
    def sound_on(self, phone_id, serial):
        """The phone's sound here for as long as the phone is connected
        (owner, 2026-12-08: a stream of its own, as a speaker, not tied to
        the windows; sessions.sound_args); nothing with "Play the phone's
        sound here" off or when it runs already. Battery: one scrcpy, sound
        only, for the whole connection: the phone encodes its sound (Opus)
        and the computer plays it; with nothing playing it is near silence,
        a few kbit/s."""
        self.sound_retry.pop(phone_id, None)
        if not self.settings["sound"] or phone_id in self.sound:
            return
        env = sessions.scrcpy_env(os.environ, phone_id, "sound", self.adb.path,
                                  server_path=adbmod.tool("scrcpy-server"))
        st = self.stream_settings(phone_id)
        argv = [adbmod.tool("scrcpy")] + sessions.sound_args(serial, st["audio_rate"], st["audio_buffer_ms"])
        try:
            proc = self.spawn_sound(argv, env)
        except GLib.Error as e:
            self.message("error", "The phone's sound could not be played here: %s" % e.message)
            return
        entry = {"proc": proc, "started": time.monotonic(), "serial": serial}
        self.sound[phone_id] = entry
        proc.wait_async(None, lambda p, res: self.on_sound_end(p, res, phone_id, entry))

    @staticmethod
    def spawn_sound(argv, env):
        launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDOUT_SILENCE |
                                              Gio.SubprocessFlags.STDERR_SILENCE)
        launcher.set_environ(["%s=%s" % kv for kv in env.items()])
        return launcher.spawnv(argv)

    def sound_off(self, phone_id):
        retry = self.sound_retry.pop(phone_id, None)
        if retry:
            GLib.source_remove(retry)
        entry = self.sound.pop(phone_id, None)
        if entry:
            entry["stopping"] = True
            try:
                entry["proc"].send_signal(signal.SIGTERM)
            except GLib.Error:
                pass

    def on_sound_end(self, proc, res, phone_id, entry):
        try:
            proc.wait_finish(res)
        except GLib.Error:
            pass
        if self.sound.get(phone_id) is not entry or entry.get("stopping"):
            return
        del self.sound[phone_id]
        # ended by itself while the phone is still connected (the connection
        # moved to the cable, a hiccup): again at once; when it ended at once
        # (Android lets sound be captured only from an unlocked phone),
        # again in SOUND_RETRY s, while the phone stays connected
        serial = self.serial_of(phone_id)
        if not serial:
            return
        if time.monotonic() - entry["started"] >= sessions.QUICK_FAIL:
            self.sound_on(phone_id, serial)
        elif phone_id not in self.sound_retry:
            def again():
                self.sound_retry.pop(phone_id, None)
                if self.serial_of(phone_id):
                    self.sound_on(phone_id, self.serial_of(phone_id))
                return False
            self.sound_retry[phone_id] = GLib.timeout_add_seconds(SOUND_RETRY, again)

    def focus(self, phone_id, package):
        want = sessions.app_id(phone_id, package).lower()
        try:
            if SHELL_LIB not in sys.path:
                sys.path.insert(0, SHELL_LIB)
            from kiteshell import wf
            for v in wf.views():
                if str(v.get("app-id", "")).lower() == want:
                    getattr(wf, "order", wf.call)("window-rules/focus-view", {"id": v["id"]})
                    return True
        except Exception:
            pass
        return False

    # ------------------------------------------------- several phones
    def active_phone(self):
        """The paired phone in use: the one chosen, else the first; None
        without a phone."""
        want = self.settings.get("active", "")
        if want in self.reg.phones:
            return want
        return next(iter(self.reg.phones), None)

    def m_SetActivePhone(self, phone_id):
        """Use another paired phone (quick settings, the Phone app): the
        one in use now lets go (its windows, sound, notifications and
        clipboard end; a Wi-Fi connection is dropped), the chosen one is
        connected as soon as it can be."""
        self.need_phone(phone_id)
        if phone_id == self.active_phone():
            if not self.serial_of(phone_id):
                self.m_Reconnect(phone_id)
            return
        self.use_phone(phone_id)
        self.want_link()
        self.changed()

    def use_phone(self, phone_id):
        old = self.active_phone()
        if old and old != phone_id:
            self.let_go(old)
        self.settings = sessions.save_settings({"active": phone_id})
        self.on_devices(self.devices)           # already connected (a cable): in use at once
        if not self.serial_of(phone_id):
            self.away_looked = False
            self.watch_away()
            threading.Thread(target=self.away_worker, kwargs={"only": phone_id}, daemon=True).start()

    def let_go(self, phone_id):
        """A phone no longer in use: all it had here ends."""
        for (pid, _pkg), s in list(self.sessions.items()):
            if pid == phone_id and s.proc:
                s.closing = True
                s.proc.send_signal(signal.SIGTERM)
        for key in [k for k in self.waiting if k[0] == phone_id]:
            self.waiting.pop(key, None)
        serial = self.serial_of(phone_id)
        self.unlink(phone_id, serial)
        self.sound_off(phone_id)
        self.unwatch_drops(phone_id)
        self.extras_off(phone_id)
        self.auto_checked.pop(phone_id, None)
        self.awake_connected.discard(phone_id)
        source = self.keepers.pop(phone_id, None)
        if source is not None:
            GLib.source_remove(source)
        live = self.live.pop(phone_id, None)
        if live and live.get("wifi"):
            threading.Thread(target=self.adb.disconnect, args=(live["serial"],), daemon=True).start()
        self.hide_launchers(phone_id)

    # ---------------------------------------------------------- phone link
    def link_on(self):
        return self.settings.get("link", True)

    def want_link(self):
        if not self.link_on():
            self.settings = sessions.save_settings({"link": True})
            self.changed()

    def link_switched(self, on):
        """Phone in Quick settings (owner, 2026-12-08). Off: the phone's
        windows close, a Wi-Fi connection is dropped, adb stops (a cable is
        not used either) and nothing looks for the phone; the agent ends
        after its idle minutes. On: it looks for the phone at once."""
        if on:
            self.ensure_tracking()
            self.away_looked = False
            self.watch_away()
            threading.Thread(target=self.away_worker, daemon=True).start()
            return
        for (_pid, _pkg), s in list(self.sessions.items()):
            if s.proc:
                s.closing = True
                s.proc.send_signal(signal.SIGTERM)
        self.waiting.clear()
        for pid in list(self.live):
            serial = self.serial_of(pid)
            self.unlink(pid, serial)
            self.sound_off(pid)
            self.unwatch_drops(pid)
            self.extras_off(pid)
            self.auto_checked.pop(pid, None)
            self.awake_connected.discard(pid)
            source = self.keepers.pop(pid, None)
            if source is not None:
                GLib.source_remove(source)
        if self.away_id:
            GLib.source_remove(self.away_id)
            self.away_id = 0
        if self.tracker:
            t, self.tracker = self.tracker, None
            t.send_signal(signal.SIGTERM)
        self.live = {}
        self.update_launchers()
        if adbmod.installed() and not self.remote_server:
            # Wi-Fi connections end with the server; the phone keeps its
            # Wireless debugging (the companion closes it when no computer comes)
            threading.Thread(target=self.adb.kill_server, daemon=True).start()
        self.last_call = time.monotonic()

    # --------------------------------------------------------------- idle
    def busy(self):
        if self.reg.phones and adbmod.installed() and self.link_on():
            return True             # watching for the paired phone (see the top)
        return bool(self.sessions or self.waiting or (self.pairing and self.pairing.get("status") != "failed")
                    or self.refreshing or self.identifying)

    def check_idle(self):
        limit = IDLE_SAVING if sessions.power_mode() == "saving" else IDLE
        if not self.busy() and time.monotonic() - self.last_call > limit:
            self.stop()
            return False
        return True

    def stop(self):
        for s in self.sessions.values():
            if s.proc:
                s.closing = True
                s.proc.send_signal(signal.SIGTERM)
        # the keep-awake screens close now (not in a thread: the agent is
        # about to end; a phone that went away closes its own in AWAKE_FOR s)
        for pid, source in list(self.keepers.items()):
            GLib.source_remove(source)
            serial = self.serial_of(pid)
            if serial:
                self.run_awake(serial, "stop", timeout=5)
        self.keepers.clear()
        for pid in list(self.timeout_held):
            self.timeout_held.discard(pid)
            serial = self.serial_of(pid)
            if serial and os.path.exists(sessions.held_timeout_file(pid)):
                self.run_release_timeout(pid, serial, timeout=5)
        # nobody watches the phone now: its apps leave Start
        for pid in list(self.reg.phones):
            self.hide_launchers(pid)
            self.extras_off(pid)
        if self.away_id:
            GLib.source_remove(self.away_id)
            self.away_id = 0
        for pid, source in list(self.linked.items()):
            GLib.source_remove(source)
            serial = self.serial_of(pid)
            if serial:
                self.adb.run("shell", *companion.disconnected_args(), serial=serial, timeout=5)
        self.linked.clear()
        if self.tracker:
            t, self.tracker = self.tracker, None
            t.send_signal(signal.SIGTERM)
        if adbmod.installed() and not self.remote_server:
            self.adb.kill_server()
        self.loop.quit()


def main(argv=None):
    loop = GLib.MainLoop()
    agent = Agent(loop)

    def acquired(conn, _name):
        pass

    def lost(_conn, _name):
        # another kite-phoned has the name (or the bus went away)
        loop.quit()

    def bus_ready(conn, _name):
        agent.export(conn)

    owner = Gio.bus_own_name(Gio.BusType.SESSION, BUS_NAME, Gio.BusNameOwnerFlags.DO_NOT_QUEUE,
                             bus_ready, acquired, lost)
    if agent.reg.phones and adbmod.installed():
        GLib.idle_add(lambda: (agent.ensure_tracking(), False)[1])
        # launchers left from before (a crash, a power cut) go unless the
        # phone shows up within the grace
        GLib.idle_add(lambda: (agent.update_launchers(), False)[1])
    GLib.timeout_add_seconds(30, agent.check_idle)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, lambda: (agent.stop(), False)[1])
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, lambda: (agent.stop(), False)[1])
    loop.run()
    Gio.bus_unown_name(owner)
    return 0
