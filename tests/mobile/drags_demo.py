#!/usr/bin/python3
"""Everything a finger draws along that is no list: a slide, a wheel, the letters at the edge. What came of
it stands under them in words (behave.py, drags)."""
import sys

sys.path[:0] = ["/usr/lib/kite/mobile", "/usr/lib/kite/shell", "/usr/lib/kite/ui", "/usr/lib/kite/apps"]
import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

import kitemobile as km  # noqa: E402
from kiteclock import phone  # noqa: E402
from kitecalls import callscreens, contactsui  # noqa: E402

phone.screens()                 # Clock makes its classes with its app
Wheel = next(c for c in Gtk.DrawingArea.__subclasses__() if c.__name__ == "Wheel")


class Drags(km.PhoneWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Drags")
        page = km.Page("Drags")
        said = {name: km.Label("%s: nothing" % name) for name in ("slide", "wheel", "letter")}
        done = []
        slide = callscreens.Slide("Slide here", lambda: (done.append(1), said["slide"].set_text("slide: %d" % len(done))))
        wheel = Wheel("Hour", 24, 12, changed=lambda: said["wheel"].set_text("wheel: %d" % wheel.value()))
        letters = contactsui.Letters(lambda letter: said["letter"].set_text("letter: %s" % letter))
        letters.set_size_request(48, 240)
        letters.show_letters("ABCDEFGHIJKL")
        both = Gtk.Box()
        both.pack_start(wheel, False, False, 24)
        both.pack_end(letters, False, False, 24)
        page.add(slide, both, *said.values())
        self.push(page)


km.Application("org.kiteos.Drags", Drags, name="kite-drags").run(sys.argv[:1])
