"""Finding notebooks and typed text (kitenotes.search)."""
import time

from kitenotes import model, search


def text(words, y=1000):
    return {"id": model.new_id(), "type": "text", "x": 1000, "y": y, "w": 8000, "text": words,
            "size": 120, "bold": False, "colour": "#000000", "t": 1}


def ink():
    return {"id": model.new_id(), "type": "stroke", "tool": "pen", "colour": "#000000", "width": 50,
            "points": [0, 0, 128, 100, 100, 128], "t": 1}


def fill(nb, page_id, *items):
    nb.page(page_id)["items"].extend(items)
    nb.save_page(page_id)


def test_titles_and_text(tmp):
    work = model.create(tmp, "Café meetings")
    p1 = work.page_ids[0]
    p2 = work.add_page(after=p1)
    p3 = work.add_page(after=p2)
    fill(work, p1, ink())
    fill(work, p2, text("Agenda"), text("Budget for the CAFE refit, twice: cafe"))
    fill(work, p3, text("nothing here"))
    other = model.create(tmp, "Shopping")
    fill(other, other.page_ids[0], text("coffee, café au lait"))

    results = search.search(tmp, "cafe")
    by_title = [r for r in results if r["page_id"] is None]
    assert [r["title"] for r in by_title] == ["Café meetings"]
    assert by_title[0]["page_number"] is None
    hit = by_title[0]
    assert hit["snippet"][hit["start"]:hit["end"]] == "Café"

    pages = [(r["title"], r["page_number"]) for r in results if r["page_id"]]
    assert sorted(pages) == [("Café meetings", 2), ("Shopping", 1)]
    page_hit = next(r for r in results if r["page_number"] == 2)
    assert page_hit["page_id"] == p2 and page_hit["path"] == work.path
    assert page_hit["snippet"][page_hit["start"]:page_hit["end"]] == "CAFE"
    assert page_hit["count"] == 2
    assert "\n" not in page_hit["snippet"]                        # one line for the list


def test_no_query_and_limit(tmp):
    nb = model.create(tmp, "Notes")
    for _ in range(5):
        fill(nb, nb.add_page(), text("note"))
    assert search.search(tmp, "   ") == []
    assert len(search.search(tmp, "note", limit=3)) == 3
    assert search.search(tmp, "absent") == []
    assert search.search(tmp + "/missing", "note") == []


def test_snippet_around_the_match(tmp):
    nb = model.create(tmp, "Long")
    words = " ".join("word%d" % i for i in range(60)) + " NEEDLE " + " ".join("tail%d" % i for i in range(60))
    fill(nb, nb.page_ids[0], text(words))
    (hit,) = search.search(tmp, "needle")
    snippet = hit["snippet"]
    assert snippet.startswith("\u2026") and snippet.endswith("\u2026")
    assert 60 <= len(snippet) <= 90
    assert snippet[hit["start"]:hit["end"]] == "NEEDLE"


def test_fold_keeps_positions():
    folded, index = search.fold("Straße Éa")
    assert folded == "strasse ea"
    assert index[4] == index[5] == 4                              # both s of the ß


def test_hundreds_of_pages_are_quick(tmp):
    nb = model.create(tmp, "Big")
    stroke = ink()
    stroke["points"] = list(range(3000))                         # ink-heavy pages
    for i in range(300):
        page_id = nb.page_ids[0] if i == 0 else model.new_id()
        if i:
            nb.page_ids.append(page_id)
            nb.pages[page_id] = model.blank_page(page_id)
        fill(nb, page_id, *([stroke] * 3 + ([text("target %d" % i)] if i % 50 == 0 else [])))
    nb.save_notebook()
    start = time.monotonic()
    results = search.search(tmp, "target")
    assert len(results) == 6
    assert time.monotonic() - start < 2.0
