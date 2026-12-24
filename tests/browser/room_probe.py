#!/usr/bin/python3
"""kite-browser, saying how the kit works out the room under a page's title."""
import sys

for folder in ("/usr/lib/kite/ui", "/usr/lib/kite/mobile", "/usr/lib/kite/browser"):
    sys.path.insert(0, folder)
import kitemobile as km  # noqa: E402

Page = km.Page
real, sized = Page._room, Page._head_sized


def room(self, *a):
    done = real(self, *a)
    print("ROOM", type(self).__name__, "head_height", self.head_height, "margin", self.column.get_margin_top(), flush=True)
    return done


def head(self, w, allocation):
    print("HEAD", type(self).__name__, allocation.height, flush=True)
    return sized(self, w, allocation)


Page._room, Page._head_sized = room, head
from kitebrowser.app import main  # noqa: E402

sys.exit(main())
