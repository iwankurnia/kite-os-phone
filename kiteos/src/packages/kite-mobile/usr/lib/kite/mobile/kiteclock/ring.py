"""An alarm or a timer rings on a phone: kite-clock --ring alarm|timer ID [--due S],
started by systemd at its time, which has also woken the phone (WakeSystem, and
kite-powerd, which reads the same timers).

This process makes the sound and does what is answered; the screen over the lock is
whoever shows calls (org.kiteos.Calls1.AlarmBegin). It rings whatever else is
broken: without the phone's service it says so with a notification, without the sound
server through ALSA, and it always vibrates. Before the first sign-in the sign-in
screen stops it through a small door (kiteclock/door.py).

    a call goes on or comes      no sound, only vibration, until the call is over
    nobody answers for 5 min     snoozed by itself, three times; then "Missed alarm"
    silent mode                  it rings all the same, unless the alarm is told not to
"""
import datetime
import os
import sys
import time

from gi.repository import Gio, GLib

from kitecalls import conf, sound, texts

from . import door

NAME, PATH = "org.kiteos.Calls1", "/org/kiteos/Calls1"
AGAIN = 3                       # times it snoozes by itself
SCREEN_FIRST = 250              # ms
SERVICE_WAIT = 2500             # ms for the phone's service, then a notification
EVENTS = {"alarm": "alarm-clock-elapsed", "timer": "timeout-completed"}


def log(text):
    print("kite-clock: %s" % text, file=sys.stderr, flush=True)


