"""Background work with a progress card at the bottom of the window: copy,
move, delete for ever, trash, empty trash, extract, compress, and the drive
jobs (format, check, repair). The work
runs on a thread; its questions (a name clash, an error) are asked on the
main loop while the thread waits. A 250 ms timer updates the card only while
a job runs."""
import os
import threading
import time

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402
from kiteapps import awake  # noqa: E402

from . import dialogs, engine, journal, names, trash  # noqa: E402


def _ask_on_main(fn, *args):
    """Run FN(*args, reply) on the main loop and wait for reply(value)."""
    box = {}
    done = threading.Event()

    def reply(value):
        box["v"] = value
        done.set()

    GLib.idle_add(lambda: (fn(*args, reply), False)[1])
    done.wait()
    return box.get("v")


class Card(Gtk.Box):
    """One job's progress card."""

    def __init__(self, title, on_cancel):
        super().__init__(spacing=12)
        kiteui.add_class(self, "kite-card", "kite-files-job")
        self.icon = kiteui.icon_image("folder-copy-symbolic", 20)
        self.icon.set_valign(Gtk.Align.CENTER)
        self.pack_start(self.icon, False, False, 0)
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.title = kiteui.label(title, "kite-row-title", ellipsize=True)
        self.bar = Gtk.ProgressBar()
        self.bar.set_valign(Gtk.Align.CENTER)
        self.detail = kiteui.label("", "kite-muted", "kite-small", ellipsize=True)
        col.pack_start(self.title, False, False, 0)
        col.pack_start(self.bar, False, False, 0)
        col.pack_start(self.detail, False, False, 0)
        self.pack_start(col, True, True, 0)
        self.cancel_button = kiteui.round_button("window-close-symbolic", "Cancel", compact=True)
        self.cancel_button.set_valign(Gtk.Align.CENTER)
        self.cancel_button.connect("clicked", lambda *_: on_cancel())
        self.pack_end(self.cancel_button, False, False, 0)


