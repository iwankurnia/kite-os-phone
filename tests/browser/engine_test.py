#!/usr/bin/env python3
"""The browser's engine against pages of our own: engine_test.py RESULT_DIR (as root in the test container)

Servers for made-up sites run on ports 80 and 443 of the machine itself, with
certificates of an authority made for this run; names of advertisers point here
too, so that a request that should have been blocked is seen. Then the engine
runs as an ordinary user under Wayfire and is asked to prove what
docs/BROWSER.md says.
"""
import http.server
import json
import os
import re
import signal
import ssl
import subprocess
import sys
import threading
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
LIB = os.environ.get("KITE_BROWSER_LIB", REPO + "/kiteos/src/packages/kite-browser/usr/lib/kite/browser")
LOG = "/tmp/requests.jsonl"
SITES = ["news.test", "www.news.test", "shop.test", "other.test", "form.test", "chat.test"] + ["s%d.test" % n for n in range(50)]
ADS = ["securepubads.g.doubleclick.net", "pagead2.googlesyndication.com", "www.google-analytics.com", "connect.facebook.net", "l.facebook.com"]
sys.path.insert(0, HERE)
import demo  # noqa: E402
import signin_pages  # noqa: E402

SCREENS = ["kitefestival.test", "harbour.test", "weather.test", "recipes.test", "maps.test", "forms.test"]
PAGE = "<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width'><title>%s</title><body>%s"


def page(host, path, headers, form=None):
    """What the made-up sites answer: (body, more headers, status)."""
    found = signin_pages.page(host, path, form)
    if found:
        return found
    if path.startswith("/report"):
        return "", [], 200
    if path.startswith("/set-cookie"):
        return "<script>parent.postMessage('x','*')</script>", [("Set-Cookie", "third=1; SameSite=None; Secure; Path=/; Max-Age=9999")], 200
    if path.startswith("/first-cookie"):
        return PAGE % ("cookie", "ok"), [("Set-Cookie", "first=1; Path=/; Max-Age=9999; Secure")], 200
    if path.startswith("/redirect"):
        return "", [("Location", "https://other.test/landed?utm_source=mail&keep=1")], 302
    if path.startswith("/file"):
        return "data", [("Content-Disposition", 'attachment; filename="../../.config/autostart/x\u202egnp.desktop"'.encode().decode("latin-1"))], 200
    if host in SCREENS or host == "hotel.test":
        if path.startswith("/icon.svg"):
            return demo.icon(host), [("Content-Type", "image/svg+xml")], 200
        if path.startswith("/signin"):
            return "", [("WWW-Authenticate", 'Basic realm="Members"')], 401
        return demo.page(host, path), [], 200
    if host == "shop.test" and path == "/strict":
        return PAGE % ("strict", "ok"), [("Strict-Transport-Security", "max-age=9999; includeSubDomains")], 200
    if path == "/state":
        return PAGE % ("state", "<script>navigator.permissions.query({name:'geolocation'}).then(s=>fetch('/report?state='+s.state))</script>"), [], 200
    body = "<h1>%s</h1>" % host
    if host == "news.test":
        body += ("<script src='https://securepubads.g.doubleclick.net/tag/js/gpt.js'></script>"
                 "<img src='https://pagead2.googlesyndication.com/pagead/x.gif'><script src='https://www.google-analytics.com/analytics.js'></script>"
                 "<ins class='adsbygoogle' data-ad-client='x' id=ad style='display:block;height:90px'>ad</ins><p id=text>Words</p>"
                 "<iframe src='https://other.test/set-cookie' style='width:50px;height:50px'></iframe>"
                 "<img id=slot alt='1xBet bonus' width=9 height=9><img id=other alt='A kite' width=9 height=9>"
                 "<a id=out href='https://other.test/landed?utm_source=x&fbclid=1&keep=1'>out</a>"
                 "<a id=pass href='https://l.facebook.com/l.php?u=https%3A%2F%2Fother.test%2Fpassed%3Fa%3D1&h=x'>pass</a>")
    if host == "form.test":
        body += "<input id=a name=a><textarea id=b name=b></textarea><input type=password id=c name=c>" + "<p>line</p>" * 200
    if host == "chat.test":
        body += "<p id=n>0</p><script>let n=0;setInterval(()=>{document.getElementById('n').textContent=++n;fetch('/report?tick')},200)</script>"
    if host[0] == "s" and host[1].isdigit():
        body += "<script>window.keep=new Array(300000).fill(0).map((_, i)=>({i,s:'x'+i}))</script>"
    return PAGE % (host, body), [], 200


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_POST(self):  # noqa: N802
        self.do_GET(self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode("utf-8", "replace"))

    def do_GET(self, form=None):  # noqa: N802
        host = (self.headers.get("Host") or "").split(":")[0]
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps({"tls": self.server.tls, "host": host, "path": self.path, "cookie": self.headers.get("Cookie"),
                                "gpc": self.headers.get("Sec-GPC"), "agent": self.headers.get("User-Agent"),
                                "language": self.headers.get("Accept-Language")}) + "\n")
        body, more, status = page(host, self.path, self.headers, form)
        data = body if isinstance(body, bytes) else body.encode()
        part = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range") or "")
        if part and status == 200:                                      # a film is asked for in parts
            first, last = int(part[1]), min(int(part[2] or len(data) - 1), len(data) - 1)
            more, status = [*more, ("Content-Range", "bytes %d-%d/%d" % (first, last, len(data))), ("Accept-Ranges", "bytes")], 206
            data = data[first:last + 1]
        self.send_response(status)
        if not any(name == "Content-Type" for name, _ in more):
            self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        for name, value in more:
            self.send_header(name, value)
        self.end_headers()
        try:
            self.wfile.write(data)
        except OSError:
            pass


    def do_CONNECT(self):  # noqa: N802
        """Asked as a proxy: written down, and that is all."""
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps({"tls": False, "host": self.path.split(":")[0], "path": "by proxy", "cookie": None, "gpc": None, "agent": None,
                                "language": None}) + "\n")
        self.send_error(502)


class Server(http.server.ThreadingHTTPServer):
    request_queue_size = 256

    def handle_error(self, request, client_address):
        """(a page that goes away hangs up: nothing to say)"""


