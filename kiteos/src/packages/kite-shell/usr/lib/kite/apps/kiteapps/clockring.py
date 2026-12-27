"""A ring of Clock: `kite-clock --ring alarm|timer ID [--due SECONDS]`, run
by an alarm's systemd user timer (or a timer's or snooze's transient one).
No GTK: GLib, Gio (D-Bus) and GStreamer.

What it does (prepare(), no D-Bus, tested): it reads the settings, decides
whether this ring is on time (clockdata.ring_or_missed: up to LATE_S late),
moves the settings on (a once-alarm goes off, a snooze that came is
forgotten, a timer is back to its start) and says what to show.

On time: a critical notification (the shell's Do not disturb lets critical
ones through, and their card stays until it is answered) with Snooze and
Dismiss (a timer: Restart and Dismiss), and the alarm's sound over and over
until one is chosen, the card is closed, or RING_S passes; then the card
becomes "Missed alarm", which stays in the notification list. Late (the
laptop slept or was off through it): only a quiet "Missed alarm" in the
list (hint x-kite-quiet: no card, no sound). Snooze starts a transient timer
for the ring again (clockdata.schedule).

Where feedbackd runs (phones; kiteshell/feedback.py), the ring also buzzes
for as long as it rings, at feedbackd's quiet level (no second sound).

One ring of one alarm at a time (a D-Bus name per alarm). The process lives
only while it rings: at most RING_S, waiting on D-Bus signals and the sound.
"""
import datetime
import os
import subprocess
import sys
import time

from . import clockdata as cd

NOTIFY = "org.freedesktop.Notifications"
NOTIFY_PATH = "/org/freedesktop/Notifications"
APP_NAME = "Clock"
ICON = "kite-clock"
DESKTOP = "kite-clock"
QUIET_HINT = "x-kite-quiet"
WAIT_FOR_SERVER = 120      # s: a missed alarm at sign-in waits for the shell this long
VOLUME = float(os.environ.get("KITE_CLOCK_VOLUME", "1.0"))
SOUND_AFTER_MS = 250       # the card is asked for first: GStreamer's first start looks at all its parts (10 s, seen once)
SHELL_DIR = os.environ.get("KITE_SHELL_DIR", "/usr/lib/kite/shell")
# feedbackd's events (kiteshell/feedback.py), where a computer has it
EVENTS = {"alarm": "alarm-clock-elapsed", "timer": "timeout-completed"}


def parse_args(args):
    """(kind, id, due or None) from ['alarm', ID, '--due', '123']."""
    kind = args[0] if args else ""
    item_id = args[1] if len(args) > 1 else ""
    due = None
    if "--due" in args:
        i = args.index("--due")
        try:
            due = float(args[i + 1])
        except (IndexError, ValueError):
            due = None
    if kind not in ("alarm", "timer") or not item_id:
        raise ValueError("usage: kite-clock --ring alarm|timer ID [--due SECONDS]")
    return kind, item_id, due


