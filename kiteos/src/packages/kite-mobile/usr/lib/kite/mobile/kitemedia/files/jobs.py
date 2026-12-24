"""Copies and other long work, belonging to the app and not to a window: a copy
goes on when Files is left or closed, shows how far it is in the notification
shade, and is offered again after a power cut (journal.py).

The copying itself is kitefiles.engine, unchanged. What is added around it:
room is looked at before the first byte; a card that was pulled out ends the
copy with one sentence, not one question a file; and what went to a card or
stick is written out to it before "Copied" is said.
"""
import ctypes
import os
import threading
import time

import kitemobile as km
from gi.repository import GLib

from kiteapps import awake
from kitefiles import engine, names, trash

from ..shade import Line
from . import journal

SHOW_AFTER = 400                # ms: what is quicker shows nothing


class Trouble(Exception):
    """In words for the person."""


class Gone(Trouble):
    """The storage a copy worked on is not there any more."""


class Job:
    """One piece of work, as the screens see it."""

    def __init__(self, title, icon, verb, progress, cancel):
        self.title, self.icon, self.verb = title, icon, verb
        self.progress, self.cancel = progress, cancel
        self.started = time.monotonic()
        self.samples = []
        self.shown = False
        self.stage = None                       # words instead of numbers
        self.drives = ()                        # the device numbers it works on
        self.hold = awake.Work("kite-files", title) if hasattr(awake, "Work") else None

    def fraction(self):
        """0 to 1, or None while nobody knows."""
        p = self.progress
        if p is None or self.stage or p.phase == "counting":
            return None
        return p.fraction()

    def words(self):
        p = self.progress
        if self.cancel.is_set():
            return "Stopping…"
        if self.stage:
            return self.stage
        if p is None:
            return ""
        if p.phase == "counting":
            return "Getting ready…"
        if not p.total_bytes:
            return "{:,} of {:,}".format(min(p.done_items, p.total_items), p.total_items)
        now = time.monotonic()
        self.samples.append((now, p.done_bytes))
        while len(self.samples) > 2 and now - self.samples[0][0] > 4:
            self.samples.pop(0)
        words = "%s of %s" % (names.format_size(p.done_bytes), names.format_size(p.total_bytes))
        first, last = self.samples[0], self.samples[-1]
        if last[0] - first[0] > 1 and last[1] > first[1]:
            words += " · " + names.format_eta((p.total_bytes - p.done_bytes) / ((last[1] - first[1]) / (last[0] - first[0])))
        return words


