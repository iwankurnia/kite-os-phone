#!/usr/bin/python3
"""Two apps in one program, as kite-apphost has them: the first asks something, and then the other comes to the
front (behave.py, two_apps)."""
import sys

sys.path[:0] = ["/usr/lib/kite/mobile", "/usr/lib/kite/shell", "/usr/lib/kite/ui", "/usr/lib/kite/apps"]
import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402,F401

import kitemobile as km  # noqa: E402


class Asks(km.PhoneWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Asks")
        page = km.Page("Asks")
        page.add(km.Label("This app has a question"))
        self.push(page)
        GLib.timeout_add(700, lambda: km.ActionSheet(self, "A question", [
            ("user-trash-symbolic", "Delete it", lambda: None)]).open() and False)
        GLib.timeout_add(1800, lambda: Other(app).show() and False)


class Other(km.PhoneWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Other")
        page, said, times = km.Page("Other"), km.Label("pressed: 0"), []
        page.add(km.BigButton("Press me", lambda: (times.append(1), said.set_text("pressed: %d" % len(times)))), said)
        self.push(page)


km.Application("org.kiteos.TwoApps", Asks, name="kite-two-apps").run(sys.argv[:1])
