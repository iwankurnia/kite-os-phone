"""What a page of the phone's Settings is, and the kit's page it is shown in.

A page is a class with the laptop's contract (kitesettings/page.py: title, rows,
build(), shown(), hidden(), self.row() and self.anchor() for what the search
jumps to), and here also

    foot            the page's main button, set in build()
    actions()       up to two buttons beside the title
    part(name)      a page of its own under this one: "battery/sleep"
    host            the km.Page it is in (host.set_state("offline") ...)
"""
import importlib
import traceback

import kitemobile as km
import kiteui
from gi.repository import GLib, Gtk

from kitesettings.page import BasePage

from . import index


def log(text):
    print("kite-settings: %s" % text, flush=True)


class PhonePage(BasePage):
    """A page made for the phone. ARG is what follows the slash in its address."""
    foot = None
    arg = None
    host = None

    def actions(self):
        return ()

    def part(self, name):
        return None

    def push(self, page):
        """Open PAGE (a PhonePage) over this one."""
        return self.window.open(page)

    def snack(self, text, **how):
        if self.window is not None and self.on_screen:
            self.window.snack(text, **how)

    def keep(self, key, row):
        """ROW is what the search jumps to for KEY."""
        return self.anchor(key, row)


def note(text):
    """Words under a card."""
    return km.Label(text, "km-hint", lines=12)


def body(*widgets):
    """The parts of a page, one under the other."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    for widget in widgets:
        if widget is not None:
            box.pack_start(widget, False, False, 0)
    return box


def show(widget, shown=True):
    """Show it with all that is in it, or hide it for good (show_all leaves it alone)."""
    widget.set_no_show_all(False)
    if shown:
        widget.show_all()
    else:
        widget.hide()
        widget.set_no_show_all(True)


def gsettings(schema):
    """Gio.Settings for SCHEMA, or None when it is not installed (GLib would abort)."""
    from gi.repository import Gio
    source = Gio.SettingsSchemaSource.get_default()
    return Gio.Settings.new(schema) if source is not None and source.lookup(schema, True) is not None else None


def tick(chosen=True):
    """The mark of what is chosen in a list."""
    mark = kiteui.add_class(kiteui.icon_image("object-select-symbolic", 20), "km-tick")
    mark.set_opacity(1.0 if chosen else 0.0)
    return mark


def fold(title, text, *widgets):
    """A row that opens what is under it: explanations that few read."""
    holder = body(*widgets)
    holder.set_no_show_all(True)
    arrow = kiteui.icon_image("pan-down-symbolic", 16)
    row = km.Row(title, text, control=arrow, chevron=False, on_activate=lambda: turn())

    def turn():
        opening = not holder.get_visible()
        show(holder, opening)
        arrow.set_from_icon_name("pan-up-symbolic" if opening else "pan-down-symbolic", Gtk.IconSize.BUTTON)
        km.set_name(row, "%s, %s" % (title, "open" if opening else "closed"))
    km.set_name(row, title + ", closed")
    return body(km.Card(row), holder)


class Broken(PhonePage):
    """In place of a page that could not even be loaded."""

    def __init__(self, window, entry, error):
        super().__init__(window)
        self.id, self.title, self.error = entry.id, entry.title, error

    def build(self):
        raise RuntimeError(self.error)


def page_class(page_id):
    """The class of a page; its module is imported now."""
    return importlib.import_module("phonesettings.pages." + index.PAGES[page_id].module).Page


def make(window, page_id, part=None):
    """The page, or the part of it that was asked for."""
    entry = index.PAGES[page_id]
    try:
        page = page_class(page_id)(window)
        page.title = entry.title
        page.id = page_id
        under = page.part(part) if part and hasattr(page, "part") else None
        return under or page
    except Exception:                               # a broken page must not take Settings down
        log("%s did not load:\n%s" % (page_id, traceback.format_exc()))
        return Broken(window, entry, traceback.format_exc(limit=1).strip().splitlines()[-1])


class Host(km.Page):
    """PAGE in the window. It runs (shown) while it is the top page of a
    window somebody looks at, and rests (hidden) at all other times."""

    def __init__(self, window, page, row=None):
        self.page, self.wanted_row = page, row
        self.running = self.arrived = False
        error = widget = None
        page.window = window
        try:
            widget = page.build()
        except Exception:
            error = traceback.format_exc()
            log("%s could not be shown:\n%s" % (page.id, error))
        actions = page.actions() if hasattr(page, "actions") else ()
        super().__init__(page.title, actions=actions if error is None else (), foot=getattr(page, "foot", None))
        page.host = self
        if error is None:
            self.add(widget)
        else:
            self.set_state("failed", "This page could not be shown", error.strip().splitlines()[-1][:200],
                           button=("Go back", window.back))
            page.shown = page.hidden = lambda: None
        self.on_shown = self._arrived
        self.on_left = self.rest
        self.on_back = getattr(page, "on_back", None)

    def _arrived(self):
        self.arrived = True
        self.run()
        if self.wanted_row:
            GLib.timeout_add(120, self.jump, self.wanted_row)
            self.wanted_row = None

    def run(self):
        if not self.running and self.arrived:
            self.running = self.page.on_screen = True
            self._call(self.page.shown)

    def rest(self):
        if self.running:
            self.running = self.page.on_screen = False
            self._call(self.page.hidden)

    def _call(self, method):
        try:
            method()
        except Exception:
            log("%s:\n%s" % (self.page.id, traceback.format_exc()))

    def jump(self, key):
        """Bring a row into sight and mark it for a moment."""
        from kitemobile.window import reveal
        widget = self.page.anchors.get(key)
        if widget is not None and widget.get_mapped():
            reveal(widget, 40)
            context = widget.get_style_context()
            context.add_class("kite-flash")
            GLib.timeout_add(1200, lambda: context.remove_class("kite-flash") and False)
        return False
