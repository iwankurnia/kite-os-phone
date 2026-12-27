#!/usr/bin/env python3
"""What WebKitGTK does with a page that has no window: hidden.py OUT (tools/local browser OUT hidden). One question after
the other; docs/WEBAPPS.md has the answers."""
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import chat_site  # noqa: E402
import engine_test  # noqa: E402


def main():
    import wayfire
    chat_site.begin(engine_test)
    engine_test.servers()
    screen = wayfire.Wayfire(sys.argv[1] + "/wayfire.log")
    env = wayfire.env(WAYLAND_DISPLAY=screen.display, KITE_BROWSER_LIB=engine_test.LIB, PYTHONUNBUFFERED="1",
                      KITE_BROWSER_SHARE=engine_test.REPO + "/kiteos/src/packages/kite-browser/usr/share/kite/browser")
    sys.exit(subprocess.run(wayfire.USER + ["dbus-run-session", "--", sys.executable, os.path.abspath(__file__), "--inside"], env=env,
                            timeout=600, check=False).returncode)


def inside():
    sys.path.insert(0, engine_test.LIB)
    sys.dont_write_bytecode = True
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk, WebKit2
    from kitebrowser import engine as eng, memory, store
    Gtk.init(None)
    loop = GLib.MainContext.default()

    def spend(seconds, until=lambda: False):
        end = time.monotonic() + seconds
        while time.monotonic() < end and not until():
            while loop.pending():
                loop.iteration(False)
            time.sleep(0.01)
    home = GLib.get_user_data_dir()
    kept = store.Store(home + "/s")
    e = eng.Engine(kept, home + "/sites", home + "/c")
    said = lambda host: [r[2] for r in chat_site.asked("/report", host)]  # noqa: E731

    def everything():
        """Processes below us, their memory (PSS) and processor time."""
        import resource
        tick, rows = os.sysconf("SC_CLK_TCK"), {}
        for pid in [os.getpid(), *memory._children(os.getpid())]:
            try:
                name = open("/proc/%d/comm" % pid).read().strip()
                stat = open("/proc/%d/stat" % pid).read().rsplit(")", 1)[1].split()
            except OSError:
                continue
            name = "page" if name.startswith("tab-") else name
            mb, cpu, n = rows.get(name, (0, 0.0, 0))
            rows[name] = (mb + memory.used_mb(pid), round(cpu + (int(stat[11]) + int(stat[12])) / tick, 2), n + 1)
        del resource
        return rows
    for host in ("facts", "chat", "worker", "rude"):
        kept.set_site(host + ".test", "notifications", True)
    print("begin", everything())

    def page(host, context=None, path="/"):
        view = WebKit2.WebView(web_context=context or e.context, settings=e.settings())
        notes = []
        view.connect("show-notification", lambda _v, n: notes.append((n.get_title(), n.get_body(), n.get_tag())) or True)
        view.connect("query-permission-state", lambda _v, q: q.finish(WebKit2.PermissionState.GRANTED) or True)
        view.connect("permission-request", lambda _v, r: r.allow() or True)
        view.load_uri("https://%s.test%s" % (host, path))
        return view, notes
    v, notes = page("facts")
    spend(5)
    print("a view without a window:", *said("facts.test"), sep="\n   ")
    v.destroy()
    data = WebKit2.WebsiteDataManager(base_data_directory=home + "/own", base_cache_directory=home + "/ownc")
    own = e._context(data)
    before = everything()
    v, notes = page("facts", own)
    spend(5)
    print("the same site with a data manager of its own (nothing stored before?):", *said("facts.test")[-2:], sep="\n   ")
    print("   what a second context costs", before, everything())
    v.destroy()
    v, notes = page("worker", own)
    spend(6)
    print("service worker:", said("worker.test"), "show-notification:", notes)
    v.destroy()
    v, notes = page("rude", own)
    spend(3)
    print("half an emoji:", [json.dumps(n) for n in notes])
    v.destroy()
    # in a window, then out of it, then in it again
    window = Gtk.Window(default_width=360, default_height=600)
    box = Gtk.Box()
    window.add(box)
    v, notes = page("facts", own)
    box.pack_start(v, True, True, 0)
    window.show_all()
    spend(4)
    n = len(said("facts.test"))
    print("in a window:", said("facts.test")[-1])
    box.remove(v)
    spend(2)
    print("taken out of it:", *said("facts.test")[n:], sep="\n   ")
    n = len(said("facts.test"))
    box.pack_start(v, True, True, 0)
    v.show()
    spend(2)
    print("put back:", *said("facts.test")[n:], sep="\n   ")
    v.hide()
    n = len(said("facts.test"))
    spend(2)
    print("hidden in its window:", *said("facts.test")[n:], sep="\n   ")
    box.remove(v)
    v.destroy()
    # a chat, three minutes; then stopped for a while
    v, notes = page("chat", own)
    spend(3)
    for word in ("one", "two"):
        with open(chat_site.SAY, "a") as f:
            f.write(word + "\n")
        began = time.time()
        spend(5, lambda w=word: any(w in r for r in said("chat.test")))
        print("message %s heard after %.2f s" % (word, time.time() - began), notes)
    a = everything()
    spend(30)
    b = everything()
    print("30 s with an open connection:", {k: round(b[k][1] - a.get(k, (0, 0))[1], 2) for k in b}, b)
    kept.close()
    os._exit(0)


main() if "--inside" not in sys.argv else inside()
