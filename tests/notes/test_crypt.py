"""Encrypted notebooks (kitenotes.crypt + model): nothing readable on disk,
merging without the password, pictures and PDFs sealed, password changes."""
import json
import os
import shutil
import subprocess
import sys

import cairo

from kitenotes import crypt, export, model, render, search

SECRET = "the quick brown fox"


def stroke(sid, x=0, t=1):
    return {"id": sid, "type": "stroke", "tool": "pen", "colour": "#c62828", "width": 50,
            "points": [x, 0, 128, x + 1234, 5678, 200], "t": t}


def text(sid, words, t=1):
    return {"id": sid, "type": "text", "x": 1000, "y": 2000, "w": 9000, "text": words, "size": 140,
            "bold": False, "colour": "#1b1b1f", "t": t}


def png_bytes(tmp):
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, 40, 20)
    cr = cairo.Context(surface)
    cr.set_source_rgb(0.1, 0.6, 0.2)
    cr.paint()
    path = os.path.join(tmp, "pic.png")
    surface.write_to_png(path)
    return open(path, "rb").read()


def pdf_file(tmp):
    path = os.path.join(tmp, "doc.pdf")
    surface = cairo.PDFSurface(path, 300, 400)
    cr = cairo.Context(surface)
    cr.show_text("hello pdf")
    surface.finish()
    return path


def folder_text(path):
    out = []
    for root, _dirs, files in os.walk(path):
        for name in files:
            with open(os.path.join(root, name), "rb") as f:
                out.append(f.read())
    return b"\n".join(out)


def test_new_encrypted_notebook_keeps_nothing_readable(tmp):
    nb = model.create(tmp, "Diary of secrets", password="hunter2!")
    pid = nb.page_ids[0]
    # a number long enough: "4321" is found by chance in what is not secret (ids, times, base64), as on 27 December 2026
    nb.page(pid)["items"] = [stroke("s1", 432198765), text("t1", SECRET)]
    nb.save_page(pid)
    nb.save_notebook()
    raw = folder_text(nb.path)
    assert b"Diary" not in raw and SECRET.encode() not in raw and b"432198765" not in raw and b"c62828" not in raw
    stored = json.loads(open(nb.page_path(pid), encoding="utf-8").read())["items"]
    assert {tuple(sorted(i)) for i in stored} == {("enc", "id", "t", "type")}

    again = model.open_notebook(nb.path)
    assert again.locked and again.title == "Locked notebook"
    try:
        again.unlock("wrong")
    except crypt.WrongPassword:
        pass
    else:
        raise AssertionError("a wrong password must not open it")
    again.unlock("hunter2!")
    assert again.title == "Diary of secrets"
    items = again.page(pid)["items"]
    assert items[0]["points"][0] == 432198765 and items[1]["text"] == SECRET


def test_unchanged_items_keep_their_ciphertext(tmp):
    nb = model.create(tmp, "Stable", password="pw")
    pid = nb.page_ids[0]
    nb.page(pid)["items"] = [stroke("a"), stroke("b", 500)]
    nb.save_page(pid)
    before = json.loads(open(nb.page_path(pid)).read())["items"]
    nb2 = model.open_notebook(nb.path)
    nb2.unlock("pw")
    page = nb2.page(pid)
    page["items"] = page["items"] + [stroke("c", 900)]
    nb2.save_page(pid)
    after = json.loads(open(nb2.page_path(pid)).read())["items"]
    assert after[0]["enc"] == before[0]["enc"] and after[1]["enc"] == before[1]["enc"]
    assert len(after) == 3


def test_merge_needs_no_password(tmp):
    nb = model.create(tmp, "Shared", password="pw")
    pid = nb.page_ids[0]
    nb.page(pid)["items"] = [stroke("a")]
    nb.save_page(pid)
    base = open(nb.page_path(pid)).read()
    nb.page(pid)["items"] = [stroke("a"), stroke("ours", 100)]
    nb.save_page(pid)
    ours = open(nb.page_path(pid)).read()
    nb.page(pid)["items"] = [stroke("a"), stroke("theirs", 200)]
    nb.save_page(pid)
    theirs = open(nb.page_path(pid)).read()
    merged = model.merge_texts(base, ours, theirs)       # no key anywhere here
    with open(nb.page_path(pid), "w") as f:
        f.write(merged)
    check = model.open_notebook(nb.path)
    check.unlock("pw")
    assert [i["id"] for i in check.page(pid)["items"]] == ["a", "ours", "theirs"]
    assert check.page(pid)["items"][2]["points"][0] == 200


