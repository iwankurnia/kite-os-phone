"""Choosing words of a page: a finger that stays on a word marks it, two handles make it more or less, and what can be
done with it stands in the bar's place.

page.js marks the words and says where they begin and end; the handles are drawn here, over the page, so that no page
can see, move or imitate them by accident. All places are parts of the page's width: whatever the zoom, they fit."""
import math

import gi

gi.require_version("Gtk", "3.0")
import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402
from kitemobile import metrics  # noqa: E402
from gi.repository import GLib, Gtk  # noqa: E402

from . import address, engine  # noqa: E402

add_class = kiteui.add_class
KNOB = 10                       # a handle's round, half its width
REACH = 28                      # and what a finger may miss it by


class Handles(Gtk.EventBox):
    """Over the page while words are chosen. It takes every touch: one on a handle moves it, one that moves elsewhere
    scrolls the page, a tap beside the words is the end of it."""

    def __init__(self, tab, on_end):
        super().__init__(visible_window=False, above_child=True)
        self.tab, self.on_end = tab, on_end
        self.found = None                       # where the words begin and end, in parts of the width
        self.moving = None                      # what the finger does: "words" or "page"
        self.off = (0, 0)
        self.asked = self.waiting = None        # one question to the page at a time, and the latest of those that came meanwhile
        self.connect("draw", self._draw)
        self.drag = Gtk.GestureDrag.new(self)   # (kept: a gesture nobody holds is gone)
        self.drag.connect("drag-begin", self._begin)
        self.drag.connect("drag-update", self._update)
        self.drag.connect("drag-end", self._end)
        self.show()

    def place(self, found):
        self.found = found
        self.queue_draw()

    @property
    def places(self):
        """(x, top, foot) of the beginning and of the end, in our own pixels. Worked out when it is asked for: the page can
        answer before this has a size, and both handles stood in the corner of the page then, on a slow machine."""
        width = self.get_allocated_width()
        return None if self.found is None else [tuple(v * width for v in self.found[:3]), tuple(v * width for v in self.found[3:])]

    def knobs(self):
        """The middle of each handle's round: under the line, outside the words."""
        (x0, _top, foot0), (x1, _top1, foot1) = self.places
        return (x0 - KNOB, foot0 + KNOB), (x1 + KNOB, foot1 + KNOB)

    def _draw(self, _widget, cr):
        if self.places is None:
            return False
        found, colour = self.get_style_context().lookup_color("kite_accent")
        cr.set_source_rgb(*((colour.red, colour.green, colour.blue) if found else (0.2, 0.45, 0.9)))
        for (x, y), (at, _top, foot) in zip(self.knobs(), self.places):
            cr.arc(x, y, KNOB, 0, 2 * math.pi)
            cr.rectangle(min(x, at), foot, KNOB, KNOB)      # the corner that points at the words
            cr.fill()
        return False

    # -- the finger
    def _begin(self, _gesture, x, y):
        self.moving = "page"
        if self.places is not None:
            far = [math.hypot(x - kx, y - ky) for kx, ky in self.knobs()]
            which = far.index(min(far))
            if far[which] <= KNOB + REACH:
                self.moving = "words"
                at, top, foot = self.places[which]
                self.off = (at - x, (top + foot) / 2 - y)   # the finger covers the handle, not the words it moves
                self._ask("kite.take(%s)" % ("true" if which == 0 else "false"))
        self.start, self.last, self.far = (x, y), 0, False

    def _update(self, _gesture, dx, dy):
        width = max(1, self.get_allocated_width())
        self.far = self.far or math.hypot(dx, dy) > metrics.SLOP
        if self.moving == "words":
            self._ask("kite.drag(%f,%f)" % ((self.start[0] + dx + self.off[0]) / width, (self.start[1] + dy + self.off[1]) / width))
        elif self.far:
            self._ask("kite.scroll(%f)" % ((self.last - dy) / width), add=True)
            self.last = dy

    def _end(self, _gesture, _dx, _dy):
        if self.moving == "page" and not self.far:
            self.on_end()
        self.moving = None

    def _ask(self, script, add=False):
        """As fast as the page answers, and no faster. ADD: none may be left out (steps of scrolling)."""
        if self.asked:
            self.waiting = self.waiting + ";" + script if add and self.waiting else script
            return
        view = self.tab.view
        if view is None:
            return
        self.asked = True

        def done(_view, _result):
            self.asked, script_ = None, self.waiting
            self.waiting = None
            if script_:
                self._ask(script_)
        view.evaluate_javascript(script, -1, engine.WORLD, None, None, done)


class Bar(Gtk.Box):
    """In the address bar's place: what can be done with the words."""

    def __init__(self, actions):
        # (large words need the room where they stand: "Paragraph" is twice as long as "Copy")
        super().__init__(homogeneous=metrics.text_scale() <= metrics.CUT_SCALE)
        add_class(self, "kb-bar")
        for icon, words, act in actions:
            button = add_class(Gtk.Button(), "kb-quick", "kb-low")
            button.set_focus_on_click(False)            # the page keeps it, else its marked words turn grey
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
            box.pack_start(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.LARGE_TOOLBAR), False, False, 0)
            box.pack_start(km.Label(words, "km-t-hint", xalign=0.5), False, False, 0)
            button.add(box)
            km.set_name(button, words)
            button.connect("clicked", lambda _b, a=act: a())
            self.pack_start(button, True, True, 0)


class Chooser:
    """While words of BROWSE's page are chosen. END() puts everything back."""

    def __init__(self, browse, tab):
        self.browse, self.tab = browse, tab
        self.over = False
        self.handles = Handles(tab, browse.end_choosing)
        browse.over.add_overlay(self.handles)
        self.bar = Bar((("edit-copy-symbolic", "Copy", self._copy), ("format-text-plaintext-symbolic", "Paragraph", self._paragraph),
                        ("edit-find-symbolic", "Search", self._search), ("emblem-shared-symbolic", "Share", self._share)))
        self.bar.show_all()
        browse.foot.pack_start(self.bar, False, False, 0)
        self._run("kite.choose(true)")

    def _run(self, script, done=None):
        def answered(view, result):
            try:
                words = view.evaluate_javascript_finish(result).to_string()
            except GLib.Error:
                words = ""
            if done and not self.over:
                done(words)
        if self.tab.view is not None:
            self.tab.view.evaluate_javascript(script, -1, engine.WORLD, None, None, answered)

    def _with_words(self, act):
        def got(words):
            self.browse.end_choosing()
            if words.strip():
                act(words)
        self._run("kite.words()", got)

    def _copy(self):
        from . import sheets
        self._with_words(lambda words: sheets.copy(self.browse.window_, words))

    def _paragraph(self):
        self._run("kite.paragraph()")

    def _search(self):
        app, tab = self.browse.app, self.tab
        self._with_words(lambda words: app.new_tab(app.search_address().replace("%s", address.up.quote_plus(" ".join(words.split())[:300])),
                                                   tab.private, opener=tab))

    def _share(self):
        from . import sheets
        self._with_words(lambda words: sheets.share_words(self.browse, words))

    def end(self):
        self.over = True
        self._run("kite.choose(false)")
        self.handles.destroy()
        self.bar.destroy()
