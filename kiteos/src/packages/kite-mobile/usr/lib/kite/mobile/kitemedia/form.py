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
    the page is laid out, and once more when a sheet that was closing gave the
    focus back to what had it before."""
    def grab():
        top = widget.get_toplevel()
        if widget.get_mapped() and isinstance(top, Gtk.Window) and top.get_focus() is not widget:
            widget.grab_focus()
        return False
    GLib.timeout_add(80, grab)
    GLib.timeout_add(280, grab)


def round_button(icon, name, on_click, size=24, kind=None, toggle=False):
    """A lone round button (48 to touch) that sits on something other than a
    page: a picture, a dark bar."""
    button = km.IconButton(icon, name, on_click, size=size)
    if kind:
        button.get_style_context().add_class(kind)
    return button
