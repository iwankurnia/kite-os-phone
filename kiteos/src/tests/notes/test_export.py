"""PDF and PNG export (kitenotes.export)."""
import os

import cairo
import gi

gi.require_version("Poppler", "0.18")
from gi.repository import Gio, Poppler  # noqa: E402

from kitenotes import export, model, pdfimport  # noqa: E402

A4_PT = (595.2756, 841.8898)
A5_LANDSCAPE_PT = (595.2756, 419.5276)


def make_pdf(path, sizes=(A4_PT, A5_LANDSCAPE_PT)):
    """A PDF with one page per size (points), "Page N" written on each."""
    surface = cairo.PDFSurface(path, *sizes[0])
    cr = cairo.Context(surface)
    for number, (w, h) in enumerate(sizes, 1):
        surface.set_size(w, h)
        cr.set_source_rgb(0, 0, 0)
        cr.select_font_face("sans-serif")
        cr.set_font_size(24)
        cr.move_to(72, 100)
        cr.show_text("Page %d of the source" % number)
        cr.show_page()
    surface.finish()
    return path


def open_pdf(path):
    return Poppler.Document.new_from_gfile(Gio.File.new_for_path(os.path.abspath(path)), None, None)


def pixel(surface, x, y):
    """(r, g, b) of one pixel (cairo keeps them as little-endian B, G, R, A)."""
    data = surface.get_data()
    offset = y * surface.get_stride() + x * 4
    return (data[offset + 2], data[offset + 1], data[offset])


def ink(y_mm=100, x0_mm=50, x1_mm=150, width_mm=1.0):
    """A black horizontal pen stroke."""
    pts = []
    for i in range(11):
        pts.extend((int((x0_mm + (x1_mm - x0_mm) * i / 10) * model.UNIT), int(y_mm * model.UNIT), 128))
    return {"id": model.new_id(), "type": "stroke", "tool": "pen", "colour": "#000000",
            "width": int(width_mm * model.UNIT), "points": pts, "t": 1}


def notebook(tmp, title="Maths: week 1/2", pattern="grid", colour="#ffffff", pages=3):
    nb = model.create(os.path.join(tmp, "notes"), title, paper={"size": "A4", "pattern": pattern, "colour": colour})
    for _ in range(pages - 1):
        nb.add_page(after=nb.page_ids[-1])
    first = nb.page_ids[0]
    nb.page(first)["items"].append(ink())
    nb.page(first)["items"].append({"id": "tx", "type": "text", "x": 3000, "y": 3000, "w": 10000,
                                    "text": "Typed words", "size": 120, "bold": False,
                                    "colour": "#000000", "t": 1})
    nb.save_page(first)
    return nb


def test_pdf_pages_order_sizes_and_title(tmp):
    nb = notebook(tmp)
    nb.data["paper"]["orientation"] = "portrait"
    out = os.path.join(tmp, "out", "notebook.pdf")
    order = [nb.page_ids[2], nb.page_ids[0]]
    assert export.export_pdf(nb, order, out) == out
    doc = open_pdf(out)
    assert doc.get_n_pages() == 2
    for i in range(2):
        w, h = doc.get_page(i).get_size()
        assert abs(w - A4_PT[0]) < 0.5 and abs(h - A4_PT[1]) < 0.5
    assert doc.get_title() == "Maths: week 1/2"
    assert "Typed words" not in doc.get_page(0).get_text()     # page 3 first
    assert "Typed words" in doc.get_page(1).get_text()         # text stays text (vector)
    assert [n for n in os.listdir(os.path.dirname(out))] == ["notebook.pdf"]   # no temp file left


def test_pdf_of_imported_pdf_keeps_each_page_size(tmp):
    src = make_pdf(os.path.join(tmp, "src.pdf"))
    nb = pdfimport.import_pdf(os.path.join(tmp, "notes"), src)
    nb.page(nb.page_ids[1])["items"].append(ink(y_mm=60))
    nb.save_page(nb.page_ids[1])
    out = os.path.join(tmp, "whole.pdf")
    export.export_pdf(nb, nb.page_ids, out)
    doc = open_pdf(out)
    assert doc.get_n_pages() == 2
    sizes = [doc.get_page(i).get_size() for i in range(2)]
    assert abs(sizes[0][0] - A4_PT[0]) < 0.5 and abs(sizes[0][1] - A4_PT[1]) < 0.5
    assert abs(sizes[1][0] - A5_LANDSCAPE_PT[0]) < 0.5 and abs(sizes[1][1] - A5_LANDSCAPE_PT[1]) < 0.5
    assert "Page 2 of the source" in doc.get_page(1).get_text()


def test_pdf_replaces_atomically_and_refuses_bad_pages(tmp):
    nb = notebook(tmp)
    out = os.path.join(tmp, "x.pdf")
    with open(out, "w") as f:
        f.write("old")
    export.export_pdf(nb, nb.page_ids[:1], out)
    assert open_pdf(out).get_n_pages() == 1
    for bad in ([], ["nope"]):
        try:
            export.export_pdf(nb, bad, out)
        except ValueError:
            pass
        else:
            raise AssertionError("bad page list accepted")
    assert open_pdf(out).get_n_pages() == 1                     # the old export is still whole


