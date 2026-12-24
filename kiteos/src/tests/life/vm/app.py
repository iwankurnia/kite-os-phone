#!/usr/bin/python3
"""An app to pause: a window with the app id NAME that writes a number to
/tmp/life/NAME every 50 ms, so that anyone can see whether it runs.

    app.py NAME [--bus org.x.Name] [--lock FILE] [--memory MB] [--child] [--hold SECONDS]
           [--colour RRGGBB]     fills the window, draws at every number and notes when in NAME.draws

Keys: c copies "from NAME", v writes what is on the clipboard to /tmp/life/NAME.paste."""
import argparse
import fcntl
import os
import signal
import subprocess
import sys
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

parser = argparse.ArgumentParser()
parser.add_argument("name")
parser.add_argument("--bus")
parser.add_argument("--lock")
parser.add_argument("--memory", type=int, default=0)
parser.add_argument("--child", action="store_true")
parser.add_argument("--hold", type=int, default=0)
parser.add_argument("--colour")
args = parser.parse_args()
os.makedirs("/tmp/life", exist_ok=True)
GLib.set_prgname(args.name)
count = [0]


def tick():
    count[0] += 1
    with open("/tmp/life/%s.new" % args.name, "w") as f:
        f.write("%d" % count[0])
    os.replace("/tmp/life/%s.new" % args.name, "/tmp/life/" + args.name)
    if args.colour:
        area.queue_draw()
    return True


def draw(widget, cr):
    r, g, b = (int(args.colour[i:i + 2], 16) / 255 for i in (0, 2, 4))
    cr.set_source_rgb(r, g, b)
    cr.paint()
    cr.set_source_rgb(1, 1, 1)
    cr.rectangle(20 + count[0] % 200, 300, 20, 20)      # something that moves while it runs
    cr.fill()
    with open("/tmp/life/%s.draws" % args.name, "a") as f:
        f.write("%.4f\n" % time.monotonic())


def told(signum, _frame):
    with open("/tmp/life/%s.end" % args.name, "w") as f:
        f.write("%d" % signum)
    sys.exit(0)


signal.signal(signal.SIGTERM, told)
window = Gtk.Window(title=args.name)
window.set_default_size(300, 200)
if args.colour:
    area = Gtk.DrawingArea()
    area.connect("draw", draw)
    window.add(area)
else:
    window.add(Gtk.Entry())
window.maximize()
window.connect("destroy", lambda *_a: (open("/tmp/life/%s.closed" % args.name, "w").close(), Gtk.main_quit()))
clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)


def key(_window, event):
    if event.keyval == Gdk.KEY_c:
        clipboard.set_text("from " + args.name, -1)
        return True
    if event.keyval == Gdk.KEY_v:
        def got(_clipboard, text):
            with open("/tmp/life/%s.paste" % args.name, "w") as f:
                f.write(text or "")
        clipboard.request_text(got)
        return True
    return False


window.connect("key-press-event", key)
window.show_all()
GLib.timeout_add(50, tick)
# GLib looks at signals only between two rounds of its loop
GLib.timeout_add(200, lambda: True)

if args.lock:
    held = open(args.lock, "w")
    fcntl.lockf(held, fcntl.LOCK_EX)
if args.child:
    # like a browser: pages in processes of their own, the first to go
    page = """
import signal, time
signal.signal(signal.SIGUSR1, lambda *_a: globals().update(big=bytearray(b'x' * (300 << 20))))
while True:
    time.sleep(9999)"""
    pages = [subprocess.Popen(["/usr/bin/python3", "-c", page]) for _ in range(2)]
    with open("/tmp/life/%s.pages" % args.name, "w") as f:
        f.write(" ".join(str(p.pid) for p in pages))
if args.memory:
    block = bytearray(os.urandom(1 << 20) * args.memory)
if args.bus:
    XML = '<node><interface name="org.x.Test"><method name="Count"><arg type="i" direction="out"/></method></interface></node>'

    def call(_bus, _sender, _path, _interface, _method, _params, invocation):
        invocation.return_value(GLib.Variant("(i)", (count[0],)))

    def ready(bus, _name):
        bus.register_object("/x", Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0], call, None, None)
    Gio.bus_own_name(Gio.BusType.SESSION, args.bus, Gio.BusNameOwnerFlags.NONE, ready, None, None)
if args.hold:
    POWER = ("org.kiteos.Power1", "/org/kiteos/Power1", "org.kiteos.Power1")
    session = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    cookie = session.call_sync(*POWER, "StayAwake", GLib.Variant("(ss)", (args.name, "Copying")), None, 0, 5000,
                               None).unpack()[0]
    GLib.timeout_add_seconds(args.hold, lambda: (session.call_sync(*POWER, "Release", GLib.Variant("(u)", (cookie,)), None,
                                                                   0, 5000, None), False)[1])
Gtk.main()
