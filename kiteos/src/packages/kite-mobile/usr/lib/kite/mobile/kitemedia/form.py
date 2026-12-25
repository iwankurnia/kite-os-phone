"""An app of the laptop whose window class is kept (with all it knows and does)
and given a phone's screens: the class is inherited, what it built on the
screen is built anew here.

    def window(Base, parts):            # called by the app on a phone
        class Phone(Base):
            def _build(self, ...):
                self.phone = Form(self)
                self.phone.push(km.Page(...))
        return Phone

Base is a kiteui.Window, which on a phone has a title row and one child
(kitemobile/adapt.py). A Form puts both away and gives the window pages.
"""
import kitemobile as km
from gi.repository import GLib, Gtk

from kitemobile import metrics

from . import look


class Form:
    def __init__(self, window, pages=True):
        look()
        self.window = window
        self.frame = window.kite_phone
        window.header.set_no_show_all(True)
        window.header.hide()
        body = window._kite_body
        body.set_no_show_all(True)
        body.hide()
        self.stack = self.frame.with_pages() if pages else None
        snack_over_foot(self.frame)

    def fill(self, widget):
        """WIDGET over the whole screen, under the bars too (no pages)."""
        self.frame.base.pack_start(widget, True, True, 0)
        widget.show_all()

    def push(self, page):
        return self.stack.push(page)

    def pop(self, to=None):
        return self.stack.pop(to)

    def top(self):
        return self.stack.top_page()

    def snack(self, text, **how):
        return self.frame.snack(text, **how)

    def back_changed(self):
        self.frame.back_changed()

    def step(self, can, go):
        """GO() on Back while CAN(): a part with a Back of its own."""
        self.frame.steps.append((can, go))

    def insets(self):
        return self.frame.get_insets()

    def on_fit(self, callback):
        self.frame.on_fit.append(callback)

    def across(self):
        return self.window.get_allocated_width() > self.window.get_allocated_height()


def snack_over_foot(frame, foot=None):
    """Words for a moment ("Moved to the trash", Undo) stand over the page's foot,
    not on it: seven seconds are long for somebody who wants the red button of a
    recorder. FOOT(): how high it is where a window has no pages."""
    plain = frame._snack_height

    def height():
        page = frame.stack.top_page() if frame.stack is not None else None
        holder = getattr(page, "foot_holder", None) if getattr(page, "foot", None) is not None else None
        own = foot or getattr(page, "over_foot", None)      # (a page that lays its own bar over what it shows)
        high = own() if own else holder.get_preferred_height()[1] if holder is not None else 0
        return high + metrics.SMALL if high else plain()
    frame._snack_height = height


class Sight:
    """Is this app what the person looks at? CALLBACK(yes) when that changes.
    A window that lost the focus to a sheet or a file chooser of its own is
    still in front; those are windows too, and when one of them loses the focus
    to Home the app is gone, although its first window hears nothing of it."""
    WAIT = 400                              # ms: from one of its windows to the other nobody has the focus

    def __init__(self, window, callback):
        self.window, self.callback = window, callback
        self.seen = True
        self.heard = {}                     # a window of ours -> its handler
        self.timer = 0
        self._hear(window)
        window.connect("destroy", self._gone)

    def _hear(self, window):
        if window not in self.heard:
            self.heard[window] = window.connect("notify::is-active", self._look)
            if window is not self.window:
                window.connect("destroy", lambda w: self.heard.pop(w, None) and self._look())

    def _any(self):
        found = False
        for window in Gtk.Window.list_toplevels():
            if self._ours(window):
                self._hear(window)
                found = found or window.is_active()
        return found

    def _ours(self, window):                # (kite-apphost has windows of other apps too)
        while window is not None and window is not self.window:
            window = window.get_transient_for()
        return window is not None

    def _look(self, *_):
        if self._any():
            if self.timer:
                GLib.source_remove(self.timer)
                self.timer = 0
            self._say(True)
        elif not self.timer:
            self.timer = GLib.timeout_add(self.WAIT, self._late)

    def _late(self):
        self.timer = 0
        self._say(self._any())
        return False

    def _say(self, seen):
        if seen != self.seen:
            self.seen = seen
            self.callback(seen)

    def _gone(self, *_):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        for window, handler in self.heard.items():
            if window is not self.window and window.handler_is_connected(handler):
                window.disconnect(handler)
        self.heard = {self.window: 0}


class Nothing:
    """Stands for the laptop's side columns and bars, which a phone has not:
    whatever is asked of it is done and answers False."""

    def __getattr__(self, _name):
        return self

    def __call__(self, *_args, **_how):
        return False

    def __bool__(self):
        return False


def light(widget, on, name):
    """Add or take the style class NAME."""
    ctx = widget.get_style_context()
    (ctx.add_class if on else ctx.remove_class)(name)


def focus_soon(widget):
    """The keyboard for WIDGET, a field that was only just put on the page. Once
    it is there and the page is laid out, and once more when a sheet that was closing gave the
    focus back to what had it before."""
    def grab():
        top = widget.get_toplevel()
        if widget.get_mapped() and isinstance(top, Gtk.Window) and top.get_focus() is not widget:
            widget.grab_focus()
        return False
    asked, link = GLib.get_monotonic_time(), []

    def there(*_):
        while link:
            widget.disconnect(link.pop())
        if GLib.get_monotonic_time() - asked < 5e6:         # later it is another visit, and nobody asked
            GLib.timeout_add(80, grab)
            GLib.timeout_add(280, grab)
    if widget.get_mapped():
        there()
    else:                               # not by the clock: a slow phone may take longer than that to show it
        link.append(widget.connect("map", there))


def round_button(icon, name, on_click, size=24, kind=None, toggle=False):
    """A lone round button (48 to touch) that sits on something other than a
    page: a picture, a dark bar."""
    button = km.IconButton(icon, name, on_click, size=size)
    if kind:
        button.get_style_context().add_class(kind)
    return button
