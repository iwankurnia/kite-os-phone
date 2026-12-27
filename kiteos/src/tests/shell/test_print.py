"""Printing (ui/kiteprint.py) from Preview, Text Editor and Notes, into a PDF file that Poppler reads again: how many
pages, their size and direction, the words, nothing cut off. No printer is touched. kiteprint alone needs no screen;
the apps' windows run in a compositor without one (cage), where there is one."""
import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys

try:
    import pytest
except ImportError:                            # in a desk
    from unittest import mock
    pytest = mock.MagicMock()
    pytest.importorskip = importlib.import_module

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
LIB = os.path.join(REPO, "packages/kite-shell/usr/lib/kite")
SHARE = os.path.join(REPO, "packages/kite-shell/usr/share/kite")
NOTES = os.path.join(REPO, "packages/kite-notes/usr/lib/kite/notes")
sys.path[:0] = [os.path.join(LIB, "ui"), os.path.join(LIB, "apps")]

A4 = (595.28, 841.89)
A3 = (841.89, 1190.55)
LETTER = (612.0, 792.0)


def poppler():
    gi = pytest.importorskip("gi")
    try:
        gi.require_version("Poppler", "0.18")
        from gi.repository import Poppler
    except (ValueError, ImportError):
        pytest.skip("no Poppler")
    return Poppler


def read(path):
    """[(width, height, text)] of a PDF."""
    doc = poppler().Document.new_from_file("file://" + str(path), None)
    pages = [doc.get_page(i) for i in range(doc.get_n_pages())]
    return [(round(p.get_size()[0]), round(p.get_size()[1]), p.get_text()) for p in pages]


def ink(path, n=0, dpi=36):
    """(left, top, right, bottom) of what is not white on page N, in points."""
    import cairo
    page = poppler().Document.new_from_file("file://" + str(path), None).get_page(n)
    w, h = (int(v * dpi / 72) for v in page.get_size())
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, w, h)
    cr = cairo.Context(surface)
    cr.set_source_rgb(1, 1, 1)
    cr.paint()
    cr.scale(dpi / 72, dpi / 72)
    page.render(cr)
    surface.flush()
    data, stride = bytes(surface.get_data()), surface.get_stride()
    rows = [y for y in range(h) if any(b < 0xf0 for x in range(w) for b in data[y * stride + x * 4:y * stride + x * 4 + 3])]
    cols = [x for x in range(w) if any(b < 0xf0 for y in range(h) for b in data[y * stride + x * 4:y * stride + x * 4 + 3])]
    assert rows, "nothing on the page"
    return tuple(round(v * 72 / dpi) for v in (cols[0], rows[0], cols[-1] + 1, rows[-1] + 1))


# ------------------------------------------------------------ the paper --
def test_a_page_as_large_as_the_paper_keeps_its_size():
    import kiteprint
    margins = (18, 18, 40, 18)
    assert kiteprint.place(595.32, 841.92, A4, margins)[0] == 1.0
    scale, x, y = kiteprint.place(300, 400, A4, margins)              # smaller: in the middle, not blown up
    assert scale == 1.0 and round(x) == 148 and round(y) == 221
    scale, x, y = kiteprint.place(*A3, A4, margins)                   # larger: inside what the printer reaches
    assert scale < 0.71 and x >= 18 - 1e-6 and y >= 18 - 1e-6
    assert x + A3[0] * scale <= A4[0] - 18 + 1e-6 and y + A3[1] * scale <= A4[1] - 40 + 1e-6
    assert kiteprint.place(*LETTER, A4, margins)[0] < 1               # wider than A4
    assert kiteprint.place(300, 400, A4, margins, "fit")[0] > 1.5 and kiteprint.place(*A3, A4, margins, "real")[0] == 1.0


def test_which_way_the_paper_goes():
    import kiteprint
    assert kiteprint.lies_across(800, 600, A4) and not kiteprint.lies_across(600, 800, A4)
    assert not kiteprint.lies_across(500, 500, A4) and not kiteprint.lies_across(90, 40, (180, 80))      # a label


