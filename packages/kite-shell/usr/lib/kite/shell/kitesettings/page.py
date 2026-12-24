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
    available()   optional: False keeps the page out of the side bar
"""
from gi.repository import GLib

import kiteui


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

    def available(self):
        return True

    def build(self):
        raise NotImplementedError

    def shown(self):
        pass

    def hidden(self):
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
        return widget

    def anchor(self, key, widget):
        self.anchors[key] = widget
        return widget

    def later(self, work, done):
        """Run WORK() off the main loop, then DONE(result) on it, unless the
        page has left the screen in the meantime."""
        def finished(result):
            if self.on_screen:
                done(result)
                refit = getattr(self.window, "refit", None)
                if refit is not None:
                    GLib.idle_add(refit, self.id)   # the rows it filled in get their room

        def failed(error):
            print("kite-settings: %s: %s" % (self.id, error))

        kiteui.run_async(work, finished, failed)