def prepare(kind, item_id, due, now, tz, data, twelve=False):
    """What this ring is: None when nothing is to happen, else a dict with
    verdict ('ring' or 'missed'), summary, body, actions [key, label, ...],
    sound (a file), snooze (minutes), and sync (True when the alarms' units
    must be brought up to date). DATA is changed in place (save it)."""
    if kind == "alarm":
        alarm = cd.find(data["alarms"], item_id)
        if alarm is None:
            data["snoozed"].pop(item_id, None)
            return None
        snoozed = data["snoozed"].get(item_id)
        is_snooze = bool(due is not None and snoozed and abs(cd.told(snoozed, "until") - due) <= 1)
        if is_snooze:
            due = snoozed["until"]                  # another time by now, if the clock was set
            data["snoozed"].pop(item_id, None)
        elif not alarm["on"]:
            return None
        else:
            due = cd.alarm_due(alarm, now, tz)
            if snoozed and snoozed.get("until", 0) <= now:
                data["snoozed"].pop(item_id, None)
        verdict = cd.ring_or_missed(due, now)
        if verdict == "early":
            return None
        sync = False
        if not alarm["days"] and alarm["on"] and not is_snooze:
            alarm["on"] = False                     # "only once": it has had its turn
            sync = True
        when = cd.clock_text(alarm["hour"], alarm["minute"], twelve)
        if verdict == "missed":
            return {"verdict": "missed", "summary": "Missed alarm", "body": "%s · %s" % (when, alarm["name"]),
                    "actions": [], "sound": None, "snooze": 0, "sync": sync}
        actions = (["snooze", "Snooze"] if alarm["snooze"] else []) + ["dismiss", "Dismiss"]
        return {"verdict": "ring", "summary": alarm["name"], "body": "Alarm · %s" % when, "actions": actions,
                "sound": cd.sound_file(alarm["sound"]), "snooze": alarm["snooze"], "sync": sync,
                "missed": {"summary": "Missed alarm", "body": "%s · %s" % (when, alarm["name"])}}
    timer = cd.find(data["timers"], item_id)
    if timer is None or not timer.get("deadline"):
        return None
    if due is not None and abs(due - cd.told(timer, "deadline")) > 1:
        return None                                 # a unit of an earlier start
    verdict = cd.ring_or_missed(timer["deadline"], now)
    if verdict == "early":
        return None
    cd.timer_reset(timer)
    if verdict == "missed":
        ended = datetime.datetime.fromtimestamp(due or now, tz)
        return {"verdict": "missed", "summary": "Timer done",
                "body": "%s ended at %s" % (timer["name"], cd.clock_text(ended.hour, ended.minute, twelve)),
                "actions": [], "sound": None, "snooze": 0, "sync": False}
    return {"verdict": "ring", "summary": "Timer done", "body": "%s · %s" % (timer["name"], cd.hms(timer["total"])),
            "actions": ["restart", "Restart", "dismiss", "Dismiss"], "sound": cd.sound_file(cd.DEFAULT_SOUND),
            "snooze": 0, "sync": False, "missed": {"summary": "Timer done", "body": timer["name"]}}


def snooze(data, item_id, minutes, now, run=subprocess.run):
    """Ring ITEM_ID again in MINUTES: a transient timer, remembered in DATA."""
    until = now + minutes * 60
    unit = "%s%s-%d" % (cd.SNOOZE_PREFIX, item_id, int(until))
    alarm = cd.find(data["alarms"], item_id)
    name = alarm["name"] if alarm else "Alarm"
    ok = cd.schedule(unit, until, "alarm", item_id, "KiteOS Clock: snoozed alarm %s" % name, run=run)
    if ok:
        data["snoozed"][item_id] = {"until": until, "unit": unit}
        cd.hold(data["snoozed"][item_id], until, minutes * 60)
    return ok


def restart_timer(data, item_id, now, run=subprocess.run):
    timer = cd.find(data["timers"], item_id)
    if timer is None:
        return False
    deadline = cd.timer_start(timer, now)
    return cd.schedule(timer["unit"], deadline, "timer", item_id, "KiteOS Clock: timer %s" % timer["name"], run=run)


def twelve_hours():
    """GSettings clock-format, as the taskbar's clock (12 or 24 hours)."""
    try:
        from gi.repository import Gio
        source = Gio.SettingsSchemaSource.get_default()
        if source is not None and source.lookup("org.gnome.desktop.interface", True) is not None:
            return Gio.Settings.new("org.gnome.desktop.interface").get_string("clock-format") == "12h"
    except Exception:                       # noqa: BLE001 - 24 hours, then
        pass
    return False


# ------------------------------------------------------------ the ring --
class Sound:
    """FILE again and again, until stop(). GStreamer, to the default output
    with the role "alarm"."""

    def __init__(self, path):
        self.pipeline = None
        if not path or not os.path.isfile(path):
            return
        try:
            import gi
            gi.require_version("Gst", "1.0")
            from gi.repository import Gst
            Gst.init(None)
            self.Gst = Gst
            desc = ("filesrc location=%s ! wavparse ! audioconvert ! audioresample ! volume volume=%.3f ! "
                    "pulsesink stream-properties=\"props,media.role=(string)alarm,"
                    "application.name=(string)Clock,application.icon_name=(string)kite-clock\""
                    % (_gst_quote(path), max(0.0, min(1.5, VOLUME))))
            self.pipeline = Gst.parse_launch(desc)
            bus = self.pipeline.get_bus()
            bus.add_signal_watch()
            bus.connect("message::eos", self._again)
            bus.connect("message::error", self._error)
            self.pipeline.set_state(Gst.State.PLAYING)
        except Exception as e:              # noqa: BLE001 - the card still comes
            print("kite-clock: no sound: %s" % e, file=sys.stderr)
            self.pipeline = None

    def _again(self, *_):
        if self.pipeline is not None:
            self.pipeline.seek_simple(self.Gst.Format.TIME, self.Gst.SeekFlags.FLUSH, 0)

    def _error(self, _bus, message):
        err, _dbg = message.parse_error()
        print("kite-clock: sound: %s" % err.message, file=sys.stderr)
        self.stop()

    def stop(self):
        if self.pipeline is not None:
            self.pipeline.set_state(self.Gst.State.NULL)
            self.pipeline.get_bus().remove_signal_watch()
            self.pipeline = None


