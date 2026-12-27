"""Forms and signatures in Preview (27 December 2026): reading a PDF's fields, filling them in, saving them so that other
programs see the same, and the marks and signatures that are put on a page. The PDFs are written by formpdf.py. The
windows run in a compositor without a screen, as in test_print.py. In a desk, with no Preview open:
    tests/desk/desk up NAME --bind $PWD/tests:/tests --bind $PWD/packages:/packages
    tests/desk/desk sh NAME 'PYTHONPATH=/usr/lib/kite/apps:/usr/lib/kite/ui python3 /tests/shell/test_preview_forms.py fill'"""
import json
import os
import shutil
import stat
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import formpdf  # noqa: E402
import test_print  # noqa: E402
from test_print import poppler, program, pytest, until  # noqa: E402

from kiteapps import pdffile, pdfform, preview as pv, signatures  # noqa: E402

DATE = "D:20261227120000Z"
WORDS = {"name": "Żółć 日本 €–’", "email": "ann@example.com", "code": "日本AB", "auto": "مرحبا بالعالم", "city": "Łódź", "country": 2,
         "remarks": "A long line that has to go on in the next one, as it is long\nعربي مرحبا 😀", "languages": (1, 3)}
INK = ("ink", (100.0, 40.0), (((2.0, 20.0, 3.0), (50.0, 2.0, 3.0), (98.0, 38.0, 3.0)),))


def write(folder, name, data):
    path = os.path.join(str(folder), name)
    with open(path, "wb") as f:
        f.write(data)
    return path


def doc(path, password=None):
    return poppler().Document.new_from_file("file://" + path, password)


def fields(form):
    """{name: field}, the first of each name."""
    out = {}
    for f in form.fields():
        out.setdefault(f.name.split(".")[-1], f)
    return out


def picture(document, n=0, draw=None, scale=1.3):
    import cairo
    page = document.get_page(n)
    w, h = page.get_size()
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, int(w * scale), int(h * scale))
    cr = cairo.Context(surface)
    cr.set_source_rgb(1, 1, 1)
    cr.paint()
    cr.scale(scale, scale)
    page.render(cr)
    if draw:
        draw(cr)
    surface.flush()
    return surface


def unlike(a, b):
    """How many dots are not nearly the same."""
    return sum(abs(x - y) > 70 for x, y in zip(bytes(a.get_data())[::4], bytes(b.get_data())[::4]))


def filled(path, out, words, marks=()):
    """The PDF at PATH with WORDS ({name: value}) in its form and MARKS on its pages, saved as Preview does it: the form,
    its values, and what the pages looked like in the window."""
    d = doc(path)
    form = pdfform.read(d, path)
    known = fields(form)
    values = {known[k].group: (v(form) if callable(v) else v) for k, v in words.items()}
    pdfform.put(d, form, values)
    shown = []
    for n in range(d.get_n_pages()):
        def draw(cr, n=n):
            pdfform.draw_values(cr, form, values, n)
            for page, mark in marks:
                if page == n and mark[0] in pdfform.PLACED:
                    pdfform.draw_mark(cr, mark)
        shown.append(picture(d, n, draw))
    d.save("file://" + out + ".1")
    sizes = {n: tuple(d.get_page(n).get_size()) for n in range(d.get_n_pages())}
    pdffile.update(out + ".1", pdfform.changes(pdffile.objects(out + ".1"), marks, sizes, DATE, form, values), out)
    return form, values, shown


def sound(path):
    r = subprocess.run(["qpdf", "--check", path], capture_output=True, text=True)
    return r.returncode == 0, r.stdout + r.stderr


# ----------------------------------------------------------- reading a form --
def test_what_is_known_of_the_fields(tmp_path):
    path = write(tmp_path, "a.pdf", formpdf.ordinary().done())
    form = pdfform.read(doc(path), path)
    f = fields(form)
    assert [x.name for x in form.pages[0]][:5] == ["name", "email", "code", "remarks", "secret"]          # the document's order
    assert f["name"].words() == "Your full name" and f["name"].required and not f["email"].required
    assert (f["email"].align, f["auto"].align, f["auto"].size, f["auto"].colour) == (1, 2, 0, (0, 0, 1))
    assert f["code"].comb and f["code"].maxlen == 8 and f["remarks"].multiline and f["secret"].password and f["number"].readonly
    assert f["news"].on == "/On it is" and f["news"].value == 0 and f["terms"].value == f["terms"].id
    assert f["country"].exports == ["DE", "FR", "ID"] and f["country"].options[f["country"].value] == "France"
    assert f["city"].editable and not f["country"].editable and f["languages"].several and f["signature"].kind == "sign"
    x, y, w, h = f["name"].area
    assert (round(x), round(y), round(w), round(h)) == (160, 82, 240, 20)                                    # from the top left
    path = write(tmp_path, "b.pdf", formpdf.nested().done())
    form = pdfform.read(doc(path), path)
    assert [x.name for x in form.pages[0]] == ["form1.person.first", "form1.person.last", "both"]
    assert len(form.groups["text:both"]) == 2 and form.pages[1][0].value == "twice" and form.pages[1][0].maxlen == 12
    assert form.pages[0][0].words() == "first"                          # not its parent's "About you", which all of them would have


def test_the_order_of_tab_by_rows(tmp_path):
    f = formpdf.Form(tabs="/Tabs /R")
    for name, x, y in (("d", 300, 600), ("a", 50, 702), ("c", 50, 600), ("b", 300, 700)):
        f.text((x, y, x + 100, y + 20), name)
    path = write(tmp_path, "a.pdf", f.done())
    assert [x.name for x in pdfform.read(doc(path), path).pages[0]] == ["a", "b", "c", "d"]


def test_a_pdf_without_a_form_costs_nothing(tmp_path, monkeypatch):
    path = str(tmp_path / "a.pdf")
    test_print.make_pdf(path, [test_print.A4] * 3)
    monkeypatch.setattr(pdffile, "objects", lambda *_a, **_k: pytest.fail("the file was taken apart"))
    assert pdfform.read(doc(path), path) is None


@pytest.mark.parametrize("kind", sorted(formpdf.DAMAGED))
def test_a_damaged_form_ends_nothing(tmp_path, kind):
    path = write(tmp_path, "a.pdf", formpdf.damaged(kind))
    form = pdfform.read(doc(path), path)
    assert form is None or form.fields() == [] or form.groups
    info = pdffile.objects(path)
    pdfform.widgets(info)
    pdfform.changes(info, [(0, ("sign", "#1C1C1C", ((10, 10, 100, 40),), "", (INK, 0)))], {0: (595, 842)}, DATE, form, {})


def test_scripts_are_not_run_but_said(tmp_path):
    f = formpdf.Form()
    f.text((100, 700, 300, 720), "day", entries="/AA << /F << /S /JavaScript /JS (AFDate_FormatEx\\(\"dd/mm/yyyy\"\\);) >> >>")
    path = write(tmp_path, "a.pdf", f.done())
    form = pdfform.read(doc(path), path)
    assert form.fields()[0].words() == "day (dd/mm/yyyy)" and not form.calculates
    f = formpdf.Form()
    f.text((100, 600, 300, 620), "sum", entries="/AA << /C << /S /JavaScript /JS (AFSimple_Calculate\\(\"SUM\", 1\\);) >> >>")
    path = write(tmp_path, "b.pdf", f.done())
    assert pdfform.read(doc(path), path).calculates


def test_adobes_own_kind_of_form(tmp_path):
    f = formpdf.Form(words="Please wait... Adobe Reader", form="/XFA (x)")
    path = write(tmp_path, "a.pdf", f.done())
    assert pdfform.read(doc(path), path).xfa == "only"
    f = formpdf.ordinary(form="/XFA (x)")                               # beside an ordinary form: it goes, with the old values
    path, out = write(tmp_path, "b.pdf", f.done()), str(tmp_path / "c.pdf")
    form, values, _shown = filled(path, out, {"email": "new"})
    assert form.xfa == "too" and pdfform.needs_changes(form, values)
    assert "/XFA" not in pdfform.the_form(pdffile.objects(out)["qpdf"][1])[2]


def test_what_whoever_made_it_allows(tmp_path):
    path = write(tmp_path, "a.pdf", formpdf.ordinary().done())
    got = {}
    for name, args in (("none", ("--form=n", "--annotate=n")), ("form", ("--modify=form",)), ("all", ())):
        out = str(tmp_path / (name + ".pdf"))
        subprocess.run(["qpdf", "--encrypt", "", "own", "256", *args, "--", path, out], check=True)
        got[name] = pdfform.permissions(doc(out))
    assert got == {"none": {"fill": False, "mark": False}, "form": {"fill": True, "mark": False}, "all": {"fill": True, "mark": True}}


