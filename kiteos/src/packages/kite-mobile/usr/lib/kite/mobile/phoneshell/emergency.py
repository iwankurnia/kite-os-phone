"""Emergency calls: a pad that calls nothing but emergency numbers, for the
power menu and the lock screen. The numbers are the SIM's and the network's
own (ModemManager) and the ones every phone knows; the call goes to the modem
directly, so it works with the phone locked and Phone not running. Without a SIM
card that is open ModemManager has no calls: then the modem's daemon is asked
itself (kitecalls.direct), as Phone does in a session."""
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

import kitemobile as km  # noqa: E402

from . import log  # noqa: E402

EVERYWHERE = ("112", "911", "999", "110", "113", "118", "119", "000", "08")
MM = "org.freedesktop.ModemManager1"
ACTIVE, TERMINATED = 4, 7       # MMCallState


def is_emergency(number, more=()):
    return bool(number) and number in set(EVERYWHERE) | set(more)


def in_country(operator):
    """The emergency numbers of the country whose network this is ("52505" -> Singapore's)."""
    try:
        from kitecalls import emergency, numbers
    except ImportError:
        return []
    return [number for number, _what in emergency.known(numbers.region_of(operator))]


NO_RADIO = "No mobile radio answers. Use another phone if one is near."
NO_SIM = "Without a SIM card the call may fail. Use another phone if one is near."


def past_mm(told):
    """The modem's daemon, or None where there is none."""
    try:
        from kitecalls import direct
    except ImportError:
        return None
    return direct.Direct(told) if direct.Direct.there() else None