def test_text_changed_on_both_keeps_both_while_locked(tmp):
    nb = model.create(tmp, "Both", password="pw")
    pid = nb.page_ids[0]
    nb.page(pid)["items"] = [text("t", "hello", t=1)]
    nb.save_page(pid)
    base = open(nb.page_path(pid)).read()
    nb.page(pid)["items"] = [text("t", "hello world", t=5)]
    nb.save_page(pid)
    ours = open(nb.page_path(pid)).read()
    nb.page(pid)["items"] = [text("t", "hello there", t=9)]
    nb.save_page(pid)
    theirs = open(nb.page_path(pid)).read()
    with open(nb.page_path(pid), "w") as f:
        f.write(model.merge_texts(base, ours, theirs))
    check = model.open_notebook(nb.path)
    check.unlock("pw")
    assert sorted(i["text"] for i in check.page(pid)["items"]) == ["hello there", "hello world"]


def test_merge_driver_runs_without_a_password(tmp):
    nb = model.create(tmp, "Driver", password="pw")
    pid = nb.page_ids[0]
    files = []
    for items in ([stroke("a")], [stroke("a"), stroke("b")], [stroke("a"), stroke("c")]):
        nb.page(pid)["items"] = items
        nb.save_page(pid)
        path = os.path.join(tmp, "v%d.json" % len(files))
        with open(path, "w") as f:
            f.write(open(nb.page_path(pid)).read())
        files.append(path)
    driver = os.path.join(os.path.dirname(os.path.dirname(crypt.__file__)), "kite-notes-merge")
    result = subprocess.run([sys.executable, driver, files[0], files[1], files[2]], capture_output=True)
    assert result.returncode == 0, result.stderr
    merged = json.loads(open(files[1]).read())
    assert [i["id"] for i in merged["items"]] == ["a", "b", "c"] and all("enc" in i for i in merged["items"])


def test_encrypt_existing_notebook_seals_pictures_and_pdfs(tmp):
    from kitenotes import pdfimport
    nb = pdfimport.import_pdf(tmp, pdf_file(tmp), title="Plain first")
    pid = nb.page_ids[0]
    pic = nb.add_asset(png_bytes(tmp), "png")
    nb.page(pid)["items"] = [{"id": "img", "type": "image", "asset": pic, "x": 0, "y": 0, "w": 4000, "h": 2000, "t": 1},
                             text("t1", SECRET)]
    nb.save_page(pid)
    old_assets = set(os.listdir(os.path.join(nb.path, "assets")))
    nb.encrypt("pw")
    assets = os.listdir(os.path.join(nb.path, "assets"))
    assert assets and all(a.endswith(".enc") for a in assets) and not (set(assets) & old_assets)
    assert SECRET.encode() not in folder_text(nb.path) and b"hello pdf" not in folder_text(nb.path)
    assert b"%PDF" not in folder_text(nb.path)
    locked = model.open_notebook(nb.path)
    assert locked.title == "Locked notebook"
    locked.unlock("pw")
    assert locked.title == "Plain first"
    render.forget_caches()
    image = [i for i in locked.page(pid)["items"] if i["type"] == "image"][0]
    assert render.pixbuf(locked.asset_path(image["asset"]), lambda: locked.asset_bytes(image["asset"])).get_width() == 40
    bg = locked.page(pid)["background"]["pdf"]
    assert render.pdf_document(locked.asset_path(bg), lambda: locked.asset_bytes(bg)).get_n_pages() == 1
    out = os.path.join(tmp, "out.pdf")
    export.export_pdf(locked, locked.page_ids, out)
    assert os.path.getsize(out) > 500


