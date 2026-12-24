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
from gi.repository import GLib

from kitesettings.page import BasePage
from phoneparts import Head, body, fold, note, out, section, show, tick  # noqa: F401 (the pages take them from here)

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


def store(page, key, value):
    """One of the shell's settings (kite-shell-config), off the main loop; said when it did not take it."""
    from kitesettings import util
    kiteui.run_async(lambda: util.wf_set("kite-shell", key, value),
                     lambda fine: fine or page.on_screen and page.window.snack("Not saved: the shell did not take it"))


def gsettings(schema):
    """Gio.Settings for SCHEMA, or None when it is not installed (GLib would abort)."""
    from gi.repository import Gio
    source = Gio.SettingsSchemaSource.get_default()
    return Gio.Settings.new(schema) if source is not None and source.lookup(schema, True) is not None else None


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
        self.window_of_page = window
        page.window = window
        page.later = self.later         # in place of the laptop's, which waits for ever when its work fails
        try:
            widget = page.build()
        except Exception:
            error = traceback.format_exc()
            log("%s could not be shown:\n%s" % (page.id, error))
        actions = getattr(type(page), "actions", None)          # a laptop's page may have something else of that name
        super().__init__(page.title, actions=actions(page) if actions is not None and error is None else (),
                         foot=getattr(page, "foot", None))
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
        except Exception as e:
            self.broke(e)

    def later(self, work, done):
        """kitesettings.page.BasePage.later(), and when it fails the page says so and offers to try again."""
        def finished(result):
            if not self.page.on_screen:
                return
            try:
                done(result)
            except Exception as e:
                self.broke(e)
                return
            GLib.idle_add(lambda: self.window_of_page.refit() and False)

        kiteui.run_async(work, finished, lambda e: self.page.on_screen and self.broke(e) and False)

    def broke(self, error):
        """What it was going to show could not be read or shown: in words, not an empty page or a spinner."""
        log("%s:\n%s" % (self.page.id, "".join(traceback.format_exception(error))))
        if self.page.on_screen:
            self.set_state("failed", "This page could not be read", str(error)[:200] or type(error).__name__,
                           button=("Try again", self.again))

    def again(self):
        self.set_state("ready")
        self.rest()
        self.run()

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
