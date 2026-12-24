"""Drive the real Paint window inside a headless cage (run by run.sh, with a
sandboxed HOME): every tool through the canvas's own event handlers, with
checks on the picture's pixels, screenshots in light and dark, normal and
small, and timings on a 4000 x 3000 picture.

The mouse goes through real Gdk events (Gdk.Event.new, sent with
widget.event(), so PyGObject hands the handlers the real EventButton /
EventMotion shapes). A headless compositor has no pen and no touch screen,
so those are stand-ins shaped as PyGObject hands them on KiteOS (KiteOS
Notes, 2026-12-19): get_axis() a bare float, get_state() a (found, state)
pair, a device whose get_source() is PEN or TOUCHSCREEN, a device tool."""
import importlib.machinery
import importlib.util
import math
import os
import subprocess
import sys
import tempfile
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
APPS = os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "apps")
sys.path.insert(0, APPS)
OUT = sys.argv[1]
ONLY = sys.argv[2] if len(sys.argv) > 2 else ""

loader = importlib.machinery.SourceFileLoader("kite_paint_app", os.path.join(APPS, "kite-paint"))
spec = importlib.util.spec_from_loader(loader.name, loader)
paint_app = importlib.util.module_from_spec(spec)
loader.exec_module(paint_app)
app = paint_app.make_app()

import cairo  # noqa: E402
import gi  # noqa: E402

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk  # noqa: E402

from kitepaint import core, raster  # noqa: E402
from kitepaint import window as window_mod  # noqa: E402

results = []


def check(label, cond):
    results.append((label, bool(cond)))
    print(("ok   " if cond else "FAIL ") + label, flush=True)


def timing(label, value):
    print("TIME %s: %s" % (label, value), flush=True)


def pump(ms=60):
    end = time.time() + ms / 1000.0
    while True:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        if time.time() >= end:
            break
        time.sleep(0.004)


def shot(name):
    pump(250)
    subprocess.run(["grim", os.path.join(OUT, name + ".png")], check=False)


