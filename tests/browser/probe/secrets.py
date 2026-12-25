#!/usr/bin/env python3
"""Questions to the engine before passwords are built on it: secrets.py OUT (root, test container)."""
import json, os, subprocess, sys, threading, time
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import engine_test as et
LOGIN = "<form method=post action=/in><input id=u name=u autocomplete=username><input id=p name=p type=password><button id=go>in</button></form>"

def outer():
    import wayfire
    old = et.page
    def page(host, path, headers):
        if path == "/login":
            return et.PAGE % ("login", LOGIN + "<iframe id=f1 src='https://www.news.test/inner'></iframe><iframe id=f2 src='https://other.test/inner'></iframe>"), [], 200
        if path == "/inner":
            return et.PAGE % ("inner", "<input id=x>"), [], 200
        return old(host, path, headers)
    et.page = page
    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0)); self.path = "/after"; self.do_GET()
    et.Handler.do_POST = do_POST
    et.servers()
    screen = wayfire.Wayfire(sys.argv[1] + "/wayfire.log")
    env = wayfire.env(WAYLAND_DISPLAY=screen.display, KITE_BROWSER_LIB=et.LIB, PYTHONUNBUFFERED="1", KITE_BROWSER_SHARE=et.REPO + "/kiteos/src/packages/kite-browser/usr/share/kite/browser")
    r = subprocess.run(wayfire.USER + ["dbus-run-session", "--", sys.executable, os.path.abspath(__file__), "--inside"], env=env, timeout=300)
    sys.exit(r.returncode)