def printed(sizes, draw, path, **more):
    from gi.repository import GLib
    import kiteprint
    loop, got, beats = GLib.MainLoop(), [], [0]

    def beat():
        beats[0] += 1
        return True
    GLib.timeout_add(20, beat)
    kiteprint.pages(None, "x", sizes, draw, export=str(path), ended=lambda e: (got.append(e), loop.quit()), **more)
    GLib.timeout_add_seconds(50, loop.quit)
    if not got:
        loop.run()
    assert got, "it never ended"
    return got[0], beats[0]


def test_every_page_its_own_way_and_whole(tmp_path):
    sizes = [A4, (A4[1], A4[0]), A3, (200, 100)]

    def draw(cr, n, _chosen):
        cr.rectangle(2, 2, sizes[n][0] - 4, sizes[n][1] - 4)
        cr.stroke()
        cr.set_font_size(20)
        cr.move_to(20, 40)
        cr.show_text("page %d" % (n + 1))
    error, _beats = printed(sizes, draw, tmp_path / "a.pdf")
    assert error is None
    got = read(tmp_path / "a.pdf")
    assert [p[2].strip() for p in got] == ["page 1", "page 2", "page 3", "page 4"]
    assert [p[0] > p[1] for p in got] == [False, True, False, True]
    left, top, right, bottom = ink(tmp_path / "a.pdf", 0)
    assert left <= 4 and top <= 4 and right >= got[0][0] - 5 and bottom >= got[0][1] - 5      # real size: edge to edge
    left, top, right, bottom = ink(tmp_path / "a.pdf", 2)
    assert left >= 14 and right <= got[2][0] - 14 and bottom <= got[2][1] - 14                # A3: within the margins


def test_a_page_that_cannot_be_drawn_ends_it_with_the_reason(tmp_path):
    import kiteprint

    def draw(_cr, n, _chosen):
        if n == 1:
            raise RuntimeError("The stick was taken out")
    error, _beats = printed([A4] * 5, draw, tmp_path / "a.pdf")
    assert kiteprint.words(error) == "The stick was taken out"
    assert "memory" in kiteprint.words(MemoryError())


def test_many_slow_pages_leave_the_window_alone(tmp_path):
    import time
    error, beats = printed([A4] * 6, lambda _cr, _n, _chosen: time.sleep(0.15), tmp_path / "a.pdf")
    assert error is None and beats > 25, beats                        # 0.9 s of drawing: the main loop went on


# ------------------------------------------------------------ the apps --
def in_a_window(body, tmp_path, here=__file__, **files):
    """Run the function BODY of this file (or of HERE) in a compositor of its own; what it returns."""
    if not (shutil.which("cage") and shutil.which("dbus-run-session")):
        pytest.skip("no compositor to run a window in")
    run = tmp_path / "run"
    run.mkdir(mode=0o700)
    out = tmp_path / "answer.json"
    env = {k: v for k, v in os.environ.items() if k not in ("WAYLAND_DISPLAY", "DISPLAY", "DBUS_SESSION_BUS_ADDRESS")}
    env.update(XDG_RUNTIME_DIR=str(run), HOME=str(tmp_path), XDG_CONFIG_HOME=str(tmp_path / "config"),
               XDG_CACHE_HOME=str(tmp_path / "cache"), WLR_BACKENDS="headless", WLR_RENDERER="pixman", GSETTINGS_BACKEND="memory",
               KITE_UI_DIR=os.path.join(LIB, "ui"), KITE_APPS_CSS=os.path.join(SHARE, "apps/apps.css"),
               KITE_PREVIEW_CSS=os.path.join(SHARE, "apps/preview.css"), KITE_UI_SHARE=os.path.join(SHARE, "ui"),
               KITE_UI_CSS=os.path.join(SHARE, "ui/kite-ui.css"), KITE_TEXT_STYLES=os.path.join(SHARE, "apps/styles"),
               PYTHONPATH=os.pathsep.join([os.path.join(LIB, "ui"), os.path.join(LIB, "apps"), NOTES, env.get("PYTHONPATH", "")]))
    r = subprocess.run(["timeout", "50", "dbus-run-session", "--", "cage", "--", sys.executable, os.path.abspath(here), body,
                        str(out), json.dumps({k: str(v) for k, v in files.items()})], env=env, capture_output=True, text=True)
    if not out.exists():
        if "Unable to create the wlroots backend" in r.stderr:
            pytest.skip("the compositor does not start here")
        raise AssertionError((r.stdout + r.stderr)[-4000:])
    answer = json.loads(out.read_text())
    assert not isinstance(answer, str), answer
    return answer


