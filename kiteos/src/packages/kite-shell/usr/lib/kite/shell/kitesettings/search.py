"""The search index of Settings: pages by title and keywords, and the rows a
page says can be jumped to. No GTK here.

    index = build_index(pages)        # pages: objects with id, title, keywords, rows
    hits = search(index, "wifi")      # [Hit(page="network", row=None, title="Network"), ...]

A page's `rows` is a list of (key, title) or (key, title, keywords).
"""
import collections
import unicodedata

Hit = collections.namedtuple("Hit", "page row title page_title")
Entry = collections.namedtuple("Entry", "page row title page_title text order")


def normalise(text):
    """Lower case, accents and punctuation dropped, single spaces."""
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    text = "".join(c if c.isalnum() else " " for c in text)
    return " ".join(text.split())


def _words(value):
    if isinstance(value, str):
        return value
    return " ".join(value or ())


def _with_joined(text):
    """TEXT plus its words run together, so "wifi" finds "Wi-Fi"."""
    return text + " " + text.replace(" ", "")


def build_index(pages):
    """Entries for every page and every row it declares, in side bar order."""
    index = []
    for order, page in enumerate(pages):
        title = getattr(page, "title", "") or ""
        text = _with_joined(normalise("%s %s %s" % (title, getattr(page, "id", ""), _words(getattr(page, "keywords", ())))))
        index.append(Entry(page.id, None, title, title, text, order))
        for row in getattr(page, "rows", ()) or ():
            key, row_title = row[0], row[1]
            extra = _words(row[2]) if len(row) > 2 else ""
            index.append(Entry(page.id, key, row_title, title, _with_joined(normalise("%s %s" % (row_title, extra))), order))
    return index


def _rank(entry, query, tokens):
    """Lower is better; None when the entry does not match."""
    if not all(t in entry.text for t in tokens):
        return None
    title = normalise(entry.title)
    if title.startswith(query):
        return 0
    words = title.split()
    if all(any(w.startswith(t) for w in words) for t in tokens):
        return 1
    if all(any(w.startswith(t) for w in entry.text.split()) for t in tokens):
        return 2
    return 3


def search(index, query):
    """Hits for QUERY, best first: pages before rows at the same rank. An
    empty query matches every page (and no rows)."""
    query = normalise(query)
    if not query:
        return [Hit(e.page, None, e.title, e.page_title) for e in index if e.row is None]
    tokens = query.split()
    found = []
    for entry in index:
        rank = _rank(entry, query, tokens)
        if rank is not None:
            found.append((rank, entry.row is not None, entry.order, entry))
    found.sort(key=lambda f: f[:3])
    return [Hit(e.page, e.row, e.title, e.page_title) for _r, _is_row, _o, e in found]


def pages_of(hits):
    """The page ids among HITS, each once, in order (a row hit counts for
    its page)."""
    seen, out = set(), []
    for hit in hits:
        if hit.page not in seen:
            seen.add(hit.page)
            out.append(hit.page)
    return out
