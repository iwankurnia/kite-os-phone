"""Saving, exporting and copying a large photo in Preview and Paint does not hold up the window, and nothing is lost,
saved twice or cut short by what is done meanwhile (27 December 2026). The windows run in a compositor without a
screen (cage) as in test_print.py; in a desk: tests/desk/desk sh NAME 'python3 /tests/shell/test_save_aside.py all'."""
import hashlib
import json
import os
import shutil
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_print  # noqa: E402
from test_print import program, until  # noqa: E402

W, H = 4000, 3000


def photo(path):
    """12 MP that do not pack well, as a photo."""
    import gi
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf, GLib
    line = b"".join(hashlib.sha256(b"%d" % n).digest() for n in range(W * 3 // 32 + 1))
    data = b"".join(line[y % 97:y % 97 + W * 3 - 97] + line[:97] for y in range(H))
    px = GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(data), GdkPixbuf.Colorspace.RGB, False, 8, W, H, W * 3)
    px.savev(str(path), "jpeg", ["quality"], ["88"])
    from kiteapps import keepinfo
    turn = struct.pack("<HHIHH", 0x0112, 3, 1, 1, 0)
    assert keepinfo.exif(b"Exif\0\0II*\0" + struct.pack("<IH", 8, 1) + turn + bytes(4), str(path), W, H)


def has_exif(path):
    from kiteapps import keepinfo
    return keepinfo.read(str(path)) is not None


def size(path):
    from gi.repository import GdkPixbuf
    info = GdkPixbuf.Pixbuf.get_file_info(str(path))
    return [info[1], info[2]]


class Beat:
    """The longest time the main loop did not come round."""

    def __init__(self):
        from gi.repository import GLib
        self.longest, self.last = 0.0, time.monotonic()
        self.timer = GLib.timeout_add(5, self.beat, priority=GLib.PRIORITY_DEFAULT)

    def beat(self):
        now = time.monotonic()
        self.longest, self.last = max(self.longest, now - self.last), now
        return True

    def end(self):
        from gi.repository import GLib
        GLib.source_remove(self.timer)
        return round(self.longest, 3)


def preview(path):
    app = program("kite-preview").make_app()
    app.register(None)
    win = app.new_window([str(path)])
    until(lambda: win.kind is not None and (win.kind == "pdf" or win.base is not None))
    return app, win


def body_picture(files):
    _app, win = preview(files["a"])
    win.push_image(steps=(("rotate", 90),))
    until(lambda: win.base_full and win.dirty())
    out, shown = {}, time.monotonic()
    until(lambda: time.monotonic() - shown > 0.8)           # the turned picture is drawn
    beat = Beat()
    win.save()
    out["at once"] = win.writing is not None and win.dirty()
    win.save()                                              # a second Ctrl+S: once is enough
    out["once"] = win.writing == []
    until(lambda: win.writing is None)
    out["hold-up"] = beat.end()
    out["saved"], out["clean"], out["date kept"] = size(files["a"]), not win.dirty(), has_exif(files["a"])
    win.push_image(steps=(("rotate", 180),))
    win.save()
    win.push_image(steps=win.img_hist.state[0] + (("flip", "h"),))      # work goes on meanwhile
    until(lambda: win.writing is None)
    out["still to save"] = win.dirty() and size(files["a"]) == [W, H]
    win.push_image(steps=(("rotate", 90),))
    out["left"] = [n for n in os.listdir(os.path.dirname(files["a"])) if n.startswith(".kite")]
    # closed in the middle: the file is whole and the window goes after it
    win.save()
    assert win.writing is not None
    refused = win._delete_event()
    out["waits"] = refused and not win.gone
    until(lambda: win.gone)
    out["whole"] = size(files["a"])
    return out


def body_drawing(files):
    """A photo that is drawn again (a pen's stroke, a word over it, a selection) is not made smaller again."""
    import cairo
    _app, win = preview(files["a"])
    view, ready = win.image_view, []
    win.ensure_full(lambda: (win.refresh_image(), ready.append(1)))
    until(lambda: ready)
    room = view.get_allocation()

    def draw():
        view._draw(view, cairo.Context(cairo.ImageSurface(cairo.FORMAT_RGB24, room.width, room.height)))
        return view._shown
    out = {"kept": draw() is draw()}
    view.set_zoom(0.6)
    one = draw()
    view.ox -= 20
    out["kept while it is moved"] = draw() is one
    out["not all of it"] = one[3].get_width() * one[3].get_height() < 3 * room.width * room.height
    view.set_zoom(2)
    out["none"] = draw() is None
    return out


def body_thumbnails(files):
    """The side column's pictures: their size in units whatever the screen's scale, and not all of a large folder kept."""
    import cairo
    folder = os.path.dirname(files["a"]) + "/many"
    os.makedirs(folder)
    cairo.ImageSurface(cairo.FORMAT_RGB24, 600, 400).write_to_png(folder + "/p000.png")
    for n in range(1, 60):
        os.link(folder + "/p000.png", folder + "/p%03d.png" % n)
    _app, win = preview(folder + "/p000.png")
    side = win.sidebar
    win.show_sidebar(True)
    until(lambda: 0 in side.have)
    out = {"units": [
        (lambda t: [round(t.get_width() / t.get_device_scale()[0]), round(t.get_height() / t.get_device_scale()[1]), t.get_width()])(
            win.renderer._do(("image-thumb", "k", folder + "/p000.png", scale))) for scale in (1.0, 2.0)]}
    source = {"path": files["pdf"], "gen": 0, "password": None, "form": None, "sizes": [test_print.A4]}
    out["pdf"] = [(lambda t: [round(t.get_height() / t.get_device_scale()[1]), t.get_height()])(
        win.renderer._do(("pdf-thumb", "k", source, 0, 0, scale, {}))) for scale in (1.0, 2.0)]
    most = 10
    preview_globals(win)["THUMB_CACHE"] = most
    for n in range(60):
        side.take(("image-thumb", side.keys[n], side.keys[n], 1.0), win.renderer._do(("image-thumb", "k", side.keys[n], 1.0)))
    out["kept"] = len(side.have)
    out["seen"] = len(range(side.visible()[0], side.visible()[1] + 1))
    return out


def preview_globals(win):
    return type(win).__init__.__globals__


def body_answers(files):
    """What the question "Save the changes?" leads to."""
    app, win = preview(files["a"])
    asked = []
    win.push_image(steps=(("rotate", 90),))
    until(lambda: win.base_full and win.dirty())
    win.ask_save = lambda: asked.append("cancel") or "cancel"
    out = {"cancel": win._delete_event() and not win.gone}
    win.ask_save = lambda: asked.append("save") or "save"
    win.show_image(0) if not win.files else None
    went = []
    win.guard(lambda: went.append(size(files["a"])))
    out["not before it is written"] = went == []
    until(lambda: went)
    out["went"] = went
    # it cannot be written: nothing goes on, nothing is lost
    import kiteui
    said = []
    kiteui.message = lambda _w, title, *_a, **_k: said.append(title)
    replace = os.replace

    def refused(*_a, **_k):                     # (a read-only file would not do: root writes that)
        raise PermissionError(13, "refused")
    os.replace = refused
    win.push_image(steps=win.img_hist.state[0] + (("rotate", 90),))
    win._delete_event()
    until(lambda: win.writing is None)
    out["failed"] = [len(said), win.gone, win.dirty()]
    os.replace = replace
    win.ask_save = lambda: "discard"
    win._delete_event()
    until(lambda: win.gone)
    out["discard"] = size(files["a"])
    return out


def body_copy(files):
    from gi.repository import Gdk, Gtk
    _app, win = preview(files["a"])
    beat = Beat()
    said, say = [], win.say
    win.say = lambda text, stay=False: said.append(text)
    win.copy()
    until(lambda: said)
    win.say = say
    if shutil.which("wl-copy"):
        got = []
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).request_targets(lambda _c, atoms, *_n: got.append([a.name() for a in atoms or []]))
        until(lambda: got)
    out = {"hold-up": beat.end(), "said": said, "kinds": got[0] if shutil.which("wl-copy") else ["image/png"]}
    win.export(files["b"], "png", 90)
    until(lambda: win.writing is None)
    out["export"] = size(files["b"])
    return out


