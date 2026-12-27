"""The pages and rows of Settings, for Start's search: the same words and the same
ranking as the search in Settings (kitesettings/search.py).

A page's title, icon, keywords and rows are written at the head of its class
(kitesettings/page.py). They are read from there, without running the page:
loading all the pages takes GTK, some 40 MB and half a second. Read once, on
Start's worker thread, at the first search. No GTK; tested by
tests/shell/test_start_commands.py.
"""
import ast
import os
import re
import types

PAGES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "kitesettings", "pages")
WANTED = ("id", "title", "icon", "keywords", "rows")


def constant(module, name):
    """NAME as it stands in kitesettings/MODULE.py (nightpanel.ROWS), without running it."""
    with open(os.path.join(os.path.dirname(PAGES_DIR), module + ".py"), encoding="utf-8") as f:
        for node in ast.parse(f.read()).body:
            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
                return ast.literal_eval(node.value)
    raise ValueError("%s.%s is not a constant" % (module, name))


def value_of(node):
    """What NODE says, when it is written out: also A + B, and a constant of another module of Settings."""
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return value_of(node.left) + value_of(node.right)
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
        return constant(node.value.id, node.attr)
    return ast.literal_eval(node)


def read_page(path):
    """An object with a page's id, title, icon, keywords and rows; None when
    the file has no such page."""
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return None
    m = re.search(r"^class Page\(.*?(?=^    (?:def|@|async)|\Z)", text, re.M | re.S)
    if m is None:
        return None
    try:
        body = ast.parse(m.group(0)).body[0].body
    except (SyntaxError, IndexError):
        return None
    page = types.SimpleNamespace(id="", title="", icon="", keywords=(), rows=())
    for node in body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id in WANTED:
            try:
                setattr(page, node.targets[0].id, value_of(node.value))
            except (ValueError, OSError, SyntaxError, TypeError):   # worked out as the page is loaded: left out (test_start_pages.py finds it)
                pass
    return page if page.id and page.title else None


class Index:
    def __init__(self, folder=PAGES_DIR):
        self.folder = folder
        self.pages = None

    def load(self):
        """The pages, in the order of Settings' side bar."""
        if self.pages is None:
            from kitesettings import PAGES, search
            found = [read_page(os.path.join(self.folder, name + ".py")) for name in PAGES]
            self.pages = {p.id: p for p in found if p is not None}
            self.index = search.build_index(list(self.pages.values()))
        return self.pages

    def search(self, query, limit=4):
        """[{"page", "row", "title", "under", "icon"}] for QUERY, best first."""
        from kitesettings import search
        pages = self.load()
        if not query.strip():
            return []
        return [{"page": h.page, "row": h.row, "title": h.title, "under": h.page_title if h.row else "",
                 "icon": pages[h.page].icon} for h in search.search(self.index, query)[:limit]]
