#!/usr/bin/env python3
"""When does a page know that it may send notifications? told.py OUT (root, in the test container)"""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
PACKAGE = os.path.join(HERE, "../../../kiteos/src/packages/kite-browser/usr")


def main():
    import engine_test
    import wayfire
    engine_test.servers()
    screen = wayfire.Wayfire(sys.argv[1] + "/wayfire.log")
    for kind in ("alone", "second", "private-before", "same-again"):
        print("==", kind, flush=True)
        subprocess.run(wayfire.USER + ["dbus-run-session", "--", sys.executable, os.path.abspath(__file__), "--inside", kind],
                       env=wayfire.env(WAYLAND_DISPLAY=screen.display), timeout=120, check=False)


def inside(kind):
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk
    sys.path.insert(0, PACKAGE + "/lib/kite/browser")
    os.environ["KITE_BROWSER_SHARE"] = PACKAGE + "/share/kite/browser"
    from kitebrowser import engine as eng, store
    loop = GLib.MainContext.default()

    def until(condition, seconds=15):
        end = time.monotonic() + seconds
        while time.monotonic() < end and not condition():
            loop.iteration(False) or time.sleep(0.005)
        return condition()
    home = "/tmp/told-" + kind
    kept = store.Store(home + "/data")
    kept.set_site("chat.test", "notifications", True)
    e = eng.Engine(kept, home + "/data", home + "/cache", None)
    t0 = time.monotonic()
    real = e.context.initialize_notification_permissions
    e.context.connect("initialize-notification-permissions", lambda *_: print("     %.2f asked, tabs %s" % (time.monotonic() - t0, [(t.url, t.typed, t.there) for t in e.tabs]), flush=True))
    del real
    window, stack = Gtk.Window(), Gtk.Stack()
    window.add(stack)
    window.show_all()

    def new(url, private=False):
        tab = eng.Tab(e, url, private=private)
        tab.on = lambda *_a: True
        view = tab.show()
        stack.add(view)
        view.show()
        stack.set_visible_child(view)
        until(lambda: not tab.loading and tab.progress >= 1.0)
        return tab

    def js(tab, script):
        answer = []

        def ready(view, result):
            try:
                answer.append(view.evaluate_javascript_finish(result).to_string())
            except GLib.Error as why:
                answer.append("error: " + why.message)
        tab.view.evaluate_javascript(script, -1, None, None, None, ready)
        until(lambda: answer)
        return answer
    if kind in ("second", "same-again"):
        new("https://news.test/")
    if kind == "private-before":
        new("https://news.test/", private=True)
    tab = new("https://chat.test/tells")
    print("  ", kind, js(tab, "Notification.permission"), "secure", js(tab, "isSecureContext"), "process", tab.process, flush=True)
    if kind == "same-again":
        tab.go("https://news.test/x")
        until(lambda: False, 2)
        tab.go("https://chat.test/again")
        until(lambda: False, 3)
        print("   again", js(tab, "Notification.permission"), js(tab, "location.href"), "process", tab.process, flush=True)


inside(sys.argv[2]) if sys.argv[1] == "--inside" else main()
