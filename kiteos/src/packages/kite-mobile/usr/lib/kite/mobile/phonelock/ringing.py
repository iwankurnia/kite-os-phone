"""A call or an alarm on the sign-in screen: after a restart, before the owner has signed in.

The owner's calls service runs by then and rings (docs/MOBILE-CALLS.md), but it is
theirs, and this screen is another account's: it cannot be asked. Both hear of
the call from ModemManager, and that is where Answer and Decline go; the
service sees that the call is taken, stops ringing and sees to the sound.

The number shows and no name: who is in the contacts is for later. Nothing runs
while nobody calls. An alarm comes through the door that who rings it keeps open meanwhile
(kiteclock/door.py): the time, Snooze and the slide to stop, no name.

There is always another way than the finger on that page. A volume key does what it does on the lock screen: it snoozes,
and stops what cannot be snoozed. And the arrow leads back to the PIN, whatever rings: nobody may stand before a phone
that cannot be opened because a page does not go."""
from gi.repository import Gdk, Gio, GLib, Gtk

import kitemobile as km
import phoneshell
from kitecalls import callscreens, mm, ui
from kiteclock import door
from kitemobile import look as kit

VOLUME = (Gdk.KEY_AudioRaiseVolume, Gdk.KEY_AudioLowerVolume, Gdk.KEY_AudioMute)
SETTLE_MS = 400                 # a blocked caller is gone by then: the service hangs up


class Line(mm.Modem):
    """The calls and nothing else: texts are the service's, and so is clearing up after a call."""

    def read_texts(self):
        pass

    def _text_added(self, *_args):
        pass

    def _tell(self, call):
        if call.state == "ended":
            self._call_gone(call, call.reason)
        else:
            self.listener.call_changed(call)