def test_change_password_and_remove_it(tmp):
    nb = model.create(tmp, "Moves", password="old")
    pid = nb.page_ids[0]
    pic = nb.add_asset(png_bytes(tmp), "png")
    nb.page(pid)["items"] = [stroke("a", 77), {"id": "img", "type": "image", "asset": pic, "x": 0, "y": 0,
                                              "w": 10, "h": 10, "t": 1}]
    nb.save_page(pid)
    nb.change_password("new")
    reopened = model.open_notebook(nb.path)
    for wrong in ("old",):
        try:
            reopened.unlock(wrong)
        except crypt.WrongPassword:
            pass
        else:
            raise AssertionError("the old password must stop working")
    reopened.unlock("new")
    assert reopened.page(pid)["items"][0]["points"][0] == 77
    img = reopened.page(pid)["items"][1]["asset"]
    assert reopened.asset_bytes(img)[:4] == b"\x89PNG"
    assert len(os.listdir(os.path.join(nb.path, "assets"))) == 1       # the old sealed file went
    reopened.decrypt()
    plain = model.open_notebook(nb.path)
    assert not plain.encrypted and plain.title == "Moves"
    assert plain.page(pid)["items"][0]["points"][0] == 77
    assert plain.asset_bytes(plain.page(pid)["items"][1]["asset"])[:4] == b"\x89PNG"


def test_search_skips_locked_notebooks(tmp):
    nb = model.create(tmp, "Hidden", password="pw")
    pid = nb.page_ids[0]
    nb.page(pid)["items"] = [text("t", "find the treasure")]
    nb.save_page(pid)
    open_nb = model.create(tmp, "Open")
    open_nb.page(open_nb.page_ids[0])["items"] = [text("u", "treasure map")]
    open_nb.save_page(open_nb.page_ids[0])
    assert [r["title"] for r in search.search(tmp, "treasure")] == ["Open"]
    assert search.search(tmp, "Hidden") == []
    key = model.open_notebook(nb.path).unlock("pw")
    titles = sorted(r["title"] for r in search.search(tmp, "treasure", keys={nb.id: key}))
    assert titles == ["Hidden", "Open"]


def _fail_on_second_page(nb):
    """Make the second page write fail (a full disk), once."""
    calls = {"n": 0}
    real = nb.save_page

    def save_page(pid):
        calls["n"] += 1
        if calls["n"] == 2:
            raise OSError(28, "No space left on device")
        return real(pid)
    nb.save_page = save_page


def test_encrypt_interrupted_still_opens_with_the_password(tmp):
    nb = model.create(tmp, "Half way")
    first = nb.page_ids[0]
    second = nb.add_page()
    nb.page(first)["items"] = [stroke("a", 11)]
    nb.page(second)["items"] = [stroke("b", 22)]
    nb.save_page(first)
    nb.save_page(second)
    _fail_on_second_page(nb)
    try:
        nb.encrypt("pw-half-way")
    except OSError:
        pass
    again = model.open_notebook(nb.path)
    assert again.encrypted
    again.unlock("pw-half-way")
    assert again.title == "Half way"
    assert again.page(first)["items"][0]["points"][0] == 11 and again.page(second)["items"][0]["points"][0] == 22


def test_password_change_interrupted_opens_with_the_new_password(tmp):
    nb = model.create(tmp, "Changing", password="old-password")
    first = nb.page_ids[0]
    second = nb.add_page()
    pic = nb.add_asset(png_bytes(tmp), "png")
    nb.page(first)["items"] = [stroke("a", 11), {"id": "img", "type": "image", "asset": pic, "x": 0, "y": 0,
                                                "w": 10, "h": 10, "t": 1}]
    nb.page(second)["items"] = [stroke("b", 22)]
    nb.save_page(first)
    nb.save_page(second)
    _fail_on_second_page(nb)
    try:
        nb.change_password("new-password")
    except OSError:
        pass
    again = model.open_notebook(nb.path)
    try:
        again.unlock("old-password")
    except crypt.WrongPassword:
        pass
    else:
        raise AssertionError("the old password must not open it")
    again.unlock("new-password")
    assert again.title == "Changing"
    assert again.page(first)["items"][0]["points"][0] == 11 and again.page(second)["items"][0]["points"][0] == 22
    for item in again.page(first)["items"]:
        if item["type"] == "image":
            assert again.asset_bytes(item["asset"])[:4] == b"\x89PNG"
    # the next complete change finishes cleanly; no former password opens it
    again.change_password("third-password")
    final = model.open_notebook(nb.path)
    for former in ("old-password", "new-password"):
        try:
            final.unlock(former)
        except crypt.WrongPassword:
            continue
        raise AssertionError("a former password must not open it")
    final.unlock("third-password")
    assert final.page(second)["items"][0]["points"][0] == 22


