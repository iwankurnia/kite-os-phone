"""The resident part of the phone's own functions: org.kiteos.Calls1 (calls, texts,
what rings) and org.kiteos.Contacts1, on the session bus. No GTK, no window: the
screens are started when there is something to show (kite-call-screen) or are the
shell's and the lock screen's (docs/MOBILE-CALLS.md, "Whoever shows calls").

It waits on D-Bus and costs nothing while nothing happens. A call is in the log
from its first ring; a text is on the flash before the modem forgets it. Ended by
a crash, it starts again (systemd) and takes up the calls that are going on."""
import datetime
import os
import signal
import sqlite3
import subprocess
import sys
import time

from gi.repository import Gio, GLib

from . import conf, contacts, direct, emergency, mm, notes, numbers, screen, sensors, sound, store, texts

NAME, PATH = "org.kiteos.Calls1", "/org/kiteos/Calls1"
PEOPLE, PEOPLE_PATH = "org.kiteos.Contacts1", "/org/kiteos/Contacts1"
ERROR = NAME + ".Error."
UNIT = "kite-call-screen.service"
RUN_APP = "/usr/lib/kite/shell/kite-run-app"
NM = ("org.freedesktop.NetworkManager", "/org/freedesktop/NetworkManager")
LOGIND = ("org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager")
LIFE = ("org.kiteos.Life1", "/org/kiteos/Life1", "org.kiteos.Life1")
ENDED_SHOWN = 4                 # s, how long an ended call stays on the screen; a failed one longer
FAILED_SHOWN = 30
PART_WAIT = 600                 # s, then a text with parts missing is shown as such
RETRIES = (5, 20, 60)           # s, between tries to send a text
NUMBER_WAIT = 700               # ms
HANG_UP_FIRST = 800             # ms from ending a call to dialling for help
RADIO_WAIT = 40                 # s an emergency call waits for the radio after aeroplane mode
HOST_WAIT = 3                   # s, until the notification helps out for a missing screen
PART_KEEP = 3 * 86400            # s the modem keeps the parts of a text whose rest does not come
PARTS_KEPT = 20                 # so many of them at most: its places are few, and anybody can send halves
BUSY_WAIT = 2000                # ms, then again, when another program was writing
PATIENCE = 1.0                  # s for that program to finish; meanwhile nothing rings
AGAIN_WITHIN = 180              # s: a second call of the same person within this passes Do not disturb


XML = """
<node>
 <interface name="org.kiteos.Calls1">
  <method name="Dial"><arg type="s" name="number" direction="in"/><arg type="a{sv}" name="options" direction="in"/>
   <arg type="u" name="call" direction="out"/></method>
  <method name="Answer"><arg type="u" name="call" direction="in"/><arg type="s" name="how" direction="in"/></method>
  <method name="Decline"><arg type="u" name="call" direction="in"/><arg type="s" name="text" direction="in"/></method>
  <method name="HangUp"><arg type="u" name="call" direction="in"/></method>
  <method name="Hold"/>
  <method name="Tone"><arg type="s" name="digits" direction="in"/></method>
  <method name="Mute"><arg type="b" name="muted" direction="in"/></method>
  <method name="Route"><arg type="s" name="route" direction="in"/></method>
  <method name="Volume"><arg type="u" name="percent" direction="in"/></method>
  <method name="Silence"/>
  <method name="Key"><arg type="s" name="key" direction="in"/><arg type="b" name="used" direction="out"/></method>
  <method name="Remind"><arg type="s" name="number" direction="in"/><arg type="u" name="minutes" direction="in"/></method>
  <method name="Host"><arg type="s" name="kind" direction="in"/></method>
  <method name="Unhost"/>
  <method name="Away"><arg type="b" name="away" direction="in"/></method>
  <method name="ShowCalls"/>
  <method name="Touched"/>
  <method name="SeeCalls"/>
  <method name="Block"><arg type="s" name="number" direction="in"/><arg type="b" name="blocked" direction="in"/></method>
  <method name="SendText"><arg type="s" name="number" direction="in"/><arg type="s" name="text" direction="in"/>
   <arg type="x" name="id" direction="out"/></method>
  <method name="Retry"><arg type="x" name="id" direction="in"/></method>
  <method name="ReadThread"><arg type="x" name="thread" direction="in"/></method>
  <method name="Viewing"><arg type="x" name="thread" direction="in"/></method>
  <method name="Changed"><arg type="s" name="what" direction="in"/><arg type="x" name="thread" direction="in"/></method>
  <method name="Code"><arg type="s" name="code" direction="in"/><arg type="s" name="answer" direction="out"/>
   <arg type="b" name="more" direction="out"/></method>
  <method name="CancelCode"/>
  <method name="Unlock"><arg type="s" name="pin" direction="in"/></method>
  <method name="Unblock"><arg type="s" name="puk" direction="in"/><arg type="s" name="pin" direction="in"/></method>
  <method name="Set"><arg type="s" name="setting" direction="in"/><arg type="v" name="value" direction="in"/></method>
  <method name="Try"><arg type="s" name="sound" direction="in"/></method>
  <method name="AlarmBegin"><arg type="a{sv}" name="alarm" direction="in"/><arg type="u" name="id" direction="out"/></method>
  <method name="AlarmEnd"><arg type="u" name="id" direction="in"/></method>
  <method name="AlarmAnswer"><arg type="u" name="id" direction="in"/><arg type="s" name="answer" direction="in"/></method>
  <signal name="AlarmAnswered"><arg type="u" name="id"/><arg type="s" name="answer"/></signal>
  <signal name="Show"/>
  <signal name="LogChanged"/>
  <signal name="TextsChanged"><arg type="x" name="thread"/></signal>
  <signal name="Said"><arg type="s" name="words"/></signal>
  <property name="Calls" type="aa{sv}" access="read"/>
  <property name="Audio" type="a{sv}" access="read"/>
  <property name="Line" type="a{sv}" access="read"/>
  <property name="Alarm" type="a{sv}" access="read"/>
  <property name="Unseen" type="a{sv}" access="read"/>
  <property name="Settings" type="a{sv}" access="read"/>
  <property name="RingMode" type="s" access="readwrite"/>
  <property name="Sounding" type="b" access="read"/>
  <property name="Near" type="b" access="read"/>
 </interface>
 <interface name="org.kiteos.Contacts1">
  <method name="Search"><arg type="s" name="query" direction="in"/><arg type="u" name="limit" direction="in"/>
   <arg type="aa{sv}" name="people" direction="out"/></method>
  <method name="Who"><arg type="s" name="number" direction="in"/><arg type="a{sv}" name="person" direction="out"/></method>
  <method name="Photo"><arg type="s" name="uid" direction="in"/><arg type="ay" name="jpeg" direction="out"/></method>
  <method name="Touch"/>
  <signal name="Changed"/>
 </interface>
</node>"""
NODE = Gio.DBusNodeInfo.new_for_xml(XML)


def log(text):
    print("kite-calls: %s" % text, file=sys.stderr, flush=True)


class Refused(Exception):
    """What a screen shows when something cannot be done: a name and words."""

    def __init__(self, name, words):
        super().__init__(words)
        self.name, self.words = name, words


def mono_ms():
    """Runs on whatever the clock is set to; the same for every program (GLib.get_monotonic_time)."""
    return GLib.get_monotonic_time() // 1000


def variant(value):
    if isinstance(value, bool):
        return GLib.Variant("b", value)
    if isinstance(value, int):
        return GLib.Variant("x", value)
    if isinstance(value, str):
        return GLib.Variant("s", value)
    if isinstance(value, (list, tuple)):
        return GLib.Variant("as", list(value))
    if isinstance(value, dict):
        return GLib.Variant("a{ss}", value)
    raise TypeError(value)


def table(values):
    return {k: variant(v) for k, v in values.items() if v is not None}


class Talk:
    """One call, from the first sign of it to the word about its end."""

    def __init__(self, row, number, incoming, state):
        self.id, self.number, self.incoming, self.state = row, number, incoming, state
        self.path = None
        self.direct = False                 # a call for help past ModemManager (direct.py)
        self.begun = store.now_ms()
        self.answered = 0
        self.since = 0                      # when it was answered, by the clock nobody sets (ms)
        self.name = self.uid = self.label = ""
        self.photo = False
        self.known = False
        self.blocked = self.declined = self.ignored = self.hung_up = self.silenced = self.emergency = False
        self.words = ""                     # how it ended
        self.nameless = False               # its number is still to come
        self.timer = 0

    def ringing(self):
        return self.incoming and self.state in ("ringing", "waiting") and not (self.blocked or self.declined or self.ignored)


class Hold:
    """Keeps something from happening while it is on: a method of kite-powerd's
    Power1 that gives a cookie."""

    def __init__(self, bus, method, reason):
        self.bus, self.method, self.reason = bus, method, reason
        self.on, self.cookie, self.asking = False, None, False
        # kite-powerd started anew has forgotten us
        Gio.bus_watch_name_on_connection(bus, "org.kiteos.Power1", Gio.BusNameWatcherFlags.NONE, self._came, None)

    def _came(self, *_):
        self.cookie = None
        self._settle()

    def set(self, on):
        if on != self.on:
            self.on = on
            self._settle()

    def _settle(self):
        if self.asking or self.on == (self.cookie is not None):
            return
        if not self.on:
            cookie, self.cookie = self.cookie, None
            self._call("Release", GLib.Variant("(u)", (cookie,)), None, None)
            return
        self.asking = True

        def answered(bus, result):
            self.asking = False
            try:
                self.cookie = bus.call_finish(result).unpack()[0]
            except GLib.Error:
                return
            self._settle()
        self._call(self.method, GLib.Variant("(ss)", ("kite-calls", self.reason)), "(u)", answered)

    def _call(self, method, args, kind, done):
        self.bus.call("org.kiteos.Power1", "/org/kiteos/Power1", "org.kiteos.Power1", method, args,
                      GLib.VariantType.new(kind) if kind else None, Gio.DBusCallFlags.NO_AUTO_START, 3000, None, done)


