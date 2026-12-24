"""Damaged pages and failed saves in the real window: nothing on disk is written
over, and nothing written by the person is dropped without asking."""
import os
import subprocess
import sys
import time
import traceback

W = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "packages")
sys.path[:0] = [W + "/kite-notes/usr/lib/kite/notes", W + "/kite-shell/usr/lib/kite/apps", W + "/kite-shell/usr/lib/kite/ui"]
OUT = sys.argv[1]
import gi  # noqa: E402
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402
import kiteui  # noqa: E402
from kitenotes import model  # noqa: E402

results, errors, asked = [], [], []
answers = {"confirm": True}


def check(label, cond):
    results.append((label, bool(cond)))
    print(("ok   " if cond else "FAIL ") + label, flush=True)


def pump(ms=100):
    end = time.time() + ms / 1000
    while time.time() < end:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        time.sleep(0.01)


# ---- stubs for everything modal ----
def confirm(_parent, title, text=None, **_k):
    asked.append((title, text))
    return answers["confirm"]


kiteui.confirm = confirm
kiteui.message = lambda parent, title, text=None, error=False: errors.append((title, text))


def stroke(win, pid, dy=0):
    c = win.canvas
    x, y, _w, _h = c.page_rect(pid)
    c._begin("pointer", x + 40, y + 60 + dy, 180)
    for i in range(1, 30):
        c._move("pointer", x + 40 + i * 4, y + 60 + dy, 180)
    c._end("pointer", x + 160, y + 60 + dy)
    pump(30)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def scenario(win):
    try:
        win.tools.set_active_id("pen")
        win._tool_chosen("pen")
        nb = model.create(win.folder, "Damaged book")
        bad = nb.add_page()
        good = nb.page_ids[0]
        with open(nb.page_path(bad), "w") as f:
            f.write('{"items": [{"id": "a", "ty')
        win.open_notebook(model.open_notebook(nb.path), bad)
        pump(400)
        check("opening says which page can't be read", [t for t, _x in errors] == ["Page 2 can't be read"])
        subprocess.run(["grim", os.path.join(OUT, "40-damaged.png")], check=False)
        stroke(win, bad)
        win.canvas.add_items(bad, [{"id": "t", "type": "text", "text": "x", "x": 1, "y": 1, "w": 500, "t": 1}])
        win.canvas._text_tap(*[v + 60 for v in win.canvas.page_rect(bad)[:2]])
        check("the damaged page takes nothing", not win.nb.page(bad)["items"] and not win.canvas.editing
              and bad not in win.dirty)

        # exported, it says so too: never an empty page that looks right
        from kitenotes import dialogs, export
        got, plain = [], (export.export_pdf, Gtk.FileChooserNative, Gtk.Dialog.run)

        class Chooser:
            new = staticmethod(lambda *_a: Chooser())
            run = staticmethod(lambda: Gtk.ResponseType.ACCEPT)
            get_filename = staticmethod(lambda: os.path.join(OUT, "damaged.pdf"))

            def __getattr__(self, _name):
                return lambda *_a: None
        export.export_pdf = lambda own, *_a, **_k: got.append(dict(own.damaged))
        dialogs._notify_exported = lambda *_a: None
        Gtk.FileChooserNative, Gtk.Dialog.run = Chooser, lambda _self: Gtk.ResponseType.OK
        try:
            dialogs.export_dialog(win, win.nb)
            pump(400)
        finally:
            export.export_pdf, Gtk.FileChooserNative, Gtk.Dialog.run = plain
        check("the export knows which page can't be read", [list(d) for d in got] == [[bad]])
        labels = {i[0]: i[2] for i in win._page_items(bad) if i}
        check("its menu offers no Duplicate and no paper", not labels["Duplicate"] and not labels["Paper: Lined"])
        win.canvas.scroll_to_page(good) if hasattr(win.canvas, "scroll_to_page") else None
        stroke(win, good)
        check("the page beside it can be written on", len(win.nb.page(good)["items"]) == 1 and win.save_now())
        check("the damaged file is as it was", read(nb.page_path(bad)) == '{"items": [{"id": "a", "ty')

        # the file of an open page is damaged behind the window's back
        with open(nb.page_path(good), "w") as f:
            f.write("<<<<<<< HEAD")
        win._files_changed([nb.page_path(good)])
        check("a page that is open stays when its file gets damaged", len(win.nb.page(good)["items"]) == 1)
        stroke(win, good, 40)
        check("saving it puts the damaged file aside", win.save_now()
              and len(model.open_notebook(nb.path).read_page(good)["items"]) == 2)
        aside = [n for n in os.listdir(os.path.join(nb.path, "pages")) if ".damaged-" in n]
        check("...and keeps it", len(aside) == 1 and read(os.path.join(nb.path, "pages", aside[0])) == "<<<<<<< HEAD")

        # a save that fails: closing asks, and stays when told to
        errors.clear()
        real = win.nb.save_page

        def full(_pid):
            raise OSError(28, "No space left on device")
        win.nb.save_page = full
        stroke(win, good, 80)
        answers["confirm"] = False
        open_nb = win.nb
        check("closing the window is refused while the page is not saved", win._closing() is True
              and win.nb is open_nb and "couldn't be saved" in asked[-1][0] and "No space left" in asked[-1][1])
        win.show_library()
        check("so is going back to the library", win.nb is open_nb
              and win.main_stack.get_visible_child_name() == "notebook")
        other = model.create(win.folder, "Another")
        win.open_notebook(other)
        check("...and opening another notebook", win.nb is open_nb and len(open_nb.page(good)["items"]) == 3)
        open_nb.save_page = real
        n = len(asked)
        win.show_library()
        check("with room again it is saved and closed without a question", win.nb is None and len(asked) == n
              and len(model.open_notebook(nb.path).read_page(good)["items"]) == 3)

        # the Bin does not take it
        from gi.repository import Gio
        gone = model.open_notebook(other.path)

        class NoBin:
            def trash(self, _c):
                raise GLib.Error("Trashing on system internal mounts is not supported")
        real_file = Gio.File.new_for_path
        Gio.File.new_for_path = staticmethod(lambda _p: NoBin())
        answer = iter([True, False, True, True])
        kiteui.confirm = lambda _p, title, text=None, **_k: (asked.append((title, text)), next(answer))[1]
        win.delete_notebook(gone)
        check("no Bin: it is not deleted without a second yes", os.path.isdir(other.path)
              and "for good" in asked[-1][0])
        win.delete_notebook(gone)
        check("...and goes with one", not os.path.exists(other.path))
        Gio.File.new_for_path = real_file
        kiteui.confirm = confirm
    except Exception:
        traceback.print_exc()
        results.append(("finished", False))
    finally:
        print("%d checks, %d failed" % (len(results), len([r for r in results if not r[1]])), flush=True)
        answers["confirm"] = True
        win.close()
        pump(300)
        Gtk.main_quit()
    return False


def main():
    from kitenotes.window import NotesWindow
    app = Gtk.Application(application_id="org.kiteos.NotesDamagedDrive")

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
