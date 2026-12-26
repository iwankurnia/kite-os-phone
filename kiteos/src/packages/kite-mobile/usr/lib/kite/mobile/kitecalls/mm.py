"""ModemManager, as the service sees it: the phone's modem with its calls and texts,
kept up to date by D-Bus signals. Nothing is asked twice and nothing is polled.

    modem = Modem(bus, listener)
        listener.modem_changed()            network, SIM card, there or gone
        listener.call_changed(call)         a Call: new, another state, gone (state "ended")
        listener.text_came(sms)             a whole text, or a part of one (sms.state)
        listener.ussd_changed()

ModemManager's calls, texts and SIM cards are not in its object manager, so each
is asked for its properties once, when it appears."""
from gi.repository import Gio, GLib

NAME = "org.freedesktop.ModemManager1"
ROOT = "/org/freedesktop/ModemManager1"
AGAIN_S = 5                     # after a question that got no answer
MODEM = NAME + ".Modem"
VOICE = MODEM + ".Voice"
MESSAGING = MODEM + ".Messaging"
GPP = MODEM + ".Modem3gpp"
USSD = GPP + ".Ussd"
CALL, SMS, SIM = NAME + ".Call", NAME + ".Sms", NAME + ".Sim"
PROPERTIES = "org.freedesktop.DBus.Properties"
MANAGER = "org.freedesktop.DBus.ObjectManager"

# MMCallState, MMCallStateReason, MMModemState, MMSmsState, MMModemLock
CALL_STATES = {0: "unknown", 1: "dialling", 2: "ringing out", 3: "ringing", 4: "active", 5: "held", 6: "waiting", 7: "ended"}
REASONS = {0: "", 1: "", 2: "", 3: "", 4: "ended", 5: "busy", 6: "error", 7: "sound", 8: "transferred", 9: "deflected"}
FAILED, LOCKED, DISABLED, ENABLING, ENABLED, REGISTERED = -1, 2, 3, 5, 6, 8
SMS_RECEIVING, SMS_RECEIVED = 2, 3
LOCK_PIN, LOCK_PUK = 2, 4
HOME, DENIED, ROAMING, EMERGENCY_ONLY = 1, 3, 5, 8
WITH_VOICE = (1, 5, 9, 10)                  # registration states with calls
WITH_TEXTS = WITH_VOICE + (6, 7)
TECHNOLOGIES = ((1 << 15, "5G"), (1 << 14, "4G"), (0x3fe0, "3G"), (0x1e, "2G"))


class Call:
    def __init__(self, path):
        self.path = path
        self.state, self.reason, self.number, self.incoming = "unknown", "", "", False
        self.known = False

    def take(self, properties):
        if "State" in properties:
            self.state = CALL_STATES.get(properties["State"], "unknown")
        if "StateReason" in properties:
            self.reason = REASONS.get(properties["StateReason"], "")
        if "Number" in properties:
            self.number = properties["Number"] or ""
        if "Direction" in properties:
            self.incoming = properties["Direction"] == 1


class Sms:
    def __init__(self, path, properties):
        self.path = path
        self.state = properties.get("State", 0)
        self.number = properties.get("Number") or ""
        self.text = properties.get("Text") or ""
        self.stamp = properties.get("Timestamp") or ""
        self.data = bytes(properties.get("Data") or b"")      # a text that is none: a program's message, MMS
        self.kind = properties.get("PduType", 0)
        self.delivery = properties.get("DeliveryState", 0)


