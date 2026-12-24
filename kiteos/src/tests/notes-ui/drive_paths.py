"""Every menu entry and dialog path of the real window, with the modal
parts answered by stubs: nothing may raise, and each action must do what it
says on disk."""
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
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk  # noqa: E402
import cairo  # noqa: E402
import kiteui  # noqa: E402
from kitenotes import dialogs, model  # noqa: E402

results, errors = [], []
menus = []
answers = {"file": None, "dialog": Gtk.ResponseType.OK}


def check(label, cond):
    results.append((label, bool(cond)))
    print(("ok   " if cond else "FAIL ") + label, flush=True)


def pump(ms=100):
    end = time.time() + ms / 1000
    while time.time() < end:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        time.sleep(0.01)


def wait_for(cond, seconds=10):
    end = time.time() + seconds
    while time.time() < end:
        pump(100)
        if cond():
            return True
    return False


# ---- stubs for everything modal ----
kiteui.popup_menu = lambda widget, event, items: menus.append(items)
kiteui.confirm = lambda *a, **k: True
kiteui.message = lambda parent, title, text=None, error=False: errors.append((title, text)) if error else None
kiteui.ask_text = lambda *a, **k: "Renamed book"
Gtk.FileChooserNative.run = lambda self: Gtk.ResponseType.ACCEPT
Gtk.FileChooserNative.get_filename = lambda self: answers["file"]
Gtk.Dialog.run = lambda self: answers["dialog"]
Gtk.get_current_event = lambda: Gdk.Event.new(Gdk.EventType.BUTTON_PRESS)


def run_menu(items, skip=()):
    """Press every enabled entry of a captured menu, in order (SKIP: labels)."""
    done = []
    for item in items:
        if item is None:
            continue
        label, callback, enabled = item[:3]
        if not enabled or any(s in label for s in skip):
            continue
        try:
            callback()
            pump(150)
            done.append(label)
        except Exception:
            traceback.print_exc()
            check("menu entry '%s' runs" % label, False)
    return done


def make_png(path, w=120, h=80):
    s = cairo.ImageSurface(cairo.FORMAT_RGB24, w, h)
    cr = cairo.Context(s)
    cr.set_source_rgb(0.9, 0.4, 0.1)
    cr.paint()
    s.write_to_png(path)
    return path


def make_pdf(path):
    s = cairo.PDFSurface(path, 595, 842)
    cr = cairo.Context(s)
    cr.move_to(72, 100)
    cr.set_font_size(24)
    cr.show_text("A PDF to write on")
    cr.show_page()
    s.set_size(842, 595)
    cr.move_to(72, 100)
    cr.show_text("Page two, landscape")
    s.finish()
    return path


