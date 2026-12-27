"""What was written is on the disk without a stop: another thread waits for the
disk, nothing older comes after something newer, and who writes on and on is
saved meanwhile. A long notebook is opened without reading all of it. A small
change draws a small part of its page again, and the page looks the same."""
import os
import sys
import threading
import types

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-notes", "usr", "lib",
                                "kite", "notes"))
import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "lib",
                                "kite", "ui"))
import cairo  # noqa: E402
from gi.repository import GLib  # noqa: E402
from kitenotes import canvas, model, render, window  # noqa: E402


def stroke(name, x, y, tool="pen", colour="#1d3a8a"):
    return {"id": name, "type": "stroke", "tool": tool, "pen": "ballpoint", "colour": colour, "width": 60, "t": 1,
            "points": [v for n in range(30) for v in (int(x + 90 * n), int(y + (n % 5) * 60), 128)]}


class Window:
    """The window's own saving, without a window."""
    for _name in ("_page_edited", "_schedule_save", "_save_due", "_write_aside", "_written", "_all_saved", "save_now",
                  "_merge_disk_first", "_news_first", "_files_changed", "_key_after_pull"):
        locals()[_name] = getattr(window.NotesWindow, _name)
    saved_items = window.NotesWindow.saved_items

    def __init__(self, nb):
        self.nb, self.dirty, self.dirty_nb, self.save_source = nb, set(), False, 0
        self.unsaved_since, self.writing, self.uncommitted = 0, None, False
        self.saved_nb, self.thumb_stale, self.failed, self.commits = None, set(), [], []
        self.asking, self.news_waiting = False, []

    def _refresh_thumbs(self):
        pass

    def set_title(self, title):
        self.title = title

    def _fill_pages(self):
        pass

    def _committed(self, paths):
        self.commits.append(paths)

    def _save_failed(self, error, _tell=True):
        self.failed.append(error)
        return False

    def write(self, pid, item):
        page = self.nb.page(pid)
        page["items"] = page["items"] + [item]
        self._page_edited(pid)


def notebook(tmp, pages=1):
    nb = model.create(str(tmp), "Test")
    while len(nb.page_ids) < pages:
        nb.add_page()
    return nb


def on_disk(nb, pid):
    return [i["id"] for i in nb.read_page(pid)["items"]]


class Gate:
    """A disk that waits until it is told."""

    def __init__(self):
        self.go, self.write, self.fail = threading.Event(), model.write_text, None

    def __call__(self, path, text, seen=model.ANYTHING, *_guard):
        assert self.go.wait(5)
        if self.fail:
            raise self.fail
        self.write(path, text, seen)


def with_gate(work):
    gate = Gate()
    model.write_text = gate
    try:
        work(gate)
    finally:
        gate.go.set()
        model.write_text = gate.write


def test_a_slow_disk_holds_nobody_up_and_nothing_older_comes_last(tmp):
    nb = notebook(tmp)
    pid, w = nb.page_ids[0], Window(nb)

    def work(gate):
        w.write(pid, stroke("one", 500, 500))
        w._write_aside()                        # comes back although the disk has not
        assert on_disk(nb, pid) == [] and w.dirty == {pid}
        w.write(pid, stroke("two", 500, 900))   # while the first one is being written
        gate.go.set()
        w._written()
        assert on_disk(nb, pid) == ["one"] and w.dirty == {pid}, "the second one still waits"
        assert w.commits == [], "somebody writes on: the commit waits"
        assert w.save_now() and on_disk(nb, pid) == ["one", "two"] and not w.dirty and len(w.commits) == 1
    with_gate(work)


def test_a_save_at_once_waits_for_the_one_under_way(tmp):
    nb = notebook(tmp)
    pid, w = nb.page_ids[0], Window(nb)

    def work(gate):
        w.write(pid, stroke("one", 500, 500))
        w._write_aside()
        w.write(pid, stroke("two", 500, 900))
        threading.Timer(0.1, gate.go.set).start()
        assert w.save_now()
        assert on_disk(nb, pid) == ["one", "two"]
    with_gate(work)


def test_a_full_disk_is_told_and_the_page_waits(tmp):
    nb = notebook(tmp)
    pid, w = nb.page_ids[0], Window(nb)

    def work(gate):
        gate.fail = OSError(28, "No space left on device")
        gate.go.set()
        w.write(pid, stroke("one", 500, 500))
        w._write_aside()
        w._written()
        assert len(w.failed) == 1 and w.dirty == {pid}
        gate.fail = None
        assert w.save_now() and on_disk(nb, pid) == ["one"]
    with_gate(work)


