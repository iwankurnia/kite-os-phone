"""A phone app's window and its pages.

    PhoneWindow     the whole screen; pages, tabs, one round button, sheets
                    and snackbars over them; Back; room for the system's bars
                    and the keyboard
    PageStack       pages one over the other: push, pop
    Page            a title (28, 18 once the page has scrolled), up to two
                    buttons beside it, a column that scrolls under both bars
    StateView       what a page says while it has nothing to show

A page change is drawn once; the compositor moves it (motion.py).
"""
import sys
import time

import cairo
import gi

gi.require_version("Gtk", "3.0")
import kiteui  # noqa: E402
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

from . import glass, look, metrics  # noqa: E402
from .motion import Motion  # noqa: E402
from .oskclient import ask as ask_keyboard  # noqa: E402
from .scroll import Scroller  # noqa: E402
from .strips import Strips  # noqa: E402
from .widgets import BigButton, Column, Fab, IconButton, Label, Snackbar, TabPill, Title, _role, icon_image, set_name, takes_its_shadow  # noqa: E402

add_class = kiteui.add_class
BAR = metrics.EDGE                        # a page's title row, under the status bar
PILL = metrics.OFTEN            # the tab pill, as high as a main button
PILL_GAP = metrics.SMALL        # between the pill and the gesture bar
FADE = 16                       # over so many px what scrolls goes out under the title row
GLOW = 72                       # ... and over so many the Mica under the page
AHEAD_AFTER, AHEAD_NEXT = 1200, 400     # ms: until the tab beside is made, with nobody doing anything, and until the next
LOW = 260                       # a window less high than this has room for the field and for nothing else


class StateView(Gtk.Box):
    """A page without content, in plain words with one next step. KIND:
    "loading", "empty", "offline" or "failed"; ICON, TITLE and TEXT say more
    than the ready ones do; BUTTON is (words, callback)."""
    READY = {
        "loading": (None, "Loading", None),
        "empty": ("folder-open-symbolic", "Nothing here yet", None),
        "offline": ("network-offline-symbolic", "No connection", "Check Wi-Fi or mobile data, then try again."),
        "failed": ("dialog-warning-symbolic", "That did not work", "Try again in a moment."),
    }

    def __init__(self, kind, title=None, text=None, icon=None, button=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=metrics.SMALL)
        if kind not in self.READY:
            metrics.misuse("a page has no state %r" % (kind,))
            kind = "failed"
        ready = self.READY[kind]
        icon, title = icon or ready[0], title or ready[1]
        text = text if text is not None else ready[2]
        self.kind = kind
        add_class(self, "km-state")
        self.set_valign(Gtk.Align.CENTER)        # a third from the top, where the eye rests
        self.set_halign(Gtk.Align.CENTER)
        self.set_margin_bottom(3 * metrics.VAST)
        self._timer = 0
        if kind == "loading":
            self.spinner = Gtk.Spinner()
            self.spinner.set_size_request(metrics.FAR, metrics.FAR)
            self.pack_start(self.spinner, False, False, 0)
            # what is there within a third of a second never shows a spinner
            self.set_opacity(0.0)
            self._timer = GLib.timeout_add(300, self._slow)
            self.connect("destroy", lambda *_: self._timer and GLib.source_remove(self._timer))
        else:
            self.pack_start(add_class(icon_image(icon, metrics.TILE), "km-state-icon"), False, False, 0)
        self.pack_start(Label(title, "km-state-title", lines=3, xalign=0.5, use="head"), False, False, 0)
        if text:
            self.pack_start(Label(text, "km-state-text", lines=8, xalign=0.5), False, False, 0)
        for label in self.get_children():
            if isinstance(label, Gtk.Label):
                label.set_justify(Gtk.Justification.CENTER)
        if button:
            step = BigButton(button[0], button[1])
            step.set_halign(Gtk.Align.CENTER)
            step.set_margin_top(metrics.MARGIN)
            self.pack_start(step, False, False, 0)
        set_name(self, title)
        self.show_all()

    def _slow(self):
        self._timer = 0
        self.set_opacity(1.0)
        self.spinner.start()
        return False


_UNDER, _HEAD = glass.Mica(GLOW), glass.Mica(FADE)