class JobManager:
    """Owned by a window; DOCK is the box at the bottom the cards go in."""

    def __init__(self, window, dock):
        self.window = window
        self.dock = dock
        self.jobs = []
        self.timer = 0
        self.awake = None
        self.asking = 0             # jobs that wait for an answer

    # ------------------------------------------------------------ helpers --
    def _start(self, title, icon, work, progress, cancel, done, verb):
        card = Card(title, cancel.set)
        card.icon.set_from_icon_name(icon, Gtk.IconSize.BUTTON)
        rec = {"card": card, "progress": progress, "cancel": cancel, "verb": verb,
               "samples": [], "shown": False, "started": time.monotonic()}
        self.jobs.append(rec)
        # Quick jobs never flash a card: it appears after 400 ms.
        GLib.timeout_add(400, self._show_card, rec)

        def runner():
            try:
                result = work()
                error = None
            except engine.Cancelled:                     # the person's own wish: nothing to say
                result, error = None, None
            except Exception as e:                       # shown, never lost
                result, error = None, e
            GLib.idle_add(self._finished, rec, result, error, done)

        threading.Thread(target=runner, daemon=True).start()
        if not self.timer:
            self.timer = GLib.timeout_add(250, self._tick)

    def _show_card(self, rec):
        if rec in self.jobs and not rec["shown"]:
            rec["shown"] = True
            self._stay_awake()
            self.dock.pack_start(rec["card"], False, False, 0)
            rec["card"].show_all()
            self.dock.show()
            self._update(rec)
        return False

    def _stay_awake(self):
        """No sleep for being idle while a job that takes time goes on; one
        that waits for an answer does not hold the computer awake."""
        shown = [rec for rec in self.jobs if rec["shown"]]
        if len(shown) > self.asking:
            if self.awake is None:
                self.awake = awake.Work("Files", shown[0]["card"].title.get_text())
        elif self.awake is not None:
            self.awake.done()
            self.awake = None

    def _asked(self, reply):
        """A question is up until the returned reply is called."""
        self.asking += 1
        self._stay_awake()

        def answered(value):
            self.asking -= 1
            self._stay_awake()
            reply(value)
        return answered

    def _tick(self):
        for rec in self.jobs:
            if rec["shown"]:
                self._update(rec)
        if not self.jobs:
            self.timer = 0
            return False
        return True

    def _update(self, rec):
        p = rec["progress"]
        card = rec["card"]
        if p is None:
            card.bar.pulse()
            return
        describe = getattr(p, "describe", None)       # a drive job (udisks.Progress): its own words
        if describe is not None:
            fraction, words = describe()
            if fraction is None:
                card.bar.pulse()
            else:
                card.bar.set_fraction(fraction)
            card.detail.set_text(words)
            return
        if p.phase == "counting":
            card.bar.pulse()
            card.detail.set_text("Getting ready…")
            return
        if p.phase == "writing":
            card.bar.pulse()
            card.detail.set_text("Writing the last of it to the drive. Leave it in until this is gone.")
            return
        card.bar.set_fraction(p.fraction())
        now = time.monotonic()
        samples = rec["samples"]
        samples.append((now, p.done_bytes))
        while len(samples) > 2 and now - samples[0][0] > 3:
            samples.pop(0)
        if p.total_bytes:
            speed = 0
            if len(samples) > 1 and samples[-1][0] > samples[0][0]:
                speed = (samples[-1][1] - samples[0][1]) / (samples[-1][0] - samples[0][0])
            parts = ["%s of %s" % (names.format_size(p.done_bytes), names.format_size(p.total_bytes))]
            if p.total_items > 20:
                parts.insert(0, "{:,} of {:,} items".format(min(p.done_items, p.total_items), p.total_items))
            if speed > 0:
                parts.append(names.format_speed(speed))
                parts.append(names.format_eta((p.total_bytes - p.done_bytes) / speed))
            card.detail.set_text(" · ".join(parts))
        else:
            card.detail.set_text("%d of %d items" % (min(p.done_items, p.total_items), p.total_items))

    def _finished(self, rec, result, error, done):
        if rec in self.jobs:
            self.jobs.remove(rec)
        self._stay_awake()
        card = rec["card"]
        if card.get_parent() is not None:
            self.dock.remove(card)
        card.destroy()
        if not self.dock.get_children():
            self.dock.hide()
        if getattr(error, "quiet", False):          # who asked for the work asks the person
            pass
        elif error is not None:
            kiteui.message(self.window, "Could not %s" % rec["verb"], str(error), error=True)
        elif result is not None and getattr(result, "trouble", ""):
            kiteui.message(self.window, "Could not %s" % rec["verb"], result.trouble, error=True)
        elif result is not None and getattr(result, "failed", None):
            failed = result.failed
            lines = ["• %s: %s" % (names.base(p), m) for p, m in failed[:8]]
            if len(failed) > 8:
                lines.append("and %d more" % (len(failed) - 8))
            kiteui.message(self.window, "Some items could not be %s" % _past(rec["verb"]),
                           "\n".join(lines), error=True)
        if done is not None:
            done(result, error)
        return False

    def busy(self):
        return bool(self.jobs)

    def cancel_all(self):
        for rec in self.jobs:
            rec["cancel"].set()

    # -------------------------------------------------------------- jobs ---
    def transfer(self, op, sources, dest, done=None, instead=None):
        """Copy or move SOURCES into DEST (None: Duplicate). INSTEAD: the
        interrupted one (journal.Entry) that goes on with this. False when it
        cannot even begin (said why)."""
        why = engine.check_sources(op, sources, dest)
        if why:
            kiteui.message(self.window, "Cannot %s" % op, why, error=True)
            return False
        cancel = threading.Event()

        def ask(clash):
            return _ask_on_main(self._ask_conflict, clash)
        job = engine.Job(op, sources, dest,
                         ask_conflict=journal.answer(instead, ask, cancel) if instead is not None else ask,
                         ask_error=lambda p, m: _ask_on_main(self._ask_error, op, p, m),
                         cancel=cancel)
        where = names.base(dest) if dest else "the same folder"
        count = _items(sources)
        title = "%s %s to %s" % ("Moving" if op == "move" else "Copying", count, where or "/")
        if dest is None:
            title = "Duplicating %s" % count
        icon = "folder-move-symbolic" if op == "move" else "edit-copy-symbolic"
        self._start(title, icon, lambda: journal.written(op, sources, dest, job.run, instead), job.progress, cancel, done, op)
        return True

    def delete(self, paths, done=None):
        cancel = threading.Event()
        job = engine.DeleteJob(paths, ask_error=lambda p, m: _ask_on_main(self._ask_error, "delete", p, m),
                               cancel=cancel)
        self._start("Deleting %s" % _items(paths), "edit-delete-symbolic", job.run, job.progress, cancel,
                     done, "delete")

    def trash(self, paths, done=None):
        cancel = threading.Event()
        progress = engine.Progress()
        progress.total_items = len(paths)
        progress.phase = "working"

        def work():
            res = engine.Result()
            res.items = []               # the trash Items, so Undo can put them back
            no_trash = []
            for p in paths:
                if cancel.is_set():
                    res.cancelled = True
                    break
                progress.current = os.path.basename(p)
                try:
                    item = trash.trash(p)
                    res.created.append(item.path)
                    res.items.append(item)
                except OSError as e:
                    if trash.why_not(e):
                        no_trash.append(p)
                        res.why_no_trash = trash.why_not(e)
                    else:
                        res.failed.append((p, engine._message(e)))
                progress.done_items += 1
            res.no_trash = no_trash
            return res
        self._start("Moving %s to the Trash" % _items(paths), "user-trash-symbolic", work, progress, cancel,
                    done, "move to the Trash")

    def run(self, title, icon, verb, work, done=None):
        """Any other work (extract, compress, empty trash): WORK(cancel)."""
        cancel = threading.Event()
        self._start(title, icon, lambda: work(cancel), None, cancel, done, verb)

    def task(self, title, icon, verb, work, progress=None, cancel=None, done=None):
        """Work with its own PROGRESS (an object with describe() -> (fraction
        or None, words)) and CANCEL (anything with set() and is_set()), as
        the drive jobs have (drivetools.py): WORK(cancel)."""
        cancel = cancel if cancel is not None else threading.Event()
        self._start(title, icon, lambda: work(cancel), progress, cancel, done, verb)

    # ---------------------------------------------------------- questions --
    def _ask_conflict(self, c, reply):
        ConflictDialog(self.window, c, self._asked(reply)).present()

    def _ask_error(self, op, path, message, reply):
        reply = self._asked(reply)
        verb = {"copy": "copy", "move": "move", "delete": "delete"}.get(op, op)
        dialog = Gtk.MessageDialog(transient_for=self.window, modal=True,
                                   message_type=Gtk.MessageType.ERROR,
                                   text="Could not %s “%s”" % (verb, names.base(path)),
                                   secondary_text=message)
        dialog.add_button("Cancel", 1)
        dialog.add_button("Skip all", 2)
        dialog.add_button("Skip", 3)
        kiteui.add_class(dialog.add_button("Try again", 4), "suggested-action")
        dialog.set_default_response(3)
        kiteui.dialog_look(dialog)
        answers = {1: engine.CANCEL, 2: engine.SKIP_ALL, 3: engine.SKIP, 4: engine.RETRY}

        def respond(d, r):
            d.destroy()
            reply(answers.get(r, engine.CANCEL))
        dialog.connect("response", respond)
        dialog.show_all()