def test_who_writes_on_and_on_is_saved_meanwhile(tmp):
    nb = notebook(tmp)
    pid, w = nb.page_ids[0], Window(nb)
    waits, was = [], (GLib.timeout_add, GLib.source_remove, GLib.get_monotonic_time)
    clock = [0]
    GLib.timeout_add = lambda ms, _work: waits.append(ms) or 1
    GLib.source_remove = lambda _source: None
    GLib.get_monotonic_time = lambda: clock[0] * 1000
    try:
        for n in range(8):                      # a stroke every half second
            w.write(pid, stroke("s%d" % n, 500, 500 + n * 300))
            clock[0] += 500
    finally:
        GLib.timeout_add, GLib.source_remove, GLib.get_monotonic_time = was
    assert waits[0] == window.SAVE_MS and waits[5] == 500 and waits[6] == 1, waits


def test_typed_words_do_not_wait_for_a_pause():
    asked, was = [], GLib.timeout_add
    GLib.timeout_add = lambda ms, work: asked.append(ms) or 7
    try:
        it = types.SimpleNamespace(editor=None, editing={"keep": 0}, _keep_due=None)
        for _letter in range(5):
            canvas.Canvas._editor_grew(it)
    finally:
        GLib.timeout_add = was
    assert asked == [canvas.KEEP_MS]


def test_another_computers_strokes_are_merged_and_not_written_over(tmp):
    nb = notebook(tmp)
    pid, w = nb.page_ids[0], Window(nb)
    w.canvas, w.syncer, w.keys, w.thumbs = quiet_canvas(), None, {}, {}
    w.write(pid, stroke("mine", 500, 500))
    other = model.open_notebook(nb.path)
    other.page(pid)["items"] = [stroke("theirs", 500, 2000)]
    other.save_page(pid)
    w._write_aside()
    w._written()
    assert sorted(on_disk(nb, pid)) == ["mine", "theirs"]


def quiet_canvas():
    nothing = lambda *_a: None                  # noqa: E731
    return types.SimpleNamespace(page_changed=nothing, forget_history=nothing, finish_text=nothing, clear_selection=nothing, pages_changed=nothing)


def test_a_pull_while_the_disk_is_waited_for(tmp):
    """The other computer's strokes come in between the look at the file and the new one in its place."""
    nb = notebook(tmp)
    pid, w = nb.page_ids[0], Window(nb)
    w.canvas, w.syncer, w.keys, w.thumbs = quiet_canvas(), None, {}, {}
    w._schedule_save = lambda: None

    def work(gate):
        w.write(pid, stroke("mine", 500, 500))
        w._write_aside()
        other = model.open_notebook(nb.path)
        other.page(pid)["items"] = [stroke("theirs", 500, 2000)]
        text = other.page_text(pid)
        gate.write(nb.page_path(pid), text)
        gate.go.set()
        w._written()
        assert on_disk(nb, pid) == ["theirs"] and w.dirty == {pid} and not w.failed
        w._write_aside()
        w._written()
        assert sorted(on_disk(nb, pid)) == ["mine", "theirs"] and not w.dirty
    with_gate(work)


def test_a_page_another_computer_added_stays(tmp):
    """Each save writes the list of pages, too: one that came with a pull a moment before was gone from it."""
    for at_once in (True, False):
        nb = notebook(os.path.join(str(tmp), str(at_once)))
        pid, w = nb.page_ids[0], Window(nb)
        w.canvas, w.syncer, w.keys, w.thumbs = quiet_canvas(), None, {}, {}
        w.write(pid, stroke("mine", 500, 500))
        new = model.open_notebook(nb.path).add_page()
        if at_once:
            assert w.save_now()
        else:
            w._write_aside()
            w._written()
        assert model.open_notebook(nb.path).page_ids == [pid, new] and on_disk(nb, pid) == ["mine"]


