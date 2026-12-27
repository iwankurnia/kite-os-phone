"""Settings > Bluetooth: send files to a device, and receive files from
one, as Windows' "Send or receive files via Bluetooth" does: receiving
only happens while the Receive window is open (nothing listens otherwise).

obexd (BlueZ's OBEX service, package bluez-obexd) does the transfers; it
is started by the session bus on the first call and stopped again when the
window closes, unless it was running before (see obex.py). Received files
land in obexd's own folder under a name of ours and are moved into
Downloads when complete, with a notification; files from a paired device
are taken at once, anything else is asked about first.
"""
import os
import shutil
import signal
import sys
import tempfile

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402

from . import obex, widgets  # noqa: E402
from .formdialog import screen_height  # noqa: E402

APPS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "apps")
if APPS not in sys.path:
    sys.path.append(APPS)
from kiteapps import place  # noqa: E402

OBEX = "org.bluez.obex"
OBEX_PATH = "/org/bluez/obex"
TRANSFER = "org.bluez.obex.Transfer1"
AGENT_PATH = "/org/kiteos/Settings/ObexAgent"
AGENT_XML = """<node><interface name="org.bluez.obex.Agent1">
  <method name="Release"/>
  <method name="AuthorizePush"><arg type="o" direction="in"/><arg type="s" direction="out"/></method>
  <method name="Cancel"/>
</interface></node>"""


STARTING = 8000                 # ms that obexd may take from its name to its first answer


def not_there_yet(message):
    return "UnknownMethod" in message or "UnknownObject" in message or "UnknownInterface" in message or "doesn't exist" in message


class Service:
    """The session bus and obexd: who started it, and stopping it again."""

    def __init__(self):
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.was_running = self.running()
        self.subscriptions = []

    def running(self):
        try:
            reply = self.bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                                       "NameHasOwner", GLib.Variant("(s)", (OBEX,)), GLib.VariantType("(b)"),
                                       Gio.DBusCallFlags.NONE, 2000, None)
            return reply.unpack()[0]
        except GLib.Error:
            return False

    def call(self, path, interface, method, args, reply_type, done, timeout=30000):
        # obexd takes its name on the bus a moment before it offers anything
        # there: the call that starts it may find nothing yet.
        again = [STARTING // 250]

        def finished(bus, result):
            try:
                value = bus.call_finish(result)
            except GLib.Error as e:
                if again[0] and not_there_yet(e.message):
                    again[0] -= 1
                    GLib.timeout_add(250, lambda: ask() and False)
                else:
                    done(None, e)
                return
            done(value.unpack() if value is not None else None, None)

        def ask():
            self.bus.call(OBEX, path, interface, method, args, GLib.VariantType(reply_type) if reply_type else None,
                          Gio.DBusCallFlags.NONE, timeout, None, finished)
        ask()

    def watch_transfer(self, path, callback):
        """CALLBACK(props) whenever the transfer at PATH changes."""
        def changed(_bus, _sender, _path, _iface, _signal, params):
            interface, props, _gone = params.unpack()
            if interface == TRANSFER:
                callback(props)
        sid = self.bus.signal_subscribe(OBEX, "org.freedesktop.DBus.Properties", "PropertiesChanged", path,
                                        None, Gio.DBusSignalFlags.NONE, changed)
        self.subscriptions.append(sid)
        return sid

    def unwatch(self, sid):
        if sid in self.subscriptions:
            self.subscriptions.remove(sid)
            self.bus.signal_unsubscribe(sid)

    def close(self):
        for sid in self.subscriptions:
            self.bus.signal_unsubscribe(sid)
        self.subscriptions = []
        if self.was_running or not self.running():
            return
        # we started it: stop it, so nothing stays in memory (battery first)
        try:
            pid = self.bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                                     "GetConnectionUnixProcessID", GLib.Variant("(s)", (OBEX,)),
                                     GLib.VariantType("(u)"), Gio.DBusCallFlags.NONE, 2000, None).unpack()[0]
            if pid > 1:
                os.kill(pid, signal.SIGTERM)
        except (GLib.Error, OSError):
            pass