class Caller:
    """The modem's half: which numbers count, and the call itself."""
    past = None                                     # the modem's daemon, while a call goes that way
    going = None                                    # the call through ModemManager that nobody has ended here

    def __init__(self, looked=lambda: None):
        self.numbers, self.path, self.bus, self.looked = [], None, None, looked
        try:
            self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        except GLib.Error:
            return
        self.look()

    def look(self):
        self.bus.call(MM, "/org/freedesktop/ModemManager1", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects",
                      None, None, Gio.DBusCallFlags.NO_AUTO_START, 3000, None, self._read)

    def _read(self, bus, result):
        try:
            objects = bus.call_finish(result).unpack()[0]
        except GLib.Error:
            objects = {}
        self.path = None
        for path, interfaces in objects.items():
            if MM + ".Modem.Voice" in interfaces:
                self.path = path
            self.numbers += in_country((interfaces.get(MM + ".Modem.Modem3gpp") or {}).get("OperatorCode"))
            sim = (interfaces.get(MM + ".Modem") or {}).get("Sim", "/")
            if sim != "/":                              # not in the list of objects: asked for itself
                bus.call(MM, sim, "org.freedesktop.DBus.Properties", "Get", GLib.Variant("(ss)", (MM + ".Sim", "EmergencyNumbers")),
                         GLib.VariantType("(v)"), Gio.DBusCallFlags.NO_AUTO_START, 3000, None, self._read_sim)
        self.looked()

    def _read_sim(self, bus, result):
        try:
            self.numbers += list(bus.call_finish(result).unpack()[0])
        except GLib.Error:                              # an older ModemManager
            pass

    def note(self):
        """What to say before anybody relies on it, "" when a call should go."""
        if self.path is not None:
            return ""
        if past_mm(None) is None:
            return NO_RADIO
        return NO_SIM

    def call_past_mm(self, number, said, over):
        """No SIM card, a locked one, or the radio is off. The daemon switches the radio on for it."""
        def told(words):
            if self.past is not mine:
                return
            if words[:2] == ["call", "start"]:
                began.append(True)
            elif words[:2] == ["call", "active"]:
                self.taken = True
                said("Connected to %s" % number)
            elif words[:2] == ["call", "end"] and began:        # not of the one before
                end("Call ended" if self.taken else "No network took the call. Use another phone.")
            elif words[:1] in (["emergency"], ["gone"]) or words == ["modem", "offline"]:
                end("No network took the call. Use another phone.")

        def end(words):
            self.past = None
            mine.close()
            said(words)
            over()
        self.taken = False
        began = []
        mine = self.past = past_mm(told)
        if self.past is None or not self.past.say("emergency " + number):
            self.past = None
            said("No mobile radio answers. Move to where another phone works.")
            over()
            return
        said("Calling %s…" % number)

    def call(self, number, said, over):
        """said(text) tells how it goes; over() when there is no call any more, whoever ended it."""
        def past():
            self.call_past_mm(number, said, over)
        if self.path is None:
            past()
        else:
            self.call_mm(number, said, over, past)

    def call_mm(self, number, said, over, failed):
        """The call through ModemManager; FAILED() when it does not take it."""
        said("Calling %s…" % number)
        heard, mine, dialled, gone = [], object(), [], []
        self.going = mine
        line = past_mm(lambda _words: None)
        if line is not None:                        # a search for networks holds ModemManager's line for minutes
            line.say("calling")
            line.close()

        def ended(words):
            while heard:
                self.bus.signal_unsubscribe(heard.pop())
            if self.going in (mine, None):              # else another one has begun meanwhile
                self.going = None
                said(words)
                over()

        def changed(_bus, _sender, _path, _interface, _signal, params):
            state = params.unpack()[1]
            if state == ACTIVE:
                said("Connected to %s" % number)
            elif state == TERMINATED and (dialled or self.going is not mine):
                ended("Call ended")
            elif state == TERMINATED:                   # ModemManager says so before its answer that it could not dial
                gone.append(True)                       # (mm-base-call.c, handle_start_ready): started() goes the other way

        def made(bus, result):
            try:
                path = bus.call_finish(result).unpack()[0]
            except GLib.Error as e:
                log("emergency call: %s" % e.message)
                failed() if self.going is mine else ended("Call ended")
                return
            if self.going is not mine:                  # "End call" was quicker than the modem: it is not dialled after that
                bus.call(MM, self.path, MM + ".Modem.Voice", "DeleteCall", GLib.Variant("(o)", (path,)), None, Gio.DBusCallFlags.NONE, 10000, None, None)
                ended("Call ended")
                return
            heard.append(bus.signal_subscribe(MM, MM + ".Call", "StateChanged", path, None, Gio.DBusSignalFlags.NONE, changed))
            bus.call(MM, path, MM + ".Call", "Start", None, None, Gio.DBusCallFlags.NONE, 30000, None, started)

        def started(bus, result):
            try:
                bus.call_finish(result)             # it is dialled: changed() says when somebody answers
                dialled.append(True)
                if gone:
                    ended("Call ended")
            except GLib.Error as e:                 # aeroplane mode, or a network that is not ours
                log("emergency call: %s" % e.message)
                if self.going is not mine:              # ended by hand while it was dialled: no second way is tried
                    ended("Call ended")
                    return
                while heard:
                    self.bus.signal_unsubscribe(heard.pop())
                failed()
        self.bus.call(MM, self.path, MM + ".Modem.Voice", "CreateCall",
                      GLib.Variant("(a{sv})", ({"number": GLib.Variant("s", number)},)), None, Gio.DBusCallFlags.NONE, 30000,
                      None, made)

    def call_person(self, number, said, over):
        """Somebody the owner named for this, on the sign-in screen: an ordinary call. It never goes the way of a call for
        help (call_past_mm): that is for the emergency services alone."""
        def failed():
            said("The call could not be made. Use another phone.")
            over()
        if self.path is None:
            failed()
        else:
            self.call_mm(number, said, over, failed)

    def hang_up(self):
        self.going = None
        if self.past is not None:
            self.past.say("hangup")
            past, self.past = self.past, None
            past.close()
        elif self.path is not None:
            self.bus.call(MM, self.path, MM + ".Modem.Voice", "HangupAll", None, None, Gio.DBusCallFlags.NONE, 10000, None, None)


