"""Event feedback through feedbackd (org.sigxcpu.Feedback), when a computer
has it. No GTK: Gio and GLib only, so the Clock's ring process uses it too.

feedbackd (Debian package feedbackd, made for phones) turns named events
into whatever the device can do: a sound from the sound theme, a buzz of
the vibration motor, a blink of the notification light. Phone ports of
Debian (ofono2mm, hadess' sensorfw proxy) make phone hardware look like
any PC's, and feedbackd is the piece that gives haptics; on a laptop it
could give event sounds. KiteOS does not install it and does not depend on
it (a new package on a computer is the owner's call). When it is there,
KiteOS tells it about its own events:

    event (feedbackd's event naming spec)   from
    key-pressed                             the on-screen keyboard's keys (oskclick)
    alarm-clock-elapsed, timeout-completed  a Clock alarm or timer ringing (clockring)
    camera-shutter                          Camera taking a photo
    screen-capture                          a screenshot taken
    notification-new-generic                a notification card shown (notify)
    battery-caution, battery-low            the low and very low battery warnings (battery)

The rule: KiteOS's own sounds stay KiteOS's (its own files, its own
switches, its care for the sound card waking up), and are played exactly as
before. Where KiteOS already makes a sound (the keyboard's tap, the Clock's
ring) it asks feedbackd for no more than the "quiet" level (hint profile),
which is vibration and lights only: no second sound. Where KiteOS makes no
sound (shutter, screenshot, notification, battery) feedbackd does what its
own profile (full, quiet, silent) and theme say. Do not disturb is followed
as KiteOS's sounds follow it: a notification held back by it triggers
nothing; the Clock's ring is important (as its card is critical) and gets
through feedbackd's own quiet or silent profile too. Sticky keys' ticks are
not handed over: they are an accessibility signal that must be heard
whatever feedbackd's profile says.

Without feedbackd: whether it is there is asked once per process (two
answers from the bus itself: NameHasOwner, else ListActivatableNames, as it
starts on demand), and after that every trigger() is one test of a stored
answer that returns False; nothing waits, nothing times out, no process is
started. A program that wants to know whether feedbackd took an event looks
at that False and does what it did before.

Costs: none while idle (no watch, no timer); with feedbackd, one D-Bus
call per event, never waited for.

    python3 -m kiteshell.feedback [EVENT]    is it there; trigger EVENT
"""
import os
import sys

BUS_NAME = "org.sigxcpu.Feedback"
OBJECT_PATH = "/org/sigxcpu/Feedback"
INTERFACE = "org.sigxcpu.Feedback"
APP_ID = "org.kiteos.Shell"
ONCE = -1                      # TriggerFeedback's timeout: each feedback once
LOOP = 0                       # ... over and over until EndFeedback
CHECK_MS = 1000                # the bus's own answers (it never runs other code first)


def log(text):
    print("kiteshell.feedback: %s" % text, file=sys.stderr, flush=True)


def session_bus():
    """The session bus, or None when there is none to reach: never starts one
    (the login screen's account may have no bus; GDBus would then try to
    launch one through X11)."""
    from gi.repository import Gio, GLib
    runtime = os.environ.get("XDG_RUNTIME_DIR", "")
    if not os.environ.get("DBUS_SESSION_BUS_ADDRESS") and not (runtime and os.path.exists(
            os.path.join(runtime, "bus"))):
        return None
    try:
        return Gio.bus_get_sync(Gio.BusType.SESSION, None)
    except GLib.Error:
        return None


def hints_for(profile=None, important=False, sound_file=None):
    """TriggerFeedback's a{sv} hints as plain values: {"profile": "quiet", ...}."""
    hints = {}
    if profile:
        hints["profile"] = profile
    if important:
        hints["important"] = True
    if sound_file:
        hints["sound-file"] = sound_file
    return hints