class Jobs:
    """LISTENERS are called when something begins, moves on (four times a second
    at most, only while a job is shown) or ends. WINDOW() gives the window that
    may ask a question, brought up when it has to."""

    def __init__(self, app, window):
        self.app, self.window = app, window
        self.jobs = []
        self.listeners = []
        self.timer = 0
        self.tick = 0
        self.line = Line("Files", "kite-files", on_open=self._open)
        self.news = Line("Files", "kite-files", on_open=self._open)

    # -- running
    def start(self, title, icon, verb, work, progress=None, cancel=None, done=None, drives=()):
        """WORK() on a thread; DONE(result, error) on the main loop. An error
        is said here."""
        job = Job(title, icon, verb, progress, cancel or threading.Event())
        job.drives = drives
        self.jobs.append(job)
        self.app.hold()                         # the app lives as long as its work, without a window too
        GLib.timeout_add(SHOW_AFTER, self._show, job)

        def runner():
            result = error = None
            try:
                result = work(job)
            except Exception as e:              # noqa: BLE001 - said, never lost
                error = e
            GLib.idle_add(self._over, job, result, error, done)
        threading.Thread(target=runner, name="files-job", daemon=True).start()
        return job

    def _show(self, job):
        if job in self.jobs:
            job.shown = True
            self._tell()
            if not self.timer:
                self.timer = GLib.timeout_add(250, self._turn)
        return False

    def _turn(self):
        if not self.jobs:
            self.timer = 0
            return False
        self.tick += 1
        if self.tick % 4 == 0:
            self._shade()
        self._tell()
        return True

    def _tell(self):
        for listener in list(self.listeners):
            listener()

    def _in_sight(self):
        window = self.window(False)
        return window is not None and window.is_active()

    def _shade(self):
        """The shade's line: only while Files is not what the person looks at."""
        shown = [j for j in self.jobs if j.shown]
        if not shown or self._in_sight():
            self.line.close()
            return
        job = shown[0]
        part = job.fraction()
        text = job.words()
        if len(shown) > 1:
            text += " · and %d more" % (len(shown) - 1)
        self.line.show(job.title, text, value=0 if part is None else part * 100, actions=[("stop", "Stop", job.cancel.set)])

    def _open(self):
        window = self.window(True)
        if window is not None:
            window.present()

    def _over(self, job, result, error, done):
        if job in self.jobs:
            self.jobs.remove(job)
        if job.hold is not None:
            job.hold.done()
        if not self.jobs:
            self.line.close()
        away = not self._in_sight()
        self._tell()
        failed = getattr(result, "failed", None) or []
        title = text = None
        if error is not None:
            title = "Could not %s" % job.verb
            text = str(error) if isinstance(error, Trouble) else engine._message(error)
        elif failed:
            title = "%d of the items could not be %s" % (len(failed), past(job.verb)) if len(failed) > 1 else \
                "“%s” could not be %s" % (os.path.basename(failed[0][0]), past(job.verb))
            text = "\n".join("%s: %s" % (os.path.basename(p), words) for p, words in failed[:6]) if len(failed) > 1 \
                else failed[0][1]
            if len(failed) > 6:
                text += "\nand %d more" % (len(failed) - 6)
        try:
            if done is not None:
                done(result, error)
        finally:
            if away and job.shown and not job.cancel.is_set():
                self.news.show(title or "%s: done" % job.title, text or "", quiet=False)
            window = self.window(False)
            if title and window is not None:
                km.Sheet(window, title, text=text).open()
            self.app.release()
        return False

    def busy(self):
        return bool(self.jobs)

    def cancel_all(self):
        for job in self.jobs:
            job.cancel.set()

    def on_device(self, path):
        """The jobs that read or write the storage PATH is on."""
        try:
            device = os.stat(path).st_dev
        except OSError:
            return []
        return [j for j in self.jobs if device in j.drives]

    # -- the work
    def transfer(self, op, sources, dest, done=None, entry=None):
        """Copy or move SOURCES into DEST (None: beside themselves). ENTRY: a
        journal.Entry that is gone on with."""
        why = engine.check_sources(op, sources, dest)
        if why:
            km.message(self.window(True), "Cannot %s" % op, why)
            return None
        cancel = threading.Event()
        guard = Guard(sources, dest)
        copy = engine.Job(op, sources, dest, cancel=cancel)
        ask = lambda clash: self._ask(self._conflict, clash)            # noqa: E731
        copy.ask_conflict = journal.answer(entry, ask) if entry else ask

        def ask_error(path, words):
            guard.check()
            return self._ask(self._trouble, op, path, words)
        copy.ask_error = ask_error
        copy.ready = guard.room

        def work(job):
            ticket = entry.path if entry else (journal.begin(op, sources, dest) if dest else None)
            try:
                result = copy.run()
                if not result.cancelled and guard.outside:
                    job.stage = "Writing the last of it to %s…" % guard.name
                    guard.write_out()
                journal.end(ticket)
                return result
            except Gone:
                journal.end(ticket)
                whole = copy.progress.done_items
                raise Gone("%s was taken out. %s before that. %s" % (
                    guard.gone_name, "%s had been %s" % (count(whole) if whole else "Nothing", past(op)),
                    "The originals are as they were." if op == "copy" else
                    "What had not been moved is still in its place.")) from None
            except Exception:
                journal.end(ticket)
                raise
        where = os.path.basename(dest.rstrip("/")) if dest else ""
        title = "Duplicating %s" % items(sources) if dest is None else \
            "%s %s to %s" % ("Moving" if op == "move" else "Copying", items(sources), where or "/")
        return self.start(title, "folder-move-symbolic" if op == "move" else "edit-copy-symbolic", op, work,
                          copy.progress, cancel, done, guard.devices)

    def trash(self, paths, done):
        """DONE(result, error); result.items: the trash's, for Undo; result.no_trash:
        what is on a drive without one."""
        progress = engine.Progress()
        progress.total_items, progress.phase = len(paths), "working"

        def work(job):
            result = engine.Result()
            result.items, result.no_trash = [], []
            for path in paths:
                if job.cancel.is_set():
                    result.cancelled = True
                    break
                try:
                    result.items.append(trash.trash(path))
                except OSError as e:
                    if e.errno == 30 or "no trash" in str(e).lower():
                        result.no_trash.append(path)
                    else:
                        result.failed.append((path, engine._message(e)))
                progress.done_items += 1
            return result
        return self.start("Moving %s to the trash" % items(paths), "user-trash-symbolic", "move to the trash", work,
                          progress, None, done)

    def delete(self, paths, done):
        cancel = threading.Event()
        job = engine.DeleteJob(paths, ask_error=lambda p, m: self._ask(self._trouble, "delete", p, m), cancel=cancel)
        return self.start("Deleting %s" % items(paths), "edit-delete-symbolic", "delete", lambda _j: job.run(), job.progress,
                          cancel, done)

    # -- questions: the thread waits, the person answers in a sheet
    def _ask(self, question, *args):
        box, answered = {}, threading.Event()

        def reply(value):
            box["value"] = value
            answered.set()

        def ask():
            if not self._in_sight():
                self.news.show("Files needs an answer", "The copy waits until you say what to do.", quiet=False)
            question(*args, reply)
            return False
        GLib.idle_add(ask)
        answered.wait()
        self.news.close()
        return box["value"]

    def _conflict(self, clash, reply):
        state = {"answer": (engine.CANCEL, False)}
        folder = os.path.basename(clash.folder) or clash.folder
        what = "folder" if clash.dst_is_dir else "file"
        sheet = km.Sheet(self.window(True), "A %s “%s” is already in %s" % (what, clash.name, folder),
                         on_closed=lambda _r: reply(state["answer"]))
        newer = clash.newer()

        def side(title, is_dir, size, mtime, new):
            words = [] if is_dir else [names.format_size(size)]
            words.append(names.format_date(mtime))
            return km.Row(title, " · ".join(words), value="Newer" if new else None)
        sheet.add(km.Card(side("There now", clash.dst_is_dir, clash.dst_size, clash.dst_mtime, newer == "dst"),
                          side("Moving in" if clash.op == "move" else "Copying in", clash.src_is_dir, clash.src_size,
                               clash.src_mtime, newer == "src")))
        every = km.SwitchRow("Same answer for all the others")

        def pick(answer):
            state["answer"] = (answer, every.switch.get_active())
            sheet.close()
        merge = engine.MERGE in clash.choices
        card = km.Card()
        if merge:
            card.add_row(km.Row("Put the contents together", "Asks again for each file that is in both", chevron=False,
                                icon="folder-symbolic", on_activate=lambda: pick(engine.MERGE)))
        card.add_row(km.Row("Keep both", "The new one gets a number", icon="edit-copy-symbolic", chevron=False,
                            on_activate=lambda: pick(engine.KEEP)))
        card.add_row(km.Row("Skip this one", icon="go-next-symbolic", chevron=False, on_activate=lambda: pick(engine.SKIP)))
        if engine.REPLACE in clash.choices:
            card.add_row(km.Row("Replace the one there", "It is gone for good", icon="edit-delete-symbolic", chevron=False,
                                destructive=True, on_activate=lambda: pick(engine.REPLACE)))
        sheet.add(card, km.Card(every))
        sheet.open()

    def _trouble(self, op, path, words, reply):
        state = {"answer": engine.CANCEL}
        sheet = km.Sheet(self.window(True), "Could not %s “%s”" % (op, os.path.basename(path)), text=words,
                         on_closed=lambda _r: reply(state["answer"]))

        def row(icon, name, answer, danger=False):
            def pick():
                state["answer"] = answer
                sheet.close()
            return km.Row(name, icon=icon, chevron=False, destructive=danger, on_activate=pick)
        sheet.add(km.Card(row("view-refresh-symbolic", "Try again", engine.RETRY),
                          row("go-next-symbolic", "Skip it", engine.SKIP),
                          row("media-skip-forward-symbolic", "Skip all that fail", engine.SKIP_ALL)),
                  km.Card(row("process-stop-symbolic", "Stop", engine.CANCEL, danger=True)))
        sheet.open()


