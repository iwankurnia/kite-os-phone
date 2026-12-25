"""Settings > SIM and mobile network.

ModemManager says what the modem and the SIM card do (bus.py, modem.py puts it
into words); NetworkManager's "Mobile data" connection is what data on and off,
roaming and the access point are kept in (libnm, as on the Network page). The
switch for data never turns the modem off: calls and texts go on.

While the page is on the screen it hears both services' signals; no timer."""
import kitemobile as km
import kiteui
from gi.repository import GLib, Gtk

from .. import bus, desktop, forms, host, modem

desk = desktop.module("pages.network")
hotspot = desktop.module("hotspot")
NM = desk.NM
CONNECTION = "Mobile data"


class Page(host.PhonePage):
    rows = (("data", "Mobile data", "internet cellular on off 4g lte"),
            ("roaming", "Data while roaming", "abroad foreign cost"),
            ("type", "Network type", "4g 3g 2g lte preferred only"),
            ("operator", "Mobile provider", "operator network search automatic register"),
            ("apn", "Access point (APN)", "apn internet settings mms"),
            ("pin", "Ask for the SIM card's PIN", "lock sim pin"),
            ("change-pin", "Change the SIM card's PIN", "sim pin code"))

    def build(self):
        self.mm = bus.Service(modem.NAME, modem.ROOT)
        self.client, self.handlers = None, []
        self.path, self.modem, self.gpp, self.sim = None, {}, {}, {}
        self.flight = False
        self.queued = self.busy = 0
        self.quiet = self.adding = False

        self.state = km.Row("", "", icon="network-cellular-offline-symbolic")
        self.unlock = km.BigButton("Enter the PIN", self.on_unlock)
        self.unlock.set_no_show_all(True)
        self.data = self.keep("data", km.SwitchRow("Mobile data", "The internet away from Wi-Fi",
                                                   on_change=self.on_data))
        self.roaming = self.keep("roaming", km.SwitchRow("Data while roaming", "Abroad this can cost much more",
                                                         on_change=self.on_roaming))
        self.saving = km.SwitchRow("Save mobile data", "Apps are told that it costs money: updates and backups wait "
                                                       "for Wi-Fi", on_change=self.on_saving)
        self.data_card = km.Card(self.data, self.roaming, self.saving)
        self.type = self.keep("type", km.Row("Network type", value="", on_activate=self.on_type))
        self.operator = self.keep("operator", km.Row("Mobile provider", value="", on_activate=self.on_operator))
        self.apn = self.keep("apn", km.Row("Access point (APN)", value="", on_activate=self.on_apn))
        self.net_words, self.net_card = km.Section("Network"), km.Card(self.type, self.operator, self.apn)
        self.pin = self.keep("pin", km.SwitchRow("Ask for its PIN", "When the phone starts, before the SIM card is used",
                                                 on_change=self.on_pin_lock))
        self.change = self.keep("change-pin", km.Row("Change its PIN", on_activate=self.on_change_pin))
        self.number = km.Row("Number", value="")
        self.sim_words, self.sim_card = km.Section("SIM card"), km.Card(self.pin, self.change, self.number)
        self.calls = host.note("Calls need 2G or 3G coverage: KiteOS cannot make calls over 4G yet.")
        return host.body(km.Card(self.state), self.unlock, self.data_card, self.net_words, self.net_card, self.calls,
                         self.sim_words, self.sim_card)

    # -- listening
    def shown(self):
        self.mm.there(self.on_there)
        self.later(hotspot.flight_mode, self.on_flight)
        if NM is not None:
            NM.Client.new_async(None, self.on_client)

    def hidden(self):
        self.mm.quiet()
        for obj, handler in self.handlers:
            obj.disconnect(handler)
        self.handlers, self.client = [], None
        if self.queued:
            GLib.source_remove(self.queued)
            self.queued = 0

    def on_flight(self, on):
        self.flight = bool(on)
        self.refresh()

    def on_client(self, _source, result):
        try:
            client = NM.Client.new_finish(result)
        except GLib.Error:
            return
        if self.on_screen:
            self.client = client
            for signal in ("connection-added", "connection-removed", "notify::active-connections", "device-added"):
                self.handlers.append((client, client.connect(signal, self.queue)))
            self.refresh()

    def on_there(self, there):
        if not self.on_screen:
            return
        self.path, self.modem, self.gpp, self.sim = None, {}, {}, {}
        if there:
            if not self.mm.links:
                self.mm.listen(self.on_signal)
            self.mm.objects(self.on_objects, modem.ROOT)
        else:
            self.refresh()

    def on_objects(self, objects):
        for path, interfaces in (objects or {}).items():
            if modem.MODEM in interfaces:
                self.path, self.modem = path, interfaces[modem.MODEM]
                self.gpp = interfaces.get(modem.GPP, {})
                self.read_sim()
                break
        self.refresh()

    def read_sim(self):
        path = self.modem.get("Sim", "/")
        if path != "/":
            self.mm.get_all(modem.SIM, self.on_sim, path)

    def on_sim(self, properties):
        self.sim = properties or {}
        self.queue()

    def on_signal(self, path, signal, args):
        if signal in ("InterfacesAdded", "InterfacesRemoved"):
            self.mm.objects(self.on_objects, modem.ROOT)
        elif signal == "PropertiesChanged" and path == self.path:
            {modem.MODEM: self.modem, modem.GPP: self.gpp}.get(args[0], {}).update(args[1])
            if "Sim" in args[1]:
                self.read_sim()
            self.queue()

    def queue(self, *_):
        if not self.queued and self.on_screen:
            self.queued = GLib.timeout_add(80, self.refresh)

    # -- NetworkManager's side
    def connection(self):
        return data_connection(self.client)

    def device(self):
        return next((d for d in self.client.get_devices() if isinstance(d, NM.DeviceModem)), None) \
            if self.client is not None else None

    def active(self):
        return next((a for a in self.client.get_active_connections() if a.get_connection_type() == "gsm"), None) \
            if self.client is not None else None

    # -- showing
    def refresh(self):
        self.queued = 0
        if not self.on_screen:
            return False
        title, words = modem.state(self.modem, self.gpp, self.flight)
        self.state.title.set_text(title)
        self.state.set_subtitle(words)
        km.set_name(self.state, "%s, %s" % (title, words))
        image = self.state.lead.get_children()[0]
        lock = modem.lock_of(self.modem) if self.modem else ""
        why = self.modem.get("StateFailedReason", 0) if self.modem.get("State") == modem.FAILED else 0
        image.set_from_icon_name("auth-sim-locked-symbolic" if lock else "auth-sim-missing-symbolic" if why == 2 else
                                 "airplane-mode-symbolic" if self.flight else modem.signal_icon(self.modem, self.gpp),
                                 Gtk.IconSize.LARGE_TOOLBAR)
        self.unlock.set_text("Enter the PUK" if lock == "puk" else "Enter the PIN")
        host.show(self.unlock, lock in ("pin", "puk") and not self.flight)

        ready = bool(self.modem) and not lock and self.modem.get("State", -1) > modem.DISABLED - 1
        conn = self.connection()
        gsm = conn.get_setting_gsm() if conn is not None else None
        self.quiet = True
        self.data.switch.set_active(conn is not None and conn.get_setting_connection().get_autoconnect())
        self.roaming.switch.set_active(gsm is not None and not gsm.get_home_only())
        self.saving.switch.set_active(conn is None or conn.get_setting_connection().get_metered() != NM.Metered.NO)
        if not self.busy:
            self.pin.switch.set_active(bool(self.gpp.get("EnabledFacilityLocks", 0) & modem.SIM_LOCK))
        self.quiet = False
        active = self.active()
        self.data.set_subtitle("In use now" if active is not None and active.get_state() == NM.ActiveConnectionState.ACTIVATED
                               else "The internet away from Wi-Fi")
        for part in (self.data_card, self.net_words, self.net_card, self.calls):
            host.show(part, ready)                  # without an open SIM card there is nothing to set
        self.data_card.set_sensitive(self.client is not None)
        self.roaming.set_sensitive(conn is not None)
        self.saving.set_sensitive(conn is not None)
        self.type.set_value(modem.modes_words(*(self.modem.get("CurrentModes") or (0, 0))))
        self.operator.set_value(self.gpp.get("OperatorName") or "Automatic")
        apn = (gsm.get_apn() if gsm is not None else None) or "Automatic"
        self.apn.set_value(apn)
        self.apn.set_sensitive(conn is not None)
        numbers = self.modem.get("OwnNumbers") or []
        if numbers:
            self.number.set_value(numbers[0])
        for part in (self.sim_words, self.sim_card):
            host.show(part, ready)
        host.show(self.number, ready and bool(numbers))
        return False

    # -- data
    def save(self, conn, change, then=None):
        """CHANGE(settings) and store the connection, its secret kept."""
        def store(*_):
            change(conn)

            def saved(which, result, _data):
                try:
                    which.commit_changes_finish(result)
                except GLib.Error as e:
                    self.snack("Not saved: %s." % bus.reason(e))
                else:
                    if then:
                        then()
                self.queue()
            conn.commit_changes_async(True, None, saved, None)

        def secrets(which, result, _data):
            try:
                found = which.get_secrets_finish(result)
                if found is not None:
                    which.update_secrets("gsm", found)
            except GLib.Error:
                pass                            # none are stored
            store()
        conn.get_secrets_async("gsm", None, secrets, None)

    def on_data(self, on):
        if self.quiet or self.client is None:
            return
        conn = self.connection()
        if conn is None:
            if on and not self.adding:          # tapped again while the first one is being made: one is enough
                self.adding = True
                self.first_time()
            return

        def then():
            active = self.active()
            if on and self.device() is not None:
                self.client.activate_connection_async(conn, self.device(), None, None, self.on_activated, None)
            elif not on and active is not None:
                self.client.deactivate_connection_async(active, None, None, None)
        self.save(conn, lambda c: c.get_setting_connection().set_property("autoconnect", on), then)

    def first_time(self):
        """The connection does not exist before data is switched on."""
        code = self.sim.get("OperatorIdentifier") or self.gpp.get("OperatorCode")
        kiteui.run_async(lambda: modem.read_apns(code), self.add_connection, lambda _e: self.add_connection([]))

    def add_connection(self, found):
        device = self.device()
        if device is None:
            self.adding = False
            self.snack("The network service does not see the modem yet. Try again in a moment.")
            self.queue()
            return
        conn = NM.SimpleConnection.new()
        base = NM.SettingConnection.new()
        base.set_property("id", CONNECTION)
        base.set_property("type", "gsm")
        base.set_property("uuid", NM.utils_uuid_generate())
        base.set_property("autoconnect", True)
        base.set_property("metered", NM.Metered.YES)
        gsm = NM.SettingGsm.new()
        gsm.set_property("home-only", True)
        if found:
            self.put_apn(gsm, found[0])
        else:
            gsm.set_property("auto-config", True)
        conn.add_setting(base)
        conn.add_setting(gsm)
        self.client.add_and_activate_connection_async(conn, device, None, None, self.on_added, None)

    @staticmethod
    def put_apn(gsm, apn):
        gsm.set_property("auto-config", False)
        gsm.set_property("apn", apn["apn"])
        gsm.set_property("username", apn.get("user") or None)
        gsm.set_property("password", apn.get("password") or None)

    def on_added(self, client, result, _data):
        self.adding = False
        try:
            client.add_and_activate_connection_finish(result)
        except GLib.Error as e:
            self.snack("Mobile data did not start: %s." % bus.reason(e))
        self.queue()

    def on_activated(self, client, result, _data):
        try:
            client.activate_connection_finish(result)
        except GLib.Error as e:
            self.snack("Mobile data did not start: %s." % bus.reason(e))
        self.queue()

    def on_roaming(self, on):
        conn = self.connection()
        if not self.quiet and conn is not None:
            self.save(conn, lambda c: c.get_setting_gsm().set_property("home-only", not on))

    def on_saving(self, on):
        conn = self.connection()
        if not self.quiet and conn is not None:
            self.save(conn, lambda c: c.get_setting_connection().set_property(
                "metered", NM.Metered.YES if on else NM.Metered.NO))

    # -- the network
    def on_type(self):
        choices = modem.mode_choices(self.modem.get("SupportedModes"))
        now = "%d %d" % tuple(self.modem.get("CurrentModes") or (0, 0))
        if len(choices) < 2:
            self.snack("The modem offers one network type only.")
            return

        def pick(key):
            allowed, preferred = (int(v) for v in key.split())
            self.type.set_value("…")
            self.mm.call("SetCurrentModes", GLib.Variant("((uu))", ((allowed, preferred),)),
                         lambda _a, e: self.after(e, "The network type"), self.path, modem.MODEM, 60000)
        km.choose(self.window, "Network type", choices, now, pick)

    def after(self, error, what):
        if error is not None:
            self.snack("%s could not be changed: %s." % (what, bus.reason(error)))
        self.queue()

    def on_operator(self):
        self.push(Operators(self))

    def on_apn(self):
        self.push(AccessPoints(self))

    # -- the SIM card's codes
    def sim_call(self, method, args, done):
        self.busy += 1

        def finished(_answer, error):
            self.busy -= 1
            self.mm.objects(self.on_objects, modem.ROOT)
            done(error)
        self.mm.call(method, args, finished, self.modem.get("Sim", "/"), modem.SIM, 30000)

    def code_form(self, title, fields, button, lock="pin", text=""):
        """FIELDS: [(key, words, "PIN" or "PUK")] -> values or None."""
        form = forms.Form(self.window, title, " ".join(
            t for t in (text, modem.tries_words(modem.tries(self.modem, lock), lock)) if t), ok=button)
        for key, words, _what in fields:
            form.entry(key, words, purpose="pin").set_visibility(False)

        def check(values):
            for key, _words, what in fields:
                if not values[key]:
                    return "Type the %s." % what
                wrong = modem.check_pin(values[key], what)
                if wrong:
                    return wrong
            if "again" in values and values["again"] != values["new"]:
                return "The two new PINs are not the same."
            return ""
        form.check = check
        return form.ask()

    def on_unlock(self):
        if modem.lock_of(self.modem) == "puk":
            values = self.code_form("Unblock the SIM card", (("puk", "PUK, 8 digits", "PUK"), ("new", "A new PIN", "PIN"),
                                                             ("again", "The new PIN again", "PIN")), "Unblock", "puk")
            if values:
                self.sim_call("SendPuk", GLib.Variant("(ss)", (values["puk"], values["new"])),
                              lambda e: self.told(e, "SIM card unblocked", "PUK"))
            return
        values = self.code_form("Unlock the SIM card", (("pin", "The SIM card's PIN", "PIN"),), "Unlock",
                                text="It came with the card.")
        if values:
            self.sim_call("SendPin", GLib.Variant("(s)", (values["pin"],)),
                          lambda e: self.told(e, "SIM card unlocked", "PIN"))

    def told(self, error, good, what):
        if error is None:
            self.snack(good)
        else:
            text = getattr(error, "message", "")
            self.snack("That %s was not right." % what if "ncorrect" in text or "SimPuk" in text else
                       "The SIM card did not take it: %s." % bus.reason(error))

    def on_pin_lock(self, on):
        if self.quiet:
            return
        values = self.code_form("Ask for the PIN" if on else "Do not ask for the PIN",
                                (("pin", "The SIM card's PIN", "PIN"),), "Turn on" if on else "Turn off")
        if values is None:
            self.queue()
            return
        self.sim_call("EnablePin", GLib.Variant("(sb)", (values["pin"], on)),
                      lambda e: self.told(e, "The phone asks for it at the next start" if on else
                                          "The SIM card opens without a PIN now", "PIN"))

    def on_change_pin(self):
        if not self.gpp.get("EnabledFacilityLocks", 0) & modem.SIM_LOCK:
            km.message(self.window, "Turn the PIN on first",
                       "A SIM card changes its PIN only while it asks for one: turn on “Ask for its PIN”.")
            return
        values = self.code_form("Change the SIM card's PIN", (("pin", "The PIN now", "PIN"), ("new", "The new PIN", "PIN"),
                                                              ("again", "The new PIN again", "PIN")), "Change")
        if values:
            self.sim_call("ChangePin", GLib.Variant("(ss)", (values["pin"], values["new"])),
                          lambda e: self.told(e, "The PIN is changed", "PIN"))


