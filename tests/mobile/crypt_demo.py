#!/usr/bin/python3
"""Settings' pages about encryption with a made-up state: crypt_demo.py on|new|key|damaged"""
import sys

sys.path[:0] = ["/usr/lib/kite/mobile", "/usr/lib/kite/shell", "/usr/lib/kite/ui"]
import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402
from kitecrypt import keyview, page  # noqa: E402

STATE = {"encrypted": True, "open": True, "saved": sys.argv[1] != "new", "possible": True, "keyfiles": 0 if sys.argv[1] == "damaged" else 2}


class App(kiteui.Application):
    def do_startup(self):
        Gtk.Application.do_startup(self)
        kiteui.init("kite-settings")
        from kitemobile import look
        look.load()

    def do_activate(self):
        page.digits = lambda: 6
        window = km.PhoneWindow(application=self, title="Encryption")
        window.push(km.Page("Security"))
        window.push(page.KeyPage(keyview.SAMPLE, lambda: None) if sys.argv[1] == "key" else page.Page(STATE))
        window.present()


App(application_id="org.kiteos.CryptDemo").run()