def scenario(win):
    c = win.canvas
    try:
        os.makedirs(os.path.join(OUT, "exports"), exist_ok=True)
        pic = make_png(os.path.join(OUT, "pic.png"))
        pdf = make_pdf(os.path.join(OUT, "doc.pdf"))

        # new notebook through the real code path (dialog answer stubbed)
        dialogs.notebook_dialog = lambda parent, nb: {"title": "Paths book", "cover": model.COVERS[2], "password": None,
                                                     "paper": model.check_paper({"size": "Letter", "pattern": "grid"})}
        win.new_notebook()
        pump(300)
        nb = win.nb
        check("New notebook opens it", nb is not None and nb.title == "Paths book" and nb.data["paper"]["size"] == "Letter")

        # Insert a picture (file chooser stubbed)
        answers["file"] = pic
        win.insert_picture()
        pid = nb.page_ids[0]
        imgs = [i for i in nb.page(pid)["items"] if i["type"] == "image"]
        check("Insert a picture places it, selected", len(imgs) == 1 and c.selection and imgs[0]["id"] in c.selection["ids"])
        subprocess.run(["grim", os.path.join(OUT, "30-picture.png")])

        # selection bar: duplicate, recolour, cut, paste
        win.duplicate_selection()
        check("Duplicate a picture", len([i for i in nb.page(pid)["items"] if i["type"] == "image"]) == 2)
        win.cut()
        check("Cut takes it off", len([i for i in nb.page(pid)["items"] if i["type"] == "image"]) == 1)
        win.paste()
        check("Paste puts it back", len([i for i in nb.page(pid)["items"] if i["type"] == "image"]) == 2)

        # clipboard text and picture from another app
        win.clip = []
        cb = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        cb.set_text("pasted words", -1)
        pump(200)
        n = len(nb.page(pid)["items"])
        win.paste()
        check("Paste text from another app makes a text box",
              len(nb.page(pid)["items"]) == n + 1 and nb.page(pid)["items"][-1].get("text") == "pasted words")
        cb.set_image(GdkPixbuf.Pixbuf.new_from_file(pic))
        pump(200)
        n = len(nb.page(pid)["items"])
        win.clip = []
        win.paste()
        check("Paste a picture from another app", len(nb.page(pid)["items"]) == n + 1)

        # canvas right-click menu with a selection
        c.select_all()
        menus.clear()
        win._canvas_menu(Gdk.Event.new(Gdk.EventType.BUTTON_PRESS), pid)
        labels = [i[0] for i in menus[-1] if i]
        check("page right-click menu has Cut/Copy/Delete/Paste/Select all",
              all(any(l.startswith(w) for l in labels) for w in ("Cut", "Copy", "Delete", "Paste", "Select all")))
        run_menu(menus[-1], skip=("Page…", "Delete", "Cut"))

        # page menu: every entry, opened by a right click on the page's picture in the side column
        menus.clear()
        row = win.thumb_list.get_children()[0]
        ra = row.get_allocation()

        class RowClick:
            type = Gdk.EventType.BUTTON_PRESS
            button = 3
            x = ra.x + 10
            y = ra.y + ra.height / 2
        win._thumbs_press(win.thumb_list, RowClick())
        check("right click on a page picture opens the page menu", menus and any(i and i[0] == "Duplicate" for i in menus[-1]))
        answers["file"] = os.path.join(OUT, "exports", "page.pdf")
        done = run_menu(menus[-1], skip=("Delete page",))
        check("page menu: add, duplicate, move, patterns, export ran", len(done) >= 6)
        check("Export this page wrote a file", wait_for(lambda: os.path.exists(os.path.join(OUT, "exports", "page.pdf"))))
        n_pages = len(nb.page_ids)
        menus.clear()
        win._page_menu(Gdk.Event.new(Gdk.EventType.BUTTON_PRESS), nb.page_ids[-1])
        run_menu([i for i in menus[-1] if i and i[0].startswith("Delete page")])
        check("Delete page", len(nb.page_ids) == n_pages - 1)

        # More menu of a notebook: every entry
        menus.clear()
        win._more_menu()
        answers["file"] = os.path.join(OUT, "exports", "all.pdf")
        errors.clear()
        dialogs.new_password = lambda *a, **k: "paths-pw-1"
        done = run_menu(menus[-1], skip=("Settings", "Delete notebook", "Rename"))
        check("More menu entries ran: %s" % ", ".join(done), len(done) >= 6)
        check("Insert a picture… given a PDF says it cannot open it", errors and "picture" in errors[0][0])
        errors.clear()
        check("Export… from More wrote the PDF", wait_for(lambda: os.path.exists(os.path.join(OUT, "exports", "all.pdf"))))
        check("Encrypt with a password… from More", model.open_notebook(nb.path).encrypted)

        # export dialog to PNG, several pages: into a folder
        answers["file"] = os.path.join(OUT, "exports")
        # choose PNG + whole notebook in the real dialog by stubbing its run to set the groups first
        real_run = Gtk.Dialog.run

        def png_run(self):
            def walk(x):
                if hasattr(x, "set_active_id") and hasattr(x, "get_active_id"):
                    ids = [b.kite_item for b in x.get_children() if hasattr(b, "kite_item")]
                    if "png" in ids:
                        x.set_active_id("png")
                    if "all" in ids:
                        x.set_active_id("all")
                if isinstance(x, Gtk.Container):
                    for ch in x.get_children():
                        walk(ch)
            walk(self)
            return Gtk.ResponseType.OK
        Gtk.Dialog.run = png_run
        win.export()
        Gtk.Dialog.run = real_run
        check("Export the whole notebook as PNG pictures into a folder",
              wait_for(lambda: len([f for f in os.listdir(os.path.join(OUT, "exports")) if f.endswith(".png")])
                       >= len(nb.page_ids)))

        # Lock now, then the library cover menu on the locked notebook
        win.lock_notebook()
        pump(300)
        locked = [ch for ch in win.covers.get_children() if ch.nb.id == nb.id][0]
        menus.clear()
        class Ev:
            type = Gdk.EventType.BUTTON_PRESS
            button = 3
        ev = Ev()
        alloc = locked.get_allocation()

        class Click:
            type = Gdk.EventType.BUTTON_PRESS
            button = 3
            x = alloc.x + alloc.width / 2
            y = alloc.y + alloc.height / 2
        win._covers_press(win.covers, Click())
        check("cover menu opens on a locked notebook", menus and any(i and i[0] == "Rename…" for i in menus[-1]))
        dialogs.ask_password = lambda parent, title, error=None: "paths-pw-1"
        run_menu([i for i in menus[-1] if i and i[0] == "Rename…"])
        renamed = model.open_notebook(nb.path)
        renamed.unlock("paths-pw-1")
        check("Rename… of a locked notebook asks the password and renames it", renamed.title == "Renamed book")
        check("its title is still not readable on disk",
              "Renamed" not in open(os.path.join(nb.path, "notebook.json")).read())
        menus.clear()
        win.fill_library()
        cover = [ch for ch in win.covers.get_children() if ch.nb.id == nb.id][0]
        win._cover_press(cover, ev, cover.nb)
        run_menu([i for i in menus[-1] if i and i[0] in ("Paper and cover…", "Change password…")])
        check("Paper and cover… and Change password… from the library", model.open_notebook(nb.path).data["paper"]["size"] == "Letter")
        menus.clear()
        win.fill_library()
        cover = [ch for ch in win.covers.get_children() if ch.nb.id == nb.id][0]
        win._cover_press(cover, ev, cover.nb)
        menus.clear()
        win._cover_press(cover, ev, cover.nb)
        run_menu([i for i in menus[-1] if i and i[0] == "Remove password…"])
        check("Remove password… leaves it plain", not model.open_notebook(nb.path).encrypted and
              model.open_notebook(nb.path).title == "Paths book")      # (Paper and cover… above set this name)

        # import a PDF from the library
        answers["file"] = pdf
        win.import_pdf()
        check("Import a PDF opens it as a notebook", wait_for(lambda: win.nb is not None and win.nb.data.get("pdf")))
        pdf_nb = win.nb
        check("no selection bar is left from the notebook before", not win.canvas.selbar.get_visible())
        check("its two pages keep their sizes", pdf_nb and len(pdf_nb.page_ids) == 2 and
              pdf_nb.size_mm(pdf_nb.page_ids[0])[0] < pdf_nb.size_mm(pdf_nb.page_ids[1])[0])
        pump(300)
        subprocess.run(["grim", os.path.join(OUT, "31-pdf.png")])

        # narrow header and back
        for width in (420, 560, 700, 900, 1300):
            win._apply_header(width)
        check("title bar folds and unfolds without errors", True)

        # library: delete a notebook (to the Bin), filters
        win.show_library()
        pump(200)
        for key in ("recent", "pdf", "all"):
            row = [r for r in win.filters.get_children() if r.key == key][0]
            win.filters.select_row(row)
            pump(100)
        cover = [ch for ch in win.covers.get_children() if ch.nb.id == nb.id][0]
        menus.clear()
        win._cover_press(cover, ev, cover.nb)
        run_menu([i for i in menus[-1] if i and i[0].startswith("Delete")])
        check("Delete… moves the notebook away", not os.path.exists(nb.path))

        # settings: another folder, then back
        old = win.folder
        new_folder = os.path.join(OUT, "other-notes")
        os.makedirs(new_folder, exist_ok=True)
        dialogs.settings_dialog = lambda parent, folder, sync_on, status: (new_folder, sync_on)
        win.settings()
        check("Settings: another notes folder", win.folder == new_folder and not win.covers.get_children())
        dialogs.settings_dialog = lambda parent, folder, sync_on, status: (old, sync_on)
        win.settings()
        check("...and back", win.folder == old and win.covers.get_children())
        check("no error dialog was shown", not errors)
        if errors:
            print("errors:", errors)
    except Exception:
        traceback.print_exc()
        results.append(("finished", False))
    finally:
        print("%d checks, %d failed" % (len(results), len([r for r in results if not r[1]])), flush=True)
        win.close()
        pump(300)
        Gtk.main_quit()
    return False


def main():
    from kitenotes.window import NotesWindow
    app = Gtk.Application(application_id="org.kiteos.NotesPathsDrive")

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
