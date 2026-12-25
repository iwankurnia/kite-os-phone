"""Undo for Files (A4-8): the last Move to the Trash, rename, move or copy,
reversed with Ctrl+Z (or the Undo button on the notice), as Windows'
File Explorer does. No GTK here, so it is tested without a screen.

    record = undo.Record("rename", [(old, new)])
    record.label()                 # "Undo rename"
    record.reverse()               # -> (paths put back, [(path, message)] failed)

Kinds and their pairs:
    trash   [trash.Item]           restored to where they were (a free name if taken)
    rename  [(old, new)]           renamed back
    move    [(source, moved_to)]   moved back (rename on one drive, copy and remove across)
    copy    [(source, copy)]       the copies go to the Trash (nothing is deleted for good)

The pairs of a move or a copy are engine.Result.pairs: only what the job made.
A folder merged into one that was there is not among them, the things that
went into it are; a file that was written over is not either (what it held is
gone, so there is nothing to put back).
"""
import os

from . import engine, names, trash

KINDS = ("trash", "rename", "move", "copy")


class Record:
    def __init__(self, kind, pairs, folders=None):
        """FOLDERS: engine.Result.emptied, the folders a merge emptied and
        removed, made again when something goes back into them."""
        if kind not in KINDS:
            raise ValueError("unknown kind %r" % kind)
        self.kind = kind
        self.pairs = list(pairs)
        self.folders = dict(folders or {})

    def __bool__(self):
        return bool(self.pairs or self.folders)

    def label(self):
        return {"trash": "Undo delete", "rename": "Undo rename", "move": "Undo move",
                "copy": "Undo copy"}[self.kind]

    def reverse(self, cancel=None):
        """Put things back. Returns (the paths things are at again, failures)."""
        back, failed = [], []
        for pair in self.pairs:
            if cancel is not None and cancel.is_set():
                break
            try:
                where = getattr(self, "_" + self.kind)(pair)
                if where:
                    back.append(where)
            except OSError as e:
                path = pair.original if self.kind == "trash" else pair[1]
                failed.append((path, engine._message(e)))
        for folder in sorted(self.folders):     # those nothing went back into: they were empty, or held
            if cancel is not None and cancel.is_set():      # only what replaced something
                break
            try:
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
        res = engine.Job("move", [moved], folder, ask_conflict=ask).run()
        if not res.ok or not res.created:
            raise OSError(5, "Could not move it back", moved)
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


def transfer_words(op, result):
    """What a move or copy did, for the status line (engine.Result): files
    that were written over are named apart, as Undo cannot bring them back."""
    made = [path for _source, path in result.pairs]
    paths = made or result.replaced or list(result.emptied)
    n = len(paths)
    words = ("Moved %s" if op == "move" else "Copied %s") % (
        "“%s”" % names.shown(os.path.basename(paths[0])) if n == 1 else "%d items" % n)
    if result.replaced:
        n = len(result.replaced)
        words += ", replacing the one that was there" if not made and n == 1 else \
            ", replacing those that were there" if not made else \
            "; %d file%s replaced for good" % (n, "" if n == 1 else "s")
    return words
