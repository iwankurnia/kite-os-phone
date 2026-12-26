#!/usr/bin/env python3
"""What the ad-blocking rules cost a page: hiding.py OUT (root, in the test container, after build-browser.sh and
fetch-browser-lists.sh). A page of 2500 messages, 15,000 elements, is loaded with different sets of rules."""
import json
import os
import re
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

    def pictures():
        n = iter(range(10 ** 6))
        return re.sub("<img alt=''", lambda _m: "<img alt='' loading=lazy src='/face%d.svg'" % (next(n) % 24), ROWS)
    kinds = {"plain": ROWS, "links": ROWS.replace("<small class=t>", "<a href=/somewhere/x/y>z</a><small class=t>"), "pictures": pictures(),
             # as React writes them: no classes, everything in the style attribute
             "styles": re.sub("class='[^']*'|class=t", "style='display:flex;padding:6px 12px;border-radius:14px'", ROWS)}

    def answer(host, path, headers, form=None):
        if path.startswith("/face"):
            return "<svg xmlns='http://www.w3.org/2000/svg' width='36' height='36'/>", [("Content-Type", "image/svg+xml"), ("Cache-Control", "max-age=600")], 200
        if path.startswith("/big-"):
            return "<!doctype html><meta charset=utf-8><title>big</title>" + kinds[path[5:].split("?")[0]], [], 200
        return page(host, path, headers, form)
    engine_test.page = answer
    engine_test.servers()
    subprocess.run([PACKAGE + "/lib/kite/browser/kite-browser-filters", "/tmp/rules"] +
                   [PACKAGE + "/share/kite/browser/lists/%s.txt" % n for n in ("easylist", "easyprivacy", "abpindo")], check=True)
    with open("/tmp/rules/hide.json", encoding="utf-8") as f:
        hide = json.load(f)

    def save(name, rules):
        with open("/tmp/rules/%s.json" % name, "w", encoding="utf-8") as f:
            json.dump(rules, f)
    # The general rules' selectors by what the engine can look them up with.
    general = [x for r in hide if "if-domain" not in r["trigger"] and r["action"]["type"] == "css-display-none" for x in r["action"]["selector"].split(",")
               if x.count("(") == x.count(")") and x.count("[") == x.count("]")]

    def key(x):
        if ":has" in x or ":not" in x or ":is" in x:
            return "pseudo"
        last = re.split(r"[ >+~]+(?![^\[]*\])", x.strip())[-1]
        bare = re.sub(r"\[[^\]]*\]", "", last)
        return "classid" if "." in bare or "#" in bare else "links" if re.match(r"a\b", bare) else "tags" if bare and "[" not in last else "attributes"
    groups = {}
    for x in general:
        groups.setdefault(key(x), []).append(x)
    print("general selectors:", {k: len(v) for k, v in groups.items()})
    print("attributes:", groups.get("attributes", [])[:200])
    print("pseudo:", groups.get("pseudo", [])[:60])
    for name, found in groups.items():
        save(name, [{"trigger": {"url-filter": ".*"}, "action": {"type": "css-display-none", "selector": ",".join(found[n:n + 100])}} for n in range(0, len(found), 100)])
    subprocess.run("chmod -R a+rX /tmp/rules", shell=True, check=True)
    screen = wayfire.Wayfire(sys.argv[1] + "/wayfire.log")
    for variant in [r + " " + kind for kind in kinds for r in ("none", "network", "hide", "network,hide,links")]:
        subprocess.run(wayfire.USER + ["dbus-run-session", "--", sys.executable, os.path.abspath(__file__), "--inside", variant],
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
    variant, kind = variant.split()
    if variant != "none":
        if "links" in variant:
            with open("/tmp/rules/links.json", encoding="utf-8") as f, open(PACKAGE + "/share/kite/browser/links.js", encoding="utf-8") as g:
                content.add_script(WebKit2.UserScript.new_for_world(g.read().replace("LISTS);", f.read() + ");"), WebKit2.UserContentInjectedFrames.ALL_FRAMES,
                                                                    WebKit2.UserScriptInjectionTime.START, "kite", None, None))
        for name in variant.removesuffix(",links").split(","):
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
        view.load_uri("https://news.test/big-%s?%d" % (kind, n))
        until(lambda: done)
        painted = []
        view.evaluate_javascript("document.body.offsetHeight+''", -1, None, None, None, lambda v, r: painted.append(1))
        until(lambda: painted)
        times.append(round((time.monotonic() - began) * 1000))
        if n == 3:
            until(lambda: False, 1)
        view.disconnect(handler)
        until(lambda: False, 0.5)
    pids = [p for p in memory._children(os.getpid()) if "WebKitWebProces" in open("/proc/%d/comm" % p, encoding="utf-8").read()]
    print("%-9s %-18s ms: %s   MB: %d" % (kind, variant, times, sum(memory.used_mb(p) for p in pids)), flush=True)
    os._exit(0)


if __name__ == "__main__":
    inside(sys.argv[2]) if sys.argv[1] == "--inside" else main()