class Modem:
    def __init__(self, bus, listener):
        self.bus, self.listener = bus, listener
        self.path = None
        self.looked = False                 # it has said what there is
        self.run = ""                       # the bus name of this run of ModemManager; paths mean nothing in another
        self.props, self.sim = {}, {}
        self.calls = {}
        self.enabling = False
        self.enable_wait = 5
        self.timer = 0
        self.links = [
            bus.signal_subscribe(NAME, MANAGER, None, ROOT, None, Gio.DBusSignalFlags.NONE, self._objects_changed),
            bus.signal_subscribe(NAME, PROPERTIES, "PropertiesChanged", None, None, Gio.DBusSignalFlags.NONE, self._changed),
            bus.signal_subscribe(NAME, VOICE, None, None, None, Gio.DBusSignalFlags.NONE, self._voice),
            bus.signal_subscribe(NAME, MESSAGING, "Added", None, None, Gio.DBusSignalFlags.NONE, self._text_added)]
        self.watch = Gio.bus_watch_name_on_connection(bus, NAME, Gio.BusNameWatcherFlags.NONE, self._appeared, self._vanished)

    # ------------------------------------------------------------- D-Bus --
    def call(self, path, interface, method, args=None, kind=None, done=None, timeout=30000):
        """done(answer as a tuple, None) or done(None, error); never waits."""
        def finished(bus, result):
            try:
                value = bus.call_finish(result)
                answer, error = value.unpack() if value is not None else (), None
            except GLib.Error as e:
                answer, error = None, e
            if done:
                done(answer, error)
        self.bus.call(NAME, path, interface, method, args, GLib.VariantType.new(kind) if kind else None,
                      Gio.DBusCallFlags.NO_AUTO_START, timeout, None, finished)

    def _get_all(self, path, interface, done):
        self.call(path, PROPERTIES, "GetAll", GLib.Variant("(s)", (interface,)), "(a{sv})",
                  lambda answer, _e: done(answer[0] if answer else None))

    def _appeared(self, _bus, _name, owner):
        # both: after a restart of the phone the bus gives out the same names again
        self.run = "%s%s" % ((self.bus.get_guid() or "")[:16], owner)

        run = self.run

        def ask():
            if self.run == run:
                self.call(ROOT, MANAGER, "GetManagedObjects", None, "(a{oa{sa{sv}}})", there)
            return False

        def there(answer, error):
            if error is not None and self.run == run:   # busy with the modem, perhaps: that is no "there is none"
                GLib.timeout_add_seconds(AGAIN_S, ask)
                return
            for path, interfaces in (answer[0] if answer else {}).items():
                self._object(path, interfaces)
            self.looked = True
        ask()

    def _vanished(self, *_):
        self.run, self.looked = "", False
        self._lose()

    def _objects_changed(self, _bus, _sender, _path, _interface, signal, parameters):
        path, what = parameters.unpack()
        if signal == "InterfacesAdded":
            self._object(path, what)
        elif path == self.path:
            if MODEM in what:
                self._lose()
            else:
                for interface in what:
                    self.props.pop(interface, None)
                self.listener.modem_changed()

    def _object(self, path, interfaces):
        if self.path is None and MODEM in interfaces:
            self.path = path
            self.enable_wait = 5
        if path != self.path:
            return
        voice, texts = VOICE in self.props, MESSAGING in self.props
        for interface, properties in interfaces.items():
            self.props.setdefault(interface, {}).update(properties)
        self._read_sim()
        self.listener.modem_changed()
        if VOICE in self.props and not voice:
            self.read_calls()
        if MESSAGING in self.props and not texts:
            self.read_texts()

    def _lose(self):
        self.path = None
        self.props, self.sim = {}, {}
        for call in list(self.calls.values()):
            self._call_gone(call, "error")
        self.listener.modem_changed()

    def _changed(self, _bus, _sender, path, _interface, _signal, parameters):
        interface, properties, gone = parameters.unpack()
        if path == self.path:
            mine = self.props.setdefault(interface, {})
            mine.update(properties)
            for name in gone:
                mine.pop(name, None)
            if interface == MODEM and "Sim" in properties:
                self._read_sim()
            if interface == USSD:
                self.listener.ussd_changed()
            elif interface == MODEM and properties.keys() <= {"SignalQuality"}:
                self.listener.modem_changed(signal_only=True)
            else:
                self.listener.modem_changed()
        elif interface == CALL and path in self.calls:
            call = self.calls[path]
            call.take(properties)
            if call.known:
                self._tell(call)
        elif interface == SMS and "State" in properties and properties["State"] == SMS_RECEIVED:
            self.read_text(path)
        elif interface == SIM and path == self.get(MODEM, "Sim"):
            self.sim.update(properties)

    def get(self, interface, name, default=None):
        return self.props.get(interface, {}).get(name, default)

    # -------------------------------------------------------- the modem --
    @property
    def state(self):
        return self.get(MODEM, "State", FAILED) if self.path else None

    def _read_sim(self):
        path = self.get(MODEM, "Sim", "/")
        if path in ("/", None):
            self.sim = {}
        elif self.sim.get("path") != path:
            self.sim = {"path": path}

            def read(found):
                if self.sim.get("path") == path:
                    self.sim.update(found or {})
                    self.listener.modem_changed()
            self._get_all(path, SIM, read)

    def enable(self):
        """Switch the radio on (NetworkManager does so too when it uses the
        modem; calls and texts must not depend on that). Tried again, ever less
        often, while it fails."""
        if self.enabling or self.state != DISABLED or self.timer:
            return
        self.enabling = True

        def done(_answer, error):
            self.enabling = False
            if error is not None and self.state == DISABLED and not self.timer:
                self.timer = GLib.timeout_add_seconds(self.enable_wait, again)
                self.enable_wait = min(300, self.enable_wait * 2)

        def again():
            self.timer = 0
            self.listener.modem_changed()
            return False
        self.call(self.path, MODEM, "Enable", GLib.Variant("(b)", (True,)), None, done, timeout=60000)

    def operator(self):
        return self.sim.get("OperatorIdentifier") or self.get(GPP, "OperatorCode") or ""

    def emergency_numbers(self):
        return self.sim.get("EmergencyNumbers") or []

    def technology(self):
        value = self.get(MODEM, "AccessTechnologies", 0)
        return next((name for bits, name in TECHNOLOGIES if value & bits), "")

    # ------------------------------------------------------------- calls --
    def read_calls(self):
        for path in self.get(VOICE, "Calls", ()):
            self._call_there(path)

    def _voice(self, _bus, _sender, path, _interface, signal, parameters):
        if path != self.path:
            if self.path is None:
                return
        if signal == "CallAdded":
            self._call_there(parameters.unpack()[0])
        elif signal == "CallDeleted":
            call = self.calls.get(parameters.unpack()[0])
            if call is not None:
                self._call_gone(call, call.reason)

    def _call_there(self, path):
        if path in self.calls:
            return
        call = self.calls[path] = Call(path)

        def read(properties):
            if path not in self.calls:
                return
            if properties is None:
                self._call_gone(call, "error")
                return
            call.take(properties)
            call.known = True
            self._tell(call)
        self._get_all(path, CALL, read)

    def _tell(self, call):
        if call.state == "ended":
            self._call_gone(call, call.reason)
            # ModemManager keeps ended calls until somebody deletes them
            self.call(self.path or ROOT, VOICE, "DeleteCall", GLib.Variant("(o)", (call.path,)))
        else:
            self.listener.call_changed(call)

    def _call_gone(self, call, reason):
        if self.calls.pop(call.path, None) is not None:
            call.state, call.reason = "ended", reason
            if call.known:
                self.listener.call_changed(call)

    def dial(self, number, done):
        """done(path, None) once it is being dialled, or done(None, error)."""
        if self.path is None or VOICE not in self.props:
            GLib.idle_add(lambda: done(None, GLib.Error("no modem")) and False)
            return

        def created(answer, error):
            if error is not None:
                done(None, error)
                return
            path = answer[0]
            self._call_there(path)

            def started(_answer, error):
                done(path, error)
            self.call(path, CALL, "Start", None, None, started, timeout=90000)
        self.call(self.path, VOICE, "CreateCall", GLib.Variant("(a{sv})", ({"number": GLib.Variant("s", number)},)), "(o)",
                  created)

    # ------------------------------------------------------------- texts --
    def read_texts(self):
        """What came while nobody listened."""
        def listed(answer, _error):
            for path in answer[0] if answer else ():
                self.read_text(path)
        self.call(self.path, MESSAGING, "List", None, "(ao)", listed)

    def _text_added(self, _bus, _sender, _path, _interface, _signal, parameters):
        path, received = parameters.unpack()
        if received:
            self.read_text(path)

    def read_text(self, path):
        def read(properties):
            if properties is None:                      # it did not answer: the list is read again
                self.listener.wait_for_room()
            elif properties.get("State") in (SMS_RECEIVING, SMS_RECEIVED):
                self.listener.text_came(Sms(path, properties))
        self._get_all(path, SMS, read)

    def forget_text(self, path, done=None):
        if self.path is None or MESSAGING not in self.props:
            return                          # it is asked for its texts when it is back
        self.call(self.path, MESSAGING, "Delete", GLib.Variant("(o)", (path,)), None, done)

    def send_text(self, number, text, done):
        """done(None) when it is sent, done(error) when not. No delivery report is asked for: kite-modemd passes
        none on, and some operators charge for them."""
        what = {"number": GLib.Variant("s", number), "text": GLib.Variant("s", text)}

        def created(answer, error):
            if error is not None:
                done(error)
                return
            path = answer[0]

            def sent(_answer, error):
                done(error)
                self.forget_text(path)
            self.call(path, SMS, "Send", None, None, sent, timeout=180000)
        if self.path is None or MESSAGING not in self.props:
            done(GLib.Error("no modem"))
            return
        self.call(self.path, MESSAGING, "Create", GLib.Variant("(a{sv})", (what,)), "(o)", created)

    def close(self):
        Gio.bus_unwatch_name(self.watch)
        for link in self.links:
            self.bus.signal_unsubscribe(link)
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0


