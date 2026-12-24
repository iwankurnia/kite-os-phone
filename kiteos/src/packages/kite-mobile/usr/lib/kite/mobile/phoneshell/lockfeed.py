"""What the lock screen may know. It is a program of its own, so it asks the
shell, and the shell decides: with private content hidden the words of a
notification never leave this process.

    org.kiteos.PhoneShell1 at /org/kiteos/PhoneShell1, on the session bus:
        Notes() -> s        JSON, phoneshell.notes.for_lock()
        Glance() -> s       JSON, [["weather", {...}], ...]
        Unlocked(u note)    the lock screen was opened by tapping that notification (0: none)
        signal NotesChanged"""
import json

from gi.repository import Gio, GLib

from kiteshell import shellconf

from . import glance, notes

PATH = "/org/kiteos/PhoneShell1"
NAME = "org.kiteos.PhoneShell1"
XML = """<node><interface name="org.kiteos.PhoneShell1">
<method name="Notes"><arg type="s" direction="out"/></method>
<method name="Glance"><arg type="s" direction="out"/></method>
<method name="Unlocked"><arg type="u" direction="in"/></method>
<signal name="NotesChanged"/></interface></node>"""


class Feed:
    def __init__(self, shell, bus):
        self.shell, self.bus = shell, bus
        node = Gio.DBusNodeInfo.new_for_xml(XML)
        bus.register_object(PATH, node.interfaces[0], self._call, None, None)
        shell.notes.server.connect("history-changed", lambda *_a: self._tell())

    def _tell(self):
        if self.shell.locked:
            self.bus.emit_signal(None, PATH, NAME, "NotesChanged", None)

    def notes(self):
        content = shellconf.get("lock_notifications") or "hide"
        private = set((shellconf.get("lock_private") or "").split(","))
        return notes.for_lock(self.shell.notes.history(), content if content in notes.CONTENT else "hide", private)

    def _call(self, _bus, _sender, _path, _interface, method, params, invocation):
        try:
            if method == "Notes":
                invocation.return_value(GLib.Variant("(s)", (json.dumps(self.notes()),)))
            elif method == "Glance":
                invocation.return_value(GLib.Variant("(s)", (json.dumps(glance.Glance.lines()),)))
            elif method == "Unlocked":
                note_id = params.unpack()[0]
                invocation.return_value(None)
                record = next((r for r in self.shell.notes.history() if r["id"] == note_id), None)
                if record is not None:
                    self.shell.notes.invoke(note_id)
                    self.shell.show_app_of(record)
        except Exception as e:
            invocation.return_dbus_error("org.kiteos.PhoneShell1.Failed", str(e))
