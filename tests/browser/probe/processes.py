#!/usr/bin/env python3
"""How many processes WebKit keeps, and what makes it keep them: processes.py OUT (root, in the test container)."""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
VARIANTS = ("plain", "swap", "swap first", "swap viewer", "swap kill", "swap no-page-cache")


def main():
    import engine_test
    import wayfire
    engine_test.servers()
    screen = wayfire.Wayfire(sys.argv[1] + "/wayfire.log")
    for variant in VARIANTS:
        subprocess.run(wayfire.USER + ["dbus-run-session", "--", sys.executable, __file__, "--inside", variant],
                       env=wayfire.env(WAYLAND_DISPLAY=screen.display), timeout=200, check=False)


def inside(variant):
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("WebKit2", "4.1")
    from gi.repository import GLib, Gtk, WebKit2
    sys.path.insert(0, os.path.join(HERE, "../../../kiteos/src/packages/kite-browser/usr/lib/kite/browser"))
    from kitebrowser import memory
    loop = GLib.MainContext.default()

    def until(condition, seconds=15):
        end = time.monotonic() + seconds
        while time.monotonic() < end and not condition():
            while loop.pending():
                loop.iteration(False)
            time.sleep(0.01)

    if "first" in variant:
        WebKit2.WebContext(website_data_manager=WebKit2.WebsiteDataManager.new_ephemeral()).set_cache_model(WebKit2.CacheModel.DOCUMENT_BROWSER)
    context = WebKit2.WebContext(website_data_manager=WebKit2.WebsiteDataManager.new_ephemeral(),
                                 process_swap_on_cross_site_navigation_enabled="swap" in variant)
    context.set_sandbox_enabled(True)
    context.set_cache_model(WebKit2.CacheModel.DOCUMENT_VIEWER if "viewer" in variant else WebKit2.CacheModel.DOCUMENT_BROWSER)
    settings = WebKit2.Settings(hardware_acceleration_policy=WebKit2.HardwareAccelerationPolicy.NEVER)
    if "no-page-cache" in variant:
        settings.set_enable_page_cache(False)
    window = Gtk.Window()
    box = Gtk.Stack()
    window.add(box)
    window.show_all()

    def count():
        pids = [p for p in memory._children(os.getpid()) if "WebKitWebProces" in open("/proc/%d/comm" % p, encoding="utf-8").read()]
        return "%2d web processes, %4d MB" % (len(pids), sum(memory.used_mb(p) for p in pids))

    def view(url, **more):
        v = WebKit2.WebView(settings=settings, **(more or {"web_context": context}))
        v.show()
        box.add(v)
        box.set_visible_child(v)
        go(v, url)
        return v

    def go(v, url):
        done = []
        handler = v.connect("load-changed", lambda _v, e: done.append(1) if e == WebKit2.LoadEvent.FINISHED else None)
        v.load_uri(url)
        until(lambda: done)
        v.disconnect(handler)
        until(lambda: False, 0.4)

    views = []
    for n in range(10):
        views.append(view("https://s%d.test/" % n))
        if len(views) > 2:
            old = views.pop(0)
            if "kill" in variant:
                old.terminate_web_process()
            box.remove(old)
            old.destroy()
            del old
    until(lambda: False, 3)
    print("%-20s ten tabs, two kept:            %s" % (variant, count()), flush=True)
    for n in range(10, 18):
        go(views[-1], "https://s%d.test/" % n)
    until(lambda: False, 3)
    print("%-20s then one of them at 8 sites:   %s" % (variant, count()), flush=True)
    twin = view("https://s17.test/twin", related_view=views[-1])
    before = count()
    go(twin, "https://s20.test/")
    print("%-20s one that shares a process: %s, gone to another site: %s" % (variant, before, count()), flush=True)
    until(lambda: False, 20)
    print("%-20s 20 s later:                    %s" % (variant, count()), flush=True)
    os._exit(0)


if __name__ == "__main__":
    inside(sys.argv[2]) if sys.argv[1] == "--inside" else main()
