"""One window for all starts of a program: Calendar's and Weather's."""
import os

import kitemobile as km

km.PhoneWindow                                              # loads GTK and the toolkit
import kiteui  # noqa: E402
from gi.repository import Gio, GLib  # noqa: E402


class App(kiteui.Application):
    """MAKE(app) makes the window; its `arrive(arguments)` is called each time the program is started. CSS: a sheet of its own."""

    def __init__(self, app_id, make, name, css=None):
        super().__init__(application_id=app_id, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.make, self.css, self.window = make, css, None
        GLib.set_prgname(name)

    def do_command_line(self, line):
        folder, arguments = line.get_cwd(), line.get_arguments()[1:]
        if self.window is None:
            kiteui.init()
            from kitemobile import look
            look.load()
            if self.css:
                look.app_css(self.css)
            self.window = self.make(self)
            self.window.connect("destroy", lambda *_: setattr(self, "window", None))
        self.window.arrive([os.path.join(folder, a) if not a.startswith(("-", "/", "file:")) and folder and os.path.exists(os.path.join(folder, a)) else a
                            for a in arguments])
        self.window.present()
        return 0