def _gst_quote(text):
    return '"%s"' % text.replace("\\", "\\\\").replace('"', '\\"')


def notify_once(summary, body, quiet=True, wait=WAIT_FOR_SERVER):
    """One notification and done (a missed alarm): waits for the shell's
    notification server at sign-in."""
    from gi.repository import Gio, GLib
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    except GLib.Error:
        print("%s: %s" % (summary, body))
        return 1
    loop = GLib.MainLoop()
    state = {"sent": False, "status": 1}

    def done(_bus, result):
        try:
            bus.call_finish(result)
            state["status"] = 0
        except GLib.Error as e:
            print("kite-clock: %s" % e.message, file=sys.stderr)
        loop.quit()

    def appeared(*_):
        if state["sent"]:
            return
        state["sent"] = True
        hints = {"urgency": GLib.Variant("y", 1), "desktop-entry": GLib.Variant("s", DESKTOP),
                 "category": GLib.Variant("s", "x-kite.clock")}
        if quiet:
            hints[QUIET_HINT] = GLib.Variant("b", True)
            hints["x-kite-time"] = GLib.Variant("x", int(time.time()))
        bus.call(NOTIFY, NOTIFY_PATH, NOTIFY, "Notify",
                 GLib.Variant("(susssasa{sv}i)", (APP_NAME, 0, ICON, summary, GLib.markup_escape_text(body or ""), [], hints, -1)),
                 GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE, -1, None, done)

    GLib.timeout_add_seconds(wait, lambda: (loop.quit(), False)[1])
    watch = Gio.bus_watch_name_on_connection(bus, NOTIFY, Gio.BusNameWatcherFlags.NONE, appeared, None)
    loop.run()
    Gio.bus_unwatch_name(watch)
    return state["status"]


def feedback_for(bus):
    """kiteshell.feedback for the Clock on BUS, or None (not installed)."""
    try:
        if SHELL_DIR not in sys.path:
            sys.path.append(SHELL_DIR)
        from kiteshell import feedback
    except ImportError:
        return None
    return feedback.Feedback(bus, "org.kiteos.Clock")


def buzz(fb, kind, seconds, state):
    """Where feedbackd runs, the ring also buzzes (and blinks) for as long as
    it rings: its event at the "quiet" level, so the alarm's own sound is
    the only sound; important, as the card is critical, so feedbackd's own
    quiet or silent profile lets it through. Ended with the ring. Without
    feedbackd: nothing (False)."""
    if fb is None:
        return False
    return fb.trigger(EVENTS.get(kind, "alarm-clock-elapsed"), profile="quiet", important=True,
                      timeout=max(1, int(seconds)), done=lambda event_id: state.__setitem__("buzz", event_id))