def file_row(name, detail, icon="text-x-generic-symbolic"):
    """A row for one file: its name, a line of detail and a progress bar."""
    row = kiteui.Row(name, detail, icon=icon)
    bar = Gtk.ProgressBar()
    kiteui.add_class(bar, "kite-meter")
    bar.set_size_request(140, -1)
    bar.set_valign(Gtk.Align.CENTER)
    row.get_child().pack_end(bar, False, False, 0)
    row.bar = bar
    return row


def list_scroller(parent, card):
    """CARD in a scroller as tall as its rows, up to what the screen leaves:
    fifty files made the dialog taller than the screen."""
    scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
    scroller.set_propagate_natural_height(True)
    scroller.set_max_content_height(max(120, screen_height(parent) - 440))
    scroller.add(card)
    return kiteui.let_go(scroller)


def base_dialog(parent, title, intro, close_label="Close"):
    dialog = Gtk.Dialog(title=title, transient_for=parent, modal=True)
    dialog.set_resizable(False)
    dialog.close_button = dialog.add_button(close_label, Gtk.ResponseType.CLOSE)
    area = dialog.get_content_area()
    area.set_border_width(0)
    box = widgets.DialogColumn(412, spacing=8)
    for side in ("top", "start", "end"):
        getattr(box, "set_margin_" + side)(20 if side == "top" else 24)
    box.set_margin_bottom(16)
    area.pack_start(box, True, True, 0)
    box.pack_start(kiteui.label(title, "kite-dialog-title", wrap=True), False, False, 0)
    dialog.intro = kiteui.label(intro, "kite-muted", wrap=True)

    box.pack_start(dialog.intro, False, False, 0)
    dialog.box = box
    kiteui.dialog_look(dialog)
    return dialog


