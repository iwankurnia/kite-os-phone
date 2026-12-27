#!/usr/bin/python3
"""An app to pause: a window with the app id NAME that writes a number to
/tmp/life/NAME every 50 ms, so that anyone can see whether it runs.

    app.py NAME [--bus org.x.Name] [--lock FILE] [--memory MB] [--child] [--hold SECONDS]
           [--moves]             as Brave and Electron do: to a scope of its own, a child stays behind
           [--terminal COMMAND]  a terminal like KiteOS's, with a shell that runs it
           [--screen]            asks kite-powerd to keep the screen on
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
parser.add_argument("--moves", action="store_true")
parser.add_argument("--terminal")
parser.add_argument("--screen", action="store_true")
args = parser.parse_args()
os.makedirs("/tmp/life", exist_ok=True)
if args.moves:
    subprocess.Popen(["/usr/bin/python3", "-c", """
import itertools, os, time
for n in itertools.count():
    with open("/tmp/life/%s.child.new", "w") as f:
        f.write(str(n))
    os.replace("/tmp/life/%s.child.new", "/tmp/life/%s.child")
    time.sleep(0.05)""" % ((args.name,) * 3)])
    Gio.bus_get_sync(Gio.BusType.SESSION, None).call_sync(
        "org.freedesktop.systemd1", "/org/freedesktop/systemd1", "org.freedesktop.systemd1.Manager", "StartTransientUnit",
        GLib.Variant("(ssa(sv)a(sa(sv)))", ("app-org.chromium.Chromium-%d.scope" % os.getpid(), "fail", [
            ("PIDs", GLib.Variant("au", [os.getpid()])), ("Slice", GLib.Variant("s", "app.slice")),
            ("CollectMode", GLib.Variant("s", "inactive-or-failed"))], [])), None, 0, 5000, None)
    time.sleep(0.3)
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
elif args.terminal:
    gi.require_version("Vte", "2.91")
    from gi.repository import Vte
    terminal = Vte.Terminal()
    terminal.spawn_async(Vte.PtyFlags.DEFAULT, None, ["/bin/bash", "-c", args.terminal], None, 0, None, None, -1, None, None)
    window.add(terminal)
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
    XML = ('<node><interface name="org.x.Test"><method name="Count"><arg type="i" direction="out"/></method>'
           '<method name="Open"><arg type="i" direction="in"/></method></interface></node>')

    def call(_bus, _sender, _path, _interface, method, params, invocation):
        if method == "Open":            # as an app that runs already and is started again: a second window, after much work
            invocation.return_value(None)
            end = time.monotonic() + params.unpack()[0]
            while time.monotonic() < end:
                pass
            GLib.set_prgname(args.name + "-2")
            second = Gtk.Window(title="The second")
            second.maximize()
            second.show_all()
            return
        invocation.return_value(GLib.Variant("(i)", (count[0],)))

    def ready(bus, _name):
        bus.register_object("/x", Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0], call, None, None)
    Gio.bus_own_name(Gio.BusType.SESSION, args.bus, Gio.BusNameOwnerFlags.NONE, ready, None, None)
POWER = ("org.kiteos.Power1", "/org/kiteos/Power1", "org.kiteos.Power1")
if args.screen:
    session = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    session.call_sync(*POWER, "KeepScreenOn", GLib.Variant("(ss)", (args.name, "A film")), None, 0, 5000, None)
if args.hold:
    session = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    cookie = session.call_sync(*POWER, "StayAwake", GLib.Variant("(ss)", (args.name, "Copying")), None, 0, 5000,
                               None).unpack()[0]
    GLib.timeout_add_seconds(args.hold, lambda: (session.call_sync(*POWER, "Release", GLib.Variant("(u)", (cookie,)), None,
                                                                   0, 5000, None), False)[1])
Gtk.main()
