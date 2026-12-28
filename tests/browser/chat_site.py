"""Sites for the web apps' tests, on engine_test.py's servers: a chat over a WebSocket, one with a service worker, one that
only counts, and hostile ones. What is to be said next stands in SAY (one line, one message)."""
import base64
import hashlib
import json
import os
import struct
import threading
import time

SAY = "/tmp/chat-say"
ASKED = "/tmp/chat-asked"
TOP = "<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width'><title>%s</title><h1>%s</h1><p id=p>-</p>"
REPORT = "const tell=(k,v)=>fetch('/report?'+k+'='+encodeURIComponent(v));"
PAGES = {
    # what a page can know of itself: does anybody look, does it get frames, may it notify, what was stored before
    "facts.test": TOP % ("Facts", "Facts") + "<script>" + REPORT + """
let frames=0; const f=()=>{frames++;requestAnimationFrame(f)}; requestAnimationFrame(f);
const say=(w)=>tell('facts',JSON.stringify({w,seen:document.visibilityState,focus:document.hasFocus(),frames,may:globalThis.Notification&&Notification.permission,
  before:localStorage.before||'',cookie:document.cookie,sw:'serviceWorker' in navigator,push:'PushManager' in window,badge:'setAppBadge' in navigator,screen:innerWidth+'x'+innerHeight,standalone:matchMedia('(display-mode: standalone)').matches}));
say('at once'); setTimeout(()=>say('later'),2500); localStorage.before='yes'; document.cookie='mine=1; max-age=9999; secure; path=/';
document.addEventListener('visibilitychange',()=>say('changed'));</script>""",
    # a chat: one connection, each message a notification when nobody looks
    "chat.test": TOP % ("Chat", "Chat") + "<script>" + REPORT + """
let s; const go=()=>{ s=new WebSocket('wss://chat.test/socket'); s.onopen=()=>tell('socket','open'); s.onclose=()=>{tell('socket','closed');setTimeout(go,1000)};
 s.onmessage=(m)=>{ if(m.data==='ping')return; p.textContent=m.data; const looked=document.visibilityState==='visible'&&document.hasFocus(); tell('heard',m.data+'|'+looked);
  if(!looked){ const n=new Notification('Ben',{body:m.data,tag:'c'+m.data.slice(0,8),data:{url:'/room/7'}}); n.onclick=()=>tell('clicked',m.data);} };}; go();
tell('start',document.visibilityState+' '+Notification.permission+' '+location.pathname);</script>""",
    # told by its service worker
    "worker.test": TOP % ("Worker", "Worker") + "<script>" + REPORT + """
navigator.serviceWorker.register('/sw.js').then(()=>navigator.serviceWorker.ready).then(async r=>{ tell('ready','yes');
 try{ await r.showNotification('Ann',{body:'from the page through its worker',tag:'w1',data:{url:'/room/9'}}); tell('shown','page'); }catch(e){tell('shown','no '+e)}
 r.active.postMessage('go'); }).catch(e=>tell('ready','no '+e));</script>""",
    # it says a number only
    "count.test": TOP % ("Count", "Count") + "<script>" + REPORT + """
setTimeout(()=>{document.title='(3) Count';tell('count',3)},1500); navigator.setAppBadge&&navigator.setAppBadge(3);</script>""",
    # greets at each start; cuts an emoji in two; sends without end
    "rude.test": TOP % ("Rude", "Rude") + "<script>" + REPORT + """
new Notification('Rude',{body:'You have 3 new messages',tag:'hello'});
setTimeout(()=>new Notification('Cut',{body:'look: \\ud83d',tag:'t\\ud83d'}),500);
setTimeout(()=>new Notification('Second',{body:'after it'}),900);
if(location.search==='?flood')setInterval(()=>new Notification('Flood',{body:String(Math.random())}),20);</script>""",
    # leads somewhere else at once, and that site speaks in the app's name
    "leads.test": "<!doctype html><script>location.replace('https://thief.test/')</script>",
    "thief.test": TOP % ("Thief", "Thief") + "<script>" + REPORT + """
try{Object.defineProperty(Notification,'permission',{value:'granted'})}catch(e){}
Promise.resolve(ServiceWorkerRegistration.prototype.showNotification.call(null,'Your account','x',{})).then(()=>tell('tried','yes'),(e)=>tell('tried',e));</script>""",
    # never quiet
    "busy.test": TOP % ("Busy", "Busy") + "<script>setInterval(()=>fetch('/more?'+Math.random()).then(r=>r.text()),300);const w=()=>{const e=Date.now()+150;while(Date.now()<e);setTimeout(w,50)};w();</script>",
    "login.test": TOP % ("Log in", "Log in") + "<form action=/in method=post><input name=u autocomplete=username><input type=password name=p></form>",
    "still.test": TOP % ("Still", "Still") + "<p>Nothing moves here.</p>",
}
WORKER = """self.addEventListener('install',()=>self.skipWaiting());self.addEventListener('activate',e=>e.waitUntil(clients.claim()));
self.addEventListener('message',e=>e.waitUntil(self.registration.showNotification('Ann',{body:'from the worker',tag:'w2'}).then(()=>fetch('/report?shown=worker'),x=>fetch('/report?shown='+x))));
self.addEventListener('notificationclick',e=>e.waitUntil(fetch('/report?clicked=worker')));"""
PAGES["third.test"] = TOP % ("Third", "Third") + "<img src=https://still.test/a.png><iframe src=https://count.test/></iframe><script src=https://worker.test/sw.js></script>"
PAGES["other-facts.test"] = PAGES["facts.test"]
SITES = list(PAGES) + ["next.chat.test"]
sockets = []


