"""KiteOS Notes: a page, some pages or a whole notebook as PDF or PNG.

Both draw through render.draw_page, so an export looks like the canvas.

PDF: one file, vector (strokes stay sharp at any zoom, typed text stays
text), one PDF page per notebook page in the order given. Pages may differ
in size (an imported PDF keeps its own page sizes), so every page sets its
own size. The file is written beside the target under a hidden name and
renamed over it at the end: a half-written export never shows up under
the real name.

PNG: one picture per page at DPI (150 by default, 300 for print), always on
the paper colour, never transparent. One page to a target ending in .png
is that file; otherwise the target is a folder and each page is
"<notebook title> - page <N>.png", N being the page's number in the
notebook (not in the selection), so exporting page 7 alone gives "page 7".

parse_pages reads what a person types in the export dialog ("1-3, 5").
"""
import os
import re
import secrets

import cairo

from . import render

PDF_SCALE = 72 / 25.4                   # PDF points per millimetre
MAX_PIXELS = 32767                      # cairo's largest image side


def _check(nb, page_ids):
    page_ids = list(page_ids)
    if not page_ids:
        raise ValueError("No pages to export")
    for page_id in page_ids:
        if page_id not in nb.page_ids:
            raise ValueError("That page is not in the notebook")
    return page_ids


def _temp_beside(path):
    """A hidden name in the target's folder (same file system, so the final
    os.replace is atomic). Not mkstemp: cairo creates the file itself, and
    with the usual permissions rather than mkstemp's owner-only ones."""
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, ".%s.%s.part" % (os.path.basename(path), secrets.token_hex(4)))


def _on_disk(tmp):
    """Before it takes another file's place: a power cut leaves the one or the other."""
    with open(tmp, "rb") as f:
        os.fsync(f.fileno())


def _discard(tmp):
    try:
        os.unlink(tmp)
    except OSError:
        pass


def export_pdf(nb, page_ids, path, pattern=True):
    """Write PAGE_IDS of NB, in that order, as one vector PDF at PATH."""
    page_ids = _check(nb, page_ids)
    tmp = _temp_beside(path)
    try:
        w_mm, h_mm = nb.size_mm(page_ids[0])
        surface = cairo.PDFSurface(tmp, w_mm * PDF_SCALE, h_mm * PDF_SCALE)
        if hasattr(surface, "set_metadata"):        # cairo 1.16 and later
            surface.set_metadata(cairo.PDFMetadata.TITLE, nb.title)
            surface.set_metadata(cairo.PDFMetadata.CREATOR, "KiteOS Notes")
        cr = cairo.Context(surface)
        for page_id in page_ids:
            w_mm, h_mm = nb.size_mm(page_id)
            # Must come before anything is drawn on the page.
            surface.set_size(w_mm * PDF_SCALE, h_mm * PDF_SCALE)
            render.draw_page(cr, nb, page_id, PDF_SCALE, pattern=pattern)
            cr.show_page()
        surface.finish()
        _on_disk(tmp)
        os.replace(tmp, path)
    except BaseException:
        _discard(tmp)
        raise
    return path


def safe_name(title):
    """A notebook title as part of a file name: no slashes or characters
    other systems refuse, no leading dot (a hidden file), not empty."""
    name = re.sub(r'[\x00-\x1f\x7f/\\:*?"<>|]+', "-", title or "")
    name = re.sub(r"\s+", " ", name).strip(" .-")
    return name[:100].rstrip(" .-") or "Untitled"


def _write_png(nb, page_id, path, dpi, pattern):
    scale = dpi / 25.4                              # pixels per millimetre
    w_mm, h_mm = nb.size_mm(page_id)
    width, height = max(1, round(w_mm * scale)), max(1, round(h_mm * scale))
    if width > MAX_PIXELS or height > MAX_PIXELS:
        raise ValueError("The page is too large for a picture at %d dpi" % dpi)
    # RGB24: no alpha channel at all, so the picture can never be transparent.
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, width, height)
    cr = cairo.Context(surface)
    cr.set_source_rgb(*render.hex_rgb((nb.data.get("paper") or {}).get("colour", "#ffffff"), (1, 1, 1)))
    cr.paint()                                      # also under the rounding pixel at the edges
    render.draw_page(cr, nb, page_id, scale, pattern=pattern)
    surface.flush()
    tmp = _temp_beside(path)
    try:
        surface.write_to_png(tmp)
        _on_disk(tmp)
        os.replace(tmp, path)
    except BaseException:
        _discard(tmp)
        raise
    return path


def export_png(nb, page_ids, target, dpi=150, pattern=True):
    """Write PAGE_IDS of NB as PNG pictures at DPI; the paths written, in
    page order (see the module notes for TARGET)."""
    page_ids = _check(nb, page_ids)
    if not dpi or dpi <= 0:
        raise ValueError("The resolution must be above 0 dpi")
    if len(page_ids) == 1 and target.lower().endswith(".png"):
        return [_write_png(nb, page_ids[0], target, dpi, pattern)]
    os.makedirs(target, exist_ok=True)
    title = safe_name(nb.title)
    written = []
    for page_id in page_ids:
        number = nb.page_ids.index(page_id) + 1
        path = os.path.join(target, "%s - page %d.png" % (title, number))
        written.append(_write_png(nb, page_id, path, dpi, pattern))
    return written


def parse_pages(text, count):
    """'1-3, 5' -> [0, 1, 2, 4]: sorted, no repeats, 0-based. Also '7-'
    (to the end) and '-3' (from the start); commas, semicolons or spaces
    between parts. ValueError with a message for the dialog otherwise."""
    text = (text or "").replace("\u2013", "-").replace("\u2014", "-")
    text = re.sub(r"\s*-\s*", "-", text)          # "1 - 3" is one range
    parts = [p for p in re.split(r"[,;\s]+", text) if p]
    if not parts:
        raise ValueError("Type page numbers, such as 1-3, 5")
    chosen = set()
    for part in parts:
        match = re.fullmatch(r"(\d*)-(\d*)|(\d+)", part)
        if not match or part == "-":
            raise ValueError("'%s' is not a page number or range" % part)
        if match.group(3):
            first = last = int(match.group(3))
        else:
            first = int(match.group(1)) if match.group(1) else 1
            last = int(match.group(2)) if match.group(2) else count
        if first > last:
            first, last = last, first
        for number in (first, last):
            if not 1 <= number <= count:
                raise ValueError("There is no page %d (the notebook has %d)" % (number, count))
        chosen.update(range(first - 1, last))
    return sorted(chosen)