class Ring:
    def __init__(self, bus, system, kind, plan, alarm, answered, seconds):
        self.bus, self.kind, self.plan, self.alarm, self.answered, self.seconds = bus, kind, plan, alarm, answered, seconds
        self.loop = GLib.MainLoop()
        self.number = self.note = 0
        self.over = False
        self.inhibitor = None
        self.player = self.buzz = self.beside = None
        self.busy = False                       # a call
        self.worker = sound.Worker()
        self.loud = sound.Loud(self.worker)
        self.levels = conf.levels()
        self.hold_awake(system)
        self.door = door.Door(kind, bool(plan["snooze"]), lambda word: self.finish("dismiss" if word == "stop" else word))
        bus.signal_subscribe(NAME, NAME, "AlarmAnswered", PATH, None, Gio.DBusSignalFlags.NONE, self.heard)
        bus.signal_subscribe(NAME, "org.freedesktop.DBus.Properties", "PropertiesChanged", PATH, None, Gio.DBusSignalFlags.NONE,
                             lambda *a: self.calls(a[5].unpack()[1].get("Calls")))
        bus.signal_subscribe("org.freedesktop.Notifications", "org.freedesktop.Notifications", None, "/org/freedesktop/Notifications", None,
                             Gio.DBusSignalFlags.NONE, self.pressed)
        self.vibrate()
        # The first sound after a start of the phone takes seconds until GStreamer knows its parts, and nothing else
        # happens meanwhile: first the screen (and the sign-in screen, through the door) hears that it rings.
        GLib.timeout_add(SCREEN_FIRST, lambda: self.start_sound() and False)
        # each time it is there: it may start anew while this rings
        Gio.bus_watch_name_on_connection(bus, NAME, Gio.BusNameWatcherFlags.AUTO_START, self.show, self.lost)
        GLib.timeout_add(SERVICE_WAIT, self.no_service)
        GLib.timeout_add(int(seconds * 1000), lambda: self.finish("unanswered") and False)
        for number in (15, 2):
            GLib.unix_signal_add(GLib.PRIORITY_HIGH, number, lambda: self.finish("closed") and False)

    def run(self):
        self.loop.run()

    def hold_awake(self, system):
        """KiteOS's own way and logind's: either may be missing."""
        self.bus.call("org.kiteos.Power1", "/org/kiteos/Power1", "org.kiteos.Power1", "StayAwake", GLib.Variant(
            "(ss)", ("kite-clock", "An alarm rings")), None, Gio.DBusCallFlags.NO_AUTO_START, 3000, None, None)     # ends with us
        if system is None:
            return
        try:
            _a, fds = system.call_with_unix_fd_list_sync(
                "org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager", "Inhibit",
                GLib.Variant("(ssss)", ("sleep", "Clock", "An alarm rings", "block")), GLib.VariantType.new("(h)"),
                Gio.DBusCallFlags.NONE, 1000, None, None)
            self.inhibitor = fds.get(0)
        except GLib.Error as e:
            log("sleep: %s" % e.message)

    # -- sound
    def vibrate(self):
        """-> whether there is to be a sound as well."""
        wanted = self.alarm.get("silent", True) or conf.ring_mode() != "silent"
        if self.buzz is None and (self.alarm.get("vibrate", True) or not wanted):
            self.buzz = sound.Buzz(self.bus, EVENTS[self.kind], "org.kiteos.Clock")
        return wanted

    def start_sound(self):
        if self.over:
            return
        wanted = self.vibrate()
        if self.player is None and wanted and not self.busy:
            rise, spare = self.kind == "alarm", sound.tone("classic")
            mine = self.player = sound.Player(self.plan["sound"], "alarm", rise=rise, spare=spare)

            def beside(sink):
                if self.player is mine:
                    self.beside = sound.Player(mine.path, "alarm", rise=rise, spare=spare, sink=sink)
            self.loud.hold(max(20, self.levels["alarm"]), beside)       # never so low that nobody could hear it

    def stop_sound(self):
        if self.player is not None:
            self.player.stop()
            if self.beside is not None:
                self.beside.stop()
            self.loud.release()
            self.player = self.beside = None

    def calls(self, calls):
        if calls is None:
            return
        busy = any(c.get("state") != "ended" for c in calls)
        if busy != self.busy:
            self.busy = busy
            self.stop_sound() if busy else self.start_sound()

    # -- the screen
    def show(self, *_):
        about = {"kind": self.kind, "title": self.plan["title"], "time": self.plan["time"], "text": self.plan["text"],
                 "snooze": self.plan["snooze"], "sounding": True}
        self.bus.call(NAME, PATH, NAME, "AlarmBegin", GLib.Variant("(a{sv})", ({k: GLib.Variant(
            "b" if isinstance(v, bool) else "i" if isinstance(v, int) else "s", v) for k, v in about.items()},)),
            GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE, 5000, None, self.shown)
        self.bus.call(NAME, PATH, "org.freedesktop.DBus.Properties", "Get", GLib.Variant("(ss)", (NAME, "Calls")),
                      GLib.VariantType.new("(v)"), Gio.DBusCallFlags.NONE, 5000, None, self.told)

    def told(self, bus, result):
        try:
            self.calls(bus.call_finish(result).unpack()[0])
        except GLib.Error:
            pass

    def shown(self, bus, result):
        try:
            self.number = bus.call_finish(result).unpack()[0]
        except GLib.Error as e:
            log("the screen: %s" % e.message)
            self.notify()
            return
        if self.over:
            self.end_screen()
        self.drop_note()

    def lost(self, *_):
        """The phone's service is gone, perhaps in the middle of a call that kept us quiet.
        If it does not come back, nobody tells us that the call is over."""
        self.number = 0
        if self.busy:
            GLib.timeout_add(SERVICE_WAIT, lambda: (self.number or self.calls([])) and False)

    def end_screen(self):
        if self.number:
            self.bus.call(NAME, PATH, NAME, "AlarmEnd", GLib.Variant("(u)", (self.number,)), None, Gio.DBusCallFlags.NONE, 2000, None, None)

    def no_service(self):
        if not self.number and not self.over:
            self.notify()
        return False

    def notify(self, title=None, text=None, actions=None, urgency=2):
        """The way to answer without the phone's service; and what is left to say afterwards."""
        actions = self.plan["actions"] if actions is None else actions

        def sent(bus, result):
            try:
                self.note = bus.call_finish(result).unpack()[0]
            except GLib.Error:
                pass
            if self.over:
                self.loop.quit()
        self.bus.call("org.freedesktop.Notifications", "/org/freedesktop/Notifications", "org.freedesktop.Notifications", "Notify",
                      GLib.Variant("(susssasa{sv}i)", ("Clock", self.note, "kite-clock", title or self.plan["title"],
                                                      GLib.markup_escape_text(text or self.plan["time"]), actions, {
                                                          "urgency": GLib.Variant("y", urgency), "desktop-entry": GLib.Variant("s", "kite-clock"),
                                                          "category": GLib.Variant("s", "x-kite.clock")}, 0 if actions else -1)),
                      GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE, 5000, None, sent)

    def drop_note(self):
        if self.note:
            self.bus.call("org.freedesktop.Notifications", "/org/freedesktop/Notifications", "org.freedesktop.Notifications",
                          "CloseNotification", GLib.Variant("(u)", (self.note,)), None, Gio.DBusCallFlags.NONE, 2000, None, None)
            self.note = 0

    def pressed(self, _bus, _sender, _path, _interface, signal, parameters):
        values = parameters.unpack()
        if self.note and values and values[0] == self.note:
            if signal == "ActionInvoked":
                self.finish(values[1] if values[1] in ("snooze", "restart") else "dismiss")

    def heard(self, _bus, _sender, _path, _interface, _signal, parameters):
        number, answer = parameters.unpack()
        if number == self.number and answer in ("snooze", "dismiss", "restart"):
            self.finish(answer)

    # -- the end
    def finish(self, answer):
        if self.over:
            if answer == "closed":
                self.loop.quit()
            return
        self.over = True
        self.door.close()
        self.stop_sound()
        if self.buzz is not None:
            self.buzz.stop()
        said = None
        try:
            said = self.answered(answer)            # words that are left to say: (title, text)
        except Exception as e:                      # noqa: BLE001 - the ring still ends
            log("%s" % type(e).__name__)
        if isinstance(said, float):                 # nobody else wakes us again: we wait ourselves, and stay awake
            self.end_screen()
            self.drop_note()
            self.worker.wait()
            GLib.timeout_add(int(said * 1000), lambda: self.loop.quit() and False)
            return
        self.end_screen()
        if said:
            self.notify(*said, actions=[], urgency=1)
            GLib.timeout_add(3000, lambda: self.loop.quit() and False)
        else:
            self.drop_note()
            GLib.timeout_add(150, lambda: self.loop.quit() and False)
        self.worker.wait()                          # the volume is as it was before