def program(name, folder=os.path.join(LIB, "apps")):
    path = os.path.join(folder, name)
    loader = importlib.machinery.SourceFileLoader(name.replace("-", "_"), path)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    sys.dont_write_bytecode = True
    loader.exec_module(module)
    return module


def until(test, seconds=20):
    import time
    from gi.repository import GLib
    end = time.monotonic() + seconds
    while not test():
        assert time.monotonic() < end, "waited in vain"
        GLib.MainContext.default().iteration(False) or time.sleep(0.005)


def print_and_wait(start, target):
    """START(export, ended); [the error's words or None, the seconds the longest hold of the main loop took]."""
    import time
    from gi.repository import GLib
    got, last, longest = [], [time.monotonic()], [0.0]

    def beat():
        now = time.monotonic()
        longest[0], last[0] = max(longest[0], now - last[0]), now
        return True
    timer = GLib.timeout_add(5, beat, priority=GLib.PRIORITY_DEFAULT)
    start(target, got.append)
    until(lambda: got, 40)
    GLib.source_remove(timer)
    return [str(got[0]) if got[0] is not None else None, longest[0]]


def make_pdf(path, sizes, words="page"):
    import cairo
    surface = cairo.PDFSurface(str(path), *sizes[0])
    cr = cairo.Context(surface)
    for n, (w, h) in enumerate(sizes):
        surface.set_size(w, h)
        cr.rectangle(3, 3, w - 6, h - 6)
        cr.stroke()
        cr.set_font_size(18)
        cr.move_to(40, 60)
        cr.show_text("%s %d" % (words, n + 1))
        cr.show_page()
    surface.finish()


def body_preview(files):
    app = program("kite-preview").make_app()
    app.register(None)
    win = app.new_window([files["pdf"]])
    until(lambda: win.kind == "pdf")
    win.rotate_pages(90, [1])
    win.push_pdf(annots=[(0, 0, ("highlight", "#ffd54f", ((40, 100, 200, 30),), ""))])
    pdf = print_and_wait(win.print_document, files["pdf_out"])
    other = app.new_window([files["picture"]])
    until(lambda: other.kind == "image" and other.base is not None)
    other.rotate(90)
    until(other.image_edited)
    picture = print_and_wait(other.print_document, files["picture_out"])
    return {"pdf": pdf, "picture": picture, "menu": menu_words(other)}


def menu_words(win):
    from gi.repository import Gtk
    win._fill_more()
    found = []

    def walk(widget):
        if isinstance(widget, Gtk.Label):
            found.append(widget.get_text())
        if isinstance(widget, Gtk.Container):
            widget.forall(walk)
    walk(win.more_pop)
    return found


def test_preview_prints_a_pdf_and_a_picture(tmp_path):
    poppler()
    from gi.repository import GdkPixbuf
    make_pdf(tmp_path / "in.pdf", [A4, A4, A3, (841.89, 595.28)])
    pb = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 3000, 2000)
    pb.fill(0x1050a0ff)
    pb.savev(str(tmp_path / "in.png"), "png", [], [])
    got = in_a_window("preview", tmp_path, pdf=tmp_path / "in.pdf", picture=tmp_path / "in.png",
                      pdf_out=tmp_path / "out.pdf", picture_out=tmp_path / "out2.pdf")
    assert got["pdf"][0] is None and got["picture"][0] is None
    assert "Print…" in got["menu"] and "Ctrl+P" in got["menu"]
    pages = read(tmp_path / "out.pdf")
    assert [p[2].strip() for p in pages] == ["page 1", "page 2", "page 3", "page 4"]
    assert [p[0] > p[1] for p in pages] == [False, True, False, True]            # the second was turned
    left, top, right, bottom = ink(tmp_path / "out.pdf", 0)
    assert left <= 6 and right >= pages[0][0] - 7 and bottom >= pages[0][1] - 7   # its real size
    # the picture was turned: it stands, as large as the paper lets it, and is not cut
    (w, h, _text), = read(tmp_path / "out2.pdf")
    left, top, right, bottom = ink(tmp_path / "out2.pdf")
    assert w < h and right - left > w * 0.85 and abs((bottom - top) / (right - left) - 1.5) < 0.03
    assert os.path.getsize(tmp_path / "out2.pdf") < 3000000