class Feedback:
    """feedbackd for one process. BUS: a Gio.DBusConnection (default: the
    session bus, found at the first trigger); APP_ID: who the events are
    from (feedbackd keeps settings per app)."""

    def __init__(self, bus=None, app_id=APP_ID):
        self.bus = bus
        self.app_id = app_id
        self.there = None          # asked until it is known: True / False

    def available(self):
        if self.there is None:
            self.there = self._ask()
            if self.there:
                log("feedbackd is there: events go to it as well")
        return self.there

    def _ask(self):
        try:
            from gi.repository import Gio, GLib
        except ImportError:
            return False
        if self.bus is None:
            self.bus = session_bus()
        if self.bus is None:
            return False
        try:
            owned = self.bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                                       "NameHasOwner", GLib.Variant("(s)", (BUS_NAME,)),
                                       GLib.VariantType.new("(b)"), Gio.DBusCallFlags.NONE, CHECK_MS, None)
            if owned.unpack()[0]:
                return True
            names = self.bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                                       "ListActivatableNames", None, GLib.VariantType.new("(as)"),
                                       Gio.DBusCallFlags.NONE, CHECK_MS, None)
            return BUS_NAME in names.unpack()[0]
        except GLib.Error as e:                 # no time to answer is no "no": asked again at the next event
            return None if e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.TIMED_OUT) else False

    def trigger(self, event, profile=None, important=False, sound_file=None, timeout=ONCE, done=None):
        """Ask feedbackd for EVENT. True when it was asked (DONE, if given,
        gets the event's id, or 0 on an error), False when feedbackd is not
        there: then the caller does what it would do without it."""
        if not event or not self.available():
            return False
        from gi.repository import Gio, GLib
        hints = {k: (GLib.Variant("b", v) if isinstance(v, bool) else GLib.Variant("s", v))
                 for k, v in hints_for(profile, important, sound_file).items()}

        def answered(bus, result):
            try:
                event_id = bus.call_finish(result).unpack()[0]
            except GLib.Error as e:
                log("%s: %s" % (event, e.message))
                event_id = 0
            if done is not None:
                done(event_id)

        try:
            self.bus.call(BUS_NAME, OBJECT_PATH, INTERFACE, "TriggerFeedback",
                          GLib.Variant("(ssa{sv}i)", (self.app_id, event, hints, int(timeout))),
                          GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE, -1, None, answered)
        except GLib.Error as e:
            log("%s: %s" % (event, e.message))
            return False
        return True

    def end(self, event_id):
        """Stop the feedback of EVENT_ID (a LOOP)."""
        if not event_id or not self.there or self.bus is None:
            return
        from gi.repository import Gio, GLib
        self.bus.call(BUS_NAME, OBJECT_PATH, INTERFACE, "EndFeedback", GLib.Variant("(u)", (int(event_id),)),
                      None, Gio.DBusCallFlags.NONE, -1, None, None)


_default = {}


def default(app_id=APP_ID, bus=None):
    """The one Feedback of this process for APP_ID."""
    fb = _default.get(app_id)
    if fb is None:
        fb = _default[app_id] = Feedback(bus, app_id)
    elif fb.bus is None and bus is not None:
        fb.bus = bus
    return fb


def trigger(event, app_id=APP_ID, **kw):
    """Ask feedbackd for EVENT from APP_ID (see Feedback.trigger); False
    without feedbackd, or when anything went wrong."""
    try:
        return default(app_id).trigger(event, **kw)
    except Exception as e:                   # never in the way of what the caller does
        log("%s: %s" % (event, e))
        return False


if __name__ == "__main__":
    fb = default()
    print("feedbackd: %s" % ("there" if fb.available() else "not there"))
    if len(sys.argv) > 1 and fb.available():
        from gi.repository import GLib
        loop = GLib.MainLoop()
        fb.trigger(sys.argv[1], done=lambda i: (print("id", i), loop.quit()))
        loop.run()