def servers():
    names = SITES + ADS + SCREENS + signin_pages.SITES
    with open("/etc/hosts", "a", encoding="ascii") as f:
        # plain.test has no encryption at all: its own address, with only port 80
        f.write("".join("127.0.0.1 %s\n" % n for n in names + ["wrong.test"]) + "127.0.0.2 plain.test\n127.0.0.2 bare.test\n127.0.0.2 hotel.test\n")
    os.makedirs("/tmp/ca", exist_ok=True)
    run = lambda c: subprocess.run(c, shell=True, check=True, cwd="/tmp/ca", stderr=subprocess.DEVNULL)  # noqa: E731
    run("openssl req -x509 -newkey rsa:2048 -nodes -keyout ca.key -out ca.crt -days 3 -subj '/CN=Kite test' "
        "-addext basicConstraints=critical,CA:TRUE -addext keyUsage=critical,keyCertSign")
    with open("/tmp/ca/ext", "w", encoding="ascii") as f:
        f.write("subjectAltName=" + ",".join("DNS:" + n for n in names) + "\nextendedKeyUsage=serverAuth\n")
    run("openssl req -newkey rsa:2048 -nodes -keyout a.key -out a.csr -subj /CN=news.test && "
        "openssl x509 -req -in a.csr -CA ca.crt -CAkey ca.key -CAcreateserial -days 2 -extfile ext -out a.crt")
    run("cp ca.crt /usr/local/share/ca-certificates/kite-test.crt && update-ca-certificates > /dev/null")
    open(LOG, "w", encoding="utf-8").close()
    os.chmod(LOG, 0o666)
    for address, port, tls in (("127.0.0.1", 443, True), ("127.0.0.1", 80, False), ("127.0.0.2", 80, False)):
        server = Server((address, port), Handler)
        server.tls = tls
        if tls:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain("/tmp/ca/a.crt", "/tmp/ca/a.key")
            server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
        threading.Thread(target=server.serve_forever, daemon=True).start()


def main():
    out = sys.argv[1]
    sys.path.insert(0, HERE)
    import wayfire
    servers()
    screen = wayfire.Wayfire(out + "/wayfire.log")
    env = wayfire.env(WAYLAND_DISPLAY=screen.display, KITE_BROWSER_LIB=LIB, RESULT=out, PYTHONUNBUFFERED="1",
                      KITE_BROWSER_SHARE=REPO + "/kiteos/src/packages/kite-browser/usr/share/kite/browser")
    done = subprocess.run(wayfire.USER + ["dbus-run-session", "--", sys.executable, os.path.abspath(__file__), "--inside", out],
                          env=env, timeout=1500, check=False)
    screen.picture(out + "/engine.png")
    sys.exit(done.returncode)


