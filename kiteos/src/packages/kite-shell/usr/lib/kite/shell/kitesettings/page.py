"""What every Settings page is.

A page is kitesettings/pages/NAME.py with a class `Page(BasePage)`:

    id        the name `kite-settings NAME` opens (the contract)
    title     shown in the side bar and as the page's large title
    icon      a symbolic icon name for the side bar
    keywords  words the search finds the page by
    rows      [(key, title)] or [(key, title, keywords)]: rows the search can
              jump to; build them with self.row(key, ...)
    build()   returns the page's widget; called once, the first time the page
              is shown. If it raises, an error card is shown in its place.
    shown()   the page came on screen: start listening, refresh
    hidden()  the page left the screen (or the window closed): stop
              listening. A page that is not on screen does nothing.
    reread()  read what the page shows again (after a change that failed)
    available()   optional: False keeps the page out of the side bar
"""
import traceback

from gi.repository import GLib

import kiteui

from . import widgets


class BasePage:
    id = ""
    title = ""
    icon = "preferences-system-symbolic"
    keywords = ()
    rows = ()

    def __init__(self, window=None):
        self.window = window            # the Settings window: parent of dialogs
        self.anchors = {}               # row key -> widget, for the search's jump
        self.on_screen = False
        self.heading = None             # the label of the page's title, once it is built
        self.visit = 0                  # counts the times it came on screen
        self.telling = False            # a "could not be saved" is up

    def available(self):
        return True

    def build(self):
        raise NotImplementedError

    def shown(self):
        pass

    def hidden(self):
        pass

    def reread(self):
        pass

    # -- helpers for pages --
    def row_title(self, key):
        for row in self.rows:
            if row[0] == key:
                return row[1]
        return key

    def row(self, key, subtitle=None, control=None, icon=None, on_activate=None, title=None):
        """A card row the search can jump to; its title comes from `rows`."""
        widget = kiteui.Row(title or self.row_title(key), subtitle, icon=icon, control=control,
                            on_activate=on_activate)
        self.anchors[key] = widget
        if control is not None:
            widgets.speak_inside(control, widget.title.get_text())
        return widget

    def set_heading(self, text=None):
        """The words at the page's top: a sub-page's title, or the page's own again."""
        if self.heading is not None:
            self.heading.set_text(text or self.title)

    def anchor(self, key, widget):
        self.anchors[key] = widget
        return widget

    def later(self, work, done, extra=False):
        """Run WORK() off the main loop, then DONE(result) on it, unless the
        page has left the screen in the meantime. When either raises, the page
        says so and offers to try again, instead of waiting for ever; with
        EXTRA (a part the page can do without) the reason only goes to the log."""
        visit = self.visit

        def here():
            return self.on_screen and self.visit == visit

        def finished(result):
            if not here():
                return
            try:
                done(result)
            except Exception as e:
                traceback.print_exc()
                failed(e)
                return
            refit = getattr(self.window, "refit", None)
            if refit is not None:
                GLib.idle_add(refit, self.id)   # the rows it filled in get their room

        def failed(error):
            print("kite-settings: %s: %s" % (self.id, error))
            trouble = getattr(self.window, "show_trouble", None)
            if not extra and trouble is not None and here():
                trouble(self, error)

        kiteui.run_async(work, finished, failed)

    def save(self, work, what="The setting could not be saved", then=None):
        """Carry out a change: WORK() off the main loop, then THEN() if the
        page is still up. When it answers False or raises, say so (WHAT) and
        show again what is really set."""
        def done(ok):
            if ok is False:
                failed("The desktop's settings program did not take it.")
            elif then is not None and self.on_screen:
                then()

        def failed(error):
            print("kite-settings: %s: %s: %s" % (self.id, what, error))
            if self.on_screen:
                self.reread()
                if not self.telling:            # a slider asks many times over
                    self.telling = True
                    kiteui.message(self.window, what, str(error), error=True)
                    self.telling = False

        kiteui.run_async(work, done, failed)