def output(width, height, scale=1.0):
    subprocess.run(["wlr-randr", "--output", "HEADLESS-1", "--custom-mode", "%dx%d" % (width, height),
                    "--scale", "%g" % scale], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    pump(700)


def theme(mode):
    path = os.path.join(os.environ["XDG_CONFIG_HOME"], "kite", "shell.ini")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("[kite-shell]\ntheme_mode = %s\n" % mode)
    pump(900)


# ------------------------------------------------------------------ events --
REAL = {"ok": None}


def real_button(area, kind, x, y, button=1, state=0):
    ev = Gdk.Event.new(kind)
    ev.button.window = area.get_window()
    ev.button.x, ev.button.y = float(x), float(y)
    ev.button.button = button
    ev.button.state = Gdk.ModifierType(state)
    ev.button.time = Gtk.get_current_event_time()
    seat = area.get_display().get_default_seat()
    if seat is not None and seat.get_pointer() is not None:
        ev.set_device(seat.get_pointer())
        ev.set_source_device(seat.get_pointer())
    return ev


def real_motion(area, x, y, state=0):
    ev = Gdk.Event.new(Gdk.EventType.MOTION_NOTIFY)
    ev.motion.window = area.get_window()
    ev.motion.x, ev.motion.y = float(x), float(y)
    ev.motion.state = Gdk.ModifierType(state)
    seat = area.get_display().get_default_seat()
    if seat is not None and seat.get_pointer() is not None:
        ev.set_device(seat.get_pointer())
        ev.set_source_device(seat.get_pointer())
    return ev


def mouse_drag(c, points, button=1, state=0):
    """A press, moves and a lift through area.event() (real Gdk events)."""
    a = c.area
    a.event(real_button(a, Gdk.EventType.BUTTON_PRESS, *points[0], button=button, state=state))
    for p in points[1:]:
        a.event(real_motion(a, *p, state=state | (Gdk.ModifierType.BUTTON1_MASK if button == 1 else 0)))
    a.event(real_button(a, Gdk.EventType.BUTTON_RELEASE, *points[-1], button=button, state=state))
    pump(20)


def click(c, x, y, button=1):
    mouse_drag(c, [(x, y)], button)


class Dev:
    def __init__(self, source):
        self.source = source

    def get_source(self):
        return self.source


class DevTool:
    def __init__(self, kind):
        self.kind = kind

    def get_tool_type(self):
        return self.kind


class PenEvent:
    """As PyGObject hands a pen's EventButton/EventMotion on KiteOS."""

    def __init__(self, kind, x, y, pressure, button=1, state=0, eraser=False):
        self.type, self.x, self.y, self.button = kind, float(x), float(y), button
        self.state = Gdk.ModifierType(state)
        self.pressure = pressure
        self.eraser = eraser

    def get_source_device(self):
        return Dev(Gdk.InputSource.PEN)

    def get_device_tool(self):
        return DevTool(Gdk.DeviceToolType.ERASER if self.eraser else Gdk.DeviceToolType.PEN)

    def get_axis(self, _axis):
        return self.pressure            # a bare float, not (found, value)

    def get_state(self):
        return (True, self.state)


class TouchEvent:
    def __init__(self, kind, x, y, seq):
        self.type, self.x, self.y, self.sequence = kind, float(x), float(y), seq

    def get_source_device(self):
        return Dev(Gdk.InputSource.TOUCHSCREEN)

    def get_device_tool(self):
        return None


class PinchEvent:
    def __init__(self, phase, scale, x, y):
        self.type, self.phase, self.scale, self.x, self.y = Gdk.EventType.TOUCHPAD_PINCH, phase, scale, x, y


def pen_stroke(c, points, pressures=None, eraser=False):
    pressures = pressures or [0.5] * len(points)
    c._press(c.area, PenEvent(Gdk.EventType.BUTTON_PRESS, *points[0], pressures[0], eraser=eraser))
    for p, pr in zip(points[1:], pressures[1:]):
        c._motion(c.area, PenEvent(Gdk.EventType.MOTION_NOTIFY, *p, pr, eraser=eraser))
    c._release(c.area, PenEvent(Gdk.EventType.BUTTON_RELEASE, *points[-1], 0.0, eraser=eraser))
    pump(20)


def touch(c, kind, x, y, seq):
    c._touch(c.area, TouchEvent(kind, x, y, seq))


def V(c, ix, iy):
    """A picture pixel's place in the view."""
    return c.to_view(ix + 0.5, iy + 0.5)


def px(c, x, y):
    return raster.pick(c.surface, x, y)[0]


def changed_pixels(c, rect, colour="#FFFFFF"):
    x, y, w, h = rect
    sub = raster.crop(c.surface, rect)
    total = w * h
    key = core.pixel_bytes(colour)
    sub.flush()
    data = bytes(sub.get_data())
    same = 0
    for r in range(h):
        row = data[r * sub.get_stride():r * sub.get_stride() + 4 * w]
        same += sum(b - a for a, b in core.colour_key_runs(row, key))
    return total - same


def new_white(c, w=800, h=500):
    c.set_picture(raster.new_surface(w, h, "#FFFFFF"))
    c.set_zoom(1.0)
    c.hadj.set_value(0)
    c.vadj.set_value(0)
    pump(80)


# ---------------------------------------------------------------- scenario --
def scenario(win):
    c = win.canvas
    try:
        output(1366, 768)
        shot("01-new-light")
        check("a new picture is 1152 x 648 and white", (c.width, c.height) == (1152, 648) and px(c, 5, 5) == "#FFFFFF")
        check("title is Untitled - Paint", win.get_title() == "Untitled - Paint")
        new_white(c)

        # -- pencil with the mouse, through real Gdk events --
        win.choose_tool("pencil")
        mouse_drag(c, [V(c, 50, 50), V(c, 150, 50), V(c, 150, 120)])
        check("pencil (real mouse events) drew 1 px black", px(c, 100, 50) == "#000000" and px(c, 100, 51) == "#FFFFFF")
        check("the pencil line turned the corner", px(c, 150, 90) == "#000000")
        check("unsaved: the title has a star", win.get_title().startswith("*"))
        mouse_drag(c, [V(c, 60, 200), V(c, 200, 200)], button=3)
        check("right button draws with Colour 2 (white here: nothing shows)", px(c, 100, 200) == "#FFFFFF")
        c.undo()
        c.undo()
        check("undo takes both strokes back", px(c, 100, 50) == "#FFFFFF" and not win.get_title().startswith("*"))
        c.redo()
        check("redo puts the pencil back", px(c, 100, 50) == "#000000")

        # -- brushes with a pen: pressure through get_axis() as a bare float --
        y = 260
        for kind in core.BRUSHES:
            win.choose_brush(kind)
            pts = [V(c, 40 + i * 6, y + 10 * math.sin(i / 3.0)) for i in range(40)]
            prs = [0.1 + 0.9 * i / 39.0 for i in range(40)]
            pen_stroke(c, pts, prs)
            if kind == "airbrush":
                c._press(c.area, PenEvent(Gdk.EventType.BUTTON_PRESS, *V(c, 330, y), 0.6))
                pump(200)
                c._release(c.area, PenEvent(Gdk.EventType.BUTTON_RELEASE, *V(c, 330, y), 0.0))
                check("the airbrush sprays while held still", changed_pixels(c, (318, y - 12, 25, 25)) > 20)
                check("the airbrush's timer stops at the lift", c.airbrush_source == 0)
            n = changed_pixels(c, (30, y - 25, 260, 50))
            check("%s with the pen painted (%d px)" % (kind, n), n > 100)
            y += 50
        left = changed_pixels(c, (38, 255, 20, 12))
        right = changed_pixels(c, (250, 255, 20, 12))
        check("pressure makes the brush wider (%d < %d)" % (left, right), left < right)
        marker = px(c, 150, 410 - 10 * 0) if False else None
        del marker
        shot("02-brushes")

        # -- the pen's eraser end, with the pencil chosen --
        win.choose_tool("pencil")
        win.set_size("eraser", 12)
        pen_stroke(c, [V(c, 40, 260), V(c, 300, 260)], eraser=True)
        check("the pen's eraser end erases whatever the tool", changed_pixels(c, (60, 255, 200, 10)) < 400)
        check("the eraser end does not change the tool", c.tool == "pencil")

        # -- touch: one finger draws, two move and zoom, a palm beside the pen does nothing --
        new_white(c)
        win.choose_tool("pencil")
        win.set_size("pencil", 3)
        pump(core.PALM_MS + 50)            # the pen was just used: its palm guard first
        s1 = object()
        touch(c, Gdk.EventType.TOUCH_BEGIN, *V(c, 100, 100), s1)
        for i in range(1, 20):
            touch(c, Gdk.EventType.TOUCH_UPDATE, *V(c, 100 + i * 10, 100), s1)
        touch(c, Gdk.EventType.TOUCH_END, *V(c, 290, 100), s1)
        pump(20)
        check("one finger draws", px(c, 200, 100) == "#000000")
        z0 = c.zoom
        s1, s2 = object(), object()
        touch(c, Gdk.EventType.TOUCH_BEGIN, *V(c, 100, 300), s1)
        touch(c, Gdk.EventType.TOUCH_UPDATE, *V(c, 160, 300), s1)
        check("the first finger's stroke shows", px(c, 130, 300) == "#000000")
        touch(c, Gdk.EventType.TOUCH_BEGIN, *V(c, 400, 300), s2)
        check("a second finger takes the stroke back", px(c, 130, 300) == "#FFFFFF" and c.op is None)
        a1, a2 = V(c, 160, 300), V(c, 400, 300)
        for i in range(1, 11):
            touch(c, Gdk.EventType.TOUCH_UPDATE, a1[0] - i * 8, a1[1], s1)
            touch(c, Gdk.EventType.TOUCH_UPDATE, a2[0] + i * 8, a2[1], s2)
        touch(c, Gdk.EventType.TOUCH_END, 0, 0, s1)
        touch(c, Gdk.EventType.TOUCH_END, 0, 0, s2)
        check("two fingers pinch the zoom (%.2f -> %.2f)" % (z0, c.zoom), c.zoom > z0 * 1.2)
        check("the pinch left no stroke", not c.history.can_redo() and px(c, 130, 300) == "#FFFFFF")
        c.set_zoom(1.0)
        c.hadj.set_value(0)
        c.vadj.set_value(0)
        pump(50)
        c._motion(c.area, PenEvent(Gdk.EventType.MOTION_NOTIFY, *V(c, 500, 50), 0.0))      # the pen hovers
        s3 = object()
        touch(c, Gdk.EventType.TOUCH_BEGIN, *V(c, 100, 400), s3)
        touch(c, Gdk.EventType.TOUCH_UPDATE, *V(c, 200, 400), s3)
        touch(c, Gdk.EventType.TOUCH_END, *V(c, 200, 400), s3)
        check("a palm right after the pen does not draw", px(c, 150, 400) == "#FFFFFF")
        pump(core.PALM_MS + 80)
        touch(c, Gdk.EventType.TOUCH_BEGIN, *V(c, 100, 420), s3)
        touch(c, Gdk.EventType.TOUCH_UPDATE, *V(c, 200, 420), s3)
        touch(c, Gdk.EventType.TOUCH_END, *V(c, 200, 420), s3)
        check("a finger draws again once the pen has gone (time, not proximity)", px(c, 150, 420) == "#000000")
        pen_stroke(c, [V(c, 300, 450), V(c, 400, 450)])
        check("and the pen still draws after the finger", px(c, 350, 450) == "#000000")
        touch(c, Gdk.EventType.TOUCH_BEGIN, *V(c, 600, 50), s3)
        touch(c, Gdk.EventType.TOUCH_CANCEL, *V(c, 600, 50), s3)
        check("a touch the compositor cancels leaves nothing half done", c.op is None and c.stroke is None)

        # -- shapes: every kind, handles, polygon; then fill --
        new_white(c)
        win.set_size("shape", 3)
        win.set_option("fill", False)
        win.set_option("outline", True)
        for i, kind in enumerate(core.SHAPES):
            if kind == "polygon":
                continue
            win.choose_shape(kind)
            x0, y0 = 30 + (i % 4) * 190, 30 + (i // 4) * 150
            mouse_drag(c, [V(c, x0, y0), V(c, x0 + 60, y0 + 50), V(c, x0 + 120, y0 + 100)])
            check("%s is being placed with handles" % kind, c.shape is not None and c.shape.kind == kind)
        sh = c.shape
        before = sh.rect()
        hx, hy = c.to_view(before[0] + before[2], before[1] + before[3])
        mouse_drag(c, [(hx, hy), (hx + 30, hy + 20)])
        check("dragging the star's corner handle resizes it", c.shape is sh and sh.rect()[2] > before[2] + 20)
        shot("03-shape-handles")
        win.choose_shape("polygon")
        for p in ((620, 330), (740, 330)):
            pass
        mouse_drag(c, [V(c, 620, 330), V(c, 700, 330), V(c, 740, 330)])
        click(c, *V(c, 700, 440))
        click(c, *V(c, 621, 331))          # near the first corner: closes it
        check("polygon closes on its first corner and is put down", c.shape is None and px(c, 700, 330) != "#FFFFFF")
        win.choose_tool("fill")
        win.choose_colour("#ED1C24", 1)
        click(c, *V(c, 90, 80))             # inside the rectangle (the first box shape)
        for _ in range(100):
            if not c.fill_job:
                break
            pump(10)
        check("fill coloured the inside of the rectangle", px(c, 90, 80) == "#ED1C24")
        check("fill stopped at the outline", px(c, 20, 20) == "#FFFFFF")
        win.choose_colour("#000000", 1)
        shot("04-shapes-filled")

        # -- picker: right click takes Colour 2, then the tool before it comes back --
        win.choose_tool("fill")
        win.choose_tool("picker")
        click(c, *V(c, 90, 80), button=3)
        check("colour picker took red as Colour 2", win.s["secondary"] == "#ED1C24")
        check("and went back to the tool before it", c.tool == "fill")
        win.choose_colour("#FFFFFF", 3)

        # -- text --
        new_white(c)
        win.choose_tool("text")
        check("the text bar shows with the text tool", win.text_bar.get_visible())
        mouse_drag(c, [V(c, 100, 100), V(c, 400, 180)])
        pump(50)
        check("a text box opens where it was dragged", c.text is not None and c.text_view.get_visible())
        check("the text box has the keys (the window's focus widget)", win.get_focus() is c.text_view)
        c.text_view.get_buffer().set_text("Hello from KiteOS Paint")
        win.set_option("bold", True)
        win.set_option("font_size", 24)
        pump(100)
        check("the size box shows the size", win.size_combo.get_child().get_text() == "24")
        shot("05-text-editing")
        win.choose_tool("pencil")
        check("text is put down when the tool changes", c.text is None and changed_pixels(c, (100, 100, 300, 80)) > 200)
        win.set_option("bold", False)
        win.set_option("font_size", 11)

        # -- selections --
        new_white(c)
        cr = cairo.Context(c.surface)
        cr.set_source_rgb(0, 0, 1)
        cr.rectangle(100, 100, 50, 40)
        cr.fill()
        c.surface.mark_dirty()
        win.choose_tool("select")
        mouse_drag(c, [c.to_view(90, 90), c.to_view(160, 150)])
        check("a rectangle selection on whole pixels", c.region is not None and c.region.rect == (90, 90, 70, 60))
        check("status bar shows the selection's size", win.sel_label.get_text() == "70 × 60 px")
        mouse_drag(c, [V(c, 120, 120), V(c, 320, 220)])
        check("dragging inside lifts it and moves it", c.floating is not None and c.floating.rect[:2] == (290, 190))
        check("the picture underneath is unchanged until put down", px(c, 120, 120) == "#0000FF")
        win.choose_tool("pencil")
        check("put down: moved pixels and a background-coloured hole",
              px(c, 320, 220) == "#0000FF" and px(c, 120, 120) == "#FFFFFF")
        c.undo()
        check("one undo takes the move back", px(c, 120, 120) == "#0000FF" and px(c, 320, 220) == "#FFFFFF")
        # free-form, delete
        win.set_select_mode("free")
        mouse_drag(c, [V(c, 95, 95), V(c, 160, 95), V(c, 160, 145), V(c, 95, 145)])
        check("a free-form selection", c.region is not None and c.region.points)
        win.delete_selection()
        check("Delete fills it with Colour 2", px(c, 120, 120) == "#FFFFFF")
        c.undo()
        # copy, paste, transparent selection
        win.set_select_mode("rect")
        mouse_drag(c, [c.to_view(90, 90), c.to_view(160, 150)])
        win.copy()
        pump(100)
        win.paste()
        pump(600)
        print("note after paste:", repr(win.note.get_text()), "floating:", c.floating and c.floating.rect)
        check("paste from the clipboard floats the picture", c.floating is not None and c.floating.hole is None
              and c.floating.rect[2:] == (70, 60))
        mouse_drag(c, [V(c, 30, 30), V(c, 400, 300)])
        win.toggle_transparent()
        pump(50)
        shot("06-selection-floating")
        win.choose_tool("pencil")
        check("transparent selection lets the background through", px(c, 375, 275) == "#FFFFFF")
        win.toggle_transparent()
        # paste larger than the canvas
        c.ask = lambda q: q == "enlarge"
        big = raster.new_surface(1000, 700, "#22B14C")
        win.paste_surface(big)
        check("a larger paste enlarges the canvas when asked", (c.width, c.height) == (1000, 700))
        win.choose_tool("pencil")
        c.undo()
        c.undo()
        check("undo takes the paste and the enlarging back", (c.width, c.height) == (800, 500))

        # -- image commands --
        c.rotate(90)
        check("rotate turns the picture", (c.width, c.height) == (500, 800))
        c.undo()
        c.flip(True)
        check("flip mirrors it", px(c, 800 - 1 - 120, 120) == "#0000FF")
        c.undo()
        c.resize_skew(400, 250, 0, 0)
        check("resize to 50%", (c.width, c.height) == (400, 250))
        c.undo()
        c.resize_skew(800, 500, 20, 0)
        check("skew 20 degrees widens it", c.width > 800 and c.height == 500)
        c.undo()
        win.choose_tool("select")
        mouse_drag(c, [c.to_view(100, 100), c.to_view(150, 140)])
        win.crop()
        check("crop to the selection", (c.width, c.height) == (50, 40) and px(c, 10, 10) == "#0000FF")
        c.undo()
        win.choose_tool("pencil")
        hx, hy = c.to_view(c.width, c.height)
        mouse_drag(c, [(hx, hy), (hx + 40, hy + 30)])
        check("dragging the canvas corner makes it larger (%dx%d)" % (c.width, c.height),
              (c.width, c.height) == (840, 530))
        check("new room is Colour 2", px(c, 820, 510) == "#FFFFFF")

        # -- zoom, grid, rulers --
        a = c.area
        ev = Gdk.Event.new(Gdk.EventType.SCROLL)
        ev.scroll.window = a.get_window()
        ev.scroll.x, ev.scroll.y = 300.0, 300.0
        ev.scroll.direction = Gdk.ScrollDirection.UP
        ev.scroll.state = Gdk.ModifierType.CONTROL_MASK
        z0 = c.zoom
        a.event(ev)
        check("Ctrl+wheel zooms in one of Paint's steps (%.2f -> %.2f)" % (z0, c.zoom), c.zoom == core.zoom_step(z0, 1))
        c._other_event(a, PinchEvent(Gdk.TouchpadGesturePhase.BEGIN, 1.0, 300, 300))
        c._other_event(a, PinchEvent(Gdk.TouchpadGesturePhase.UPDATE, 1.5, 300, 300))
        c._other_event(a, PinchEvent(Gdk.TouchpadGesturePhase.END, 1.5, 300, 300))
        check("a touchpad pinch zooms", abs(c.zoom - core.zoom_step(z0, 1) * 1.5) < 0.01)
        c.set_zoom(1.0)
        c.hadj.set_value(0)
        c.vadj.set_value(0)
        pump(50)
        anchor = V(c, 120, 120)
        c.set_zoom(8.0, anchor)
        pump(50)
        after = V(c, 120, 120)
        check("zooming keeps the pixel under the pointer in place (%s -> %s)" % (
            tuple(round(v) for v in anchor), tuple(round(v) for v in after)),
            abs(after[0] - anchor[0]) < 9 and abs(after[1] - anchor[1]) < 9)
        win.toggle_view("grid")
        pump(100)
        shot("07-zoom-800-grid")
        win.toggle_view("grid")
        c.fit(enlarge=True)
        win.toggle_view("rulers")
        pump(100)
        check("rulers move the picture in", c.origin()[0] >= canvas_ruler())
        shot("08-rulers")
        win.toggle_view("rulers")

        # -- saving, unsaved changes --
        folder = tempfile.mkdtemp(dir=os.environ["HOME"])
        png = os.path.join(folder, "drawing.png")
        win.path, win.fmt = None, None
        win._write(png, "png", rename=True)
        for _ in range(200):
            if not win.saving:
                break
            pump(20)
        back = GdkPixbuf.Pixbuf.new_from_file(png)
        check("saved as PNG at the picture's size", (back.get_width(), back.get_height()) == (c.width, c.height))
        check("saved: no star in the title", win.get_title() == "drawing.png - Paint")
        jpg = os.path.join(folder, "drawing.jpg")
        win._write(jpg, "jpeg", rename=False)
        for _ in range(200):
            if not win.saving:
                break
            pump(20)
        check("saved as JPEG too", os.path.getsize(jpg) > 0)
        win.set_wallpaper()
        desk = os.path.join(os.environ["XDG_CONFIG_HOME"], "kite", "desktop.json")
        check("Set as desktop background writes the saved file to desktop.json",
              os.path.isfile(desk) and png in open(desk, encoding="utf-8").read())
        pdf = os.path.join(folder, "printed.pdf")
        win.print_picture(export=pdf)
        pump(200)
        check("printing draws the page (exported to a PDF)", os.path.isfile(pdf) and os.path.getsize(pdf) > 500)
        # -- the pixel limit (made small here, so nothing big is allocated) --
        messages = []
        real_message = window_mod.kiteui.message
        window_mod.kiteui.message = lambda parent, title, text=None, error=False: messages.append(title)
        real_limit = core.MAX_PIXELS
        core.MAX_PIXELS = 600000
        try:
            w0, h0 = c.width, c.height
            check("paste of a picture over the limit is refused with a message",
                  c.paste(raster.new_surface(1000, 1000, "#000000")) == "refuse" and c.floating is None
                  and (win.paste_surface(raster.new_surface(1000, 1000)), messages[-1:])[1]
                  == ["That picture is too large to paste"])
            c.ask = lambda q: True
            win.paste_surface(raster.new_surface(500, 1000, "#22B14C"))       # fits alone, not with the canvas
            check("a paste the canvas cannot grow for is pasted without growing it",
                  (c.width, c.height) == (w0, h0) and c.floating is not None and "cannot grow" in win.note.get_text())
            win.choose_tool("pencil")
            c.undo()
            win.choose_tool("select")
            mouse_drag(c, [c.to_view(10, 10), c.to_view(60, 60)])
            orig = window_mod.dialogs.resize_and_skew
            window_mod.dialogs.resize_and_skew = lambda *a: (5000, 5000, 0, 0)
            win.resize_dialog()
            window_mod.dialogs.resize_and_skew = orig
            check("resizing a selection past the limit is refused", messages[-1] == "That is too large"
                  and c.floating is None and c.region is not None)
            win.choose_tool("pencil")
        finally:
            core.MAX_PIXELS = real_limit
            window_mod.kiteui.message = real_message
        pen_stroke(c, [V(c, 10, 10), V(c, 60, 10)])
        asked = []
        window_mod.dialogs.ask_save = lambda parent, name: (asked.append(name), "cancel")[1]
        win.close()
        pump(100)
        check("closing with unsaved changes asks (named drawing.png)", asked == ["drawing.png"])
        check("Cancel keeps the window", win.get_visible())
        window_mod.dialogs.ask_save = lambda parent, name: "discard"
        win.new_picture()
        check("New after Don't save: a fresh 1152 x 648 picture", (c.width, c.height) == (1152, 648)
              and win.path is None)
        win.open_path(png, asked=True)
        for _ in range(100):
            if win.path == png:
                break
            pump(20)
        check("Open loads the saved file", win.path == png and (c.width, c.height) == (840, 530))
        check("recent files remember it", win.s["recent_files"][:1] == [png])
        check("Paint's settings were written in the sandbox only",
              os.path.isfile(os.path.join(os.environ["XDG_CONFIG_HOME"], "kite", "paint.json")))

        # -- looks: light, dark, small, text at 125 % --
        sizes = set()

        def walk(widget):
            if isinstance(widget, Gtk.Image) and widget.get_storage_type() == Gtk.ImageType.ICON_NAME:
                sizes.add(widget.get_pixel_size())
            if isinstance(widget, Gtk.Container):
                widget.forall(walk)
        walk(win.ribbon)
        check("every ribbon icon is drawn at its 16 px design size, so it stays sharp (%s)" % sorted(sizes),
              sizes == {16})
        new_white(c, 1152, 648)
        win.choose_tool("pencil")
        pen_stroke(c, [V(c, 100 + i * 8, 200 + 60 * math.sin(i / 5.0)) for i in range(80)])
        c.fit(enlarge=False)
        shot("09-normal-light")
        theme("dark")
        shot("10-normal-dark")
        output(360, 400)
        pump(500)
        for name, wdg in (("header", win.header), ("ribbon", win.ribbon), ("status", win.status),
                          ("canvas", c), ("text bar", win.text_bar)):
            print("min width of %s: %s" % (name, wdg.get_preferred_width()), flush=True)
        for g in win.ribbon.groups:
            print("group %s widths (full, folded): %s" % (g.name, g.widths()), flush=True)
        alloc = win.get_allocation()
        check("the window fits 360 x 400 (%d x %d)" % (alloc.width, alloc.height),
              alloc.width <= 360 and alloc.height <= 400)
        folded = win.ribbon.folded
        check("the widest groups fold in a small window and the ribbon fits (%s)" % sorted(folded),
              {"shapes", "colours", "tools", "image"} <= folded and win.ribbon.get_allocated_width() <= 360)
        check("File, Edit and View fold into one menu", win.menus.shown_child is not None
              and win.menus.shown_child is not win.menus.kids[0])
        check("the canvas keeps room to draw (%d px high)" % c.area.get_allocated_height(),
              c.area.get_allocated_height() >= 150)
        shot("11-small-dark")
        theme("light")
        shot("12-small-light")
        tools_fold = [g for g in win.ribbon.groups if g.name == "tools"][0]
        tools_fold.small.get_children()[0].set_active(True)
        pump(300)
        shot("13-small-tools-open")
        tools_fold.small.get_children()[0].set_active(False)
        pump(100)
        output(900, 640)
        check("at 900 px only some groups fold (%s)" % sorted(win.ribbon.folded),
              0 < len(win.ribbon.folded) < 6)
        shot("14-medium-light")
        output(1366, 768, 1.25)
        Gtk.Settings.get_default().set_property("gtk-xft-dpi", int(96 * 1.25 * 1024))
        pump(600)
        shot("15-scale125-text125")
        Gtk.Settings.get_default().reset_property("gtk-xft-dpi")
        output(1366, 768, 1.0)

        benchmark(win)
        # closed while a save runs: it says so and closes once the save is done
        target = os.path.join(tempfile.mkdtemp(dir=os.environ["HOME"]), "closing.png")
        win._write(target, "png", rename=True)
        check("a save is running", win.saving)
        win.close()
        pump(20)
        check("closing during a save keeps the window and says it will close",
              not win.saving or ("closes when it is done" in win.note.get_text() and win.get_visible()))
        for _ in range(500):
            if not win.saving:
                break
            pump(20)
        pump(200)
        check("the window closes once the save is done (and lets go of its timers)",
              os.path.isfile(target) and not win.get_visible() and win.canvas.fill_job is None
              and win.canvas.airbrush_source == 0)
    except Exception:
        traceback.print_exc()
        results.append(("scenario finished", False))
    finally:
        fails = [r for r in results if not r[1]]
        print("%d checks, %d failed" % (len(results), len(fails)), flush=True)
        Gtk.main_quit()
    return False


def canvas_ruler():
    from kitepaint import canvas
    return canvas.RULER


# --------------------------------------------------------------- benchmark --
def photo(w, h):
    """A busy 4000 x 3000 picture, like a photo for the fill and the history."""
    s = raster.new_surface(w, h)
    cr = cairo.Context(s)
    g = cairo.LinearGradient(0, 0, w, h)
    g.add_color_stop_rgb(0, 0.2, 0.4, 0.8)
    g.add_color_stop_rgb(0.5, 0.9, 0.7, 0.3)
    g.add_color_stop_rgb(1, 0.1, 0.5, 0.2)
    cr.set_source(g)
    cr.paint()
    import random
    rnd = random.Random(4)
    for _ in range(400):
        cr.set_source_rgba(rnd.random(), rnd.random(), rnd.random(), 0.6)
        cr.arc(rnd.random() * w, rnd.random() * h, 10 + rnd.random() * 120, 0, 2 * math.pi)
        cr.fill()
    return s


def stats(times):
    times = sorted(times)
    return "mean %.2f ms, median %.2f ms, worst %.2f ms over %d" % (
        sum(times) / len(times) * 1000, times[len(times) // 2] * 1000, times[-1] * 1000, len(times))


def benchmark(win):
    c = win.canvas
    c.set_picture(photo(4000, 3000))
    pump(300)
    c.fit()
    pump(300)
    timing("fit zoom for 4000 x 3000 in the window", core.zoom_label(c.zoom))
    vw, vh = c.area.get_allocated_width(), c.area.get_allocated_height()
    out = cairo.ImageSurface(cairo.FORMAT_ARGB32, vw, vh)

    def draw_once(clip=None, moving=False):
        cr = cairo.Context(out)
        if clip:
            cr.rectangle(*clip)
            cr.clip()
        c.moving = moving
        t = time.perf_counter()
        c._draw(c.area, cr)
        out.flush()
        return time.perf_counter() - t
    timing("full redraw at fit, sharp (FILTER_GOOD)", stats([draw_once() for _ in range(5)]))
    timing("full redraw at fit while moving (bilinear)", stats([draw_once(moving=True) for _ in range(5)]))
    timing("redraw of a 120 x 120 damaged square at fit", stats([draw_once((300, 300, 120, 120)) for _ in range(20)]))
    c.moving = False
    for kind, tool, size in (("pencil", "pencil", 1), ("brush", "brush", 8), ("brush 40", "brush", 40),
                             ("eraser 48", "eraser", 48), ("marker", "brush", 24), ("natural", "brush", 8),
                             ("calligraphy", "brush", 16)):
        for z in (None, 1.0):
            if z:
                c.set_zoom(z)
                c.hadj.set_value(1500)
                c.vadj.set_value(1000)
            else:
                c.fit()
            pump(100)
            if tool == "brush":
                win.s["brush"] = {"marker": "marker", "natural": "natural", "calligraphy": "calligraphy"}.get(
                    kind, "brush")
            win.choose_tool(tool)
            win.set_size({"pencil": "pencil", "eraser": "eraser"}.get(tool, "brush"), size)
            cx, cy = vw / 2.0, vh / 2.0
            pts = [(cx - 250 + i * 1.7, cy + 120 * math.sin(i / 25.0)) for i in range(300)]
            moves = []
            c._press(c.area, PenEvent(Gdk.EventType.BUTTON_PRESS, *pts[0], 0.5))
            for p in pts[1:]:
                t = time.perf_counter()
                c._motion(c.area, PenEvent(Gdk.EventType.MOTION_NOTIFY, *p, 0.6))
                moves.append(time.perf_counter() - t)
            t = time.perf_counter()
            c._release(c.area, PenEvent(Gdk.EventType.BUTTON_RELEASE, *pts[-1], 0.0))
            lift = time.perf_counter() - t
            pump(30)
            timing("%s stroke on 4000 x 3000 at %s" % (kind, core.zoom_label(c.zoom)),
                   "per pen event %s; lift %.1f ms" % (stats(moves), lift * 1000))
    timing("undo history after 14 strokes", "%d steps, %.1f MB of a %.0f MB budget" % (
        len(c.history.undos), c.history.used() / 1e6, c.history.budget / 1e6))
    t = time.perf_counter()
    c.undo()
    timing("undo of the last stroke", "%.1f ms" % ((time.perf_counter() - t) * 1000))
    # a fill of the whole picture, in pieces
    flat = raster.new_surface(4000, 3000, "#FFFFFF")
    c.set_picture(flat)
    pump(200)
    win.choose_tool("fill")
    steps = []
    orig = c._fill_step

    def timed():
        t = time.perf_counter()
        r = orig()
        steps.append(time.perf_counter() - t)
        return r
    c._fill_step = timed
    t = time.perf_counter()
    c.start_fill(10, 10, "#ED1C24")
    while c.fill_job:
        pump(5)
    total = time.perf_counter() - t
    c._fill_step = orig
    check("the whole 12-megapixel fill finished", raster.pick(c.surface, 3999, 2999)[0] == "#ED1C24")
    timing("fill of a blank 4000 x 3000", "%.0f ms in all, %d pieces, longest piece %.0f ms" % (
        total * 1000, len(steps), max(steps) * 1000))
    timing("undo history after the fill", "%.2f MB (one colour per tile)" % (c.history.used() / 1e6))
    t = time.perf_counter()
    c.rotate(90)
    timing("rotate 4000 x 3000", "%.0f ms" % ((time.perf_counter() - t) * 1000))
    t = time.perf_counter()
    c.undo()
    timing("undo the rotation", "%.0f ms; history %.1f MB" % ((time.perf_counter() - t) * 1000,
                                                             c.history.used() / 1e6))


def main():
    app.register(None)
    win = app.window(reuse=False)
    win.show_all()
    win.present()
    GLib.timeout_add(1500, scenario, win)
    Gtk.main()


main()
