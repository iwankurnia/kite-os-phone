#!/usr/bin/env python3
"""For the phone's first day: what a tab costs there, and how smoothly a page scrolls.

On the phone, in a terminal of its own session, nothing else open:

    python3 phone.py                 about ten minutes; prints a table to copy into docs/BROWSER.md

Pages in CI are drawn by the processor; here Panfrost draws, and its memory is
in no process's PSS. So three things are written down for 1, 3, 6 and 10 tabs:
what the phone has less of (MemAvailable: the truth), PSS, and what the
graphics driver says it holds for the browser (/proc/PID/fdinfo). Once with
the graphics chip, once without. Changes nothing, needs no root, no network.
"""
import http.server
import json
import os
import random
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True
import pages  # noqa: E402

PORT = 8093
said = {}
SCROLL = """<script>addEventListener('load',()=>{requestAnimationFrame(()=>requestAnimationFrame(()=>fetch('/painted?'+location.pathname)));
if(location.hash!='#scroll')return;setTimeout(()=>{let n=0,late=0,last=performance.now(),t0=last,y=0;const step=(t)=>{n++;if(t-last>25)late++;last=t;
y+=14;scrollTo(0,y);if(t-t0<6000)requestAnimationFrame(step);else fetch('/scroll?'+JSON.stringify({fps:+(n/6).toFixed(1),late:late}))};requestAnimationFrame(step)},1500)})</script>"""


def picture(seed):
    """A photograph's weight in memory without a library for pictures."""
    import cairo
    import gi
    gi.require_version("GdkPixbuf", "2.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk
    r = random.Random(seed)
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, 1200, 800)
    c = cairo.Context(surface)
    for _ in range(400):
        c.set_source_rgb(r.random(), r.random(), r.random())
        x, y, s = r.random() * 1200, r.random() * 800, r.random() * 160 + 10
        c.move_to(x, y - s)
        for dx, dy in ((s, 0), (0, s), (-s, 0)):
            c.line_to(x + dx, y + dy)
        c.fill()
    pixbuf = Gdk.pixbuf_get_from_surface(surface, 0, 0, 1200, 800)
    return bytes(pixbuf.save_to_bufferv("jpeg", ["quality"], ["80"])[1])


def serve():
    photos = [picture(n) for n in range(12)]
    script = pages.bundle(1, 5000, 8000).encode()

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):  # noqa: N802
            kind, body = "text/html; charset=utf-8", b""
            name = self.path.split("?")[0]
            if name in ("/painted", "/scroll"):
                from urllib.parse import unquote
                said.setdefault(name, []).append(unquote(self.path.partition("?")[2]))
            elif name.startswith("/photo"):
                kind, body = "image/jpeg", photos[int(name[6:]) % len(photos)]
            elif name == "/script.js":
                kind, body = "text/javascript", script
            else:
                r = random.Random(name)
                body = ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'><style>%s</style><script src=/script.js></script><main>%s</main>%s"
                        % (pages.CSS, "".join("<h2>%s</h2><img src=/photo%d width=1200 height=800 style='height:auto'>%s" % (
                            pages.text(r, 8), n, "".join("<p>%s</p>" % pages.text(r, 45) for _ in range(5))) for n in range(24)), SCROLL)).encode()
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except OSError:
                pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()


def available():
    with open("/proc/meminfo", encoding="ascii") as f:
        return next(int(line.split()[1]) for line in f if line.startswith("MemAvailable")) // 1024


def children(root):
    found, todo = [root], [root]
    while todo:
        try:
            pid = todo.pop()
            with open("/proc/%d/task/%d/children" % (pid, pid), encoding="ascii") as f:
                new = [int(p) for p in f.read().split()]
        except OSError:
            continue
        found += new
        todo += new
    return found


def graphics(pid):
    """KB the graphics driver holds for PID, each open device once."""
    seen, total = set(), 0
    try:
        for fd in os.listdir("/proc/%d/fdinfo" % pid):
            with open("/proc/%d/fdinfo/%s" % (pid, fd), encoding="ascii", errors="replace") as f:
                facts = dict(line.rstrip("\n").split(":", 1) for line in f if ":" in line)
            client = facts.get("drm-client-id")
            if client and client not in seen:
                seen.add(client)
                for key, value in facts.items():
                    if key.startswith("drm-total-"):
                        number, _, unit = value.strip().partition(" ")
                        total += int(number) * {"": 1, "KiB": 1024, "MiB": 1 << 20}.get(unit, 1) // 1024
    except OSError:
        pass
    return total


def measure(root):
    pss = drm = 0
    for pid in children(root):
        try:
            with open("/proc/%d/smaps_rollup" % pid, encoding="ascii") as f:
                pss += sum(int(line.split()[1]) for line in f if line.startswith(("Pss:", "SwapPss:")))
        except OSError:
            continue
        drm += graphics(pid)
    return pss // 1024, drm // 1024


def wait(what, count, seconds=60):
    end = time.monotonic() + seconds
    while time.monotonic() < end and len(said.get(what, [])) < count:
        time.sleep(0.05)
    return len(said.get(what, [])) >= count


def main():
    serve()
    rows = []
    for name, extra in (("graphics chip", []), ("processor", ["--cpu"])):
        for tabs in (1, 3, 6, 10):
            said.clear()
            time.sleep(3)
            before, begun = available(), time.monotonic()
            with tempfile.TemporaryDirectory() as profile:
                p = subprocess.Popen([sys.executable, os.path.join(HERE, "wk.py"), "--profile", profile] + extra, stdin=subprocess.PIPE, text=True,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                first = None
                for n in range(tabs):
                    p.stdin.write("open http://127.0.0.1:%d/page%d%s\n" % (PORT, n, "#scroll" if tabs == 1 else ""))
                    p.stdin.flush()
                    if not wait("/painted", n + 1):
                        print("page %d did not appear" % n)
                    first = first or time.monotonic() - begun
                    time.sleep(3)
                scroll = json.loads(said["/scroll"][0]) if tabs == 1 and wait("/scroll", 1, 20) else {}
                time.sleep(15)
                pss, drm = measure(p.pid)
                rows.append((name, tabs, before - available(), pss, drm, "%.1f" % first, scroll.get("fps", ""), scroll.get("late", "")))
                print(*rows[-1], sep="\t", flush=True)
                p.stdin.close()
                try:
                    p.wait(10)
                except subprocess.TimeoutExpired:
                    p.kill()
    print("\n| drawn by | tabs | less free, MB | PSS, MB | graphics, MB | first page, s | frames a second while scrolling | late ones in 6 s |\n|" + "---|" * 8)
    for row in rows:
        print("| " + " | ".join(map(str, row)) + " |")


main()