def body_locked(files):
    app = program("kite-preview").make_app()
    app.register(None)
    win = app.new_window([])
    win.open_pdf(files["pdf"], "secret")
    until(lambda: win.kind == "pdf")
    return {"pdf": print_and_wait(win.print_document, files["out"])}


@pytest.mark.skipif(shutil.which("qpdf") is None, reason="no qpdf")
def test_a_pdf_with_a_password_that_is_open_prints(tmp_path):
    poppler()
    make_pdf(tmp_path / "plain.pdf", [A4])
    subprocess.run(["qpdf", "--encrypt", "secret", "owner", "256", "--print=none", "--", str(tmp_path / "plain.pdf"),
                    str(tmp_path / "locked.pdf")], check=True)
    got = in_a_window("locked", tmp_path, pdf=tmp_path / "locked.pdf", out=tmp_path / "out.pdf")
    assert got["pdf"][0] is None and read(tmp_path / "out.pdf")[0][2].strip() == "page 1"


def body_text(files):
    from gi.repository import GLib
    app, out = program("kite-text").make_app(), {}

    def go():
        try:
            win = app.get_windows()[0]
            for name in ("words", "code", "one"):
                doc = win.open_path(files[name])
                until(lambda: not doc.loading and doc.buffer.get_char_count() > 0)
                win.select_doc(doc)
                out[name] = print_and_wait(win.print_text, files[name + "_out"])
        except BaseException as e:              # noqa: BLE001 - the test says it
            out["error"] = [repr(e)]
        app.quit()
        return False
    GLib.timeout_add(300, go)
    app.run(["kite-text"])
    return out


def test_text_editor_prints(tmp_path):
    poppler()
    lines = ["line %d of the letter" % n for n in range(1, 201)]
    lines[9] = "start " + "word " * 400 + "finish"
    lines[19] = "a\tb"
    (tmp_path / "100% sure.txt").write_text("\n".join(lines) + "\n\n\n")
    (tmp_path / "a.py").write_text("def one():\n    return 'two'  # three\n" * 20)
    (tmp_path / "one.json").write_text("[" + ",".join("%07d" % n for n in range(20000)) + "]")
    got = in_a_window("text", tmp_path, words=tmp_path / "100% sure.txt", words_out=tmp_path / "w.pdf", code=tmp_path / "a.py",
                      code_out=tmp_path / "c.pdf", one=tmp_path / "one.json", one_out=tmp_path / "o.pdf")
    assert [v[0] for v in got.values()] == [None, None, None]
    pages = read(tmp_path / "w.pdf")
    assert 3 <= len(pages) <= 6
    for n, (_w, _h, text) in enumerate(pages, 1):
        assert "100% sure.txt" in text and "%d/%d" % (n, len(pages)) in text.replace(" ", "")
    everything = " ".join(p[2] for p in pages)
    assert all("line %d of the letter" % n in everything for n in range(1, 201) if n not in (10, 20))
    assert everything.count("word") == 400 and "finish" in everything               # the long line went on below
    for n in range(len(pages)):                                                     # nothing over the edge
        left, top, right, bottom = ink(tmp_path / "w.pdf", n)
        assert left >= 26 and right <= pages[n][0] - 26 and top >= 26 and bottom <= pages[n][1] - 26
    pages = read(tmp_path / "o.pdf")
    packed = "".join("".join(p[2].split()).replace("one.json%d/%d" % (n, len(pages)), "", 1) for n, p in enumerate(pages, 1))
    assert all("%07d" % n in packed for n in range(20000)) and "0019999]" in packed


