"""When the phone sleeps, what wakes it, and the shared check-ins.

Falling asleep, in this order, so that no call is lost:

 1. The kernel's count of wake-up events is read, on a thread: the read waits
    while a driver is still busy with one (a message of the modem).
 2. Everything that may keep the phone awake is asked: sound, holds, calls, the
    hotspot, programs that asked logind.
 3. The main loop deals with all that has come in meanwhile, and the rule is
    asked once more.
 4. The count is written back. That fails if an event came since 1. From here to
    the moment the phone sleeps the kernel itself gives up when one comes.
 5. The clock chip gets the next alarm or check-in, and logind the order.

Two things are worse than an empty battery, a missed alarm and a missed call. So
the phone does not sleep while it cannot be told when the next alarm is, nor
when the clock chip does not take it.

The same rules hold while nobody is signed in (front.py).

logind, not /sys/power/state, because the mask in sleep.conf.d then holds, the
lock screen gets its moment and NetworkManager and the others are told."""
import os
import threading
import time

from gi.repository import Gio, GLib

from . import activity, device, policy, webapps

LOGIND = ("org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager")
MODEM = "org.freedesktop.ModemManager1"
VOICE, CALL, TERMINATED = MODEM + ".Modem.Voice", MODEM + ".Call", 7
RADIO = os.environ.get("KITE_MODEM_EVENTS", "/run/kite-modem/events")       # there while kite-modemd runs
NM = ("org.freedesktop.NetworkManager", "/org/freedesktop/NetworkManager")
SYSTEMD = ("org.freedesktop.systemd1", "/org/freedesktop/systemd1", "org.freedesktop.systemd1.Manager")
PROPERTIES = "org.freedesktop.DBus.Properties"
CHECK_LEAST, CHECK_MOST, CHECK_STEP = 8, 30, 3
QUIET = 2048                    # bytes a second: below it the app has what it wanted
ONLINE_WAIT = 15
RIDE_MS = 2000                  # after the screen came on: first the app one looks at, then the others
RECHECK = 60                    # nobody tells when the hotspot or another program's hold ends
UNDECIDED = 60                  # an app that is called again and again is never paused: sleep all the same
NO_SLEEP = 90                   # s: logind took the order to sleep, and nothing came of it
RINGS = 120                     # s: a timer of Clock that came due so shortly ago and is not started yet
CLOCK_UNITS = (["kite-clock-*.timer", "kite-clock-*.service"],)
NEXT = ("org.freedesktop.systemd1.Timer", "NextElapseUSecRealtime")


def log(text):
    print("kite-life: %s" % text, flush=True)