def test_a_password_put_on_by_another_computer_is_not_written_away(tmp):
    """Without what notebook.json says about it nobody could ever open the pages again."""
    from kitenotes import dialogs
    nb = notebook(tmp)
    pid, w = nb.page_ids[0], Window(nb)
    w.canvas, w.syncer, w.keys, w.thumbs = quiet_canvas(), None, {}, {}
    w.nb_title = types.SimpleNamespace(get_text=lambda: "Test")
    w.write(pid, stroke("mine", 500, 500))
    other = model.open_notebook(nb.path)
    other.page(pid)["items"] = [stroke("theirs", 500, 2000)]
    other.encrypt("secret words")
    was, dialogs.ask_password = dialogs.ask_password, lambda *_a, **_b: "secret words"
    try:
        assert w.save_now()
    finally:
        dialogs.ask_password = was
    again = model.open_notebook(nb.path)
    assert again.encrypted
    again.unlock("secret words")
    assert sorted(i["id"] for i in again.page(pid)["items"]) == ["mine", "theirs"]
    with open(nb.page_path(pid), encoding="utf-8") as f:
        assert "points" not in f.read()


def test_strokes_that_a_pull_has_just_brought_are_not_written_away(tmp):
    """Git has merged, its news is still on its way to the window, and whole pages are written: other paper, a password."""
    for what in ("paper", "password", "not open"):
        nb = notebook(os.path.join(str(tmp), what))
        pid, w = nb.page_ids[0], Window(nb)
        w.canvas, w.syncer, w.keys, w.thumbs = quiet_canvas(), None, {}, {}
        w._files, w._try = types.MethodType(window.NotesWindow._files, w), types.MethodType(window.NotesWindow._try, w)
        w.write(pid, stroke("mine", 500, 500))
        assert w.save_now()
        other = model.open_notebook(nb.path)
        other.page(pid)["items"].append(stroke("theirs", 500, 2000))
        other.save_page(pid)
        if what != "paper":
            other.save_notebook()

        def write():
            if what == "paper":
                nb.page(pid)["pattern"] = "dots"
                nb.save_page(pid)
            else:
                nb.encrypt("secret words")
        assert w._try("", write)[0]
        again = model.open_notebook(nb.path)
        if again.encrypted:
            again.unlock("secret words")
        assert sorted(i["id"] for i in again.page(pid)["items"]) == ["mine", "theirs"], what


def test_a_password_changed_elsewhere_is_asked_for_once(tmp):
    """While the question is open the save's second is over, and more news comes."""
    from kitenotes import dialogs
    nb = notebook(tmp)
    pid, w = nb.page_ids[0], Window(nb)
    w.canvas, w.syncer, w.keys, w.thumbs = quiet_canvas(), None, {}, {}
    w.nb_title = types.SimpleNamespace(get_text=lambda: "Test")
    nb.encrypt("first words")
    w.write(pid, stroke("old", 500, 500))
    assert w.save_now()
    w.write(pid, stroke("mine", 500, 900))
    other = model.open_notebook(nb.path)
    other.unlock("first words")
    other.change_password("other words")
    other.page(pid)["items"].append(stroke("theirs", 500, 2000))
    other.save_page(pid)
    asked = []

    def ask(*_a, **_b):
        asked.append(1)
        if len(asked) == 1:             # what its loop does meanwhile
            w._save_due()
            other.page(pid)["items"].append(stroke("later", 500, 3000))
            other.save_page(pid)
            w._files_changed([nb.own_path, nb.page_path(pid)])
        return "other words"
    was, dialogs.ask_password = dialogs.ask_password, ask
    try:
        w._files_changed([nb.own_path, nb.page_path(pid)])
        assert w.save_now()
    finally:
        dialogs.ask_password = was
    assert len(asked) == 1, "asked %d times" % len(asked)
    again = model.open_notebook(nb.path)
    again.unlock("other words")
    assert sorted(i.get("id") for i in again.page(pid)["items"]) == ["later", "mine", "old", "theirs"]
    assert not any("enc" in i for i in again.page(pid)["items"])
    assert sorted(i.get("id") for i in nb.page(pid)["items"]) == ["later", "mine", "old", "theirs"] and not w.failed


