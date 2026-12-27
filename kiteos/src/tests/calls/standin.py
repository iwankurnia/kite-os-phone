#!/usr/bin/python3
"""A phone without a phone: ModemManager, NetworkManager's switch and
iio-sensor-proxy on one bus (in place of the system's), and what the desktop has
of notifications, vibration and power on the other. Only what KiteOS's calls,
texts and alarms use, with ModemManager's names, types and habits: calls and
texts are objects outside its object manager, ended calls stay until somebody
deletes them, a dialled call is an object before it is started.

It never dials anything, and the emergency numbers of the real world are refused
with a shout: a test that reaches for one is a broken test.

    standin.py system|session       serve on that bus until it closes
org.kiteos.StandIn (/org/kiteos/StandIn): Do(s what, a{sv}) and Seen() -> s (JSON)"""
import json
import os
import sys
import time

from gi.repository import Gio, GLib

MM = "org.freedesktop.ModemManager1"
ROOT = "/org/freedesktop/ModemManager1"
MODEM = ROOT + "/Modem/0"
REAL = {"112", "110", "113", "115", "118", "119", "911", "999", "000", "111", "108", "117"}
PROPERTIES = "org.freedesktop.DBus.Properties"
LOGIND = "org.freedesktop.login1.Manager"

MM_XML = """<node>
<interface name="org.freedesktop.DBus.ObjectManager">
 <method name="GetManagedObjects"><arg type="a{oa{sa{sv}}}" direction="out"/></method>
 <signal name="InterfacesAdded"><arg type="o"/><arg type="a{sa{sv}}"/></signal>
 <signal name="InterfacesRemoved"><arg type="o"/><arg type="as"/></signal>
</interface>
<interface name="org.freedesktop.ModemManager1.Modem">
 <method name="Enable"><arg type="b" direction="in"/></method>
 <property name="State" type="i" access="read"/><property name="StateFailedReason" type="u" access="read"/>
 <property name="UnlockRequired" type="u" access="read"/><property name="UnlockRetries" type="a{uu}" access="read"/>
 <property name="Sim" type="o" access="read"/><property name="SignalQuality" type="(ub)" access="read"/>
 <property name="AccessTechnologies" type="u" access="read"/><property name="EquipmentIdentifier" type="s" access="read"/>
</interface>
<interface name="org.freedesktop.ModemManager1.Modem.Modem3gpp">
 <property name="RegistrationState" type="u" access="read"/><property name="OperatorCode" type="s" access="read"/>
 <property name="OperatorName" type="s" access="read"/>
</interface>
<interface name="org.freedesktop.ModemManager1.Modem.Modem3gpp.Ussd">
 <method name="Initiate"><arg type="s" direction="in"/><arg type="s" direction="out"/></method>
 <method name="Respond"><arg type="s" direction="in"/><arg type="s" direction="out"/></method>
 <method name="Cancel"/><property name="State" type="u" access="read"/>
</interface>
<interface name="org.freedesktop.ModemManager1.Modem.Voice">
 <method name="CreateCall"><arg type="a{sv}" direction="in"/><arg type="o" direction="out"/></method>
 <method name="DeleteCall"><arg type="o" direction="in"/></method><method name="HoldAndAccept"/>
 <method name="HangupAndAccept"/><method name="HangupAll"/>
 <signal name="CallAdded"><arg type="o"/></signal><signal name="CallDeleted"><arg type="o"/></signal>
 <property name="Calls" type="ao" access="read"/><property name="EmergencyOnly" type="b" access="read"/>
</interface>
<interface name="org.freedesktop.ModemManager1.Modem.Messaging">
 <method name="List"><arg type="ao" direction="out"/></method><method name="Delete"><arg type="o" direction="in"/></method>
 <method name="Create"><arg type="a{sv}" direction="in"/><arg type="o" direction="out"/></method>
 <signal name="Added"><arg type="o"/><arg type="b"/></signal><signal name="Deleted"><arg type="o"/></signal>
 <property name="Messages" type="ao" access="read"/>
</interface>
<interface name="org.freedesktop.ModemManager1.Call">
 <method name="Start"/><method name="Accept"/><method name="Hangup"/>
 <method name="SendDtmf"><arg type="s" direction="in"/></method>
 <property name="State" type="i" access="read"/><property name="StateReason" type="i" access="read"/>
 <property name="Direction" type="i" access="read"/><property name="Number" type="s" access="read"/>
</interface>
<interface name="org.freedesktop.ModemManager1.Sms">
 <method name="Send"/>
 <property name="State" type="u" access="read"/><property name="PduType" type="u" access="read"/>
 <property name="Number" type="s" access="read"/><property name="Text" type="s" access="read"/>
 <property name="Timestamp" type="s" access="read"/><property name="Data" type="ay" access="read"/><property name="DeliveryState" type="u" access="read"/>
</interface>
<interface name="org.freedesktop.ModemManager1.Sim">
 <method name="SendPin"><arg type="s" direction="in"/></method>
 <method name="SendPuk"><arg type="s" direction="in"/><arg type="s" direction="in"/></method>
 <property name="OperatorIdentifier" type="s" access="read"/><property name="OperatorName" type="s" access="read"/>
 <property name="EmergencyNumbers" type="as" access="read"/>
</interface>
<interface name="net.hadess.SensorProxy">
 <method name="ClaimProximity"/><method name="ReleaseProximity"/><method name="ClaimAccelerometer"/><method name="ReleaseAccelerometer"/>
 <property name="HasProximity" type="b" access="read"/><property name="ProximityNear" type="b" access="read"/>
 <property name="AccelerometerTilt" type="s" access="read"/>
</interface>
<interface name="org.freedesktop.NetworkManager"><property name="WwanEnabled" type="b" access="readwrite"/></interface>
<interface name="org.freedesktop.login1.Manager"><method name="Inhibit"><arg type="s" direction="in"/><arg type="s" direction="in"/>
 <arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="h" direction="out"/></method>
 <method name="ListInhibitors"><arg type="a(ssssuu)" direction="out"/></method><method name="CanSuspend"><arg type="s" direction="out"/></method>
 <method name="Suspend"><arg type="b" direction="in"/></method><signal name="PrepareForSleep"><arg type="b"/></signal>
 <property name="BlockInhibited" type="s" access="read"/><property name="InhibitDelayMaxUSec" type="t" access="read"/></interface>
<interface name="org.freedesktop.UPower"><property name="OnBattery" type="b" access="read"/><property name="LidIsClosed" type="b" access="read"/></interface>
<interface name="org.freedesktop.systemd1.Manager"><method name="ListUnitsByPatterns"><arg type="as" direction="in"/><arg type="as" direction="in"/>
 <arg type="a(ssssssouso)" direction="out"/></method></interface>
<interface name="org.freedesktop.systemd1.Timer"><property name="NextElapseUSecRealtime" type="t" access="read"/></interface>
<interface name="org.freedesktop.Notifications">
 <method name="Notify"><arg type="s" direction="in"/><arg type="u" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="in"/>
  <arg type="s" direction="in"/><arg type="as" direction="in"/><arg type="a{sv}" direction="in"/><arg type="i" direction="in"/><arg type="u" direction="out"/></method>
 <method name="CloseNotification"><arg type="u" direction="in"/></method>
 <method name="GetCapabilities"><arg type="as" direction="out"/></method>
 <signal name="ActionInvoked"><arg type="u"/><arg type="s"/></signal><signal name="NotificationReplied"><arg type="u"/><arg type="s"/></signal>
</interface>
<interface name="org.sigxcpu.Feedback">
 <method name="TriggerFeedback"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="a{sv}" direction="in"/>
  <arg type="i" direction="in"/><arg type="u" direction="out"/></method><method name="EndFeedback"><arg type="u" direction="in"/></method>
</interface>
<interface name="org.kiteos.Power1">
 <method name="KeepScreenOn"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="u" direction="out"/></method>
 <method name="StayAwake"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="u" direction="out"/></method>
 <method name="Release"><arg type="u" direction="in"/></method>
</interface>
<interface name="org.kiteos.StandIn">
 <method name="Do"><arg type="s" direction="in"/><arg type="a{sv}" direction="in"/><arg type="s" direction="out"/></method>
 <method name="Seen"><arg type="s" direction="out"/></method>
</interface></node>"""
NODE = Gio.DBusNodeInfo.new_for_xml(MM_XML)
TYPES = {(i.name, p.name): p.signature for i in NODE.interfaces for p in i.properties}
MODEM_PARTS = [MM + ".Modem", MM + ".Modem.Modem3gpp", MM + ".Modem.Modem3gpp.Ussd", MM + ".Modem.Voice", MM + ".Modem.Messaging"]