class NoSleep:
    """logind's own inhibitor, for the time without kite-powerd."""

    def __init__(self, bus):
        self.bus, self.fd, self.on, self.asking = bus, None, False, False

    def set(self, on):
        self.on = on
        if not on and self.fd is not None:
            os.close(self.fd)
            self.fd = None
        elif on and self.fd is None and not self.asking:
            self.asking = True

            def taken(bus, result):
                self.asking = False
                try:
                    _answer, fds = bus.call_with_unix_fd_list_finish(result)
                    self.fd = fds.get(0)
                except GLib.Error:
                    return
                if not self.on:
                    self.set(False)
            self.bus.call_with_unix_fd_list(*LOGIND, "Inhibit", GLib.Variant(
                "(ssss)", ("sleep", "Phone", "A call, a text or an alarm", "block")), GLib.VariantType.new("(h)"),
                Gio.DBusCallFlags.NONE, 3000, None, None, taken)


class Phone:
    def __init__(self, session, system):
        self.bus, self.system = session, system
        self.settings = conf.load()
        # nobody has signed in since the start: this home is a small one in memory (docs/ENCRYPTION.md)
        self.shut, self.heard, self.began = conf.shut(), set(), time.monotonic()
        region = conf.region(self.settings)
        self.store = store.Store(region=region, patience=PATIENCE)
        self.people = contacts.Contacts(region=region, patience=PATIENCE)
        self.talks = []
        self.hosts, self.viewing = {}, {}           # bus names -> what they show
        self.host_tries, self.host_timer, self.falls = 0, 0, 0
        self.away = set()                           # those of the hosts that are not in front
        self.alarms, self.alarm_count = [], 0
        self.flight = False
        self.can_hold = True
        self.told = {}
        self.sending, self.send_timer, self.tries = 0, 0, {}
        self.parts, self.halves, self.full, self.room_timer = {}, [], False, 0
        self.near, self.near_ignored, self.dark = False, False, False
        self.key_watch = None
        self.power_used = 0.0
        self.card = ""                              # "pin" or "puk": somebody has been told
        self.reminder_timer, self.wake = 0, None
        self.follow_names = {}
        self.looked_at = False
        self.looks, self.urgent, self.wipe_timer = 0, None, 0
        self.children = []
        self.worker = sound.Worker()
        self.ringer = sound.Ringer(session, self.worker)
        self.audio = sound.CallAudio(self.worker, lambda: self.tell("Audio"))
        self.screen = screen.Screen(self.worker)
        self.sensors = sensors.Sensors(system, self.near_changed, self.face_down)
        self.awake, self.lit = Hold(session, "StayAwake", "A call or a text"), Hold(session, "KeepScreenOn", "Somebody calls")
        self.no_sleep = NoSleep(system)
        self.notes = notes.Notes(session, self.acted)
        self.registrations = [session.register_object(p, i, self.on_call, self.on_get, self.on_set)
                              for p, i in ((PATH, NODE.interfaces[0]), (PEOPLE_PATH, NODE.interfaces[1]))]
        self.modem = mm.Modem(system, self)
        self.direct, self.busy_at, self.check_timer = direct.Direct(self.daemon_said), 0.0, 0
        self.follow_flight()
        self.monitors = []
        self.settings_timer = 0
        for name in ("shell.ini", "sound-levels.json"):
            watch = Gio.File.new_for_path(os.path.join(conf.folder(), name)).monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, None)
            watch.connect("changed", self.files_changed)
            self.monitors.append(watch)
        if self.store.broken:
            self.put_aside()
        if self.people.broken:
            log("the file of contacts could not be read: put aside, a new one begun")
            self.notes.show("people", "Your contacts could not be read", "Their file is damaged. It was put aside, and new ones are kept again. If you have "
                            "saved a copy, bring it over in Contacts, Manage.", "dialog-warning-symbolic", desktop="kite-contacts")
        if self.store.temporary:
            log("the file of calls and texts cannot be opened (no room?): in memory until it can")
            self.wait_for_room()
        for tidy in (self.store.interrupted, self.store.purge, self.people.purge):
            try:
                tidy()
            except sqlite3.Error as e:              # no room: the phone rings all the same
                log("tidying up: %s" % type(e).__name__)
        session.signal_subscribe(LIFE[0], LIFE[2], "WakeDue", LIFE[1], None, Gio.DBusSignalFlags.NONE, lambda *_: self.reminders())
        # before the first sign-in there was no desktop to show it on
        Gio.bus_watch_name_on_connection(session, "org.kiteos.Shell", Gio.BusNameWatcherFlags.NONE, lambda *_: self.desktop_came(), None)
        # started anew it has forgotten when it shall wake the phone for us
        Gio.bus_watch_name_on_connection(session, LIFE[0], Gio.BusNameWatcherFlags.NONE,
                                         lambda *_: (setattr(self, "wake", None), self.reminders()), None)
        GLib.timeout_add_seconds(5, self.settled)
        self.reminders()

    # ------------------------------------------------------------ D-Bus --
    def tell(self, *names):
        """Property signals, only for what is not as it was last told."""
        changed = {}
        for name in names:
            value = self.value_of(name)
            if self.told.get(name) is None or not value.equal(self.told[name]):
                self.told[name] = changed[name] = value
        if changed:
            self.bus.emit_signal(None, PATH, "org.freedesktop.DBus.Properties", "PropertiesChanged",
                                 GLib.Variant("(sa{sv}as)", (NAME, changed, [])))

    def emit(self, signal, args=None, path=PATH, interface=NAME, to=None):
        self.bus.emit_signal(to, path, interface, signal, args)

    def on_get(self, _bus, _sender, _path, _interface, name):
        return self.value_of(name)

    def on_set(self, _bus, _sender, _path, _interface, name, value):
        self.do_Set(None, None, "ring_mode", value.unpack())
        return True

    def value_of(self, name):
        if name == "Calls":
            return GLib.Variant("aa{sv}", [table(self.about(t)) for t in self.talks if not t.blocked and not t.declined])
        if name == "Audio":
            a = self.audio
            return GLib.Variant("a{sv}", table({"route": a.route, "routes": a.routes, "bluetooth": a.bluetooth, "muted": a.muted,
                                                "volume": a.volume}))
        if name == "Line":
            why, words = mm.problem(self.modem, self.flight)
            retries = self.modem.get(mm.MODEM, "UnlockRetries", {})
            return GLib.Variant("a{sv}", table({
                "why": why, "words": words, "calls": not why, "texts": why in ("", "texts-only"),
                "emergency": mm.VOICE in self.modem.props or self.flight or direct.Direct.there(),
                "emergency_note": emergency.NO_SIM_HELP if self.without_mm() and direct.Direct.there() else "",
                "operator": self.modem.get(mm.GPP, "OperatorName") or self.modem.sim.get("OperatorName") or "",
                "technology": self.modem.technology(), "signal": (self.modem.get(mm.MODEM, "SignalQuality") or (0,))[0],
                "roaming": self.modem.get(mm.GPP, "RegistrationState", 0) in (mm.ROAMING, 7, 10),
                # the modem knows the tries of the code that is wanted now
                "pin_left": retries.get(mm.LOCK_PIN, -1) if why == "pin" else -1,
                "puk_left": retries.get(mm.LOCK_PUK, -1) if why == "puk" else -1,
                "region": conf.region(self.settings), "can_hold": self.can_hold, "urgent": self.modem.emergency_numbers()}))
        if name == "Alarm":
            return GLib.Variant("a{sv}", table(self.alarm))
        if name == "Unseen":
            return GLib.Variant("a{sv}", table({"missed": len(self.ask((), self.store.missed)), "texts": self.ask(0, self.store.unread)}))
        if name == "Settings":
            return GLib.Variant("a{sv}", table(self.settings))
        if name == "RingMode":
            return GLib.Variant("s", self.settings["ring_mode"])
        if name == "Sounding":
            return GLib.Variant("b", self.ringer.sounding or self.alarm.get("sounding", False))
        if name == "Near":
            return GLib.Variant("b", self.near and not self.near_ignored)
        raise KeyError(name)

    def about(self, t):
        return {"id": t.id, "number": t.number, "shown": numbers.pretty(t.number, self.store.region), "name": t.name, "uid": t.uid,
                "label": t.label, "photo": t.photo, "known": t.known, "incoming": t.incoming, "state": t.state,
                "ringing": t.ringing(), "ignored": t.ignored, "answered": t.answered, "since": t.since, "words": t.words, "emergency": t.emergency}

    def on_call(self, _bus, sender, _path, interface, method, parameters, invocation):
        try:
            answer = getattr(self, "do_" + method)(sender, invocation, *parameters.unpack())
        except Refused as e:
            invocation.return_dbus_error(ERROR + e.name, e.words)
            return
        except sqlite3.Error as e:
            log("%s: %s" % (method, type(e).__name__))
            self.look_at_file(e)
            invocation.return_dbus_error(ERROR + "Room", "That did not work just now. Try again." if store.busy(e) else
                                         "The phone's storage is full. Free some space, then try again.")
            return
        except Exception as e:                          # noqa: BLE001 - one bad call never ends the service
            log("%s: %s" % (method, type(e).__name__))
            invocation.return_dbus_error(ERROR + "Failed", "That did not work.")
            return
        if answer is not invocation:
            invocation.return_value(answer)

    def follow(self, sender, gone):
        """GONE() when the program SENDER ends."""
        if sender and (sender, gone) not in self.follow_names:
            def left(*_):
                Gio.bus_unwatch_name(self.follow_names.pop((sender, gone)))
                gone(sender)
            self.follow_names[(sender, gone)] = Gio.bus_watch_name_on_connection(
                self.bus, sender, Gio.BusNameWatcherFlags.NONE, None, left)

    # ---------------------------------------------------------- the line --
    def follow_flight(self):
        def wwan(value):
            if value is not None and bool(value) == self.flight:
                self.flight = not value
                self.modem_changed()

        def read(*_):
            self.system.call(*NM, "org.freedesktop.DBus.Properties", "Get", GLib.Variant("(ss)", (NM[0], "WwanEnabled")),
                             GLib.VariantType.new("(v)"), Gio.DBusCallFlags.NO_AUTO_START, 3000, None, got)

        def got(bus, result):
            try:
                wwan(bus.call_finish(result).unpack()[0])
            except GLib.Error:
                pass
        self.system.signal_subscribe(NM[0], "org.freedesktop.DBus.Properties", "PropertiesChanged", NM[1], None,
                                     Gio.DBusSignalFlags.NONE, lambda *a: wwan(a[5].unpack()[1].get("WwanEnabled")))
        Gio.bus_watch_name_on_connection(self.system, NM[0], Gio.BusNameWatcherFlags.NONE, read, None)

    def modem_changed(self, signal_only=False):
        self.tell("Line")
        if signal_only:
            return
        self.sim_note()
        if self.modem.path is None:
            self.can_hold = True                    # the next network may do what this one did not
        if not self.flight:
            self.modem.enable()
        region = numbers.region_of(self.modem.operator())
        if region and region != self.settings["last_region"]:
            self.settings["last_region"] = region
            conf.save(self.settings)
            self.region_changed()
        self.send_next()
        if self.urgent is not None and not self.flight and mm.VOICE in self.modem.props and (self.modem.state or 0) >= mm.ENABLED:
            (t, go), self.urgent = self.urgent, None
            if not t.hung_up:
                go()

    def sim_note(self):
        """After each start of the phone a card with a PIN is locked, and nobody can call: not to be found out by chance."""
        why, words = mm.problem(self.modem, self.flight)
        why = why if why in ("pin", "puk") and not self.shut else ""
        if why != self.card:
            self.card = why
            if why:
                self.notes.show("sim", "The SIM card is locked" if why == "pin" else "The SIM card is blocked",
                                "Nobody can call or text you until its PIN is entered." if why == "pin" else words,
                                "auth-sim-locked-symbolic", (("unlock", "Enter PIN" if why == "pin" else "Enter PUK"),), private=False)
            else:
                self.notes.drop("sim")

    def files_changed(self, *_):
        if not self.settings_timer:
            def read():
                self.settings_timer = 0
                self.read_settings()
                return False
            self.settings_timer = GLib.timeout_add(100, read)

    def region_changed(self):
        region = conf.region(self.settings)
        self.store.region = region
        try:
            self.people.set_region(region)
        except sqlite3.Error as e:                      # when somebody writes there just now: a moment later
            log("contacts: %s" % type(e).__name__)
            if store.busy(e):
                GLib.timeout_add_seconds(5, lambda: self.region_changed() and False)
        self.tell("Settings", "Line")

    def settled(self):
        """Shortly after the start: whatever a crash left behind is put right,
        unless a call goes on."""
        self.looks += 1
        if self.modem.run and not self.modem.looked and self.looks < 12:
            return True                             # ModemManager has not said yet which calls there are
        live = [t.id for t in self.talks]
        for row in self.ask((), lambda: self.store.close_calls(but=live)):
            self.missed(self.store.call(row))
        if not self.audio.on:
            self.worker.run(self.audio.restore)
        if not self.ringer.sounding and not self.alarm:
            self.worker.run(self.ringer.loud.restore)
        for tag, over in (("ringing", not self.talks), ("call", not self.talks), ("alarm", not self.alarm), ("sim", not self.card)):
            if over:                                # from before a crash of ours
                self.notes.drop(tag)
        self.wipe_later()
        self.tell("Unseen")
        self.emit("LogChanged")
        return False

    # ------------------------------------------------------------- calls --
    def talk(self, call):
        t = next((t for t in self.talks if t.id == call and t.state != "ended"), None)
        if t is None:
            raise Refused("Gone", "This call has ended.")
        return t

    def ask(self, otherwise, question, *args):
        """What the file says, or OTHERWISE: that it cannot be read, or that another program
        writes just now, must not keep the phone from ringing."""
        try:
            return question(*args)
        except sqlite3.Error as e:
            log("the file of calls and texts: %s" % type(e).__name__)
            self.look_at_file(e)
            return otherwise

    def look_at_file(self, error):
        """Is it broken? Looked at once nothing rings: that reads all of it."""
        if self.check_timer or store.busy(error):
            return

        def look():
            if self.talks or self.alarm:
                return True
            self.check_timer = 0
            if self.store.damaged():
                self.put_aside()
                self.tell("Unseen")
                self.emit("LogChanged")
                self.emit("TextsChanged", GLib.Variant("(x)", (0,)))
                if self.store.temporary:
                    self.wait_for_room()
                elif self.modem.path and mm.MESSAGING in self.modem.props:
                    self.modem.read_texts()
            return False
        self.check_timer = GLib.timeout_add(1000, look)

    def put_aside(self):
        log("the file of calls and texts could not be read: put aside, a new one begun")
        self.notes.show("broken", "Older calls and texts are gone from the lists", "Their file is damaged. It was put aside, and new ones are kept "
                        "again.", "dialog-warning-symbolic")

    def who(self, number):
        """The person of NUMBER, or None. A damaged file of contacts must not keep the
        phone from ringing."""
        try:
            return self.people.who(number)
        except sqlite3.Error as e:
            log("contacts: %s" % type(e).__name__)
            return None

    def name_it(self, t):
        person = self.who(t.number)
        t.known = person is not None
        t.name, t.uid, t.label, t.photo = (person["name"], person["uid"], person["label"], bool(person["photo"])) if person else ("", "", "", False)
        t.emergency = emergency.is_one(t.number, conf.region(self.settings), self.modem.emergency_numbers())

    def call_changed(self, call):
        """ModemManager: a call is there, has another state, or is gone."""
        t = next((t for t in self.talks if t.path == call.path and t.state != "ended"), None)
        if t is None:
            if call.state == "ended":
                return
            if not call.incoming:
                t = next((t for t in self.talks if t.path is None and not t.incoming and t.state != "ended"), None)
            if t is None:
                # from before a crash of ours, or new
                old = next((r for r in self.ask((), self.store.live_calls) if r["incoming"] == int(call.incoming) and
                            r["key"] == self.store.key(call.number) and r["id"] not in [o.id for o in self.talks]), None)
                row = old["id"] if old else self.store.begin_call(call.number, call.incoming)
                t = Talk(row, call.number, call.incoming, call.state)
                if old:
                    t.begun, t.answered = old["start"], old["answered"] or 0
                    if t.answered:
                        t.since = max(1, mono_ms() - max(0, store.now_ms() - t.answered))
                self.talks.append(t)
                self.name_it(t)
                # the number follows the first ring: who it is, or that it stays hidden, decides whether it rings at all
                t.nameless = call.incoming and not call.number and call.state in ("ringing", "waiting")
                self.check_block(t)
                if t.nameless:
                    def known(t=t):
                        t.nameless = False
                        if t.state != "ended":
                            self.check_block(t)
                        self.refresh()
                        return False
                    GLib.timeout_add(NUMBER_WAIT, known)
            t.path = call.path
            if t.hung_up:                           # ended by the person before the modem knew of it
                self.modem.call(call.path, mm.CALL, "Hangup")
        if call.number and call.number != t.number and t.incoming:
            t.number, t.nameless = call.number, False
            self.store.number_call(t.id, call.number)
            self.name_it(t)
            self.check_block(t)
        # an object that is not started yet: it is on its way all the same, and a second tap no second call
        t.state = "dialling" if call.state == "unknown" and not t.incoming and t.state == "dialling" else call.state
        if call.state == "active" and not t.answered:
            t.answered, t.since = store.now_ms(), mono_ms()
            self.store.answer_call(t.id)
            self.screen.used()
        if call.state == "ended":
            self.ended(t, call.reason)
        self.refresh()

    def check_block(self, t):
        """A blocked caller hears that the call is refused; the phone stays still."""
        if not t.incoming or t.answered or t.blocked:
            return
        if self.ask(False, self.store.is_blocked, t.number) or not t.number and not t.nameless and self.settings["block_hidden"] and \
                t.state != "unknown":
            t.blocked = True
            if not self.others(t):                  # with another call going on, hanging up could end that one
                GLib.idle_add(lambda: t.path and self.modem.call(t.path, mm.CALL, "Hangup") and False)

    def others(self, t):
        return [o for o in self.talks if o is not t and o.state not in ("ended", "ringing", "waiting")]

    def ended(self, t, reason):
        t.state = "ended"
        if not reason and not t.incoming and not t.answered and not t.hung_up and time.monotonic() - self.busy_at < 5:
            reason = "busy"                         # ModemManager does not say so
        who = t.name or numbers.pretty(t.number, self.store.region) or "The caller"
        if t.incoming:
            result = "blocked" if t.blocked else "answered" if t.answered else "declined" if t.declined else "missed"
        else:
            result = "out" if t.answered else "noanswer" if t.hung_up else "failed" if reason in ("busy", "error", "sound") or \
                t.words else "noanswer"
        if result == "failed" and not t.words:
            why, words = mm.problem(self.modem, self.flight)
            t.words = "%s is busy." % who if reason == "busy" else words if why else \
                "The call did not go through. Calls need 2G, and there may be none here."
        elif not t.words:
            t.words = "Call ended" if t.answered or t.hung_up else "No answer" if not t.incoming else "Missed call"
        # as long as it was, whatever the clock was set to meanwhile
        self.store.end_call(t.id, result, reason or None, now=t.answered + mono_ms() - t.since if t.since else None)
        if self.store.unsaved or self.store.kept:
            self.wait_for_room()
        if result == "missed":
            self.missed(self.ask(None, self.store.call, t.id) or {"key": self.store.key(t.number), "number": t.number, "start": t.begun})
        if t.blocked or t.declined or t.incoming and not t.answered:
            self.talks.remove(t)
        else:
            def over():
                t.timer = 0
                self.forget(t)
                return False
            t.timer = GLib.timeout_add_seconds(FAILED_SHOWN if result == "failed" else ENDED_SHOWN, over)
        self.tell("Unseen")
        self.emit("LogChanged")

    def forget(self, t):
        if t in self.talks:
            self.talks.remove(t)
            if t.timer:
                GLib.source_remove(t.timer)
            self.refresh()

    def refresh(self):
        """Everything that follows from which calls there are."""
        live = [t for t in self.talks if t.state != "ended" and not t.blocked and not t.declined]
        ringing = next((t for t in live if t.ringing() and not t.silenced), None) or next((t for t in live if t.ringing()), None)
        talking = [t for t in live if not t.ringing() and not t.ignored]
        self.direct.want(bool(live))
        if ringing is not None and ringing.nameless:
            pass
        elif ringing is not None and not ringing.silenced:
            if self.ringer.sounding and self.ringer.soft and not talking:
                self.ringer.stop()                  # the first call has ended: no knock any more, it rings
            if not self.ringer.sounding:
                if self.passes(ringing):
                    self.ringer.ring(self.settings, soft=bool(talking), own=self.settings["tones"].get(ringing.uid, ""))
                    if not talking:
                        self.screen.on()
                else:
                    ringing.silenced = True
        elif self.ringer.sounding:
            self.ringer.stop()
        self.audio.blue_first = self.settings["bluetooth_first"]
        if ringing is not None and not self.looked_at:
            self.audio.look()
        self.looked_at = ringing is not None
        if talking and not self.audio.on:
            self.audio.begin(self.settings["call_volume"])
        elif not talking and self.audio.on:
            self.audio.end()
        if not live:
            self.ringer.resume_music()
            self.near_ignored = False
        self.power_key(bool(live))
        self.sensors.want(proximity=bool(live), lie=ringing is not None and self.settings["flip_silences"])
        self.settle_holds(live, ringing)
        self.settle_near()
        if live and not (ringing is not None and ringing.nameless):
            self.need_screen()
        if not live and not self.alarm:
            self.host_tries = self.falls = 0
            if self.host_timer:
                GLib.source_remove(self.host_timer)
                self.host_timer = 0
            self.screen.off_again()
        if not self.talks and not self.alarm:
            self.away.clear()                       # the page of the next one comes to the front anew
        if self.left() or not live or ringing is None:
            self.ring_note()
        self.call_note(talking)
        self.tell("Calls", "Audio", "Sounding")

    def settle_holds(self, live=None, ringing=None):
        if live is None:
            live = [t for t in self.talks if t.state != "ended"]
            ringing = next((t for t in live if t.ringing()), None)
        busy = bool(live or self.sending or self.alarm)
        self.awake.set(busy)
        self.no_sleep.set(busy)
        self.lit.set(bool(ringing or self.alarm))

    def passes(self, t):
        """May T ring while Do not disturb is on? A favourite may, and who calls
        a second time within three minutes."""
        if not do_not_disturb():
            return True
        person = self.who(t.number)
        if person is not None and person["favourite"]:
            return True
        since = store.now_ms() - AGAIN_WITHIN * 1000
        # unknown, because the file cannot be read: better one ring too many
        return bool(t.number) and any(r["id"] != t.id and r["start"] >= since and r["incoming"] for r in self.ask(
            [{"id": 0, "start": since, "incoming": 1}], lambda: self.store.calls(5, key=self.store.key(t.number))))

    def call_note(self, talking):
        """A way back to the call from anywhere."""
        t = next((t for t in talking if t.state != "ended"), None)
        if t is None:
            self.notes.drop("call")
        elif self.notes.turns.get("call") is None:
            self.notes.show("call", t.name or numbers.pretty(t.number, self.store.region) or "Hidden number", "Call going on",
                            "call-start-symbolic", (("hangup", "End call"),), category="call.ongoing", quiet=True, resident=True)

    # -- the ear, the volume keys, the phone turned over
    def near_changed(self, near):
        self.near = near
        if not near:
            self.near_ignored = False
        self.settle_near()

    def settle_near(self):
        """At the ear the screen is dark and takes no touch. Near while it only
        rings (a pocket) changes nothing but that touches do not count."""
        talking = any(t.state not in ("ended", "ringing", "waiting") for t in self.talks)
        dark = self.near and not self.near_ignored and talking and self.audio.route == "earpiece"
        if dark != self.dark:
            self.dark = dark
            if dark:
                self.screen.off()
            else:
                self.screen.on(again=True)
        self.tell("Near")

    def power_key(self, watch):
        """During a call the power key is heard from the compositor itself: that it gives
        light must not depend on the shell being well."""
        if watch and self.key_watch is None:
            self.key_watch = screen.Watch("kite-power-key/watch", lambda event: event.get("event") == "kite-power-key/press" and
                                          (self.near or self.dark or self.ringer.sounding) and self.do_Key(None, None, "power"))
        elif not watch and self.key_watch is not None:
            self.key_watch.close()
            self.key_watch = None

    def face_down(self):
        if self.ringer.sounding:
            self.do_Silence()

    def do_Silence(self, *_):
        for t in self.talks:
            t.silenced = t.silenced or t.ringing()
        self.ringer.silence()
        self.ringer.sounding = False
        self.tell("Sounding")

    def do_Key(self, _sender, _call, key):
        """A key of the phone, before anything else gets it. True: used up."""
        used = False
        if key == "power" and self.near and not self.near_ignored:
            # a sensor may be dirty, or have died with "near" as its last word (docs/SENSORS.md):
            # this key always gives light and touches back
            self.near_ignored = True
            used = self.dark or self.ringer.sounding
            self.do_Silence()
            self.settle_near()
            self.power_used = time.monotonic() if used else 0.0
        elif key == "power" and time.monotonic() - self.power_used < 1:
            used = True                                 # the same press, told by the shell as well as by the compositor
        elif self.ringer.sounding and key in ("volume-up", "volume-down", "volume-mute", "power"):
            self.do_Silence()
            used = True
            self.power_used = time.monotonic() if key == "power" else 0.0
        elif self.alarm and key.startswith("volume"):
            if self.alarm.get("snooze"):
                self.do_AlarmAnswer(None, None, self.alarm["id"], "snooze")
                used = True
        elif self.audio.on and key in ("volume-up", "volume-down"):
            self.do_Volume(None, None, min(100, max(0, self.audio.volume + (10 if key == "volume-up" else -10))))
            used = True
        if self.dark:
            self.screen.off()                           # the key has woken the screen: dark again
        return GLib.Variant("(b)", (used,))

    # -- what a person does
    def do_Dial(self, _sender, _call, number, options):
        number = numbers.dialable(number)
        if not number:
            raise Refused("Number", "That is not a number to call.")
        if numbers.is_code(number):
            raise Refused("Code", "That is a code for the network.")
        urgent = emergency.is_one(number, conf.region(self.settings), self.modem.emergency_numbers())
        if urgent and not options.get("confirmed"):
            raise Refused("Confirm", "This calls the emergency services.")
        why, words = mm.problem(self.modem, self.flight)
        past = urgent and self.without_mm() and direct.Direct.there()
        if urgent and self.flight or past:
            pass                                    # the radio is switched on for it
        elif urgent:
            if mm.VOICE not in self.modem.props:
                raise Refused("Emergency", "This phone cannot make an emergency call right now. " + (words or "") +
                              " Use another phone.")
        elif why:
            raise Refused("Line", words)
        same = next((t for t in self.talks if t.state in ("dialling", "ringing out") and not t.incoming and
                     (not urgent or t.number == number)), None)
        if same is not None:
            return GLib.Variant("(u)", (same.id,))
        before = [o for o in self.talks if o.state != "ended"] if urgent else []
        if not urgent and not self.can_hold and any(o.state in ("active", "held") for o in self.talks):
            raise Refused("Busy", "This network cannot hold a call. End the one that goes on first.")
        for o in before:                            # nothing goes before a call for help
            self.do_HangUp(None, None, o.id)
        t = Talk(self.store.begin_call(number, False), number, False, "dialling")
        self.name_it(t)
        for old in [o for o in self.talks if o.state == "ended"]:
            self.forget(old)
        self.talks.append(t)

        def dialled(path, error):
            if path is not None:
                t.path = path
            if error is not None and t.state != "ended" and not (t.path and t.path in self.modem.calls and t.state == "active"):
                if t.path in self.modem.calls:
                    self.modem.calls.pop(t.path)
                self.ended(t, "error")
                self.refresh()
        if not past and direct.Direct.there():
            self.direct.say("calling")              # (a search for networks holds ModemManager's line for minutes)
        if past:
            self.help_past_mm(t)
        elif urgent and self.flight:
            self.radio_for(t, lambda: self.modem.dial(number, dialled))
        elif before:
            GLib.timeout_add(HANG_UP_FIRST, lambda: self.modem.dial(number, dialled) and False)
        else:
            self.modem.dial(number, dialled)
        self.refresh()
        return GLib.Variant("(u)", (t.id,))

    def without_mm(self):
        """ModemManager has no calls for this modem: no SIM card, or one that is locked; or it is away."""
        return mm.VOICE not in self.modem.props and mm.problem(self.modem)[0] in ("no-modem", "no-sim", "sim-error", "pin", "puk", "locked",
                                                                                           "failed")

    def help_past_mm(self, t):
        """A call for help without a SIM card: the modem's daemon switches the radio on and dials."""
        t.direct = True
        if not self.direct.say("emergency " + numbers.clean(t.number)):
            GLib.idle_add(self.no_help, t)

    def no_help(self, t):
        if t.state != "ended":
            t.words = "No network took the call. Use another phone."
            self.ended(t, "error")
            self.refresh()
        return False

    def daemon_said(self, words):
        if words[:2] == ["call", "busy"]:
            self.busy_at = time.monotonic()
        t = next((t for t in self.talks if t.direct and t.state != "ended"), None)
        if t is None:
            return
        if words[:2] == ["call", "start"]:
            t.state = "ringing out"
        elif words[:2] == ["call", "active"]:
            t.state = "active"
            if not t.answered:
                t.answered, t.since = store.now_ms(), mono_ms()
                self.store.answer_call(t.id)
        elif words[:2] == ["call", "end"]:
            if not t.answered and not t.hung_up:
                self.no_help(t)
                return
            self.ended(t, "")
        elif words and words[0] in ("emergency", "gone") or words == ["modem", "offline"]:
            self.no_help(t)
            return
        self.refresh()

    def radio_for(self, t, go):
        """An emergency call in aeroplane mode: the radio comes on, then it is dialled."""
        self.system.call(*NM, "org.freedesktop.DBus.Properties", "Set", GLib.Variant(
            "(ssv)", (NM[0], "WwanEnabled", GLib.Variant("b", True))), None, Gio.DBusCallFlags.NONE, 5000, None, None)

        def over():
            if self.urgent is not None and self.urgent[0] is t:
                self.urgent = None
                if t.state != "ended" and direct.Direct.there():
                    self.help_past_mm(t)
                elif t.state != "ended":
                    t.words = "The phone's radio does not come on. Use another phone."
                    self.ended(t, "error")
                    self.refresh()
            return False
        self.urgent = (t, go)
        GLib.timeout_add_seconds(RADIO_WAIT, over)

    def do_Answer(self, _sender, _call, call, how):
        t = self.talk(call)
        if t.state not in ("ringing", "waiting"):
            return
        self.ringer.stop()
        t.silenced = True
        busy = self.others(t)

        def failed(_answer, error):
            if error is None or t.state not in ("ringing", "waiting"):
                return
            if busy and how != "end":                       # it cannot hold: say so, nothing was ended
                self.can_hold = False
                self.tell("Line")
                self.say("This network cannot hold a call. End the first one to answer.")
            elif busy:
                self.end_and_answer(t, busy)
            else:
                self.say("The call could not be answered.")
        if not busy:
            self.modem.call(t.path, mm.CALL, "Accept", None, None, failed)
        else:
            self.modem.call(self.modem.path, mm.VOICE, "HangupAndAccept" if how == "end" else "HoldAndAccept", None, None, failed)
        self.refresh()

    def end_and_answer(self, t, busy):
        """Without the network's help: hang up, then answer."""
        for other in busy:
            other.hung_up = True
            if other.path:
                self.modem.call(other.path, mm.CALL, "Hangup")
        left = [10]

        def look():
            left[0] -= 1
            if t.state == "ended" or not left[0]:
                return False
            if self.others(t):
                return True
            self.modem.call(t.path, mm.CALL, "Accept")
            return False
        GLib.timeout_add(500, look)

    def do_Decline(self, _sender, _call, call, text):
        t = self.talk(call)
        t.silenced = True
        if self.others(t):
            t.ignored = True                    # hanging up could end the call that goes on; it rings out instead
        else:
            t.declined = True
            self.modem.call(t.path, mm.CALL, "Hangup")
        self.ringer.stop()
        self.refresh()
        if text and t.number:
            try:
                self.send(t.number, text)
            except sqlite3.Error as e:
                log("Decline: %s" % type(e).__name__)
                self.look_at_file(e)
                self.notes.show("refused", "The text was not sent", "The call was declined. There may be no room left on the phone.",
                                "dialog-warning-symbolic")

    def do_HangUp(self, _sender, _call, call):
        t = next((t for t in self.talks if t.id == call), None)
        if t is None:
            return
        if t.state == "ended":
            self.forget(t)
            return
        t.hung_up = True
        if t.direct:
            self.direct.say("hangup")
            self.ended(t, "")
            self.refresh()
            return
        if t.path is None:                      # the modem has not even heard of it; call_changed ends it when it does
            if self.urgent is not None and self.urgent[0] is t:
                self.urgent = None
                self.ended(t, "")
            self.refresh()
            return

        def done(_answer, error):
            if error is not None and t.state != "ended":
                self.modem.call(self.modem.path or mm.ROOT, mm.VOICE, "HangupAll")
        self.modem.call(t.path, mm.CALL, "Hangup", None, None, done)

    def do_Hold(self, *_):
        """Hold and take back, or change between two."""
        def done(_answer, error):
            if error is not None:
                self.can_hold = False
                self.tell("Line")
                self.say("This network cannot hold a call.")
        self.modem.call(self.modem.path or mm.ROOT, mm.VOICE, "HoldAndAccept", None, None, done)

    def do_Tone(self, _sender, _call, digits):
        t = next((t for t in self.talks if t.state == "active"), None)
        if t is not None:
            for digit in digits:
                if digit in "0123456789*#ABCD":
                    self.modem.call(t.path, mm.CALL, "SendDtmf", GLib.Variant("(s)", (digit,)))

    def do_Mute(self, _sender, _call, muted):
        self.audio.set_muted(muted)
        self.tell("Audio")

    def do_Route(self, _sender, _call, route):
        if route not in sound.ROUTES:
            raise Refused("Route", "There is no such way.")
        if "bluetooth" in self.audio.routes and (route == "bluetooth") != self.settings["bluetooth_first"]:
            self.settings["bluetooth_first"] = self.audio.blue_first = route == "bluetooth"     # so the next call goes there, too
            conf.save(self.settings)
        self.audio.route = route
        self.audio.set_route(route)
        self.tell("Audio")
        self.settle_near()

    def do_Volume(self, _sender, _call, percent):
        self.audio.set_volume(percent)
        self.settings["call_volume"] = self.audio.volume
        conf.set_level("call", self.audio.volume)
        self.tell("Audio")

    def missed(self, row):
        """The notification of a missed call; several of one person are one."""
        mine = [r for r in self.ask((), self.store.missed) if r["key"] == row["key"]]
        person = self.who(row["number"])
        name = person["name"] if person else numbers.pretty(row["number"], self.store.region) or "Hidden number"
        when = conf.clock(row["start"] / 1000)
        self.notes.show("missed:" + row["key"], name, "Missed call, %s" % when if len(mine) < 2 else "%d missed calls, the last at %s"
                        % (len(mine), when), "call-missed-symbolic", (("call", "Call back"), ("message", "Message")) if row["number"] else (),
                        category="call.unanswered")

    def do_SeeCalls(self, *_):
        for row in self.store.missed():
            self.notes.drop("missed:" + row["key"])
        if self.store.see_calls():
            self.tell("Unseen")

    def do_Block(self, _sender, _call, number, blocked):
        self.store.block(number, blocked)
        self.emit("LogChanged")
        self.emit("TextsChanged", GLib.Variant("(x)", (0,)))

    def do_Remind(self, _sender, _call, number, minutes):
        self.store.remind(number, time.time() + minutes * 60)
        self.reminders()

    def reminders(self):
        """Call somebody back: due ones are shown, the next one is waited for,
        also while the phone sleeps."""
        if self.reminder_timer:
            GLib.source_remove(self.reminder_timer)
            self.reminder_timer = 0
        now = time.time()
        for row in self.ask((), self.store.reminders):
            if row["due"] <= now + 1:
                person = self.who(row["number"])
                name = person["name"] if person else numbers.pretty(row["number"], self.store.region)
                self.notes.show("remind:" + self.store.key(row["number"]), "Call %s back" % name, "You asked to be reminded.",
                                "alarm-symbolic", (("call", "Call"), ("message", "Message")), category="x-kite.reminder")
                self.ringer.text(self.settings)
                self.ask(None, self.store.reminded, row["id"])
                continue
            self.reminder_timer = GLib.timeout_add_seconds(max(1, min(int(row["due"] - now) + 1, 86400)),
                                                           lambda: setattr(self, "reminder_timer", 0) or self.reminders())
            if self.wake != row["due"]:
                self.wake = row["due"]
                self.bus.call(*LIFE, "WakeFor", GLib.Variant("(sts)", ("kite-calls", int(row["due"]), "Call somebody back")),
                              None, Gio.DBusCallFlags.NO_AUTO_START, 3000, None, None)
            break
        return False

    def say(self, words):
        self.emit("Said", GLib.Variant("(s)", (words,)))

    # ------------------------------------------------- whoever shows calls --
    def do_Host(self, sender, _call, kind):
        self.hosts[sender] = kind
        self.away.discard(sender)
        self.follow(sender, self.host_gone)
        self.ring_note()
        if self.host_timer:
            GLib.source_remove(self.host_timer)
            self.host_timer = 0

    def do_Unhost(self, sender, *_):
        self.host_gone(sender)

    def host_gone(self, sender):
        was = self.hosts.pop(sender, None)
        self.away.discard(sender)
        if self.left():                                 # the lock is open, and behind it nobody shows what still rings
            self.ring_note()
        if was is not None and (self.alarm or any(t.state != "ended" for t in self.talks)):
            self.falls += 1
            if self.falls < 6:
                self.host_tries = min(self.host_tries, 1)
                self.need_screen()
            else:                                       # it falls each time: the notification has to do
                self.host_tries = 4
                self.no_host()

    def do_Away(self, sender, _call, away):
        """Whoever shows what rings is not in front any more (somebody went Home, or to another app), or is again. It goes on
        ringing, so a card has to say so and lead back."""
        if sender in self.hosts:
            (self.away.add if away else self.away.discard)(sender)
            self.ring_note()

    def left(self):
        """There are programs that show what rings, and somebody has left them all."""
        return bool(self.hosts) and self.away >= self.hosts.keys()

    def ring_note(self):
        """The card for what rings and nobody sees: no program shows it, or it was left."""
        there = self.hosts and not self.left()
        ringing = next((t for t in self.talks if t.ringing()), None)
        if ringing is None or there:
            self.notes.drop("ringing")
        else:
            self.notes.show("ringing", ringing.name or numbers.pretty(ringing.number, self.store.region) or "Hidden number",
                            "Incoming call", "call-incoming-symbolic", (("answer", "Answer"), ("decline", "Decline")),
                            category="call.incoming", urgency=2, resident=True)
        alarm = self.alarm
        if not alarm or there:
            self.notes.drop("alarm")
        else:
            again = [("snooze", "Snooze")] if alarm.get("snooze") else [("restart", "Start again")] if alarm.get("kind") == "timer" else []
            self.notes.show("alarm", alarm.get("title") or "Alarm", " · ".join(
                w for w in ("Timer" if alarm.get("kind") == "timer" else "Alarm", alarm.get("time")) if w), "kite-clock",
                again + [("dismiss", "Stop")], desktop="kite-clock", category="x-kite.clock", urgency=2, resident=True)

    def do_ShowCalls(self, *_):
        """The call's screen in front again (from the notification, the shell)."""
        if not self.hosts:
            self.need_screen()
        self.emit("Show")

    def do_Touched(self, *_):
        self.screen.used()

    def desktop_came(self):
        if self.alarm or any(t.state != "ended" for t in self.talks):
            self.host_tries = 0
            self.need_screen()

    def need_screen(self):
        if not self.hosts and not self.host_timer and self.host_tries < 4:
            self.start_screen()

    def start_screen(self):
        """systemd starts it, so that it does not end with this service. Not
        there after a while: once more; meanwhile a notification answers."""
        command = os.environ.get("KITE_CALL_SCREEN")
        if command:
            subprocess.Popen(command.split(), stdin=subprocess.DEVNULL, start_new_session=True)
        else:
            def started(bus, result):
                try:
                    bus.call_finish(result)
                except GLib.Error as e:
                    log("the call's screen does not start: %s" % e.message)
            self.bus.call("org.freedesktop.systemd1", "/org/freedesktop/systemd1", "org.freedesktop.systemd1.Manager",
                          "RestartUnit" if self.host_tries else "StartUnit", GLib.Variant("(ss)", (UNIT, "replace")), None,
                          Gio.DBusCallFlags.NONE, 5000, None, started)
        self.host_tries += 1
        if not self.host_timer:
            self.host_timer = GLib.timeout_add_seconds(HOST_WAIT, self.no_host)

    def no_host(self):
        self.host_timer = 0
        ringing = next((t for t in self.talks if t.ringing()), None)
        if self.hosts or not (ringing or self.alarm or self.talks):
            return False
        self.ring_note()
        if self.host_tries < 4:
            self.host_timer = GLib.timeout_add_seconds(5 * self.host_tries, lambda: (setattr(self, "host_timer", 0),
                                                                                    self.hosts or self.start_screen())[0])
        return False

    def acted(self, tag, action, words):
        """A button of a notification."""
        kind, _colon, key = tag.partition(":")
        number = next((r["number"] for r in self.ask((), lambda: self.store.calls(1, key=key))), key)
        try:
            if tag == "ringing":
                t = next((t for t in self.talks if t.ringing()), None)
                if t is not None and action in ("answer", "decline"):
                    self.do_Answer(None, None, t.id, "") if action == "answer" else self.do_Decline(None, None, t.id, "")
                elif t is not None:
                    self.do_ShowCalls()
            elif tag == "alarm":
                if self.alarm and action in ("snooze", "restart", "dismiss"):
                    self.do_AlarmAnswer(None, None, self.alarm["id"], action)
                elif self.alarm:
                    self.do_ShowCalls()
            elif tag == "call":
                live = [t for t in self.talks if t.state != "ended"]
                if action == "hangup" and live:
                    self.do_HangUp(None, None, live[0].id)
                elif live:
                    self.do_ShowCalls()
            elif kind in ("missed", "remind"):
                self.notes.drop(tag)
                self.ask(0, self.store.see_calls, key)
                self.tell("Unseen")
                if action == "call":
                    self.do_Dial(None, None, number, {})
                else:
                    self.launch(["kite-messages", "--to", number] if action == "message" else ["kite-calls", "--tab", "recents"])
            elif kind == "text":
                self.text_acted(int(key), action, words)
            elif tag == "full":
                self.launch(["kite-settings", "storage"])
            elif tag == "sim":
                self.launch(["kite-calls", "--sim"])
            elif tag == "people":
                self.launch(["kite-contacts", "--tab", "manage"])
            elif tag in ("broken", "refused"):
                self.launch(["kite-calls"])
        except Refused as e:
            self.notes.show("refused", "That did not work", e.words, "dialog-warning-symbolic")
        except sqlite3.Error as e:
            log("a notification: %s" % type(e).__name__)
            self.look_at_file(e)
            wrote = action == "reply" and (words or "").strip()     # the field it was written in has gone
            self.notes.show("refused", "The text was not sent" if wrote else "That did not work", "There may be no room left on the phone." +
                            (" You wrote: " + wrote if wrote else ""), "dialog-warning-symbolic")

    def launch(self, command):
        """An app, outside of this service, so that it lives on and pauses as others do."""
        try:
            env = dict(os.environ)
            if screen.display():
                env["WAYLAND_DISPLAY"] = screen.display()
            self.children = [c for c in self.children if c.poll() is None]
            self.children.append(subprocess.Popen([RUN_APP, *command] if os.path.exists(RUN_APP) else command, env=env,
                                                  stdin=subprocess.DEVNULL, start_new_session=True))
        except OSError as e:
            log("cannot start %s: %s" % (command[0], e.strerror))

    # ------------------------------------------------------------- texts --
    def text_came(self, sms):
        """Keep first, then let the modem forget, then tell."""
        name = "%s|%s" % (self.modem.run, sms.path)
        if self.shut:                                           # it stays where it is until the owner has signed in
            if sms.state != mm.SMS_RECEIVING and name not in self.heard and time.monotonic() - self.began > 5:
                self.ringer.text(self.settings, quiet=do_not_disturb() or bool(self.talks))
            self.heard.add(name)
            return
        if sms.state == mm.SMS_RECEIVING:
            self.part_came(name, sms)
            return
        waits = self.parts.pop(name, 0)
        if waits:
            GLib.source_remove(waits)
        self.halves = [h for h in self.halves if h[0] != name]
        if sms.kind == 3:                                       # a delivery report, not a text
            self.modem.forget_text(sms.path)
            return
        when = stamp(sms.stamp)
        words, quiet = texts.readable(sms.text, sms.data)
        try:
            if self.store.temporary:
                raise sqlite3.OperationalError("no file")
            old = self.store.seen_before(sms.number, words, when, self.modem.run)
            if old is None and when is not None:
                old = self.store.part_of(sms.number, when, self.modem.run)
            if old is not None:
                self.store.rename(old, name)
            blocked = self.store.is_blocked(sms.number) or quiet
            row, thread, new = self.store.add_in(sms.number, words, when, name, read=blocked)
        except (sqlite3.Error, OSError) as e:                   # a full disk: the modem keeps it, we come back
            log("a text could not be kept: %s" % type(e).__name__)
            if store.busy(e):
                self.wait_for_room(soon=True)
                return
            if isinstance(e, sqlite3.Error):
                self.look_at_file(e)
            if not self.full:
                self.full = True
                self.notes.show("full", "No room for new texts", "The phone's storage is full. New texts wait in the modem, "
                                "which holds only a few. Free some space.", "drive-harddisk-symbolic", urgency=2)
                self.wait_for_room()
            return
        self.full = False

        def forgotten(_answer, error):
            try:
                if error is None:
                    self.store.forgotten(row)
            except sqlite3.Error:                               # only a note for later; the text is safe
                pass
            if error is not None:                               # or the modem's few places fill up
                self.wait_for_room()
        self.modem.forget_text(sms.path, forgotten)
        if new:
            self.text_told(thread, quiet=blocked)

    def wait_for_room(self, soon=False):
        if not self.room_timer:
            self.room_timer = GLib.timeout_add(BUSY_WAIT if soon else int(60000 * float(os.environ.get("KITE_TEST_SPEED", "1"))), self.try_again)

    def part_came(self, name, sms):
        """A long text that is not whole yet. The parts have a place each in the modem, and
        what never becomes whole would keep it for ever. (Its age is not read from its time stamp:
        with a wrong clock the first half would go while the second is on its way.)"""
        if name in self.parts:
            return
        self.parts[name] = GLib.timeout_add_seconds(PART_WAIT, self.part_missing, name, sms)
        self.halves.append((name, sms.path))
        while len(self.halves) > PARTS_KEPT:
            old, path = self.halves.pop(0)
            waits = self.parts.pop(old, 0)
            if waits:
                GLib.source_remove(waits)
                self.forget_half(old, path)

    def forget_half(self, name, path):
        if name.startswith(self.modem.run + "|"):               # in another run of ModemManager the path is another text's
            self.modem.forget_text(path)

    def try_again(self):
        self.room_timer = 0
        if self.store.temporary and not self.store.recover() or not self.store.save_calls():
            self.wait_for_room()
            return False
        self.full = False
        if self.modem.path and mm.MESSAGING in self.modem.props:
            self.modem.read_texts()
        self.emit("LogChanged")
        self.send_next()
        return False

    def part_missing(self, name, sms):
        def rest_never_came():
            if name in self.parts:
                self.parts.pop(name)
                self.forget_half(name, sms.path)
            return False
        self.parts[name] = GLib.timeout_add_seconds(PART_KEEP, rest_never_came)
        try:
            _row, thread, new = self.store.add_in(sms.number, "Part of a long text has not arrived yet.", stamp(sms.stamp), name, "part")
        except sqlite3.Error:
            return False
        if new:
            self.text_told(thread, quiet=self.ask(False, self.store.is_blocked, sms.number))
        return False

    def text_told(self, thread, quiet=False):
        self.emit("TextsChanged", GLib.Variant("(x)", (thread,)))
        self.tell("Unseen")
        if thread in self.viewing.values():         # somebody is reading it as it comes
            self.do_ReadThread(None, None, thread)
            return
        if quiet:
            return
        self.text_note(thread)
        self.ringer.text(self.settings, quiet=do_not_disturb() or bool(self.talks))

    def text_note(self, thread):
        row = self.store.thread_row(thread)
        new = [t for t in self.store.texts(thread, 5) if not t["read"]][-3:]
        if not new:
            return
        person = self.who(row["number"])
        number = numbers.pretty(row["number"], self.store.region)
        title = person["name"] if person else number
        code = texts.code(new[-1]["text"])
        actions = ([("copy:" + code, "Copy %s" % code)] if code else []) + [("read", "Mark as read")]
        self.notes.show("text:%d" % thread, title, "\n".join(texts.one_line(t["text"], 400) for t in new), "kite-messages", actions,
                        desktop="kite-messages", category="im.received",
                        reply="Reply" if numbers.is_number(row["number"]) and not code else None)

    def text_acted(self, thread, action, words):
        row = self.store.thread_row(thread)
        if row is None:
            return
        if action == "reply" and words and words.strip():
            self.send(row["number"], words.strip())
            self.do_ReadThread(None, None, thread)
        elif action == "read":
            self.do_ReadThread(None, None, thread)
        elif action.startswith("copy:"):
            try:
                env = dict(os.environ, WAYLAND_DISPLAY=screen.display() or "")
                subprocess.run(["wl-copy"], input=action[5:].encode(), env=env, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=3, check=True)
            except (OSError, subprocess.SubprocessError) as e:
                log("copy: %s" % type(e).__name__)
                self.launch(["kite-messages", "--thread", str(thread)])     # there it can be read, and copied
                return
            self.do_ReadThread(None, None, thread)
        elif action == "retry":
            for text in self.store.texts(thread, 5):
                if text["state"] == "failed":
                    self.do_Retry(None, None, text["id"])
        else:
            self.launch(["kite-messages", "--thread", str(thread)])

    def do_ReadThread(self, _sender, _call, thread):
        self.notes.drop("text:%d" % thread)
        if self.store.mark_read(thread):
            self.emit("TextsChanged", GLib.Variant("(x)", (thread,)))
            self.tell("Unseen")

    def do_Viewing(self, sender, _call, thread):
        """The conversation a person is looking at (0: none any more)."""
        if thread:
            self.viewing[sender] = thread
            self.follow(sender, self.view_gone)
            self.do_ReadThread(None, None, thread)
        else:
            self.viewing.pop(sender, None)

    def view_gone(self, sender):
        self.viewing.pop(sender, None)

    def do_Changed(self, _sender, _call, what, thread):
        """A screen changed the log or a conversation itself (deleted, undone)."""
        if what == "texts":
            if thread and not any(not t["read"] for t in self.store.texts(thread, 5)):
                self.notes.drop("text:%d" % thread)
            self.emit("TextsChanged", GLib.Variant("(x)", (thread,)))
            self.send_next()                                # one that waited may be back
        else:
            self.emit("LogChanged")
        self.tell("Unseen")
        self.wipe_later()

    def wipe_later(self):
        """What was deleted is wiped once nobody can want it back (store.UNDO)."""
        if not self.wipe_timer and self.ask(False, self.store.has_deleted):
            def wipe():
                self.wipe_timer = 0
                try:
                    self.store.purge()
                    self.people.purge()
                    self.wipe_later()
                except sqlite3.Error:
                    pass
                return False
            self.wipe_timer = GLib.timeout_add_seconds(store.UNDO + 60, wipe)

    def send(self, number, text):
        row, thread = self.store.add_out(number, text)
        self.emit("TextsChanged", GLib.Variant("(x)", (thread,)))
        self.send_next()
        return row

    def do_SendText(self, _sender, _call, number, text):
        if not text.strip():
            raise Refused("Empty", "There is nothing to send.")
        number = numbers.dialable(number)
        if not number or numbers.is_code(number):
            raise Refused("Number", "Texts can only be sent to a number.")
        return GLib.Variant("(x)", (self.send(number, texts.plain_marks(text)),))

    def do_Retry(self, _sender, _call, text):
        row = self.store.text(text)
        if row is not None and row["out"] and row["state"] == "failed":
            self.tries.pop(text, None)
            self.store.set_state(text, "waiting")
            self.notes.drop("text:%d" % row["thread"])
            self.emit("TextsChanged", GLib.Variant("(x)", (row["thread"],)))
            self.send_next()

    def send_next(self):
        try:
            self._send_next()
        except sqlite3.Error as e:
            log("sending: %s" % type(e).__name__)
            self.sending = 0
            self.wait_for_room()

    def _send_next(self):
        """One text at a time, the oldest first; without a network they wait."""
        if self.sending or self.send_timer:
            return
        why = mm.problem(self.modem, self.flight)[0]
        row = next(iter(self.store.waiting()), None) if why in ("", "texts-only") else None
        if row is None:
            self.settle_holds()
            return
        self.sending = row["id"]
        self.settle_holds()
        self.store.set_state(row["id"], "sending")
        thread = self.store.text(row["id"])["thread"]
        self.emit("TextsChanged", GLib.Variant("(x)", (thread,)))

        def done(error):
            try:
                kept(error)
            except sqlite3.Error as e:                          # its state stays "sending" on the disk: shown as unsure later
                log("sending: %s" % type(e).__name__)
                self.sending = 0
                self.wait_for_room()

        def kept(error):
            tried = self.tries.get(row["id"], 0)
            if error is None:
                self.store.set_state(row["id"], "sent")
                self.tries.pop(row["id"], None)
            elif error.matches(Gio.io_error_quark(), Gio.IOErrorEnum.TIMED_OUT) or "Timeout" in error.message:
                # it may have gone: sending it again is for the person to decide
                self.not_sent(row["id"], thread, "unsure")
            elif mm.problem(self.modem, self.flight)[0] not in ("", "texts-only"):
                self.store.set_state(row["id"], "waiting")          # the network went: it waits for the next one
            elif tried < len(RETRIES):
                self.tries[row["id"]] = tried + 1
                self.store.set_state(row["id"], "waiting")

                def again():
                    self.send_timer = 0
                    self.send_next()
                    return False
                self.send_timer = GLib.timeout_add(int(RETRIES[tried] * 1000 * float(os.environ.get("KITE_TEST_SPEED", "1"))), again)
            else:
                self.not_sent(row["id"], thread, "refused")
            self.sending = 0
            self.emit("TextsChanged", GLib.Variant("(x)", (thread,)))
            self.send_next()
            self.settle_holds()
        self.modem.send_text(row["number"], row["text"], done)

    def not_sent(self, text, thread, reason):
        self.store.set_state(text, "failed", reason)
        self.tries.pop(text, None)
        if thread not in self.viewing.values():
            row = self.store.text(text)
            person = self.who(row["number"])
            self.notes.show("text:%d" % thread, "Text not sent", "To %s" % (person["name"] if person else numbers.pretty(
                row["number"], self.store.region)), "kite-messages", (("retry", "Try again"),), desktop="kite-messages",
                category="im.error")

    # -------------------------------------------- codes for the network, SIM --
    def do_Code(self, _sender, invocation, code):
        why, words = mm.problem(self.modem, self.flight)
        if mm.USSD not in self.modem.props or why not in ("", "texts-only", "no-voice"):
            raise Refused("Line", words or "This network takes no codes.")
        going_on = self.modem.get(mm.USSD, "State", 1) == 3

        def answered(answer, error):
            if error is not None:
                invocation.return_dbus_error(ERROR + "Code", "The network did not accept this code.")
            else:
                invocation.return_value(GLib.Variant("(sb)", (answer[0], self.modem.get(mm.USSD, "State", 1) == 3)))
        self.modem.call(self.modem.path, mm.USSD, "Respond" if going_on else "Initiate", GLib.Variant("(s)", (code,)), "(s)",
                        answered, timeout=90000)
        return invocation

    def ussd_changed(self):
        pass

    def do_CancelCode(self, *_):
        if self.modem.path:
            self.modem.call(self.modem.path, mm.USSD, "Cancel")

    def _sim(self, invocation, method, args, wrong):
        path = self.modem.get(mm.MODEM, "Sim", "/")
        if path in ("/", None):
            raise Refused("Line", "There is no SIM card.")

        def done(_answer, error):
            if error is None:
                invocation.return_value(None)
            elif "IncorrectPassword" in error.message or "SimPuk" in error.message or "Incorrect" in error.message:
                invocation.return_dbus_error(ERROR + "Wrong", wrong)
            else:
                invocation.return_dbus_error(ERROR + "Failed", "The SIM card did not accept it.")
        self.modem.call(path, mm.SIM, method, args, None, done)
        return invocation

    def do_Unlock(self, _sender, invocation, pin):
        return self._sim(invocation, "SendPin", GLib.Variant("(s)", (pin,)), "Wrong PIN")

    def do_Unblock(self, _sender, invocation, puk, pin):
        return self._sim(invocation, "SendPuk", GLib.Variant("(ss)", (puk, pin)), "Wrong PUK")

    # ---------------------------------------------------------- settings --
    def do_Set(self, _sender, _call, setting, value):
        level = setting[:-7] if setting.endswith("_volume") else ""
        if setting == "ring_mode" and value in conf.MODES:
            conf.set_ring_mode(value)
        elif level in conf.LEVELS and type(value) is int:
            conf.set_level(level, min(100, max(0, value)))
        elif setting in conf.DEFAULTS and type(value) is type(conf.DEFAULTS[setting]):
            self.settings[setting] = value
            conf.save(self.settings)
        else:
            raise Refused("Setting", "There is no such setting.")
        self.read_settings(setting)

    def read_settings(self, setting=""):
        """Ours, or the volume panel's: something in the files has changed."""
        before, self.settings = self.settings, conf.load()
        if self.settings["call_volume"] != self.audio.volume and self.audio.on:
            self.audio.set_volume(self.settings["call_volume"])
            self.tell("Audio")
        if setting == "region":
            self.region_changed()
        if self.settings["ring_mode"] != before["ring_mode"] and self.ringer.sounding:
            self.ringer.stop()
            self.refresh()
        self.tell("Settings", "RingMode")

    def do_Try(self, _sender, _call, name):
        """Hear a ringtone in the settings ("" stops it)."""
        old = getattr(self, "trial", None)
        if old is not None:
            old.stop()
        self.trial = None
        if name and not self.ringer.sounding and not self.talks:
            self.trial = sound.Player(sound.tone(name) if name != "text" else os.path.join(sound.SOUNDS, "text.wav"), "event",
                                      self.settings["ring_volume"] / 100.0, loop=False)

    # ------------------------------------------------------------ alarms --
    def do_AlarmBegin(self, sender, _call, alarm):
        """Clock rings (kite-clock --ring makes the sound): the screen for it. Several
        may ring; the newest is shown, the others after it."""
        self.alarm_count += 1
        about = {k: v for k, v in alarm.items() if isinstance(v, (str, bool, int))}
        about["id"] = self.alarm_count
        self.alarms.append((sender, about))
        self.follow(sender, self.alarm_gone)
        self.screen.on()
        self.alarm_changed()
        self.host_tries = 0
        self.need_screen()
        return GLib.Variant("(u)", (self.alarm_count,))

    @property
    def alarm(self):
        return self.alarms[-1][1] if self.alarms else {}

    def alarm_changed(self):
        self.settle_holds()
        if not self.talks and not self.alarm:
            self.away.clear()
        if self.left() or not self.alarm:
            self.ring_note()
        self.tell("Alarm", "Sounding")

    def alarm_gone(self, sender):
        for number in [a["id"] for s, a in self.alarms if s == sender]:
            self.do_AlarmEnd(None, None, number)

    def do_AlarmEnd(self, _sender, _call, number):
        self.alarms = [a for a in self.alarms if a[1]["id"] != number]
        self.alarm_changed()
        if not self.alarms and not self.talks:
            self.screen.off_again()

    def do_AlarmAnswer(self, _sender, _call, number, answer):
        sender = next((s for s, a in self.alarms if a["id"] == number), None)
        if sender:
            self.emit("AlarmAnswered", GLib.Variant("(us)", (number, answer)), to=sender)

    # ------------------------------------------------------------ people --
    def do_Search(self, _sender, _call, query, limit):
        rows = self.people.search(query, min(limit or 20, 200))
        return GLib.Variant("(aa{sv})", ([table({"uid": r["uid"], "name": r["name"], "second": r["second"], "label": r["label"] or "",
                                                "number": r["number"] or "", "photo": bool(r["photo"])}) for r in rows],))

    def do_Who(self, _sender, _call, number):
        row = self.who(number)
        return GLib.Variant("(a{sv})", (table({"uid": row["uid"], "name": row["name"], "label": row["label"],
                                              "photo": bool(row["photo"])}) if row else {},))

    def do_Photo(self, _sender, _call, uid):
        return GLib.Variant("(ay)", (self.people.photo(uid) or b"",))

    def do_Touch(self, *_):
        for t in self.talks:
            self.name_it(t)
        self.emit("Changed", None, PEOPLE_PATH, PEOPLE)
        self.tell("Calls")

    # --------------------------------------------------------------- end --
    def stop(self):
        """A new version is installed, or the session ends: a call that goes on
        goes on, the next service takes it up."""
        self.ringer.stop()
        if not self.audio.on:
            self.worker.run(self.audio.restore)
        self.worker.run(self.ringer.loud.restore)
        self.worker.wait()
        self.direct.close()
        self.modem.close()
        self.store.close()
        self.people.close()