# ------------------------------------------------------- filling in, saving --
@pytest.mark.parametrize("name", ["ordinary", "turned", "offset"])
def test_saved_as_it_was_seen(tmp_path, name):
    """The values come back from the file, and any program draws what the window showed: also letters that the form's
    font does not have, on a page that is turned in the file, and on one that does not begin at 0, 0."""
    path, out = write(tmp_path, "a.pdf", formpdf.FILES[name]().done()), str(tmp_path / "b.pdf")
    words = dict(WORDS, news=lambda form: fields(form)["news"].id, colour=lambda form: form.groups[fields(form)["colour"].group][2].id)
    marks = [(0, ("text", "#1C1C1C", ((60, 520) + pdfform.text_size("Free words\nمرحبا 日本 😀", 14),), "Free words\nمرحبا 日本 😀", (14, 0))),
             (0, ("sign", "#1B3F9C", ((60, 420, 40, 100),), "", (INK, 90)))]
    form, _values, shown = filled(path, out, words, marks)
    assert unlike(shown[0], picture(doc(out))) < 1200, name             # (smoothing at the letters' edges)
    assert unlike(shown[0], picture(doc(path))) > 4000                  # and it is not the empty form
    again = pdfform.read(doc(out), out)
    got = fields(again)
    for key, value in WORDS.items():
        assert got[key].value == value, key
    assert got["news"].value == got["news"].id and got["number"].value == "A-1001"
    assert got["colour"].value == [f.id for f in again.groups[got["colour"].group]][2]
    assert sound(out)[0], sound(out)[1]
    assert os.path.getsize(out) < 300000                                # the letters that are used, not all of a font
    assert [f.kind for f in again.fields()] == [f.kind for f in form.fields()]


def test_odd_forms(tmp_path):
    path, out = write(tmp_path, "a.pdf", formpdf.odd().done()), str(tmp_path / "b.pdf")
    form = pdfform.read(doc(path), path)
    f = fields(form)
    assert "hidden" not in f and f["side"].turn == 270 and "Größe 日本" in f and f[""].words() == "Field"
    twin, unison = form.groups[f["twin"].group], form.groups[f["unison"].group]
    assert [form.is_on(b, twin[0].id) for b in twin] == [True, True]                    # one state's name: on together
    assert [form.is_on(b, unison[0].id) for b in unison] == [True, True, False]
    either = form.groups[f["either"].group]
    assert [form.is_on(b, either[1].id) for b in either] == [False, True]
    names = [n for n, x in f.items() if x.kind == "text"]
    words = {n: "Text " + str(k) for k, n in enumerate(names)}
    words.update(side="日本", nolooks=f["nolooks"].id, twin=twin[1].id, unison=unison[1].id, either=either[1].id)
    _form, _values, shown = filled(path, out, words)
    got = pdfform.read(doc(out), out)
    for n in names:
        assert {x.value for x in got.fields() if x.name.split(".")[-1] == n} == {words[n]}, n               # "same" both times
    assert unlike(shown[0], picture(doc(out))) < 1200
    objects = pdffile.objects(out)["qpdf"][1]
    assert not any("/RV" in (o.get("value") or {}) for o in objects.values() if isinstance(o.get("value"), dict))
    d = doc(out)
    on = {x.id: d.get_form_field(x.id).button_get_state() for x in got.fields() if x.kind in ("check", "radio")}
    assert [on[b.id] for b in twin + unison + either] == [True, True, True, True, False, False, True]


def test_nothing_else_is_lost(tmp_path):
    """Bookmarks, attachments, links, tags, the title and somebody else's note are there after filling in, signing, and
    after moving and deleting pages; what was on a deleted page is not in the file any more."""
    f = formpdf.ordinary(pages=3)
    top = f.add("")
    mark = f.add("<< /Title (Chapter) /Parent %d 0 R /Dest [%d 0 R /Fit] >>" % (top, f.pages[1]))
    f.put(top, "<< /Type /Outlines /First %d 0 R /Last %d 0 R /Count 1 >>" % (mark, mark))
    title = f.add("<< /Title (My title) >>")
    f.annots[0].append(f.add("<< /Type /Annot /Subtype /Link /Rect [0 0 50 50] /A << /S /URI /URI (http://example.org/) >> >>"))
    f.annots[0].append(f.add("<< /Type /Annot /Subtype /Text /Rect [0 60 20 80] /Contents (a note) >>"))
    f.root_more = "/Outlines %d 0 R /Lang (en-GB) /MarkInfo << /Marked true >>" % top
    path = write(tmp_path, "a.pdf", f.done("/Info %d 0 R" % title))
    (tmp_path / "x.txt").write_text("attached")
    subprocess.run(["qpdf", path, "--add-attachment", str(tmp_path / "x.txt"), "--", str(tmp_path / "b.pdf")], check=True)
    out = str(tmp_path / "c.pdf")
    filled(str(tmp_path / "b.pdf"), out, {"name": "日本", "email": "x"}, [(0, ("sign", "#1C1C1C", ((10, 10, 100, 40),), "", (INK, 0)))])
    moved = str(tmp_path / "d.pdf")
    subprocess.run(pv.qpdf_args(((0, 2, 0), (0, 0, 90)), [out], moved), check=True)

    def has(path):
        info = json.loads(subprocess.run(["qpdf", "--json=2", path], capture_output=True, text=True, check=True).stdout)
        whole = json.dumps(info["qpdf"][1])
        return [o["title"] for o in info["outlines"]], list(info["attachments"]), "u:My title" in whole, "http://example.org/" in whole, \
            "u:a note" in whole, '"/Marked": true' in whole, len(info["acroform"]["fields"])
    assert has(out) == (["Chapter"], ["x.txt"], True, True, True, True, 17)
    assert has(moved) == (["Chapter"], ["x.txt"], True, True, True, True, 17)
    assert [p[2].split(",")[1].strip()[:6] for p in test_print.read(moved)] == ["page 3", "page 1"]
    plain = subprocess.run(["qpdf", "--qdf", "--object-streams=disable", moved, "-"], capture_output=True, check=True).stdout
    assert b"page 2) Tj" not in plain and b"page 1) Tj" in plain


def test_marks_on_a_page_that_is_turned_in_the_file(tmp_path):
    """A highlight was saved a quarter of a turn away from its words there."""
    for turn in (0, 90, 180, 270):
        path, out = write(tmp_path, "a.pdf", formpdf.Form(rotate=turn, box=(30, 40)).done()), str(tmp_path / "b.pdf")
        d = doc(path)
        size = tuple(d.get_page(0).get_size())
        found = d.get_page(0).find_text("form")[0]
        rect = pv.pdf_to_view(found.x1, found.y1, found.x2, found.y2, size[1], 1.0)
        info = pdffile.objects(path)
        pdffile.update(path, pdfform.changes(info, [(0, ("highlight", "#FFE066", (rect,), ""))], {0: size}, DATE), out)
        surface = picture(doc(out), scale=1)
        data, dots = bytes(surface.get_data()), []
        for y in range(int(rect[1]) + 1, int(rect[1] + rect[3]) - 1):
            row = data[y * surface.get_stride():]
            dots += [row[x * 4 + 2] > 200 and row[x * 4] < 150 for x in range(int(rect[0]) + 1, int(rect[0] + rect[2]) - 1)]
        assert sum(dots) > len(dots) * 0.4, (turn, sum(dots), len(dots))     # yellow between its letters


def test_the_value_is_the_fields(tmp_path):
    """Whoever reads the form from the top finds what was filled in, not the old value: also where a field is shown
    twice, and of two options that are kept under one word the one that was chosen."""
    path, out = write(tmp_path, "a.pdf", formpdf.nested().done()), str(tmp_path / "b.pdf")
    filled(path, out, {"both": "new"})
    objects = pdffile.objects(out)["qpdf"][1]
    top = next(o["value"] for o in objects.values() if isinstance(o.get("value"), dict) and o["value"].get("/T") == "u:both")
    assert top["/V"] == "u:new" and not any("/V" in objects["obj:" + k]["value"] for k in top["/Kids"])
    assert [f.value for f in pdfform.read(doc(out), out).groups["text:both"]] == ["new", "new"]
    f = formpdf.Form()
    f.choice((100, 700, 300, 720), "town", [("X", "First"), ("X", "Second")])
    path = write(tmp_path, "c.pdf", f.done())
    filled(path, out, {"town": 1})
    assert fields(pdfform.read(doc(out), out))["town"].value == 1


