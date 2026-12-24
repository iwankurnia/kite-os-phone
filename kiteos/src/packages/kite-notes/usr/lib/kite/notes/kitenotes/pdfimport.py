"""KiteOS Notes: a PDF opened as a notebook, to write on.

The PDF is stored once in the notebook's assets (named by its contents)
and every PDF page becomes a notebook page whose "background" names it:

    {"pdf": "assets/<sha>.pdf", "page": <0-based index>, "w": <unit>, "h": <unit>}

w and h are the PDF page's own size (Poppler gives points; a point is
25.4 / 72 mm), so pages of different sizes stay as they are. The notebook's
paper becomes "custom" at the first page's size, so a page added later
matches the document. The PDF itself is never changed: ink and text sit on
top of it in the page files, and export draws both.

Git hosts limit file sizes (GitHub warns above 50 MB and refuses a file
above 100 MB), and a PDF is one file: size_warning tells the UI when to say
so before the notebook goes into a synced folder.
"""
import os
import shutil

import gi

gi.require_version("Poppler", "0.18")
from gi.repository import GLib, Poppler  # noqa: E402

from . import model  # noqa: E402

LARGE_BYTES = 50 * 1024 * 1024          # GitHub warns about files above this
TOO_LARGE_BYTES = 100 * 1024 * 1024     # and refuses them above this
NOT_A_PDF = "That file is not a PDF KiteOS Notes can open"


def _units(points):
    return int(round(points * 25.4 / 72 * model.UNIT))


def _open(data):
    """A Poppler document from the bytes, or ValueError. A PDF that needs a
    password counts as unreadable: there is nowhere to keep the password,
    and every redraw would need it."""
    try:
        doc = Poppler.Document.new_from_bytes(GLib.Bytes.new(data), None)
    except GLib.Error as err:
        raise ValueError(NOT_A_PDF) from err
    if doc is None or doc.get_n_pages() < 1:
        raise ValueError(NOT_A_PDF)
    return doc


def _title(doc, pdf_path):
    title = (doc.get_title() or "").strip()
    if title:
        return title
    name = os.path.basename(pdf_path)
    return name[:-4] if name.lower().endswith(".pdf") else name


def import_pdf(folder, pdf_path, title=None):
    """A new notebook in FOLDER holding the PDF at PDF_PATH, one page per PDF
    page. ValueError(NOT_A_PDF) for a file Poppler cannot open."""
    try:
        with open(pdf_path, "rb") as f:
            data = f.read()
    except OSError as err:
        raise ValueError(NOT_A_PDF) from err
    doc = _open(data)                   # before anything is written
    sizes = []
    for index in range(doc.get_n_pages()):
        w_pt, h_pt = doc.get_page(index).get_size()     # rotation already applied
        sizes.append((max(1, _units(w_pt)), max(1, _units(h_pt))))
    w0, h0 = sizes[0]
    paper = {"size": "custom", "w": w0, "h": h0, "pattern": "blank"}
    nb = model.create(folder, (title or "").strip() or _title(doc, pdf_path), paper=paper)
    try:
        blank = nb.page_ids[0]          # model.create's first page, replaced below
        asset = nb.add_asset(data, "pdf")
        nb.data["pdf"] = asset
        # Pages written directly (not add_page, which saves notebook.json each
        # time): a 500-page PDF is 500 page files and two notebook writes.
        for index, (w, h) in enumerate(sizes):
            page_id = model.new_id()
            page = model.blank_page(page_id)
            page["background"] = {"pdf": asset, "page": index, "w": w, "h": h}
            nb.pages[page_id] = page
            nb.save_page(page_id)
            nb.page_ids.append(page_id)
        nb.delete_page(blank)           # also saves notebook.json
    except BaseException:
        shutil.rmtree(nb.path, ignore_errors=True)  # no half-imported notebook
        raise
    return nb


def largest_asset(nb):
    """(asset name, size in bytes) of the notebook's largest stored file
    (its PDF or a picture), or (None, 0)."""
    best = (None, 0)
    for name in nb.used_assets():
        try:
            size = os.path.getsize(nb.asset_path(name))
        except OSError:
            continue
        if size > best[1]:
            best = (name, size)
    return best


def is_large(nb):
    """True when a file of the notebook is above LARGE_BYTES."""
    return largest_asset(nb)[1] > LARGE_BYTES


def size_warning(nb):
    """A sentence for the UI when git hosting will complain, else None."""
    _name, size = largest_asset(nb)
    mb = size / (1024 * 1024)
    if size > TOO_LARGE_BYTES:
        return ("This notebook holds a %.0f MB file. GitHub refuses files above 100 MB, "
                "so it will not sync there." % mb)
    if size > LARGE_BYTES:
        return ("This notebook holds a %.0f MB file. GitHub warns about files above 50 MB "
                "and refuses them above 100 MB." % mb)
    return None
