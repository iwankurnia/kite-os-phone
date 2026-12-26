"""To the trash, from any app: at once, with the way back in sight.

    thrown = away.throw(window, path)   kitefiles.trash's Item (for restore()), True when it is gone for
                                        good because the person said so, or None: it is still there

Where a drive has no trash, or the storage is so full that not even the note of
where a file came from fits, the only way to be rid of it is for good. That is
asked; without it nobody could make room on a full phone by deleting photos.
"""
import errno

import kitemobile as km

from kitefiles import engine, trash

from . import called


def why_not(e):
    """Words over the question, when E (an OSError) means that it can only be deleted for good; else None."""
    if e.errno in (errno.ENOSPC, errno.EDQUOT):
        return "The storage is full"
    if e.errno == errno.EROFS or "no trash" in str(e).lower():
        return "There is no trash on this drive"
    return None


def for_good(window, title, what):
    room = " The trash needs a little room, too." if "full" in title else ""
    return km.confirm(window, title, "%s would be deleted for good.%s This cannot be undone." % (what, room), ok="Delete",
                      danger=True)


def throw(window, path):
    try:
        return trash.trash(path)
    except OSError as e:
        title = why_not(e)
        if title is None:
            km.message(window, "Could not move it to the trash", engine._message(e))
            return None
    if not for_good(window, title, "“%s”" % called(path)):
        return None
    try:
        engine.remove_tree(path)
    except OSError as e:
        km.message(window, "Could not delete it", engine._message(e))
        return None
    return True
