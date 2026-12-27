"""Notifications of the service: missed calls, texts (with a reply field), a call
that goes on. The shell may start later than the service, or anew: what was not
delivered waits for it. And either may start anew, with the whole phone too, while the shell's list
keeps what was sent: which is whose stands in a file, or its buttons would reach nobody."""
import json
import os

from gi.repository import Gio, GLib

from . import conf

NAME, PATH = "org.freedesktop.Notifications", "/org/freedesktop/Notifications"


KEPT = 60                       # the shell's list is not longer


class Notes:
    def __init__(self, bus, acted):
        """ACTED(tag, action, words): a button, or words typed into the reply."""
        self.bus, self.acted = bus, acted
        self.file = os.path.join(conf.data_dir(), "notes.json")
        self.ids, self.waiting, self.busy = self._read(), {}, set()
        self.turns = dict.fromkeys(self.ids, True)
        self.there, self.reply = False, False
        bus.signal_subscribe(NAME, NAME, None, PATH, None, Gio.DBusSignalFlags.NONE, self._signal)
        Gio.bus_watch_name_on_connection(bus, NAME, Gio.BusNameWatcherFlags.NONE, self._came, self._went)

    def _came(self, *_):
        def known(bus, result):
            try:
                self.reply = "inline-reply" in bus.call_finish(result).unpack()[0]
            except GLib.Error:
                pass
            self.there = True
            waiting, self.waiting = self.waiting, {}
            for tag, note in waiting.items():
                self.show(tag, **note)
        self.bus.call(NAME, PATH, NAME, "GetCapabilities", None, GLib.VariantType.new("(as)"),
                      Gio.DBusCallFlags.NONE, 3000, None, known)

    def _went(self, *_):
        self.there = False
        self.busy = set()

    def _read(self):
        try:
            with open(self.file, encoding="utf-8") as f:
                return {str(tag): int(number) for tag, number in json.load(f).items()}
        except (OSError, ValueError, TypeError, AttributeError):
            return {}

    def _keep(self):
        while len(self.ids) > KEPT:
            self.ids.pop(next(iter(self.ids)))
        try:
            with open(self.file + ".new", "w", encoding="utf-8") as f:
                json.dump(self.ids, f)
            os.replace(self.file + ".new", self.file)
        except OSError:                             # no room: they work as long as this service runs
            pass

    def show(self, tag, title, body, icon, actions=(), desktop="kite-calls", category="", urgency=1, quiet=False,
             resident=False, reply=None, private=True):
        """TAG names it: another with the same tag takes its place. ACTIONS are
        (key, words). REPLY: the words of the reply button."""
        self.turns[tag] = True
        if not self.there or tag in self.busy:      # its number is not known yet: the newest words follow
            self.waiting[tag] = dict(title=title, body=body, icon=icon, actions=actions, desktop=desktop, category=category,
                                     urgency=urgency, quiet=quiet, resident=resident, reply=reply, private=private)
            return
        buttons = ["default", "Open"]
        if reply:
            buttons += ["inline-reply" if self.reply else "reply", reply]
        for key, words in actions:
            buttons += [key, words]
        hints = {"desktop-entry": GLib.Variant("s", desktop), "category": GLib.Variant("s", category),
                 "urgency": GLib.Variant("y", urgency), "resident": GLib.Variant("b", resident),
                 # the lock screen shows only who, when the owner wants it so
                 "x-kite-private": GLib.Variant("b", private)}
        if quiet:
            hints["x-kite-quiet"] = GLib.Variant("b", True)
        if reply:
            hints["x-kde-reply-placeholder-text"] = GLib.Variant("s", "Reply")
            hints["x-kite-lasting"] = GLib.Variant("b", True)       # (_read: the number is known after a restart, too)
        def sent(bus, result):
            self.busy.discard(tag)
            newer = self.waiting.pop(tag, None)
            try:
                number = bus.call_finish(result).unpack()[0]
            except GLib.Error:
                number = 0
            if tag not in self.turns:               # taken back while it was on its way
                if number:
                    self._close(number)
                return
            if number and self.ids.get(tag) != number:
                self.ids[tag] = number
                self._keep()
            if newer is not None:
                self.show(tag, **newer)
        self.busy.add(tag)
        self.bus.call(NAME, PATH, NAME, "Notify", GLib.Variant("(susssasa{sv}i)", (
            {"kite-messages": "Messages", "kite-clock": "Clock"}.get(desktop, "Phone"), self.ids.get(tag, 0), icon, title, _escape(body), buttons, hints,
            0 if resident else -1)), GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE, 5000, None, sent)

    def drop(self, tag):
        self.waiting.pop(tag, None)
        self.turns.pop(tag, None)
        number = self.ids.pop(tag, None)
        if number:
            self._keep()
            self._close(number)

    def _close(self, number):
        self.bus.call(NAME, PATH, NAME, "CloseNotification", GLib.Variant("(u)", (number,)), None,
                      Gio.DBusCallFlags.NO_AUTO_START, 3000, None, None)

    def _signal(self, _bus, _sender, _path, _interface, signal, parameters):
        values = parameters.unpack()
        tag = next((t for t, n in self.ids.items() if n == values[0]), None) if values else None
        if tag is None:
            return
        if signal == "ActionInvoked":
            self.acted(tag, values[1], None)
        elif signal == "NotificationReplied":
            self.acted(tag, "reply", values[1])


def _escape(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