class Page(Gtk.Overlay):
    """One screen of an app.

    ACTIONS   up to two IconButtons beside the title: rare things
    TOP       a widget that stays under the title (chips, a search field)
    FOOT      a widget that stays at the foot, over the gesture bar and the
              keyboard: the page's main button
    ON_REFRESH  pulled down (call page.refreshed() when it is done)
    SCROLL    False: `body` fills the page and looks after itself

    page.add(widget, ...) puts widgets one under the other. Hooks to set:
    on_shown() once the page is in place (load what is heavy here), on_left()
    when it goes for good, on_back() -> True when Back was used up."""

    def __init__(self, title="", actions=(), top=None, foot=None, on_refresh=None, scroll=True, subtitle=None):
        super().__init__()
        self.on_shown = self.on_left = self.on_back = None
        self.window = None
        self.quiet_back = False
        self.typing = False                     # True: the page is for typing, the keyboard comes with it
        self.under_head = False
        self.state = None
        add_class(self, "km-page")
        self.column = Column(margin=metrics.MARGIN if scroll else 0)
        add_class(self.column, "km-column")
        self.scroller = None
        if scroll:
            self.scroller = Scroller(self.column, on_refresh)
            self.scroller.get_vadjustment().connect("value-changed", self._scrolled)
            self.scroller.kinetic.strips = Strips(self.scroller.kinetic, lambda cr: self._draw_mica(self, cr))
            super().add(self.scroller)
        else:
            super().add(self.column)

        # the title row lies over the page, so that a smaller title moves nothing
        self.head = Gtk.EventBox()
        self.head.set_visible_window(False)
        self.head.set_valign(Gtk.Align.START)
        add_class(self.head, "km-head")
        self.head.set_app_paintable(True)
        self.head.connect("draw", lambda w, cr: self.under_head and glass.paint(w, cr, _HEAD))
        rows = self.head_rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        bar = self.bar = Gtk.Box()
        bar.set_size_request(-1, BAR)
        self.back_button = IconButton("go-previous-symbolic", "Back", self._back_pressed, side="start")
        self.back_button.set_no_show_all(True)
        self.back_button.foreach(lambda w: w.show())
        bar.pack_start(self.back_button, False, False, 0)
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        words.set_valign(Gtk.Align.CENTER)
        self.over_label = Label(subtitle or "", "km-over-title", use="second")
        self.over_label.set_no_show_all(not subtitle)
        words.pack_start(self.over_label, False, False, 0)
        self.title_label = Title(title)
        self.title_label.get_accessible().set_role(_role("HEADING"))
        words.pack_start(self.title_label, False, False, 0)
        bar.pack_start(words, True, True, 0)
        self.words = words
        self.actions = Gtk.Box()
        for action in actions:
            self.add_action(action)
        bar.pack_end(self.actions, False, False, 0)
        rows.pack_start(bar, False, False, 0)
        self.top = top
        if top is not None:
            holder = Gtk.Box()
            holder.set_margin_bottom(metrics.SMALL)
            if not getattr(top, "kite_bleeds", False):
                holder.set_margin_start(metrics.MARGIN)
                holder.set_margin_end(metrics.MARGIN)
            holder.pack_start(top, True, True, 0)
            rows.pack_start(holder, False, False, 0)
        rows.set_margin_bottom(FADE)
        self.head.add(rows)
        self.add_overlay(self.head)
        self.head.connect("size-allocate", self._head_sized)
        self.head_height = 0

        self.fade = Gtk.Box()                    # the page runs out softly under pill and gesture bar
        self.fade.set_valign(Gtk.Align.END)
        add_class(self.fade, "km-fade")
        self.add_overlay(self.fade)
        self.set_overlay_pass_through(self.fade, True)
        self.foot = foot
        if foot is not None:
            holder = self.foot_holder = Gtk.Box()
            holder.set_valign(Gtk.Align.END)
            add_class(holder, "km-foot")
            holder.pack_start(foot, True, True, 0)
            self.add_overlay(holder)
            # (on the next turn: GTK forgets a new margin that is set while it lays out)
            holder.connect("size-allocate", lambda *_: GLib.idle_add(self._room) and None)
        self.kite_low = self.kite_foot_away = False
        self._insets = (metrics.STATUS_BAR, metrics.GESTURE_BAR)
        self._under = 0
        self.clear_of = 0                       # so high over the gesture bar the window's round button reaches
        self.connect("draw", self._draw_mica)
        self.set_big_title(True)
        self._layout()

    def _draw_mica(self, _page, cr):
        """KiteOS's Mica from the screen's edge to under the title row; it
        stays where it is while the page scrolls over it."""
        glass.paint(self, cr, _UNDER, height=(self.head_height or BAR) + GLOW)
        return False

    # -- content
    def add(self, *widgets):
        self.column.put(*widgets)
        for widget in widgets:
            widget.show_all()
        return self

    def fill(self, widget):
        """WIDGET takes all the room there is (a page with SCROLL False)."""
        self.column.put(widget, expand=True)
        widget.show_all()
        return self

    def clear(self):
        self.column.clear()

    def set_title(self, text):
        self.title_label.set_text(text)

    def set_subtitle(self, text):
        self.over_label.set_text(text or "")
        self.over_label.set_visible(bool(text))

    def add_action(self, button):
        self.actions.pack_start(button, False, False, 0)
        button.show_all()
        kids = self.actions.get_children()
        for kid in kids:                        # the last one is in the corner
            if hasattr(kid, "at_side"):
                kid.at_side("end" if kid is kids[-1] else None)

    def set_state(self, kind, title=None, text=None, icon=None, button=None):
        """Show a StateView in place of the content; "ready" shows the content."""
        if self.state is not None:
            self.state.destroy()
            self.state = None
        ready = kind == "ready"
        (self.scroller or self.column).set_opacity(1.0 if ready else 0.0)
        if not ready:
            self.state = StateView(kind, title, text, icon, button)
            self.add_overlay(self.state)
            self.state.set_margin_top(self.head_height)
        return self

    def refreshed(self):
        if self.scroller is not None:
            self.scroller.refreshed()

    def to_top(self):
        if self.scroller is not None:
            self.scroller.kinetic.stop(settle=True)
            self.scroller.get_vadjustment().set_value(0)

    # -- the title
    def set_big_title(self, big):
        """28 on an app's first pages, 18 beside a Back button."""
        self.big = big
        self._scrolled()

    def _scrolled(self, *_):
        value = self.scroller.get_vadjustment().get_value() if self.scroller is not None else 0
        self.title_label.look_as(self.big, value > 12)
        if (value > 0) != self.under_head:      # nothing goes out under the title of a page at rest
            self.under_head = value > 0
            self.head.queue_draw()

    def show_back(self, shown):
        self.back_button.set_visible(shown)
        ctx = self.words.get_style_context()
        (ctx.remove_class if shown else ctx.add_class)("km-title-alone")
        self.set_big_title(not shown)

    def _back_pressed(self):
        if self.window is not None:
            self.window.back()

    # -- room for what lies over the page
    def set_insets(self, top, bottom, under):
        """TOP and BOTTOM are the system's; UNDER is what the window's pill
        or button covers above that."""
        if (top, bottom) != self._insets or under != self._under:
            self._insets, self._under = (top, bottom), under
            self._layout()

    def set_low(self, low):
        """The keyboard on a screen that lies on its side leaves 130 px: they are
        for the field. The title row goes, and what stands at the foot unless the
        words are written there."""
        if self.foot is not None:
            focus = self.window.get_focus() if self.window is not None else None
            away = low and not (focus is not None and focus.is_ancestor(self.foot_holder))
            if away and self.foot_holder.get_visible():
                self.kite_foot_away = True
                self.foot_holder.hide()
            elif not away and self.kite_foot_away:
                self.kite_foot_away = False
                self.foot_holder.show()
        if low != self.kite_low:
            self.kite_low = low
            self.bar.set_no_show_all(low)
            self.bar.set_visible(not low)
            self._layout()
            self.head_height = self.head.get_preferred_height()[1] - FADE       # now: reveal() comes next
            self._room()

    def _layout(self):
        top, bottom = self._insets
        self.head_rows.set_margin_top(top)
        if self.foot is not None:
            self.foot_holder.set_margin_bottom(0)
            self.foot.set_margin_bottom(bottom + (self._under or 0) + metrics.SMALL)
        self.fade.set_size_request(-1, bottom + self._under + metrics.WIDE if self._under else bottom + metrics.MARGIN)
        self._room()

    def _head_sized(self, _head, allocation):
        if allocation.height - FADE != self.head_height:
            self.head_height = allocation.height - FADE
            GLib.idle_add(self._room)

    def _room(self, *_):
        """The column starts under the title row and ends above the foot."""
        if self.column is None:
            return False
        height = self.head_height or self._insets[0] + (0 if self.kite_low else BAR)
        before = self.column.get_margin_top(), self.column.get_margin_bottom()
        if before[0] != height + metrics.SMALL:      # 16 under the row's buttons
            self.column.set_margin_top(height + metrics.SMALL)
        if self.state is not None:
            self.state.set_margin_top(height)
        foot = self.foot_holder.get_preferred_height()[1] if self.foot is not None and self.foot_holder.get_visible() else \
            self._insets[1] + self._under
        if self.scroller is not None:
            self.scroller.kinetic.bar.room = (height + metrics.SMALL, foot + metrics.SMALL)
            # the round button floats over the end of the first page: what stands last ends above it
            foot = max(foot + metrics.WIDE, self._insets[1] + self.clear_of + metrics.GAP if self.clear_of else 0)
        elif self.foot is None:
            foot = self._insets[1] + self._under
        if before[1] != foot:
            self.column.set_margin_bottom(foot)
        if (self.column.get_margin_top(), self.column.get_margin_bottom()) != before:
            GLib.idle_add(self._settle, before[1] != foot)
        return False

    def _settle(self, ends_elsewhere):
        """GTK forgets a margin that is set while it lays out (the window's size came, and this was asked from there): a page whose
        content fits then stayed as it was, its first card under the title row, or was not drawn at all. Everything between
        the column and the window is marked for a new layout by then, only the window is not, and asking the column again
        ends at the first mark: so the window is asked, when that is over."""
        if self.column is not None and (ends_elsewhere or self.column.get_allocation().y != self.column.get_margin_top()):
            self.column.queue_resize()
            self.get_toplevel().queue_resize()
        return False