class Thing:
    """An object on the bus with its properties and what its methods do."""

    def __init__(self, world, path, interfaces, properties):
        self.world, self.path, self.interfaces, self.properties = world, path, interfaces, properties
        self.ids = [world.bus.register_object(path, NODE.lookup_interface(i), world.called, world.asked, world.told) for i in interfaces]
        world.things[path] = self

    def value(self, interface, name):
        return GLib.Variant(TYPES[(interface, name)], self.properties[interface][name])

    def all(self):
        return {i: {n: self.value(i, n) for n in self.properties.get(i, {})} for i in self.interfaces}

    def set(self, interface, **values):
        self.properties.setdefault(interface, {}).update(values)
        self.world.bus.emit_signal(None, self.path, PROPERTIES, "PropertiesChanged", GLib.Variant(
            "(sa{sv}as)", (interface, {n: self.value(interface, n) for n in values}, [])))

    def gone(self):
        for one in self.ids:
            self.world.bus.unregister_object(one)
        self.world.things.pop(self.path, None)


class World:
    def __init__(self, bus):
        self.bus, self.things, self.log = bus, {}, []
        self.count = 0
        self.rules = {"texts": "ok", "hold": True, "dial": "answer later", "pin": "1234", "puk": "12345678", "enable": "ok"}
        Thing(self, "/org/kiteos/StandIn", ["org.kiteos.StandIn"], {})

    def note(self, what, **more):
        self.log.append(dict(more, what=what))
        if os.environ.get("KITE_STANDIN_LOG"):              # for tests/mobile/does.py
            with open(os.environ["KITE_STANDIN_LOG"], "a", encoding="utf-8") as f:
                f.write("%s %s\n" % (what, " ".join(str(v) for v in more.values())))

    def asked(self, _bus, _sender, path, interface, name):
        return self.things[path].value(interface, name)

    def told(self, _bus, _sender, path, interface, name, value):
        self.note("set", name=name)
        getattr(self, "set_" + name)(value.unpack())
        return True

    def called(self, _bus, sender, path, interface, method, parameters, invocation):
        try:
            answer = getattr(self, "%s_%s" % (interface.rsplit(".", 1)[-1], method))(path, *parameters.unpack(), invocation=invocation)
        except Trouble as e:
            invocation.return_dbus_error(e.name, str(e))
            return
        if answer is not invocation:
            invocation.return_value(answer)

    def StandIn_Do(self, _path, what, more, invocation):
        return GLib.Variant("(s)", (json.dumps(getattr(self, "do_" + what)(**more)),))

    def do_rule(self, name, value):
        self.rules[name] = value

    def StandIn_Seen(self, _path, invocation):
        return GLib.Variant("(s)", (json.dumps(self.log),))


