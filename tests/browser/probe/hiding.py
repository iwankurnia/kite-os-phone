#!/usr/bin/env python3
"""What the ad-blocking rules cost a page: hiding.py OUT (root, in the test container, after build-browser.sh and
fetch-browser-lists.sh). A page of 2500 messages, 15,000 elements, is loaded with different sets of rules."""
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
PACKAGE = os.path.join(HERE, "../../../kiteos/src/packages/kite-browser/usr")
ROWS = "".join("<div class='row m%d'><img alt='' width=36 height=36><div class='bubble x%d'><div>%s</div><small class=t>%d</small></div></div>"
               % (n % 7, n % 13, "the wind rose over the harbour and every kite in town went up " * 2, n) for n in range(2500))


def main():
    import engine_test
    import wayfire
    page = engine_test.page
    engine_test.page = lambda host, path, headers: (("<!doctype html><meta charset=utf-8><title>big</title>" + ROWS, [], 200)
                                                    if path.startswith("/big") else page(host, path, headers))
    engine_test.servers()
    subprocess.run([PACKAGE + "/lib/kite/browser/kite-browser-filters", "/tmp/rules"] +
                   [PACKAGE + "/share/kite/browser/lists/%s.txt" % n for n in ("easylist", "easyprivacy", "abpindo")], check=True)
    with open("/tmp/rules/hide.json", encoding="utf-8") as f:
        hide = json.load(f)

    def save(name, rules):
        with open("/tmp/rules/%s.json" % name, "w", encoding="utf-8") as f:
            json.dump(rules, f)
    plain = [r for r in hide if set(r["trigger"]) == {"url-filter"}]
    general = [r for r in hide if "if-domain" not in r["trigger"]]
    sites = [r for r in hide if "if-domain" in r["trigger"]]
    save("plain", plain)
    save("general", general)
    save("sites", sites)
    one = dict(plain[0], action={"type": "css-display-none", "selector": ",".join(r["action"]["selector"] for r in plain)})
    save("one", [one])
    print("rules:", {"hide": len(hide), "plain": len(plain), "general": len(general), "sites": len(sites)})
    subprocess.run("chmod -R a+rX /tmp/rules", shell=True, check=True)
    screen = wayfire.Wayfire(sys.argv[1] + "/wayfire.log")
    for variant in ("none", "network", "hide", "plain", "one", "general", "sites", "network,hide", "none"):
        subprocess.run(wayfire.USER + ["dbus-run-session", "--", sys.executable, __file__, "--inside", variant],
                       env=wayfire.env(WAYLAND_DISPLAY=screen.display), timeout=200, check=False)


def inside(variant):
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("WebKit2", "4.1")
    from gi.repository import Gio, GLib, Gtk, WebKit2
    sys.path.insert(0, PACKAGE + "/lib/kite/browser")
    from kitebrowser import memory
    loop = GLib.MainContext.default()

    def until(condition, seconds=60):
        end = time.monotonic() + seconds
        while time.monotonic() < end and not condition():
            loop.iteration(False) or time.sleep(0.002)
    context = WebKit2.WebContext(website_data_manager=WebKit2.WebsiteDataManager.new_ephemeral())
    context.set_sandbox_enabled(True)
    content = WebKit2.UserContentManager()
    store = WebKit2.UserContentFilterStore.new("/tmp/kite-probe-rules")
    if variant != "none":
        for name in variant.split(","):
            made = []
            store.save_from_file(name, Gio.File.new_for_path("/tmp/rules/%s.json" % name), None, lambda s, r: made.append(s.save_from_file_finish(r)))
            until(lambda: made)
            content.add_filter(made[0])
    window = Gtk.Window()
    settings = WebKit2.Settings(hardware_acceleration_policy=WebKit2.HardwareAccelerationPolicy.NEVER)
    view = WebKit2.WebView(web_context=context, user_content_manager=content, settings=settings)
    window.add(view)
    window.show_all()
    times = []
    for n in range(4):
        done = []
        handler = view.connect("load-changed", lambda _v, e: done.append(1) if e == WebKit2.LoadEvent.FINISHED else None)
        began = time.monotonic()
        view.load_uri("https://news.test/big?%d" % n)
        until(lambda: done)
        painted = []
        view.evaluate_javascript("document.body.offsetHeight+''", -1, None, None, None, lambda v, r: painted.append(1))
        until(lambda: painted)
        times.append(round((time.monotonic() - began) * 1000))
        view.disconnect(handler)
        until(lambda: False, 0.5)
    pids = [p for p in memory._children(os.getpid()) if "WebKitWebProces" in open("/proc/%d/comm" % p, encoding="utf-8").read()]
    print("%-14s ms: %s   MB: %d" % (variant, times, sum(memory.used_mb(p) for p in pids)), flush=True)
    os._exit(0)


if __name__ == "__main__":
    inside(sys.argv[2]) if sys.argv[1] == "--inside" else main()