def ring(kind, item_id, plan, on_answer, seconds=None):
    """Show PLAN's card and play its sound until it is answered or SECONDS
    (RING_S) pass. ON_ANSWER(key) is called with the action ('snooze',
    'dismiss', 'restart'; 'closed' for the card's x, 'missed' when time ran
    out). Returns the exit status."""
    from gi.repository import Gio, GLib
    seconds = cd.RING_S if seconds is None else seconds
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    except GLib.Error as e:
        print("kite-clock: no session bus: %s" % e.message, file=sys.stderr)
        return 1
    loop = GLib.MainLoop()
    state = {"id": 0, "sound": None, "answered": False, "sent": False, "buzz": 0}
    same = GLib.Variant("s", "kite-clock-%s-%s" % (kind, item_id))      # one card a ring, whoever shows it
    fb = feedback_for(bus)

    def finish(key):
        if state["answered"]:
            return
        state["answered"] = True
        if state["sound"] is not None:
            state["sound"].stop()
        if fb is not None:
            fb.end(state["buzz"])
        try:
            on_answer(key)
        except Exception as e:              # noqa: BLE001 - the ring still ends
            print("kite-clock: %s" % e, file=sys.stderr)
        if key == "missed" and state["sent"]:
            missed = plan.get("missed") or {}
            hints = {"urgency": GLib.Variant("y", 1), "desktop-entry": GLib.Variant("s", DESKTOP),
                     "x-canonical-private-synchronous": same}
            bus.call(NOTIFY, NOTIFY_PATH, NOTIFY, "Notify",
                     GLib.Variant("(susssasa{sv}i)", (APP_NAME, state["id"], ICON, missed.get("summary", ""),
                                                     GLib.markup_escape_text(missed.get("body", "")), [], hints, -1)),
                     GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE, -1, None,
                     lambda *_: loop.quit())
            GLib.timeout_add_seconds(5, lambda: (loop.quit(), False)[1])
        else:
            loop.quit()

    def on_signal(_bus, _sender, _path, _iface, signal, params):
        values = params.unpack()
        if not state["id"] or values[0] != state["id"]:
            return
        if signal == "ActionInvoked":
            finish(values[1] if values[1] in ("snooze", "dismiss", "restart") else "dismiss")
        elif signal == "NotificationClosed":
            finish("closed")

    def sent(_bus, result):
        try:
            state["id"] = bus.call_finish(result).unpack()[0]
        except GLib.Error as e:
            print("kite-clock: notification: %s" % e.message, file=sys.stderr)

    # The sound does not wait for the shell, only a moment for the card to be
    # on its way (making it holds everything up): an alarm rings although
    # nobody can show its card. The card comes as soon as there is a shell, and again
    # from a shell that was started again meanwhile: it holds the buttons.
    def appeared(*_):
        if state["sent"]:
            return
        state["sent"] = True
        hints = {"urgency": GLib.Variant("y", 2), "desktop-entry": GLib.Variant("s", DESKTOP),
                 "category": GLib.Variant("s", "x-kite.clock"),
                 "x-canonical-private-synchronous": same}
        bus.call(NOTIFY, NOTIFY_PATH, NOTIFY, "Notify",
                 GLib.Variant("(susssasa{sv}i)", (APP_NAME, 0, ICON, plan["summary"], GLib.markup_escape_text(plan["body"] or ""),
                                                 plan["actions"], hints, 0)),
                 GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE, seconds * 1000, None, sent)

    def vanished(*_):
        state["sent"], state["id"] = False, 0

    def name_lost(*_):                      # this alarm already rings in another process
        loop.quit()

    def sound():
        if not state["answered"]:
            state["sound"] = Sound(plan.get("sound"))
        return False

    def name_got(*_):
        buzz(fb, kind, seconds, state)
        bus.signal_subscribe(NOTIFY, NOTIFY, None, NOTIFY_PATH, None, Gio.DBusSignalFlags.NONE, on_signal)
        Gio.bus_watch_name_on_connection(bus, NOTIFY, Gio.BusNameWatcherFlags.NONE, appeared, vanished)
        GLib.timeout_add(SOUND_AFTER_MS, sound)
        GLib.timeout_add_seconds(seconds, lambda: (finish("missed"), False)[1])

    name = "org.kiteos.Clock.Ring.%s_%s" % (kind, "".join(c for c in item_id if c.isalnum()))
    Gio.bus_own_name_on_connection(bus, name, Gio.BusNameOwnerFlags.DO_NOT_QUEUE, name_got, name_lost)
    loop.run()
    if state["sound"] is not None:
        state["sound"].stop()
    return 0


def main(args):
    try:
        kind, item_id, due = parse_args(args)
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2
    tz = cd.local_zone()
    twelve = twelve_hours()
    data = cd.load()
    plan = prepare(kind, item_id, due, time.time(), tz, data, twelve)
    try:
        cd.save(data)
        if plan is not None and plan["sync"]:
            cd.sync_units(data["alarms"])
    except OSError as e:                    # a full disk: it rings all the same
        print("kite-clock: %s" % e, file=sys.stderr)
    if plan is None:
        return 0
    if plan["verdict"] == "missed":
        return notify_once(plan["summary"], plan["body"])

    def answered(key):
        fresh = cd.load()
        if key == "snooze" and plan["snooze"]:
            snooze(fresh, item_id, plan["snooze"], time.time())
        elif key == "restart":
            restart_timer(fresh, item_id, time.time())
        else:
            return
        cd.save(fresh)

    return ring(kind, item_id, plan, answered)