def test_notes_print_at_their_real_size(tmp_path):
    """The pages as render draws them, from a copy taken when each one's turn comes. No screen."""
    poppler()
    sys.path.insert(0, NOTES)
    from gi.repository import GLib
    from kitenotes import model, printing
    nb = model.create(str(tmp_path / "notes"), "Maths: week 1/2", paper={"size": "A5", "pattern": "grid", "colour": "#fff8e1"})
    for _ in range(2):
        nb.add_page(after=nb.page_ids[-1])
    for n, pid in enumerate(nb.page_ids, 1):
        nb.page(pid)["items"].append({"id": "t%d" % n, "type": "text", "x": 3000, "y": 3000, "w": 10000, "text": "Sheet %d" % n,
                                      "size": 120, "bold": False, "colour": "#000000", "t": 1})

    def go(pages, name):
        loop, got = GLib.MainLoop(), []
        printing.print_pages(None, nb, pages, target=str(tmp_path / name), ended=lambda e: (got.append(e), loop.quit()))
        GLib.timeout_add_seconds(20, loop.quit)
        if not got:
            loop.run()
        assert got == [None]
        return read(tmp_path / name)
    got = go(nb.page_ids, "all.pdf")
    assert [p[2].strip() for p in got] == ["Sheet 1", "Sheet 2", "Sheet 3"]
    left, top, right, bottom = ink(tmp_path / "all.pdf")          # the squares: A5 in the middle of the paper, 148 x 210 mm
    assert abs((right - left) - 420) < 16 and abs((bottom - top) - 595) < 16 and abs((left + right) / 2 - got[0][0] / 2) < 8
    assert [p[2].strip() for p in go([nb.page_ids[1]], "one.pdf")] == ["Sheet 2"]


def test_a_line_without_an_end_and_a_long_name():
    from kiteapps import textio
    assert textio.for_paper("a\nb\n\n") == "a\nb"
    long = "x" * 20000 + "\nshort"
    assert textio.for_paper(long).replace("\n", "") == long.replace("\n", "")
    assert max(map(len, textio.for_paper(long).split("\n"))) == textio.PRINT_LINE
    assert textio.for_paper("ab " * 9000).startswith("ab ") and textio.for_paper("ab " * 9000).split("\n")[1].startswith("ab")
    assert textio.paper_title("50%.txt") == "50%%.txt" and len(textio.paper_title("n" * 300)) == 70


def body_cancel(files):
    """The notification that it is being printed, and its Cancel, while a page is on the drawing thread."""
    import time
    from gi.repository import Gio, GLib, Gtk
    import kiteprint
    import kiteui
    kiteui.init("kite-print-test")
    drawn, got, notes, plain = [], [], {}, Gtk.PrintOperation

    class App(Gio.SimpleActionGroup):           # what an application does with them
        def send_notification(self, name, note):
            notes[name] = note

        def withdraw_notification(self, name):
            notes.pop(name)
    app = App()

    class Watched(plain):                       # as after the dialog, which an export does not have
        def __init__(self):
            super().__init__()
            kiteprint._Progress(self, app, "Long report")
    Gtk.PrintOperation = Watched

    def draw(_cr, n, _chosen):
        time.sleep(0.2)
        drawn.append(n)
    names = []

    def cancel():
        names.extend(notes)
        app.activate_action("print-cancel", GLib.Variant("s", names[0]))
        return False
    GLib.timeout_add(2700, cancel)
    kiteprint.pages(None, "x", [A4] * 200, draw, export=files["out"], ended=got.append)
    until(lambda: got, 10)
    pages = len(drawn)
    time.sleep(0.6)
    return {"error": repr(got[0]), "pages": pages, "after": len(drawn) - pages, "said": len(names), "left": len(notes)}


def test_a_long_print_can_be_stopped(tmp_path):
    got = in_a_window("cancel", tmp_path, out=tmp_path / "x.pdf")
    assert got["error"] == "None" and 5 <= got["pages"] < 25 and got["after"] == 0 and (got["said"], got["left"]) == (1, 0), got


def test_the_closing_words_name_the_file():
    from gi.repository import GLib, Gtk
    import kiteprint

    def words(printer, uri):
        settings = Gtk.PrintSettings()
        settings.set_printer(printer)
        if uri:
            settings.set("output-uri", uri)
        return kiteprint._sent(type("Op", (), {"get_print_settings": lambda _self: settings})())
    to_file = GLib.dgettext("gtk30", "Print to File")
    assert words(to_file, "file:///home/u/Documents/my%20log%20(printed).pdf") == "“my log (printed).pdf” is in Documents"
    assert words(to_file, None) == "Printed to a file"
    assert words("Office", "file:///home/u/x.pdf") == "Sent to the printer"


def test_the_preview_is_not_called_like_its_document():
    import kiteprint
    assert kiteprint.preview_name("Report.odt") == "Report (print preview).pdf"
    assert kiteprint.preview_name("a/b.pdf") == "a-b (print preview).pdf" and kiteprint.preview_name("...") == "Pages (print preview).pdf"
    assert len(kiteprint.preview_name("\U0001f600" * 200).encode()) <= 255