def _items(paths):
    if len(paths) == 1:
        return "“%s”" % names.base(paths[0].rstrip("/"))
    return "%d items" % len(paths)


def _past(verb):
    return {"copy": "copied", "move": "moved", "delete": "deleted",
            "move to the Trash": "moved to the Trash", "restore": "put back",
            "empty the Trash": "deleted"}.get(verb, verb + "ed")


class ConflictDialog(Gtk.Dialog):
    """'Same name already in Documents': what is there and what is coming in,
    side by side, then Replace / Keep both / Skip and 'do the same for the
    other clashes'."""

    def __init__(self, parent, c, reply):
        super().__init__(transient_for=parent, modal=True, title="Same name")
        kiteui.add_class(self, "kite-files-conflict")
        kiteui.dialog_look(self)
        self.reply = reply
        self.c = c
        self.set_default_size(520, -1)
        self.set_resizable(False)
        area = dialogs.column(self, 520, 14)

        folder = names.base(c.folder) or names.shown(c.folder)
        what = "folder" if c.dst_is_dir else "link" if c.dead_link else "file"
        area.pack_start(kiteui.label("A %s with this name is already in %s" % (what, folder),
                                     "kite-title", "small", wrap=True), False, False, 0)
        # just the name; from the second clash on, how many so far (A4-26, A1-28)
        line = names.shown(c.name)
        if c.index > 1:
            line = "%s · %d files with the same name so far" % (line, c.index)
        area.pack_start(kiteui.label(line, "kite-muted", ellipsize=True), False, False, 0)
        row = Gtk.Box(spacing=10, homogeneous=True)
        newer = c.newer()
        row.pack_start(self._side("Already there", c.dst_is_dir, c.dst_size, c.dst_mtime, newer == "dst"),
                       True, True, 0)
        incoming = "Moving in" if c.op == "move" else "Copying in"
        row.pack_start(self._side(incoming, c.src_is_dir, c.src_size, c.src_mtime, newer == "src"),
                       True, True, 0)
        area.pack_start(row, False, False, 0)
        if c.kind == "folder":
            area.pack_start(kiteui.label("Merge puts the contents together; you are asked again "
                                         "about each file that clashes inside.", "kite-muted", wrap=True),
                            False, False, 0)
        elif c.kind == "file" and c.src_size == c.dst_size and abs(c.src_mtime - c.dst_mtime) < 2:
            area.pack_start(kiteui.label("Same size and date: most likely the same file.",
                                         "kite-muted", wrap=True), False, False, 0)
        elif c.dead_link:
            area.pack_start(kiteui.label("What is there is a link that leads nowhere now. If it leads to your "
                                         "external disk, connect that first: the folder may be there. Replace puts "
                                         "this one in its place.", "kite-muted", wrap=True), False, False, 0)
        elif c.kind == "mixed":
            area.pack_start(kiteui.label("One is a folder and one is a file, so it cannot be replaced.",
                                         "kite-muted", wrap=True), False, False, 0)
        self.all = Gtk.CheckButton(label="Do the same for any other files with the same name")
        area.pack_start(self.all, False, False, 0)

        self.add_button("Stop", 0)
        self.add_button("Skip", 1)
        keep = self.add_button("Keep both", 2)
        if engine.REPLACE in c.choices:
            # Replace is never the default: Enter must not overwrite a file.
            self.add_button("Replace", 3)
            kiteui.add_class(keep, "suggested-action")
            self.set_default_response(2)
        elif engine.MERGE in c.choices:
            kiteui.add_class(self.add_button("Merge", 4), "suggested-action")
            self.set_default_response(4)
        else:
            self.set_default_response(2)
        self.connect("response", self._respond)
        self.show_all()

    def _side(self, title, is_dir, size, mtime, is_newer):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        kiteui.add_class(box, "kite-card", "kite-files-compare")
        box.pack_start(kiteui.label(title, "kite-section"), False, False, 0)     # sentence case (A4-25)
        box.pack_start(kiteui.label("Folder" if is_dir else names.format_size(size)), False, False, 0)
        box.pack_start(kiteui.label(names.format_date(mtime)), False, False, 0)
        tag = kiteui.label("Newer" if is_newer else "", "kite-chip", "accent")
        tag.set_no_show_all(not is_newer)
        box.pack_start(tag, False, False, 0)
        return box

    def _respond(self, _d, response):
        answer = {0: engine.CANCEL, 1: engine.SKIP, 2: engine.KEEP, 3: engine.REPLACE,
                  4: engine.MERGE}.get(response, engine.CANCEL)
        for_all = self.all.get_active()
        reply, self.reply = self.reply, None
        self.destroy()
        if reply is not None:
            reply((answer, for_all))

