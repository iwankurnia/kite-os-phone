"""Moving over from an old Android phone: the steps, and taking in the files of texts and calls (oldphone.py, store.bring).

What is in a file is counted and shown before anything of it is added; all of it can be undone. The work is done off the
main loop, with a connection of its own, in steps between which a call or a text that comes is written as always."""
import os
import sqlite3
import time

import kitemobile  # noqa: F401  (says where the next one is)
import kitedate
from . import contactsui, oldphone, store, ui
from .ui import GAP, GLib, Gtk, km


def count(number, one, many=None):
    return "%s %s" % ("{:,}".format(number), one if number == 1 else many or one + "s")


def both(*words):
    words = [w for w in words if w]
    return " and ".join(words) if len(words) < 3 else ", ".join(words[:-1]) + " and " + words[-1]


class MovePage(km.Page):
    def __init__(self, window):
        super().__init__("From an Android phone" if km.text_scale() < 1.3 else "Old phone")
        self.of = window
        self.add(km.Label("The old phone writes files, this one reads them. Nothing goes over the internet for it, and the old phone keeps "
                          "everything.", use="body", lines=6),
                 km.Section("Contacts"),
                 km.Card(km.Row("On the old phone", "Contacts, then Fix and manage or Settings, then Export to file. It writes a file ending in .vcf",
                                icon="phone-symbolic", lines=6),
                         km.Row("Open the contacts file", icon="document-import-symbolic", on_activate=lambda: contactsui.choose_file(self.of))),
                 km.Section("Texts and calls"),
                 km.Card(km.Row("On the old phone", "Install the free app SMS Backup & Restore and let it back up messages and call logs. It writes two "
                                "files, sms-….xml and calls-….xml. Take the kind that is not a .zip and has no password", icon="phone-symbolic", lines=8),
                         km.Row("Open a file of texts or calls", icon="document-import-symbolic", on_activate=self.choose)),
                 km.Label("Words come over, pictures in them do not, and no groups. The same file twice makes nothing double.", use="second", lines=4),
                 km.Section("Photos, music and files"),
                 km.Card(km.Row("Open Files", "Copy them from the memory card", icon="folder-symbolic", on_activate=lambda: ui.start(["kite-files"]))),
                 km.Section("How the files get here"),
                 km.Card(km.Row("Memory card or USB stick", "Let the old phone save to it, then put it into this one", icon="media-flash-symbolic", lines=4),
                         km.Row("Bluetooth", "Good for the small files: contacts, texts and calls. First tap Receive files there", icon="bluetooth-symbolic", lines=4,
                                on_activate=lambda: ui.start(["kite-settings", "bluetooth"]))))

    def choose(self):
        path = contactsui.ask_file(self.of, "Texts or calls", "Backups (.xml)", ("*.xml", "*.XML"))
        if path:
            GLib.idle_add(lambda: Taking(self.of, path) and False)