def rings(kind, item, plan, alarm, answered, seconds):
    """Ring, once for each alarm: a second process for the same one goes at once."""
    session = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    try:
        system = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
    except GLib.Error:
        system = None
    name = "org.kiteos.Clock.Ring.%s_%s" % (kind, "".join(c for c in item if c.isalnum()))
    got = session.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName",
                            GLib.Variant("(su)", (name, 4)), None, Gio.DBusCallFlags.NONE, 5000, None).unpack()[0]
    if got != 1:
        return
    Ring(session, system, kind, plan, alarm, answered, seconds).run()


def main(args):
    from kiteapps import clockdata as cd, clockring
    try:
        kind, item, due = clockring.parse_args(args)
    except ValueError as e:
        log(str(e))
        return 2
    if item == "morning":
        quiet_until_now(None)
        return 0
    tz, twelve, now = cd.local_zone(), clockring.twelve_hours(), time.time()
    data, whole = cd.load(), cd.readable()
    counting = cd.find(data["timers"], item) if kind == "timer" else data["snoozed"].get(item) if due is not None else None
    key = "deadline" if kind == "timer" else "until"
    if counting and (counting.get(key) or 0) - now > cd.EARLY_S and (due is None or abs(cd.told(counting, key) - due) <= 1):
        return clock_set()                      # the clock was put forward, and systemd took it for time that has passed
    alarm = dict(cd.find(data["alarms"], item) or {}) if kind == "alarm" else {}
    round_ = (data["snoozed"].get(item) or {}).get("round", 0) if kind == "alarm" else 0
    timer = dict(cd.find(data["timers"], item) or {}) if kind == "timer" else {}
    plan = clockring.prepare(kind, item, due, now, tz, data, twelve)
    if whole:                                   # else the alarms that cannot be read would be written over
        keep(data)
    if plan is None and kind == "alarm" and not whole:
        # systemd knows of an alarm and its file cannot be read: better one ring too many
        alarm = cd.new_alarm(name="Alarm")
        clock = datetime.datetime.fromtimestamp(now, tz)
        alarm.update(id=item, hour=clock.hour, minute=clock.minute)
        plan = clockring.prepare(kind, item, None, now, tz, {"alarms": [alarm], "timers": [], "snoozed": {}}, twelve)
        plan.update(sync=False, snooze=0, actions=["dismiss", "Dismiss"])
    if plan is None:
        return 0
    if plan["sync"]:
        tidy(lambda: cd.sync_units(data["alarms"]))
    if alarm.get("kind") == "bedtime":
        if plan["verdict"] == "ring":
            bedtime(alarm, data, now, tz)
        return 0
    if plan["verdict"] == "missed":
        return clockring.notify_once(plan["summary"], plan["body"])
    if kind == "alarm":
        clock = cd.clock_text(alarm["hour"], alarm["minute"], twelve)
        plan.update(title=alarm["name"], time=datetime.datetime.fromtimestamp(now, tz).strftime("%H:%M") if not twelve else
                    cd.clock_text(datetime.datetime.fromtimestamp(now, tz).hour, datetime.datetime.fromtimestamp(now, tz).minute, True),
                    text="Snoozed from %s" % clock if round_ or due is not None else "")
        tidy(lambda: quiet_until_now(data))
    else:
        plan.update(title=timer.get("name") or "Timer", time=cd.hms(timer.get("total", 0), always_hours=False), text="Time is up", snooze=0)

    again = []                      # when to ring once more, if systemd does not take a snooze

    def answered(key):
        fresh = cd.load()
        if key == "snooze" and plan["snooze"] or key == "unanswered" and plan["snooze"] and round_ < AGAIN:
            alone = not clockring.snooze(fresh, item, plan["snooze"], time.time())
            wait = plan["snooze"] * 60.0 * float(os.environ.get("KITE_TEST_SPEED", "1"))
            if alone:
                entry = fresh["snoozed"][item] = {"until": time.time() + wait, "unit": ""}
                cd.hold(entry, entry["until"], wait)
                again.extend((int(entry["until"]), time.monotonic() + wait))
            fresh["snoozed"][item]["round"] = round_ + 1 if key == "unanswered" else 0
            keep(fresh)
            return wait if alone else None
        if key == "restart":
            started = clockring.restart_timer(fresh, item, time.time())
            if not started:                     # paused, not "running" with nothing to ring it
                timer = cd.find(fresh["timers"], item)
                if timer is not None:
                    cd.timer_reset(timer)
            keep(fresh)
            if not started:
                return "The timer did not start", "Start it in Clock."
        elif key == "unanswered":
            missed = plan["missed"]
            return missed["summary"], texts.one_line(missed["body"])
        return None
    rings(kind, item, plan, alarm, answered, float(os.environ.get("KITE_CLOCK_RING_S", cd.RING_S)))
    if again and time.monotonic() >= again[1] - 1:  # else we were told to go: the snooze stays written down for restore()
        os.execv(sys.executable, [sys.executable, cd.PROGRAM, "--ring", kind, item, "--due", str(again[0])])
    return 0