def body_pdf(files):
    _app, win = preview(files["pdf"])
    win.rotate_pages(90, [1])
    win.save()
    assert win.writing is not None
    win.rotate_pages(90, [0])                               # work goes on meanwhile (until 27 December 2026 it was refused)
    until(lambda: win.writing is None)
    out = {"dirty": win.dirty(), "pages": [p[:2] for p in test_print.read(files["pdf"])]}
    win.save()
    until(lambda: win.writing is None)
    out.update(then=[p[:2] for p in test_print.read(files["pdf"])], clean=not win.dirty())
    win.undo()                                              # and what is saved can be taken back
    win.undo()
    win.save()
    until(lambda: win.writing is None)
    out["back"] = [p[:2] for p in test_print.read(files["pdf"])]
    return out


def body_paint(files):
    from gi.repository import Gdk, Gtk  # noqa: F401
    app = program("kite-paint").make_app()
    app.register(None)
    win = app.window(reuse=False)
    win.show_all()
    win.open_path(files["a"])
    until(lambda: win.canvas.width == W)
    opened = time.monotonic()
    until(lambda: time.monotonic() - opened > 0.8)
    beat = Beat()
    win.canvas.select_all()
    win.copy()
    pending = win.copying is not None
    pasted = []
    win.paste_surface = lambda surface: pasted.append((surface.get_width(), surface.get_height()))
    win.paste()                                             # at once: what was just copied
    until(lambda: win.copying is None)
    out = {"pending": pending, "pasted": pasted, "hold-up": beat.end()}
    beat = Beat()
    win.canvas.commit_pending()
    win._write(files["b"], "png")
    until(lambda: not win.saving)
    out.update(saved=size(files["b"]), saving=beat.end())
    win._write(files["a"], "jpeg")
    until(lambda: not win.saving)
    out["date kept"] = has_exif(files["a"])
    return out


