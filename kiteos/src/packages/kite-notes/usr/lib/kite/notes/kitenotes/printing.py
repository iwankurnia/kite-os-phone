"""KiteOS Notes: a notebook or some of its pages on paper, at their real size.

The dialog, the paper and the errors are KiteOS's own (/usr/lib/kite/ui/kiteprint.py); the pages are drawn by
render, as on the canvas and in an export, on a thread of its own from a copy of each page: writing goes on.
Paper is white already, so a light paper's colour is left out unless it is ticked; a dark one is printed, as the
ink on it is light.
"""
import copy

import kiteprint

from . import export, render


def print_pages(window, nb, page_ids, current=None, target=None, said=None, ended=None):
    """CURRENT: the page in view, for "Current Page". TARGET, ENDED: a PDF without a dialog, for the tests."""
    page_ids = export._check(nb, page_ids)
    sizes = [tuple(mm * export.PDF_SCALE for mm in nb.size_mm(pid)) for pid in page_ids]
    colour = (nb.data.get("paper") or {}).get("colour", "#ffffff")
    copies = {}

    def ready(n):
        if page_ids[n] not in nb.page_ids:
            raise ValueError("Page %d was deleted meanwhile" % (n + 1))
        copies[n] = copy.deepcopy(nb.page(page_ids[n]))

    def draw(cr, n, chosen):
        render.draw_page_items(cr, nb, page_ids[n], copies.pop(n), export.PDF_SCALE, pattern=chosen["pattern"],
                               paper=chosen["paper"])

    kiteprint.pages(window, nb.title, sizes, draw, current=page_ids.index(current) if current in page_ids else 0,
                    options=[("pattern", "The paper's lines, squares or dots", True),
                             ("paper", "The paper's colour", render.is_dark(colour))],
                    ready=ready, export=target, said=said, ended=ended, tab="Notebook")