class Guard:
    """Watches the storages of one copy: is there room, are they still there."""

    def __init__(self, sources, dest):
        self.dest = dest or os.path.dirname(os.path.abspath(sources[0]))
        self.places = []                        # (a mount point, its device number)
        for path in [self.dest, *sources[:1]]:
            try:
                top = trash.mount_point(path)
                place = (top, os.stat(top).st_dev)
            except OSError:
                continue
            if place not in self.places:
                self.places.append(place)
        self.devices = tuple(device for _top, device in self.places)
        home = self._device(os.path.expanduser("~"))
        try:
            self.outside = os.stat(self.dest).st_dev != home
        except OSError:
            self.outside = False
        self.name = os.path.basename(self.places[0][0].rstrip("/")) or "the storage" if self.places else "the storage"
        self.gone_name = "The storage"

    @staticmethod
    def _device(path):
        try:
            return os.stat(path).st_dev
        except OSError:
            return None

    def check(self):
        """Raise Gone when a card or stick this copy works on is out."""
        for top, device in self.places:
            if self._device(top) != device:
                self.gone_name = "“%s”" % (os.path.basename(top.rstrip("/")) or top)
                raise Gone()

    def room(self, progress):
        """Called once everything is counted, before the first byte."""
        try:
            st = os.statvfs(self.dest)
        except OSError:
            return
        free = st.f_bavail * st.f_frsize
        if st.f_blocks and progress.total_bytes > free:
            raise Trouble("There is not enough room: this needs %s and %s is free. Nothing has been copied." %
                          (names.format_size(progress.total_bytes), names.format_size(free)))

    def write_out(self):
        """Everything to the card itself (syncfs): it may be pulled out next."""
        try:
            fd = os.open(self.dest, os.O_RDONLY | os.O_DIRECTORY)
        except OSError:
            self.check()
            return
        try:
            libc = ctypes.CDLL(None, use_errno=True)
            if libc.syncfs(fd) != 0:
                error = ctypes.get_errno()
                self.check()
                raise Trouble("The last of it could not be written (%s). Do not rely on this copy." %
                              os.strerror(error))
        finally:
            os.close(fd)


def items(paths):
    return "“%s”" % os.path.basename(paths[0].rstrip("/")) if len(paths) == 1 else "{:,} items".format(len(paths))


def count(n):
    return "1 item" if n == 1 else "{:,} items".format(n)


def past(verb):
    return {"copy": "copied", "move": "moved", "delete": "deleted", "move to the trash": "moved to the trash",
            "extract": "unpacked", "restore": "put back"}.get(verb, verb + "ed")