def test_a_long_notebook_is_not_read_to_be_opened(tmp):
    nb = notebook(tmp, 5)
    for pid in nb.page_ids:
        nb.page(pid)["items"] = [stroke("x", 500, 500)]
        nb.save_page(pid)
    pdf = nb.page_ids[2]
    nb.page(pdf)["background"] = {"pdf": "a.pdf", "page": 0, "w": 10000, "h": 20000}
    nb.save_page(pdf)
    nb = model.open_notebook(nb.path)
    assert [nb.size_mm(pid)[0] for pid in nb.page_ids][1:3] == [210, 100] and nb.pages == {}
    cut = nb.page_path(nb.page_ids[3])
    with open(cut, "r+b") as f:
        f.truncate(os.path.getsize(cut) // 2)
    nb.reload()
    assert [nb.size_mm(pid) for pid in nb.page_ids] and list(nb.damaged) == [nb.page_ids[3]], "a file cut short is found"
    with open(nb.page_path(nb.page_ids[4]), "r+", encoding="utf-8") as f:
        text = f.read()
        f.seek(0)
        f.write(text.replace('  "items": [\n', '  "items": [\n<<<<<<< HEAD\n'))
    assert model.in_conflict(nb.page_path(nb.page_ids[4])) and not model.in_conflict(nb.page_path(nb.page_ids[0]))


def test_a_page_that_was_let_go_comes_back_as_it_is_on_the_disk(tmp):
    nb = notebook(tmp, 2)
    pid = nb.page_ids[0]
    nb.page(pid)["items"] = [stroke("x", 500, 500)]
    nb.save_page(pid)
    size = nb.size_mm(pid)
    nb.let_go(pid)
    assert pid not in nb.pages and nb.size_mm(pid) == size and pid not in nb.pages
    assert [i["id"] for i in nb.page(pid)["items"]] == ["x"] and [i["id"] for i in nb.saved[pid]] == ["x"]


class Pages:
    """The canvas's pictures without a screen."""
    for _name in ("page_changed", "_mend", "_draw_part", "_page_near", "_page_version"):
        locals()[_name] = getattr(canvas.Canvas, _name)
    _new_picture = staticmethod(canvas.Canvas._new_picture)

    def __init__(self, nb, scale=4.0):
        self.nb, self.scale, self.cache, self.versions, self.lifted, self.redrawn = nb, scale, {}, {}, set(), []
        self.area = types.SimpleNamespace(get_scale_factor=lambda: 2)

    def _skip_ids(self, _pid):
        return self.lifted

    def _queue_page(self, _pid, box=None):
        self.redrawn.append(box)

    def fresh(self, pid):
        surface = self._new_picture(*self.nb.size_mm(pid), self.scale, 2)
        render.draw_page(cairo.Context(surface), self.nb, pid, self.scale, skip=self.lifted)
        surface.flush()
        return surface

    def change(self, pid, after):
        before = list(self.nb.page(pid)["items"])
        self.nb.page(pid)["items"] = after
        self.page_changed(pid, canvas.changed_box(before, after))


def test_a_part_drawn_again_looks_like_the_page_drawn_anew(tmp):
    nb = notebook(tmp)
    pid = nb.page_ids[0]
    one, two, three = stroke("one", 2000, 2000), stroke("two", 2500, 2100, "highlighter", "#ffd600"), stroke("three", 2300, 2050)
    words = {"id": "w", "type": "text", "x": 2100, "y": 2300, "w": 6000, "text": "Tails: gjpqy", "size": 200, "colour": "#000000", "t": 1}
    nb.page(pid)["items"] = [one, two, three, words]
    pages = Pages(nb)
    pages.cache[pid] = (pages.scale, pages._page_version(pid), pages.fresh(pid))

    def same(what):
        assert pid in pages.cache and pages.redrawn[-1] is not None, "%s: all was drawn again" % what
        assert bytes(pages.cache[pid][2].get_data()) == bytes(pages.fresh(pid).get_data()), what
    pages.change(pid, [one, three, words])                                  # rubbed out
    same("the marker's line is gone")
    pages.change(pid, [one, three, words, dict(one, id="copy", points=[v + 700 for v in one["points"]])])
    same("a copy came")
    pages.lifted = {"three"}                                                # taken in the hand
    pages.page_changed(pid, canvas.changed_box([three], []))
    same("one is lifted")
    pages.lifted = set()
    pages.change(pid, [one, words])                                         # put back, and another one gone meanwhile
    same("put back and rubbed out")


def test_another_order_draws_the_whole_page():
    a, b = stroke("a", 0, 0), stroke("b", 0, 0)
    assert canvas.changed_box([a, b], [b, a]) is None
    assert canvas.changed_box([a, b], [a, b]) is None