class InfoPage(Gtk.Box):
    """What the owner wrote for a helper (kitecalls.helpui), with a title and Back. CALLER: the sign-in's, where nobody's
    session is there to call; without one the owner's calls service does, and shows the call."""
    themed = True

    def __init__(self, about, done, caller=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        from kitecalls import helpui, ui
        from kitemobile import look as kit
        from . import look
        kit.load()
        kit.app_css(ui.CSS)
        self.caller, self.busy = caller, False
        head = Gtk.Box()
        self.back_button = km.IconButton("go-previous-symbolic", "Back", done, side="start")
        head.pack_start(self.back_button, False, False, 0)
        head.pack_start(km.Label("Emergency information" if km.text_scale() < 1.3 else "Emergency info", "ms-page-title"), True, True, 0)
        self.pack_start(head, False, False, 0)
        self.view = helpui.HelpView(about, self.call if caller else None)
        for side in ("start", "end"):
            getattr(self.view, "set_margin_" + side)(16)
        self.pack_start(look.Fading(look.scroller(self.view)), True, True, 0)
        self.said = km.Label("", use="body", xalign=0.5, lines=3)
        self.said.set_justify(Gtk.Justification.CENTER)
        self.end = km.BigButton("End call", self.hang_up, "call-stop-symbolic", "danger")
        for widget in (self.said, self.end):
            widget.set_no_show_all(True)
            for side in ("start", "end"):
                getattr(widget, "set_margin_" + side)(16)
            self.pack_start(widget, False, False, 0)
        self.end.foreach(lambda w: w.show_all())

    def tell(self, words):
        self.said.set_text(words)
        self.said.set_visible(bool(words))

    def call(self, person):
        if self.busy:
            return
        self._busy(True)
        name, number = person["name"], person["number"]
        self.caller.call_person(number, lambda words: self.tell(words.replace(number, name)), lambda: self._busy(False))

    def _busy(self, busy):
        """Nobody goes from a call that this page alone can end."""
        self.busy = busy
        self.end.set_visible(busy)
        self.back_button.set_sensitive(not busy)
        self.view.set_calling(busy)

    def hang_up(self):
        self.caller.hang_up()
        self.tell("Call ended")
        self._busy(False)


class Pad(Gtk.Box):
    """Title, number, digits, Call. ON_DONE: Back. ABOUT: what the owner wrote for a helper, which COVER(page) shows."""

    def __init__(self, on_done, about=None, cover=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        from .pinpad import Digits
        self.caller, self.number, self.busy = Caller(self._looked), "", False
        head = Gtk.Box()
        head.pack_start(km.IconButton("go-previous-symbolic", "Back", on_done, side="start"), False, False, 0)
        head.pack_start(km.Label("Emergency call", "ms-page-title"), True, True, 0)
        self.pack_start(head, False, False, 0)
        # The number and the words share what is free above the digits, and never push Call off the screen: no room is kept
        # for a number nobody has begun
        top = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, valign=Gtk.Align.CENTER)
        self.shown = km.Label("", "ms-number", xalign=0.5)
        self.shown.set_no_show_all(True)
        top.pack_start(self.shown, False, False, 0)
        self.said = km.Label("Only emergency numbers can be called.", "ms-quiet", xalign=0.5, lines=4)
        self.said.set_justify(Gtk.Justification.CENTER)
        top.pack_start(self.said, False, False, 0)
        self.about = None
        if about is not None and cover is not None:
            self.about = Gtk.Button(halign=Gtk.Align.CENTER)
            self.about.get_style_context().add_class("ms-glassy")
            self.about.add(km.Label("Emergency information" if km.text_scale() < 1.3 else "Emergency info", xalign=0.5))
            self.about.connect("clicked", lambda *_a: self.busy or cover(about, self.caller))
            top.pack_start(self.about, False, False, 0)
        for side in ("start", "end"):
            getattr(top, "set_margin_" + side)(16)
        self.pack_start(top, True, True, 0)
        digits = Digits(self.press, self.delete, 72 if km.text_scale() < 1.3 else 60)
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

    def _looked(self):
        """Said before anybody relies on it (in a session Phone's page does, with Line.emergency_note)."""
        words = self.caller.note()
        if words and not self.number and self.get_parent() is not None:
            self.said.set_text(words)

    def press(self, digit):
        if len(self.number) < 8:
            self.number += digit
            self._number()
            self.said.set_text("")

    def delete(self):
        self.number = self.number[:-1]
        self._number()

    def _number(self):
        self.shown.set_text(self.number)
        self.shown.set_visible(bool(self.number))
        if self.about is not None:
            self.about.set_visible(not self.number)

    def go(self):
        if self.busy:
            self.caller.hang_up()
            self.said.set_text("Call ended")
            self.over()
        elif is_emergency(self.number, self.caller.numbers):
            self.busy = True
            self.words.set_text("End call")
            self.caller.call(self.number, self.said.set_text, self.over)
        else:
            self.said.set_text("%s is not an emergency number." % self.number if self.number else
                               "112 works in most countries.")

    def over(self):
        self.busy = False
        self.words.set_text("Call")


class PhonePage(Gtk.Box):
    """Phone's list, pad and question (kitecalls.emergencyui) with a title and Back, for a window of the shell's. It has the
    theme's own colours, so what it stands on has to be the theme's, too (THEMED)."""
    themed = True

    def __init__(self, done):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        from kitecalls import emergencyui, ui
        from kitemobile import look as kit
        from . import look
        kit.load()
        kit.app_css(ui.CSS)
        self.done = done
        head = Gtk.Box()
        head.pack_start(km.IconButton("go-previous-symbolic", "Back", self.step_back, side="start"), False, False, 0)
        head.pack_start(km.Label("Emergency call", "ms-page-title"), True, True, 0)
        self.pack_start(head, False, False, 0)
        self.about = None
        self.view = emergencyui.EmergencyView(done, info=self.show_info)
        self.view.on_step = self._step
        for side in ("start", "end"):
            getattr(self.view, "set_margin_" + side)(16)
        self.pack_start(look.Fading(look.scroller(self.view)), True, True, 0)

    def _step(self, asking):
        """The question stands in the middle of what is free, the list at the top."""
        from . import look
        self.view.set_size_request(-1, max(0, look.output()[2] - 40 - 48 - 16 - 40) if asking else -1)

    def show_info(self, about):
        """In place of the list, which stays as it is under it."""
        self.under = self.get_children()                # (taken out: a hidden one comes back with the next show_all)
        for child in self.under:
            self.remove(child)
        self.about = InfoPage(about, self.back)
        self.pack_start(self.about, True, True, 0)
        self.about.show_all()

    def back(self):
        if self.about is not None:
            self.about.destroy()
            self.about = None
            for child, fills in zip(self.under, (False, True)):
                self.pack_start(child, fills, fills, 0)
            return True
        return self.view.back()

    def step_back(self):
        if not self.back():
            self.done()


def view(done, own=False, person=None, cover=None):
    """What asks for the number: Phone's own page, which knows this country's
    numbers and the service that calls; the plain pad above where there is no
    such service (OWN: the login screen, before anybody's session). There PERSON is
    whose phone it is, and COVER(page) puts another page in its place."""
    if not own:
        try:
            page = PhonePage(done)
            page.set_margin_top(40)
            page.set_margin_bottom(40)
            return page
        except Exception as e:
            log("emergency call without Phone: %s" % e)
    about = None
    if cover is not None:
        from kitecalls import helpinfo
        about = helpinfo.shown(person) if person else None

    def show_info(found, caller):
        page = InfoPage(found, lambda: cover(view(done, own, person, cover)), caller)
        page.set_margin_top(40)
        page.set_margin_bottom(40)
        cover(page)
    pad = Pad(done, about, show_info)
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
            pad = self.pad = view(self.put_away)
            self.themed = getattr(pad, "themed", False)
            if not self.themed:
                self.get_style_context().add_class("ms-night")
            self.add(pad)
            pad.show_all()

        def back(self):
            return bool(getattr(self.pad, "back", None) and self.pad.back())

        def ground(self, cr):
            look.backdrop().paint(cr, 0, 0)
            look.tint(cr, "start" if self.themed else "night")

        def parked(self):
            GLib.idle_add(lambda: (self.destroy(), _open.clear()) and False)
    if not _open:
        _open.append(Dialler())
        _open[0].bring()