def test_a_key_that_no_longer_fits_is_refused(tmp):
    nb = model.create(tmp, "Moved on", password="first-pw")
    key = nb.codec.key
    other = model.open_notebook(nb.path)       # the other computer changes the password
    other.unlock("first-pw")
    other.change_password("second-pw")
    here = model.open_notebook(nb.path)
    assert not here.key_fits(key)
    try:
        here.use_key(key)
    except crypt.WrongPassword:
        pass
    else:
        raise AssertionError("a stale key must not be used")
    # removed on the other computer: saving here writes plain items, never "enc" ones without settings
    other.decrypt()
    plain = model.open_notebook(nb.path)
    plain.codec = crypt.ItemCodec(key, plain.id)
    pid = plain.page_ids[0]
    plain.page(pid)["items"] = [stroke("z", 5)]
    plain.save_page(pid)
    assert '"enc"' not in open(plain.page_path(pid)).read()


def test_same_picture_on_two_computers_is_the_same_file(tmp):
    nb = model.create(tmp, "Pictures", password="pw-pictures")
    data = png_bytes(tmp)
    a = nb.add_asset(data, "png")
    first = open(nb.asset_path(a), "rb").read()
    os.unlink(nb.asset_path(a))
    b = nb.add_asset(data, "png")
    assert a == b and open(nb.asset_path(b), "rb").read() == first


def test_swapped_ciphertext_does_not_open(tmp):
    nb = model.create(tmp, "Bound", password="pw-bound")
    pid = nb.page_ids[0]
    nb.page(pid)["items"] = [stroke("s", 1), text("t", SECRET)]
    nb.save_page(pid)
    page = json.loads(open(nb.page_path(pid)).read())
    page["items"][0]["enc"], page["items"][1]["enc"] = page["items"][1]["enc"], page["items"][0]["enc"]
    with open(nb.page_path(pid), "w") as f:
        f.write(model.dumps_page(page))
    again = model.open_notebook(nb.path)
    again.unlock("pw-bound")
    items = again.page(pid)["items"]
    assert all("enc" in i for i in items)      # kept as stored, not decoded into the wrong kind


def test_written_offline_with_a_former_password_still_opens(tmp):
    """The other computer was away while the password changed twice; its pages
    then come in with a pull."""
    nb = model.create(tmp, "Away", password="first-pw")
    pid = nb.page_ids[0]
    pic = nb.add_asset(png_bytes(tmp), "png")
    picture = {"id": "img", "type": "image", "asset": pic, "x": 0, "y": 0, "w": 10, "h": 10, "t": 1}
    nb.page(pid)["items"] = [picture]
    nb.save_page(pid)
    away = os.path.join(tmp, "away")
    shutil.copytree(nb.path, away)
    other = model.open_notebook(away)
    other.unlock("first-pw")
    other.page(pid)["items"] = [dict(picture, x=500, t=2), stroke("offline", 33)]      # moved, and written beside it
    other.save_page(pid)
    nb.change_password("second-pw")
    nb.change_password("third-pw")
    shutil.copy(other.page_path(pid), nb.page_path(pid))
    here = model.open_notebook(nb.path)
    here.unlock("third-pw")
    items = {i["id"]: i for i in here.page(pid)["items"]}
    assert items["offline"]["points"][0] == 33 and items["img"]["x"] == 500
    assert here.asset_bytes(items["img"]["asset"])[:4] == b"\x89PNG"
    raw = model.read_json(os.path.join(nb.path, "notebook.json"))
    assert pic not in str(raw)                  # the file names stand there sealed
    here.save_page(pid)                         # saved again: under the new key only
    params = dict(here.data["encryption"])
    params.pop("previous"), params.pop("older")
    here.data["encryption"] = params
    here.use_key(here.codec.key)
    assert not any("enc" in i for i in here.page(pid)["items"])


def test_a_picture_moved_before_the_password_reached_this_computer(tmp):
    nb = model.create(tmp, "Plain first")
    pid = nb.page_ids[0]
    pic = nb.add_asset(png_bytes(tmp), "png")
    picture = {"id": "img", "type": "image", "asset": pic, "x": 0, "y": 0, "w": 10, "h": 10, "t": 1}
    nb.page(pid)["items"] = [picture]
    nb.save_page(pid)
    nb.encrypt("a-password")
    model.write_text(nb.page_path(pid), model.dumps_page({"id": pid, "items": [dict(picture, x=700, t=2)]}))
    here = model.open_notebook(nb.path)
    here.unlock("a-password")
    item = here.page(pid)["items"][0]
    assert item["x"] == 700 and here.asset_bytes(item["asset"])[:4] == b"\x89PNG"


