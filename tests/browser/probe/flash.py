#!/usr/bin/env python3
"""Is there a white flash between two dark pages? flash.py OUT (root, in the test container). The second page sends its
head and says nothing for 0.6 s; what stands on the screen meanwhile is read every few hundredths of a second."""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
PACKAGE = os.path.join(HERE, "../../../kiteos/src/packages/kite-browser/usr")
DARK = "<!doctype html><meta charset=utf-8><title>%s</title><style>html{background:#101418;color:#eee}</style><h1>%s</h1>"


def main():
    import engine_test
    import wayfire
    real = engine_test.Handler.do_GET

    def answer(self):
        if not self.path.startswith("/slow"):
            return real(self)
        text = (DARK % ("slow", "slow")).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(text)))
        self.end_headers()
        self.wfile.write(text[:40])
        self.wfile.flush()
        time.sleep(0.6)
        self.wfile.write(text[40:])
    engine_test.Handler.do_GET = answer
    page = engine_test.page
    engine_test.page = lambda host, path, headers, form=None: (DARK % (host, host), [], 200) if path.startswith("/dark") else page(host, path, headers, form)
    engine_test.servers()
    screen = wayfire.Wayfire(sys.argv[1] + "/wayfire.log")
    subprocess.run(wayfire.USER + ["dbus-run-session", "--", sys.executable, os.path.abspath(__file__), "--inside"],
                   env=wayfire.env(WAYLAND_DISPLAY=screen.display), timeout=200, check=False)


def inside():
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GdkPixbuf, GLib, Gtk
    sys.path.insert(0, PACKAGE + "/lib/kite/browser")
    os.environ["KITE_BROWSER_SHARE"] = PACKAGE + "/share/kite/browser"
    from kitebrowser import engine as eng, store
    Gtk.Settings.get_default().props.gtk_application_prefer_dark_theme = True
    loop = GLib.MainContext.default()

    def until(condition, seconds=10):
        end = time.monotonic() + seconds
        while time.monotonic() < end and not condition():
            loop.iteration(False) or time.sleep(0.002)
    e = eng.Engine(store.Store("/tmp/flash/data"), "/tmp/flash/data", "/tmp/flash/cache")
    window = Gtk.Window()
    window.fullscreen()
    window.show()
    tab = eng.Tab(e, "https://news.test/dark")
    window.add(tab.show())
    window.show_all()
    until(lambda: tab.title == "news.test")
    until(lambda: False, 1)
    for name, url in (("another site", "https://shop.test/slow"), ("the same site", "https://shop.test/slow?2"), ("back", None)):
        tab.go(url) if url else tab.back()
        began, seen = time.monotonic(), []
        while time.monotonic() - began < 1.6:
            until(lambda: False, 0.03)
            subprocess.run(["grim", "-g", "100,400 40x40", "/tmp/flash.png"], check=False)
            p = GdkPixbuf.Pixbuf.new_from_file("/tmp/flash.png")
            seen.append((round(1000 * (time.monotonic() - began)), p.get_pixels()[3 * 20 + 20 * p.get_rowstride()]))
        print("%-14s brightness of the screen, 0 to 255: %s" % (name, " ".join("%d:%d" % s for s in seen)), flush=True)
    os._exit(0)


if __name__ == "__main__":
    inside() if sys.argv[1] == "--inside" else main()