def clock_set():
    """Somebody has set the clock: what counts down goes on for as long as it would have. Its units,
    which systemd starts by the clock, are made anew."""
    from kiteapps import clockdata as cd, clockring
    data, now, old, new = cd.load(), time.time(), [], []
    for kind, item, entry, key in [("timer", t["id"], t, "deadline") for t in data["timers"] if t.get("deadline")] + \
            [("alarm", i, s, "until") for i, s in data["snoozed"].items() if s.get("unit")]:
        if abs(cd.told(entry, key) - entry[key]) <= cd.SET_S:
            continue
        old.append(entry.get("unit"))
        entry[key] = max(entry[key], now + 1)
        entry["held"]["told"] = entry[key]
        entry["unit"] = "%s%s-%s" % (cd.TIMER_PREFIX if kind == "timer" else cd.SNOOZE_PREFIX, item, cd.new_id())
        new.append((entry["unit"], entry[key], kind, item, "KiteOS Clock: %s" % ("timer" if kind == "timer" else "snoozed alarm")))
    if not new:
        return 0
    keep(data)                                  # before one of them can ring: it reads this file
    for unit in old:
        cd.cancel(unit)
    for start in new:
        if not cd.schedule(*start):
            clockring.notify_once("A timer or a snoozed alarm was stopped", "The clock was set, and it could not be started again. Look into Clock.",
                                  quiet=False)
    return 0


def keep(data):
    """Write it down. It rings whether there is room for that or not."""
    from kiteapps import clockdata as cd
    tidy(lambda: cd.save(data))


def tidy(work):
    try:
        work()
    except OSError as e:
        log("%s" % type(e).__name__)


# ---------------------------------------------------------------- bedtime --
def set_quiet(on):
    """Do not disturb, through the shell; without it in its file, for its next start."""
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        bus.call_sync("org.kiteos.Shell", "/org/kiteos/Shell", "org.gtk.Actions", "SetState",
                      GLib.Variant("(sva{sv})", ("do-not-disturb", GLib.Variant("b", on), {})), None,
                      Gio.DBusCallFlags.NO_AUTO_START, 2000, None)
    except GLib.Error:
        conf.write_json(os.path.join(conf.folder(), "notifications.json"), {"do-not-disturb": on})