# ------------------------------------------------------------------ receive --
class Receiver:
    """The Receive window: an OBEX agent while it is open."""

    def __init__(self, parent, computer_name, device_name, set_visible):
        """DEVICE_NAME(address) -> (name, paired); SET_VISIBLE(bool) makes this
        computer visible to devices that are not paired yet, and back."""
        self.parent = parent
        self.device_name = device_name
        self.set_visible = set_visible
        self.service = Service()
        self.agent_id = 0
        self.transfers = {}             # transfer path -> {"name", "row", "file", "from", "sid"}
        self.count = 0
        self.dialog = base_dialog(parent, "Receive files",
                                  "Send the files from your phone or another computer to “%s”. They are saved "
                                  "in Downloads. This computer can be found while this window is open."
                                  % computer_name, close_label="Done")
        waiting = Gtk.Box(spacing=10)
        self.spinner = Gtk.Spinner()
        self.spinner.start()
        waiting.pack_start(self.spinner, False, False, 0)
        self.status = kiteui.label("Waiting for files…", "kite-row-title", wrap=True)
        waiting.pack_start(self.status, True, True, 0)
        self.dialog.box.pack_start(waiting, False, False, 6)
        self.list = kiteui.Card()
        self.scroller = list_scroller(parent, self.list)
        self.scroller.set_no_show_all(True)
        self.dialog.box.pack_start(self.scroller, False, False, 0)
        self.dialog.connect("response", lambda *_: self.close())

    def run(self):
        self.dialog.show_all()
        self.register()
        self.set_visible(True)

    def register(self):
        try:
            info = Gio.DBusNodeInfo.new_for_xml(AGENT_XML).interfaces[0]
            self.agent_id = self.service.bus.register_object(AGENT_PATH, info, self.on_call, None, None)
        except GLib.Error as e:
            self.fail("Receiving could not start: %s" % e.message)
            return

        def registered(_value, error):
            if error is not None:
                self.fail("Receiving could not start: %s" % error.message.split(":")[-1].strip())
        self.service.call(OBEX_PATH, "org.bluez.obex.AgentManager1", "RegisterAgent",
                          GLib.Variant("(o)", (AGENT_PATH,)), None, registered)

    def fail(self, text):
        self.spinner.stop()
        self.status.set_text(text)

    def close(self):
        if self.dialog is None:
            return
        for path, item in list(self.transfers.items()):
            if item.get("status") in ("queued", "active"):
                self.service.call(path, TRANSFER, "Cancel", None, None, lambda *_: None)
        if self.agent_id:
            self.service.call(OBEX_PATH, "org.bluez.obex.AgentManager1", "UnregisterAgent",
                              GLib.Variant("(o)", (AGENT_PATH,)), None, lambda *_: None)
            self.service.bus.unregister_object(self.agent_id)
            self.agent_id = 0
        self.set_visible(False)
        dialog, self.dialog = self.dialog, None
        dialog.destroy()
        # after the unregistering above has gone out
        GLib.timeout_add(500, lambda: (self.service.close(), False)[1])

    # the agent's methods
    def on_call(self, _bus, _sender, _path, _iface, method, params, invocation):
        if method == "AuthorizePush":
            self.authorize(params.unpack()[0], invocation)
        elif method == "Cancel":
            invocation.return_value(None)
        else:                                       # Release
            invocation.return_value(None)

    def authorize(self, path, invocation):
        def got_transfer(value, error):
            if error is not None or self.dialog is None:
                invocation.return_dbus_error("org.bluez.obex.Error.Rejected", "Not now")
                return
            props = value[0]
            session = props.get("Session", "")

            def got_session(svalue, _serror):
                address = (svalue[0].get("Destination", "") if svalue else "") or ""
                name, paired = self.device_name(address)
                self.decide(path, props, name, paired, invocation)
            self.service.call(session, "org.freedesktop.DBus.Properties", "GetAll",
                              GLib.Variant("(s)", ("org.bluez.obex.Session1",)), "(a{sv})", got_session)

        self.service.call(path, "org.freedesktop.DBus.Properties", "GetAll", GLib.Variant("(s)", (TRANSFER,)),
                          "(a{sv})", got_transfer)

    def decide(self, path, props, sender, paired, invocation):
        name = obex.safe_name(props.get("Name") or "")
        size = props.get("Size") or 0
        if not paired and not kiteui.confirm(self.dialog, "Accept “%s”?" % name,
                                             "%s wants to send you this file (%s)." % (sender, obex.size_words(size)),
                                             ok="Accept"):
            invocation.return_dbus_error("org.bluez.obex.Error.Rejected", "Declined")
            return
        if self.dialog is None:                     # closed while the question was up
            invocation.return_dbus_error("org.bluez.obex.Error.Rejected", "Not now")
            return
        self.count += 1
        temp = "kite-%d-%d-%s" % (os.getpid(), self.count, name)
        row = file_row(name, "From %s · waiting" % sender, icon="document-save-symbolic")
        self.list.add_row(row)
        widgets.show(self.scroller)
        item = {"name": name, "row": row, "temp": temp, "from": sender, "size": size, "status": "queued",
                "file": None}
        item["sid"] = self.service.watch_transfer(path, lambda changed: self.on_progress(path, changed))
        self.transfers[path] = item
        self.status.set_text("Receiving…")
        invocation.return_value(GLib.Variant("(s)", (temp,)))

    def on_progress(self, path, changed):
        item = self.transfers.get(path)
        if item is None or self.dialog is None:
            return
        if "Filename" in changed:
            item["file"] = changed["Filename"]
        if "Size" in changed:
            item["size"] = changed["Size"]
        if "Transferred" in changed:
            done = changed["Transferred"]
            item["row"].bar.set_fraction(obex.fraction(done, item["size"]))
            item["row"].set_subtitle("From %s · %s" % (item["from"], obex.progress_words(done, item["size"])))
        status = changed.get("Status")
        if status:
            item["status"] = status
        if status == "complete":
            self.service.unwatch(item["sid"])
            self.finish(item)
        elif status == "error":
            self.service.unwatch(item["sid"])
            item["row"].set_subtitle("From %s · not received (the transfer was stopped)" % item["from"])
            self.remove_part(item)
            self.status.set_text("Waiting for files…")

    def received_file(self, item):
        candidates = [item.get("file"), os.path.join(GLib.get_user_cache_dir(), "obexd", item["temp"])]
        return next((p for p in candidates if p and os.path.isfile(p)), None)

    def finish(self, item):
        source = self.received_file(item)
        if source is None:
            item["row"].set_subtitle("From %s · the file could not be found" % item["from"])
            return
        target = obex.unique_path(obex.downloads_dir(), item["name"])
        try:
            shutil.move(source, target)
        except OSError as e:
            item["row"].set_subtitle("From %s · could not be saved: %s" % (item["from"], e.strerror))
            return
        item["row"].bar.set_fraction(1.0)
        item["row"].set_subtitle("From %s · saved in Downloads" % item["from"])
        self.status.set_text("Waiting for more files…")
        open_button = kiteui.pill_button("Open", compact=True)
        open_button.connect("clicked", lambda *_: open_uri(GLib.filename_to_uri(target, None)))
        item["row"].bar.hide()
        item["row"].get_child().pack_end(open_button, False, False, 0)
        open_button.show()
        notify("File received", "“%s” from %s is in Downloads." % (os.path.basename(target), item["from"]))

    def remove_part(self, item):
        source = self.received_file(item)
        if source:
            try:
                os.remove(source)
            except OSError:
                pass