class PageStack(Gtk.Stack):
    """Pages, the last one on top. The frame owns one; see PhoneWindow.push."""

    def __init__(self, frame):
        super().__init__(transition_type=Gtk.StackTransitionType.NONE, homogeneous=False)
        self.frame = frame
        self.pages = []
        self.focus = []                         # what had the focus on each page below

    def top_page(self):
        return self.pages[-1] if self.pages else None

    def _take(self, page, first):
        page.window = self.frame.window
        if hasattr(page, "show_back"):
            page.show_back(not first)
        self.frame.fit_page(page)
        page.show_all()
        if page.get_parent() is None:
            self.add(page)

    def push(self, page):
        if metrics.elsewhere(self.push, page):
            return page
        if not isinstance(page, Gtk.Widget) or page in self.pages:
            metrics.misuse("a page that is open already was pushed again" if page in self.pages else "%r is no page" % (page,))
            return page
        window, first = self.frame.window, not self.pages
        self.focus.append(None if first else window.get_focus())
        self.pages.append(page)
        self._take(page, first)

        def shown():
            if page in self.pages:
                if getattr(page, "typing", False):
                    ask_keyboard("Show")
                if getattr(page, "on_shown", None):
                    page.on_shown()
        if first:
            GLib.idle_add(lambda: shown() and False)
        else:
            self.frame.motion.page("push", shown)
        self.set_visible_child(page)
        if not first:
            window.set_focus(None)
        self.frame.pages_changed()
        return page

    def pop(self, to=None):
        """Back to the page before, or down to the page TO."""
        if metrics.elsewhere(self.pop, to):
            return False
        if to is not None and to not in self.pages:
            metrics.misuse("pop() to a page that is not open")
            return False
        if len(self.pages) < 2 or to is self.pages[-1]:
            return False
        gone, focus = [self.pages.pop()], self.focus.pop()
        while to is not None and len(self.pages) > 1 and self.pages[-1] is not to:
            gone.append(self.pages.pop())
            focus = self.focus.pop()
        self.frame.motion.page("reset" if len(gone) > 1 and len(self.pages) == 1 else "pop")
        below = self.pages[-1]
        self.frame.fit_page(below)
        self.set_visible_child(below)
        if focus is not None and focus.get_toplevel() is self.frame.window:
            focus.grab_focus()
        for page in gone:
            if getattr(page, "on_left", None):
                page.on_left()
            page.destroy()
        self.frame.pages_changed()
        return True

    def lay_ready(self, page):
        """PAGE, of a tab nobody has been to, in the stack and out of sight: styled, measured and laid out."""
        self._take(page, True)
        page.get_preferred_size()
        page.size_allocate(self.get_allocation())

    def replace_all(self, page):
        """PAGE alone, at depth 0 (another tab): nothing moves. The page of the
        tab before is kept by whoever holds it; what was open over it goes for good."""
        old, self.pages, self.focus = self.pages, [page], [None]
        self._take(page, True)
        self.frame.motion.page("cut")
        self.set_visible_child(page)
        for depth, other in enumerate(old):
            if other is page:
                continue
            if depth:
                if getattr(other, "on_left", None):
                    other.on_left()
                other.destroy()
            else:
                self.remove(other)
        self.frame.pages_changed()
        return page