class Taking:
    """One file: read, asked about, added, undone."""

    def __init__(self, window, path):
        self.of, self.path, self.stopped, self.last = window, path, False, 0.0
        self.wait("Reading the file", lambda: oldphone.read(path, window.phone.region, lambda: self.stopped), self.ask)

    # -- off the main loop, with a sheet that says so
    def wait(self, title, work, done):
        self.stopped = False
        self.said = km.Label("One moment", use="body", lines=2)
        ring = Gtk.Spinner()
        ring.set_size_request(km.ICON, km.ICON)
        ring.start()
        line = Gtk.Box(spacing=km.MARGIN)
        line.pack_start(ring, False, False, 0)
        line.pack_start(self.said, True, True, 0)
        sheet = self.sheet = km.Sheet(self.of, title, close_button=False, dismiss=False)
        sheet.add(line)
        sheet.set_foot(km.BigButton("Stop", self.stop, kind="plain"))
        sheet.open()

        def over(call, *what):
            sheet.close()
            GLib.timeout_add(300, lambda: call(*what) and False)
        ui.kiteui.run_async(work, lambda found: over(done, found), lambda error: over(self.failed, error))

    def stop(self):
        self.stopped = True
        self.said.set_text("Stopping")

    def failed(self, error):
        if self.stopped:
            return
        if isinstance(error, oldphone.NotOne):
            ui.tell(self.of, "This file does not come over", "%s It should be one that the app SMS Backup & Restore wrote, ending in .xml." % error)
        elif isinstance(error, sqlite3.Error):
            ui.tell(self.of, "Not everything was added", "There may be no room left on the phone. Free some space, then open the file again: "
                    "what is here already stays single.")
        else:
            ui.tell(self.of, "That file cannot be read", "Copy it anew from the old phone, then try again.")

    # -- what is in it
    def ask(self, found):
        texts, calls = found.texts, found.calls
        left = both(count(found.pictures, "picture") if found.pictures else "", count(found.groups, "text to a group", "texts to groups") if found.groups else "",
                    count(found.drafts, "draft") if found.drafts else "", count(found.unread, "entry", "entries") + " that cannot be read" if found.unread else "")
        if not texts and not calls:
            ui.tell(self.of, "Nothing to bring over", ("There is only this in the file, which stays behind: %s." % left) if left else "The file is empty.")
            return
        rows = []
        for what, many, times in (("text", texts, [t.time for t in texts]), ("call", calls, [c.start for c in calls])):
            if many:
                people = len({self.of.phone.store().key(t.number) for t in many})
                rows.append(km.Row(count(len(many), what), "With %s, %s" % (count(people, "number"), self.span(min(times), max(times))), lines=3))
        sheet = km.Sheet(self.of, "Add %s?" % both(count(len(texts), "text") if texts else "", count(len(calls), "call") if calls else ""),
                         text="What is on this phone already stays, and nothing gets double.")
        sheet.add(km.Card(*rows))
        if left or found.cut:
            sheet.add(km.Card(*([km.Row("Stays behind", left, icon="dialog-information-symbolic", lines=5)] if left else []),
                              *([km.Row("The file is damaged", "It ends too early. This is what stands before that", icon="dialog-warning-symbolic", lines=4)]
                                if found.cut else [])))
        foot = Gtk.Box(spacing=GAP, homogeneous=True)
        foot.pack_start(km.BigButton("Not now", sheet.close, kind="plain"), True, True, 0)
        foot.pack_start(km.BigButton("Add", lambda: (sheet.close(), GLib.timeout_add(300, lambda: self.add(found) and False))), True, True, 0)
        sheet.set_foot(foot)
        sheet.open()

    @staticmethod
    def span(first, last):
        first, last = (kitedate.month(*time.localtime(t / 1000)[:2]) for t in (first, last))
        return first if first == last else "from %s to %s" % (first, last)

    def add(self, found):
        file, region, total = self.of.phone.store().file, self.of.phone.region, len(found.texts) + len(found.calls)

        def told(done):
            now = time.monotonic()
            if now - self.last > .25:
                self.last = now
                GLib.idle_add(lambda: self.stopped or self.said.set_text("%d of %d" % (done, total)) and False)
            return not self.stopped

        def work():
            book = store.Store(file, region)                # a connection of this thread's own
            try:
                if book.temporary:
                    raise sqlite3.OperationalError("no room")
                return book.bring(found.texts, found.calls, told)
            finally:
                book.close()
        self.wait("Adding", work, self.added)

    def added(self, ids):
        texts, calls = ids
        self.tell_all()
        if not texts and not calls:
            if not self.stopped:
                ui.tell(self.of, "Nothing new", "All of it is here already.")
            return
        words = both(count(len(texts), "text") if texts else "", count(len(calls), "call") if calls else "")
        self.of.snack(("Stopped. %s added" if self.stopped else "%s added") % words, undo=lambda: self.undo(texts, calls))

    def undo(self, texts, calls):
        file, region = self.of.phone.store().file, self.of.phone.region

        def work():
            book = store.Store(file, region)
            try:
                for at in range(0, len(texts), 400):        # in steps, as they came
                    book.delete_texts(texts[at:at + 400])
                for at in range(0, len(calls), 400):
                    book.delete_calls(calls[at:at + 400])
            finally:
                book.close()
        ui.kiteui.run_async(work, lambda _r: self.tell_all(), self.failed)

    def tell_all(self):
        self.of.phone.texts_changed(0)
        self.of.phone.log_changed()


def show(window):
    if not isinstance(window.stack.top_page(), MovePage):
        window.push(MovePage(window))
