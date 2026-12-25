import collections
import json
import os
import subprocess
import time
import types

import pytest

from kitefiles import engine
from kitemedia import camera, lens, plug, space, terminal, text
from kitemedia.files import jobs
from kitemedia.longlist import PHOTOS, ROWS, TILES, LongList
from kitenotes import canvas as notes_canvas
from kitenotes import model


# ---------------------------------------------------- a copy to a card --
def test_a_card_that_was_pulled_out_ends_the_copy(tmp_path, monkeypatch):
    source, card = tmp_path / "a", tmp_path / "card"
    source.write_text("x")
    card.mkdir()
    monkeypatch.setattr(jobs.trash, "mount_point", lambda p: str(card) if str(p).startswith(str(card)) else "/")
    guard = jobs.Guard([str(source)], str(card))
    guard.check()                               # there: nothing
    card.rmdir()
    with pytest.raises(jobs.Gone):
        guard.check()
    assert guard.gone_name == "“card”"


def test_no_room_is_said_before_the_first_byte(tmp_path, monkeypatch):
    (tmp_path / "big").write_bytes(b"x" * 5000)
    dest = tmp_path / "to"
    dest.mkdir()
    real = os.statvfs(tmp_path)
    small = types.SimpleNamespace(f_bavail=1, f_frsize=4096, f_blocks=real.f_blocks)
    monkeypatch.setattr(jobs.os, "statvfs", lambda _p: small)
    guard = jobs.Guard([str(tmp_path / "big")], str(dest))
    copy = engine.Job("copy", [str(tmp_path / "big")], str(dest))
    copy.ready = guard.room
    with pytest.raises(jobs.Trouble, match="not enough room"):
        copy.run()
    assert os.listdir(dest) == []


def test_what_was_copied_is_written_out(tmp_path):
    guard = jobs.Guard([str(tmp_path / "x")], str(tmp_path))
    guard.write_out()                           # syncfs on a real file system: no complaint


# ------------------------------------------------------- the long list --
def plan(kind, items, width=328, columns=3, sections=None):
    owner = types.SimpleNamespace(kind=kind, columns=columns, row_h=72, words_h=40, head_h=26, ratio=0.72, width=0,
                                  sections=sections or [(None, list(range(items)))])
    owner._cell_size = lambda w: LongList._cell_size(owner, w)
    return LongList._plan(owner, width), owner


def test_ten_thousand_rows_are_planned_without_a_widget():
    began = time.monotonic()
    (tops, total), owner = plan(ROWS, 10000)
    assert total == 720000 and tops == [(0, 0, 720000)]
    assert owner.width == 0                     # a width that was only asked for is not taken
    assert time.monotonic() - began < 0.05


def test_cells_of_a_grid_are_equal_and_even():
    for width in range(300, 420):
        for columns, gap in ((3, space.PHOTO_GAP), (2, space.TILE_GAP), (4, space.KEY_GAP)):
            left, cell = space.even(width, columns, gap)
            right = width - left - cell * columns - gap * (columns - 1)
            assert cell == int(cell) and 0 <= right - left <= 1
    assert space.even(328, 4, space.KEY_GAP) == (0, 76)


def test_sections_stand_apart():
    (tops, total), _o = plan(PHOTOS, 0, sections=[("December", [1, 2, 3, 4]), ("November", [5])])
    (top0, body0, end0), (top1, body1, end1) = tops
    assert top0 == 0 and body0 == 26 and top1 - end0 == space.SECTION_GAP and total == end1
    side = space.even(328, 3, space.PHOTO_GAP)[1]
    assert end0 - body0 == 2 * side + space.PHOTO_GAP and end1 - body1 == side
    assert plan(TILES, 3)[0][1] == int(space.even(328, 3, space.TILE_GAP)[1] * 0.72) + 40


# ------------------------------------------------------------- Camera --
class Motor:
    low, high = 0, 1000

    def __init__(self):
        self.at, self.moves = 0, 0

    def move(self, position):
        self.at, self.moves = position, self.moves + 1


@pytest.mark.parametrize("best", (0, 130, 500, 777, 1000))
def test_the_lens_ends_where_the_picture_is_sharpest(best):
    motor, over = Motor(), []
    search = lens.Search(motor, lambda: over.append(motor.at))
    frames = 0
    while not over:
        search.frame(1e6 / (1 + ((motor.at - best) / 90.0) ** 2))
        frames += 1
        assert frames < 90                      # three seconds of the camera at the very most
    assert abs(over[0] - best) < 60


def test_sharpness_knows_edges():
    flat, edged = bytes(120 * 90), bytes((255 if x % 8 < 4 else 0) for _y in range(90) for x in range(120))
    assert lens.sharpness(flat, 120, 120, 90, 0.5, 0.5) == 0 < lens.sharpness(edged, 120, 120, 90, 0.5, 0.5)
    for corner in ((0, 0), (1, 1), (0, 1)):     # a tap in a corner stays inside the picture
        assert lens.sharpness(edged, 120, 120, 90, *corner) > 0


def test_the_camera_runs_whole_and_smooth():
    mode = collections.namedtuple("Mode", "fps")
    sizes = [(4608, 3456, mode(10)), (2304, 1728, mode(30)), (1920, 1080, mode(30)), (1280, 720, mode(60)), (640, 480, mode(30))]
    assert camera.phone_choice(sizes)[:2] == (2304, 1728)
    assert camera.phone_choice(sizes, video=True)[:2] == (1920, 1080)
    assert camera.phone_choice(sizes[:1]) is not None and camera.phone_choice([]) is None


