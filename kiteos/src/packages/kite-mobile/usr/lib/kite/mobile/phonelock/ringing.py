"""A call on the sign-in screen: after a restart, before the owner has signed in.

The owner's calls service runs by then and rings (docs/MOBILE-CALLS.md), but it is
theirs, and this screen is another account's: it cannot be asked. Both hear of
the call from ModemManager, and that is where Answer and Decline go; the
service sees that the call is taken, stops ringing and sees to the sound.

The number shows and no name: who is in the contacts is for later. Nothing runs
while nobody calls."""
from gi.repository import Gio, GLib, Gtk

import kitemobile as km
from kitecalls import callscreens, mm, ui
from kitemobile import look as kit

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
    """Over the whole sign-in while there is a call that came in. SHOWN(yes) when it comes and goes."""

    def __init__(self, bus, shown):
        super().__init__()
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
        self.add_overlay(column)
        self.show_all()
        self.modem = Line(bus, self)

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
        self.shown(False)

    # -- what stands there
    def _say(self):
        taken = self.call.state in ("active", "held")
        self.who.set_text(self.call.number or "Hidden number")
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
        self.shown(True)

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


def bus():
    return Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
