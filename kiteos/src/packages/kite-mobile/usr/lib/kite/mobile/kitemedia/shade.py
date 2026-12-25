"""What an app says in the notification shade while it is not on the screen:
how far a copy is, that it is done, that a question waits.

    line = Line("Files", "kite-files", on_open=window.present)
    line.show("Copying 12 items", "340 MB of 1.2 GB", value=28, actions=[("stop", "Stop", job.stop)])
    line.close()

One line is one notification that changes in place (org.freedesktop.
Notifications, replaces_id). A line with a value is quiet: KiteOS shows no
pop-up for it. Updates at most once a second are the caller's to keep.
"""
from gi.repository import Gio, GLib

NAME, PATH = "org.freedesktop.Notifications", "/org/freedesktop/Notifications"


class Line:
    def __init__(self, app_name, desktop, on_open=None, icon=None):
        self.app_name, self.desktop, self.icon = app_name, desktop, icon or desktop
        self.on_open = on_open
        self.id = 0
        self.asked = self.again = None
        self.wanted = False
        self.actions = {}
        self.bus = None
        self.link = 0

    def _connect(self):
        if self.bus is None:
            try:
                self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            except GLib.Error:
                return False
            self.link = self.bus.signal_subscribe(NAME, NAME, None, PATH, None, Gio.DBusSignalFlags.NONE, self._signal)
        return True

    def show(self, title, text="", value=None, actions=(), quiet=None, file=None):
        """QUIET: no pop-up (default: only when there is a VALUE, 0 to 100)."""
        if not self._connect():
            return
        self.wanted = True
        if self.asked:                          # the number of the first one is not known yet
            self.again = (title, text, value, actions, quiet, file)
            return
        from kitefiles import names
        title, text = names.shown(title), GLib.markup_escape_text("\n".join(names.shown(t) for t in text.split("\n")))
        # (escaped: the shade understands markup, and a file may be called "<a href=...>")
        self.actions = {key: callback for key, _words, callback in actions}
        words = ["default", "Open"] if self.on_open else []
        for key, name, _callback in actions:
            words += [key, name]
        quiet = value is not None if quiet is None else quiet
        hints = {"desktop-entry": GLib.Variant("s", self.desktop), "urgency": GLib.Variant("y", 0 if quiet else 1)}
        if value is not None:
            hints["value"] = GLib.Variant("i", int(max(0, min(100, value))))
            hints["resident"] = GLib.Variant("b", True)
        if quiet:
            hints["x-kite-quiet"] = GLib.Variant("b", True)
        if file:
            hints["x-kite-file"] = GLib.Variant("s", file)
        self.asked = True
        self.bus.call(NAME, PATH, NAME, "Notify",
                      GLib.Variant("(susssasa{sv}i)", (self.app_name, self.id, self.icon, title, text, words, hints,
                                                       0 if value is not None else -1)),
                      GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE, 3000, None, self._shown)

    def _shown(self, bus, result):
        self.asked = None
        try:
            self.id = bus.call_finish(result).unpack()[0]
        except GLib.Error:
            self.again = None
            return
        again, self.again = self.again, None
        if not self.wanted:
            self.close()
        elif again:
            self.show(*again)

    def _signal(self, _bus, _sender, _path, _iface, name, params, *_data):
        args = params.unpack()
        if not args or args[0] != self.id or not self.id:
            return
        if name == "ActionInvoked":
            callback = self.on_open if args[1] == "default" else self.actions.get(args[1])
            if callback:
                callback()
        elif name == "NotificationClosed":
            self.id = 0

    def close(self):
        self.wanted, self.again = False, None
        if self.id and self.bus is not None:
            self.bus.call(NAME, PATH, NAME, "CloseNotification", GLib.Variant("(u)", (self.id,)), None,
                          Gio.DBusCallFlags.NO_AUTO_START, 1000, None, None)
            self.id = 0