def problem(modem, flight=False):
    """What stands in the way of calls: ("", "") when nothing does, else (a word
    for the screens, a sentence with what to do)."""
    if flight:
        return "flight", "Aeroplane mode is on. Switch it off to make calls and send texts."
    if modem.path is None:
        return "no-modem", "The phone's modem is not ready. It may still be starting; if this stays, restart the phone."
    state = modem.state
    lock = modem.get(MODEM, "UnlockRequired", 0)
    if state == LOCKED or lock in (LOCK_PIN, LOCK_PUK):
        if lock == LOCK_PUK:
            return "puk", "The SIM card is blocked. It needs the PUK from your operator."
        if lock == LOCK_PIN:
            return "pin", "The SIM card is locked. Enter its PIN to make calls and send texts."
        return "locked", "The SIM card is locked in a way KiteOS cannot open. Ask your operator."
    if state == FAILED:
        why = modem.get(MODEM, "StateFailedReason", 0)
        if why == 2:
            return "no-sim", "There is no SIM card. Put one in, then try again."
        if why == 3:
            return "sim-error", "The SIM card does not answer. Take it out and put it in again."
        return "failed", "The phone's modem does not work right now. Restart the phone."
    if state is not None and state < ENABLED:
        return "starting", "The phone is still connecting to the network. Try again in a moment."
    registration = modem.get(GPP, "RegistrationState", 4)
    if registration == DENIED:
        return "denied", "The network refuses this SIM card. Ask your operator."
    if registration == EMERGENCY_ONLY or modem.get(VOICE, "EmergencyOnly", False):
        return "emergency-only", "Only emergency calls work here."
    if registration in WITH_TEXTS and registration not in WITH_VOICE:
        return "texts-only", "This network carries texts but no calls here. Calls need 2G."
    if registration not in WITH_VOICE:
        return "no-network", "No network here. Calls need 2G coverage; try another place."
    if VOICE not in modem.props:
        return "no-voice", "This modem cannot make calls."
    return "", ""
