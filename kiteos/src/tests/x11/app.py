#!/usr/bin/python3
"""A small window for tests/x11/check.py: app.py MODE [WIDTH HEIGHT]

  checker   single black and white pixels: any stretching turns them grey
  grow      a checker that makes itself taller than the screen after 0.6 s
  busy      a checker that draws every frame it is offered
  asks      a checker that asks for new sizes, ends at WIDTH x HEIGHT, prints what it gets
  cover     plain and opaque, to put over others
  menu      a menu bar with a submenu, a drop-down list and an entry
  drag      a file to drag away       drop   takes one, prints where
"""
import os
import sys

import cairo
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

mode = sys.argv[1]
width, height = (int(a) for a in (sys.argv[2:4] or ("400", "300")))
GLib.set_prgname("x11check-" + mode)
win = Gtk.Window(title="x11check-" + mode)
win.set_default_size(width, height)
win.connect("destroy", Gtk.main_quit)
FILES = [Gtk.TargetEntry.new("text/uri-list", 0, 0)]


def say(*words):
    print(*words, flush=True)


def checker(_area, cr):
    tile = cairo.ImageSurface(cairo.FORMAT_RGB24, 2, 2)
    data, stride = tile.get_data(), tile.get_stride()
    for y in range(2):
        for x in range(2):
            data[y * stride + 4 * x:y * stride + 4 * x + 4] = bytes([255 * ((x + y) % 2)] * 3 + [0])
    tile.mark_dirty()
    pattern = cairo.SurfacePattern(tile)
    pattern.set_extend(cairo.EXTEND_REPEAT)
    pattern.set_filter(cairo.FILTER_NEAREST)
    cr.set_source(pattern)
    cr.paint()


if mode in ("checker", "grow", "busy", "asks"):
    area = Gtk.DrawingArea()
    area.connect("draw", checker)
    win.add(area)
    if mode == "grow":
        GLib.timeout_add(600, lambda: win.resize(width, 4000))
    elif mode == "busy":
        area.add_tick_callback(lambda w, _clock: w.queue_draw() or True)
    elif mode == "asks":
        area.connect("size-allocate", lambda _w, a: say(a.width, a.height))
        for n in range(1, 7):
            GLib.timeout_add(500 + 150 * n, lambda n=n: win.resize(width + 40 * (6 - n), height + 24 * (6 - n)))
elif mode == "cover":
    win.add(Gtk.Label(label="Over the others"))
elif mode == "drag":
    box = Gtk.EventBox()
    box.add(Gtk.Label(label="Drag me"))
    box.drag_source_set(Gdk.ModifierType.BUTTON1_MASK, FILES, Gdk.DragAction.COPY)
    box.connect("drag-data-get", lambda _w, _c, data, _i, _t: data.set_uris(["file:///tmp/x11check.txt"]))
    win.add(box)
elif mode == "drop":
    box = Gtk.EventBox()
    box.add(Gtk.Label(label="Drop here"))
    box.drag_dest_set(Gtk.DestDefaults.ALL, FILES, Gdk.DragAction.COPY)
    box.connect("drag-data-received", lambda _w, _c, x, y, data, _i, _t: say("dropped", data.get_uris()[0], x, y))
    win.add(box)
elif mode == "menu":
    bar, top, menu = Gtk.MenuBar(), Gtk.MenuItem(label="File"), Gtk.Menu()
    top.set_submenu(menu)
    bar.append(top)
    for n in range(12):
        item = Gtk.MenuItem(label="Item %d" % n)
        item.connect("activate", lambda i: say("chosen", i.get_label()))
        menu.append(item)
        if n == 3:
            sub = Gtk.Menu()
            for k in range(5):
                sub.append(Gtk.MenuItem(label="Sub %d" % k))
            item.set_submenu(sub)
    col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    combo = Gtk.ComboBoxText()
    for n in range(8):
        combo.append_text("Choice %d" % n)
    combo.set_active(0)
    for child in (bar, combo, Gtk.Entry()):
        col.pack_start(child, False, False, 0)
    win.add(col)
else:
    sys.exit(__doc__)
os.environ.pop("DESKTOP_STARTUP_ID", None)
win.show_all()
Gtk.main()