def body_paint_closed(files):
    """Closed while it saves: it closes when that is done, and asks when something was drawn meanwhile."""
    from kitepaint import dialogs, raster
    app = program("kite-paint").make_app()
    app.register(None)
    asked, out = [], {}
    dialogs.ask_save = lambda _w, name: asked.append(name) or "discard"
    for drawn in (True, False):
        win = app.window(reuse=False)
        win.show_all()
        win.open_path(files["a"])
        until(lambda: win.canvas.width == W)
        gone = []
        win.connect("destroy", lambda *_: gone.append(1))
        win._write(files["a"], "jpeg")
        win.close()
        until(lambda: win.close_after_save)
        if drawn:
            win.canvas._step("Clear", lambda before: raster.fill_region(win.canvas.surface, raster.Region((0, 0, 50, 50)), "#FF0000", before))
        until(lambda: gone)
        out["drawn" if drawn else "same"] = [len(asked), len(gone)]
    return out


def body_screenshot(files):
    app = program("kite-screenshot-app").make_app()
    app.register(None)
    app.activate()
    win = app.get_windows()[0]
    from kiteapps import shots
    shots.pictures_dir = lambda: os.path.dirname(files["a"]) + "/shots"
    here = lambda: sorted(os.listdir(shots.pictures_dir())) if os.path.isdir(shots.pictures_dir()) else []    # noqa: E731
    from gi.repository import GdkPixbuf
    taken = files["a"] + ".tmp"
    shutil.copyfile(files["a"], taken)
    win._taken((taken, GdkPixbuf.Pixbuf.new_from_file_at_scale(taken, 100, 100, True), (None, W, H)))
    opened = []
    win.save()
    at_once = here()
    win.save(then=opened.append)                            # "Open in Preview" a moment later: the same file
    out = {"waits": not win.may_close() and not win.closed, "at once": at_once}
    until(lambda: win.closed)
    out.update(files=len(here()), same=opened == [os.path.join(shots.pictures_dir(), n) for n in here()],
               whole=os.path.getsize(opened[0]) == os.path.getsize(files["a"]), gone=not os.path.exists(taken))
    return out


def body_another(files):
    """Save, "Save as…", and another picture is taken while the first is still being written: nothing is dropped."""
    app = program("kite-screenshot-app").make_app()
    app.register(None)
    app.activate()
    win = app.get_windows()[0]
    from kiteapps import shots
    folder = os.path.dirname(files["a"]) + "/shots2"
    shots.pictures_dir = lambda: folder
    from gi.repository import GdkPixbuf

    def take(name):
        taken = "%s.%s" % (files["a"], name)
        shutil.copyfile(files["a"], taken)
        with open(taken, "ab") as f:
            f.write(name.encode())                          # (which one it is)
        win._taken((taken, GdkPixbuf.Pixbuf.new_from_file_at_scale(files["a"], 100, 100, True), (None, W, H)))

    def which(path):
        with open(path, "rb") as f:
            f.seek(-3, 2)
            return f.read().decode()
    target = os.path.dirname(files["a"]) + "/as.png"
    take("one")
    win.save()
    win.save(target=target)
    take("two")
    win.save()
    until(lambda: os.path.isdir(folder) and len(os.listdir(folder)) == 2 and win.saving is None)
    out = {"as": which(target) if os.path.exists(target) else None,
           "own names": sorted(which(os.path.join(folder, n)) for n in os.listdir(folder)), "shown": win.saved_path is not None}
    win.destroy()
    return out