def inside():
    sys.path.insert(0, et.LIB); sys.dont_write_bytecode = True
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk, Gdk
    from kitebrowser import engine as eng, store
    from gi.repository import WebKit2
    loop = GLib.MainContext.default()
    def until(c, s=10):
        end = time.monotonic() + s
        while time.monotonic() < end:
            while loop.pending(): loop.iteration(False)
            if c(): return True
            time.sleep(.01)
        return False
    print("psl:", [eng.site_of(h) for h in ("a.github.io", "x.blogspot.com", "a.b.co.id", "login.example.org", "foo.s3.amazonaws.com", "a.pages.dev")])
    home = "/tmp/kp"
    e = eng.Engine(store.Store(home + "/d"), home + "/d", home + "/c", None)
    w = Gtk.Window(); w.show_all()
    asks = []
    def answered(m, value, reply):
        text = value.to_string(); asks.append((text, reply)); return True
    make = eng.Tab._make
    def _make(self, related=None):
        view = make(self, related)
        self.content.connect("script-message-with-reply-received::kiteask", answered)
        print("registered:", self.content.register_script_message_handler_with_reply("kiteask", eng.WORLD))
        return view
    eng.Tab._make = _make
    t = eng.Tab(e, "https://news.test/login"); t.on = lambda *a: True
    w.add(t.show()); t.view.show()
    until(lambda: not t.loading and t.progress >= 1 and t.there)
    def js(script, world=None):
        out = []
        def ready(v, r):
            try: out.append(v.evaluate_javascript_finish(r).to_string())
            except GLib.Error as why: out.append("error: " + why.message)
        t.view.evaluate_javascript(script, -1, world, None, None, ready); until(lambda: out); return out[0] if out else None
    # frames too: a user script in all frames that asks
    print("main world sees handler:", js("String(!!(window.webkit&&webkit.messageHandlers&&webkit.messageHandlers.kiteask))"))
    js("webkit.messageHandlers.kiteask.postMessage(JSON.stringify([self.origin,[...(location.ancestorOrigins||[])]])).then(v=>{globalThis.got=JSON.stringify(v)},e=>{globalThis.got='no '+e});''", eng.WORLD)
    until(lambda: asks); print("asked:", asks[0][0])
    reply = asks[0][1]; import gi.repository
    gi.require_version("JavaScriptCore", "4.1")
    from gi.repository import JavaScriptCore as JSC
    ctx = JSC.Context.new()
    print("types:", type(reply), [n for n in dir(reply) if "return" in n])
    reply.return_value(JSC.Value.new_from_json(ctx, json.dumps({"name": "a", "secret": "käse\u2028'\""})))
    until(lambda: js("String(globalThis.got)", eng.WORLD) != "undefined", 3)
    print("got:", js("String(globalThis.got)", eng.WORLD), "| page sees:", js("String(globalThis.got)"))
    print("checkVisibility:", js("String(document.querySelector('#p').checkVisibility({opacityProperty:true,visibilityProperty:true}))", eng.WORLD))
    # frames: evaluate only reaches the top; what a frame can say is tested by the real thing
    js("u.value='anna';p.value='Kite-secret-77';p.type='text';''")
    until(lambda: False, .5)
    def held():
        state = t.session_state(); return state is not None and b"Kite-secret-77" in state
    t.view.load_uri("https://news.test/other"); until(lambda: t.there.endswith("/other") and not t.loading); until(lambda: False, .5)
    print("shown password in session state after leaving:", held())
    t.view.load_uri("https://news.test/login"); until(lambda: t.there.endswith("/login") and not t.loading)
    js("u.value='anna';p.value='Kite-secret-77';document.querySelector('form').requestSubmit();''")
    until(lambda: t.there.endswith("/in") and not t.loading); until(lambda: False, .5)
    print("password in session state after POST:", t.there, held())
    from gi.repository import GLib as G
    data = t.session_state()
    try: print("title", js("document.title"))
    except Exception as x: print(x)
    open("/tmp/state.bin", "wb").write(data)
    t.view.load_uri("https://news.test/other"); until(lambda: t.there.endswith("/other") and not t.loading); until(lambda: False, .5)
    print("password in session state one page later:", held())
    # clipboard with a mark
    holder = Gtk.Invisible()
    Gtk.selection_add_target(holder, Gdk.SELECTION_CLIPBOARD, Gdk.Atom.intern("UTF8_STRING", False), 0)
    Gtk.selection_add_target(holder, Gdk.SELECTION_CLIPBOARD, Gdk.Atom.intern("text/plain;charset=utf-8", False), 0)
    Gtk.selection_add_target(holder, Gdk.SELECTION_CLIPBOARD, Gdk.Atom.intern("x-kde-passwordManagerHint", False), 1)
    def get(_w, data, info, _t):
        data.set(data.get_target(), 8, b"secret" if info == 1 else "käse".encode()) if info == 1 else data.set_text("käse", -1)
    holder.connect("selection-get", get); holder.connect("selection-clear-event", lambda *_: print("clipboard taken away") or False)
    w.present(); until(lambda: w.is_active(), 3)
    print("own:", Gtk.selection_owner_set(holder, Gdk.SELECTION_CLIPBOARD, 0))
    until(lambda: False, .5)
    p = subprocess.Popen(["sh", "-c", "wl-paste -l; wl-paste -n; echo; wl-paste -n -t x-kde-passwordManagerHint"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    until(lambda: p.poll() is not None, 5); print("wl-paste:", p.stdout.read() if p.poll() is not None else "hangs")
    c = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD); c.set_text("other", -1); until(lambda: False, .5)
    # keyring
    subprocess.run(["gnome-keyring-daemon", "--unlock", "--components=secrets", "--daemonize"], input="204118", text=True)
    gi.require_version("Secret", "1")
    from gi.repository import Secret
    s = Secret.Schema.new("org.kiteos.Test", Secret.SchemaFlags.NONE, {"what": Secret.SchemaAttributeType.STRING})
    t0 = time.monotonic(); print("store:", Secret.password_store_sync(s, {"what": "x"}, None, "Label", "abc", None), "%.0f ms" % (1000 * (time.monotonic() - t0)))
    t0 = time.monotonic(); print("lookup:", Secret.password_lookup_sync(s, {"what": "x"}, None), "%.0f ms" % (1000 * (time.monotonic() - t0)))
    print(os.listdir("/home/kite/.local/share/keyrings"))
    os._exit(0)

inside() if "--inside" in sys.argv else outer()