class Trouble(Exception):
    def __init__(self, name, text="no"):
        super().__init__(text)
        self.name = name


class System(World):
    NAMES = (MM, "net.hadess.SensorProxy", "org.freedesktop.NetworkManager", "org.freedesktop.login1", "org.freedesktop.UPower")

    def __init__(self, bus):
        super().__init__(bus)
        self.texts, self.calls = [], []
        Thing(self, ROOT, ["org.freedesktop.DBus.ObjectManager"], {})
        self.sim = Thing(self, ROOT + "/SIM/0", [MM + ".Sim"], {MM + ".Sim": {
            "OperatorIdentifier": "51010", "OperatorName": "Kite Mobile", "EmergencyNumbers": []}})
        self.sensors = Thing(self, "/net/hadess/SensorProxy", ["net.hadess.SensorProxy"], {"net.hadess.SensorProxy": {
            "HasProximity": True, "ProximityNear": False, "AccelerometerTilt": "face-up"}})
        self.nm = Thing(self, "/org/freedesktop/NetworkManager", ["org.freedesktop.NetworkManager"],
                        {"org.freedesktop.NetworkManager": {"WwanEnabled": True}})
        self.blocks = {}                        # who asked logind to wait: number -> (what, who, why, mode, uid, pid)
        self.asleep = False
        self.logind = Thing(self, "/org/freedesktop/login1", ["org.freedesktop.login1.Manager"], {LOGIND: {
            "BlockInhibited": "", "InhibitDelayMaxUSec": 5000000}})
        self.power = Thing(self, "/org/freedesktop/UPower", ["org.freedesktop.UPower"], {"org.freedesktop.UPower": {
            "OnBattery": True, "LidIsClosed": False}})
        self.modem = None
        self.do_modem()

    def do_modem(self, state=8, lock=1, voice=True, registered=1, technology=1 << 14, reason=0):
        """The modem appears (again) in STATE; without VOICE as a locked one is."""
        if self.modem is not None:
            self.do_no_modem()
        on = state >= 6
        parts = MODEM_PARTS if voice else MODEM_PARTS[:2]
        self.modem = Thing(self, MODEM, parts, {
            MM + ".Modem": {"State": state, "StateFailedReason": reason, "UnlockRequired": lock, "UnlockRetries": {2: 3, 4: 10},
                            "Sim": "/" if reason == 2 else self.sim.path, "SignalQuality": (70, True), "AccessTechnologies": technology,
                            "EquipmentIdentifier": "000000000000000"},
            MM + ".Modem.Modem3gpp": {"RegistrationState": registered if on else 0, "OperatorCode": "51010" if on else "",
                                      "OperatorName": "Kite Mobile" if on else ""},
            MM + ".Modem.Modem3gpp.Ussd": {"State": 1},
            MM + ".Modem.Voice": {"Calls": list(self.calls), "EmergencyOnly": False},
            MM + ".Modem.Messaging": {"Messages": list(self.texts)}})
        self.bus.emit_signal(None, ROOT, "org.freedesktop.DBus.ObjectManager", "InterfacesAdded",
                             GLib.Variant("(oa{sa{sv}})", (MODEM, self.modem.all())))

    def do_no_modem(self):
        if self.modem is None:
            return
        parts = self.modem.interfaces
        for path in list(self.calls):
            self.calls.remove(path)
            self.things[path].gone()
        self.modem.gone()
        self.modem = None
        self.bus.emit_signal(None, ROOT, "org.freedesktop.DBus.ObjectManager", "InterfacesRemoved", GLib.Variant("(oas)", (MODEM, parts)))

    def do_state_of_modem(self, state):
        was = self.modem.properties[MM + ".Modem"]["State"]
        self.modem.set(MM + ".Modem", State=state)
        self.bus.emit_signal(None, MODEM, MM + ".Modem", "StateChanged", GLib.Variant("(iiu)", (was, state, 1)))

    def do_set(self, interface, name, value):
        self.modem.set(MM + "." + interface, **{name: value})

    def do_network(self, on):
        self.modem.set(MM + ".Modem.Modem3gpp", RegistrationState=1 if on else 0)

    def do_wwan(self, on):
        self.nm.set("org.freedesktop.NetworkManager", WwanEnabled=on)

    def set_WwanEnabled(self, on):
        """NetworkManager switches the radio; the modem needs a moment."""
        def later():
            self.do_wwan(on)
            self.do_modem()
            return False
        GLib.timeout_add(300, later)

    def do_near(self, near):
        self.sensors.set("net.hadess.SensorProxy", ProximityNear=near)

    def do_tilt(self, tilt):
        self.sensors.set("net.hadess.SensorProxy", AccelerometerTilt=tilt)

    # -- calls
    def _call(self, number, incoming, state):
        self.count += 1
        path = ROOT + "/Call/%d" % self.count
        Thing(self, path, [MM + ".Call"], {MM + ".Call": {"State": state, "StateReason": 2 if incoming else 0,
                                                         "Direction": 1 if incoming else 2, "Number": number}})
        self.calls.append(path)
        self.modem.properties[MM + ".Modem.Voice"]["Calls"] = list(self.calls)
        self.bus.emit_signal(None, MODEM, MM + ".Modem.Voice", "CallAdded", GLib.Variant("(o)", (path,)))
        return path

    def _state(self, path, state, reason=0):
        was = self._states().get(path, 0)
        self.things[path].set(MM + ".Call", State=state, StateReason=reason)
        self.bus.emit_signal(None, path, MM + ".Call", "StateChanged", GLib.Variant("(iiu)", (was, state, reason)))     # as ModemManager says it, too

    def _states(self):
        return {p: self.things[p].properties[MM + ".Call"]["State"] for p in self.calls}

    def do_ring(self, number="+6281200004417", late=0):
        """Somebody calls. LATE: ms until the number is known."""
        busy = any(s in (1, 2, 4, 5) for s in self._states().values())
        path = self._call("" if late else number, True, 6 if busy else 3)
        if late:
            GLib.timeout_add(late, lambda: self.things[path].set(MM + ".Call", Number=number) and False)
        return path

    def do_hang_up(self, path="", reason=4):
        """The other side ends it."""
        for one in [path] if path else [p for p, s in self._states().items() if s != 7]:
            self._state(one, 7, reason)

    def do_state(self, path, state):
        self._state(path, state)

    def do_pick_up(self):
        for path, state in self._states().items():
            if state in (1, 2):
                self._state(path, 4, 3)

    def Voice_CreateCall(self, _path, what, invocation):
        number = what["number"]
        if number in REAL:
            print("STAND-IN: A TEST DIALS %s" % number, file=sys.stderr, flush=True)
            self.note("real emergency number", number=number)
            raise Trouble(MM + ".Error.Core.Unauthorized", "never in a test")
        self.note("dial", number=number)
        return GLib.Variant("(o)", (self._call(number, False, 0),))

    def Voice_DeleteCall(self, _path, call, invocation):
        if call in self.calls:
            self.calls.remove(call)
            self.modem.properties[MM + ".Modem.Voice"]["Calls"] = list(self.calls)
            self.things[call].gone()
            self.bus.emit_signal(None, MODEM, MM + ".Modem.Voice", "CallDeleted", GLib.Variant("(o)", (call,)))

    def Voice_HoldAndAccept(self, _path, invocation):
        self.note("hold and accept")
        if not self.rules["hold"]:
            raise Trouble(MM + ".Error.Core.Unsupported")
        states = self._states()
        for path, state in states.items():
            if state == 4:
                self._state(path, 5)
        taken = next((p for p, s in states.items() if s == 6), None) or next((p for p, s in states.items() if s == 5), None)
        if taken:
            self._state(taken, 4, 3)

    def Voice_HangupAndAccept(self, _path, invocation):
        self.note("hang up and accept")
        if not self.rules["hold"]:
            raise Trouble(MM + ".Error.Core.Unsupported")
        states = self._states()
        for path, state in states.items():
            if state in (1, 2, 4):
                self._state(path, 7, 4)
        for path, state in states.items():
            if state == 6:
                self._state(path, 4, 3)

    def Voice_HangupAll(self, _path, invocation):
        self.note("hang up all")
        self.do_hang_up()

    def Call_Start(self, path, invocation):
        rule = self.rules["dial"]
        if rule == "refuse":
            self._state(path, 7, 6)
            raise Trouble(MM + ".Error.Connection.NoCarrier")
        if rule == "busy":
            self._state(path, 1, 1)
            GLib.timeout_add(150, lambda: self._state(path, 7, 5) and False)
            return
        self._state(path, 1, 1)
        GLib.timeout_add(80, lambda: self._states().get(path) == 1 and self._state(path, 2) and False)

    def Call_Accept(self, path, invocation):
        self.note("accept", path=path)
        if self._states().get(path) not in (3, 6):
            raise Trouble(MM + ".Error.Core.WrongState")
        if self.rules.get("accept") == "fail":
            raise Trouble(MM + ".Error.Core.Failed")
        self._state(path, 4, 3)

    def Call_Hangup(self, path, invocation):
        self.note("hang up", path=path)
        self._state(path, 7, 4)

    def Call_SendDtmf(self, path, tone, invocation):
        self.note("tone", tone=tone)

    # -- texts
    def do_text(self, number="+6281200004417", text="Hello", kind=1, state=3, quiet=False, data="", ago=0):
        """A text arrives, sent AGO seconds ago. QUIET: without a signal, as one from before. DATA: what came is no text."""
        self.count += 1
        path = ROOT + "/SMS/%d" % self.count
        Thing(self, path, [MM + ".Sms"], {MM + ".Sms": {"State": state, "PduType": kind, "Number": number, "Text": text, "DeliveryState": 0,
                                                       "Data": data.encode(),
                                                       "Timestamp": time.strftime("%Y-%m-%dT%H:%M:%S+07", time.gmtime(time.time() + 7 * 3600 - ago))}})
        self.texts.append(path)
        if not quiet:
            self.bus.emit_signal(None, MODEM, MM + ".Modem.Messaging", "Added", GLib.Variant("(ob)", (path, True)))
        return path

    def do_rest(self, path, text):
        """The missing parts of a long text."""
        self.things[path].set(MM + ".Sms", Text=text, State=3)

    def do_kept(self):
        return self.texts

    def Messaging_List(self, _path, invocation):
        return GLib.Variant("(ao)", (self.texts,))

    def Messaging_Delete(self, _path, text, invocation):
        if self.rules.get("delete") == "fail":
            raise Trouble(MM + ".Error.Core.Failed")
        self.note("forget text", path=text)
        if text in self.texts:
            self.texts.remove(text)
            self.things[text].gone()

    def Messaging_Create(self, _path, what, invocation):
        self.count += 1
        path = ROOT + "/SMS/%d" % self.count
        Thing(self, path, [MM + ".Sms"], {MM + ".Sms": {"State": 1, "PduType": 2, "Number": what["number"], "Text": what["text"],
                                                       "Data": b"", "Timestamp": "", "DeliveryState": 0}})
        self.texts.append(path)
        return GLib.Variant("(o)", (path,))

    def Sms_Send(self, path, invocation):
        words = self.things[path].properties[MM + ".Sms"]
        self.note("send", number=words["Number"], text=words["Text"], rule=self.rules["texts"])
        if self.rules["texts"] == "refuse":
            raise Trouble(MM + ".Error.Message.NetworkTimeout" if self.rules.get("late") else MM + ".Error.Message.Unknown")
        if self.rules["texts"] == "refuse once":
            self.rules["texts"] = "ok"
            raise Trouble(MM + ".Error.Message.Unknown")
        if self.rules["texts"] == "slow":
            GLib.timeout_add(1500, lambda: invocation.return_value(None))
            return invocation

    # -- the rest
    def ObjectManager_GetManagedObjects(self, _path, invocation):
        return GLib.Variant("(a{oa{sa{sv}}})", ({MODEM: self.modem.all()} if self.modem else {},))

    def Modem_Enable(self, _path, on, invocation):
        self.note("enable", on=on)
        if self.rules["enable"] == "refuse":
            raise Trouble(MM + ".Error.Core.Failed")
        self.modem.set(MM + ".Modem", State=8)
        self.modem.set(MM + ".Modem.Modem3gpp", RegistrationState=1, OperatorCode="51010", OperatorName="Kite Mobile")

    def Ussd_Initiate(self, _path, code, invocation):
        self.note("code", code=code)
        if code == "*999#":
            raise Trouble(MM + ".Error.MobileEquipment.Unknown")
        more = code == "*100#"
        self.modem.set(MM + ".Modem.Modem3gpp.Ussd", State=3 if more else 1)
        return GLib.Variant("(s)", ("1. Balance\n2. Packages" if more else "Your balance is Rp 25.000, until 31 Jan 2027.",))

    def Ussd_Respond(self, _path, answer, invocation):
        self.note("answer", answer=answer)
        self.modem.set(MM + ".Modem.Modem3gpp.Ussd", State=1)
        return GLib.Variant("(s)", ("You chose %s." % answer,))

    def Ussd_Cancel(self, _path, invocation):
        self.modem.set(MM + ".Modem.Modem3gpp.Ussd", State=1)

    def Sim_SendPin(self, _path, pin, invocation):
        self.note("pin", pin=pin)
        left = self.modem.properties[MM + ".Modem"]["UnlockRetries"]
        if pin != self.rules["pin"]:
            left = dict(left)
            left[2] -= 1
            self.modem.set(MM + ".Modem", UnlockRetries=left)
            if left[2] == 0:
                self.modem.set(MM + ".Modem", UnlockRequired=4)
            raise Trouble(MM + ".Error.MobileEquipment.IncorrectPassword")
        self.do_modem()

    def Sim_SendPuk(self, _path, puk, pin, invocation):
        self.note("puk", puk=puk, pin=pin)
        if puk != self.rules["puk"]:
            raise Trouble(MM + ".Error.MobileEquipment.IncorrectPassword")
        self.rules["pin"] = pin
        self.do_modem()

    def SensorProxy_ClaimProximity(self, _path, invocation):
        self.note("claim proximity")

    def SensorProxy_ReleaseProximity(self, _path, invocation):
        self.note("release proximity")

    def SensorProxy_ClaimAccelerometer(self, _path, invocation):
        self.note("claim accelerometer")

    def SensorProxy_ReleaseAccelerometer(self, _path, invocation):
        self.note("release accelerometer")

    # -- logind: who holds what, and a sleep in which nothing sleeps
    def _peer(self, sender, what):
        return self.bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "GetConnection" + what,
                                  GLib.Variant("(s)", (sender,)), None, 0, 2000, None).unpack()[0]

    def _told_blocks(self):
        self.logind.set(LOGIND, BlockInhibited=":".join(sorted({w for b in self.blocks.values() if b[3] == "block" for w in b[0].split(":")})))

    def Manager_Inhibit(self, _path, what, who, why, mode, invocation):
        self.note("inhibit", kind=what, mode=mode)
        read, write = os.pipe()
        self.count += 1
        number, sender = self.count, invocation.get_sender()
        self.blocks[number] = (what, who, why, mode, self._peer(sender, "UnixUser"), self._peer(sender, "UnixProcessID"))

        def closed(*_):
            del self.blocks[number]
            os.close(read)
            self._told_blocks()
            return False
        GLib.io_add_watch(read, GLib.PRIORITY_DEFAULT, GLib.IO_HUP, closed)
        invocation.return_value_with_unix_fd_list(GLib.Variant("(h)", (0,)), Gio.UnixFDList.new_from_array([write]))
        self._told_blocks()
        return invocation

    def Manager_ListInhibitors(self, _path, invocation):
        if self.rules.get("logind") == "silent":
            return invocation
        return GLib.Variant("(a(ssssuu))", (list(self.blocks.values()),))

    def Manager_CanSuspend(self, _path, invocation):
        return GLib.Variant("(s)", ("challenge" if self._blocked() else self.rules.get("suspend", "yes"),))

    def _blocked(self):
        """As systemd 257: whoever's lock it is."""
        return any("sleep" in b[0].split(":") and b[3] == "block" for b in self.blocks.values())

    def Manager_Suspend(self, _path, _ask, invocation):
        """Tells everybody, waits for who holds it back for a moment, and writes down the clock chip's alarm."""
        if self._blocked():
            self.note("refused")
            invocation.return_dbus_error("org.freedesktop.DBus.Error.AccessDenied", "Access denied due to active block inhibitor")
            return invocation
        end = time.monotonic() + 5
        self.asleep = True
        self._sleeps(True)

        def ready():
            if any("sleep" in b[0].split(":") and b[3] == "delay" for b in self.blocks.values()) and time.monotonic() < end:
                return True
            alarm = ""
            try:
                with open(os.environ["KITE_SYS"] + "/class/rtc/rtc0/wakealarm", encoding="ascii") as f:
                    alarm = f.read()
            except (KeyError, OSError):
                pass
            self.note("asleep", alarm=alarm, late=time.monotonic() >= end, at=time.time())
            return False
        GLib.timeout_add(20, ready)

    def _sleeps(self, going):
        self.bus.emit_signal(None, "/org/freedesktop/login1", LOGIND, "PrepareForSleep", GLib.Variant("(b)", (going,)))

    def do_wake(self):
        self.asleep = False
        self._sleeps(False)

    def do_plug(self, on):
        self.power.set("org.freedesktop.UPower", OnBattery=not on)