# --------------------------------------------------------------------- send --
class Sender:
    """The Send window: a device, files, Send; one OBEX session while it sends."""

    def __init__(self, parent, devices, files=None):
        """DEVICES: [(address, name)] of the paired devices."""
        self.parent = parent
        self.service = None
        self.session = None
        self.queue = []
        self.current = None
        self.sid = 0
        self.sending = False
        self.files = list(files or [])
        self.dialog = base_dialog(parent, "Send files", "Choose a paired device and the files to send. The "
                                  "device may ask whether to accept them.", close_label="Cancel")
        self.send_button = self.dialog.add_button("Send", Gtk.ResponseType.OK)
        kiteui.add_class(self.send_button, "suggested-action")
        # (a long name is cut in the button, not wider than the window)
        self.devices = widgets.speak(widgets.dropdown(devices, devices[0][0] if devices else None), "Send to")
        head = kiteui.label("Send to", "kite-field-label")
        head.set_margin_top(6)
        self.dialog.box.pack_start(head, False, False, 0)
        self.dialog.box.pack_start(self.devices, False, False, 0)
        choose = kiteui.pill_button("Choose files…", icon="document-open-symbolic")
        choose.set_halign(Gtk.Align.START)
        choose.connect("clicked", self.on_choose)
        self.choose = choose
        self.dialog.box.pack_start(choose, False, False, 6)
        self.list = kiteui.Card()
        self.scroller = list_scroller(parent, self.list)
        self.dialog.box.pack_start(self.scroller, False, False, 0)
        self.folder = None              # copies that do not, while they are sent
        self.no_place = Gtk.CheckButton()
        self.no_place.add(kiteui.label("Leave out where the photos were taken", wrap=True))
        self.no_place.get_child().show()
        self.no_place.set_active(True)
        self.no_place.set_no_show_all(True)
        self.dialog.box.pack_start(self.no_place, False, False, 6)
        self.message = kiteui.label("", "kite-muted", wrap=True)
        self.message.set_no_show_all(True)
        self.dialog.box.pack_start(self.message, False, False, 0)
        self.rows = {}
        self.dialog.connect("response", self.on_response)
        self.fill()

    def run(self):
        self.dialog.show_all()

    def fill(self):
        self.list.clear()
        self.rows = {}
        for path in self.files:
            try:
                size = os.path.getsize(path)
            except OSError:
                size = 0
            row = file_row(os.path.basename(path), obex.size_words(size))
            row.size = size
            self.rows[path] = row
            self.list.add_row(row)
        widgets.show(self.scroller, bool(self.files))   # no empty frame before files are chosen
        self.send_button.set_sensitive(bool(self.files) and self.devices.get_active_id() is not None
                                       and not self.sending)
        files = list(self.files)

        def look():
            return any(place.found(p) for p in files), [p for p in files if place.unsure(p)]

        def looked(answer):
            any_placed, unsure = answer
            if self.dialog is not None and files == self.files:
                self.no_place.set_visible(any_placed)
                for path in unsure if not self.sending else ():
                    self.rows[path].set_subtitle("%s · May say where it was taken: this kind cannot be checked" % obex.size_words(self.rows[path].size))
        kiteui.run_async(look, looked, lambda _e: None)

    def say(self, text):
        self.message.set_text(text)
        self.message.set_visible(bool(text))

    def on_choose(self, _button):
        chooser = Gtk.FileChooserNative(title="Choose files to send", transient_for=self.dialog,
                                        action=Gtk.FileChooserAction.OPEN, accept_label="Choose")
        chooser.set_select_multiple(True)
        if chooser.run() == Gtk.ResponseType.ACCEPT:
            self.files = [p for p in chooser.get_filenames() if os.path.isfile(p)]
            self.fill()
        chooser.destroy()

    def on_response(self, _dialog, response):
        if response == Gtk.ResponseType.OK:
            self.dialog.stop_emission_by_name("response")
            if not self.sending:
                self.start()
            return
        self.stop()

    def start(self):
        address = self.devices.get_active_id()
        if not address or not self.files:
            return
        self.sending = True
        self.send_button.set_sensitive(False)
        self.choose.set_sensitive(False)
        self.devices.set_sensitive(False)
        self.say("Connecting to %s…" % self.devices.get_active_text())
        try:
            self.service = Service()
        except GLib.Error as e:
            self.failed("The session bus could not be reached: %s" % e.message)
            return
        self.queue = list(self.files)
        self.no_place.set_sensitive(False)
        args = GLib.Variant("(sa{sv})", (address, {"Target": GLib.Variant("s", "opp")}))
        self.service.call(OBEX_PATH, "org.bluez.obex.Client1", "CreateSession", args, "(o)", self.on_session,
                          timeout=60000)

    def on_session(self, value, error):
        if self.dialog is None:
            return
        if error is not None:
            self.failed("Could not connect: %s." % clean(error))
            return
        self.session = value[0]
        self.say("")
        self.next_file()

    def next_file(self):
        if self.dialog is None:
            return
        if not self.queue:
            self.done()
            return
        path = self.queue.pop(0)
        self.current = path
        self.rows[path].set_subtitle("Waiting for the device to accept…")
        if not self.no_place.get_active():
            self.send(path, path)
            return

        def copy():
            if not place.found(path):
                return path
            if self.folder is None:
                parent = os.path.join(GLib.get_user_cache_dir(), "kite")
                os.makedirs(parent, exist_ok=True)
                self.folder = tempfile.mkdtemp(prefix="send-", dir=parent)
            # two may have one name
            return place.without(path, os.path.join(tempfile.mkdtemp(dir=self.folder), os.path.basename(path)))

        def failed(error):
            if self.dialog is not None:
                self.rows[path].set_subtitle("Not sent: the place could not be left out (%s)" % (
                    getattr(error, "strerror", None) or error))
                self.next_file()
        kiteui.run_async(copy, lambda made: self.dialog is not None and self.send(path, made), failed)

    def send(self, path, what):
        """WHAT: PATH itself, or the copy that is sent for it."""

        def sent(value, error):
            if self.dialog is None:
                return
            if error is not None:
                self.rows[path].set_subtitle("Not sent: %s" % clean(error))
                self.next_file()
                return
            transfer = value[0]
            self.transfer = transfer
            self.sid = self.service.watch_transfer(transfer, lambda changed: self.on_progress(path, changed))

        self.service.call(self.session, "org.bluez.obex.ObjectPush1", "SendFile", GLib.Variant("(s)", (what,)),
                          "(oa{sv})", sent)

    def on_progress(self, path, changed):
        row = self.rows.get(path)
        if row is None or self.dialog is None:
            return
        if "Transferred" in changed:
            row.bar.set_fraction(obex.fraction(changed["Transferred"], row.size))
            row.set_subtitle(obex.progress_words(changed["Transferred"], row.size))
        status = changed.get("Status")
        if status == "complete":
            row.bar.set_fraction(1.0)
            row.set_subtitle("Sent")
        elif status == "error":
            row.set_subtitle("Not sent: the device refused it or the connection was lost")
        if status in ("complete", "error"):
            self.service.unwatch(self.sid)
            self.sid = 0
            self.next_file()

    def done(self):
        self.end_session()
        self.sending = False
        self.say("Done.")
        self.dialog.close_button.set_label("Close")
        self.choose.set_sensitive(True)
        self.devices.set_sensitive(True)

    def failed(self, text):
        self.end_session()
        self.sending = False
        self.say(text)
        self.choose.set_sensitive(True)
        self.devices.set_sensitive(True)
        self.send_button.set_sensitive(bool(self.files))

    def end_session(self):
        self.no_place.set_sensitive(True)
        folder, self.folder = self.folder, None
        if folder is not None:
            shutil.rmtree(folder, ignore_errors=True)
        if self.service is not None and self.session:
            self.service.call(OBEX_PATH, "org.bluez.obex.Client1", "RemoveSession",
                              GLib.Variant("(o)", (self.session,)), None, lambda *_: None)
        self.session = None

    def stop(self):
        if self.dialog is None:
            return
        if self.sending and self.service is not None and getattr(self, "transfer", None):
            self.service.call(self.transfer, TRANSFER, "Cancel", None, None, lambda *_: None)
        self.end_session()
        dialog, self.dialog = self.dialog, None
        dialog.destroy()
        service = self.service
        if service is not None:
            GLib.timeout_add(500, lambda: (service.close(), False)[1])