def test_a_video_is_made_smaller_and_keeps_its_shape():
    assert camera.record_size(1920, 1080, 1280) == (1280, 720)
    assert camera.record_size(1080, 1920, 1280) == (720, 1280)
    assert camera.record_size(641, 479, 1280) == (640, 478)     # encoders want even numbers


# -------------------------------------------------------- Text Editor --
def test_a_draft_comes_back_as_it_was():
    text.write_draft("0001", path="/x/a.md", text="Grüße\n", encoding="iso-8859-1", newline="\r\n", cursor=3, stamp=[1, 2])
    text.write_draft("0002", path=None, text="", encoding="utf-8", newline="\n", cursor=0, stamp=None)
    (name, first), (_n, second) = text.read_drafts()
    assert name == "0001" and first["text"] == "Grüße\n" and first["newline"] == "\r\n" and second["path"] is None
    text.drop_draft("0001")
    text.drop_draft("0001")                     # gone already: nothing
    assert [n for n, _w in text.read_drafts()] == ["0002"]


def test_a_damaged_draft_stays_for_a_person_to_read():
    text.write_draft("0001", text="words")
    folder = text.drafts_folder()
    with open(os.path.join(folder, "0002.json"), "w") as f:
        f.write('{"text": "half')
    assert [n for n, _w in text.read_drafts()] == ["0001"]
    assert os.path.exists(os.path.join(folder, "0002.json"))


# ------------------------------------------------------------ Terminal --
def test_the_work_of_a_command_is_seen():
    shell = subprocess.Popen(["sh", "-c", "while :; do :; done & sleep 9 & wait"], start_new_session=True)
    try:
        time.sleep(0.3)
        first = terminal.used_by(shell.pid)
        time.sleep(0.4)
        assert terminal.used_by(shell.pid) > first
    finally:
        os.killpg(shell.pid, 9)
        shell.wait()


# --------------------------------------------------------------- Notes --
class Typing:
    """The canvas's own text code without a screen."""
    keep_text = notes_canvas.Canvas.keep_text
    finish_text = notes_canvas.Canvas.finish_text
    _as_before = notes_canvas.Canvas._as_before

    def __init__(self, nb):
        self.nb, self.words, self.undo, self.saved = nb, "", [], []
        self.area = types.SimpleNamespace(grab_focus=lambda: None)
        self.editor = self.editing = None

    def start(self, pid, item, new):
        self.editing = {"page": pid, "item": dict(item), "new": new, "keep": 0,
                        "was": next((i for i in self.nb.page(pid)["items"] if i["id"] == item["id"]), None)}
        self.editor = types.SimpleNamespace(destroy=lambda: None)

    def _typed(self):
        return self.words

    def remove(self, _view):
        pass

    def page_changed(self, _pid):
        pass

    def on_changed(self, pid):
        self.nb.save_page(pid)
        self.saved.append(pid)

    def _apply(self, pid, before, after):
        self.nb.page(pid)["items"] = after
        self.undo.append((before, after))
        self.on_changed(pid)


@pytest.fixture
def typing(tmp_path):
    nb = model.create(str(tmp_path), "Test")
    return Typing(nb), nb.page_ids[0], {"id": "box", "type": "text", "x": 0, "y": 0, "w": 100, "text": "", "size": 110,
                                        "bold": False, "colour": "#000000", "t": 1}


def on_disk(nb, pid):
    with open(nb.page_path(pid), encoding="utf-8") as f:
        return [i.get("text") for i in json.load(f)["items"]]


def test_typed_words_are_on_the_disk_before_the_box_is_closed(typing):
    page, pid, box = typing
    page.start(pid, box, True)
    page.words = "Hold the"
    page.keep_text()
    assert on_disk(page.nb, pid) == ["Hold the"] and page.editing is not None and page.undo == []
    page.words = "Hold the line"
    page.finish_text()
    assert on_disk(page.nb, pid) == ["Hold the line"]
    (before, after), = page.undo                # one step, back to the empty page
    assert before == [] and [i["text"] for i in after] == ["Hold the line"]


def test_what_a_merge_brought_meanwhile_stays(typing):
    page, pid, box = typing
    page.start(pid, box, True)
    page.words = "mine"
    page.keep_text()
    page.nb.page(pid)["items"] = page.nb.page(pid)["items"] + [dict(box, id="other", text="theirs")]
    page.finish_text()
    assert sorted(on_disk(page.nb, pid)) == ["mine", "theirs"]
    assert [i["text"] for i in page.undo[0][0]] == ["theirs"]


def test_words_taken_back_leave_nothing(typing):
    page, pid, box = typing
    page.start(pid, box, True)
    page.words = "x"
    page.keep_text()
    page.words = ""
    page.finish_text()
    assert on_disk(page.nb, pid) == [] and page.undo == []


def test_a_box_that_was_opened_only_stays_as_it_was(typing):
    page, pid, box = typing
    old = dict(box, text="before")
    page.nb.page(pid)["items"] = [old]
    page.start(pid, old, False)
    page.words = "before and after"
    page.keep_text()
    page.words = "before"
    page.finish_text()
    assert on_disk(page.nb, pid) == ["before"] and page.undo == []


# --------------------------------------------------- headphones pulled out --
def test_where_the_sound_comes_out():
    sinks = [{"name": "a8", "active_port": "[Out] Speaker"}, {"name": "bluez_output.1", "active_port": "headset-output"}]
    assert plug.own_speaker(sinks, "a8") is True and plug.own_speaker(sinks, "bluez_output.1") is False
    assert plug.own_speaker([dict(sinks[0], active_port="[Out] Headphones")], "a8") is False
    assert plug.own_speaker([{"name": "x", "active_port": None}], "x") is None and plug.own_speaker([], "x") is None
