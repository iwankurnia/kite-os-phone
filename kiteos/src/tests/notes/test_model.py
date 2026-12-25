"""Notebook files and the three-way merge (kitenotes.model)."""
import json
import os

from kitenotes import model


def stroke(sid, x=0, t=1, colour="#000000"):
    return {"id": sid, "type": "stroke", "tool": "pen", "colour": colour, "width": 50,
            "points": [x, 0, 128, x + 100, 100, 128], "t": t}


def text(sid, words, t=1, y=1000):
    return {"id": sid, "type": "text", "x": 0, "y": y, "w": 5000, "text": words, "size": 120,
            "bold": False, "colour": "#000000", "t": t}


def test_create_and_reopen(tmp):
    nb = model.create(tmp, "  Work  ", paper={"size": "A5", "pattern": "grid"})
    assert nb.title == "Work"
    assert len(nb.page_ids) == 1
    again = model.list_notebooks(tmp)
    assert [n.id for n in again] == [nb.id]
    assert again[0].data["paper"]["size"] == "A5"
    assert again[0].pattern(again[0].page_ids[0]) == "grid"
    assert model.paper_size_mm(again[0].data["paper"]) == (148, 210)


def test_page_file_is_one_item_per_line(tmp):
    nb = model.create(tmp, "Lines")
    pid = nb.page_ids[0]
    nb.page(pid)["items"] = [stroke("a"), stroke("b", 500)]
    nb.save_page(pid)
    with open(nb.page_path(pid), encoding="utf-8") as f:
        lines = f.read().splitlines()
    item_lines = [ln for ln in lines if '"type":"stroke"' in ln]
    assert len(item_lines) == 2
    assert json.loads(open(nb.page_path(pid), encoding="utf-8").read())["items"][1]["id"] == "b"
    # written the same way every time
    first = open(nb.page_path(pid), encoding="utf-8").read()
    nb.save_page(pid)
    assert open(nb.page_path(pid), encoding="utf-8").read() == first


def test_landscape_and_custom_paper():
    assert model.paper_size_mm({"size": "A4", "orientation": "landscape"}) == (297, 210)
    paper = model.check_paper({"size": "custom", "w": 10, "h": 999999999})
    assert paper["w"] == model.CUSTOM_MIN_MM * model.UNIT and paper["h"] == model.CUSTOM_MAX_MM * model.UNIT
    assert model.check_paper({"size": "Bogus", "pattern": "weird"}) == model.default_paper()


def test_pages_add_duplicate_move_delete(tmp):
    nb = model.create(tmp, "P")
    first = nb.page_ids[0]
    second = nb.add_page(after=first, pattern="dotted")
    nb.page(first)["items"] = [stroke("s1")]
    nb.save_page(first)
    dup = nb.duplicate_page(first)
    assert nb.page_ids == [first, dup, second]
    assert nb.page(dup)["items"][0]["id"] != "s1"
    nb.move_page(second, 0)
    assert nb.page_ids[0] == second
    nb.delete_page(dup)
    assert dup not in nb.page_ids and not os.path.exists(nb.page_path(dup))
    assert model.open_notebook(nb.path).page_ids == nb.page_ids


def test_merge_keeps_strokes_from_both_sides():
    base = {"id": "p", "items": [stroke("a")]}
    ours = {"id": "p", "items": [stroke("a"), stroke("b")]}
    theirs = {"id": "p", "items": [stroke("a"), stroke("c")]}
    merged = model.merge_page(base, ours, theirs)
    assert [i["id"] for i in merged["items"]] == ["a", "b", "c"]


def test_merge_deletion_and_change():
    base = {"id": "p", "items": [stroke("a"), stroke("b")]}
    ours = {"id": "p", "items": [stroke("b")]}                        # a erased here
    theirs = {"id": "p", "items": [stroke("a"), stroke("b", colour="#ff0000", t=5)]}   # b recoloured there
    merged = model.merge_page(base, ours, theirs)
    assert [i["id"] for i in merged["items"]] == ["b"]
    assert merged["items"][0]["colour"] == "#ff0000"
    # erased on one side but changed on the other: the change is kept
    theirs2 = {"id": "p", "items": [stroke("a", colour="#00ff00", t=9), stroke("b")]}
    merged2 = model.merge_page(base, ours, theirs2)
    assert {i["id"] for i in merged2["items"]} == {"a", "b"}


def test_merge_text_changed_on_both_keeps_both():
    base = {"id": "p", "items": [text("t", "hello")]}
    ours = {"id": "p", "items": [text("t", "hello world", t=10)]}
    theirs = {"id": "p", "items": [text("t", "hello there", t=20)]}
    merged = model.merge_page(base, ours, theirs)
    texts = [i["text"] for i in merged["items"]]
    assert texts == ["hello there", "hello world"]
    assert merged["items"][1]["id"] != "t"