def clean(error):
    text = getattr(error, "message", str(error))
    if "GDBus.Error:" in text:
        text = text.split("GDBus.Error:", 1)[1].split(": ", 1)[-1]
    known = {"ServiceUnknown": "Bluetooth file transfer (obexd) is not running",
             "UnknownMethod": "Bluetooth file transfer is not ready on this computer (obexd cannot reach BlueZ)",
             "doesn't exist": "Bluetooth file transfer is not ready on this computer (obexd cannot reach BlueZ)",
             "Connection refused": "the device does not take files",
             "Host is down": "the device is out of reach or switched off",
             "Timed out": "the device did not answer in time",
             "Forbidden": "the device refused it"}
    for key, words in known.items():
        if key.lower() in text.lower():
            return words
    return text.strip().rstrip(".")


def open_uri(uri):
    try:
        Gio.AppInfo.launch_default_for_uri(uri, kiteui.launch_context())
    except GLib.Error:
        pass


def notify(title, body):
    """A notification from Settings (the shell shows it, and keeps it in the
    list above the calendar)."""
    app = Gio.Application.get_default()
    if app is None:
        return
    note = Gio.Notification.new(title)
    note.set_body(GLib.markup_escape_text(body))      # a device's and a file's name
    note.set_icon(Gio.ThemedIcon.new("bluetooth-symbolic"))
    app.send_notification(None, note)