def _drops(window):
    """GTK's own drops under the text cursor: children of WINDOW that it shows and hides as it likes."""
    found = []
    window.forall(lambda w: found.append(w) if isinstance(w, Gtk.EventBox) and w.get_mapped() and
                  "cursor-handle" in w.get_path().to_string() else None)
    return found


def blind_drop(window):
    """The drop is there and nobody sees or touches it. GTK shows it again with every letter: hidden each time, it had the whole
    window painted twice for each of them (a child that comes or goes: GTK repaints all of its parent)."""
    for drop in _drops(window):
        drop.set_opacity(0.0)
        drop.input_shape_combine_region(cairo.Region())
    return False


def no_drop(window):
    """Takes away the drop under a text cursor that was touched. GTK leaves it where it was when the page moves under it (a
    conversation whose keyboard goes), and there it takes the touches."""
    for drop in _drops(window):
        drop.hide()
    return False


def tell_field(window, motion, drops=True):
    """With each frame the compositor hears where the words stand that are typed, if that has changed. DROPS: whether a
    touched text cursor has GTK's drop to pull it by."""
    def told(_window, _cr):
        frame = getattr(window, "kite_phone", None)
        motion.head(max(0, frame.head_height()) if frame is not None else 0)
        widget = window.get_focus()
        spot = widget.translate_coordinates(window, 0, 0) if isinstance(widget, (Gtk.Entry, Gtk.TextView)) and \
            widget.get_mapped() and widget.get_editable() else None
        if spot is not None and not drops:
            GLib.idle_add(blind_drop, window)
        if spot is None:
            motion.field(0, 0, 0, 0)
        elif isinstance(widget, Gtk.TextView):
            line = widget.get_cursor_locations(None)[0]
            x, y = widget.buffer_to_window_coords(Gtk.TextWindowType.WIDGET, line.x, line.y)
            motion.field(spot[0] + x, spot[1] + y, 1, max(1, line.height))
        else:
            height = widget.get_allocated_height()
            motion.field(spot[0], spot[1] + max(0, height // 2 - 10), widget.get_allocated_width(), min(20, height))
        return False
    if motion.available:
        window.connect("draw", told)


def never_pale(window):
    """GTK gives a window without the keyboard's focus the state :backdrop,
    which themes paint paler. On a phone that is a page held by a finger or
    under a sheet, and it must not change its look: the state is taken away
    again at once, for the whole window, before anything is drawn."""
    def lit(widget, _before):
        if widget.get_state_flags() & Gtk.StateFlags.BACKDROP:
            widget.unset_state_flags(Gtk.StateFlags.BACKDROP)
    window.connect("state-flags-changed", lit)


class _Base(Gtk.Box):
    """What lies under the sheets: Tab does not go there while one is open."""
    covered = False

    def do_focus(self, direction):
        return False if self.covered else Gtk.Box.do_focus(self, direction)


SEEN_LATEST = 3000                      # ms


class Frame:
    """What makes the Gtk.Window WINDOW a phone's: `window.kite_phone`. Apart
    from the window's own class, so that a laptop app's window can have it
    too without a clash of names (adapt.py)."""

    drops = True                    # a text cursor that is touched has GTK's drop to pull it by

    def __init__(self, window):
        self.window = window
        window.kite_phone = self
        look.load()
        add_class(window, "kite-window", "km-window")
        window.set_decorated(False)
        window.set_default_size(*metrics.SCREEN)
        window.maximize()
        self.layers = Gtk.Overlay()
        self.base = _Base(orientation=Gtk.Orientation.VERTICAL)
        self.layers.add(self.base)
        Gtk.Window.add(window, self.layers)
        self.layers.show()
        self.base.show()
        self.insets = None                      # (top, right, bottom, left) from the compositor
        self.keyboard_up = False
        self.sheets = []                        # open ones, the topmost last (sheet.py)
        self.tabs = self.fab = self.snackbar = self.stack = None
        self.tab_pages, self.tab_makers, self.on_tab = {}, {}, None
        self.tabs_seen, self.ahead = set(), False       # tabs somebody has been to; whether the ones beside are made ahead
        self._ahead_due = self._ahead_waits = 0
        self.steps = []                         # (can, go) of parts that have a Back of their own
        self.on_fit = []                        # called when there is more or less room
        self.motion = Motion(window)
        self.motion.on_back = self.back
        self.motion.on_insets = self._set_insets
        self._size = None
        self.seen, self.waiting, self.watching = False, [], 0       # painted since it is there; what waits for that
        window.connect("map", self._mapped)
        window.connect("size-allocate", self._sized)
        window.connect("set-focus", self._focus_moved)
        tell_field(window, self.motion, self.drops)
        never_pale(window)
        window.connect("key-press-event", self._key)
        kiteui.kitetouch.watch_cancels()
        self._large()
        settings = Gtk.Settings.get_default()
        handler = settings.connect("notify::gtk-xft-dpi", lambda *_: self._large())
        window.connect("destroy", lambda *_: settings.disconnect(handler))
        self._page_colour()
        import kitetheme
        kitetheme.connect(self._mode_changed)
        window.connect("destroy", self._gone)

    def _gone(self, *_):
        import kitetheme
        self.ahead = False
        if self._ahead_due:
            GLib.source_remove(self._ahead_due)
            self._ahead_due = 0
        follower = kitetheme.follower()
        if follower is not None and self._mode_changed in follower.callbacks:
            follower.callbacks.remove(self._mode_changed)

    def with_pages(self):
        """Give the window a PageStack."""
        self.stack = PageStack(self)
        self.base.pack_start(self.stack, True, True, 0)
        self.stack.show()
        return self.stack

    # -- looks
    def when_seen(self, call):
        """CALL() once the window's first picture is on its way to the screen: only then can another window belong to it.
        (GTK names a window's parent when it is made, and never again; without one the compositor takes a sheet for a
        page.) A window that nobody shows is not waited for longer than SEEN_LATEST."""
        if self.seen:
            call()
            return
        self.waiting.append(call)
        GLib.timeout_add(SEEN_LATEST, self._no_picture, call)

    def _no_picture(self, call):
        if call in self.waiting:
            self.waiting.remove(call)
            call()
        return False

    def _mapped(self, *_):
        self.seen = False
        if not self.watching:
            self.watching = self.window.connect_after("draw", self._drawn)

    def _drawn(self, *_):
        self.window.disconnect(self.watching)   # nothing to do for the pictures after it
        self.seen, self.watching = True, 0
        GLib.idle_add(self._go_on)
        return False

    def _go_on(self):
        waiting, self.waiting = self.waiting, []
        for call in waiting:
            call()
        return False

    def _large(self):
        ctx = self.window.get_style_context()
        (ctx.add_class if metrics.text_scale() > metrics.CUT_SCALE + 0.01 else ctx.remove_class)("km-large")

    def _page_colour(self):
        found, c = self.window.get_style_context().lookup_color("kite_page")
        if found:
            self.motion.page_colour((int(c.red * 255) << 16) | (int(c.green * 255) << 8) | int(c.blue * 255))

    def _mode_changed(self, *_):
        self.motion.forget_pages()              # kept pictures of the pages below are in the old colours
        self._page_colour()

    # -- room
    def get_insets(self):
        """(top, right, bottom, left): where controls must not be."""
        if self.insets is not None:
            return self.insets
        return (metrics.STATUS_BAR, 0, 0 if self.keyboard_up else metrics.GESTURE_BAR, 0)

    def _set_insets(self, *insets):
        self.insets = insets
        if self.motion.available and insets[0] > 0:
            # Known before the window has its new size: tabs and the round button are there, or not, with the first frame
            # of that size. (They came one frame later, which was after the movement: they popped in.)
            before, self.keyboard_up = self.keyboard_up, self.covered_by_keyboard(insets[2])
            if before and not self.keyboard_up:
                no_drop(self.window)
        self.fit()

    @staticmethod
    def covered_by_keyboard(foot):
        return foot == 0

    def _screen_height(self):
        display, window = self.window.get_display(), self.window.get_window()
        monitor = display.get_monitor_at_window(window) if window is not None else display.get_monitor(0)
        return monitor.get_geometry().height if monitor is not None else metrics.SCREEN[1]

    def _sized(self, _w, allocation):
        size = (allocation.width, allocation.height)
        if size == self._size:
            return
        self._size = size
        # a keyboard takes a quarter of the screen or more; nothing else does
        self.keyboard_up = allocation.height < self._screen_height() * 0.8
        metrics.after_layout(self.window, self._resized)

    def _focus_moved(self, window, widget):
        """From field to field (the keyboard's Next, a tap, Tab) the page
        brings the new one into sight, clear of the keyboard's edge."""
        if self.low() and self.stack is not None:
            self.fit_page(self.stack.top_page())
        if isinstance(widget, (Gtk.Entry, Gtk.TextView)) or (widget is not None and window.get_focus_visible()):
            GLib.idle_add(lambda: widget.get_mapped() and widget.has_focus() and reveal(widget, smooth=True) and False)

    def _resized(self):
        if self.tabs is not None and self.tabs.screen != self._size[0]:
            self.tabs.fit(self._size[0])
        self.fit()
        focus = self.window.get_focus()
        if focus is not None:
            reveal(focus)
        return False

    def head_height(self):
        """What stands at the top of the page on the screen, down to where it scrolls."""
        page = self.stack.top_page() if self.stack is not None else None
        return page.head_height if isinstance(page, Page) and page.get_mapped() and not page.kite_low else 0

    def depth(self):
        return len(self.stack.pages) if self.stack is not None else 0

    def _deeper(self):
        """Something has gone a step into the app: tabs and the round button
        belong to the first page."""
        return self.depth() > 1 or any(can() for can, _go in self.steps)

    def _tabs_wanted(self):
        return self.tabs is not None and not self._deeper() and not self.keyboard_up

    def low(self):
        """The keyboard leaves next to nothing: the screen lies on its side."""
        return self.keyboard_up and self._size is not None and self._size[1] < LOW

    def under(self):
        """What the pill covers above the gesture bar."""
        return PILL + PILL_GAP if self._tabs_wanted() else 0

    def fit_page(self, page):
        top, _right, bottom, _left = self.get_insets()
        if hasattr(page, "clear_of"):
            # also while the button is away for a page on top: coming back, nothing has moved.
            # Not over the keyboard: there is no button then, and little room
            first = self.fab is not None and not self.keyboard_up and self.stack is not None and page is self.stack.pages[0]
            reach = metrics.EDGE + (PILL_GAP + PILL + metrics.SMALL if self.tabs is not None else metrics.GAP) if first else 0
            if page.clear_of != reach:
                page.clear_of = reach
                page._room()
        if hasattr(page, "set_insets"):
            page.set_insets(top, bottom, self.under())
        if hasattr(page, "set_low"):
            page.set_low(self.low())

    def fit(self):
        bottom = self.get_insets()[2]
        if self.tabs is not None:
            self.tabs.set_visible(self._tabs_wanted())
            self.tabs.set_margin_bottom(bottom + PILL_GAP)
        if self.fab is not None:
            self.fab.set_visible(not self._deeper() and not self.keyboard_up)
            self.fab.set_margin_bottom(bottom + (PILL_GAP + PILL + metrics.SMALL if self.tabs is not None else metrics.GAP))
        if self.snackbar is not None:
            self.snackbar.set_margin_bottom(self._snack_height())
        if self.stack is not None:
            for page in self.stack.pages:
                self.fit_page(page)
        for callback in self.on_fit:
            callback()
        for sheet in self.sheets:
            sheet.fit()

    # -- Back
    def pages_changed(self):
        self.fit()
        self.back_changed()

    def back_changed(self):
        page = self.stack.top_page() if self.stack is not None else None
        quiet = getattr(page, "quiet_back", False)
        self.motion.back("quiet" if quiet else "page" if self._deeper() else "leave")

    def back(self):
        if self.keyboard_up:                    # with the plug-in the compositor has done that already
            ask_keyboard("Hide")
            return True
        if self.sheets:
            self.sheets[-1].dismissed("back")
            return True
        for can, go in reversed(self.steps):
            if can():
                go()
                self.pages_changed()
                return True
        if self.stack is None:
            return False
        page = self.stack.top_page()
        if page is not None and getattr(page, "on_back", None) and page.on_back():
            return True
        return self.stack.pop()

    def leave(self):
        self.window.iconify()

    def _key(self, _w, event):
        if event.keyval == Gdk.KEY_Back or (event.keyval == Gdk.KEY_Escape and not event.state &
                                            Gtk.accelerator_get_default_mod_mask()):
            if self.back():
                return True
            if event.keyval == Gdk.KEY_Back:
                self.leave()
                return True
        return False

    # -- tabs, the round button
    def set_tabs(self, items, pages=None, active=None, on_change=None, ahead=False):
        self.ahead = ahead
        if self.tabs is not None:
            self.tabs.destroy()
            self.tabs = None
        if not items:
            self.fit()
            return None
        ids = [i[0] if isinstance(i, (tuple, list)) else i for i in items]
        if len(items) > 5 or len(set(ids)) < len(ids):
            metrics.misuse("tabs are up to five different places, not %s" % ids)
            items = [i for n, i in enumerate(items) if ids[n] not in ids[:n]]
        if active is not None and active not in ids:
            metrics.misuse("there is no tab %r" % (active,))
            active = None
        self.tab_makers = dict(pages or {})
        self.on_tab = on_change
        self.tabs = TabPill(items, self.show_tab, active, on_again=self._tab_again)
        if self._size is not None:
            self.tabs.fit(self._size[0])
        self.layers.add_overlay(takes_its_shadow(self.tabs))
        for side in ("start", "end"):
            getattr(self.tabs, "set_margin_" + side)(metrics.MARGIN)
        if self.tab_makers:
            self.show_tab(self.tabs.get_active_id())
        self.fit()
        return self.tabs

    def show_tab(self, item_id):
        if self.tabs is None or item_id not in self.tabs.buttons:
            metrics.misuse("there is no tab %r" % (item_id,))
            return
        if self.tabs.get_active_id() != item_id:
            self.tabs.set_active_id(item_id)
        page = self._tab_page(item_id)
        if page is not None and item_id not in self.tabs_seen:
            self.tabs_seen.add(item_id)
            GLib.idle_add(lambda: page.on_shown and page.on_shown() and False, priority=GLib.PRIORITY_HIGH_IDLE)    # before it is drawn
        if page is not None:
            self.stack.replace_all(page)
        if self.on_tab:
            self.on_tab(item_id)
        if self.ahead:
            self._later(AHEAD_AFTER)

    def _tab_page(self, item_id):
        if item_id not in self.tab_pages and item_id in self.tab_makers:
            maker = self.tab_makers[item_id]
            self.tab_pages[item_id] = maker() if callable(maker) else maker
        return self.tab_pages.get(item_id)

    # The first visit to a tab made its page, a tenth of a second on this phone's processor before anything answered. The
    # ones beside the page in front are made while the app is in front and nobody does anything; a paused or hidden app
    # makes none. One timer until they are there, then nothing.
    def _later(self, ms):
        if self._ahead_due:
            GLib.source_remove(self._ahead_due)
        self._ahead_due = GLib.timeout_add(ms, self._look_ahead)

    def _look_ahead(self):
        self._ahead_due = 0
        ids, here = list(self.tabs.buttons) if self.tabs is not None else [], None
        if ids:
            here = ids.index(self.tabs.get_active_id())
        beside = [i for i in ids[max(0, here - 1):here + 2] if i not in self.tab_pages and i in self.tab_makers] if ids else []
        if not beside or self.stack is None or self.window.get_window() is None:
            return False
        if not self.window.is_active():                 # again when somebody comes back to it
            if not self._ahead_waits:
                self._ahead_waits = self.window.connect("notify::is-active", self._in_front_again)
            return False
        if getattr(self.window, "kite_gliding", False) or self.keyboard_up or self._deeper() or \
                kiteui.kitetouch._WATCH["target"] is not None:      # a page moves, somebody types, a finger is down
            self._later(AHEAD_AFTER)
            return False
        page = self._tab_page(beside[0])
        self.stack.lay_ready(page)
        self._later(AHEAD_NEXT)
        return False

    def _in_front_again(self, window, _what):
        if window.is_active():
            window.disconnect(self._ahead_waits)
            self._ahead_waits = 0
            self._later(AHEAD_AFTER)

    def _tab_again(self):
        page = self.stack.top_page() if self.stack is not None else None
        if hasattr(page, "to_top"):
            page.to_top()

    def set_fab(self, icon, name, on_click):
        if self.fab is not None:
            self.fab.destroy()
            self.fab = None
        if icon:
            self.fab = Fab(icon, name, on_click)
            self.fab.set_halign(Gtk.Align.END)
            self.fab.set_valign(Gtk.Align.END)
            self.fab.set_margin_end(metrics.GAP)         # it takes touches 4 wider than it is drawn: 16 to the eye
            self.layers.add_overlay(takes_its_shadow(self.fab))
            self.fab.show_all()
            self.fit()
        return self.fab

    # -- short words
    def _snack_height(self):
        return self.get_insets()[2] + self.under() + metrics.GAP

    def snack(self, text, undo=None, action=None, on_action=None, on_final=None):
        if metrics.elsewhere(self.snack, text, undo, action, on_action, on_final):
            return None
        if self.snackbar is not None:
            self.snackbar.gone()
        if undo:
            action, on_action = "Undo", undo

        def gone(finished):
            if self.snackbar is bar:
                self.snackbar = None
            if finished and on_final:
                on_final()
        bar = self.snackbar = Snackbar(text, action, on_action, gone)
        bar.set_margin_start(metrics.MARGIN)
        beside = self.fab is not None and self.fab.get_visible()
        bar.set_margin_end(metrics.MARGIN + (metrics.OFTEN + metrics.GAP if beside else 0))
        bar.set_margin_bottom(self._snack_height())
        self.layers.add_overlay(bar)
        bar.show()
        return bar


# ---------------------------------------------------------------- to the front --
FORWARD_MS = 150
FORWARD_FOR = 12                # s: a compositor that is busy is asked again until then


def _forward(window, was_open, until):
    """An app that is open behind Home or another one is asked for again: by a notification, by a service, by a second start. GTK
    asks the compositor only with a token from the touch that led here, and those have none: nothing was to be seen.
    One that has only just been left may not have heard yet that it is not in front: WAS_OPEN asks all the same."""
    if window.get_mapped() and (was_open or not window.is_active()):
        mine = getattr(window, "kite_app_id", None) or GLib.get_prgname()          # (a web app's window has a name of its own)

        def ask():
            if kiteui.SHELL_LIB not in sys.path:
                sys.path.append(kiteui.SHELL_LIB)
            from kiteshell import wf
            busy = False
            while True:
                try:
                    state = wf.call("kite-mobile/state", timeout=2)
                    there = state.get("app_id") if state.get("base") == "app" else ""
                    typing = there and state.get("keyboard")    # nobody's letters land in another app (kite-motion-phone, interrupts)
                    if there != mine and not typing and any(t.get("app_id") == mine for t in state.get("tasks", ())):
                        wf.call("kite-mobile/open", {"app_id": mine}, timeout=2)
                    break
                except wf.Busy:                 # it waited two seconds for the answer: that is the pause between two times, too
                    if time.monotonic() > until:
                        break
                    if not busy:
                        busy = True
                        _opening(True)          # else it is paused after ten seconds, and nobody asks any more
            if busy:
                _opening(False)
        kiteui.run_async(ask, lambda _r: None, lambda _e: None)     # no such plug-in: as before
    return False


def _opening(yes):
    try:
        from kitelife import client
        client.opening(yes)
    except (ImportError, GLib.Error):           # no such service: nothing is paused
        pass


def _present(window, _own=Gtk.Window.present):
    was_open = window.get_mapped()
    _own(window)
    if window.get_window_type() == Gtk.WindowType.TOPLEVEL and window.get_transient_for() is None:
        GLib.timeout_add(FORWARD_MS, _forward, window, was_open, time.monotonic() + FORWARD_FOR)


Gtk.Window.present = _present           # each of an app's ways to say so ends there


class PhoneWindow(Gtk.ApplicationWindow):
    """An app's window: the whole screen, nothing of a laptop's title bar.

        win = PhoneWindow(application=app, title="Clock")
        win.set_tabs([("alarms", "Alarms"), ("timer", "Timer")], {"alarms": make_alarms, "timer": make_timer})
        win.set_fab("list-add-symbolic", "Add an alarm", win.add_alarm)
        win.push(page)          # over what is there; Back pops it
        win.snack("Alarm deleted", undo=win.put_back)

    Back (the edge, the key XF86Back, Escape): the topmost sheet, then the
    page's own on_back, then the page; at the first page the app is left."""

    def __init__(self, title="", **kwargs):
        super().__init__(**kwargs)
        # What this window asks holds up this window, not every app of the same program (kite-apphost): a sheet left open
        # in Files made Settings deaf. Its sheets join the group as they are made to belong to it.
        self._group = Gtk.WindowGroup()
        self._group.add_window(self)
        self.set_title(title)
        self.stack = Frame(self).with_pages()

    def do_show(self):
        # GTK gives a new window's first field the focus, and the keyboard would
        # come up by itself: only where somebody asked for it
        asked = self.get_focus()
        Gtk.ApplicationWindow.do_show(self)
        if asked is None:
            self.set_focus(None)

    def push(self, page):
        """PAGE over what is there: a Page, or any widget."""
        return self.stack.push(page)

    def pop(self, to=None):
        """Back to the page before, or down to the page TO."""
        return self.stack.pop(to)

    def back(self):
        """One step back. False when there is none: the app would be left."""
        return self.kite_phone.back()

    def back_changed(self):
        """Call it after a page's `quiet_back` was changed (a selection
        began, a form was filled in: Back then asks the page's on_back and
        nothing is previewed)."""
        self.kite_phone.back_changed()

    def leave(self):
        """To Home, still running (what Back does at the first page)."""
        self.kite_phone.leave()

    def set_tabs(self, items, pages=None, active=None, on_change=None, ahead=False):
        """The app's places: ITEMS as for TabPill (up to five), PAGES
        {id: a Page or a function that makes it}. A page is made when its tab
        is first opened and kept, with its place in the list; a tap on the
        chosen tab goes to its top. AHEAD: the pages beside the one in front are
        made already while nobody does anything, for pages that begin
        nothing by being made (no timer, no camera, no question)."""
        return self.kite_phone.set_tabs(items, pages, active, on_change, ahead)

    def show_tab(self, item_id):
        self.kite_phone.show_tab(item_id)

    def set_fab(self, icon, name, on_click):
        """The round button at the lower right of the first pages (ICON None: no more)."""
        return self.kite_phone.set_fab(icon, name, on_click)

    def snack(self, text, undo=None, action=None, on_action=None, on_final=None):
        """Say TEXT over the page's foot. UNDO() is offered as "Undo"; ON_FINAL()
        runs when it can no longer be undone. One at a time."""
        return self.kite_phone.snack(text, undo, action, on_action, on_final)

    def get_insets(self):
        """(top, right, bottom, left): where controls must not be."""
        return self.kite_phone.get_insets()


def reveal(widget, air=metrics.MARGIN, smooth=False):
    """Scroll the page so that WIDGET is in sight, clear of what lies over the
    page's head and foot."""
    child, parent = widget, widget.get_parent()
    while parent is not None and not isinstance(parent, Gtk.ScrolledWindow):
        parent = parent.get_parent()
    if parent is None:
        return
    adj = parent.get_vadjustment()
    inner = parent.get_child()
    inner = inner.get_child() if isinstance(inner, Gtk.Viewport) else inner
    spot = child.translate_coordinates(inner, 0, 0) if inner is not None else None
    if spot is None:
        return
    height = parent.get_allocated_height()
    page = parent.get_parent()
    over = page.head_height if isinstance(page, Page) else 0
    under = inner.get_margin_bottom() if isinstance(page, Page) else 0
    beyond = getattr(getattr(parent.get_toplevel(), "kite_phone", None), "beyond", None)
    if beyond is not None and height >= parent.get_toplevel().get_allocated_height():
        over, under = beyond()                  # a surface of the shell
    y = spot[1] + inner.get_margin_top()
    low, high = y - over - air, y + widget.get_allocated_height() + under + air - height
    value = adj.get_value()
    if value < high:
        value = high
    if value > low:
        value = low
    first, last = adj.get_value(), max(0, min(value, adj.get_upper() - adj.get_page_size()))
    stop = getattr(parent, "kite_reveals", None)
    if stop is not None:
        stop()
        parent.kite_reveals = None
    kinetic = getattr(parent, "kite_kinetic", None) or getattr(parent, "kinetic", None)
    if kinetic is not None and kinetic.motion is not None and kinetic.motion[0] == "way":
        kinetic.stop()                          # on its way to where the field had to be before the keyboard came
        first = adj.get_value()
    if not smooth or abs(last - first) < 1:
        adj.set_value(last)
        return
    if kinetic is not None:
        kinetic.stop(settle=True)
        if kinetic.strips is not None:
            kinetic.go_to(last)
            return
    parent.kite_reveals = metrics.animate(parent, metrics.QUICK, lambda t: adj.set_value(first + (last - first) * t))


class Application(kiteui.Application):
    """One app, one window: Application("org.kiteos.Clock", make, name="kite-clock").run(sys.argv).
    MAKE(app) returns the window; NAME is the launcher's file name (the
    window's app id); CSS a style sheet of the app's own."""

    def __init__(self, app_id, make, name=None, css=None, flags=Gio.ApplicationFlags.FLAGS_NONE):
        super().__init__(application_id=app_id, flags=flags)
        self.make, self.css, self.window = make, css, None
        if name:
            GLib.set_prgname(name)

    def do_activate(self):
        if self.window is None:
            kiteui.init()
            look.load()
            if self.css:
                look.app_css(self.css)
            self.window = self.make(self)
            self.window.connect("destroy", lambda *_: setattr(self, "window", None))
        self.window.present()
