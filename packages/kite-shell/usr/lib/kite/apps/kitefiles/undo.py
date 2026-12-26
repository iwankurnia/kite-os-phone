"""Undo for Files (A4-8): each Move to the Trash, rename, move or copy, the last
one first and up to STEPS of them, reversed with Ctrl+Z (or the Undo button on the notice), as Windows'
File Explorer does. No GTK here, so it is tested without a screen.

    record = undo.Record("rename", [(old, new)])
    record.label()                 # "Undo rename"
    record.reverse()               # -> (paths put back, [(path, message)] failed)

Kinds and their pairs:
    trash   [trash.Item]           restored to where they were (a free name if taken)
    rename  [(old, new)]           renamed back
    move    [(source, moved_to)]   moved back (rename on one drive, copy and remove across)
    copy    [(source, copy)]       the copies go to the Trash (nothing is deleted for good)
    new     [(None, path)]         a new folder or file, what an archive held: gone while it is empty, else to the Trash

The pairs of a move or a copy are engine.Result.pairs: only what the job made.
A folder merged into one that was there is not among them, the things that
went into it are; a file that was written over is not either (what it held is
gone, so there is nothing to put back).
"""
import os

from . import engine, names, trash

STEPS = 30
KINDS = ("trash", "rename", "move", "copy", "new")


class Record:
    def __init__(self, kind, pairs, folders=None):
        """FOLDERS: engine.Result.emptied, the folders a merge emptied and
        removed, made again when something goes back into them."""
        if kind not in KINDS:
            raise ValueError("unknown kind %r" % kind)
        self.kind = kind
        self.pairs = list(pairs)
        self.made = {path: _which(path) for _none, path in self.pairs} if kind == "new" else {}
        self.folders = dict(folders or {})
        self.stopped = False            # reverse() was stopped before its end
        self._cancel = None

    def __bool__(self):
        return bool(self.pairs or self.folders)

    def label(self):
        return {"trash": "Undo delete", "rename": "Undo rename", "move": "Undo move",
                "copy": "Undo copy", "new": "Undo new item"}[self.kind]

    def reverse(self, cancel=None):
        """Put things back. Returns (the paths things are at again, failures)."""
        back, failed = [], []
        self.stopped, self._cancel = False, cancel
        for n, pair in enumerate(self.pairs):
            try:
                if cancel is not None and cancel.is_set():
                    raise engine.Cancelled()
                where = getattr(self, "_" + self.kind)(pair)
                if where:
                    back.append(where)
            except engine.Cancelled:
                self.pairs, self.stopped = self.pairs[n:], True     # the rest can still be undone
                return back, failed
            except OSError as e:
                path = pair.original if self.kind == "trash" else pair[1]
                failed.append((path, engine._message(e)))
        for folder in sorted(self.folders):     # those nothing went back into: they were empty, or held
            try:                                # only what replaced something
                self._folder_again(folder)
            except OSError as e:
                failed.append((folder, engine._message(e)))
        return back, failed

    # ---- one item each ----
    @staticmethod
    def _trash(item):
        return trash.restore(item)

    @staticmethod
    def _rename(pair):
        old, new = pair
        engine.rename_item(new, old)
        return old

    def _folder_again(self, folder):
        """Make FOLDER again if the merge being undone removed it."""
        if folder not in self.folders or os.path.lexists(folder):
            return
        self._folder_again(os.path.dirname(folder))
        os.mkdir(folder, 0o700)
        os.chmod(folder, self.folders[folder])

    def _move(self, pair):
        source, moved = pair
        if not os.path.lexists(moved):
            raise FileNotFoundError(2, "It is no longer there", moved)
        folder = os.path.dirname(source)
        self._folder_again(folder)
        target = source
        if os.path.lexists(target):            # something took its name meanwhile: keep both
            target = os.path.join(folder, names.free_name(
                os.path.basename(source), lambda n: os.path.lexists(os.path.join(folder, n)),
                is_dir=os.path.isdir(moved) and not os.path.islink(moved)))
        try:
            engine.rename_noreplace(moved, target)
            return target
        except OSError as e:
            if getattr(e, "errno", None) != 18:  # EXDEV: across drives, copy then remove
                raise

        def ask(clash):
            # A move that was stopped half-way left part of the folder where
            # it was: the rest joins it. Anything else is kept beside.
            inside = clash.dst == source or clash.dst.startswith(source + os.sep)
            return (engine.MERGE if inside and engine.MERGE in clash.choices else engine.KEEP), False
        res = engine.Job("move", [moved], folder, ask_conflict=ask, cancel=self._cancel).run()
        if res.cancelled:
            raise engine.Cancelled()
        if not res.ok or not res.created:
            raise OSError(res.trouble or (res.failed[0][1] if res.failed else "It could not be moved back."))
        made = res.created[0]
        if made not in (source, target) and not os.path.lexists(target):
            engine.rename_noreplace(made, target)
            made = target
        return made

    @staticmethod
    def _copy(pair):
        _source, copy = pair
        if os.path.lexists(copy):
            trash.trash(copy)
        return None


    def _new(self, pair):
        path = pair[1]
        if not os.path.lexists(path) or _which(path) != self.made.get(path):
            return None                         # gone, or renamed and another one made with its name: not ours to take
        if os.path.isdir(path) and not os.path.islink(path):
            try:
                os.rmdir(path)
                return None
            except OSError:                     # something is in it by now
                pass
        trash.trash(path)
        return None


def _which(path):
    """The very thing at PATH, whatever its name (None: nothing there)."""
    try:
        st = os.lstat(path)
        return st.st_dev, st.st_ino
    except OSError:
        return None


def transfer_words(op, result):
    """What a move or copy did, for the status line (engine.Result): files
    that were written over are named apart, as Undo cannot bring them back."""
    made = [path for _source, path in result.pairs]
    paths = made or result.replaced or list(result.emptied)
    n = len(paths)
    words = ("Moved %s" if op == "move" else "Copied %s") % (
        "“%s”" % names.base(paths[0]) if n == 1 else "%d items" % n)
    if result.replaced:
        n = len(result.replaced)
        words += ", replacing the one that was there" if not made and n == 1 else \
            ", replacing those that were there" if not made else \
            "; %d file%s replaced for good" % (n, "" if n == 1 else "s")
    return words
