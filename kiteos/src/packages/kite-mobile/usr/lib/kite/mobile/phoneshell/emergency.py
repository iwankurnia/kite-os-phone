"""Emergency calls: a pad that calls nothing but emergency numbers, for the
power menu and the lock screen. The numbers are the SIM's and the network's
own (ModemManager) and the ones every phone knows; the call goes to the modem
directly, so it works with the phone locked and Phone not running."""
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

import kitemobile as km  # noqa: E402

from . import log  # noqa: E402

EVERYWHERE = ("112", "911", "999", "110", "113", "118", "119", "000", "08")
MM = "org.freedesktop.ModemManager1"


def is_emergency(number, more=()):
    return bool(number) and number in set(EVERYWHERE) | set(more)


class Caller:
    """The modem's half: which numbers count, and the call itself."""

    def __init__(self):
        self.numbers, self.path, self.bus = [], None, None
        try:
            self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        except GLib.Error:
            return
        self.bus.call(MM, "/org/freedesktop/ModemManager1", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects",
                      None, None, Gio.DBusCallFlags.NO_AUTO_START, 3000, None, self._read)

    def _read(self, bus, result):
        try:
            objects = bus.call_finish(result).unpack()[0]
        except GLib.Error:
            return
        for path, interfaces in objects.items():
            if MM + ".Modem.Voice" in interfaces:
                self.path = path
            self.numbers += list((interfaces.get(MM + ".Sim") or {}).get("EmergencyNumbers") or [])

    def call(self, number, said):
        """said(text) tells how it goes."""
        if self.path is None:
            said("No mobile radio answers. Move to where another phone works.")
            return
        said("Calling %s…" % number)

        def made(bus, result):
            try:
                path = bus.call_finish(result).unpack()[0]
            except GLib.Error as e:
                log("emergency call: %s" % e.message)
                said("The call did not start. Try again.")
                return
            bus.call(MM, path, MM + ".Call", "Start", None, None, Gio.DBusCallFlags.NONE, 30000, None, started)

        def started(bus, result):
            try:
                bus.call_finish(result)
                said("Connected to %s" % number)
            except GLib.Error as e:
                log("emergency call: %s" % e.message)
                said("The call did not start. Try again.")
        self.bus.call(MM, self.path, MM + ".Modem.Voice", "CreateCall",
                      GLib.Variant("(a{sv})", ({"number": GLib.Variant("s", number)},)), None, Gio.DBusCallFlags.NONE, 30000,
                      None, made)

    def hang_up(self):
        if self.path is not None:
            self.bus.call(MM, self.path, MM + ".Modem.Voice", "HangupAll", None, None, Gio.DBusCallFlags.NONE, 10000, None, None)


class Pad(Gtk.Box):
    """Title, number, digits, Call. ON_DONE: Back."""

    def __init__(self, on_done):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        from .pinpad import Digits
        self.caller, self.number, self.busy = Caller(), "", False
        head = Gtk.Box()
        head.pack_start(km.IconButton("go-previous-symbolic", "Back", on_done, side="start"), False, False, 0)
        head.pack_start(km.Label("Emergency call", "ms-page-title"), True, True, 0)
        self.pack_start(head, False, False, 0)
        self.shown = km.Label("", "ms-number", xalign=0.5)
        self.pack_start(self.shown, True, False, 0)
        self.said = km.Label("Only emergency numbers can be called.", "ms-quiet", xalign=0.5, lines=3)
        self.said.set_justify(Gtk.Justification.CENTER)
        self.pack_start(self.said, False, False, 0)
        digits = Digits(self.press, self.delete, 72)
        digits.set_halign(Gtk.Align.CENTER)
        self.pack_start(digits, False, False, 0)
        self.button = Gtk.Button()
        self.button.get_style_context().add_class("ms-red")
        self.words = km.Label("Call", xalign=0.5)
        self.button.add(self.words)
        self.button.connect("clicked", lambda *_a: self.go())
        for side in ("start", "end"):
            getattr(self.button, "set_margin_" + side)(16)
        self.pack_start(self.button, False, False, 0)

    def press(self, digit):
        if len(self.number) < 8:
            self.number += digit
            self.shown.set_text(self.number)
            self.said.set_text("")

    def delete(self):
        self.number = self.number[:-1]
        self.shown.set_text(self.number)

    def go(self):
        if self.busy:
            self.busy = False
            self.caller.hang_up()
            self.words.set_text("Call")
            self.said.set_text("Call ended")
        elif is_emergency(self.number, self.caller.numbers):
            self.busy = True
            self.words.set_text("End call")
            self.caller.call(self.number, self.said.set_text)
        else:
            self.said.set_text("%s is not an emergency number." % self.number if self.number else
                               "112 works in most countries.")


def view(done, own=False):
    """What asks for the number: Phone's own page, which knows this country's
    numbers and the service that calls; the plain pad above where there is no
    such service (OWN: the login screen, before anybody's session)."""
    if not own:
        try:
            from kitecalls.emergencyui import EmergencyView
            return EmergencyView(done)
        except Exception as e:
            log("emergency call without Phone: %s" % e)
    pad = Pad(done)
    pad.set_margin_top(40)
    pad.set_margin_bottom(40)
    return pad


_open = []


def open_dialler(shell):
    from . import look
    from .surface import Layer, Surface

    class Dialler(Surface):
        parks = False

        def __init__(self):
            super().__init__(shell, "kite-emergency", "card", layer=Layer.OVERLAY, keys=True, frame=False)
            self.get_style_context().add_class("ms-night")
            pad = self.pad = view(self.put_away)
            self.add(pad)
            pad.show_all()

        def back(self):
            return bool(getattr(self.pad, "back", None) and self.pad.back())

        def ground(self, cr):
            look.backdrop().paint(cr, 0, 0)
            look.tint(cr, "night")

        def parked(self):
            GLib.idle_add(lambda: (self.destroy(), _open.clear()) and False)
    if not _open:
        _open.append(Dialler())
        _open[0].bring()
