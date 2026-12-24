"""Drive the real Notes window inside a headless cage: every tool, through the
canvas's own press/move/lift handlers, with asserts on the saved files and
screenshots along the way. Run by drive.sh (sandboxed HOME)."""
import json
import math
import os
import subprocess
import sys
import time
import traceback

W = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "packages")
sys.path.insert(0, W + "/kite-notes/usr/lib/kite/notes")
sys.path.insert(0, W + "/kite-shell/usr/lib/kite/apps")
sys.path.insert(0, W + "/kite-shell/usr/lib/kite/ui")
OUT = sys.argv[1]
import gi  # noqa: E402
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402
from kitenotes import model  # noqa: E402

results = []


def shot(name):
    while Gtk.events_pending():
        Gtk.main_iteration_do(False)
    time.sleep(0.15)
    while Gtk.events_pending():
        Gtk.main_iteration_do(False)
    subprocess.run(["grim", os.path.join(OUT, name + ".png")], check=False)


def pump(ms=50):
    end = time.time() + ms / 1000
    while time.time() < end:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        time.sleep(0.005)


def check(label, cond):
    results.append((label, bool(cond)))
    print(("ok   " if cond else "FAIL ") + label, flush=True)


def scenario(win):
    c = win.canvas
    try:
        # a new notebook straight from the model (the dialog is modal), opened in the window
        nb = model.create(win.folder, "Drive test", paper={"size": "A5", "pattern": "dotted"})
        win.open_notebook(nb)
        pump(300)
        pid = nb.page_ids[0]
        x, y, w, h = c.page_rect(pid)
        z0 = c.zoom
        check("A5 page laid out at 148 x 210 mm", abs(w / h - 148 / 210) < 0.01)

        def stroke(points, who="pointer", pressure=180, erase=False, hold_end_ms=0):
            c._begin(who, points[0][0], points[0][1], pressure, erase=erase)
            for px, py in points[1:]:
                c._move(who, px, py, pressure)
                pump(4)
            if hold_end_ms:
                pump(hold_end_ms)
            c._end(who, points[-1][0], points[-1][1])
            pump(20)

        # pen strokes with pressure
        win.tools.set_active_id("pen")
        win._tool_chosen("pen")
        wave = [(x + 40 + i * 3, y + 80 + 12 * math.sin(i / 4)) for i in range(80)]
        stroke(wave, pressure=60)
        stroke([(px, py + 40) for px, py in wave], pressure=250)
        items = nb.page(pid)["items"]
        check("two pen strokes on the page", len([i for i in items if i["type"] == "stroke"]) == 2)
        check("pressure is kept per sample", set(items[0]["points"][2::3]) == {60} and set(items[1]["points"][2::3]) == {250})
        shot("01-pen")

        # shape snap: a wobbly rectangle held still at the end
        box = []
        for i in range(30):
            box.append((x + 60 + i * 5, y + 200 + (i % 3)))
        for i in range(20):
            box.append((x + 210 + (i % 2), y + 200 + i * 5))
        for i in range(30):
            box.append((x + 210 - i * 5, y + 300 + (i % 3)))
        for i in range(21):
            box.append((x + 60 + (i % 2), y + 300 - i * 5))
        stroke(box, hold_end_ms=800)
        snapped = nb.page(pid)["items"][-1]
        check("held rectangle snapped to a clean shape (few points)", len(snapped["points"]) // 3 <= 8)
        # a circle
        circle = [(x + 330 + 50 * math.cos(t / 30 * 2 * math.pi) + (t % 3), y + 250 + 50 * math.sin(t / 30 * 2 * math.pi))
                  for t in range(32)]
        stroke(circle, hold_end_ms=800)
        check("held circle snapped", len(nb.page(pid)["items"][-1]["points"]) // 3 != 32)
        # not held: stays as drawn
        stroke(circle)
        check("a circle not held stays as drawn", len(nb.page(pid)["items"][-1]["points"]) // 3 >= 30)
        shot("02-shapes")

        # highlighter over the first stroke
        win.tools.set_active_id("highlighter")
        win._tool_chosen("highlighter")
        stroke([(x + 40 + i * 6, y + 82) for i in range(40)])
        hl = nb.page(pid)["items"][-1]
        check("highlighter stroke recorded", hl["tool"] == "highlighter")

        # eraser: whole strokes
        win.tools.set_active_id("eraser")
        win._tool_chosen("eraser")
        before = len(nb.page(pid)["items"])
        stroke([(x + 330, y + 180), (x + 330, y + 330)])     # through both circles
        after = len(nb.page(pid)["items"])
        check("whole-stroke eraser removed the circles", after == before - 2)
        # partial eraser through the middle of the second pen stroke
        win._set_conf("eraser", mode="partial")
        n_before = len(nb.page(pid)["items"])
        stroke([(x + 160, y + 100), (x + 160, y + 140)])
        check("partial eraser split a stroke into pieces", len(nb.page(pid)["items"]) > n_before)
        win._set_conf("eraser", mode="stroke")
        # the pen's eraser end works whatever the tool
        win.tools.set_active_id("pen")
        win._tool_chosen("pen")
        n_before = len(nb.page(pid)["items"])
        stroke([(x + 40, y + 70), (x + 300, y + 90)], erase=True)
        check("pen's eraser end erases with the pen tool chosen", len(nb.page(pid)["items"]) < n_before)
        shot("03-erased")

        # undo / redo
        n_now = len(nb.page(pid)["items"])
        c.undo()
        check("undo brings the erased strokes back", len(nb.page(pid)["items"]) == n_before)
        c.redo()
        check("redo erases them again", len(nb.page(pid)["items"]) == n_now)
        c.undo()

        # lasso round the rectangle, move it, resize it
        win.tools.set_active_id("lasso")
        win._tool_chosen("lasso")
        loop = [(x + 40 + 200 * (0.5 + 0.55 * math.cos(t / 40 * 2 * math.pi)),
                 y + 250 + 90 * math.sin(t / 40 * 2 * math.pi)) for t in range(41)]
        stroke(loop)
        sel = c.selection
        check("lasso selected the rectangle", sel and snapped["id"] in sel["ids"])
        pump(100)
        bar = c.selbar
        print("SELBAR", bar.get_visible(), bar.get_mapped(), bar.get_margin_start(), bar.get_margin_top(), bar.get_allocation().x, bar.get_allocation().y, bar.get_allocation().width, bar.get_allocation().height, bar.get_child_visible(), flush=True)
        check("the selection's action bar shows", bar.get_mapped())
        shot("04-lasso")
        before_box = [p for p in nb.page(pid)["items"] if p["id"] == snapped["id"]][0]["points"][:2]
        stroke([(x + 120, y + 250), (x + 170, y + 300)])        # drag from inside the frame
        moved = [p for p in nb.page(pid)["items"] if p["id"] == snapped["id"]][0]["points"][:2]
        check("dragging inside the selection moved it", moved[0] > before_box[0] and moved[1] > before_box[1])
        win._recolour("#c62828", Gtk.Popover())
        check("recolour applies to the selection",
              [p for p in nb.page(pid)["items"] if p["id"] == snapped["id"]][0]["colour"] == "#c62828")
        win.duplicate_selection()
        check("duplicate adds a copy and selects it",
              len(c.selection["ids"]) >= 1 and snapped["id"] not in c.selection["ids"])
        win.delete_selection()
        check("delete removes the selected copy", c.selection is None)
        shot("05-moved")

        # text box: tap, type, finish
        win.tools.set_active_id("text")
        win._tool_chosen("text")
        c._begin("pointer", x + 50, y + 420, None)
        c._end("pointer", x + 50, y + 420)
        pump(100)
        check("a tap with Text opens a box to type in", c.editing is not None and c.editor is not None)
        c.editor.get_buffer().set_text("Typed line one\nand a second line")
        win._set_text(size=200, bold=True)
        pump(100)
        shot("06-typing")
        c.finish_text()
        texts = [i for i in nb.page(pid)["items"] if i["type"] == "text"]
        check("the typed text is on the page", texts and texts[-1]["text"].startswith("Typed line one") and texts[-1]["bold"])
        # tap it again: edit, then empty it: it goes away
        c._begin("pointer", x + 52, y + 412, None)
        c._end("pointer", x + 52, y + 412)
        pump(50)
        check("tapping a text box edits it", c.editing and c.editing["item"]["id"] == texts[-1]["id"])
        c.editor.get_buffer().set_text("Edited")
        c.finish_text()
        check("edited text saved", [i for i in nb.page(pid)["items"] if i["id"] == texts[-1]["id"]][0]["text"] == "Edited")

        # finger in Touch draws writes; in Pen only it moves the page
        win.prefs["mode"] = "touch"
        win._show_mode()
        win.tools.set_active_id("pen")
        win._tool_chosen("pen")
        n0 = len(nb.page(pid)["items"])
        c.pen_seen_at = 0
        stroke([(x + 60 + i * 4, y + 470) for i in range(30)], who=7, pressure=None)
        check("Touch draws: a finger writes", len(nb.page(pid)["items"]) == n0 + 1)
        c.pen_seen_at = time.monotonic() * 1000
        c.touches = {}
        c.touches[8] = (x + 60, y + 500)
        c._begin(8, x + 60, y + 500, None) if not c._palm_guard() else None
        check("a palm near the pen does not write", c.active is None or c.active.get("kind") != "stroke")
        c.touches = {}
        c.pen_seen_at = 0
        win._toggle_mode()
        check("toggle goes to Pen only and is remembered", win.prefs["mode"] == "pen" and
              json.load(open(os.path.join(os.environ["XDG_CONFIG_HOME"], "kite", "notes.json")))["mode"] == "pen")
        shot("07-pen-only")
        win._toggle_mode()

        # automatic Pen only: the first pen stroke switches, with a note and Undo
        from gi.repository import Gdk

        class FakeDevice:
            def __init__(self, source):
                self.source = source

            def get_source(self):
                return self.source

        class FakeEvent:
            def __init__(self, kind, source, x, y, button=1, pressure=0.6):
                self.type, self.button, self.x, self.y = kind, button, x, y
                self.dev, self.p = FakeDevice(source), pressure

            def get_source_device(self):
                return self.dev

            def get_device_tool(self):
                return None

            # the shapes a real handler gets from PyGObject on the Fujitsu (2026-12-19):
            # get_axis() a bare float, get_state() a (found, state) pair
            def get_axis(self, _axis):
                return self.p

            def get_state(self):
                return (True, 0)

        win.prefs["mode"] = "touch"
        win._show_mode()
        n0 = len(nb.page(pid)["items"])
        c._press(c.area, FakeEvent(Gdk.EventType.BUTTON_PRESS, Gdk.InputSource.PEN, x + 70, y + 520))
        c._motion(c.area, FakeEvent(Gdk.EventType.MOTION_NOTIFY, Gdk.InputSource.PEN, x + 140, y + 525))
        c._release(c.area, FakeEvent(Gdk.EventType.BUTTON_RELEASE, Gdk.InputSource.PEN, x + 140, y + 525))
        pump(200)
        check("first pen stroke switches to Pen only", win.prefs["mode"] == "pen")
        check("...and the pen's stroke is still written", len(nb.page(pid)["items"]) == n0 + 1)
        check("...with the note showing", win.pen_revealer.get_reveal_child())
        shot("07b-pen-found")
        win._toggle_mode()                       # Undo on the note
        pump(400)
        check("the hidden note leaves nothing over the page (it swallowed pen presses)",
              not win.pen_revealer.get_visible())
        check("Undo goes back to Touch draws", win.prefs["mode"] == "touch")
        c._press(c.area, FakeEvent(Gdk.EventType.BUTTON_PRESS, Gdk.InputSource.PEN, x + 70, y + 540))
        c._release(c.area, FakeEvent(Gdk.EventType.BUTTON_RELEASE, Gdk.InputSource.PEN, x + 70, y + 540))
        pump(200)
        check("every time the pen writes it is Pen only again", win.prefs["mode"] == "pen")
        check("...without the note a second time in the session", not win.pen_revealer.get_visible())
        win._toggle_mode()                       # back to Touch for the finger checks
        check("the pen's stroke used its pressure (a bare float from get_axis)",
              set(nb.page(pid)["items"][-1]["points"][2::3]) == {int(0.6 * model.PRESSURE_MAX)})
        pump(700)                                # the pen is quiet longer than the palm guard; no proximity-out came

        class FakeTouch0:
            def __init__(self, kind, seq, x, y):
                self.type, self.sequence, self.x, self.y = kind, seq, x, y
        n_f, f0 = len(nb.page(pid)["items"]), object()
        c._touch(c.area, FakeTouch0(Gdk.EventType.TOUCH_BEGIN, f0, x + 60, y + 560))
        for i in range(1, 15):
            c._touch(c.area, FakeTouch0(Gdk.EventType.TOUCH_UPDATE, f0, x + 60 + i * 8, y + 560))
        c._touch(c.area, FakeTouch0(Gdk.EventType.TOUCH_END, f0, x + 172, y + 560))
        check("Touch draws after using the pen: a finger writes again (no proximity-out needed)",
              len(nb.page(pid)["items"]) == n_f + 1)
        # a finger with Pen only moves the page instead of writing
        win._toggle_mode()
        c.pen_seen_at = 0
        n1, sy = len(nb.page(pid)["items"]), c.sy
        c.set_zoom(2.0)
        sy = c.sy
        class FakeTouch:
            def __init__(self, kind, seq, x, y):
                self.type, self.sequence, self.x, self.y = kind, seq, x, y
        finger = object()
        c._touch(c.area, FakeTouch(Gdk.EventType.TOUCH_BEGIN, finger, 300, 500))
        for i in range(1, 20):
            c._touch(c.area, FakeTouch(Gdk.EventType.TOUCH_UPDATE, finger, 300, 500 - i * 10))
        c._touch(c.area, FakeTouch(Gdk.EventType.TOUCH_END, finger, 300, 310))
        check("Pen only: a finger moves the page and writes nothing", len(nb.page(pid)["items"]) == n1 and c.sy > sy)
        # Touch draws through the same touch handler: the finger writes
        win._toggle_mode()
        f2 = object()
        c._touch(c.area, FakeTouch(Gdk.EventType.TOUCH_BEGIN, f2, 300, 300))
        for i in range(1, 15):
            c._touch(c.area, FakeTouch(Gdk.EventType.TOUCH_UPDATE, f2, 300 + i * 8, 300))
        c._touch(c.area, FakeTouch(Gdk.EventType.TOUCH_END, f2, 412, 300))
        check("Touch draws: a finger's touch events write", len(nb.page(pid)["items"]) == n1 + 1)
        # two fingers: the first finger's stroke is taken back, the page zooms
        a1, a2 = object(), object()
        n2, z1 = len(nb.page(pid)["items"]), c.zoom
        c._touch(c.area, FakeTouch(Gdk.EventType.TOUCH_BEGIN, a1, 300, 300))
        c._touch(c.area, FakeTouch(Gdk.EventType.TOUCH_UPDATE, a1, 305, 300))
        c._touch(c.area, FakeTouch(Gdk.EventType.TOUCH_BEGIN, a2, 400, 300))
        for i in range(1, 10):
            c._touch(c.area, FakeTouch(Gdk.EventType.TOUCH_UPDATE, a2, 400 + i * 10, 300))
        c._touch(c.area, FakeTouch(Gdk.EventType.TOUCH_END, a2, 490, 300))
        c._touch(c.area, FakeTouch(Gdk.EventType.TOUCH_END, a1, 305, 300))
        check("two fingers zoom and leave no stroke", len(nb.page(pid)["items"]) == n2 and c.zoom > z1 * 1.3)
        win._toggle_mode()
        c.set_zoom(z0)
        win._toggle_mode()

        # pen types: a fountain pen's stroke says so, and takes the fountain pen's widths
        win.tools.set_active_id("pen")
        win._tool_chosen("pen")
        win._choose_kind("pen", "style", "fountain")
        from kitenotes import prefs as _prefs
        lo_f, hi_f = _prefs.WIDTH_RANGES["fountain"]
        check("choosing the fountain pen keeps the width within its slider", lo_f <= win.prefs["pen"]["width"] <= hi_f)
        # the width slider: the thinnest is a hairline, and moving it changes the next stroke at once
        win._build_toolbar()
        sliders = [w for w in win.toolbar.get_children() for w in ([w] + (w.get_children() if isinstance(w, Gtk.Box) else []))
                   if isinstance(w, Gtk.Scale)]
        check("the Pen has a width slider", len(sliders) == 1)
        sliders[0].set_value(sliders[0].get_adjustment().get_lower())
        check("its smallest is a hairline (0.08 mm for the fountain pen)", win.prefs["pen"]["width"] == lo_f)
        sliders[0].set_value(sliders[0].get_adjustment().get_upper())
        check("its largest is 2 mm", win.prefs["pen"]["width"] == hi_f)
        stroke([(x + 60 + i * 5, y + 600 + 5 * math.sin(i / 3)) for i in range(30)])
        check("a fountain pen stroke is marked as one", nb.page(pid)["items"][-1].get("pen") == "fountain")
        win._choose_kind("pen", "style", "ballpoint")

        # the Shapes tool: drag a rectangle and an arrow
        win._tool_chosen("shape")
        win._choose_kind("shape", "kind", "rectangle")
        n_s = len(nb.page(pid)["items"])
        stroke([(x + 250, y + 620), (x + 300, y + 650), (x + 360, y + 690)])
        made = nb.page(pid)["items"][-1]
        check("Shapes: a dragged rectangle is a closed stroke", len(nb.page(pid)["items"]) == n_s + 1
              and made.get("shape") == "rectangle" and made["points"][:2] == made["points"][-3:-1])
        win._choose_kind("shape", "kind", "arrow")
        stroke([(x + 250, y + 720), (x + 380, y + 760)])
        check("Shapes: an arrow", nb.page(pid)["items"][-1].get("shape") == "arrow")
        shot("07c-shapes")
        win._tool_chosen("pen")

        # the Touch / Pen switch follows the computer: no pen, greyed out, and a finger writes
        os.environ["KITE_NOTES_INPUTS"] = "touch"
        win._devices_changed()
        check("no pen: the switch is greyed out", not win.mode_full.get_sensitive())
        win.prefs["mode"] = "pen"
        f9 = object()
        n_np = len(nb.page(pid)["items"])
        c.pen_seen_at = 0
        c._touch(c.area, FakeTouch(Gdk.EventType.TOUCH_BEGIN, f9, x + 60, y + 640))
        for i in range(1, 15):
            c._touch(c.area, FakeTouch(Gdk.EventType.TOUCH_UPDATE, f9, x + 60 + i * 8, y + 640))
        c._touch(c.area, FakeTouch(Gdk.EventType.TOUCH_END, f9, x + 172, y + 640))
        check("no pen: a finger writes even with Pen chosen", len(nb.page(pid)["items"]) == n_np + 1)
        win.prefs["mode"] = "touch"
        os.environ["KITE_NOTES_INPUTS"] = "touch,pen"
        win._devices_changed()
        check("touch screen and pen: the switch works", win.mode_full.get_sensitive())

        # pages: add, pattern of one page, move, duplicate
        win.add_page()
        check("Add page adds a page after the current one", len(nb.page_ids) == 2)
        second = nb.page_ids[1]
        win.set_page_pattern(second, "grid")
        check("a page can have its own pattern", nb.pattern(second) == "grid" and nb.pattern(pid) == "dotted")
        win.duplicate_page(pid)
        check("duplicate page", len(nb.page_ids) == 3)
        win.move_page(nb.page_ids[2], 0)
        win.save_now()
        disk = model.open_notebook(nb.path)
        check("page order saved", disk.page_ids == nb.page_ids)
        check("strokes saved to disk", len(disk.page(pid)["items"]) == len(nb.page(pid)["items"]))
        shot("08-pages")

        # zoom
        z = c.zoom
        c.set_zoom(z * 2)
        check("zoom doubles", abs(c.zoom - min(5, z * 2)) < 1e-6)
        shot("09-zoomed")
        c.set_zoom(z)

        # export
        from kitenotes import export
        pdf = os.path.join(OUT, "drive.pdf")
        export.export_pdf(nb, nb.page_ids, pdf)
        check("PDF exported", os.path.getsize(pdf) > 1000)
        pngs = export.export_png(nb, nb.page_ids[:2], OUT, dpi=150)
        check("two PNGs exported", len(pngs) == 2 and all(os.path.exists(p) for p in pngs))

        # encrypted notebooks: open asks for the password, nothing readable on disk, lock
        from kitenotes import dialogs
        answers = ["wrong-one", "pw-123456"]
        asked = []
        dialogs.ask_password = lambda parent, title, error=None: (asked.append(error), answers.pop(0))[1]
        secret = model.create(win.folder, "Secret plans", password="pw-123456")
        win.show_library()
        locked = model.open_notebook(secret.path)
        check("a new encrypted notebook is locked when read again", locked.locked and locked.title == "Locked notebook")
        win.open_notebook(locked)
        pump(200)
        check("opening asks for the password, again after a wrong one", len(asked) == 2 and asked[1])
        check("the right password opens it", win.nb is locked and win.nb.title == "Secret plans")
        spid = locked.page_ids[0]
        win.tools.set_active_id("pen")
        win._tool_chosen("pen")
        sx, sy, _w, _h = c.page_rect(spid)
        stroke([(sx + 80 + i * 5, sy + 120 + 6 * math.sin(i / 3)) for i in range(40)])
        win.save_now()
        raw = open(locked.page_path(spid)).read() + open(os.path.join(locked.path, "notebook.json")).read()
        check("on disk: no points, no title", '"points"' not in raw and "Secret" not in raw and '"enc"' in raw)
        shot("12-encrypted-open")
        win.lock_notebook()
        pump(300)
        cover = [ch.nb for ch in win.covers.get_children() if ch.nb.id == secret.id]
        check("locking puts it back in the library, locked", win.nb is None and cover and cover[0].locked)
        shot("13-locked-cover")
        # encrypt an existing notebook from the window
        dialogs.new_password = lambda *a, **k: "another-pw"
        plain = [n for n in model.list_notebooks(win.folder) if n.id == nb.id][0]
        win.encryption(plain, "encrypt")
        again = model.open_notebook(nb.path)
        check("Encrypt with a password… encrypts an existing notebook",
              again.encrypted and again.title == "Locked notebook" and nb.id in win.keys)
        win.search.set_text("Edited")
        pump(600)
        check("search still finds text in it while it is unlocked", win.library_stack.get_visible_child_name() == "results"
              and len(win.results.get_children()) >= 1 and "Nothing found" not in win.results.get_children()[0].title.get_text())
        win.search.set_text("")
        win.keys.clear()
        win.search.set_text("Edited")
        pump(600)
        check("after locking, search does not look inside it",
              "Nothing found" in win.results.get_children()[0].title.get_text())
        win.search.set_text("")

        # narrow window and library
        win.show_library()
        pump(200)
        shot("10-library")
        win.search.set_text("Edited")
        pump(600)
        shot("11-search")
        check("search found the typed text", win.library_stack.get_visible_child_name() == "results")
        win.search.set_text("")
    except Exception:
        traceback.print_exc()
        results.append(("scenario finished", False))
    finally:
        fails = [r for r in results if not r[1]]
        print("%d checks, %d failed" % (len(results), len(fails)), flush=True)
        win.close()
        Gtk.main_quit()
    return False


def main():
    from kitenotes.window import NotesWindow
    app = Gtk.Application(application_id="org.kiteos.NotesDrive")

    def activate(app):
        kiteui.init("org.kiteos.Notes", extra_css=W + "/kite-notes/usr/share/kite/notes/notes.css")
        Gtk.IconTheme.get_default().append_search_path(W + "/kite-notes/usr/share/kite/notes/icons")
        try:
            win = NotesWindow(app)
        except Exception:               # the window did not open: say so and stop, never hang
            import traceback
            traceback.print_exc()
            print("0 checks, 1 failed (the window did not open)", flush=True)
            GLib.idle_add(Gtk.main_quit)        # the main loop has not started yet
            return
        win.present()
        GLib.timeout_add(1200, scenario, win)
    app.connect("activate", activate)
    app.register(None)
    app.activate()
    Gtk.main()


main()