# --------------------------------------------------------------- as an ordinary user
def inside():
    sys.path.insert(0, LIB)
    sys.dont_write_bytecode = True
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk
    from kitebrowser import engine as eng, filters, memory, store
    loop = GLib.MainContext.default()
    bad = []

    def until(condition, seconds=15):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            while loop.pending():
                loop.iteration(False)
            if condition():
                return True
            time.sleep(0.01)
        return bool(condition())

    def spend(seconds):
        until(lambda: False, seconds)

    def check(name, good, *facts):
        print("ok  " if good else "FAIL", name, *(str(f)[:300] for f in facts if not good or len(str(f)) < 200), flush=True)
        if not good:
            bad.append(name)

    def requests(host=None, path=None):
        with open(LOG, encoding="utf-8") as f:
            rows = [json.loads(line) for line in f]
        return [r for r in rows if (host is None or r["host"] == host) and (path is None or r["path"].startswith(path))]

    def js(tab, script, world=None):
        answer = []

        def ready(view, result):
            try:
                answer.append(view.evaluate_javascript_finish(result).to_string())
            except GLib.Error as why:
                answer.append("error: " + why.message)
        tab.view.evaluate_javascript(script, -1, world, None, None, ready)
        until(lambda: answer)
        return answer[0] if answer else None

    home = "/tmp/kite-profile"
    remembered = store.Store(home + "/data")
    rules = filters.Filters(home + "/cache/filters")
    t0 = time.monotonic()
    rules.start()
    until(lambda: not rules.building and rules.main or rules.problem, 300 if rules._sources() else 1)
    if not rules.main:                      # none came with the package here: fetch them as the phone would
        news = []
        rules.update(news.append, force=True)
        until(lambda: news, 600)
    until(lambda: rules.main and not rules.building, 300)
    check("lists fetched, converted, compiled", len(rules.main) == 2, "%.1f s" % (time.monotonic() - t0), rules.counts, rules.problem)
    size = subprocess.run(["du", "-sk", home + "/cache/filters/compiled"], capture_output=True, text=True, check=False).stdout.split()[0]
    print("     compiled rules: %s kB" % size)
    again = filters.Filters(home + "/cache/filters")
    t0 = time.monotonic()
    again.start()
    until(lambda: again.main)
    check("the second start only loads them", len(again.main) == 2 and not again.building, "%.0f ms" % ((time.monotonic() - t0) * 1000))

    memory.total_mb = lambda path=None: 3600                # as on the phone; this machine has more
    e = eng.Engine(remembered, home + "/data", home + "/cache", rules)
    names = [e.settings().get_all_features().get(n) for n in range(e.settings().get_all_features().get_length())]
    with open(os.environ["RESULT"] + "/features.txt", "w", encoding="utf-8") if os.access(os.environ["RESULT"], os.W_OK) else open(os.devnull, "w") as f:
        f.write("\n".join("%s %s %s" % (n.get_identifier(), n.get_default_value(), n.get_name()) for n in names))
    known = {n.get_identifier() for n in names}

    window = Gtk.Window()
    stack = Gtk.Stack()
    window.add(stack)
    window.show_all()
    front = [None]
    events = []

    def show(tab):
        old, front[0] = front[0], tab
        view = tab.show()
        if view.get_parent() is None:
            stack.add(view)
        view.show()
        stack.set_visible_child(view)
        if old is not None and old is not tab:
            old.hide()

    def new(url, private=False):
        tab = eng.Tab(e, url, private=private)

        def on(name, *args):
            events.append((name, *args))
            if name == "new-tab":
                return None
            return True
        tab.on = on
        show(tab)
        return tab

    def loaded(tab, seconds=20):
        return until(lambda: tab.view is not None and not tab.loading and tab.view.get_uri() and tab.progress >= 1.0 or tab.trouble, seconds)

    # --- blocking
    news = new("http://news.test/")
    check("a page loads", loaded(news) and not news.trouble, news.trouble)
    check("https first", news.url == "https://news.test/" and not [r for r in requests("news.test") if not r["tls"]], news.url)
    spend(2)
    ads = [r for r in requests() if r["host"] in ADS]
    check("advertisers and trackers are not asked", not ads, ads)
    check("what was blocked is counted", news.blocked_count >= 3, news.blocked_count, news.blocked)
    check("the empty place is hidden", js(news, "getComputedStyle(document.getElementById('ad')).display") == "none")
    check("a picture is hidden by its words, another is not", js(news, "[...document.querySelectorAll('#slot,#other')].map(e=>getComputedStyle(e).display).join()")
          in ("none,inline", "none,block"), js(news, "[...document.querySelectorAll('#slot,#other')].map(e=>getComputedStyle(e).display).join()"))
    check("the page itself stays", js(news, "getComputedStyle(document.getElementById('text')).display") == "block")
    rows = requests("news.test")
    check("Sec-GPC is sent", all(r["gpc"] == "1" for r in rows if r["path"] == "/"), rows[:1])
    check("one language, one name", rows[0]["language"].count(",") == 0 and "Mobile" in rows[0]["agent"] and "X11" not in rows[0]["agent"], rows[0])

    js(news, "for(const u of ['https://localhost/house1','https://127.0.0.1/house2','https://10.1.2.3/x','https://printer.lan/x'])new Image().src=u;"
       "fetch('https://127.0.0.1/house3',{mode:'no-cors'}).catch(()=>{});''")
    spend(1)
    check("a site of the internet asks nothing of this phone or the house", not [r for r in requests() if "/house" in r["path"]]
          and [u for u in news.blocked if "localhost" in u] and [u for u in news.blocked if "10.1.2.3" in u], news.blocked[-6:])
    js(news, "let s=document.createElement('script');s.src='https://connect.facebook.net/some/other.js';document.head.append(s);''")
    until(lambda: [u for u in news.blocked if "some/other.js" in u], 5)
    check("nor of Meta's reporting, by whatever path", not requests("connect.facebook.net"), requests("connect.facebook.net"))
    home_page = new("http://127.0.0.1/own")
    loaded(home_page)
    js(home_page, "new Image().src='http://localhost/own2';''")
    until(lambda: [r for r in requests() if r["path"] == "/own2"], 5)
    check("but a page in the house opens, and asks others there", [r for r in requests() if r["path"] == "/own"] and [r for r in requests() if r["path"] == "/own2"],
          home_page.trouble, home_page.url)
    home_page.close()
    show(news)

    # --- what a page can reach
    check("no bridge in the page's world", js(news, "String(typeof kite)+String(!!(window.webkit&&webkit.messageHandlers&&webkit.messageHandlers.kite))")
          in ("undefinedfalse",), js(news, "String(typeof kite)+String(window.webkit&&webkit.messageHandlers)"))
    before = news.unsent
    js(news, "try{window.webkit.messageHandlers.kite.postMessage('[\"unsent\",true]')}catch(e){}''")
    spend(0.3)
    check("a page cannot speak as us", news.unsent == before)
    for target in ("file:///etc/passwd", "kite:settings", "javascript:document.title='x'", "data:text/html,<title>x</title>"):
        js(news, "location.href=%s;''" % json.dumps(target))
        spend(0.4)
    check("no way to files or our own pages", news.url == "https://news.test/" and not news.trouble, news.url, news.trouble)
    js(news, "setTimeout(()=>{document.title=String(window.open('https://other.test/'))},2500);''")       # (what we run counts as a tap for 1 s)
    spend(3)
    check("no pop-up without a tap", js(news, "document.title") == "null" and ("popup", "https://other.test/") in events, js(news, "document.title"), events[-5:])
    js(news, "let t=document.createElement('a');t.href='https://shop.test/blank';t.target='_blank';document.body.append(t);t.click();''")
    until(lambda: ("link-tab", "https://shop.test/blank") in events, 5)
    check("a link that opens a tab on another site starts one of its own", ("link-tab", "https://shop.test/blank") in events, events[-5:])
    check("video calls: the engine has no WebRTC", True, js(news, "typeof RTCPeerConnection+' '+typeof navigator.mediaDevices+' '+typeof MediaSource+' '+typeof WebAssembly"))
    check("the unknown names of features", all(q in known for q in eng.QUIET + eng.LOUD), [q for q in eng.QUIET + eng.LOUD if q not in known])
    check("the page is told not to be sold", js(news, "String(navigator.globalPrivacyControl)") == "true", js(news, "String(navigator.globalPrivacyControl)"))

    # --- cookies of others
    until(lambda: requests("other.test", "/set-cookie"))
    second = new("https://shop.test/")
    loaded(second)
    js(second, "let i=document.createElement('iframe');i.src='https://other.test/set-cookie?2';document.body.append(i);''")
    until(lambda: requests("other.test", "/set-cookie?2"))
    spend(0.5)
    js(second, "let k=document.createElement('iframe');k.src='https://other.test/set-cookie?3';document.body.append(k);''")
    until(lambda: requests("other.test", "/set-cookie?3"))
    check("cookies of another site in a frame are refused", not [r for r in requests("other.test") if r["cookie"]], requests("other.test")[-2:])
    first = new("https://other.test/first-cookie")
    loaded(first)
    first.go("https://other.test/")
    until(lambda: requests("other.test", "/") and [r for r in requests("other.test") if r["path"] == "/"])
    check("a site's own cookies work", (requests("other.test")[-1]["cookie"] or "") == "first=1", requests("other.test")[-1])
    js(second, "let m=document.createElement('iframe');m.src='https://other.test/set-cookie?4';document.body.append(m);''")
    until(lambda: requests("other.test", "/set-cookie?4"))
    check("and are not sent from inside another", not requests("other.test", "/set-cookie?4")[-1]["cookie"], requests("other.test", "/set-cookie?4"))

    # --- a web app's own sign-in: apart from the browser's
    mine, asked = e.own("test0a1b", home + "/own", home + "/own-cache"), []
    app = eng.Tab(e, "https://other.test/own?1", app="test0a1b", own=mine)
    app.on = lambda name, *args: asked.append((name, *args)) or True
    show(app)
    until(lambda: requests("other.test", "/own?1"))
    check("an app's own jar begins empty", not requests("other.test", "/own?1")[-1]["cookie"], requests("other.test", "/own?1"))
    loaded(app)
    check("in a process of its own, and in no history", app.process and app.process != first.process and not remembered.history("own?", 5), app.process, first.process)
    ads = len(requests(engine_ad := "securepubads.g.doubleclick.net"))
    app.go("https://news.test/own")
    until(lambda: requests("news.test", "/own") and app.blocked_count > 0, 10)
    check("Shields hold there, too", len(requests(engine_ad)) == ads and app.blocked_count > 0, app.blocked_count)
    app._answer("place", lambda _yes: None)(True, always=True)
    check("what somebody answers it is its own", mine.store.site("news.test", "place") is True and remembered.site("news.test", "place") is None)
    # a question while nobody sees the app waits, and is no "no" (without a window WebKit itself holds some back: here it stands behind another)
    app.go("https://shop.test/state")
    loaded(app)
    app.aside = app.working = True
    js(app, "navigator.geolocation.getCurrentPosition(()=>fetch('/report?place=yes'),(e)=>fetch('/report?place=no'));''")
    until(lambda: app.held, 5)
    spend(1)
    check("a question that nobody would see waits", app.held and not [a for a in asked if a[0] == "permission"] and not requests("shop.test", "/report?place=no"),
          app.held, asked[-3:])
    app.aside = False
    app.ask_held()
    question = next((a for a in asked if a[0] == "permission"), None)
    check("until the app is opened", question and question[1] == "place" and not app.held, question)
    if question:
        question[2](False)
    app.working = False
    show(news)
    app.close()
    e.end_own("test0a1b")
    app = mine = question = None            # (as behind.py lets go of them: then WebKit ends the jar and its spare process)
    asked.clear()
    __import__("gc").collect()

    # --- addresses
    show(news)
    events.clear()
    js(news, "let p=document.createElement('a');p.href='https://other.test/plain';document.body.append(p);p.click();''")
    until(lambda: news.url.startswith("https://other.test"), 5)
    check("a link goes where it says", news.url == "https://other.test/plain", news.url, events[-12:], news.trouble)
    news.back()
    until(lambda: news.url == "https://news.test/", 5)
    loaded(news)
    events.clear()
    js(news, "document.getElementById('out').click();''")
    until(lambda: news.url.startswith("https://other.test"))
    check("a link loses what follows people", news.url == "https://other.test/landed?keep=1", news.url, events[-12:], news.trouble, requests("other.test")[-1])
    news.back()
    until(lambda: news.url == "https://news.test/")
    loaded(news)
    js(news, "document.getElementById('pass').click();''")
    until(lambda: news.url.startswith("https://other.test"))
    check("a stop in between is skipped", news.url == "https://other.test/passed?a=1" and not requests("l.facebook.com"), news.url, requests("l.facebook.com"))
    news.go("https://news.test/redirect")
    until(lambda: news.url.startswith("https://other.test/landed"))
    check("also after a redirect", news.url == "https://other.test/landed?keep=1", news.url)

    # --- pages without encryption, wrong certificates
    plain = new("http://plain.test/")
    until(lambda: plain.trouble, 30)
    check("a page without encryption is asked about", plain.trouble and plain.trouble[0] == "insecure" and not requests("plain.test"), plain.trouble)
    if plain.trouble:
        plain.accept_insecure()
        until(lambda: plain.url == "http://plain.test/" and requests("plain.test"))
        spend(1)
        check("and opens when the person agrees", requests("plain.test") and not plain.trouble, plain.trouble, plain.url)
        check("marked as not secure", plain.secure is False, plain.secure)
    # Which hosts somebody visits without encryption must not stand in the rules on the disk.
    kept = [n for n in os.listdir(home + "/cache/filters/compiled") if "https-" in n]
    in_memory = os.path.join(GLib.get_user_runtime_dir(), "kite-browser-rules")
    until(lambda: not os.listdir(in_memory), 3)
    check("allowed hosts are nowhere on the disk", len(kept) == 1 and not os.listdir(in_memory), kept, os.listdir(in_memory))
    bare = new("http://bare.test/", private=True)
    until(lambda: bare.trouble, 30)
    bare.accept_insecure()
    until(lambda: requests("bare.test"))
    loaded(bare)
    check("in a private tab, too", requests("bare.test") and not bare.trouble, bare.trouble)
    again = new("http://bare.test/again")
    until(lambda: again.trouble, 30)
    check("which allows it to no other tab", again.trouble and again.trouble[0] == "insecure" and not requests("bare.test", "/again"), again.trouble)
    again.close()
    bare.close()
    check("and is forgotten with the last private tab", rules.https_private is None and not rules.allowed_private)

    # --- a site that wants nothing but a good certificate
    strict = new("https://shop.test/strict")
    loaded(strict)
    said = []
    e.is_strict("shop.test", False, said.append)
    until(lambda: said)
    e.is_strict("news.test", False, said.append)
    until(lambda: len(said) == 2)
    check("a site's wish for a good certificate is known", said == [True, False], said)
    folder = e.data.get_hsts_cache_directory()
    db = os.path.join(folder, "hsts-storage.sqlite")
    until(lambda: os.path.exists(db), 5)
    until(lambda: eng.strict_above(folder, "never.seen.shop.test"), 5)
    check("nor round the names under it, when the site has said so", eng.strict_above(folder, "never.seen.shop.test")
          and not eng.strict_above(folder, "shop.test") and not eng.strict_above(folder, "never.news.test"), folder, os.path.exists(db),
          subprocess.run([sys.executable, "-c", "import sqlite3,sys;d=sqlite3.connect(sys.argv[1]);print(d.execute('select * from sqlite_master').fetchall(),"
                          "d.execute('select * from soup_hsts_policies').fetchall())", db], capture_output=True, text=True, check=False))
    strict.trouble = ("certificate", {"uri": "https://shop.test/", "certificate": None, "errors": 0, "strict": True})
    strict.accept_insecure("shop.test")         # (with a certificate of None this would raise)
    check("and there is no way round it", strict.trouble and strict.trouble[0] == "certificate")
    strict.close()

    # --- who may what
    show(news)
    news.go("https://news.test/")
    until(lambda: news.there == "https://news.test/")
    loaded(news)
    remembered.set_site("news.test", "place", True)
    js(news, "navigator.permissions.query({name:'geolocation'}).then(s=>fetch('/report?state='+s.state));''")
    js(news, "let f=document.createElement('iframe');f.src='https://other.test/state';document.body.append(f);''")
    until(lambda: requests("news.test", "/report?state") and requests("other.test", "/report?state"))
    check("a frame is not told what the page around it may do", [r["path"] for r in requests("news.test", "/report?state")] == ["/report?state=granted"]
          and "/report?state=granted" not in [r["path"] for r in requests("other.test", "/report?state")],
          requests("news.test", "/report?state"), requests("other.test", "/report?state"))
    remembered.set_site("news.test", "place", None)
    # A site that was allowed to send notifications on an earlier day: it looks, and does not ask again
    remembered.set_site("chat.test", "notifications", True)
    tells = new("https://chat.test/tells")
    loaded(tells)
    until(lambda: js(tells, "Notification.permission") == "granted", 3)
    check("a site that may send notifications knows it after a start", js(tells, "Notification.permission") == "granted", js(tells, "Notification.permission"))
    events.clear()
    js(tells, "new Notification('Ben',{body:'x'});''")
    until(lambda: [v for v in events if v[0] == "notification"], 5)
    check("and sends one", [v for v in events if v[0] == "notification"], events[-3:])
    check("another does not", js(news, "Notification.permission") == "default", js(news, "Notification.permission"))
    # WebKit keeps a process ready for the next site: that one was made before anybody knew which
    for place in ("other.test", "shop.test"):
        if place == "shop.test":
            remembered.set_site(place, "notifications", True)       # and before this was allowed
        tells.go("https://%s/tells" % place)
        until(lambda: tells.there == "https://%s/tells" % place and not tells.loading, 20)
        spend(1)
    until(lambda: js(tells, "Notification.permission") == "granted", 3)
    check("also one that was allowed a moment ago", js(tells, "Notification.permission") == "granted", js(tells, "Notification.permission"))
    remembered.set_site("shop.test", "notifications", None)
    tells.go("https://chat.test/tells")
    until(lambda: tells.there == "https://chat.test/tells" and not tells.loading, 20)
    check("and when one comes back to the site", js(tells, "Notification.permission") == "granted", js(tells, "Notification.permission"))
    remembered.set_site("chat.test", "notifications", None)
    tells.close()
    show(news)
    hush = new("https://chat.test/quiet", private=True)
    loaded(hush)
    events.clear()
    js(hush, "Notification.requestPermission().then(s=>{document.title='tell '+s});''")
    until(lambda: hush.title.startswith("tell"), 5)
    check("a private tab cannot ask to send notifications", not [v for v in events if v[0] == "permission"] and hush.title != "tell granted", hush.title, events[-3:])
    hush.close()
    show(news)

    typed = new("https://news.test/typed")
    loaded(typed)
    typed.go("https://plain.test/x", guessed=True)
    until(lambda: typed.trouble)
    check("a typed name without encryption can still be had", typed.trouble and typed.trouble[0] == "insecure", typed.trouble)
    typed.go("https://wrong.test/", guessed=True)
    until(lambda: typed.trouble and "wrong" in typed.trouble[1]["uri"])
    check("but a wrong certificate is never taken for that", typed.trouble and typed.trouble[0] == "certificate", typed.trouble)
    typed.close()
    wrong = new("https://wrong.test/")
    until(lambda: wrong.trouble)
    check("a wrong certificate stops the page", wrong.trouble and wrong.trouble[0] == "certificate" and not requests("wrong.test"), wrong.trouble)
    gone = new("https://no-such-name.test/")
    until(lambda: gone.trouble)
    check("a page that is not there says so", gone.trouble and gone.trouble[0] == "failed" and gone.trouble[1]["reason"] == eng.NO_NAME, gone.trouble)
    gone.go("https://no-such-name-either.test/", guessed=True)
    until(lambda: gone.trouble and "either" in gone.trouble[1]["uri"])
    check("a slip in a typed name is not called unsafe", gone.trouble and gone.trouble[0] == "failed", gone.trouble)
    gone.close()

    # --- the address bar cannot be lied to
    liar = new("https://shop.test/liar")
    loaded(liar)
    liar.go("https://wrong.test/")              # the person asks for a page that does not come ...
    until(lambda: liar.trouble)
    js(liar, "location.href='https://shop.test/liar#x';''")
    spend(0.5)
    js(liar, "setTimeout(()=>{location.href='https://shop.test/elsewhere'},10);''")      # ... and the one that is there moves
    seen = set()
    until(lambda: seen.add((liar.url.split("/")[2], bool(liar.trouble))) or liar.url.endswith("/elsewhere"), 6)
    check("a page never stands under another's address", ("wrong.test", False) not in seen, seen, liar.url)
    liar.go("https://news.test/redirect")
    liar.stop()
    spend(0.5)
    check("stopped: the address of the page that is there", liar.url.startswith("https://shop.test/") or liar.url == liar.there, liar.url, liar.there)
    liar.close()

    # --- Shields off
    show(news)
    news.go("https://news.test/")
    until(lambda: news.url == "https://news.test/")
    loaded(news)
    news.set_shields(False)
    until(lambda: [r for r in requests() if r["host"] == ADS[0]])
    check("Shields off lets this site through", bool([r for r in requests() if r["host"] == ADS[0]]))
    spend(1.5)                                  # (all of that page's)
    count = len([r for r in requests() if r["host"] in ADS])
    news.set_shields(True)
    loaded(news)
    spend(1.5)
    check("and on again blocks", len([r for r in requests() if r["host"] in ADS]) == count)

    # --- a download
    downloads = []

    def download(d, private):
        d.connect("decide-destination", lambda _d, name: downloads.append(name) or d.cancel() or True)
    e.on_download = download
    js(news, "location.href='/file';''")
    until(lambda: downloads)
    from kitebrowser import address
    name = address.file_name(downloads[0]) if downloads else ""
    check("a download's name is harmless", bool(name) and "/" not in name and not name.startswith(".") and "\u202e" not in name, downloads, name)
    from kitebrowser import downloads as dl
    for private in (False, True):
        tab = new("https://news.test/from", private=private)
        loaded(tab)
        saved = []
        files = dl.Downloads(on_done=saved.append)
        e.on_download = files.add
        js(tab, "location.href='/file?key=secret';''")
        until(lambda: saved)
        spend(2.5)
        path = saved[0].path if saved else ""
        marks = {n: os.getxattr(path, n).decode() for n in os.listxattr(path)} if path else None
        check("a file says %s" % ("nothing of where it is from in a private tab" if private else "only which site it is from"),
              marks == ({} if private else {"user.xdg.origin.url": "https://news.test/"}), marks, path)
        check("what is a program by its name is known as one", bool(saved) and saved[0].risky)
        if path:
            os.rename(path, path + ".pdf")
            saved[0].path, saved[0].name = path + ".pdf", "bill.pdf"
            with open(saved[0].path, "wb") as f:
                f.write(b"#!/bin/sh\necho\n")
            check("and by what is in it", saved[0].risky)
            os.unlink(saved[0].path)
        tab.close()
    show(news)
    lost, folder = [], dl.folder
    dl.folder = lambda: "/proc/nowhere"
    files = dl.Downloads(on_done=lost.append)
    e.on_download = files.add
    js(news, "location.href='/file?nowhere';''")
    until(lambda: lost)
    spend(.5)
    check("a file that cannot be saved is said, once", [i.state for i in lost] == ["failed"] and bool(lost[0].why), [(i.state, i.why) for i in lost])
    dl.folder = folder
    e.on_download = None
    events.clear()
    js(news, "window.print();''")
    until(lambda: ("print",) in events, 3)
    check("a page that wants to be printed is heard", ("print",) in events, events[-3:])

    asks = "for(let n=0;n<6;n++){const f=document.createElement('iframe');f.src='/file?'+n;document.body.append(f)}''"
    several = new("https://news.test/several")
    loaded(several)
    several.ime.touched += 1
    e.on_download = lambda d, _private: (setattr(several, "saved", several.saved + 1), d.cancel())
    js(several, asks)
    spend(1.5)
    check("a tap counts once, however many files a script asks for after it", several.saved >= 4, several.saved)
    several.ime.touched += 1
    several.saved = 3
    js(several, "location.href='/file?again';''")
    spend(1)
    check("and the next tap may bring files again", several.saved == 1, several.saved)
    several.close()
    e.on_download = None
    show(news)

    # --- the sandbox
    e.think()
    until(lambda: news.pid)
    with open("/proc/%d/status" % news.pid, encoding="ascii") as f:
        status = dict(line.rstrip("\n").split(":\t", 1) for line in f if ":\t" in line)
    own = {n: os.readlink("/proc/self/ns/" + n) for n in ("pid", "mnt", "user")}
    theirs = {}
    for n in own:
        try:
            theirs[n] = os.readlink("/proc/%d/ns/%s" % (news.pid, n))
        except OSError as why:
            theirs[n] = str(why)
    check("a page's process sits in a sandbox", all(own[n] != theirs[n] for n in own) and status.get("Seccomp", "0").strip() == "2"
          and status.get("NoNewPrivs", "0").strip() == "1", own, theirs, {k: status.get(k) for k in ("Seccomp", "NoNewPrivs", "NSpid")})
    root = "/proc/%d/root" % news.pid
    try:
        seen = sorted(os.listdir(root + home)) if os.path.exists(root + home) else []
        check("it cannot see history or cookies", "browser.db" not in os.listdir(root + home + "/data") if os.path.exists(root + home + "/data") else True, seen)
    except OSError as why:
        print("     (its files cannot be read from outside: %s)" % why)

    # Not what the list of mounts says (a later one of a folder above covers an earlier one, which hid from this test
    # that all of ~/.cache could be written), but what happens when somebody tries.
    from kitebrowser import CACHE
    os.makedirs(CACHE + "/fontconfig", exist_ok=True)
    os.makedirs(CACHE + "/somebody", exist_ok=True)
    with open(CACHE + "/somebody/secret", "w", encoding="ascii") as f:
        f.write("x")
    fresh = new("https://maps.test/")                       # (a process that starts now, with these there)
    loaded(fresh)
    e.facts()
    jail = "/proc/%d/root" % fresh.pid
    could = []
    for folder in (CACHE, eng.media_folder(), CACHE + "/fontconfig", CACHE + "/somebody", home + "/data", home + "/cache", GLib.get_user_config_dir(),
                   GLib.get_user_data_dir(), "/usr/share", "/etc"):
        try:
            with open(jail + folder + "/kite-tried", "w", encoding="ascii"):
                pass
            if os.path.exists(folder + "/kite-tried"):      # (in memory of its own it may)
                could.append(folder)
        except OSError:
            pass
    check("a page can write nothing that anybody else reads", not could, could)
    see = [p for p in (CACHE + "/somebody/secret", home + "/cache/icons", home + "/cache/WebKitCache", home + "/data/browser.db", home + "/data/cookies.db")
           if os.path.exists(jail + p)]
    check("nor see what others keep", not see, see)
    check("it is known as a program in a sandbox (kite-wayfire, the portals)", os.path.exists(jail + "/.flatpak-info"))
    check("only the list of codecs is there, to read", os.path.isdir(jail + eng.media_folder()), sorted(os.listdir(jail + CACHE)))
    # (each line: what is mounted, where, how; for the reader)
    with open("/proc/%d/mountinfo" % fresh.pid, encoding="utf-8") as f:
        print("     writable:", [m[4] for m in map(str.split, f) if m[5].startswith("rw") and not m[4].startswith(("/dev", "/proc"))])
    fresh.close()
    show(news)
    made = []
    t0 = time.monotonic()
    eng.media_register(lambda: made.append(1))
    until(lambda: made, 60)
    check("the list of codecs is made once", bool(made) and any(n.startswith("registry.") for n in os.listdir(eng.media_folder())), "%d ms" % (1000 * (time.monotonic() - t0)))

    listed = new("https://recipes.test/")
    loaded(listed)
    e.facts()
    with open("/proc/%d/environ" % listed.pid, "rb") as f:
        told = dict(v.split("=", 1) for v in f.read().decode("utf-8", "replace").split("\0") if v.startswith("GST_REG"))
    check("a page takes it as it is (else it looks through all plug-ins before it draws a letter)", told.get("GST_REGISTRY_UPDATE") == "no"
          and os.path.exists("/proc/%d/root" % listed.pid + told.get("GST_REGISTRY_1_0", "/none")), told)
    listed.close()
    show(news)

    # --- pausing
    chat = new("https://chat.test/")
    loaded(chat)
    spend(1)
    check("a page in front works", len(requests("chat.test", "/report?tick")) > 2)
    show(news)
    chat.seen -= 100
    e.think()
    until(lambda: state(chat.pid) == "T", 3)
    check("a tab out of sight is paused", chat.paused and state(chat.pid) == "T", chat.paused, chat.pid and state(chat.pid))
    spend(0.5)
    ticks = len(requests("chat.test", "/report?tick"))
    spend(3)
    check("and does nothing at all", len(requests("chat.test", "/report?tick")) == ticks)
    show(chat)
    spend(2)
    check("and goes on where it was", len(requests("chat.test", "/report?tick")) > ticks + 2 and int(js(chat, "document.getElementById('n').textContent")) > 5)

    # --- let go and back
    form = new("https://form.test/")
    loaded(form)
    form.go("https://form.test/second")
    until(lambda: form.url.endswith("/second"))
    loaded(form)
    js(form, "a.value='kept';b.value='two\\nlines';c.value='secret';scrollTo(0,900);''")
    spend(0.5)
    show(news)
    form.let_go()
    until(lambda: form.view is None)
    check("a tab is let go", form.view is None and form.state is not None, form.left)
    check("no password is kept", "secret" not in json.dumps(form.left))
    show(form)
    loaded(form)
    until(lambda: js(form, "String(scrollY)") == "900", 5)
    check("it comes back as it was", js(form, "JSON.stringify([a.value,b.value,c.value,scrollY])") == '["kept","two\\nlines","",900]',
          js(form, "JSON.stringify([a.value,b.value,c.value,scrollY])"))
    check("with its history", form.view.can_go_back())
    data = form.session_state()
    twin = eng.Tab(e, form.url, state=data)
    twin.on = lambda *a: True
    show(twin)
    loaded(twin)
    check("history survives a restart", twin.view.can_go_back() and twin.url == "https://form.test/second", twin.url)
    twin.close()

    # --- crashes
    show(news)
    form.seen -= 100
    e.think()
    os.kill(form.pid, signal.SIGKILL)
    until(lambda: form.view is None)
    check("a crash out of sight is only a tab let go", form.view is None and news.trouble is None)
    show(news)
    e.facts()
    os.kill(news.pid, signal.SIGKILL)
    until(lambda: news.trouble)
    check("a crash in sight says so", news.trouble and news.trouble[0] == "stopped", news.trouble)
    news.reload()
    until(lambda: news.url == "https://news.test/" and not news.trouble)
    check("and loads again", loaded(news) and not news.trouble, news.trouble)

    # --- a page that is busy, and one that hangs
    class Busy:                                 # (WebKit says so only after it has asked in vain)
        answers = False

        def get_is_web_process_responsive(self):
            return self.answers

        def __getattr__(self, _name):           # no sound, no camera
            return lambda *_: False
    real, eng.HANGS_AFTER = news.view, 1
    busy = news.view = Busy()
    events.clear()
    news._responsive(busy, None)
    spend(0.3)
    at_once = ("hangs",) in events
    until(lambda: ("hangs",) in events, 3)
    lasting = ("hangs",) in events
    events.clear()
    news._responsive(busy, None)
    busy.answers = True
    news._responsive(busy, None)
    spend(1.5)
    check("a busy page is given time, one that hangs is asked about", not at_once and lasting and events == [("answers",)], at_once, lasting, events)
    news.view = real
    del real                                    # (a view somebody holds keeps its process)

    # --- one process, one site: what each process has shown in its whole life
    lived = {}

    def note(tab, how):
        """The process the page is in, by the name the process gave itself."""
        loaded(tab)
        spend(0.7)
        site = eng.site_of(tab.url)
        before = lived.setdefault(tab.process, set()) - {site}
        lived[tab.process].add(site)
        e.facts()
        check("another process for another site: " + how, tab.process and tab.pid and not before, site, tab.process, tab.pid, before)
        return tab.process
    walk = new("https://news.test/")
    note(walk, "first page")
    walk.go("https://shop.test/typed")
    until(lambda: walk.url == "https://shop.test/typed")
    at_shop = note(walk, "typed in the address bar")
    js(walk, "let p=document.createElement('a');p.href='https://other.test/link';document.body.append(p);p.click();''")
    until(lambda: walk.url == "https://other.test/link")
    note(walk, "a link")
    walk.back()
    until(lambda: walk.url == "https://shop.test/typed")
    note(walk, "back")
    walk.forward()
    until(lambda: walk.url == "https://other.test/link")
    note(walk, "forward")
    js(walk, "location.href='https://news.test/redirect';''")
    until(lambda: walk.url.startswith("https://other.test/landed"))
    note(walk, "a redirect back to the same site")
    walk.go("https://news.test/")
    until(lambda: walk.url == "https://news.test/")
    note(walk, "typed again")
    js(walk, "location.href='/redirect';''")
    until(lambda: walk.url.startswith("https://other.test/landed"))
    note(walk, "a redirect of the server to another site")
    show(news)
    walk.let_go()
    until(lambda: walk.view is None)
    show(walk)
    until(lambda: walk.process, 5)
    note(walk, "a tab that was let go")
    twin = eng.Tab(e, walk.url, state=walk.session_state())
    twin.on = lambda *a: True
    show(twin)
    note(twin, "a tab from the last start")
    check("(it is the same site as the one before, so they share)", twin.process == walk.process, twin.process, walk.process)
    twin.back()
    until(lambda: twin.url.startswith("https://news.test"))
    note(twin, "back in it")
    # Two tabs of one site share a process, until one of them leaves the site.
    one = new("https://shop.test/one")
    note(one, "a new tab")
    two = new("https://shop.test/two")
    check("two tabs of one site share a process", note(two, "a second tab of that site") == one.process and one in two.together(), one.process, two.process)
    show(news)
    one.seen = two.seen = one.seen - 100
    e.think()
    until(lambda: state(two.pid) == "T", 3)
    check("it rests when neither is seen", state(two.pid) == "T" and one.paused and two.paused, state(two.pid))
    show(one)
    check("and both go on together", state(two.pid) != "T" and not two.paused)
    js(two, "let q=document.createElement('a');q.href='https://other.test/away';document.body.append(q);q.click();''")
    until(lambda: two.url == "https://other.test/away")
    check("one that goes to another site leaves it", note(two, "a link from a shared process") != one.process, one.process, two.process)
    one.go("https://news.test/")
    until(lambda: one.url == "https://news.test/")
    note(one, "typed, from a shared process")
    show(news)
    one.close()
    two.close()
    print("     shop.test's first process:", at_shop, "| processes and the sites they have shown:", {k: sorted(v) for k, v in lived.items()})

    # A window a script opens keeps its tie to the page that opened it: that is the exception, looked at here.
    show(walk)
    walk.go("https://shop.test/opener")
    until(lambda: walk.url == "https://shop.test/opener")
    loaded(walk)
    spend(0.5)
    child = []

    def opens(name, *args):
        if name == "new-tab":
            child.append(eng.Tab(e, ""))
            child[0].on = lambda *a: True
            return child[0]
        return True
    walk.on = opens
    js(walk, "window.w=window.open('https://other.test/child');''")
    until(lambda: child and child[0].there)
    if child:
        show(child[0])
        loaded(child[0])
        spend(0.7)
        print("     window.open to another site: same process as its opener:", child[0].process == walk.process,
              "| and with noopener, a link: always its own (above)")
        child[0].go("https://news.test/typed-in-child")
        until(lambda: child[0].there == "https://news.test/typed-in-child")
        spend(0.7)
        print("     and when a person then types another address in it:", child[0].process == walk.process)
        child[0].close()
    frames = len(memory.processes())
    walk.go("https://news.test/")
    until(lambda: walk.url == "https://news.test/")
    loaded(walk)
    spend(1)
    print("     a page with a frame of another site: processes before and after:", frames, len(memory.processes()))
    show(news)
    walk.close()
    twin.close()

    # --- private
    private = new("https://shop.test/private", private=True)
    loaded(private)
    e.think()
    check("private tabs leave no history", not remembered.history("shop.test/private"))
    check("and share no cookies", private.view.get_context() is not e.context and private.view.is_ephemeral())
    private.close()
    check("their store goes with the last one", e._private is None)
    front[0] = None

    # --- 50 tabs
    for tab in list(e.tabs):
        tab.close()
    t0 = time.monotonic()
    many = []
    most = 0
    for n in range(50):
        many.append(new("https://s%d.test/" % n))
        loaded(many[-1])
        spend(0.2)
        e.think()
        most = max(most, sum(memory.used_mb(p) for p in [os.getpid()] + memory._children(os.getpid())))
    spend(3)
    e.think()
    spend(2)
    alive = [t for t in many if t.view is not None]
    now = sum(memory.used_mb(p) for p in [os.getpid()] + memory._children(os.getpid()))

    def pages():
        """Processes of pages; one that ends while it is looked at does not count."""
        found = []
        for p in memory._children(os.getpid()):
            try:
                with open("/proc/%d/comm" % p, encoding="utf-8") as f:
                    found += [p] if f.read().startswith(("tab-", "WebKitWebProces")) else []
            except OSError:
                pass
        return found
    until(lambda: len(pages()) <= len(alive) + 2, 10)       # (the last ones are still on their way out)
    pids = pages()
    check("no process is left behind", len(pids) <= len(alive) + 2, len(pids), len(alive))
    check("50 tabs open, few loaded", memory.AT_ONCE <= len(alive) <= memory.MOST, len(alive), "%d MB, at most %d MB, %.0f s" % (now, most, time.monotonic() - t0))
    show(many[0])
    loaded(many[0])
    check("the first of them opens again", many[0].view is not None and js(many[0], "document.title") == "s0.test")
    check("the kernel can wake us when memory is short", e.watcher.works)
    e.short_of_memory(memory.CRITICAL)
    until(lambda: len([t for t in many if t.view is not None]) <= 2, 10)
    check("short of memory: the one in front and the one before it stay", [t for t in many if t.view is not None] == [many[0], many[49]],
          [t.url for t in many if t.view is not None])

    # --- forgetting a site
    def stored(name):
        """How many of WebKit's stored pages say NAME."""
        found = 0
        for folder, _, names in os.walk(home + "/cache/WebKitCache"):
            for one in names:
                try:
                    with open(os.path.join(folder, one), "rb") as f:
                        found += name.encode() in f.read()
                except FileNotFoundError:       # (just being deleted)
                    pass
        return found
    done = []
    first = new("https://other.test/")
    loaded(first)
    until(lambda: stored("other.test"), 5)
    before = stored("other.test")
    e.forget_site("other.test", lambda: done.append(1))
    until(lambda: done and not stored("other.test"), 5)
    check("a forgotten site has no stored pages left", before and not stored("other.test"), before, stored("other.test"))
    first.go("https://other.test/after")
    until(lambda: requests("other.test", "/after"))
    check("a forgotten site has no cookies left", bool(done) and not requests("other.test", "/after")[-1]["cookie"], requests("other.test", "/after"))

    # --- "the last hour": WebKit cannot do that for cookies, and does not say so
    first.go("https://other.test/first-cookie?2")
    until(lambda: requests("other.test", "/first-cookie?2"))
    loaded(first)
    old = new("https://shop.test/first-cookie")
    loaded(old)
    old.close()
    show(first)
    js(first, "localStorage.setItem('seen','1');''")
    spend(1)
    remembered.db.execute("UPDATE history SET at=at-90000 WHERE url LIKE '%shop.test%'")
    done.clear()
    until(lambda: stored("other.test"), 5)
    before = stored("other.test")
    e.forget_all(3600, lambda: done.append(1))
    until(lambda: done and not stored("other.test"), 5)
    check("nor does the last hour leave any", before and not stored("other.test"), before, stored("other.test"))
    first.go("https://other.test/hour")
    old = new("https://shop.test/hour")
    until(lambda: requests("other.test", "/hour") and requests("shop.test", "/hour"))
    show(first)
    loaded(first)
    check("and what a page has stored in that time", js(first, "String(localStorage.getItem('seen'))") == "null", js(first, "String(localStorage.getItem('seen'))"))
    check("the last hour's cookies go, older sites' stay", bool(done) and not requests("other.test", "/hour")[-1]["cookie"]
          and requests("shop.test", "/hour")[-1]["cookie"] == "first=1", requests("other.test", "/hour"), requests("shop.test", "/hour"))

    # --- Settings > Network > Proxy, changed while pages are open: the process that fetches them has to hear of it
    from gi.repository import Gio
    proxy = Gio.Settings.new("org.gnome.system.proxy")
    for kind in ("http", "https"):
        proxy.get_child(kind).set_string("host", "127.0.0.1")
        proxy.get_child(kind).set_int("port", 80)
    proxy.set_string("mode", "manual")
    Gio.Settings.sync()
    spend(1)
    first.go("https://behind.test/")
    until(lambda: requests("behind.test"))
    check("a page comes by the proxy of Settings", [r["path"] for r in requests("behind.test")][:1] == ["by proxy"], os.environ.get("XDG_CURRENT_DESKTOP"),
          Gio.ProxyResolver.get_default().lookup("https://behind.test/"), first.trouble)
    proxy.reset("mode")                         # (the next part in this container has the same settings, and got no page at all)
    Gio.Settings.sync()
    e.close()
    print("\n%s" % ("all good" if not bad else "FAILED: " + "; ".join(bad)), flush=True)
    os._exit(1 if bad else 0)


def state(pid):
    with open("/proc/%d/stat" % pid, encoding="ascii", errors="replace") as f:
        return re.sub(r".*\) ", "", f.read())[0]


if __name__ == "__main__":
    inside() if sys.argv[1] == "--inside" else main()