def test_png_size_paper_and_ink(tmp):
    nb = notebook(tmp, colour="#fbf6e9")
    out = os.path.join(tmp, "page.png")
    assert export.export_png(nb, nb.page_ids[:1], out) == [out]
    img = cairo.ImageSurface.create_from_png(out)
    assert abs(img.get_width() - 1240) <= 1 and abs(img.get_height() - 1754) <= 1
    px = lambda mm: int(round(mm * 150 / 25.4))                 # noqa: E731
    assert pixel(img, px(2), px(2)) == (0xfb, 0xf6, 0xe9)        # the paper colour, not transparent
    assert pixel(img, px(100), px(100)) == (0, 0, 0)             # the stroke
    assert pixel(img, px(102), px(112)) == (0xfb, 0xf6, 0xe9)      # between grid lines
    assert pixel(img, px(5), px(50)) != (0xfb, 0xf6, 0xe9)       # a grid line


def test_png_without_pattern_and_at_300_dpi(tmp):
    nb = notebook(tmp)
    out = os.path.join(tmp, "plain.png")
    export.export_png(nb, nb.page_ids[1:2], out, dpi=300, pattern=False)
    img = cairo.ImageSurface.create_from_png(out)
    assert abs(img.get_width() - 2480) <= 1 and abs(img.get_height() - 3508) <= 1
    # an empty page without its pattern: every pixel is paper
    data = img.get_data()
    stride = img.get_stride()
    for y in range(0, img.get_height(), 7):
        row = bytes(data[y * stride:y * stride + img.get_width() * 4])
        assert min(row[0::4]) == min(row[1::4]) == min(row[2::4]) == 255, y


def test_png_several_pages_into_a_folder(tmp):
    nb = notebook(tmp, title="Maths: week 1/2", pages=4)
    folder = os.path.join(tmp, "pictures")
    written = export.export_png(nb, [nb.page_ids[1], nb.page_ids[3]], folder, dpi=20)
    names = [os.path.basename(p) for p in written]
    assert names == ["Maths- week 1-2 - page 2.png", "Maths- week 1-2 - page 4.png"]
    assert sorted(os.listdir(folder)) == sorted(names)
    # one page into a folder too, when the target is not a .png name
    single = export.export_png(nb, [nb.page_ids[2]], folder, dpi=20)
    assert os.path.basename(single[0]) == "Maths- week 1-2 - page 3.png"


def test_safe_name():
    assert export.safe_name("a/b\\c:d*e?f\"g<h>i|j") == "a-b-c-d-e-f-g-h-i-j"
    assert export.safe_name("  ..hidden  ") == "hidden"
    assert export.safe_name("") == "Untitled"
    assert export.safe_name("x" * 300) == "x" * 100


def test_parse_pages():
    assert export.parse_pages("1-3, 5", 10) == [0, 1, 2, 4]
    assert export.parse_pages("5,1-2;2  3", 10) == [0, 1, 2, 4]
    assert export.parse_pages("3-1", 5) == [0, 1, 2]
    assert export.parse_pages("8-", 10) == [7, 8, 9]
    assert export.parse_pages("-2", 10) == [0, 1]
    assert export.parse_pages("2 - 4", 10) == [1, 2, 3]
    assert export.parse_pages("1\u20133", 10) == [0, 1, 2]
    for bad in ("", "  ", "0", "11", "a", "1-x", "1--3", "-", "2-12"):
        try:
            export.parse_pages(bad, 10)
        except ValueError as err:
            assert str(err)
        else:
            raise AssertionError("accepted %r" % bad)


def test_pen_styles_draw_differently(tmp):
    """Ballpoint, fountain pen, pencil and marker: the same stroke, four looks;
    a stroke written before pen styles keeps the old look."""
    import cairo as _cairo
    from kitenotes import render as _render
    pts = []
    for i in range(60):
        pts += [500 + i * 100, 1000, 20 + i * 4]               # pressure rising along the stroke
    inked = {}
    for style in (None, "ballpoint", "fountain", "pencil", "marker"):
        surface = _cairo.ImageSurface(_cairo.FORMAT_RGB24, 300, 60)
        cr = _cairo.Context(surface)
        cr.set_source_rgb(1, 1, 1)
        cr.paint()
        item = {"type": "stroke", "tool": "pen", "colour": "#000000", "width": 80, "points": pts}
        if style:
            item["pen"] = style
        _render.draw_stroke(cr, item, 4.0)
        surface.flush()
        data = bytes(surface.get_data())
        inked[style] = sum(1 for i in range(0, len(data), 4) if data[i] < 128)
    assert inked["fountain"] != inked["ballpoint"] != inked["marker"]
    assert inked["pencil"] < inked["ballpoint"]             # graphite: grain lets paper through
    assert all(v > 0 for v in inked.values())
    assert _render.width_factor(0, "marker") == _render.width_factor(255, "marker")
    assert _render.width_factor(255, "fountain") > 3 * _render.width_factor(0, "fountain")
