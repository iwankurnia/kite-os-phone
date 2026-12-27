"""Settings > Bluetooth: BlueZ over D-Bus.

The page watches BlueZ's objects and searches for devices only while it is
on screen: shown() connects, registers a pairing agent and starts discovery;
hidden() stops discovery, removes the agent and drops the connection to
BlueZ's signals. A computer without an adapter gets a plain sentence.

The computer's Bluetooth name (the adapter's Alias) can be changed here, and
files sent and received (btfiles.py, through BlueZ's obexd when the package
bluez-obexd is installed; nothing of it runs until Send or Receive is used).
"""
import re

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402
from kiteshell import flight, quick  # noqa: E402  (no GTK at import: rfkill and BlueZ's errors)

from .. import btfiles, net, obex, widgets  # noqa: E402
from ..page import BasePage  # noqa: E402

BLUEZ = "org.bluez"
ADAPTER = "org.bluez.Adapter1"
DEVICE = "org.bluez.Device1"
BATTERY = "org.bluez.Battery1"
AGENT_PATH = "/org/kiteos/Settings/BluetoothAgent"
AGENT_XML = """<node><interface name="org.bluez.Agent1">
  <method name="Release"/>
  <method name="RequestPinCode"><arg type="o" direction="in"/><arg type="s" direction="out"/></method>
  <method name="DisplayPinCode"><arg type="o" direction="in"/><arg type="s" direction="in"/></method>
  <method name="RequestPasskey"><arg type="o" direction="in"/><arg type="u" direction="out"/></method>
  <method name="DisplayPasskey"><arg type="o" direction="in"/><arg type="u" direction="in"/><arg type="q" direction="in"/></method>
  <method name="RequestConfirmation"><arg type="o" direction="in"/><arg type="u" direction="in"/></method>
  <method name="RequestAuthorization"><arg type="o" direction="in"/></method>
  <method name="AuthorizeService"><arg type="o" direction="in"/><arg type="s" direction="in"/></method>
  <method name="Cancel"/>
</interface></node>"""
PAIR_TIMEOUT = 90000        # ms: the person may have to type a code on the device


def clean_error(error):
    """A D-Bus error as a sentence people can read."""
    text = getattr(error, "message", str(error))
    if "GDBus.Error:" in text:
        text = text.split("GDBus.Error:", 1)[1].split(": ", 1)[-1]
    known = {"Authentication Failed": "the code did not match or the device refused",
             "Authentication Canceled": "pairing was cancelled",
             "Authentication Rejected": "the device refused",
             "Authentication Timeout": "the device did not answer in time",
             "Connection Attempt Failed": "the device did not answer",
             "Page Timeout": "the device is out of reach or switched off",
             "Host is down": "the device is out of reach or switched off",
             "br-connection-profile-unavailable": "the device offers nothing this computer can use yet",
             # BlueZ's own words since 5.6x (src/error.c), which nobody is to read
             "page-timeout": "the device is out of reach or switched off",
             "connection-timeout": "the device did not answer in time",
             "connection-refused": "the device refused",
             "connection-aborted": "the connection was lost at once. Try again",
             "connection-key-missing": "the device has forgotten this one. Remove it here, then pair again",
             "connection-busy": "the device is busy. Try again in a moment",
             "connection-already": "it is connected already",
             "connection-unknown": "the device did not answer"}
    for key, words in known.items():
        if key.lower() in text.lower():
            return words
    return text.strip().rstrip(".")