class Session(World):
    NAMES = ("org.freedesktop.Notifications", "org.sigxcpu.Feedback", "org.kiteos.Power1")

    def __init__(self, bus):
        super().__init__(bus)
        Thing(self, "/org/freedesktop/Notifications", ["org.freedesktop.Notifications"], {})
        Thing(self, "/org/sigxcpu/Feedback", ["org.sigxcpu.Feedback"], {})
        Thing(self, "/org/kiteos/Power1", ["org.kiteos.Power1"], {})

    def Notifications_Notify(self, _path, app, replaces, icon, title, body, actions, hints, expire, invocation):
        self.count += not replaces
        number = replaces or self.count
        self.note("notify", id=number, app=app, title=title, body=body, actions=actions, category=hints.get("category", ""),
                  quiet=bool(hints.get("x-kite-quiet")), private=bool(hints.get("x-kite-private")))
        return GLib.Variant("(u)", (number,))

    def Notifications_CloseNotification(self, _path, number, invocation):
        self.note("close", id=number)

    def Notifications_GetCapabilities(self, _path, invocation):
        return GLib.Variant("(as)", (["body", "actions", "inline-reply"],))

    def do_press(self, id, action):         # noqa: A002
        self.bus.emit_signal(None, "/org/freedesktop/Notifications", "org.freedesktop.Notifications", "ActionInvoked",
                             GLib.Variant("(us)", (id, action)))

    def do_reply(self, id, text):           # noqa: A002
        self.bus.emit_signal(None, "/org/freedesktop/Notifications", "org.freedesktop.Notifications", "NotificationReplied",
                             GLib.Variant("(us)", (id, text)))

    def Feedback_TriggerFeedback(self, _path, app, event, hints, timeout, invocation):
        self.count += 1
        self.note("buzz", event=event, id=self.count, timeout=timeout)
        return GLib.Variant("(u)", (self.count,))

    def Feedback_EndFeedback(self, _path, number, invocation):
        self.note("still", id=number)

    def _hold(self, kind):
        self.count += 1
        self.note(kind, id=self.count)
        return GLib.Variant("(u)", (self.count,))

    def Power1_KeepScreenOn(self, _path, app, why, invocation):
        return self._hold("screen on")

    def Power1_StayAwake(self, _path, app, why, invocation):
        return self._hold("awake")

    def Power1_Release(self, _path, number, invocation):
        self.note("release", id=number)

    # -- the owner's systemd, for Clock's timers; there from the first word about it on
    units = None

    def do_unit(self, name, due=0, state="active"):
        """NAME.timer that is due at unix time DUE, or NAME.service; STATE "" when it has gone."""
        if self.units is None:
            self.units = {}
            Thing(self, "/org/freedesktop/systemd1", ["org.freedesktop.systemd1.Manager"], {})
            Gio.bus_own_name_on_connection(self.bus, "org.freedesktop.systemd1", Gio.BusNameOwnerFlags.NONE, None, None)
        path = "/org/freedesktop/systemd1/unit/" + "".join(c if c.isalnum() else "_%02x" % ord(c) for c in name)
        if name in self.units:
            self.units.pop(name)
            self.things[path].gone()
        if state:
            self.units[name] = (state, path)
            Thing(self, path, ["org.freedesktop.systemd1.Timer"], {"org.freedesktop.systemd1.Timer": {"NextElapseUSecRealtime": int(due * 1e6)}})

    def Manager_ListUnitsByPatterns(self, _path, _states, patterns, invocation):
        self.note("asked for units", patterns=patterns)
        if self.rules.get("systemd") == "silent":
            return invocation
        return GLib.Variant("(a(ssssssouso))", ([(n, "", "loaded", s, "", "", p, 0, "", "/") for n, (s, p) in self.units.items()],))


def main():
    kind = sys.argv[1]
    bus = Gio.bus_get_sync(Gio.BusType.SYSTEM if kind == "system" else Gio.BusType.SESSION, None)
    bus.set_exit_on_close(True)
    world = (System if kind == "system" else Session)(bus)
    there = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "ListNames", None, None, 0, 5000,
                          None).unpack()[0]
    there += os.environ.get("KITE_STANDIN_WITHOUT", "").split()
    for name in tuple(n for n in world.NAMES if n not in there) + ("org.kiteos.StandIn",):     # the real one is better
        Gio.bus_own_name_on_connection(bus, name, Gio.BusNameOwnerFlags.NONE, None, None)
    GLib.MainLoop().run()


if __name__ == "__main__":
    main()