def test_a_password_is_not_changed_around_a_damaged_page(tmp):
    nb = model.create(tmp, "Broken", password="first-pw")
    second = nb.add_page()
    with open(nb.page_path(second), "w") as f:
        f.write('{"items": [')
    again = model.open_notebook(nb.path)
    again.unlock("first-pw")
    for change in (lambda: again.change_password("second-pw"), again.decrypt):
        try:
            change()
        except model.DamagedPage as e:
            assert "Page 2" in str(e)
        else:
            raise AssertionError("it went on without the page")
    model.open_notebook(nb.path).unlock("first-pw")
    assert open(nb.page_path(second)).read() == '{"items": ['


def test_a_password_change_is_no_change_of_every_item(tmp):
    """One computer changes the password while the other, offline, deletes one
    text, moves another and copies a PDF page: the merge takes just that."""
    nb = model.create(tmp, "Two computers", password="one")
    pdf = nb.add_asset(b"%PDF pretend", "pdf")
    pid = nb.add_page(background={"pdf": pdf, "page": 0, "w": 21000, "h": 29700})
    nb.page(pid)["items"] = [text("stay", "stays", t=5), text("gone", "deleted", t=5), text("moved", "moved", t=5)]
    nb.save_page(pid)
    nb.save_notebook()
    base = os.path.join(tmp, "base")
    there = os.path.join(tmp, "other", nb.id)
    shutil.copytree(nb.path, base)
    shutil.copytree(nb.path, there)
    other = model.open_notebook(there)
    other.unlock("one")
    copied = other.duplicate_page(pid)
    other.page(pid)["items"] = [dict(i, x=4000, t=9) if i["id"] == "moved" else i
                                for i in other.page(pid)["items"] if i["id"] != "gone"]
    other.save_page(pid)
    other.save_notebook()
    nb.change_password("two")

    def read(folder, rel):
        with open(os.path.join(folder, rel), encoding="utf-8") as f:
            return f.read()
    for ours, theirs in ((nb.path, there), (there, nb.path)):
        merged = os.path.join(tmp, "merged-" + os.path.basename(os.path.dirname(ours)), nb.id)
        shutil.copytree(nb.path, merged)
        shutil.copy(os.path.join(there, "pages", copied + ".json"), os.path.join(merged, "pages"))
        for rel in ("notebook.json", "pages/%s.json" % pid):
            model.write_text(os.path.join(merged, rel),
                             model.merge_texts(read(base, rel), read(ours, rel), read(theirs, rel)))
        check = model.open_notebook(merged)
        check.unlock("two")
        assert [(i["text"], i["x"]) for i in check.page(pid)["items"]] == \
            [("stays", nb.page(pid)["items"][0]["x"]), ("moved", 4000)]
        assert check.asset_bytes(check.page(copied)["background"]["pdf"]) == b"%PDF pretend"


def test_merge_keeps_what_can_be_opened():
    """The password was taken off on one computer: a text changed under it
    offline must not take the place of the readable one without a copy."""
    base = {"id": "a", "type": "text", "t": 1, "enc": "old"}
    sealed, plain = dict(base, t=9, enc="new"), text("a", "readable", t=1)
    merged = model._merge_items([base], [sealed], [plain])
    assert sorted("enc" in i for i in merged) == [False, True]
    assert model._merge_items([base], [], [plain]) == []        # deleted offline: stays deleted


def test_encrypting_a_strangers_notebook_deletes_nothing_outside(tmp):
    mine = os.path.join(tmp, "mine.jpg")
    with open(mine, "wb") as f:
        f.write(b"mine")
    nb = model.create(tmp, "From somebody")
    pid = nb.page_ids[0]
    nb.page(pid)["items"] = [{"id": "p", "type": "image", "asset": "../mine.jpg", "x": 0, "y": 0, "w": 9, "h": 9, "t": 1}]
    nb.save_page(pid)
    nb = model.open_notebook(nb.path)
    assert nb.asset_bytes("../mine.jpg") is None
    nb.encrypt("pw")
    with open(mine, "rb") as f:
        assert f.read() == b"mine"