class Page(BasePage):
    id = "bluetooth"
    title = "Bluetooth"
    icon = "bluetooth-symbolic"
    keywords = ("bluetooth", "pair", "headphones", "headset", "speaker", "mouse", "keyboard", "wireless",
                "earbuds", "device", "send", "receive", "files", "obex", "name")
    rows = (("power", "Bluetooth", "on off"),
            ("name", "Name of this computer", "rename alias visible as"),
            ("files", "Send or receive files", "obex transfer share phone photo"),
            ("devices", "Your devices", "paired connect disconnect remove"),
            ("nearby", "Devices nearby", "pair search discover"))

    def build(self):
        self.manager = None
        self.handlers = []
        self.agent_id = 0
        self.bus = None
        self.refresh_queued = 0
        self.busy = {}              # device path -> what is being done to it, in words
        self.proxies = {}           # device path -> its Device1 proxy now, for the rows' buttons
        self.seen_before = None     # whether others could see the computer before the page came up
        self.asked_seen = False     # BlueZ has been asked to let them, and has not answered with it
        self.message = Gtk.Box()
        widgets.show(self.message, False)
        self.empty = Gtk.Box()
        widgets.show(self.empty, False)

        self.power = widgets.switch(False, self.on_power)
        self.power_row = self.row("power", "", control=self.power, icon="bluetooth-symbolic")
        self.power_card = kiteui.Card()
        self.power_card.add_row(self.power_row)
        self.alias = kiteui.label("", "kite-muted", ellipsize=True)
        self.alias.set_max_width_chars(24)
        rename = kiteui.pill_button("Rename", compact=True)
        rename.connect("clicked", self.on_rename)
        self.name_row = self.row("name", "Other devices see this name", widgets.buttons(self.alias, rename),
                                 icon="computer-symbolic")
        self.power_card.add_row(self.name_row)

        self.send_button = kiteui.pill_button("Send…", compact=True)
        self.send_button.connect("clicked", self.on_send)
        self.receive_button = kiteui.pill_button("Receive…", compact=True)
        self.receive_button.connect("clicked", self.on_receive)
        files = kiteui.Card()
        self.send_row = files.add_row(kiteui.Row("Send files", "To a paired phone, tablet or computer",
                                                 icon="document-send-symbolic", control=self.send_button))
        files.add_row(kiteui.Row("Receive files", "Received files are saved in Downloads",
                                 icon="document-save-symbolic", control=self.receive_button))
        self.files_section = self.anchor("files", widgets.section("Files", files))
        widgets.show(self.files_section, False)
        self.paired_devices = []

        self.paired = kiteui.Card()
        self.paired_section = self.anchor("devices", widgets.section("Your devices", self.paired))
        widgets.show(self.paired_section, False)
        self.nearby = kiteui.Card()
        self.searching = Gtk.Spinner()
        head = Gtk.Box(spacing=8)
        head.pack_start(kiteui.section_label("Devices nearby"), False, False, 0)
        head.pack_start(self.searching, False, False, 0)
        self.nearby_section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.nearby_section.pack_start(head, False, False, 0)
        self.nearby_section.pack_start(self.nearby, False, False, 0)
        self.nearby_section.pack_start(
            widgets.note("Put the device in pairing mode (often: hold its button until a light blinks)."),
            False, False, 0)
        self.anchor("nearby", self.nearby_section)
        widgets.show(self.nearby_section, False)
        return widgets.column(self.message, self.empty, self.power_card, self.paired_section,
                              self.files_section, self.nearby_section)

    # ------------------------------------------------------------ life cycle --
    def shown(self):
        Gio.DBusObjectManagerClient.new_for_bus(
            Gio.BusType.SYSTEM, Gio.DBusObjectManagerClientFlags.DO_NOT_AUTO_START, BLUEZ, "/",
            None, None, None, self.on_manager, self.visit)

    def on_manager(self, _source, result, visit):
        try:
            manager = Gio.DBusObjectManagerClient.new_for_bus_finish(result)
        except GLib.Error:
            if self.on_screen:
                self.no_bluetooth()
            return
        if not self.on_screen or visit != self.visit:
            return
        self.manager = manager
        self.bus = manager.get_connection()
        for signal in ("object-added", "object-removed", "notify::name-owner",
                       "interface-added", "interface-removed"):
            self.handlers.append(manager.connect(signal, self.queue_refresh))
        self.handlers.append(manager.connect("interface-proxy-properties-changed", self.queue_refresh))
        self.register_agent()
        self.refresh()
        self.discover(True)

    def hidden(self):
        if self.refresh_queued:
            GLib.source_remove(self.refresh_queued)
            self.refresh_queued = 0
        self.searching.stop()
        if self.manager is not None:
            if self.seen_before is False:
                self.set_visible(False)
            self.discover(False)
            try:
                self.bus.flush_sync(None)       # the program may end right after its window
            except GLib.Error:
                pass
            for handler in self.handlers:
                self.manager.disconnect(handler)
        self.handlers = []
        self.unregister_agent()
        self.manager = None
        self.bus = None
        self.busy = {}
        self.proxies = {}
        self.seen_before, self.asked_seen = None, False

    # ----------------------------------------------------------------- BlueZ --
    def adapter(self):
        """(object path, Adapter1 proxy) of the first adapter, or (None, None)."""
        if self.manager is None or not self.manager.get_name_owner():
            return None, None
        for obj in sorted(self.manager.get_objects(), key=lambda o: o.get_object_path()):
            proxy = obj.get_interface(ADAPTER)
            if proxy is not None:
                return obj.get_object_path(), proxy
        return None, None

    @staticmethod
    def props(proxy):
        out = {}
        for name in proxy.get_cached_property_names() or []:
            value = proxy.get_cached_property(name)
            if value is not None:
                out[name] = value.unpack()
        return out

    def devices(self, adapter_path):
        found = []
        for obj in self.manager.get_objects():
            path = obj.get_object_path()
            proxy = obj.get_interface(DEVICE)
            if proxy is None or not path.startswith(adapter_path + "/"):
                continue
            props = self.props(proxy)
            battery = obj.get_interface(BATTERY)
            if battery is not None:
                level = battery.get_cached_property("Percentage")
                if level is not None:
                    props["BatteryPercentage"] = int(level.unpack())
            found.append((path, props, proxy))
        return found

    def set_property(self, proxy, name, value, failed=None):
        def done(connection, result):
            try:
                connection.call_finish(result)
            except GLib.Error as e:
                if failed and self.on_screen:
                    failed(e)
            self.queue_refresh()

        proxy.get_connection().call(
            BLUEZ, proxy.get_object_path(), "org.freedesktop.DBus.Properties", "Set",
            GLib.Variant("(ssv)", (proxy.get_interface_name(), name, value)), None,
            Gio.DBusCallFlags.NONE, 15000, None, done)

    def call(self, proxy, method, args=None, done=None, timeout=30000):
        def finished(source, result):
            error = None
            try:
                source.call_finish(result)
            except GLib.Error as e:
                error = e
            if done is not None:
                done(error)

        proxy.call(method, args, Gio.DBusCallFlags.NONE, timeout, None, finished)

    def discover(self, on):
        """Search for devices: only while the page is up and Bluetooth is on."""
        _path, adapter = self.adapter()
        if adapter is None:
            return
        props = self.props(adapter)
        if on and props.get("Powered") and not props.get("Discovering"):
            self.call(adapter, "StartDiscovery")
        elif not on:
            self.call(adapter, "StopDiscovery")

    def be_seen(self, props):
        """Others can find this computer while the page is up, as it says.
        BlueZ ends that after three minutes, so it is asked again then; once
        more only after it has said yes, or a refusal would be asked for ever."""
        if self.seen_before is None:
            self.seen_before = bool(props.get("Discoverable"))
        if props.get("Discoverable"):
            self.asked_seen = False
        elif props.get("Powered") and not self.asked_seen:
            self.asked_seen = True
            self.set_visible(True)

    # ----------------------------------------------------------------- showing --
    def queue_refresh(self, *_):
        if not self.refresh_queued and self.on_screen:
            self.refresh_queued = GLib.idle_add(self.refresh)

    def no_bluetooth(self):
        for child in self.empty.get_children():
            self.empty.remove(child)
        self.empty.pack_start(kiteui.empty_state(
            "bluetooth-disabled-symbolic", "This computer has no Bluetooth",
            "A USB Bluetooth adapter will show up here when it is plugged in."), True, True, 0)
        widgets.show(self.empty)
        for part in (self.power_card, self.paired_section, self.nearby_section, self.files_section):
            widgets.show(part, False)

    def say(self, text, kind=None):
        text = net.tidy_error(text)
        for child in self.message.get_children():
            self.message.remove(child)
        if text:
            close = kiteui.round_button("window-close-symbolic", "Dismiss", compact=True)
            close.connect("clicked", lambda *_: self.say(""))
            self.message.pack_start(kiteui.banner(text, kind, close), True, True, 0)
        widgets.show(self.message, bool(text))

    def refresh(self, *_):
        self.refresh_queued = 0
        if self.manager is None or not self.on_screen:
            return False
        adapter_path, adapter = self.adapter()
        if adapter is None:
            self.no_bluetooth()
            return False
        widgets.show(self.empty, False)
        widgets.show(self.power_card)
        props = self.props(adapter)
        powered = bool(props.get("Powered"))
        self.power.set_quietly(powered)
        self.be_seen(props)
        name = props.get("Alias") or props.get("Name") or "KiteOS"
        self.power_row.set_subtitle("Off" if not powered else
                                    "On. This computer is seen as “%s” while this page is open." % name
                                    if props.get("Discoverable") else "On")
        if powered and not props.get("Discovering"):
            self.discover(True)
        self.alias.set_text(props.get("Alias") or props.get("Name") or "")
        if bool(props.get("Discovering")) != self.searching.get_property("active"):
            (self.searching.start if props.get("Discovering") else self.searching.stop)()

        devices = self.devices(adapter_path)
        self.proxies = {path: proxy for path, _props, proxy in devices}
        ordered = net.sort_bluetooth([(path, p) for path, p, _proxy in devices])
        mine = [(path, p) for path, p in ordered if p.get("Paired")]
        others = [(path, p) for path, p in ordered if not p.get("Paired") and (p.get("Name") or p.get("Alias"))
                  and p.get("Alias") != p.get("Address", "").replace(":", "-")]
        # BlueZ tells each device's signal strength again and again while the
        # page searches: a row is made again only when it would look different
        widgets.sync_rows(self.paired, [self.wanted_row(adapter, path, p) for path, p in mine])
        nearby = [self.wanted_row(adapter, path, p) for path, p in others]
        if powered and not others:
            nearby = [("", None, lambda: kiteui.Row("Looking for devices…", icon="bluetooth-acquiring-symbolic"))]
        widgets.sync_rows(self.nearby, nearby)
        widgets.show(self.paired_section, bool(mine))
        widgets.show(self.nearby_section, powered)
        self.paired_devices = [(p.get("Address", ""), net.bluetooth_name(p)) for _path, p in mine if p.get("Address")]
        widgets.show(self.files_section, powered and obex.available())
        self.send_button.set_sensitive(bool(self.paired_devices))
        self.send_row.set_subtitle("To a paired phone, tablet or computer" if self.paired_devices else
                                   "Pair a device first")
        return False

    def wanted_row(self, adapter, path, props):
        """(key, looks, make) for widgets.sync_rows."""
        looks = (net.bluetooth_name(props), net.bluetooth_state(props, self.busy.get(path)), props.get("Icon"),
                 bool(props.get("Paired")), bool(props.get("Connected")), self.busy.get(path))
        return path, looks, lambda: self.device_row(adapter, path, props)

    def device_row(self, adapter, path, props):
        name, proxy = net.bluetooth_name(props), self.proxies[path]
        controls = Gtk.Box(spacing=8)
        busy = self.busy.get(path)
        if busy:
            spin = Gtk.Spinner()
            spin.start()
            controls.pack_start(spin, False, False, 0)
        elif props.get("Connected"):
            button = kiteui.pill_button("Disconnect", compact=True)
            button.connect("clicked", lambda *_: self.do(proxy, path, name, "Disconnect", "Disconnecting…"))
            controls.pack_start(button, False, False, 0)
        elif props.get("Paired"):
            button = kiteui.pill_button("Connect", compact=True)
            button.connect("clicked", lambda *_: self.do(proxy, path, name, "Connect", "Connecting…"))
            controls.pack_start(button, False, False, 0)
        else:
            button = kiteui.pill_button("Pair", compact=True)
            button.connect("clicked", lambda *_: self.pair(proxy, path, name))
            controls.pack_start(button, False, False, 0)
        if props.get("Paired") and not busy:
            remove = kiteui.round_button("user-trash-symbolic", "Remove this device", compact=True)
            remove.connect("clicked", lambda *_: self.remove(adapter, path, name))
            controls.pack_start(remove, False, False, 0)
        row = kiteui.Row(name, net.bluetooth_state(props, busy), icon=net.bluetooth_icon(props.get("Icon")),
                         control=controls)
        if props.get("Connected"):
            kiteui.add_class(row.get_child().get_children()[0], "kite-accent-icon")
        return row

    # ----------------------------------------------------------------- actions --
    def on_power(self, on):
        _path, adapter = self.adapter()
        if adapter is None:
            return
        self.say("")
        # Bluetooth switched off by itself (TLP on battery) is the kernel's
        # soft block, which BlueZ cannot lift: lift it first.
        if on and flight.unblock("bluetooth") == "hard":
            self.say("Bluetooth is switched off by a switch or key on this computer.", "error")
            self.queue_refresh()
            return

        def failed(error, retry=True):
            if retry and on and quick.blocked_error(getattr(error, "message", str(error))):
                # bluetoothd may not have read the unblock yet: once more, a moment later.
                GLib.timeout_add(500, lambda: self.set_property(
                    adapter, "Powered", GLib.Variant("b", True), lambda e: failed(e, False)))
                return
            self.say("Bluetooth could not be switched %s: %s." % ("on" if on else "off", clean_error(error)),
                     "error")
        self.set_property(adapter, "Powered", GLib.Variant("b", bool(on)), failed)

    def do(self, proxy, path, name, method, words):
        """Connect or Disconnect a device."""
        self.say("")
        self.busy[path] = words

        def done(error):
            self.busy.pop(path, None)
            if error is not None and self.on_screen:
                verb = "connect to" if method == "Connect" else "disconnect"
                self.say("Could not %s “%s”: %s." % (verb, name, clean_error(error)), "error")
            self.queue_refresh()

        self.call(proxy, method, done=done)
        self.queue_refresh()

    def pair(self, proxy, path, name):
        self.say("")
        self.busy[path] = "Pairing…"

        def paired(error):
            if error is not None:
                self.busy.pop(path, None)
                if self.on_screen:
                    self.say("Could not pair with “%s”: %s." % (name, clean_error(error)), "error")
                self.queue_refresh()
                return
            # a paired device may connect by itself from now on
            self.set_property(proxy, "Trusted", GLib.Variant("b", True))
            self.busy[path] = "Connecting…"

            def connected(_error):                 # some devices (a phone) pair and offer nothing: fine
                self.busy.pop(path, None)
                self.queue_refresh()

            self.call(proxy, "Connect", done=connected)
            self.queue_refresh()

        self.call(proxy, "Pair", done=paired, timeout=PAIR_TIMEOUT)
        self.queue_refresh()

    def remove(self, adapter, path, name):
        if not kiteui.confirm(self.window, "Remove “%s”?" % name,
                              "It has to be paired again before this computer can use it.",
                              ok="Remove", destructive=True):
            return

        def done(error):
            if error is not None and self.on_screen:
                self.say("Could not remove “%s”: %s." % (name, clean_error(error)), "error")
            self.queue_refresh()

        self.call(adapter, "RemoveDevice", GLib.Variant("(o)", (path,)), done=done)

    # ------------------------------------------------------------ name, files --
    def on_rename(self, _button):
        _path, adapter = self.adapter()
        if adapter is None:
            return
        current = self.props(adapter).get("Alias") or ""
        name = kiteui.ask_text(self.window, "Rename this computer",
                               "The name phones, headphones and other computers see.", value=current,
                               ok="Rename", placeholder="Name")
        if name is None or not name.strip() or name.strip() == current:
            return
        name = name.strip()
        while len(name.encode("utf-8")) > 248:          # Bluetooth's limit
            name = name[:-1]
        self.set_property(adapter, "Alias", GLib.Variant("s", name),
                          lambda e: self.say("The name could not be changed: %s." % clean_error(e), "error"))

    def device_by_address(self, address):
        """(name, paired) of the device with ADDRESS, for the Receive window."""
        if self.manager is not None:
            adapter_path, _adapter = self.adapter()
            for _path, props, _proxy in self.devices(adapter_path or "/org/bluez/hci0"):
                if props.get("Address", "").upper() == (address or "").upper():
                    return net.bluetooth_name(props), bool(props.get("Paired"))
        return (address or "A device"), False

    def set_visible(self, on):
        _path, adapter = self.adapter()
        if adapter is not None:
            self.set_property(adapter, "Discoverable", GLib.Variant("b", bool(on)))

    def on_send(self, _button):
        if not self.paired_devices:
            return
        btfiles.Sender(self.window, self.paired_devices).run()

    def on_receive(self, _button):
        _path, adapter = self.adapter()
        name = self.props(adapter).get("Alias", "this computer") if adapter is not None else "this computer"
        try:
            # (the page itself lets others find the computer already, and still does afterwards)
            btfiles.Receiver(self.window, name, self.device_by_address,
                             lambda on: self.set_visible(on or self.on_screen)).run()
        except GLib.Error as e:
            self.say("Receiving could not start: %s" % e.message, "error")

    # ------------------------------------------------------------------- agent --
    def register_agent(self):
        """Answer the questions pairing asks (codes to compare or type)."""
        if self.bus is None or self.agent_id:
            return
        try:
            info = Gio.DBusNodeInfo.new_for_xml(AGENT_XML).interfaces[0]
            self.agent_id = self.bus.register_object(AGENT_PATH, info, self.on_agent_call, None, None)
        except GLib.Error:
            self.agent_id = 0
            return
        self.bus.call(BLUEZ, "/org/bluez", "org.bluez.AgentManager1", "RegisterAgent",
                      GLib.Variant("(os)", (AGENT_PATH, "KeyboardDisplay")), None,
                      Gio.DBusCallFlags.NONE, 5000, None, lambda c, r: self.swallow(c, r))
        # A pairing that the other device begins belongs to no program: BlueZ asks the default agent, and refuses when there is none.
        self.bus.call(BLUEZ, "/org/bluez", "org.bluez.AgentManager1", "RequestDefaultAgent",
                      GLib.Variant("(o)", (AGENT_PATH,)), None, Gio.DBusCallFlags.NONE, 5000, None, lambda c, r: self.swallow(c, r))

    def unregister_agent(self):
        if self.bus is None or not self.agent_id:
            return
        self.bus.call(BLUEZ, "/org/bluez", "org.bluez.AgentManager1", "UnregisterAgent",
                      GLib.Variant("(o)", (AGENT_PATH,)), None, Gio.DBusCallFlags.NONE, 5000, None,
                      lambda c, r: self.swallow(c, r))
        self.bus.unregister_object(self.agent_id)
        self.agent_id = 0

    @staticmethod
    def swallow(connection, result):
        try:
            connection.call_finish(result)
        except GLib.Error:
            pass                                    # no AgentManager (a mock, an old BlueZ): pairing still works

    def device_name(self, path):
        obj = self.manager.get_object(path) if self.manager is not None else None
        proxy = obj.get_interface(DEVICE) if obj is not None else None
        return net.bluetooth_name(self.props(proxy)) if proxy is not None else "the device"

    asking = False

    def withdraw(self):
        for top in Gtk.Window.list_toplevels():
            if self.asking and isinstance(top, Gtk.Dialog) and top.get_transient_for() is self.window:
                top.response(Gtk.ResponseType.CANCEL)

    def ask(self, question, *args, **named):
        """One of kiteui's questions for a device; withdraw() takes it away."""
        self.asking = True
        try:
            return question(self.window, *args, **named)
        finally:
            self.asking = False

    def on_agent_call(self, _bus, _sender, _path, _iface, method, params, invocation):
        args = params.unpack()
        name = self.device_name(args[0]) if args else "the device"

        def reject():
            invocation.return_dbus_error("org.bluez.Error.Rejected", "Rejected")

        if method == "RequestConfirmation":
            if self.ask(kiteui.confirm, "Pair with “%s”?" % name,
                              "Check that the device shows this code: %06d" % args[1], ok="Pair"):
                invocation.return_value(None)
            else:
                reject()
        elif method == "RequestAuthorization":
            if self.ask(kiteui.confirm, "Pair with “%s”?" % name, ok="Pair"):
                invocation.return_value(None)
            else:
                reject()
        elif method == "RequestPinCode":
            code = self.ask(kiteui.ask_text, "Code for “%s”" % name,
                                   "Type the code the device shows or came with (often 0000 or 1234).",
                                   ok="Pair")
            if code:
                invocation.return_value(GLib.Variant("(s)", (code,)))
            else:
                reject()
        elif method == "RequestPasskey":
            code = self.ask(kiteui.ask_text, "Code for “%s”" % name, "Type the number the device shows.",
                                   ok="Pair")
            if re.fullmatch(r"[0-9]{1,6}", (code or "").strip()):
                invocation.return_value(GLib.Variant("(u)", (int(code.strip()),)))
            else:
                reject()
        elif method == "DisplayPinCode":
            self.say("Type %s on “%s”, then press Enter on it." % (args[1], name))
            invocation.return_value(None)
        elif method == "DisplayPasskey":
            self.say("Type %06d on “%s”, then press Enter on it." % (args[1], name))
            invocation.return_value(None)
        else:                                       # AuthorizeService, Cancel, Release
            if method in ("Cancel", "Release"):
                self.withdraw()                     # the device gave up: its question goes
            invocation.return_value(None)
