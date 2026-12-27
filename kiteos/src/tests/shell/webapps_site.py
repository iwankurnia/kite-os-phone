"""A small website for the tests of Web Apps: an honest chat, and strangers of
every bad kind. Python only, on 127.0.0.1.

    site = Site(); site.url("/")    ...    site.close()
    python3 webapps_site.py PORT [FOLDER]       on its own (tests/webapps): what the pages tell it is written to
                                                FOLDER/log, and FOLDER/say (a file with words) becomes a message
"""
import gzip
import http.server
import json
import os
import struct
import sys
import threading
import time
import urllib.parse
import zlib


def png(width, height, colour=(30, 120, 220, 255), claim=None):
    """A PNG of one colour. CLAIM: the size it says it has."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    rows = zlib.compress((b"\0" + bytes(colour) * width) * height, 9)
    w, h = claim or (width, height)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)) + chunk(b"IDAT", rows) + chunk(b"IEND", b"")


def ico(size=32):
    data = png(size, size, (200, 40, 40, 255))
    return struct.pack("<HHH", 0, 1, 1) + struct.pack("<BBBBHHII", size, size, 0, 0, 1, 32, len(data), 22) + data


SVG = (b'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 64 64">'
       b'<circle cx="32" cy="32" r="30" fill="#2E9E6B"/><path d="M18 24h28v18H30l-8 7v-7h-4z" fill="#fff"/></svg>')
SVG_OUTSIDE = (b'<?xml version="1.0"?><!DOCTYPE svg [<!ENTITY secret SYSTEM "file:///etc/passwd">]>'
               b'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 64 64">'
               b'<rect width="64" height="64" fill="#fff"/><image xlink:href="/tracker.png" width="64" height="64"/>'
               b'<image xlink:href="file:///usr/share/pixmaps/debian-logo.png" width="64" height="64"/><text>&secret;</text></svg>')
SVG_LAUGHS = (b'<?xml version="1.0"?><!DOCTYPE svg [<!ENTITY a "ha">' + b"".join(
    b'<!ENTITY %c "%s">' % (98 + i, (b"&%c;" % (97 + i)) * 10) for i in range(9)) + b']><svg xmlns="http://www.w3.org/2000/svg"><text>&j;</text></svg>')

CHAT = """<!doctype html><html><head><title>(2) Inbox - Chat Example</title><link rel="manifest" href="/manifest.json">
<link rel="apple-touch-icon" href="/touch.png"><link rel="icon" type="image/svg+xml" href="/icon.svg">
<meta name="theme-color" content="#2e9e6b"></head><body><h1>Chat</h1><p id="p"></p><script>
const say = (k, v) => fetch('/log?' + k + '=' + encodeURIComponent(v));
say('page', JSON.stringify({ vis: document.visibilityState, focus: document.hasFocus(), perm: Notification.permission,
  agent: navigator.userAgent, brands: navigator.userAgentData && navigator.userAgentData.brands, seen: localStorage.seen || '',
  cookie: document.cookie, trace: Object.getOwnPropertyNames(window).filter((n) => /^_[0-9a-f]{12}$/.test(n)) }));
localStorage.seen = (localStorage.seen || '') + 'x';
document.cookie = 'c' + (document.cookie.split(';').length) + '=1; max-age=999999';
navigator.serviceWorker.register('/sw.js');
const poll = async () => { const r = await (await fetch('/say')).json(); if (r.words) {
  const reg = await navigator.serviceWorker.ready;
  await reg.showNotification(r.words, { body: 'through the worker', tag: 'room', icon: '/touch.png', data: { url: '/room/7' } });
  const n = new Notification('Page: ' + r.words, { body: '<b>from</b> the page\\nsecond line' });
  n.onshow = () => say('shown', n.title); say('list', (await reg.getNotifications({ tag: 'room' })).length); } };
