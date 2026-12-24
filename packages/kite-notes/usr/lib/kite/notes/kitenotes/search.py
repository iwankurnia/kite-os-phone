"""KiteOS Notes: find notebooks and typed text.

search(folder, query) looks through every notebook in the notes folder:
notebook titles and the text of typed text boxes (handwriting and the text
of imported PDFs are not searched). Matching ignores case and accents
("cafe" finds "Café"): both sides are folded the same way (NFKD, accents
dropped, casefold), and a map from the folded text back to the original
keeps the snippet in the person's own spelling.

One result per notebook title that matches and one per page that matches
(its first match), in the notes folder's order (last changed first), pages
in notebook order:

    {"path", "notebook_id", "title", "page_id", "page_number", "snippet",
     "start", "end", "count"}

page_id and page_number (1-based) are None for a title match; start and
end are offsets into snippet of the match, for the UI to make it bold;
count is how many matches the page has.

Pages are read straight from disk. A page file is one item per line with
compact separators, so a page without a single text box is skipped before
its JSON (mostly ink) is parsed: hundreds of pages take a moment, not
seconds.
"""
import json
import unicodedata

from . import model

SNIPPET = 80
_TEXT_MARK = '"type":"text"'


def fold(text):
    """(folded text, map): the text without case or accents, and for each
    folded character the index of the original character it came from."""
    out, index = [], []
    for i, ch in enumerate(text):
        plain = "".join(c for c in unicodedata.normalize("NFKD", ch) if not unicodedata.combining(c))
        for c in plain.casefold():
            out.append(c)
            index.append(i)
    return "".join(out), index


def _snippet(text, start, end):
    """About SNIPPET characters of TEXT around [start, end), on one line,
    and where the match sits in it."""
    length = end - start
    left = max(0, start - max(0, SNIPPET - length) // 2)
    right = min(len(text), left + max(SNIPPET, length))
    left = max(0, min(left, right - SNIPPET))
    # Do not start or end in the middle of a word when a space is near.
    if left > 0:
        space = text.find(" ", left, start)
        if 0 <= space < left + 15:
            left = space + 1
    if right < len(text):
        space = text.rfind(" ", end, right)
        if space > right - 15:
            right = space
    # One line: every line break becomes one space, so the offsets hold.
    piece = text[left:right].replace("\r", " ").replace("\n", " ")
    prefix = "\u2026" if left > 0 else ""
    suffix = "\u2026" if right < len(text) else ""
    return prefix + piece + suffix, len(prefix) + start - left, len(prefix) + end - left


def _find(text, needle):
    """(count, start, end) of NEEDLE (folded) in TEXT, start/end in TEXT's
    own characters, or None."""
    folded, index = fold(text)
    at = folded.find(needle)
    if at < 0:
        return None
    count = folded.count(needle)
    return count, index[at], index[at + len(needle) - 1] + 1


def _page_text(nb, page_id):
    """The page's typed text, or "" (without parsing ink-only pages)."""
    if page_id in nb.pages or nb.codec is not None:
        return nb.text_of(page_id)
    try:
        with open(nb.page_path(page_id), encoding="utf-8") as f:
            raw = f.read()
    except (OSError, ValueError):       # ValueError: damaged, not even text
        return ""
    if _TEXT_MARK not in raw and '"type": "text"' not in raw:
        return ""
    try:
        page = model.clean_page(json.loads(raw), page_id)
    except ValueError:
        return ""
    return "\n".join(item.get("text", "") for item in page["items"] if item.get("type") == "text")


def search(folder, query, limit=100, keys=None):
    """Matches for QUERY in the notes FOLDER (see the module notes), at most
    LIMIT. An encrypted notebook is searched only when KEYS (notebook id ->
    key) holds its key, that is while it is unlocked; a locked one is left
    out altogether, its title too."""
    needle, _ = fold((query or "").strip())
    if not needle or limit <= 0:
        return []
    results = []
    keys = keys or {}
    for nb in model.list_notebooks(folder):
        if nb.encrypted:
            if nb.id not in keys:
                continue
            nb.use_key(keys[nb.id])
        base = {"path": nb.path, "notebook_id": nb.id, "title": nb.title}
        found = _find(nb.title, needle)
        if found:
            count, start, end = found
            snippet, s, e = _snippet(nb.title, start, end)
            results.append(dict(base, page_id=None, page_number=None, snippet=snippet,
                                start=s, end=e, count=count))
            if len(results) >= limit:
                return results
        for number, page_id in enumerate(nb.page_ids, 1):
            text = _page_text(nb, page_id)
            found = _find(text, needle) if text else None
            if not found:
                continue
            count, start, end = found
            snippet, s, e = _snippet(text, start, end)
            results.append(dict(base, page_id=page_id, page_number=number, snippet=snippet,
                                start=s, end=e, count=count))
            if len(results) >= limit:
                return results
    return results