def stamp(text):
    """ModemManager's time of a text ("2026-12-25T09:48:00+07:00") in ms, or None."""
    text = str(text or "").replace("Z", "+00:00")
    if len(text) > 3 and text[-3] in "+-" and text[-3:].lstrip("+-").isdigit():
        text += ":00"
    try:
        when = datetime.datetime.fromisoformat(text)
        return int(when.timestamp() * 1000)
    except (ValueError, OverflowError, OSError):
        return None


def do_not_disturb():
    """The shell's switch (kiteshell.notify), read from its file."""
    import json
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    try:
        with open(os.path.join(base, "kite", "notifications.json"), encoding="utf-8") as f:
            return bool(json.load(f).get("do-not-disturb"))
    except (OSError, ValueError, AttributeError):
        return False


def show_help_info():
    """What a helper may see lies outside the home, too: again after a home came back from a backup."""
    from . import helpinfo
    try:
        helpinfo.publish()
    except OSError as e:
        log("emergency information: %s" % e.strerror)
    return False


def main():
    os.umask(0o077)
    loop = GLib.MainLoop()
    session = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    system = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
    session.set_exit_on_close(True)
    system.set_exit_on_close(True)                  # systemd starts us again when there is a bus
    phone = []
    status = [0]

    def lost(*_):
        status[0] = 3                               # another one is there
        loop.quit()
    if session.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "NameHasOwner",
                         GLib.Variant("(s)", (NAME,)), None, Gio.DBusCallFlags.NONE, 5000, None).unpack()[0]:
        return 3
    # the objects first: who starts us over D-Bus asks the moment the name is there
    phone.append(Phone(session, system))
    GLib.idle_add(show_help_info, priority=GLib.PRIORITY_LOW)
    Gio.bus_own_name_on_connection(session, PEOPLE, Gio.BusNameOwnerFlags.NONE, None, None)
    Gio.bus_own_name_on_connection(session, NAME, Gio.BusNameOwnerFlags.DO_NOT_QUEUE, lambda *_: log("ready"), lost)
    for number in (signal.SIGTERM, signal.SIGINT):
        GLib.unix_signal_add(GLib.PRIORITY_HIGH, number, lambda: loop.quit() or False)
    loop.run()
    if phone:
        phone[0].stop()
    return status[0]
