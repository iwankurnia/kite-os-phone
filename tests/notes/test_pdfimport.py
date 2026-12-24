"""Opening a PDF as a notebook (kitenotes.pdfimport)."""
import os

import cairo

from kitenotes import model, pdfimport, render

A4_PT = (595.2756, 841.8898)
A5_LANDSCAPE_PT = (595.2756, 419.5276)


def make_pdf(path, sizes=(A4_PT, A5_LANDSCAPE_PT), title=None):
    """A PDF with one page per size (points), "Page N" written on each."""
    surface = cairo.PDFSurface(path, *sizes[0])
    if title:
        surface.set_metadata(cairo.PDFMetadata.TITLE, title)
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


def test_import_two_page_sizes(tmp):
    src = make_pdf(os.path.join(tmp, "Lecture 3.PDF"))
    notes = os.path.join(tmp, "notes")
    nb = pdfimport.import_pdf(notes, src)
    assert nb.title == "Lecture 3"
    assert len(nb.page_ids) == 2
    first, second = (nb.page(p)["background"] for p in nb.page_ids)
    assert first["pdf"] == second["pdf"] == nb.data["pdf"]
    assert (first["page"], second["page"]) == (0, 1)
    assert (first["w"], first["h"]) == (21000, 29700)
    assert (second["w"], second["h"]) == (21000, 14800)
    assert nb.size_mm(nb.page_ids[1]) == (210, 148)
    # the notebook's paper is the first page's size, for pages added later
    paper = nb.data["paper"]
    assert (paper["size"], paper["w"], paper["h"]) == ("custom", 21000, 29700)
    added = nb.add_page()
    assert nb.size_mm(added) == (210, 297)
    # stored once, under assets/, and everything is on disk
    assets = os.listdir(os.path.join(nb.path, "assets"))
    assert assets == [os.path.basename(nb.data["pdf"])]
    again = model.open_notebook(nb.path)
    assert again.page_ids == nb.page_ids and again.data["pdf"] == nb.data["pdf"]
    assert len(os.listdir(os.path.join(nb.path, "pages"))) == 3        # no blank first page left
    assert again.page(again.page_ids[0])["items"] == []


def test_import_draws_the_pdf(tmp):
    nb = pdfimport.import_pdf(tmp, make_pdf(os.path.join(tmp, "a.pdf")))
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, 210, 297)
    cr = cairo.Context(surface)
    render.draw_page(cr, nb, nb.page_ids[0], 1.0)
    surface.flush()
    data = bytes(surface.get_data())
    assert any(v < 128 for v in data[::4])          # the text of the source shows


def test_title_from_metadata_or_argument(tmp):
    src = make_pdf(os.path.join(tmp, "file.pdf"), sizes=(A4_PT,), title="Physics notes")
    assert pdfimport.import_pdf(tmp, src).title == "Physics notes"
    assert pdfimport.import_pdf(tmp, src, title="  Mine ").title == "Mine"
    # the same PDF twice: two notebooks, each with its own copy
    assert len(model.list_notebooks(tmp)) == 2


def test_not_a_pdf(tmp):
    bad = os.path.join(tmp, "bad.pdf")
    with open(bad, "wb") as f:
        f.write(b"%PDF-1.4 this is not really a pdf")
    for path in (bad, os.path.join(tmp, "missing.pdf")):
        try:
            pdfimport.import_pdf(os.path.join(tmp, "notes"), path)
        except ValueError as err:
            assert str(err) == "That file is not a PDF KiteOS Notes can open"
        else:
            raise AssertionError("an unreadable PDF must be refused")
    assert model.list_notebooks(os.path.join(tmp, "notes")) == []       # nothing left behind


def test_size_warning(tmp):
    nb = pdfimport.import_pdf(tmp, make_pdf(os.path.join(tmp, "a.pdf")))
    assert not pdfimport.is_large(nb) and pdfimport.size_warning(nb) is None
    assert pdfimport.largest_asset(nb)[0] == nb.data["pdf"]
    # grow the stored file past the limits (sparse, so the test stays fast)
    for size, words in ((pdfimport.LARGE_BYTES + 1, "warns"), (pdfimport.TOO_LARGE_BYTES + 1, "refuses")):
        with open(nb.asset_path(nb.data["pdf"]), "r+b") as f:
            f.truncate(size)
        assert pdfimport.is_large(nb)
        assert words in pdfimport.size_warning(nb)