def test_nothing_of_one_document_is_kept_for_the_next():
    import kiteprint
    assert set(kiteprint.ONCE) >= {"n-copies", "page-ranges", "print-pages"}


def body_dates(files):
    """For test_clock_format.py: the list in Files when the clock is changed."""
    from gi.repository import Gio, Gtk
    from kiteapps import common
    common.use_toolkit()
    import kiteui
    kiteui.init("kite-files", extra_css=common.APPS_CSS)
    from kitefiles import view
    settings = Gio.Settings.new("org.gnome.desktop.interface")
    settings.set_string("clock-format", "24h")
    shown = view.FolderView("details")
    window = Gtk.Window()
    window.add(shown)
    window.show_all()
    shown.load(files["folder"])
    until(lambda: len(shown.rows) == 1 and shown.store.get_iter_first() is not None)

    def date():
        return shown.store.get_value(shown.store.get_iter_first(), 7)
    before = date()
    settings.set_string("clock-format", "12h")
    until(lambda: date() != before)
    window.destroy()
    return [before, date() if shown.store.get_iter_first() else ""]


def body_again(files):
    """The dialog's Preview button, pressed as a person does."""
    from gi.repository import Gio, Gtk
    import kiteprint
    seen, ended = [], []
    kiteprint.Gio = type("Gio", (), {k: getattr(Gio, k) for k in ("File", "Notification", "ThemedIcon", "SimpleAction")})
    kiteprint.Gio.DesktopAppInfo = type("App", (), {"new": staticmethod(lambda _n: type("Viewer", (), {
        "launch": lambda _s, uris, _c: seen.append(uris[0].get_basename())})())})
    window = Gtk.Window()
    window.show_all()

    def dialog():
        return next((w for w in Gtk.Window.list_toplevels() if w.get_visible() and "PrintUnixDialog" in type(w).__name__), None)

    def inside(widget, kind):
        found = [widget] if isinstance(widget, kind) else []
        for child in widget.get_children() if isinstance(widget, Gtk.Container) else []:
            found += inside(child, kind)
        return found
    kiteprint.pages(window, "Report", [(300, 400)] * 3, lambda cr, n, _c: cr.paint(), ended=ended.append)
    until(dialog)
    first = dialog()
    names = [t.get_column(0).get_button().get_accessible().get_name() for t in inside(first, Gtk.TreeView) if t.get_n_columns() > 1]
    until(lambda: first.get_widget_for_response(Gtk.ResponseType.APPLY).get_sensitive())
    copies = next(b for b in inside(first, Gtk.SpinButton) if b.get_sensitive())
    copies.set_value(3)
    next(b for b in inside(first, Gtk.RadioButton) if b.get_label() == "As large as the paper").set_active(True)
    first.response(Gtk.ResponseType.APPLY)
    until(lambda: seen and dialog() is not None and dialog() is not first)
    second = dialog()
    until(lambda: second.get_widget_for_response(Gtk.ResponseType.APPLY).get_sensitive())
    out = {"names": names, "seen": seen, "copies": [b.get_value() for b in inside(second, Gtk.SpinButton)][:1], "ended early": len(ended),
           "size": [b.get_label() for b in inside(second, Gtk.RadioButton) if b.get_active() and "paper" in b.get_label()]}
    second.response(Gtk.ResponseType.CANCEL)
    until(lambda: ended)
    out["ended"] = ended
    return out


def test_the_dialog_comes_back_after_its_preview(tmp_path):
    got = in_a_window("again", tmp_path)
    assert got == {"names": ["Printer\u2019s picture"], "seen": ["Report (print preview).pdf"], "copies": [3], "ended early": 0,
                   "size": ["As large as the paper"], "ended": [None]}


def answer(body, out, files):
    """In the window's program: BODY(files), written to OUT for in_a_window()."""
    try:
        result = body(json.loads(files))
    except BaseException as e:                  # noqa: BLE001 - the test says it
        import traceback
        result = "".join(traceback.format_exception(e))
    with open(out + ".part", "w", encoding="utf-8") as f:
        json.dump(result, f)
    os.replace(out + ".part", out)
    os._exit(0)


if __name__ == "__main__":
    answer(globals()["body_" + sys.argv[1]], sys.argv[2], sys.argv[3])