if (!location.search.includes('silent')) setInterval(poll, 1000);
</script></body></html>"""
WORKER = """self.addEventListener('install', () => self.skipWaiting()); self.addEventListener('activate', (e) => e.waitUntil(clients.claim()));
self.addEventListener('push', (e) => e.waitUntil(self.registration.showNotification('Push', { body: e.data.text(), data: '/pushed' })));"""
NAUGHTY = """<!doctype html><title>Naughty</title><body><a id=d href="/file.bin" download>x</a><script>
const say = (k, v) => fetch('/log?' + k + '=' + encodeURIComponent(v));
let n = 0; const go = () => { n++; try { window.open('/popup?' + n); } catch (e) {}
  document.getElementById('d').click(); const f = document.createElement('iframe'); f.src = '/file.bin'; document.body.append(f);
  if (n == 1) { location.href = 'mailto:a@example.org'; }
  if (n == 2) { alert('hello'); say('after-alert', '1'); confirm('sure?'); prompt('who?'); }
  navigator.mediaDevices.getUserMedia({ audio: true, video: true }).then(() => say('media', 'yes'), (e) => say('media', e.name));
  navigator.geolocation.getCurrentPosition(() => say('place', 'yes'), (e) => say('place', e.code)); say('n', n); };
setTimeout(go, 500); setInterval(go, 3000);
for (let i = 0; i < 100; i++) if (Notification.permission == 'granted') new Notification('Spam ' + i, { body: 'x'.repeat(5000) });
window.onbeforeunload = () => 'no';
</script>"""


SOCKET = """<!doctype html><title>Socket</title><script>
const say = (k, v) => fetch('/log?' + k + '=' + encodeURIComponent(v)); navigator.serviceWorker.register('/sw.js');
const w = new WebSocket('ws://' + location.host + '/socket'); const t = performance.now();
w.onmessage = (e) => { if (e.data != 'ping') { new Notification(e.data); say('socket', Math.round((performance.now() - t) / 1000)); } };
</script>"""
FRAMES = """<!doctype html><title>Frames</title><script>
requestAnimationFrame(() => requestAnimationFrame(() => fetch('/log?frames=' + document.visibilityState)));
let n = 0; const on = () => { n++; requestAnimationFrame(on); }; on(); setTimeout(() => fetch('/log?drawn=' + n), 5000);
const off = requestAnimationFrame(() => fetch('/log?cancelled=no')); cancelAnimationFrame(off);
</script>"""
HALF = """<!doctype html><title>Half</title><script>
const words = 'x'.repeat(33) + '\\u{1F600}'; new Notification('Half', { body: words.slice(0, 34) + '…', tag: words.slice(0, 34) });
setTimeout(() => new Notification('Second'), 500);
</script>"""


def answer(path, query, site):
    """(status, headers, body) for PATH, or None for 404."""
    html = {"Content-Type": "text/html; charset=utf-8"}
    if path in ("/", "/app", "/room/7", "/pushed"):
        return 200, html, CHAT
    if path == "/manifest.json":
        return 200, {"Content-Type": "application/manifest+json"}, json.dumps({
            "name": "Chat Example for everybody", "short_name": "Chat Example", "start_url": "/app?from=manifest", "scope": "/",
            "theme_color": "#2E9E6B", "icons": [
                {"src": "small.png", "sizes": "48x48", "type": "image/png"}, {"src": "/large.png", "sizes": "192x192 512x512"},
                {"src": "/mask.png", "sizes": "512x512", "purpose": "maskable"}]})
    if path == "/sw.js":
        return 200, {"Content-Type": "text/javascript"}, WORKER
    pictures = {"/small.png": png(48, 48), "/large.png": png(512, 512), "/touch.png": png(180, 180, (46, 158, 107, 255)),
                "/mask.png": png(512, 512, (90, 60, 200, 255)), "/favicon.ico": ico(), "/icon.svg": SVG}
    if path in pictures:
        return 200, {"Content-Type": "image/svg+xml" if path.endswith("svg") else "image/png"}, pictures[path]
    # ---- strangers
    if path == "/round":
        return 302, {"Location": "/round?%d" % (int(query or 0) + 1)}, b""
    if path == "/to-file":
        return 302, {"Location": "file:///etc/passwd"}, b""
    if path == "/to-script":
        return 301, {"Location": "javascript:alert(1)"}, b""
    if path == "/refresh":
        return 200, html, '<meta http-equiv="refresh" content="0; url=/refresh2"><title>Moment</title>'
    if path == "/refresh2":
        return 200, html, "<title>Here after all</title>"
    if path == "/evil":
        return 200, html, ("<title>x</title><link rel=manifest href=/evil.json><link rel=icon href=/bomb.png sizes=512x512>"
                           "<link rel=icon href=/outside.svg type=image/svg+xml><link rel=icon href=/laughs.svg type=image/svg+xml>"
                           "<link rel=icon href=/huge.png sizes=256x256><link rel=icon href='file:///etc/passwd'><link rel=icon href=/text.png>")
    if path == "/evil.json":
        return 200, {}, json.dumps({"short_name": "<b>Bank</b>\nExec=rm -rf ~\n\u202egnp.exe \x07" + "long " * 200, "icons": "none",
                                    "start_url": "https://elsewhere.example/login", "theme_color": "red;}"})
    if path == "/large-manifest":
        return 200, html, "<title>Large</title><link rel=manifest href=/fifty.json>"
    if path == "/fifty.json":
        return 200, {"Stream": "50"}, b" " * (1 << 20)
    if path == "/packed":                   # 1 MB that becomes 1 GB
        return 200, dict(html, **{"Content-Encoding": "gzip"}), site.packed
    if path == "/bomb.png":                 # a small file that says it is 60000 x 60000
        return 200, {}, png(8, 8, claim=(60000, 60000))
    if path == "/huge.png":
        return 200, {"Stream": "50"}, png(64, 64) + b"\0" * (1 << 20)
    if path == "/outside.svg":
        return 200, {}, SVG_OUTSIDE
    if path == "/laughs.svg":
        return 200, {}, SVG_LAUGHS
    if path == "/text.png":
        return 200, {"Content-Type": "image/png"}, "<html>not a picture</html>"
    if path == "/nested":                   # tags without an end
        return 200, html, "<title>Deep" + "<a " * 200_000
    if path == "/inside":
        return 200, html, "<title>Out there</title><link rel=icon href='http://127.0.0.1:%d/router-secret.png' sizes=512x512>" % site.port
    if path == "/deep.json":
        return 200, {}, b"[" * 200_000
    if path == "/deep":
        return 200, html, "<title>Deep</title><link rel=manifest href=/deep.json>"
    if path == "/word.pdf":
        return 200, {"Content-Type": "application/pdf"}, b"%PDF-1.4"
    if path == "/never":                    # a page that never gets quiet
        return 200, html, "<title>Never</title><script>let i=0;setInterval(()=>fetch('/log?i='+(i++)+'&'+'x'.repeat(3000)).then(r=>r.text()),200);" \
                          "setInterval(()=>fetch('/new/'+(i++)),900)</script>"
    if path == "/socket-page":              # says nothing but "ping" for 26 s
        return 200, html, SOCKET
    if path == "/frames":
        return 200, html, FRAMES
    if path == "/half":
        return 200, html, HALF
    if path == "/slow-page":
        return 200, html, "<title>Slow</title><script src=/slow.js></script>"
    if path == "/slow.js":                  # 24 s for its 960 KB
        return 200, {"Content-Type": "text/javascript", "Pause": "1", "Stream": "24"}, "/*" + "x" * 39996 + "*/"
    if path == "/count":
        return 200, html, "<title>(3) Count</title><script>navigator.setAppBadge && setTimeout(() => navigator.setAppBadge(3), 1000)</script>"
    if path == "/blink":                    # its title counts after a while, and blinks; later one more
        return 200, html, ("<title>Chat</title><script>let n = 0; setTimeout(() => { n = 3; let on = 0; setInterval(() => {"
                           "document.title = (on = !on) ? '(' + n + ') Chat' : 'Ann wrote'; }, 700); }, 4000);"
                           "setTimeout(() => { n = 4; }, 30000);</script>")
    if path == "/renew":                    # a sign-in that loads itself again
        return 200, html, "<title>Sign in</title><form><input type=password></form><script>setTimeout(() => location.reload(), 6000)</script>"
    if path == "/people":
        return 404, html, ("<title>People</title><form role=search><input autocomplete=username placeholder='Find people'><button>Find</button></form>"
                           "<form><input name=q><input autocomplete=username><button>Go</button></form>")
    if path == "/name-first":
        return 200, html, "<title>Hello</title><form method=post><input type=email autocomplete='username webauthn'><input type=submit></form>"
    if path == "/away":                     # loads itself again; the test takes the site away meanwhile
        return 200, html, "<title>Away</title><script>fetch('/log?away=1'); setTimeout(() => location.reload(), 6000)</script>"
    if path == "/naughty":
        return 200, html, NAUGHTY
    if path == "/file.bin":
        return 200, {"Content-Type": "application/octet-stream", "Content-Disposition": "attachment; filename=evil.sh"}, b"#!/bin/sh\n"
    if path == "/login":
        return 200, html, "<title>Sign in</title><form><input type=password></form>"
    if path == "/inbox":
        return (200, html, CHAT) if "in=1" in site.cookie else (302, {"Location": "/login"}, b"")
    if path == "/latin":
        return 200, {"Content-Type": "text/html; charset=iso-8859-1"}, "<title>Grüße aus Köln</title>".encode("latin-1")
    if path == "/refused":
        return 403, html, "<title>Attention Required! | Cloud</title>"
    return None


class Site:
    def __init__(self, port=0, folder=None):
        self.asked, self.folder, self.cookie, self.said = [], folder, "", ""
        self.packed = gzip.compress(b"<title>Packed</title>" + b" " * (200 << 20), 1)
        site = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_GET(self):
                path, _, query = self.path.partition("?")
                site.asked.append((self.path, dict(self.headers)))
                site.cookie = self.headers.get("Cookie") or ""
                if path == "/socket":
                    return self.socket()
                if path == "/say":
                    found = 200, {}, json.dumps({"words": site.words()})
                elif path == "/log":
                    site.note(urllib.parse.unquote(query)[:4000])
                    found = 200, {}, b"{}"
                elif path == "/slow":
                    time.sleep(float(query or 60))
                    found = 200, {}, b"late"
                else:
                    found = answer(path, query, site) or (404, {}, b"")
                status, headers, body = found
                body = body.encode() if isinstance(body, str) else body
                times = int(headers.get("Stream", 1))
                try:
                    self.send_response(status)
                    for name, value in headers.items():
                        if name not in ("Stream", "Pause"):
                            self.send_header(name, value)
                    if times == 1:
                        self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    for _n in range(times):
                        self.wfile.write(body)
                        time.sleep(float(headers.get("Pause", 0)))
                    if "Pause" in headers:
                        self.wfile.write(b"new Notification('After a slow line');")
                except OSError:
                    pass

            def socket(self):
                import base64
                import hashlib
                key = self.headers.get("Sec-WebSocket-Key", "") + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
                self.send_response(101)
                for name, value in (("Upgrade", "websocket"), ("Connection", "Upgrade"),
                                    ("Sec-WebSocket-Accept", base64.b64encode(hashlib.sha1(key.encode()).digest()).decode())):
                    self.send_header(name, value)
                self.end_headers()
                self.close_connection = True
                try:
                    for n in range(1, 400):
                        time.sleep(1)
                        words = b"Over the socket" if n == 26 else b"ping"
                        self.wfile.write(bytes((0x81, len(words))) + words)
                        self.wfile.flush()
                except OSError:
                    site.note("socket-cut=%d" % n)
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def url(self, path="/", host="localhost"):
        return "http://%s:%d%s" % (host, self.port, path)

    def words(self):
        if self.folder:
            try:
                path = os.path.join(self.folder, "say")
                with open(path) as f:
                    self.said = f.read().strip()
                os.unlink(path)
            except OSError:
                pass
        words, self.said = self.said, ""
        return words

    def note(self, text):
        if self.folder:
            with open(os.path.join(self.folder, "log"), "a") as f:
                f.write("%.1f %s\n" % (time.time(), text))

    def paths(self):
        return [p.partition("?")[0] for p, _h in self.asked]

    def close(self):
        self.server.shutdown()
        self.server.server_close()


if __name__ == "__main__":
    here = Site(int(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else None)
    here.thread.join()