def _flag():
    """Until when bedtime keeps it quiet. On the disk, as the switch itself: the phone may restart at night."""
    return os.path.join(conf.folder(), "bedtime-quiet")


def _quiet_already():
    """Somebody has switched Do not disturb on: that stays, in the morning, too."""
    return bool(conf._read(os.path.join(conf.folder(), "notifications.json")).get("do-not-disturb")) and not os.path.exists(_flag())


def bedtime(alarm, data, now, tz):
    """Time to sleep: a quiet word with how long the night is, and, if wanted, nothing
    disturbs until the next alarm."""
    from kiteapps import clockdata as cd, clockring
    moment = datetime.datetime.fromtimestamp(now, tz)
    nexts = [cd.next_ring(a, moment, tz) for a in data["alarms"] if a["on"] and a.get("kind") != "bedtime"]
    nexts = [n for n in nexts if n is not None and (n - moment).total_seconds() < 16 * 3600]
    text = "Nothing wakes you tomorrow."
    if nexts:
        first = min(nexts)
        text = "The alarm rings at %s, %s." % (cd.clock_text(first.hour, first.minute, clockring.twelve_hours()),
                                               cd.until_text((first - moment).total_seconds()))
    if alarm.get("quiet") and nexts and not _quiet_already():
        until = first.timestamp() + 60
        try:
            conf.write_json(_flag(), {"until": int(until)})
        except OSError as e:                    # no room: nobody would remember to end it
            log("bedtime: %s" % type(e).__name__)
        else:
            set_quiet(True)
            text += " Nothing disturbs until then."
            # also when that alarm is taken away meanwhile
            cd.schedule("kite-clock-morning", until, "alarm", "morning", "KiteOS Clock: the night is over")
    clockring.notify_once("Time to sleep", text, quiet=False)


def quiet_until_now(_data):
    """The night is over: what bedtime switched on goes off."""
    if os.path.exists(_flag()):
        os.unlink(_flag())
        set_quiet(False)


# --------------------------------------------------- after a start of the phone --
def restore():
    """Snoozes and running timers are not kept by systemd over a restart: they are set
    again, or ring now when they came due meanwhile. Alarms are looked at as well."""
    from kiteapps import clockdata as cd, clockring
    data, now = cd.load(), time.time()
    if cd.readable():
        tidy(lambda: cd.sync_units(data["alarms"]))
    changed, starts, missed = False, [], []
    for item, snoozed in list(data["snoozed"].items()):
        alarm = cd.find(data["alarms"], item)
        if alarm is None:
            del data["snoozed"][item]
            changed = True
            continue
        if cd.systemctl(["is-active", "--quiet", str(snoozed.get("unit")) + ".timer"]):
            continue
        changed = True
        if now - snoozed["until"] >= cd.PHONE_LATE_S:
            del data["snoozed"][item]
            missed.append(alarm["name"])
            continue
        when = max(snoozed["until"], now + 2)
        unit = "%s%s-%d" % (cd.SNOOZE_PREFIX, item, int(when))
        snoozed.update(until=when, unit=unit)
        if "held" in snoozed:
            snoozed["held"]["told"] = when
        starts.append((unit, when, "alarm", item, "KiteOS Clock: snoozed alarm"))
    for timer in data["timers"]:
        if timer.get("deadline") and not cd.systemctl(["is-active", "--quiet", str(timer.get("unit")) + ".timer"]):
            when = max(timer["deadline"], now + 2)
            timer["unit"] = "%s%s-%s" % (cd.TIMER_PREFIX, timer["id"], cd.new_id())
            if now - timer["deadline"] < cd.PHONE_LATE_S:
                timer["deadline"] = when
            if "held" in timer:
                timer["held"]["told"] = timer["deadline"]
            starts.append((timer["unit"], timer["deadline"], "timer", timer["id"], "KiteOS Clock: timer"))
            changed = True
    if changed:
        keep(data)                              # before the first can ring: it reads this file
    for start in starts:
        cd.schedule(*start)
    if os.path.exists(_flag()) and not cd.systemctl(["is-active", "--quiet", "kite-clock-morning.timer"]):
        until = conf._read(_flag()).get("until", 0)
        if until > now:
            cd.schedule("kite-clock-morning", until, "alarm", "morning", "KiteOS Clock: the night is over")
        else:
            quiet_until_now(None)
    for name in missed:
        clockring.notify_once("Missed alarm", name)
    return 0