def check(name, got):
    print(name, got)
    if name == "picture":
        assert got["at once"] and got["once"] and got["clean"] and got["date kept"] and got["saved"] == [H, W] and got["still to save"] and got["left"] == [], got
        assert got["waits"] and got["whole"] == [H, W] and got["hold-up"] < 0.3, got
    elif name == "drawing":
        assert set(got.values()) == {True}, got
    elif name == "thumbnails":
        assert [u[0] for u in got["units"]] == [104, 104] and [u[2] for u in got["units"]] == [104, 208] and got["pdf"] == [[136, 136], [136, 272]], got
        assert got["kept"] <= 10 + got["seen"], got
    elif name == "answers":
        assert got["cancel"] and got["not before it is written"] and got["went"] == [[H, W]], got
        assert got["failed"] == [1, False, True] and got["discard"] == [H, W], got
    elif name == "copy":
        assert "image/png" in got["kinds"] and got["said"] == ["Picture copied"] and got["export"] == [W, H] and got["hold-up"] < 0.3, got
    elif name == "pdf":
        lies = {k: [p[0] > p[1] for p in got[k]] for k in ("pages", "then", "back")}
        assert got["dirty"] and got["clean"] and lies == {"pages": [False, True, False], "then": [True, True, False], "back": [False] * 3}, got
    elif name == "screenshot":
        assert got["at once"] == [] and got["files"] == 1 and got["waits"] and got["same"] and got["whole"] and got["gone"], got
    elif name == "another":
        assert got == {"as": "one", "own names": ["one", "two"], "shown": True}, got
    elif name == "paint_closed":
        assert got == {"drawn": [1, 1], "same": [1, 1]}, got
    elif name == "paint":
        assert got["pending"] and [tuple(p) for p in got["pasted"]] == [(W, H)] and got["hold-up"] < 0.6, got
        assert got["saved"] == [W, H] and got["saving"] < 0.4 and got["date kept"], got


def made(folder):
    os.makedirs(folder, exist_ok=True)
    files = {"a": os.path.join(folder, "a.jpg"), "b": os.path.join(folder, "b.png"), "pdf": os.path.join(folder, "c.pdf")}
    photo(files["a"])
    test_print.make_pdf(files["pdf"], [test_print.A4] * 3)
    return files


def run_one(name, tmp_path):
    files = made(str(tmp_path / "files"))
    check(name, test_print.in_a_window(name, tmp_path, here=__file__, **files))


def test_a_photo_is_saved_aside(tmp_path):
    run_one("picture", tmp_path)


def test_a_photo_is_made_smaller_once(tmp_path):
    run_one("drawing", tmp_path)


def test_thumbnails(tmp_path):
    run_one("thumbnails", tmp_path)


def test_save_the_changes(tmp_path):
    run_one("answers", tmp_path)


def test_a_photo_is_copied_and_exported_aside(tmp_path):
    run_one("copy", tmp_path)


def test_a_pdf_is_saved_aside(tmp_path):
    run_one("pdf", tmp_path)


def test_a_screenshot_is_saved_aside(tmp_path):
    run_one("screenshot", tmp_path)


def test_no_save_is_dropped_when_another_picture_is_taken(tmp_path):
    run_one("another", tmp_path)


def test_paint_copies_aside(tmp_path):
    run_one("paint", tmp_path)


def test_paint_closed_while_it_saves(tmp_path):
    run_one("paint_closed", tmp_path)


if __name__ == "__main__":
    if len(sys.argv) == 4:
        test_print.answer(globals()["body_" + sys.argv[1]], sys.argv[2], sys.argv[3])
    import tempfile
    for one in [n[5:] for n in sorted(globals()) if n.startswith("body_")] if sys.argv[1] == "all" else sys.argv[1:]:
        pid = os.fork()                                     # each app in a program of its own
        if not pid:
            try:
                check(one, json.loads(json.dumps(globals()["body_" + one](made(tempfile.mkdtemp())))))
                print("ok", one, flush=True)
            except BaseException:                           # noqa: BLE001
                import traceback
                traceback.print_exc()
            sys.stdout.flush()
            os._exit(0)
        os.waitpid(pid, 0)