def test_merge_notebook_page_order_and_title():
    base = {"kind": "kite-notes", "title": "A", "pages": ["1", "2", "3"], "modified": 1,
            "paper": {"size": "A4", "pattern": "lined"}}
    ours = dict(base, pages=["1", "3", "2", "4"], modified=5)
    theirs = dict(base, title="B", pages=["1", "2", "5"], modified=3,
                  paper={"size": "A4", "pattern": "grid"})
    merged = model.merge_notebook(base, ours, theirs)
    assert merged["pages"] == ["1", "2", "4", "5"]      # 3 removed there, 4 and 5 added
    assert merged["title"] == "B"
    assert merged["paper"]["pattern"] == "grid"
    assert merged["modified"] == 5


def test_merge_texts_round_trip():
    base = model.dumps_page({"id": "p", "items": [stroke("a")]})
    ours = model.dumps_page({"id": "p", "items": [stroke("a"), stroke("b")]})
    theirs = model.dumps_page({"id": "p", "items": [stroke("c")]})
    out = json.loads(model.merge_texts(base, ours, theirs))
    assert [i["id"] for i in out["items"]] == ["b", "c"]
    try:
        model.merge_texts("", '{"x": 1}', '{"x": 2}')
    except ValueError:
        pass
    else:
        raise AssertionError("a file that is not ours must not be merged")


def test_list_ignores_other_folders(tmp):
    os.makedirs(os.path.join(tmp, "stuff"))
    with open(os.path.join(tmp, "stuff", "notebook.json"), "w") as f:
        f.write('{"kind": "something-else"}')
    os.makedirs(os.path.join(tmp, "broken"))
    with open(os.path.join(tmp, "broken", "notebook.json"), "w") as f:
        f.write("{not json")
    model.create(tmp, "Real")
    assert [n.title for n in model.list_notebooks(tmp)] == ["Real"]


def test_prefs_pen_style_and_shape_defaults(tmp):
    import json, os
    from kitenotes import prefs
    os.makedirs(os.path.dirname(prefs.path()), exist_ok=True)
    with open(prefs.path(), "w") as f:
        json.dump({"pen": {"style": "quill"}, "shape": {"kind": "hexagon"}, "tool": "shape"}, f)
    loaded = prefs.load()
    assert loaded["pen"]["style"] == "ballpoint" and loaded["shape"]["kind"] == "rectangle"
    assert loaded["tool"] == "shape"
    os.unlink(prefs.path())


def test_a_damaged_page_is_never_written_over(tmp):
    nb = model.create(tmp, "Damaged")
    good, bad = nb.page_ids[0], nb.add_page()
    for text in ('{"items": [{"id"', '<<<<<<< HEAD\n{}', '[]', '{"items": 5}', '\x00\x00'):
        with open(nb.page_path(bad), "w") as f:
            f.write(text)
        again = model.open_notebook(nb.path)
        assert again.page(bad)["items"] == [] and bad in again.damaged and good not in again.damaged
        for call in (again.save_page, again.duplicate_page):
            try:
                call(bad)
            except model.DamagedPage:
                pass
            else:
                raise AssertionError("written over: %r" % text)
        assert open(nb.page_path(bad)).read() == text
    with open(nb.page_path(bad), "wb") as f:            # not even text
        f.write(b"\xff\xfe\x80")
    assert bad in _opened(nb.path, bad).damaged
    os.unlink(nb.page_path(bad))                        # no file at all: an empty page, as ever
    again = _opened(nb.path, bad)
    assert not again.damaged
    again.save_page(bad)
    assert os.path.exists(nb.page_path(bad))


def _opened(path, pid):
    nb = model.open_notebook(path)
    nb.page(pid)
    return nb


def test_a_page_that_the_disk_does_not_give_is_not_written(tmp):
    nb = model.create(tmp, "Unreadable")
    pid = nb.page_ids[0]
    os.unlink(nb.page_path(pid))
    os.mkdir(nb.page_path(pid))                         # any OSError but "no such file"
    again = _opened(nb.path, pid)
    assert pid in again.damaged


def test_damaged_file_of_a_page_that_is_open_is_put_aside(tmp):
    nb = model.create(tmp, "Aside")
    pid = nb.page_ids[0]
    nb.page(pid)
    with open(nb.page_path(pid), "w") as f:
        f.write("{")
    names = [nb.set_aside(pid)]
    with open(nb.page_path(pid), "w") as f:
        f.write("{{")
    names.append(nb.set_aside(pid))
    nb.save_page(pid)
    assert len(set(names)) == 2
    folder = os.path.dirname(nb.page_path(pid))
    assert [open(os.path.join(folder, n)).read() for n in names] == ["{", "{{"]
    assert model.open_notebook(nb.path).page_ids == [pid]


def test_a_notebook_cannot_name_files_outside_its_folder(tmp):
    nb = model.create(tmp, "A")
    for bad in ("../../x", "assets/../../x", "/etc/passwd", "assets/.x", "pages/x", "", None):
        assert os.path.dirname(nb.asset_path(bad)) == os.path.join(nb.path, "assets")
        assert not os.path.exists(nb.asset_path(bad))
    assert model.clean_notebook({"pages": ["ab12", "../../x", ".x", "", 7]})["pages"] == ["ab12"]