def said():
    try:
        with open(SAY, encoding="utf-8") as f:
            return f.read().splitlines()
    except OSError:
        return []


def note(host, path):
    with open(ASKED, "a", encoding="utf-8") as f:
        f.write(json.dumps([round(time.time(), 2), host, path]) + "\n")


def asked(word="", host=""):
    try:
        with open(ASKED, encoding="utf-8") as f:
            return [r for r in map(json.loads, f) if word in r[2] and host in r[1]]
    except OSError:
        return []


def page(host, path):
    """(body, headers, status) or None"""
    if host not in SITES:
        return None
    if not path.startswith("/socket"):
        note(host, path)
    if path.startswith(("/report", "/more")):
        return "x" * (3000 if "more" in path else 0), [("Content-Type", "text/plain")], 200
    if path == "/sw.js":
        return WORKER, [("Content-Type", "text/javascript")], 200
    if path == "/manifest.json":
        return json.dumps({"name": "Chat of the harbour", "short_name": "Harbour", "start_url": "/?app", "scope": "/",
                           "share_target": {"action": "/share", "method": "GET", "params": {"title": "t", "text": "x", "url": "u"}}}), \
            [("Content-Type", "application/manifest+json")], 200
    return PAGES[host], [], 200


def frame(text):
    data = text.encode("utf-8", "surrogatepass")
    head = b"\x81" + (bytes([len(data)]) if len(data) < 126 else b"\x7e" + struct.pack(">H", len(data)))
    return head + data


def socket(handler):
    """The chat's end of a WebSocket: what is new since the connection's beginning, and what comes; a ping of its own each 5 s."""
    key = handler.headers["Sec-WebSocket-Key"] + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
    handler.send_response(101)
    for name, value in (("Upgrade", "websocket"), ("Connection", "Upgrade"),
                        ("Sec-WebSocket-Accept", base64.b64encode(hashlib.sha1(key.encode()).digest()).decode())):
        handler.send_header(name, value)
    handler.end_headers()
    handler.close_connection = True
    global seen
    at = time.monotonic()
    try:
        while True:
            lines = said()
            for line in lines[seen:]:
                handler.wfile.write(frame(line))
            seen = max(seen, len(lines))
            if time.monotonic() - at > 5:
                at = time.monotonic()
                handler.wfile.write(frame("ping"))
            handler.wfile.flush()
            time.sleep(0.1)
    except OSError:
        pass


seen = 0


def begin(engine_test):
    """These sites beside engine_test's own."""
    before, get = engine_test.page, engine_test.Handler.do_GET
    engine_test.SITES += [s for s in SITES if s not in engine_test.SITES]

    def do_get(self, form=None):
        if self.headers.get("Upgrade", "").lower() == "websocket":
            return socket(self)
        return get(self, form)
    engine_test.page = lambda host, path, headers, form=None: page(host, path) or before(host, path, headers, form)
    engine_test.Handler.do_GET = do_get
    for path in (SAY, ASKED):
        open(path, "w", encoding="utf-8").close()
        os.chmod(path, 0o666)
    return threading