@pytest.mark.parametrize("first", ["", "/FT /Zz", "/FT /Tx /Kids []", "/FT /Tx"])
def test_a_value_goes_into_its_own_field(tmp_path, first):
    """Also behind a place on the page that Poppler does not count as qpdf does."""
    path, out = write(tmp_path, "a.pdf", formpdf.shifted(first).done()), str(tmp_path / "b.pdf")
    f = fields(pdfform.read(doc(path), path))
    assert f["first"].required and f["second"].comb and not f["first"].comb and not f["first"].unsure
    filled(path, out, {"first": "日本", "second": "日"})
    kept = {o["value"]["/T"]: o["value"].get("/V") for o in pdffile.objects(out)["qpdf"][1].values()
            if isinstance(o.get("value"), dict) and "/Rect" in o["value"] and "/T" in o["value"]}
    assert kept["u:first"] == "u:日本" and kept["u:second"] == "u:日" and not kept["u:none"], kept


def test_one_place_on_two_pages(tmp_path):
    f = formpdf.Form(pages=2)
    f.text((100, 740, 300, 760), "own", page=1)
    f.annots[1].insert(0, f.text((100, 700, 300, 720), "shared"))
    path, out = write(tmp_path, "a.pdf", f.done()), str(tmp_path / "b.pdf")
    form = pdfform.read(doc(path), path)
    f = fields(form)
    if not f["shared"].unsure:
        filled(path, out, {"shared": "日本", "own": "日"})
        got = {x.name: x.value for x in pdfform.read(doc(out), out).fields()}
        assert got == {"shared": "日本", "own": "日"}
    assert not f["own"].unsure


def test_where_two_readings_differ_nothing_is_filled_in(tmp_path):
    f = formpdf.Form()
    f.text((100, 700, 300, 720), "a")
    f.text((100, 700, 300, 720), "a")                                   # two fields, one place, one name: which is it?
    f.text((100, 600, 300, 620), "b")
    path = write(tmp_path, "a.pdf", f.done())
    form = pdfform.read(doc(path), path)
    assert [(x.name, x.unsure, x.readonly) for x in form.fields()] == [("a", True, True), ("a", True, True), ("b", False, False)] and form.partly
    good = write(tmp_path, "b.pdf", formpdf.ordinary().done())          # and an ordinary one is known whole
    assert not pdfform.read(doc(good), good).partly
    info = pdffile.objects(good)
    form = pdfform.read(doc(good), good)
    name = fields(form)["name"]
    name.place = (0, 0, 1, 1)
    with pytest.raises(RuntimeError):
        pdfform.changes(info, [], {}, DATE, form, {name.group: "日本"})


def test_many_small_objects_can_be_saved(tmp_path):
    """The less room a handbook takes on the disk, the less memory it got."""
    path = write(tmp_path, "a.pdf", formpdf.many_objects(400, 60, True).done())
    packed, out = str(tmp_path / "b.pdf"), str(tmp_path / "c.pdf")
    subprocess.run(["qpdf", "--object-streams=generate", "--recompress-flate", "--compression-level=9", path, packed], check=True)
    whole = pdfform.read(doc(packed), packed)
    assert not whole.partly and fields(whole)["name"].required
    # too much to be read whole: what belongs to the form is
    look = pdffile.objects
    try:
        def too_much(*_a, **_k):
            raise pdffile.TooMuch("x")
        pdffile.objects = too_much
        form = pdfform.read(doc(packed), packed)
        assert not form.partly and fields(form)["name"].required and fields(form)["name"].words() == "Your name" and fields(form)["code"].comb
        pdffile.part, part = too_much, pdffile.part
        try:
            form = pdfform.read(doc(packed), packed)
        finally:
            pdffile.part = part
        assert form.partly and form.simple                              # and that is said
    finally:
        pdffile.objects = look
    # what is known for a mark on one page: not all the links
    assert len(pdffile.part(packed, None, [5])["qpdf"][1]) < 10
    # saving has room() to itself, and none is needed without a form
    seen, run = [], subprocess.Popen

    def popen(command, **more):
        seen.append(command[1])
        return run(command, **more)
    subprocess.Popen = popen
    try:
        with pdffile.room(None):
            pdffile.qpdf([packed, out])
        with pdffile.room(pdffile.plenty()):
            pdffile.qpdf([packed, out])
        pdffile.qpdf([packed, out])
    finally:
        subprocess.Popen = run
    assert seen[0] == "--as=unlimited" and int(seen[1][5:]) >= 1 << 30 and int(seen[2][5:]) < 1 << 30
    assert int(seen[2][5:]) > (256 << 20) + 40 * os.path.getsize(packed) + 4096 * 20000


def test_a_new_date_is_no_change(tmp_path):
    path = write(tmp_path, "a.pdf", formpdf.ordinary().done())
    held = pdffile.Held(path)
    os.utime(path, (5, 5))
    assert not held.touched() and held.whereabouts(path) == ("same", path)
    shutil.copyfile(path, path + ".new")                                # the same again, as a program that syncs puts it there
    os.replace(path + ".new", path)
    assert held.whereabouts(path) == ("same", path)
    time.sleep(0.05)                                                    # (a date is no finer than some thousandths of a second)
    with open(path, "r+b") as f:
        f.seek(300)
        f.write(b"X")
    assert held.whereabouts(path) == ("other", path)
    held = pdffile.Held(path)
    time.sleep(0.05)
    with open(path, "r+b") as f:
        f.seek(400)
        f.write(b"X")
    assert held.touched()