class Sleeper:
    def __init__(self, life):
        self.life = life
        self.rule = policy.Sleep()
        self.clock = life.clock
        self.asleep = False
        self.sound = False              # something plays that belongs to no app
        self.calls = set()
        self.found = []                 # holders that were asked for: sound of no app, inhibitors, hotspot, Clock, the modem
        self.radio_since = None         # the modem has been starting since
        self.last_checkin = time.time()
        self.dark_checks = 0
        self.refused_plugged = False
        self.wakes = {}                 # cookie -> (sender, app, unix time, reason)
        self.cookie = 0
        self.timer = self.checkin_timer = self.wake_timer = self.ride_timer = self.guard_timer = self.lock_timer = 0
        self.awake_since = self.clock()         # or dark, whichever came later
        self.trying = 0                 # the number of the attempt under way, 0 none
        self.attempts = 0
        self.reading = False
        self.alarm = (None, "")         # what the clock chip was set to, and for what
        self.clock_alarm = None         # when Clock rings next
        self.error = ""
        self.before = None
        self.checking = []
        self.webs = webapps.WebApps(self)
        self.lock = None                # logind's lock against sleep, for an alarm of ours that is near
        self.planning = 0               # Clock makes its timers anew: the clock was set
        self.signals = []
        self.stopped = False

    # ---------------------------------------------------------- helpers --
    def call(self, bus, name, path, interface, method, args, kind, done, timeout=3000):
        """done(answer) or done(None); never waits."""
        if bus is None:
            GLib.idle_add(lambda: (done(None), False)[1])
            return

        def finished(conn, result):
            try:
                value = conn.call_finish(result)
                value = value.unpack() if value is not None else ()
            except GLib.Error as e:
                self.error = e.message
                value = None
            if not self.stopped:
                done(value)
        bus.call(name, path, interface, method, args, GLib.VariantType.new(kind) if kind else None,
                 Gio.DBusCallFlags.NO_AUTO_START, timeout, None, finished)

    def listen(self, name, interface, member, path, callback, about=None):
        if self.life.system is not None:
            self.signals.append(self.life.system.signal_subscribe(name, interface, member, path, about,
                                                                  Gio.DBusSignalFlags.NONE, callback))

    # ------------------------------------------------------------ start --
    def start(self):
        self.listen(MODEM, VOICE, "CallAdded", None, lambda *a: self.call_changed(a[5].unpack()[0], True))
        self.listen(MODEM, VOICE, "CallDeleted", None, lambda *a: self.call_changed(a[5].unpack()[0], False))
        # One that is over stays in ModemManager's list until somebody deletes it;
        # and when it or the modem goes, nobody says so of each call.
        self.listen(MODEM, CALL, "StateChanged", None,
                    lambda *a: a[5].unpack()[1] == TERMINATED and self.call_changed(a[2], False))
        self.listen(MODEM, "org.freedesktop.DBus.ObjectManager", "InterfacesRemoved", None, lambda *_a: self.ask_calls())
        self.listen("org.freedesktop.DBus", "org.freedesktop.DBus", "NameOwnerChanged", "/org/freedesktop/DBus",
                    lambda *_a: self.ask_calls(), about=MODEM)
        self.listen(MODEM, MODEM + ".Modem", "StateChanged", None, lambda *_a: self.found_changed("radio"))
        self.listen(LOGIND[0], PROPERTIES, "PropertiesChanged", LOGIND[1], self.logind_changed, about=LOGIND[2])
        self.ask_calls()
        self.ask_allowed()
        if not getattr(self.life.daemon, "waiting", False):     # (before the first sign-in there is nobody's home to look into)
            self.webs.start()
        self.plan_checkin()

    def stop(self):
        self.stopped = True
        self.webs.stop()
        for name in ("timer", "checkin_timer", "wake_timer", "ride_timer", "guard_timer"):
            if getattr(self, name):
                GLib.source_remove(getattr(self, name))
                setattr(self, name, 0)
        self.unlock()
        for signal in self.signals:
            self.life.system.signal_unsubscribe(signal)
        self.signals = []

    def ask_allowed(self):
        def answered(answer):
            allowed = bool(answer) and answer[0] == "yes"
            if allowed and not device.can_count():
                log("%s/power/wakeup_count is not ours: a call could be lost while falling asleep, so no sleep"
                    % device.SYS)
                allowed = False
            if allowed != self.rule.allowed:
                self.rule.allowed = allowed
                self.told()
                self.look()
        self.call(self.life.system, *LOGIND, "CanSuspend", None, "(s)", answered)

    def inhibitors(self, done):
        """done(logind's list in a tuple) or done(None)."""
        self.call(self.life.system, *LOGIND, "ListInhibitors", None, "(a(ssssuu))", done)

    def logind_changed(self, *args):
        """Somebody began or ended to block something: it need not be looked for once a minute."""
        _interface, changed, dropped = args[5].unpack()
        if "BlockInhibited" in changed or "BlockInhibited" in dropped:
            if self.life.front is not None:
                self.life.front.ask()
            if self.rule.allowed is False:
                self.ask_allowed()                      # logind says "no" while anybody blocks sleep: is it over?
            self.found_changed("hold", "alarm")         # Clock's ring blocks as well, and lets go as it ends

    def found_changed(self, *kinds):
        """What was found, of these KINDS, may be over: ask again."""
        if any(k in kinds for k, _a, _t in self.found) and not self.rule.screen:
            self.found, self.sound = [], False
            self.rule.not_before = max(self.rule.not_before, self.clock() + policy.SETTLE)
            self.look()

    def told(self):
        self.life.tell_properties("SleepState", "Awake", "NextCheckIn")

    def ask_calls(self):
        """Which calls there are, anew."""
        if self.life.system is None:
            return
        self.calls = set()

        def modems(answer):
            for interfaces in (answer[0] if answer else {}).values():
                for path in interfaces.get(VOICE, {}).get("Calls", ()):
                    self.call(self.life.system, MODEM, path, PROPERTIES, "Get", GLib.Variant("(ss)", (CALL, "State")), "(v)",
                              lambda state, path=path: self.call_changed(path, bool(state) and state[0] != TERMINATED))
            self.look()
        self.modems(modems)

    def modems(self, done):
        self.call(self.life.system, MODEM, "/org/freedesktop/ModemManager1", "org.freedesktop.DBus.ObjectManager",
                  "GetManagedObjects", None, "(a{oa{sa{sv}}})", done)

    def call_changed(self, path, there):
        (self.calls.add if there else self.calls.discard)(path)
        self.look()

    # ------------------------------------------------- what keeps it awake --
    def holders(self):
        """[(kind, app, words)] as known now."""
        life = self.life
        out = [("call", "", "In a call")] if self.calls else []
        for hold in life.holds():
            app = life.hold_app(hold)
            if app is None or not app.paused:
                out.append(("hold", app.lead if app else hold.app_id, hold.reason or "It asked to go on"))
        for app in life.apps.values():
            for reason in app.reasons:
                if reason in ("sound", "record", "screen", "transfer", "system", "always"):
                    out.append((reason, app.lead, activity.TEXT[reason]))
        if self.planning:
            out.append(("alarm", "", "The clock was set"))
        out += self.found
        return sorted(set(out))

    def undecided(self):
        """An app has only just left the screen: what it does is not known yet."""
        life, now = self.life, self.clock()
        return now - self.awake_since < UNDECIDED and life.pausing() and any(not a.paused and not a.reasons and not a.ending and not a.stuck
                                      and policy.verdict(life.facts(a), now)[0] != "run" for a in life.apps.values())

    def gather(self, done, current=lambda: True):
        """Ask those who tell nothing by themselves; done() when all have answered. Not CURRENT any more: what they say is
        thrown away. (It would be written over what the next attempt has found, an alarm that rings for one.)"""
        life, found, left = self.life, [], [4]

        def one():
            left[0] -= 1
            if left[0] == 0 and current():
                self.found = sorted(set(found))
                self.sound = any(kind == "sound" for kind, _a, _t in found)
                life.follow_sound()
                done()

        def streams(answer):
            if answer is None:
                found.append(("sound", "", "The sound server does not answer"))
            for kind, pid, name, title in answer or ():
                if life.stream_app(pid, name) is None or not life.stream_app(pid, name).reasons:
                    found.append((kind, name or title, activity.TEXT[kind]))
            one()

        def inhibitors(answer):
            if life.front is not None:                  # the last word on whether the sign-in screen is dark
                life.front.told(answer[0] if answer else None)
            for what, who, why, mode, _uid, pid in (answer[0] if answer else ()):
                # not "idle": that is over when somebody has switched the screen off
                if mode == "block" and "sleep" in what.split(":") and pid != os.getpid():
                    found.append(("hold", who, why))
            one()

        def devices(answer):
            wanted = list(answer[0]) if answer else []
            waiting = [len(wanted)]
            if not wanted:
                one()

            def mode(value):
                if value and value[0] == 3:             # NM_802_11_MODE_AP
                    found.append(("hotspot", "", "The hotspot is on"))
                waiting[0] -= 1
                if waiting[0] == 0:
                    one()
            for path in wanted:
                self.call(life.system, NM[0], path, PROPERTIES, "Get", GLib.Variant(
                    "(ss)", (NM[0] + ".Device.Wireless", "Mode")), "(v)", mode)

        def radio(answer):
            """A phone that sleeps while its modem starts is in no network, and nobody can call it."""
            states = [i[MODEM + ".Modem"].get("State", 0) for i in (answer[0] if answer else {}).values() if MODEM + ".Modem" in i]
            if not policy.radio_busy(states, os.path.exists(RADIO)):
                self.radio_since = None
            else:
                self.radio_since = self.clock() if self.radio_since is None else self.radio_since
                if self.clock() - self.radio_since < policy.RADIO_STARTS:
                    found.append(("radio", "", "The mobile radio starts"))
            one()
        if life.front is not None and device.clock_unsure() and device.boot_clock() < policy.CLOCK_WAIT:
            # asleep it would not hear the right time, and an alarm would ring by the wrong one
            found.append(("clock", "", "The network has not told the time yet"))
        life.ask_streams(streams)
        self.inhibitors(inhibitors)
        self.modems(radio)
        self.call(life.system, NM[0], NM[1], NM[0], "GetDevices", None, "(ao)", devices)

    # -------------------------------------------------------- the rule --
    def set_screen(self, on):
        self.dark_checks = 0
        self.awake_since = self.clock()
        self.rule.set_screen(on, self.clock())
        self.found, self.sound = [], False
        if on:
            self.cancel()
            self.rule.going = False
            self.life.follow_sound()
            self.ride_timer = self.ride_timer or GLib.timeout_add(RIDE_MS, self.ride_now)
        else:
            self.ask_allowed()
        self.plan_checkin()
        self.look()

    def settings_changed(self):
        self.plan_checkin()
        self.look()

    def sound_changed(self):
        if self.sound:
            self.found, self.sound = [], False
            self.rule.not_before = max(self.rule.not_before, self.clock() + policy.SETTLE)
            self.look()

    def look(self):
        """Something changed: may the phone sleep, and when is the next moment to ask?"""
        if self.stopped:
            return False
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        now, daemon = self.clock(), self.life.daemon
        plugged = not daemon.machine.on_battery if daemon and daemon.machine else False
        if not plugged:
            self.refused_plugged = False
        self.rule.set_charging(plugged and (self.life.settings["charging"] or self.refused_plugged), now)
        self.rule.set_holders(self.holders(), now)
        self.rule.checking = bool(self.checking) or self.webs.busy
        self.rule.due = self.next_event()[0]
        wait = self.rule.wait(now, time.time())
        if wait is None:
            self.cancel()
            if self.found and not self.rule.screen:     # nobody tells us when it ends
                self.timer = GLib.timeout_add_seconds(RECHECK, self.forget_found)
        elif wait > 0:
            self.timer = GLib.timeout_add(int(wait * 1000) + 1, self.look_later)
        elif not self.trying:
            if self.undecided():        # it tells when it is decided; but not for ever
                self.timer = GLib.timeout_add_seconds(UNDECIDED // 4, self.look_later)
            else:
                self.attempt()
        self.told()
        return False

    def look_later(self):
        self.timer = 0
        return self.look()

    def forget_found(self):
        self.timer = 0
        self.found, self.sound = [], False
        self.look()
        return False

    def cancel(self):
        self.trying = 0

    def attempt(self):
        """Steps 1 to 5 of falling asleep (above). Each looks whether this
        attempt still counts."""
        self.unlock()                   # our own lock for an alarm that has rung: logind would refuse because of it
        self.attempts += 1
        self.trying = self.attempts
        if self.reading:                # still waiting for a driver: this attempt gets its answer
            return
        self.reading = True

        def counted(count):
            self.reading = False
            number = self.trying
            if number and not self.stopped:
                def current():          # an answer to an attempt that was given up says nothing to the next one
                    return self.trying == number
                self.gather(lambda: self.next_clock_alarm(lambda: GLib.idle_add(ready, number, count, priority=GLib.PRIORITY_LOW),
                                                          current), current)
            return False

        def ready(number, count):
            if self.trying != number or self.stopped:
                return False
            now = self.clock()
            self.rule.set_holders(self.holders(), now)
            self.rule.due = self.next_event()[0]
            if self.rule.wait(now, time.time()) != 0 or self.undecided():
                self.trying = 0
                self.look()
                return False
            self.going(count)
            return False

        threading.Thread(target=lambda: GLib.idle_add(counted, device.read_count()), daemon=True).start()

    def going(self, count):
        if not self.arm():
            self.trying = 0
            self.found = [("alarm", "", "The phone would not wake for an alarm")]       # tried again after RECHECK
            self.look()
            return
        if not device.write_count(count):
            log("something came while falling asleep: awake")
            self.trying = 0
            self.rule.not_before = self.clock() + policy.SLEEP_AFTER
            self.look()
            return
        self.rule.going = True
        self.guard()
        self.told()
        log("sleeps; %s" % ("awake for the next %s in %d s" % (self.alarm[1], self.alarm[0] - time.time()) if self.alarm[0]
                            else "nothing is due"))

        def ordered(answer):
            if answer is None:                          # refused at once: no sleep, no signal
                log("logind refuses to sleep: %s" % self.error)
                self.rule.allowed = None
                self.awake_again()
                self.ask_allowed()
        self.call(self.life.system, *LOGIND, "Suspend", GLib.Variant("(b)", (False,)), None, ordered, timeout=60000)

    def guard(self):
        """Time stands still for this timer while the phone sleeps."""
        if self.guard_timer:
            GLib.source_remove(self.guard_timer)

        def late():
            self.guard_timer = 0
            if self.rule.going:
                log("nothing came of the order to sleep: awake")
                self.awake_again()
                self.rule.going = False
            return False
        self.guard_timer = GLib.timeout_add_seconds(NO_SLEEP, late)

    def arm(self):
        """Remember how things stood, and set the clock chip. False: an alarm would be missed."""
        self.before = {"wall": time.time(), "slept": device.asleep_so_far(), "sources": device.sources()}
        events = self.events()
        self.alarm = policy.wake_at(events)
        if device.set_alarm(self.alarm[0]):
            return True
        log("the clock chip takes no alarm: nothing would wake the phone at %s" % self.alarm[0])
        return not any(kind == "alarm" for _when, kind in events)

    def prepare_sleep(self, going):
        """logind: the phone falls asleep, or is awake again. Also when somebody
        chose Sleep in the power menu."""
        if going:
            if self.before is None or not self.rule.going:      # somebody chose Sleep
                self.read_clock_alarm()
                self.arm()
                self.rule.going = True
                self.guard()
                threading.Thread(target=lambda: device.write_count(device.read_count()), daemon=True).start()
            self.asleep = True
            self.life.booked()
        elif self.before is not None:
            self.awake_again()

    def awake_again(self):
        before, self.before = self.before, None
        self.trying = 0
        if self.guard_timer:
            GLib.source_remove(self.guard_timer)
            self.guard_timer = 0
        self.awake_since = self.clock()
        if before is None:
            return
        now, wall = self.clock(), time.time()
        slept = device.asleep_so_far() - before["slept"]
        why, told = device.wake_reason(before["sources"], device.sources())
        when, kind = self.alarm
        if when is not None and (-2 <= wall - when <= 10 or wall > when and why in ("alarm clock", "unknown")):
            why = kind                          # on time: ours, whatever else counted up on the way
        device.set_alarm(None)
        self.lock_for_alarm(wall)
        self.asleep = False
        self.life.booked()
        if slept > 0.2:
            log("slept %.0f s, woken by %s (%s)" % (slept, why, told))
            self.life.ledger.slept(wall - slept, wall, why, told if why == "unknown" else "")
        else:
            log("did not sleep: %s" % (device.last_failure() or told or "no reason given"))
            if self.life.daemon and self.life.daemon.machine and not self.life.daemon.machine.on_battery:
                self.refused_plugged = True
        self.rule.woke(why, now, slept > 0.2)
        self.found = []
        self.fire_wakes()
        self.ride()
        self.plan_checkin()
        self.look()

    def lock_for_alarm(self, now):
        """We were woken for an alarm that rings in some seconds. With two people on the phone it may be the other's
        kite-powerd that decides about sleep, and it knows nothing of our alarms: logind's lock tells it (gather())."""
        if not self.clock_alarm or not 0 < self.clock_alarm - now < policy.ALARM_LEAD + 5 or self.life.system is None or self.lock_timer:
            return

        def taken(bus, result):
            try:
                _answer, fds = bus.call_with_unix_fd_list_finish(result)
                self.lock = fds.get(0)
            except GLib.Error as e:
                log("a lock for the alarm: %s" % e.message)
            if not self.lock_timer:             # over already
                self.unlock()

        def over():
            self.lock_timer = 0
            self.unlock()
            return False
        self.lock_timer = GLib.timeout_add_seconds(int(self.clock_alarm - now) + policy.RING_STARTS, over)
        self.life.system.call_with_unix_fd_list(*LOGIND, "Inhibit", GLib.Variant(
            "(ssss)", ("sleep", "KiteOS", "An alarm is about to ring", "block")), GLib.VariantType.new("(h)"),
            Gio.DBusCallFlags.NO_AUTO_START, 3000, None, None, taken)

    def unlock(self):
        if self.lock_timer:
            GLib.source_remove(self.lock_timer)
            self.lock_timer = 0
        if self.lock is not None:
            os.close(self.lock)
            self.lock = None

    # ------------------------------------------------------- what is due --
    def next_event(self):
        """(unix time, kind) of the first thing the phone must be awake for."""
        return min(self.events(), default=(None, ""))

    def events(self):
        now = time.time()
        due = [(when, "alarm") for _s, _a, when, _r in self.wakes.values()]
        checkin = self.next_checkin()
        if checkin:
            due.append((checkin, "check-in"))
        if self.clock_alarm and self.clock_alarm > now:
            due.append((self.clock_alarm, "alarm"))
        scheduler = getattr(self.life.daemon, "scheduler", None)
        if scheduler is not None and scheduler.timer_due:
            due.append((scheduler.timer_due, "check-in"))       # Power1.WakeAt and KiteOS's own jobs
        return due

    @staticmethod
    def clock_units(rows):
        """(the objects of Clock's timers that run, does one ring or start to, or are timers from before the restart
        still to be set) from systemd's list."""
        return ([row[6] for row in rows if row[0].endswith(".timer") and row[3] == "active"],
                any(row[0].endswith(".service") and (row[3] in ("active", "activating", "reloading") or row[7]) for row in rows))

    def clock_said(self, times, rings, whole=True):
        """TIMES: when Clock's timers are due next. What keeps the phone awake for them now is in .found:
        an alarm that rings, or starts to (that takes a small processor seconds, and only then it says so itself);
        one that has just come due; and an answer that never came (not WHOLE)."""
        now = time.time()
        self.clock_alarm = min((t for t in times if t > now), default=None)
        if rings or any(now - RINGS < t <= now for t in times):
            self.found = sorted(set(self.found) | {("alarm", "", "An alarm rings")})
        elif not whole:
            log("nobody says when the next alarm is: awake")
            self.found = sorted(set(self.found) | {("alarm", "", "The next alarm is not known")})

    def next_clock_alarm(self, done, current=lambda: True):
        """Clock's alarms and timers are timers of the user's systemd, which
        cannot wake a phone: ask it when the first is due. It rings by itself."""
        times = []

        def listed(answer):
            # no systemd at all has no timers either
            missing = answer is None and ("ServiceUnknown" in self.error or "NameHasNoOwner" in self.error)
            paths, rings = self.clock_units(answer[0] if answer else ())
            left, whole = [len(paths)], [answer is not None or missing]

            def one(value):
                if value is None:
                    whole[0] = whole[0] and "UnknownObject" in self.error       # it has gone meanwhile
                elif 0 < value[0] < 1 << 63:
                    times.append(value[0] / 1e6)
                left[0] -= 1
                if left[0] == 0:
                    end()

            def end():
                if current():
                    self.clock_said(times, rings, whole[0])
                    done()
            for path in paths:
                self.call(self.life.bus, SYSTEMD[0], path, PROPERTIES, "Get", GLib.Variant("(ss)", NEXT), "(v)", one)
            if not paths:
                end()
        self.call(self.life.bus, *SYSTEMD, "ListUnitsByPatterns", GLib.Variant("(asas)", ([],) + CLOCK_UNITS),
                  "(a(ssssssouso))", listed)

    def read_clock_alarm(self):
        """The same, waiting for the answer: the phone falls asleep because somebody said so, and logind waits for
        us half a second and more (kite-powerd's delay)."""
        times = []

        def ask(path, interface, method, args, kind):
            return self.life.bus.call_sync(SYSTEMD[0], path, interface, method, args, GLib.VariantType.new(kind),
                                           Gio.DBusCallFlags.NO_AUTO_START, 700, None).unpack()[0]
        try:
            paths, _rings = self.clock_units(ask(SYSTEMD[1], SYSTEMD[2], "ListUnitsByPatterns", GLib.Variant(
                "(asas)", ([],) + CLOCK_UNITS), "(a(ssssssouso))"))
            for path in paths:
                value = ask(path, PROPERTIES, "Get", GLib.Variant("(ss)", NEXT), "(v)")
                if time.time() * 1e6 < value < 1 << 63:
                    times.append(value / 1e6)
        except (GLib.Error, AttributeError, TypeError) as e:
            log("the next alarm: %s" % e)
            return                              # as it was known last
        self.clock_alarm = min(times, default=None)

    def wake_for(self, sender, app, when, reason):
        """An app wants the phone awake at WHEN: a reminder, not a check-in."""
        if not 0 < when < time.time() + 366 * 86400:
            raise ValueError("unix_time must be in seconds, at most a year ahead")
        if sum(1 for s, *_ in self.wakes.values() if s == sender) >= 32:
            raise ValueError("too many")
        self.cookie += 1
        self.wakes[self.cookie] = (sender, app, int(when), reason)
        self.life.follow_wakes(sender)
        self.arm_wakes()
        return self.cookie

    def release_wake(self, sender, cookie):
        if cookie in self.wakes and self.wakes[cookie][0] == sender:
            del self.wakes[cookie]
            self.arm_wakes()

    def drop_wakes(self, sender):
        self.wakes = {c: w for c, w in self.wakes.items() if w[0] != sender}
        self.arm_wakes()

    def arm_wakes(self):
        if self.wake_timer:
            GLib.source_remove(self.wake_timer)
            self.wake_timer = 0
        if self.wakes:
            left = min(w[2] for w in self.wakes.values()) - time.time()
            self.wake_timer = GLib.timeout_add(max(1, min(int(left * 1000), 86400000)), self.wakes_due)
        self.look()

    def wakes_due(self):
        self.wake_timer = 0
        self.fire_wakes()
        return False

    def fire_wakes(self):
        now = time.time()
        for cookie, (sender, app, when, _reason) in sorted(self.wakes.items(), key=lambda w: w[1][2]):
            if when <= now + 0.5:
                del self.wakes[cookie]
                self.life.thaw_pid(self.life.pids_on_bus.get(sender, 0))
                log("%s is due" % app)
                try:
                    self.life.bus.emit_signal(sender, "/org/kiteos/Life1", "org.kiteos.Life1", "WakeDue",
                                              GLib.Variant("(u)", (cookie,)))
                except GLib.Error as e:
                    log("%s: %s" % (app, e.message))
        self.arm_wakes()

    # -------------------------------------------------------- check-ins --
    def waiting_apps(self):
        return [a for a in self.life.apps.values() if a.paused and self.life.policy_of(a) == policy.CHECKIN]

    def clock_changed(self):
        self.fire_wakes()               # also those planned by the old one, a day ahead at most
        self.plan_checkin()
        self.look()

    def saver(self):
        return getattr(self.life.daemon, "power_state", "") == "saving"

    def next_checkin(self):
        if self.checking or self.webs.busy:
            return None
        self.last_checkin = min(self.last_checkin, time.time())     # the clock was set back: not for as long as that
        due = [self.webs.next(), policy.next_checkin(self.last_checkin, self.life.settings["checkins"], self.dark_checks, self.saver(),
                                                     time.time()) if self.waiting_apps() else None]
        return min((t for t in due if t is not None), default=None)

    def plan_checkin(self):
        """While the phone is awake a timer does what the clock chip does asleep."""
        if self.checkin_timer:
            GLib.source_remove(self.checkin_timer)
            self.checkin_timer = 0
        due = self.next_checkin()
        if due is not None and not self.stopped:
            self.checkin_timer = GLib.timeout_add_seconds(max(1, int(due - time.time()) + 1), self.checkin_due)

    def checkin_due(self):
        self.checkin_timer = 0
        due = self.next_checkin()
        if due is not None and time.time() >= due - 1:
            self.check_in()
        else:
            self.plan_checkin()
        return False

    def ride_now(self):
        self.ride_timer = 0
        if self.rule.screen:
            self.ride(person=True)
            self.life.air()
        return False

    def ride(self, person=False):
        due = self.next_checkin()
        if due is not None and (time.time() >= due - 1 or policy.rides_along(
                time.time(), self.last_checkin, due, self.life.settings["checkins"], self.saver(), person)):
            self.check_in()

    def check_in(self, now=False):
        """All apps that check for messages do it now, together; the web apps one after the other meanwhile."""
        apps, webs = self.waiting_apps(), self.webs.due(now)
        if self.checking or self.webs.busy or not (apps or webs):
            return self.plan_checkin() if not (self.checking or self.webs.busy) else None
        self.last_checkin = time.time()
        if not self.rule.screen:
            self.dark_checks += 1
        self.checking = apps
        self.webs.claim(webs)
        self.look()

        def online(there):
            if not there:
                log("check-in: no network, left out")
                self.webs.no_network(webs)
                self.checked()
                return
            log("check-in: %s" % ", ".join([a.lead for a in apps] + ["%d web app(s)" % len(webs)] * bool(webs)))
            if webs:
                self.webs.round(webs, self.web_checked)
            if not apps:
                return
            for app in apps:
                app.checking = True
                self.life.thaw(app, 0)
            GLib.timeout_add_seconds(CHECK_LEAST - CHECK_STEP, busy, self.clock(), None)

        def busy(began, before):
            """Until they have fallen quiet, or long enough."""
            if self.stopped:
                return False
            now = self.clock()
            pids = [p for a in apps if a.key in self.life.apps for p in a.cg.pids()]
            reading = activity.moved(pids)
            quiet = before is not None and all(b - a < QUIET * CHECK_STEP for a, b in zip(before, reading))
            if (quiet and now - began >= CHECK_LEAST - 1) or now - began >= CHECK_MOST:
                self.checked()
            else:
                GLib.timeout_add_seconds(CHECK_STEP, busy, began, reading)
            return False
        self.when_online(online)

    def checked(self):
        apps, self.checking = self.checking, []
        for app in apps:
            app.checking = False
            app.grace = 0.0
            app.sample = None
            if app.key in self.life.apps and not app.paused:
                self.life.set_reasons(app, {})
                self.life.review(app)
        self.life.booked()
        self.plan_checkin()
        self.look()

    def web_checked(self):
        self.life.booked()
        self.plan_checkin()
        self.look()

    def when_online(self, done):
        """done(True) once there is a network, done(False) when none came."""
        system, waiting = self.life.system, {}

        def end(there):
            if waiting:
                GLib.source_remove(waiting["timer"]) if there else None
                system.signal_unsubscribe(waiting["signal"])
                waiting.clear()
                done(there)
            return False

        def changed(*args):
            if args[5].unpack()[0] >= 60:
                end(True)

        def answered(answer):
            if answer is None or answer[0] >= 60:       # no NetworkManager: nobody to ask
                done(True)
                return
            waiting["signal"] = system.signal_subscribe(NM[0], NM[0], "StateChanged", NM[1], None,
                                                        Gio.DBusSignalFlags.NONE, changed)
            waiting["timer"] = GLib.timeout_add_seconds(ONLINE_WAIT, end, False)
        self.call(system, NM[0], NM[1], PROPERTIES, "Get", GLib.Variant("(ss)", (NM[0], "State")), "(v)", answered)
