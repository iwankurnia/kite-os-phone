"""KiteOS's notification server (kiteshell.notify: the bus name, the list on
disk, Do not disturb, apps switched off) with a phone's behaviour: a note
stays alive for its sender until it is read or put away, a message can be
answered, and cards are phoneshell.headsup's, not the laptop's."""
from gi.repository import GLib

from kiteshell import notify

from . import log

if "inline-reply" not in notify.CAPABILITIES:
    notify.CAPABILITIES = notify.CAPABILITIES + ("inline-reply",)


class NoteServer:
    def __init__(self, app, on_new, on_change):
        self.on_new, self.on_change = on_new, on_change
        self.server = notify.start(app) or notify.server()
        self.server.store.show_max = 1 << 30            # none waits for a place on the screen
        self.server.put = self._put                     # no card of the laptop's
        self._close = self.server.close
        self.server.close = self._closed
        self.server.connect("history-changed", lambda *_a: self.on_change())
        action = app.lookup_action("do-not-disturb")
        if action is not None:
            action.connect("notify::state", lambda *_a: self.on_change())

    def _put(self, note):
        """A note came or changed while it is alive."""
        try:
            self.on_new(note)
        except Exception as e:
            log("notification: %s: %s" % (type(e).__name__, e))
        note.image = None                               # the list keeps its own small one: a sender may give 16 MB

    def _closed(self, note_id, reason):
        self._close(note_id, reason)
        if reason == notify.CLOSED:                     # its sender took it back: dealt with
            self.server.mark_read([note_id])

    def history(self):
        return self.server.history()

    def dnd(self):
        return self.server.store.dnd

    def set_dnd(self, on):
        action = self.server.app.lookup_action("do-not-disturb")
        if action is not None and bool(on) != self.dnd():
            action.change_state(GLib.Variant.new_boolean(bool(on)))

    def invoke(self, note_id, key="default"):
        """-> False: it says nowhere what a tap opens (Shell.show_app_of then opens its app)."""
        note = self.server.store.find(note_id)
        says = note is None or bool(note.file) or key in note.actions[::2]      # (one that is only in the list: notify sees to it)
        if key == "default" and not says and note.ringing:
            return True                                 # nothing to open: the tap must not take away the only way to stop it
        self.server.invoke(note_id, key)
        return says

    def reply(self, note_id, text):
        """Send TEXT to the app that asked for an answer (as KDE and GNOME's
        mobile shell do it: the signal NotificationReplied)."""
        self.server.emit_dbus("NotificationReplied", GLib.Variant("(us)", (note_id, text)))
        self.server.mark_read([note_id])

    def rings(self):
        """The newest that rings (an alarm, a call), or None. It goes when its sender takes it back, by no other way."""
        return next((n.record() for n in reversed(self.server.store.shown) if n.ringing), None)

    def is_ringing(self, note_id):
        note = self.server.store.find(note_id)
        return note is not None and note.ringing

    def dismiss(self, ids):
        self.server.dismiss_many([n for n in ids if not self.is_ringing(n)])

    def restore(self, records):
        """Undo of dismiss: back into the list (their senders have been told
        that they are gone, so they come back as read)."""
        store = self.server.store
        have = {r["id"] for r in store.past}
        kept = [dict(r, read=True) for r in records if r["id"] not in have]
        merged = sorted(list(store.past) + kept, key=lambda r: -r.get("time", 0))
        store.restore(merged)
        self.server.emit("history-changed")

    def mark_read(self, ids):
        self.server.mark_read(list(ids))