def data_connection(client):
    """NetworkManager's connection for mobile data: KiteOS's own, else the first there is."""
    if client is None:
        return None
    found = [c for c in client.get_connections() if c.get_connection_type() in ("gsm", "cdma")]
    return next((c for c in found if c.get_id() == CONNECTION), found[0] if found else None)


class Operators(host.PhonePage):
    """Which provider's network: automatic, or one that was found."""
    id, title = "mobile/operator", "Mobile provider"

    def __init__(self, parent):
        super().__init__(parent.window)
        self.parent_page, self.found = parent, None

    def build(self):
        self.auto = km.Row("Automatic", "Your provider's own network, abroad one of its partners",
                           on_activate=lambda: self.register(""), chevron=False)
        self.list = km.Card()
        self.look = km.BigButton("Search for networks", self.search, kind="plain")
        self.words = host.note("Searching takes up to two minutes. Mobile data stops meanwhile.")
        return host.body(km.Card(self.auto), self.list, self.look, self.words)

    def shown(self):
        self.fill()

    def fill(self):
        self.list.clear()
        for network in self.found or ():
            status = network.get("status", 0)
            words = {2: "In use", 3: "Does not let you in"}.get(status, "")
            row = km.Row(network.get("operator-long") or network.get("operator-code", ""), words,
                         control=host.tick() if status == 2 else None,
                         chevron=False, on_activate=lambda c=network.get("operator-code", ""): self.register(c))
            row.set_sensitive(status != 3)
            self.list.add_row(row)
        if self.found is not None and not self.found:
            self.list.add_row(km.Row("No networks found", "Try another place, or closer to a window"))
        host.show(self.list, self.found is not None)

    def search(self):
        self.look.set_sensitive(False)
        self.look.set_text("Searching…")
        page = self.parent_page
        page.mm.call("Scan", None, self.searched, page.path, modem.GPP, 180000)

    def searched(self, answer, error):
        if self.window is None or not self.look.get_realized():
            return
        self.look.set_sensitive(True)
        self.look.set_text("Search again")
        if error is not None:
            self.snack("The search did not work: %s." % bus.reason(error))
            return
        self.found = answer
        self.fill()

    def register(self, code):
        page = self.parent_page
        self.snack("Connecting…")

        def done(_answer, error):
            self.snack("This network did not let the phone in: %s." % bus.reason(error) if error else
                       "Connected")
            if error is None and self.found and self.look.get_realized():
                for network in self.found:
                    if network.get("status") != 3:
                        network["status"] = 2 if network.get("operator-code") == code else 1
                self.fill()
        page.mm.call("Register", GLib.Variant("(s)", (code,)), done, page.path, modem.GPP, 120000)