class SignInCall(Gtk.Overlay):
    """Over the whole sign-in while there is a call that came in, or while an alarm rings; the call comes
    first. SHOWN(yes) when it comes and goes. TIME(hour, minute): as the screen's clock writes it."""

    def __init__(self, shown, time):
        super().__init__()
        self.time = time
        self.shown, self.call, self.waits, self.clock, self.since = shown, None, 0, 0, 0
        kit.load()
        kit.app_css(ui.CSS)
        self.get_style_context().add_class("kc-over")
        self.add(callscreens.Backdrop())
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        column.set_margin_top(km.STATUS_BAR + 96)
        column.set_margin_bottom(km.GESTURE_BAR + 48)
        column.set_margin_start(16)
        column.set_margin_end(16)
        self.state = km.Label("", use="value", xalign=0.5)
        self.who = km.Label("", use="title", xalign=0.5, lines=2)
        self.who.set_justify(Gtk.Justification.CENTER)
        self.note = km.Label("Names show after you have signed in.", use="second", xalign=0.5, lines=2)
        self.note.set_justify(Gtk.Justification.CENTER)
        for widget in (self.state, self.who, self.note):
            column.pack_start(widget, False, False, 0)
        self.buttons = Gtk.Box()
        self.buttons.set_halign(Gtk.Align.CENTER)
        column.pack_end(self.buttons, False, False, 0)
        self.column = column
        self.add_overlay(column)
        self.door = door.Visitor(self._show)
        self.alarm = callscreens.AlarmView(self)
        self.alarm.set_margin_top(km.STATUS_BAR)
        self.alarm.set_margin_bottom(km.GESTURE_BAR)
        self.add_overlay(self.alarm)
        self.left = None                        # the alarm whose page somebody has left; it goes on ringing
        self.back = km.IconButton("go-previous-symbolic", "Back to the PIN", self.leave, side="start")
        self.back.set_halign(Gtk.Align.START)
        self.back.set_valign(Gtk.Align.START)
        self.back.set_margin_top(km.STATUS_BAR)
        self.add_overlay(self.back)
        self.connect("hierarchy-changed", self._window)
        self.show_all()
        try:
            self.modem = Line(Gio.bus_get_sync(Gio.BusType.SYSTEM, None), self)
        except GLib.Error as e:                 # no bus, no calls; an alarm still rings
            self.modem = None
            phoneshell.log("no calls on the sign-in screen: %s" % e.message)
        self._show()

    # -- the alarm, as AlarmView asks for it
    @property
    def Alarm(self):
        alarm = self.door.Alarm
        return alarm and dict(alarm, time=self.time(alarm["hour"], alarm["minute"]), restart=False,
                              text="Time is up" if alarm["kind"] == "timer" else "")

    def do(self, *asked):
        self.door.do(*asked)

    def leave(self):
        self.left = self.door.path
        self._show()

    def _window(self, *_a):
        window = self.get_toplevel()
        if isinstance(window, Gtk.Window) and not hasattr(window, "kite_rings"):
            window.kite_rings = True
            window.connect("key-press-event", self._key)

    def _key(self, _window, event):
        alarm = self.door.Alarm                 # also when its page was left
        if alarm is None or event.keyval not in VOLUME:
            return False
        self.door.do("AlarmAnswer", None, None, "snooze" if alarm["snooze"] else "dismiss")
        return True

    def _show(self):
        """What there is: a call, an alarm, or nothing."""
        calls = self.call is not None and not self.waits
        rings = self.alarm.update() and (self.left is None or self.door.path != self.left)
        self.column.set_visible(calls)
        self.back.set_visible(rings and not calls)
        self.alarm.set_visible(rings and not calls)
        self.shown(calls or rings)

    # -- what the modem says
    def modem_changed(self):
        pass

    ussd_changed = modem_changed

    def text_came(self, _sms):
        pass

    def call_changed(self, call):
        if not call.incoming or self.call is not None and call is not self.call and self.call.state != "ended":
            return
        if call.state == "ended":
            if call is self.call:
                self._over()
        elif call.state in ("ringing", "waiting", "active", "held"):
            first, self.call = self.call is None, call
            if first and call.state != "active":
                self.waits = GLib.timeout_add(SETTLE_MS, self._still)
            elif not self.waits:
                self._say()

    def _still(self):
        self.waits = 0
        if self.call is not None:
            self._say()
        return False

    def _over(self):
        for name in ("waits", "clock"):
            if getattr(self, name):
                GLib.source_remove(getattr(self, name))
                setattr(self, name, 0)
        self.call = None
        self._show()

    # -- what stands there
    def _say(self):
        taken = self.call.state in ("active", "held")
        self.who.set_text(ui.numbers.apart(self.call.number) or "Hidden number")
        self.note.set_visible(not taken and bool(self.call.number))
        for child in self.buttons.get_children():
            child.destroy()
        if taken:
            found = [callscreens.Round("call-stop-symbolic", "End call", self.hang_up, "kc-red", 72)]
            if not self.clock:
                self.since = GLib.get_monotonic_time()
                self.clock = GLib.timeout_add_seconds(1, self._tick)
            self._tick()
        else:
            self.state.set_text("Incoming call")
            found = [callscreens.Round("call-stop-symbolic", "Decline", self.hang_up, "kc-red", 72), Gtk.Box(),
                     callscreens.Round("call-start-symbolic", "Answer", self.answer, "kc-green", 72)]
        self.buttons.add(callscreens.even(*found))
        self.buttons.show_all()
        self._show()

    def _tick(self):
        seconds = (GLib.get_monotonic_time() - self.since) // 1000000
        self.state.set_text("%d:%02d" % divmod(seconds, 60))
        return True

    def answer(self):
        self._ask("Accept")

    def hang_up(self):
        self._ask("Hangup")

    def _ask(self, method):
        self.buttons.set_sensitive(False)

        def done(_answer, error):
            self.buttons.set_sensitive(True)
            if error is not None and self.call is not None:
                self.note.set_text("That did not work. Try again.")
                self.note.show()
        self.modem.call(self.call.path, mm.CALL, method, None, None, done)

