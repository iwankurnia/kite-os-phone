"""Typed words reach the page, and the disk, while the text box is still open;
undo knows one step; a picture that says it is enormous is not opened."""
import json
import os
import struct
import sys
import types
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-notes", "usr", "lib",
                                "kite", "notes"))
import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "lib",
                                "kite", "ui"))
from kitenotes import canvas, model, render  # noqa: E402

BOX = {"id": "box", "type": "text", "x": 0, "y": 0, "w": 100, "text": "", "size": 110, "bold": False,
       "colour": "#000000", "t": 1}


class Typing:
    """The canvas's own text code without a screen."""
    keep_text = canvas.Canvas.keep_text
    finish_text = canvas.Canvas.finish_text
    _as_before = canvas.Canvas._as_before

    def __init__(self, tmp, item=None):
        self.nb = model.create(str(tmp), "Test")
        self.pid, self.words, self.undo = self.nb.page_ids[0], "", []
        self.area = types.SimpleNamespace(grab_focus=lambda: None)
        self.nb.page(self.pid)["items"] = [item] if item else []
        self.editing = {"page": self.pid, "item": dict(item or BOX), "new": item is None, "keep": 0, "was": item}
        self.editor = types.SimpleNamespace(destroy=lambda: None)

    def _typed(self):
        return self.words

    def remove(self, _view):
        pass

    def page_changed(self, _pid, _box=None):
        pass

    def on_changed(self, pid):
        self.nb.save_page(pid)

    def _apply(self, pid, before, after):
        self.nb.page(pid)["items"] = after
        self.undo.append((before, after))
        self.on_changed(pid)

    def on_disk(self):
        with open(self.nb.page_path(self.pid), encoding="utf-8") as f:
            return [i.get("text") for i in json.load(f)["items"]]


def test_typed_words_are_on_the_disk_before_the_box_is_closed(tmp):
    page = Typing(tmp)
    page.words = "Hold the"
    page.keep_text()
    assert page.on_disk() == ["Hold the"] and page.editing is not None and page.undo == []
    page.words = "Hold the line"
    page.finish_text()
    assert page.on_disk() == ["Hold the line"]
    (before, after), = page.undo                # one step, back to the empty page
    assert before == [] and [i["text"] for i in after] == ["Hold the line"]


def test_what_a_merge_brought_meanwhile_stays(tmp):
    page = Typing(tmp)
    page.words = "mine"
    page.keep_text()
    page.nb.page(page.pid)["items"] = page.nb.page(page.pid)["items"] + [dict(BOX, id="other", text="theirs")]
    page.finish_text()
    assert sorted(page.on_disk()) == ["mine", "theirs"]
    assert [i["text"] for i in page.undo[0][0]] == ["theirs"]


def test_words_taken_back_leave_nothing(tmp):
    page = Typing(tmp)
    page.words = "x"
    page.keep_text()
    page.words = ""
    page.finish_text()
    assert page.on_disk() == [] and page.undo == []


def test_a_box_that_was_opened_only_stays_as_it_was(tmp):
    page = Typing(tmp, dict(BOX, text="before"))
    page.words = "before and after"
    page.keep_text()
    page.words = "before"
    page.finish_text()
    assert page.on_disk() == ["before"] and page.undo == []


def test_a_picture_that_says_it_is_enormous_is_not_opened(tmp):
    def png(side):
        def chunk(kind, data):
            return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        path = os.path.join(str(tmp), "%d.png" % side)
        with open(path, "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", side, side, 1, 0, 0, 0, 0)) +
                    chunk(b"IDAT", zlib.compress((b"\0" + b"\0" * ((side + 7) // 8)) * min(side, 64))) +
                    chunk(b"IEND", b""))
        return path
    assert render.pixbuf(png(60000)) is None
    assert render.pixbuf(png(64)).get_width() == 64