class AccessPoints(host.PhonePage):
    """The provider's access points, one's own, or automatic."""
    id, title = "mobile/apn", "Access point (APN)"

    def __init__(self, parent):
        super().__init__(parent.window)
        self.parent_page = parent

    def build(self):
        self.list = km.Card()
        own = km.Card(km.Row("Type one in", "Your provider gives you its name, and sometimes a user name and password",
                             icon="list-add-symbolic", on_activate=self.own))
        return host.body(self.list, own, host.note("Change this only when mobile data does not work, or your provider "
                                                   "asks for it."))

    def shown(self):
        page = self.parent_page
        code = page.sim.get("OperatorIdentifier") or page.gpp.get("OperatorCode")
        self.later(lambda: modem.read_apns(code), self.found_apns)

    def found_apns(self, found):
        """The page before this one has let go of its client by now, so this one asks for its own, without waiting."""
        def got(_source, result):
            try:
                self.client = NM.Client.new_finish(result)
            except GLib.Error as e:
                if self.on_screen:
                    self.host.set_state("failed", "The network service does not answer", bus.reason(e),
                                        button=("Try again", self.host.again))
                return
            if self.on_screen:
                self.fill(found)
        NM.Client.new_async(None, got)

    def fill(self, found):
        conn = self.conn = data_connection(self.client)
        gsm = conn.get_setting_gsm() if conn is not None else None
        now = gsm.get_apn() if gsm is not None and not gsm.get_auto_config() else None
        self.list.clear()
        self.add("Automatic", "KiteOS finds it by your SIM card", now is None, {"apn": None})
        for apn in found:
            self.add(apn["name"] or apn["apn"], apn["apn"], now == apn["apn"], apn)
        if now and now not in [a["apn"] for a in found]:
            self.add(now, "Typed in by you", True, None)
        self.list.show_all()

    def add(self, title, words, chosen, apn):
        row = km.Row(title, words, control=host.tick(chosen), chevron=False, on_activate=(lambda: self.use(apn)) if apn else None)
        km.set_name(row, title + (", chosen" if chosen else ""))
        self.list.add_row(row)

    def use(self, apn):
        def change(conn):
            gsm = conn.get_setting_gsm()
            if apn["apn"] is None:
                for name in ("apn", "username", "password"):
                    gsm.set_property(name, None)
                gsm.set_property("auto-config", True)
            else:
                Page.put_apn(gsm, apn)

        def then():
            self.snack("Mobile data connects again with it")
            page = self.parent_page
            device = next((d for d in self.client.get_devices() if isinstance(d, NM.DeviceModem)), None)
            if device is not None and self.conn.get_setting_connection().get_autoconnect():
                self.client.activate_connection_async(self.conn, device, None, None, None, None)
            page.queue()
            self.shown()
        if self.conn is not None:
            Page.save(self, self.conn, change, then)

    def queue(self, *_):
        """Page.save tells of a change with it."""

    def own(self):
        form = forms.Form(self.window, "Your own access point", ok="Use it")
        form.entry("apn", "Access point's name", purpose="url", placeholder="internet")
        form.entry("user", "User name (often empty)")
        form.entry("password", "Password (often empty)", password=True)
        form.check = modem.check_apn
        values = form.ask()
        if values:
            self.use({"apn": values["apn"].strip(), "user": values["user"].strip(), "password": values["password"]})