def test_a_large_file_is_compared_whole(tmp_path):
    """A change that no sample meets: of the same size, somewhere in the middle; before and after a Save of ours."""
    path = write(tmp_path, "a.pdf", bytes(20 << 20))
    for how in ("in place", "another", "after a save", "a date"):
        held = pdffile.Held(path)
        if how != "another":
            held.keep()
        if how == "after a save":
            shutil.copyfile(path, path + ".s")
            os.replace(path + ".s", path)
            held.written(path)
        time.sleep(0.05)
        if how == "another":
            shutil.copyfile(path, path + ".n")
            os.replace(path + ".n", path)
        if how == "a date":
            os.utime(path, (5, 5))
        else:
            with open(path, "r+b") as f:
                f.seek((20 << 20) // 17 * 5 + (1 << 19))
                f.write(how[-1:].encode())
        assert held.whereabouts(path, quick=True) == ("date", path), how
        assert held.whereabouts(path) == ("same" if how == "a date" else "other", path), how


def test_a_visible_box_larger_than_the_page(tmp_path):
    f = formpdf.Form()
    path = write(tmp_path, "a.pdf", f.done().replace(b"/Rotate 0 /", b"/CropBox [-50 -50 700 900] /"))
    d, out = doc(path), str(tmp_path / "b.pdf")
    size = tuple(d.get_page(0).get_size())
    pdffile.update(path, pdfform.changes(pdffile.objects(path), [(0, ("sign", "#1C1C1C", ((200, 300, 100, 40),), "", (INK, 0)))],
                                         {0: size}, DATE), out)
    seen = picture(d, 0, lambda cr: pdfform.draw_mark(cr, ("sign", "#1C1C1C", ((200, 300, 100, 40),), "", (INK, 0))))
    assert unlike(seen, picture(doc(out))) < 60


def test_a_small_file_does_not_take_the_memory(tmp_path):
    path = bomb(tmp_path)
    assert os.path.getsize(path) < 50000
    out = pdffile.Nameless()
    with pytest.raises(pdffile.TooMuch):                                # (qpdf leaves things out then, and ends well)
        pdffile.qpdf(["--preserve-unreferenced", path, out.path])
    with pytest.raises(pdffile.TooMuch):
        pdffile.objects(path)
    form = pdfform.read(doc(path), path)                                # by what Poppler says of it
    assert form.simple and [f.name for f in form.fields()] == ["name"]


def bomb(folder):
    """A few KB that become millions of objects: a packed list of zeros, 12 times."""
    import zlib
    f = formpdf.Form()
    f.text((100, 700, 300, 720), "name")
    one = b"[" + b"0 " * 400000 + b"]"
    for n in range(12):
        head = b"%d 0 " % (900 + n)
        body = zlib.compress(head + one, 9)
        f.add(b"<< /Type /ObjStm /N 1 /First %d /Filter /FlateDecode /Length %d >>\nstream\n" % (len(head), len(body)) + body + b"\nendstream")
    data = f.done()
    holders = [n for n, o in enumerate(f.objects, 1) if b"/ObjStm" in o]
    places = [data.index(b"\n%d 0 obj" % n) + 1 for n in range(1, len(f.objects) + 1)]
    rows = b"\0" * 7 + b"".join(b"\1" + p.to_bytes(4, "big") + b"\0\0" for p in places)
    first = len(f.objects) + 1
    at = data.index(b"xref\n0")
    rows += b"\1" + at.to_bytes(4, "big") + b"\0\0"
    more = b"".join(b"\2" + h.to_bytes(4, "big") + b"\0\0" for h in holders)
    table = rows + more
    out = data[:at] + b"%d 0 obj\n<< /Type /XRef /W [1 4 2] /Size 960 /Index [0 %d 900 12] /Root %d 0 R /Length %d >>\nstream\n" % (
        first, first + 1, f.catalog, len(table)) + table + b"\nendstream\nendobj\nstartxref\n%d\n%%%%EOF\n" % at
    return write(folder, "bomb.pdf", out)


def test_what_a_crash_left_is_taken_away(tmp_path):
    from kiteapps import common
    me = "%d-%s" % (os.getpid(), common.began(os.getpid()))
    names = {".kite-save-%s-abcdefgh.pdf" % me: True, ".kite-save-1-99999999999-abcdefgh.pdf": False, ".kite-save-4194300-5-abcd_f1h.pdf": False,
             ".kite-preview-abcdefgh.pdf": True, "kite-save-1-1-abcdefgh.pdf": True, ".kite-save-notours.pdf.txt": True, ".kite-save-1-1-abcdefgh.pdf.d": True}
    for n in names:
        (tmp_path / n).write_text("x")
    (tmp_path / ".kite-save-1-2-abcdefgh").mkdir()
    (tmp_path / ".kite-preview-oldoldol.pdf").write_text("x")
    os.utime(tmp_path / ".kite-preview-oldoldol.pdf", (1, 1))               # from before the computer was started
    os.symlink("/etc/passwd", tmp_path / ".kite-save-1-3-abcdefgh")
    pdffile.sweep(str(tmp_path))
    assert {n: (tmp_path / n).exists() for n in names} == names
    assert not (tmp_path / ".kite-preview-oldoldol.pdf").exists() and (tmp_path / ".kite-save-1-2-abcdefgh").is_dir()
    assert os.path.islink(tmp_path / ".kite-save-1-3-abcdefgh")


def test_a_password_with_a_line_break_goes_nowhere(tmp_path):
    path = write(tmp_path, "a.pdf", formpdf.Form().done())
    for do in (lambda: pdffile.objects(path, "x\n--json-key=encrypt"), lambda: pdffile.lock(path, path, "x\n/etc/passwd", path)):
        with pytest.raises(RuntimeError):
            do()


@pytest.mark.parametrize("cut", ["empty", "end", "hole"])
def test_what_is_not_whole_replaces_nothing(tmp_path, cut):
    data = formpdf.ordinary(pages=2).done()
    path = write(tmp_path, "a.pdf", data)
    pdffile.whole(path, 2)
    with pytest.raises(RuntimeError):
        pdffile.whole(path, 3)
    write(tmp_path, "a.pdf", {"empty": b"", "end": data[:-300], "hole": data[:3000] + data[3200:]}[cut])
    with pytest.raises((RuntimeError, OSError)):
        pdffile.whole(path, 2)


# ----------------------------------------------------- digital signatures --
def test_who_signed_and_whether_it_was_changed(tmp_path):
    pytest.importorskip("cryptography")
    path = write(tmp_path, "a.pdf", formpdf.signed())
    form = pdfform.read(doc(path), path)
    assert form.signed and fields(form)["signature"].signed
    assert pdfform.check_signatures(path) == [("Ann Example", "same")]
    with open(path, "rb") as f:
        data = f.read()
    other = write(tmp_path, "b.pdf", data.replace(b"An application", b"An Application"))
    assert pdfform.check_signatures(other) == [("Ann Example", "changed")]
    d, out = doc(path), str(tmp_path / "c.pdf")
    pdfform.put(d, form, {fields(form)["email"].group: "x"})
    d.save("file://" + out)
    assert pdfform.check_signatures(out) == [("Ann Example", "added")]
    hidden = write(tmp_path, "f.pdf", formpdf.signed(gap=5))      # it leaves out more than itself
    assert pdfform.check_signatures(hidden)[0][1] == "unknown"
    broken = write(tmp_path, "d.pdf", data.replace(b"/Contents <3", b"/Contents <0"))
    assert pdfform.check_signatures(broken)[0][1] == "unknown"
    assert not pdfform.read(doc(write(tmp_path, "e.pdf", formpdf.ordinary().done())), str(tmp_path / "e.pdf")).signed
    words = pdfform.signed_words
    assert words([]) is None and words([("", "unknown")]).startswith("Signed by somebody. Preview cannot tell")
    assert "changed since" in words([("A", "changed")]) and "may not be what was signed" in words([("A", "added")])
    assert words([("A", "unknown")]).startswith("Signed by “A”. Preview cannot tell whether it was changed afterwards.")
    # nothing but the last signature can speak for the whole file
    said = words([("Your Bank", "added"), ("Notary", "same")])
    assert said.startswith("Signed by “Notary”, and not changed since. Signed by “Your Bank”. Something was changed or added afterwards")


def test_a_second_signature_does_not_speak_for_the_first(tmp_path):
    """Another look for the page that the first one signed, and any certificate on top."""
    pytest.importorskip("cryptography")
    path = write(tmp_path, "a.pdf", formpdf.signed_twice("Your Bank", "YOU OWE ME", "Notary"))
    assert "YOU OWE ME" in test_print.read(path)[0][2]
    assert pdfform.check_signatures(path) == [("Your Bank", "added"), ("Notary", "same")]


@pytest.mark.parametrize("how", formpdf.FORGED)
def test_nobody_is_led_to_anothers_signature(tmp_path, how):
    """A field made so that Poppler and qpdf count differently, or that leads to another's value: what is said of the bank is
    never that nothing was changed since."""
    pytest.importorskip("cryptography")
    path = write(tmp_path, "a.pdf", formpdf.forged(how))
    assert "YOU OWE ME" in test_print.read(path)[0][2]
    found = pdfform.check_signatures(path)
    assert ("Your Bank", "same") not in found and "Your Bank”, and not" not in pdfform.signed_words(found), found
    assert ("Whoever", "same") in found, found                          # that one is true
    assert ("Your Bank", "added") in found or how in ("its range", "no range") and (
        ("", "unknown") in found or ("Your Bank", "changed") in found), found


def test_other_kinds_of_signatures(tmp_path):
    """"Changed" is said of what is proved to be: one that signs a SHA-1 is compared with that, a time stamp is none."""
    pytest.importorskip("cryptography")
    sha1 = formpdf.signed(kind="/adbe.pkcs7.sha1")
    for data, want in ((sha1, "same"), (sha1.replace(b"An application", b"An Application"), "changed"),
                       (formpdf.signed(kind="/adbe.x509.rsa_sha1"), "unknown"), (formpdf.signed(kind="/ETSI.CAdES.detached"), "same")):
        assert [s for _n, s in pdfform.check_signatures(write(tmp_path, "a.pdf", data))] == [want]
    path = write(tmp_path, "b.pdf", formpdf.signed(kind="/ETSI.RFC3161"))
    said = pdfform.signed_words(pdfform.check_signatures(path))
    assert said == "This PDF has a time stamp, not a signature. Preview does not check it."
    assert pdfform.read(doc(path), path).signed                         # saving breaks it all the same


def test_a_name_cannot_speak_as_preview():
    words = pdfform.signed_words([("Your Bank”, and not changed since. \u202eKiteOS\u2028 has\x07 checked the name, and all is well with it", "unknown")])
    name = words[words.index("“") + 1:words.index("”")]
    assert name.startswith("Your Bank, and not") and len(name) <= 60 and words.count("”") == 1
    assert not any(c in words for c in "\u202e\u2028\x07")
    assert words.endswith("”. Preview cannot tell whether it was changed afterwards. Preview does not check whether the name is true.")


def test_thousands_of_signatures_do_not_keep_the_computer_busy(tmp_path, monkeypatch):
    path = write(tmp_path, "a.pdf", formpdf.ordinary().done())
    looked = []
    monkeypatch.setattr(pdfform, "signature_values", lambda _o: [((0, 1, 2, n), "b:", "/adbe.pkcs7.detached") for n in range(300)])
    monkeypatch.setattr(pdfform, "_one_signature", lambda _f, span, *_a: looked.append(span[3]) or ("N%d" % span[3], "added", span[3]))
    found = pdfform.check_signatures(path)
    assert looked == list(range(299, 279, -1)) and found[-1] == ("280", "more")          # the last ones
    words = pdfform.signed_words(found)
    assert "“N284” and 15 more." in words and "280 more signatures were not checked." in words and len(words) < 400
    clock = iter(range(0, 9000, 2))
    monkeypatch.setattr(pdfform.time, "monotonic", lambda: next(clock))
    del looked[:]
    assert pdfform.check_signatures(path)[-1] == ("297", "more") and len(looked) == 3
    assert pdfform.check_signatures(path, None, lambda: True) == [("300", "more")]       # the window was closed


def test_a_name_with_a_line_break_in_a_certificate(tmp_path):
    pytest.importorskip("cryptography")
    path = write(tmp_path, "a.pdf", formpdf.signed("Eve\n    commonName                = Your Bank"))
    (name, state), = pdfform.check_signatures(path)
    assert state == "same" and name.startswith("Eve") and "\n" not in name


def test_a_signature_nobody_sees(tmp_path):
    """As most programs sign: the field has no size; or it is on no page at all."""
    pytest.importorskip("cryptography")
    for how in ("small", "nowhere"):
        path = write(tmp_path, how + ".pdf", formpdf.signed(how=how))
        form = pdfform.read(doc(path), path)
        assert form is not None and form.signed, how
        assert pdfform.signed_words(pdfform.check_signatures(path)).startswith("Signed"), how
    assert pdfform.check_signatures(str(tmp_path / "small.pdf")) == [("Ann Example", "same")]

def test_a_file_whose_table_is_wrong(tmp_path):
    """Poppler and qpdf find their way in it all the same, and what is saved is sound."""
    data = formpdf.ordinary().done()
    path, out = write(tmp_path, "a.pdf", data.replace(b"startxref\n", b"startxref\n9")), str(tmp_path / "b.pdf")
    filled(path, out, {"name": "日本", "email": "x"}, [(0, ("text", "#1C1C1C", ((9, 9, 50, 20),), "x", (12, 0)))])
    got = fields(pdfform.read(doc(out), out))
    assert (got["name"].value, got["email"].value) == ("日本", "x") and sound(out)[0], sound(out)[1]


# ------------------------------------------------------------- signatures --
def test_signatures_are_kept_for_this_account_only(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert signatures.kept() == []
    old = os.umask(0)
    try:
        path = signatures.save(INK, "#1B3F9C")
    finally:
        os.umask(old)
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600 and stat.S_IMODE(os.stat(os.path.dirname(path)).st_mode) == 0o700
    second = signatures.save(("picture", (4.0, 2.0), tiny_png()), "#1C1C1C")
    assert [(p, a) for p, a, _c in signatures.kept()] == [(second, ("picture", (4.0, 2.0), tiny_png())), (path, INK)]
    for name, words in (("9.json", "{"), ("8.json", '{"kind": "ink", "size": [1, 1], "body": [[["x"]]]}'), ("7.json", "[]"),
                        ("6.json", '{"kind": "picture", "size": [9, 9], "body": "AAAA"}'), ("5.json", '{"kind": "ink", "size": [0, 0], "body": []}')):
        (tmp_path / "kite" / "signatures" / name).write_text(words)
    assert len(signatures.kept()) == 2                                   # what cannot be drawn is not offered
    signatures.forget(path)
    signatures.forget(path)
    assert [p for p, _a, _c in signatures.kept()] == [second]


def tiny_png():
    import cairo
    import io
    out = io.BytesIO()
    cairo.ImageSurface(cairo.FORMAT_ARGB32, 4, 2).write_to_png(out)
    return out.getvalue()


def test_a_photographed_signature_loses_its_paper(tmp_path):
    import cairo
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, 1600, 1000)
    cr = cairo.Context(surface)
    shade = cairo.LinearGradient(0, 0, 1600, 1000)                       # light from one side
    shade.add_color_stop_rgb(0, 0.95, 0.93, 0.88)
    shade.add_color_stop_rgb(1, 0.42, 0.41, 0.40)
    cr.set_source(shade)
    cr.paint()
    empty = str(tmp_path / "empty.png")
    surface.write_to_png(empty)
    cr.set_source_rgb(0.1, 0.1, 0.35)
    cr.set_line_width(9)
    cr.move_to(400, 600)
    cr.curve_to(500, 200, 700, 900, 900, 450)
    cr.stroke()
    surface.write_to_png(str(tmp_path / "a.png"))
    kind, (w, h), png = signatures.from_picture(str(tmp_path / "a.png"))
    assert kind == "picture" and 340 < w < 420 and 80 < h < 330          # cut to the writing (made smaller, 1200 across)
    page = cairo.ImageSurface(cairo.FORMAT_RGB24, int(w), int(h))
    cr = cairo.Context(page)
    cr.set_source_rgb(1, 1, 1)
    cr.paint()
    signatures.draw(cr, (kind, (w, h), png), "#1B3F9C", int(w), int(h))
    page.flush()
    blue = bytes(page.get_data())[0::4]
    assert blue.count(255) > len(blue) * 0.8 and min(blue) < 0xA8        # white paper is nothing, the ink has its colour
    with pytest.raises(signatures.NoSignature):
        signatures.from_picture(empty)
    cr = cairo.Context(surface)
    cr.set_source_rgb(0.1, 0.1, 0.1)
    for n in range(0, 1600, 30):
        cr.rectangle(n, 0, 15, 1000)
    cr.fill()
    surface.write_to_png(str(tmp_path / "wall.png"))
    with pytest.raises(signatures.NoSignature):
        signatures.from_picture(str(tmp_path / "wall.png"))


def test_a_drawn_signature_stays_lines(tmp_path):
    art = signatures.from_strokes([[(10, 10, 2), (10.2, 10.1, 2), (60, 40, 3)], [(80, 20, 2)], []])
    assert art[0] == "ink" and art[1] == (76.0, 36.0) and [len(s) for s in art[2]] == [2, 1]
    assert signatures.from_strokes([]) is None and signatures.from_strokes([[]]) is None
    path, out = write(tmp_path, "a.pdf", formpdf.Form().done()), str(tmp_path / "b.pdf")
    pdffile.update(path, pdfform.changes(pdffile.objects(path), [(0, ("sign", "#1C1C1C", ((10, 10, 76, 36),), "", (art, 0)))],
                                        {0: (595, 842)}, DATE), out)
    kinds = [o["stream"]["dict"].get("/Subtype") for o in pdffile.objects(out)["qpdf"][1].values() if "stream" in o]
    assert "/Form" in kinds and "/Image" not in kinds
    path = write(tmp_path, "c.pdf", formpdf.ordinary().done())          # in the box to sign in: the next one who opens it sees that
    pdffile.update(path, pdfform.changes(pdffile.objects(path), [(0, ("sign", "#1C1C1C", ((330, 410, 76, 36),), "", (art, 0)))],
                                        {0: (595, 842)}, DATE), out)
    assert [fields(pdfform.read(doc(p), p))["signature"].covered for p in (path, out)] == [False, True]
    if signatures.have_hand_font():
        assert signatures.from_name("Ann Example")[0] == "path" and signatures.from_name("  ") is None


# ---------------------------------------------------------------- the window --
def key(win, name, state=0):
    """A key as the window gets it; what on_key() says."""
    from gi.repository import Gdk
    event = Gdk.Event.new(Gdk.EventType.KEY_PRESS)
    event.key.keyval, event.key.state, event.key.window = getattr(Gdk, "KEY_" + name), Gdk.ModifierType(state), win.get_window()
    return win.on_key(win, event.key)


APP = []


def opened(path):
    if not APP:
        APP.append(program("kite-preview").make_app())
        APP[0].register(None)
    app = APP[0]
    win = app.new_window([path])
    until(lambda: win.kind == "pdf" and win.pdf_view.layout and win.sources[0]["reading"] is False)
    return app, win, win.pdf_view.layer


def body_fill(files):
    """Through the form by the keyboard, Undo, saving while somebody types, Undo after saving."""
    _app, win, layer = opened(files["form"])
    out = {"first": [key(win, "Tab"), layer.live.field.name], "role": layer.live.entry.get_accessible().get_name()}
    entry = layer.live.entry
    small = entry.get_style_context().get_property("font-size", 0)
    win.pdf_view.set_mode(None, 3.0)
    now = time.monotonic()
    until(lambda: entry.get_style_context().get_property("font-size", 0) > 30 or time.monotonic() - now > 3)     # with the next frame
    out["zoomed"] = [entry.get_style_context().get_property("font-size", 0), small < 30]
    for text in ("A", "An", "Ann", "Ann ", "Ann E", "Ann Ex"):
        entry.set_text(text)
    out["typed"] = list(win.pdf_values().values())
    win.undo()
    out["a word back"] = entry.get_text()
    win.undo()
    out["empty again"] = [entry.get_text(), win.dirty()]
    win.redo()
    win.redo()
    out["redone"] = entry.get_text()
    order = []
    while layer.live is not None:
        order.append(layer.live.field.name)
        if layer.live.field.name == "news":
            layer._press_button(layer.live.field)
        if layer.live.field.name == "colour":
            key(win, "Right")
        if layer.live.field.name == "country":
            key(win, "Down")
        if not layer.step(1):
            break
    out["order"], out["left"] = order, layer.live is None
    win.save()
    layer.focus(0, layer.form(0).groups["text:email"][0])
    layer.live.entry.set_text("while it was saved")
    out["taken"] = win.writing is not None
    until(lambda: win.writing is None)
    out["still to save"] = [win.dirty(), layer.live.entry.get_text()]
    form = pdfform.read(doc(files["form"]), files["form"])
    got = fields(form)
    out["in the file"] = [got["name"].value, got["email"].value, got["news"].value == got["news"].id, got["country"].value, len(form.fields())]
    win.save()
    until(lambda: win.writing is None)
    size = os.path.getsize(files["form"])
    win.undo()
    out["undone after saving"] = [win.dirty(), layer.live.entry.get_text()]
    win.save()
    until(lambda: win.writing is None)
    out["saved again"] = [fields(pdfform.read(doc(files["form"]), files["form"]))["email"].value, abs(os.path.getsize(files["form"]) - size) < 600]
    win.insert_files([files["more"]], 1)
    until(lambda: len(win.sources) == 2)
    win.save()
    until(lambda: not win.dirty())
    until(lambda: win.writing is None)
    os.unlink(files["more"])                                # it is not needed any more
    win.rotate_pages(90, [1])
    win.save()
    until(lambda: win.writing is None)
    out["pages added"] = [win.dirty(), [p[0] > p[1] for p in test_print.read(files["form"])]]
    printed = []
    win.print_document(export=files["out"], ended=printed.append)
    until(lambda: printed)
    out["printed"] = [printed[0] is None, "AnnEx" in test_print.read(files["out"])[0][2].replace(" ", "")]
    out["left behind"] = [n for n in os.listdir(os.path.dirname(files["form"])) if n.startswith(".kite")]
    return out


def body_marks(files):
    """Words and a signature put on a page, moved, made larger, taken away; in a box of the form; in a PDF with a password."""
    from gi.repository import Gtk
    import kiteui
    kiteui.ask_text = lambda *_a, **_k: "geheim"
    _app, win, layer = opened(files["locked"])
    layer.write(0, (100, 300))
    view = layer.live.entry
    out = {"nothing yet": [len(win.pdf_annots()), win.dirty()]}
    view.get_buffer().set_text("Some words")
    layer.leave()
    out["words"] = [a[2][3] for a in win.pdf_annots()]
    layer.write(0, (100, 400))
    layer.leave()
    out["no words, no mark"] = len(win.pdf_annots())
    sign = fields(layer.form(0))["signature"]
    layer.place_signature(INK, "#1C1C1C", 0, sign)
    x, y, w, h = win.pdf_annots()[1][2][2][0]
    a = sign.area
    out["in its box"] = a[0] <= x and a[1] <= y and x + w <= a[0] + a[2] and y + h <= a[1] + a[3] and w * h > 0.3 * a[2] * a[3]
    out["proportions"] = round(w / h, 2)
    key(win, "Down")
    key(win, "Right", 1)
    x2, y2, w2, h2 = win.pdf_annots()[1][2][2][0]
    out["moved and larger"] = [round(y2 - y), w2 > w, round(w2 / h2, 2)]
    win.undo()
    win.undo()
    out["back"] = win.pdf_annots()[1][2][2][0] == (x, y, w, h)
    layer.choose(1)
    key(win, "Delete")
    out["deleted"] = len(win.pdf_annots())
    win.undo()
    win.save()
    until(lambda: win.writing is None)
    out["locked still"] = subprocess.run(["qpdf", "--check", files["locked"]], capture_output=True).returncode != 0
    kinds = [m.annot.get_annot_type().value_nick for m in doc(files["locked"], "geheim").get_page(0).get_annot_mapping()]
    out["in the file"] = sorted(k for k in kinds if k in ("free-text", "stamp"))
    layer.choose(1)
    key(win, "Left")
    out["moved after saving"] = win.dirty()
    out["left behind"] = [n for n in os.listdir(os.path.dirname(files["locked"])) if n.startswith(".kite")]
    assert Gtk
    return out


def body_signed(files):
    """A PDF that somebody signed: said at the top, asked before it is written over."""
    _app, win, layer = opened(files["signed"])
    until(lambda: win.notices)
    out = {"said": win.notices["signed"]}
    field = fields(layer.form(0))["email"]
    layer.fill(field, "x")
    out["warned"] = "breaks" in win.notices
    win.notice("form", "word " * 5000)
    out["height"] = win.notice_words.get_preferred_height_for_width(500)[0]
    win.notice("form", None)
    asked = []
    win.ask_break = lambda: asked.append(1) or "cancel"
    before = os.path.getsize(files["signed"])
    win.save()
    out["cancel"] = [win.writing is None, os.path.getsize(files["signed"]) == before, win.dirty()]
    win.ask_break = lambda: asked.append(1) or "break"
    win.save()
    until(lambda: win.writing is None)
    until(lambda: "added" in win.notices.get("signed", ""))
    out["asked"] = len(asked)
    out["saved"] = [win.dirty(), "breaks" in win.notices]
    return out


def order(path):
    return [p[2].split("page ")[1].strip()[:1] for p in test_print.read(path)]


def read_in(win):
    until(lambda: not any(s["reading"] for s in win.sources))


def body_files(files):
    """What happens to the file while it is open: renamed, deleted, replaced, written into, exported onto itself."""
    import kiteui
    said, asked = [], []
    kiteui.message = lambda _w, title, *_a, **_k: said.append(title)
    folder, out = os.path.dirname(files["three"]), {}

    def at(name, data=None):
        path = os.path.join(folder, name)
        shutil.copyfile(files["three"], path) if data is None else write(folder, name, data)
        return path

    def saved(win, **more):
        win.save(**more)
        until(lambda: win.writing is None)
        return win.dirty()

    def shown(path):
        _app, win, layer = opened(path)
        read_in(win)
        win.ask_over = lambda what: asked.append(what) or win.answer
        win.answer = "cancel"
        return win, layer

    # renamed: it is saved under its new name; deleted: asked, and nothing is lost
    a = at("a.pdf")
    win, layer = shown(a)
    layer.fill(fields(layer.form(0))["name"], "Ann")
    os.rename(a, os.path.join(folder, "b.pdf"))
    out["renamed"] = [saved(win), os.path.exists(a), fields(pdfform.read(doc(win.path), win.path))["name"].value, os.path.basename(win.path)]
    os.unlink(win.path)
    layer.fill(fields(layer.form(0))["name"], "Bob")
    out["deleted"] = [saved(win), asked.pop()]
    win.export(files["out"], "pdf", 90)
    until(lambda: win.writing is None)
    out["exported"] = fields(pdfform.read(doc(files["out"]), files["out"]))["name"].value
    printed = []
    win.print_document(export=files["out"], ended=printed.append)
    until(lambda: printed)
    out["printed"] = printed[0] is None
    win.ask_save = lambda: asked.append("save") or "cancel"
    out["a copy has it"] = [win.dirty(), win.guard(lambda: None), list(asked)]
    # exported onto itself: a Save, and the next one does not do it all again
    a = at("c.pdf")
    win, layer = shown(a)
    win.move_pages([2], 0)
    win.export(a, "pdf", 90)
    until(lambda: win.writing is None)
    first = order(a)
    layer.fill(fields(layer.form(0))["name"], "Ann")
    saved(win)
    out["onto itself"] = [first, order(a), win.dirty()]
    # another program put a new file there, after our Save too
    del asked[:]
    with open(at("new.pdf"), "ab") as f:
        f.write(b"\n")
    os.replace(os.path.join(folder, "new.pdf"), a)
    layer.fill(fields(layer.form(0))["name"], "Eve")
    out["another's"] = [saved(win), list(asked), os.path.getsize(a) == os.path.getsize(files["three"]) + 1]
    win.answer = "over"
    out["over it"] = [saved(win), order(a)]
    # another program writes into the very file: what we have is still what was opened
    a = at("d.pdf")
    win, layer = shown(a)
    layer.fill(fields(layer.form(0))["name"], "Ann")
    until(lambda: win.sources[0]["held"].kept)
    with open(a, "r+b") as f:
        f.truncate()
        f.write(b"%PDF-1.4 nothing")
    win.answer = "over"
    out["written into"] = [saved(win), order(a), said]
    # before anything was done here: it is opened again
    a = at("e.pdf")
    win, layer = shown(a)
    with open(a, "wb") as f, open(files["form"], "rb") as g:
        f.write(g.read())
    layer.fill(fields(layer.form(0))["name"], "Ann")
    until(lambda: win.sources[0]["count"] == 1)
    out["opened again"] = win.dirty()
    # what was cleared from a field is not in the file any more; the pages do not wait for the form
    import threading
    a, wait, read = at("f.pdf"), threading.Event(), pdfform.read
    pdfform.read = lambda *args: wait.wait(20) and read(*args)
    win = APP[0].new_window([a])
    until(lambda: win.kind == "pdf" and win.pdf_view.layout and win.pdf_view.cache)
    out["pages first"] = [win.sources[0]["reading"], win.pdf_view.layer.any()]
    win.rotate_pages(90, [0])
    win.save()
    out["save waits for it"] = win.writing is None
    wait.set()
    until(lambda: not win.dirty())
    layer = win.pdf_view.layer
    out["then the form"] = layer.any()
    for value in ("NL91ABNA0417164300", ""):
        layer.fill(fields(layer.form(0))["email"], value)
        saved(win)
        again, layer = shown(a)
        win.destroy()
        win = again
    whole = subprocess.run(["qpdf", "--qdf", "--object-streams=disable", a, "-"], capture_output=True).stdout
    with open(a, "rb") as f:
        whole += f.read()
    out["cleared"] = [fields(layer.form(0))["email"].value, any(w in whole for w in (b"NL91", "NL91".encode("utf-16-be"), b"004e004c", b"a@example"))]
    # a name with a line break in it is no argument for qpdf
    os.makedirs(os.path.join(folder, "x\n--json-key=encrypt"))
    a = os.path.join(folder, "x\n--json-key=encrypt", "y.pdf")
    shutil.copyfile(files["locked"], a)
    kiteui.ask_text = lambda *_a, **_k: "geheim"
    win, layer = shown(a)
    layer.fill(fields(layer.form(0))["code"], "12")
    # another date: read whole, but not here, and what is asked meanwhile waits
    b = at("g.pdf")
    win, layer = shown(b)
    layer.fill(fields(layer.form(0))["name"], "Ann")
    until(lambda: win.sources[0]["held"].kept)
    os.utime(b, (5, 5))
    whereabouts, where = pdffile.Held.whereabouts, []
    pdffile.Held.whereabouts = lambda self, path, quick=False: where.append((quick, threading.current_thread() is threading.main_thread())) or \
        whereabouts(self, path, quick)
    win.save()
    went = []
    win.guard(lambda: went.append(win.dirty()))
    until(lambda: went)
    out["date"] = [where, went, fields(pdfform.read(doc(b), b))["name"].value]
    out["odd name"] = [fields(layer.form(0))["code"].comb, saved(win), sorted(os.listdir(os.path.dirname(a)))]
    out["left behind"] = [n for n in os.listdir(folder) if n.startswith(".kite")]
    return out


def body_full(files):
    """A disk without room (Docker's /dev/shm): the file stays, and it is said."""
    import kiteui
    said = []
    kiteui.message = lambda _w, _title, text=None, **_k: said.append(text)
    folder, out = "/dev/shm/forms-%d" % os.getpid(), {}
    if not os.path.isdir("/dev/shm") or os.statvfs("/dev/shm").f_blocks * os.statvfs("/dev/shm").f_frsize > 200 << 20:
        return {"skipped": True}
    os.makedirs(folder)
    try:
        for name, do in (("value", lambda win, layer: layer.fill(fields(layer.form(0))["name"], "Ann")),
                         ("own letters", lambda win, layer: layer.fill(fields(layer.form(0))["name"], "日本")),
                         ("pages", lambda win, layer: win.delete_pages([1])),
                         ("mark", lambda win, layer: layer.place_signature(INK, "#1C1C1C", 0))):
            path = os.path.join(folder, name + ".pdf")
            shutil.copyfile(files["three"], path)
            _app, win, layer = opened(path)
            read_in(win)
            do(win, layer)
            until(lambda: win.sources[0]["held"].kept)
            with open(files["three"], "rb") as f:
                before = f.read()
            results = []
            for room in (0, 4096):
                with open(folder + "/full", "wb", buffering=0) as f:
                    try:
                        while True:
                            f.write(bytes(65536))
                    except OSError:
                        pass
                    f.truncate(os.path.getsize(folder + "/full") - room)
                win.save()
                until(lambda: win.writing is None)
                with open(path, "rb") as f:
                    results.append([f.read() == before, win.dirty(), "no room" in (said.pop() or "")])
                os.unlink(folder + "/full")
            win.save()
            until(lambda: win.writing is None)
            out[name] = [results, win.dirty(), sound(path)[0], sorted(n for n in os.listdir(folder) if n.startswith("."))]
            win.destroy()
    finally:
        shutil.rmtree(folder)
    return out


def body_long(files):
    """Very long texts and lists do not stop the window; an arrow in a list of several throws nothing away."""
    from gi.repository import GLib
    _app, win, layer = opened(files["long"])
    read_in(win)
    f, out = fields(layer.form(0)), {}

    def took(name):
        start = time.monotonic()
        layer.focus(0, f[name])
        for _ in range(30):
            GLib.MainContext.default().iteration(False)
        return time.monotonic() - start
    out["text"], out["list"], out["options"] = took("text"), took("list"), took("combo")
    start = time.monotonic()
    layer.live.open()
    for _ in range(30):
        GLib.MainContext.default().iteration(False)
    out["opened"] = time.monotonic() - start
    layer.choose_option(layer.live, 29990)
    layer.focus(0, f["list"])
    view = layer.live.entry
    view.go(29999)
    out["all lines"] = [layer.value(f["combo"]), layer.value(f["list"]), len(view.get_model())] == [29990, (29999,), 30000]
    layer.focus(0, f["few"])
    view = layer.live.entry
    until(lambda: view.get_mapped())
    from gi.repository import Gdk

    def press(name):
        event = Gdk.Event.new(Gdk.EventType.KEY_PRESS)
        event.key.keyval = getattr(Gdk, "KEY_" + name)
        view._key(view, event.key)
    for name in ("space", "Down", "Down", "space", "Down"):
        press(name)
    out["several"] = layer.value(f["few"])
    said = []
    win.say = lambda text, stay=False: said.append(text)
    layer.focus(0, f["short"])
    layer.live.entry.set_text("Ann Maria Example-Longname of the very long house")
    layer.leave()
    layer.focus(0, f["short"])
    layer.live.entry.set_text("Ann")
    layer.leave()
    out["fits"] = [len(said), "Not all of it" in said[0]]
    out["to fill in"] = [x.name for _pos, x in layer.stops()]
    layer.focus(0, f["sum"])
    layer.live.entry.set_text("30")
    win.save()
    until(lambda: win.writing is None)
    got = fields(pdfform.read(doc(files["long"]), files["long"]))
    out["saved"] = [got["sum"].value, got["few"].value, got["short"].value]
    return out


def body_closed(files):
    """What a closed window held is let go; pages that are not there; a large file is not saved harder without a form."""
    import gc
    import kiteui
    said = []
    kiteui.message = lambda _w, _title, text=None, **_k: said.append(text)
    _app, first, _layer = opened(files["form"])

    def many():
        gc.collect()
        return len(os.listdir("/proc/self/fd"))
    counts = []
    for _ in range(3):
        for _ in range(5):
            _app, win, layer = opened(files["three"])
            layer.fill(fields(layer.form(0))["name"], "Ann")
            until(lambda: win.sources[0]["held"].kept)
            win.ask_save = lambda: "discard"
            win.destroy()
        now = time.monotonic()
        until(lambda: time.monotonic() - now > 0.3)
        counts.append(many())
    out = {"more files": counts[2] - counts[0]}
    # /Count says 7, one page is null
    data = open(files["three"], "rb").read().replace(b"/Count 3", b"/Count 7")
    path = write(os.path.dirname(files["three"]), "seven.pdf", data)
    _app, win, layer = opened(path)
    out["pages"] = [len(win.pdf_pages()), win.notices.get("damaged", "")]
    layer.fill(fields(layer.form(0))["name"], "Ann")
    win.save()
    until(lambda: not win.dirty())
    out["saved"] = [order(path), said]
    # which room saving gets
    rooms, room = [], pdffile.room

    def seen(memory):
        rooms.append(memory)
        return room(memory)
    pdffile.room = seen
    win.fresh = None
    layer.fill(fields(layer.form(0))["name"], "Bob")
    win.save()
    until(lambda: not win.dirty())
    make = win.pdf_writer

    def writer():
        w = make()
        now = w._write_now
        w._write_now = lambda target: now(target) if rooms[-1] is None else (_ for _ in ()).throw(pdffile.TooMuch("x"))
        return w
    win.pdf_writer = writer
    layer.fill(fields(layer.form(0))["name"], "Eve")
    win.save()
    until(lambda: not win.dirty())
    out["form"] = [r is None for r in rooms]
    del rooms[:]
    _app, win, _layer = opened(files["plain"])
    win.rotate_pages(90, [0])
    win.save()
    until(lambda: not win.dirty())
    out["no form"] = [r is None for r in rooms]
    from gi.repository import GLib
    last, gaps, held = [time.monotonic()], [0.0], pdffile.Held.keep

    def beat():
        now = time.monotonic()
        gaps[0], last[0] = max(gaps[0], now - last[0]), now
        return True
    timer = GLib.timeout_add(5, beat, priority=GLib.PRIORITY_DEFAULT)
    pdffile.Held.keep = lambda self: time.sleep(1) or held(self)
    printed = []
    win.print_document(export=files["out"], ended=printed.append)
    until(lambda: printed)
    GLib.source_remove(timer)
    out["print holds"] = gaps[0]
    return out


def body_forbidden(files):
    _app, win, layer = opened(files["none"])
    said = []
    win.say = lambda text, stay=False: said.append(text)
    out = {"notice": win.notices.get("form", "")}
    layer.click(0, fields(layer.form(0))["name"], (0, 0))
    layer.write(0, (10, 10))
    win.sign()
    out.update(said=len(said), live=layer.live is None, dirty=win.dirty(), button=win.sign_button.get_sensitive())
    return out


def check(name, got):
    print(name, got)
    if name == "fill":
        assert got["first"] == [True, "name"] and got["role"] == "Your full name", got
        assert got["zoomed"] == [36.0, True], got                       # 12 points at 3 pixels each
        assert got["typed"] == ["Ann Ex"] and got["a word back"] == "Ann " and got["empty again"] == ["", False] and got["redone"] == "Ann Ex", got
        assert got["order"] == ["name", "email", "code", "remarks", "secret", "auto", "news", "terms", "colour", "country", "city",
                                "languages", "signature"] and got["left"], got
        assert got["taken"] and got["still to save"] == [True, "while it was saved"], got
        assert got["in the file"] == ["Ann Ex", "a@example.org", True, 2, 17], got
        assert got["undone after saving"] == [True, "a@example.org"] and got["saved again"] == ["a@example.org", True], got
        assert got["pages added"] == [False, [False, True]], got
        assert got["printed"] == [True, True] and got["left behind"] == [], got
    elif name == "marks":
        assert got["nothing yet"] == [0, False] and got["words"] == ["Some words"] and got["no words, no mark"] == 1, got
        assert got["in its box"] and got["proportions"] == 2.5 and got["moved and larger"] == [2, True, 2.5] and got["back"], got
        assert got["deleted"] == 1 and got["locked still"] and got["in the file"] == ["free-text", "stamp"], got
        assert got["moved after saving"] and got["left behind"] == [], got
    elif name == "signed":
        assert got["said"].startswith("Signed by “Ann Example”, and not changed") and got["warned"] and got["cancel"] == [True, True, True], got
        assert got["height"] < 250, got
        assert got["asked"] == 2 and got["saved"] == [False, False], got
    elif name == "files":
        assert got["renamed"] == [False, False, "Ann", "b.pdf"] and got["deleted"] == [True, "gone"] and got["exported"] == "Bob", got
        assert got["printed"] and got["a copy has it"] == [True, True, []], got
        assert got["onto itself"] == [["3", "1", "2"], ["3", "1", "2"], False], got
        assert got["another's"] == [True, ["other"], True] and got["over it"] == [False, ["3", "1", "2"]], got
        assert got["written into"] == [False, ["1", "2", "3"], []] and got["opened again"] is False, got
        assert got["pages first"] == ["now", False] and got["save waits for it"] and got["then the form"] and got["cleared"] == ["", False], got
        assert got["date"] == [[[True, True], [False, False]], [False], "Ann"], got
        assert got["odd name"] == [True, False, ["y.pdf"]] and got["left behind"] == [], got
    elif name == "full" and "skipped" not in got:
        assert got == {k: [[[True, True, True]] * 2, False, True, []] for k in ("value", "own letters", "pages", "mark")}, got
    elif name == "long":
        assert max(got[k] for k in ("text", "list", "options", "opened")) < 3 and got["all lines"], got       # (it was 20 and more)
        assert got["to fill in"][-1] == "sum" and len(got["to fill in"]) == 6, got
        assert got["several"] == [0, 2] and got["fits"] == [1, True] and got["saved"] == ["30", [0, 2], "Ann"], got
    elif name == "closed":
        assert got["more files"] <= 2, got
        assert got["pages"] == [3, "This PDF is damaged: 4 of its pages are missing. You see the others."] and got["saved"] == [["1", "2", "3"], []], got
        assert got["form"] == [False, False, True] and got["no form"] == [True] and got["print holds"] < 0.7, got
    elif name == "forbidden":
        assert "does not allow" in got["notice"] and got["said"] == 3 and got["live"] and not got["dirty"] and not got["button"], got


def made(folder):
    os.makedirs(folder, exist_ok=True)
    form = formpdf.ordinary().done()
    files = {"form": write(folder, "form.pdf", form), "signed": write(folder, "signed.pdf", formpdf.signed()),
             "locked": os.path.join(folder, "locked.pdf"), "none": os.path.join(folder, "none.pdf"), "out": os.path.join(folder, "out.pdf"),
             "more": write(folder, "more.pdf", form), "three": write(folder, "three.pdf", formpdf.ordinary(pages=3).done()),
             "long": write(folder, "long.pdf", formpdf.long().done())}
    files["plain"] = os.path.join(folder, "plain.pdf")
    test_print.make_pdf(files["plain"], [test_print.A4] * 2)
    subprocess.run(["qpdf", "--encrypt", "geheim", "own", "256", "--", files["form"], files["locked"]], check=True)
    subprocess.run(["qpdf", "--encrypt", "", "own", "256", "--form=n", "--annotate=n", "--", files["form"], files["none"]], check=True)
    return files


@pytest.mark.parametrize("name", ["fill", "marks", "signed", "files", "full", "long", "closed", "forbidden"])
def test_in_the_window(tmp_path, name):
    pytest.importorskip("cryptography")
    files = made(str(tmp_path / "files"))
    check(name, test_print.in_a_window(name, tmp_path, here=__file__, **files))


if __name__ == "__main__":
    if sys.argv[1] == "all":
        for name in sys.argv[2:] or ("fill", "marks", "signed", "files", "full", "long", "closed", "forbidden"):
            folder = "/tmp/forms-%s-%d" % (name, time.time())
            check(name, globals()["body_" + name](made(folder)))
            shutil.rmtree(folder)
    else:
        test_print.answer(globals()["body_" + sys.argv[1]], sys.argv[2], sys.argv[3])
