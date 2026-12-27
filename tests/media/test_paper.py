"""Notes' pages while they move (kitemedia/paper.py), without a screen: which picture is drawn next, what stays in memory."""
import types

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gst", "1.0")
from kitemedia import notes, paper  # noqa: E402
from kitenotes import canvas  # noqa: E402

FIT = 344 / 148.0               # px a millimetre when an A5 page fills the phone


class Picture:
    def __init__(self, w, h):
        self.w, self.h = w, h

    def get_width(self):
        return self.w

    def get_height(self):
        return self.h


class Pages:
    for _name in ("_needed", "_make_room", "_too_many", "_in_sight", "_wanted", "_sheet", "forget_far"):
        locals()[_name] = getattr(paper.Canvas, _name)
    for _name in ("_page_index", "_page_version", "page_x"):
        locals()[_name] = getattr(canvas.Canvas, _name)
    cache_pixels = notes.Canvas.cache_pixels
    gesture = active = editing = selection = None

    def __init__(self, pages=60, zoom=1.0, at=20.4, gliding=False):
        ids = ["p%d" % n for n in range(pages)]
        self.scale, self.gliding, self.moving = FIT * zoom, gliding, gliding
        self.nb = types.SimpleNamespace(page_ids=ids, pages={}, let_go=lambda pid: self.nb.pages.pop(pid))
        self.area = types.SimpleNamespace(get_scale_factor=lambda: 3, get_allocated_width=lambda: 360)
        w, h = 148 * self.scale, 210 * self.scale
        self.layout = [(pid, 8 + n * (h + 24), w, h) for n, pid in enumerate(ids)]
        self.doc_w, self.sx, self.sy = w + 16, 0, at * (h + 24)
        self.cache, self.versions, self.sheets, self.failed, self.current = {}, {}, [], set(), ids[int(at)]

    def _view_size(self):
        return 360, 740

    def _fit_zoom(self, _width):
        return FIT / canvas.PPMM

    def _moving(self):
        return self.moving

    def _skip_ids(self, _pid):
        return ()

    def draw(self, most=200):
        """Draw what is asked for until nothing is -> what was drawn."""
        done = []
        while (job := self._needed()) is not None:
            pid, scale = job
            done.append(job)
            assert len(done) < most, "it goes round and round: %s" % done[-6:]
            picture = Picture(round(148 * scale * 3), round(210 * scale * 3))
            self.cache[pid] = (scale, self._page_version(pid), picture)
            self.sheets = [(e[2], None) for e in self.cache.values()]
            self._make_room()
        return done

    def total(self):
        return sum(paper.size_of(e[2]) for e in self.cache.values())


def test_it_comes_to_rest_at_every_size_and_place():
    for zoom in (0.4, 0.7, 1.0, 1.3, 1.7, 2.4, 3.5, 7.8):
        for at in (0, 0.5, 20.4, 58.9):
            pages = Pages(zoom=zoom, at=at)
            pages.draw()
            seen = {pid for pid, *_rest in pages._in_sight()}
            assert all(pages.cache[pid][0] == pages._wanted(148 * pages.scale, 210 * pages.scale)[0] for pid in seen), "all in sight is sharp"
            assert pages.total() <= max(paper.PIXELS + paper.SLACK, len(seen) * pages.cache_pixels + paper.SLACK), (zoom, at, pages.total())


def test_a_long_way_through_a_notebook_keeps_little():
    pages = Pages()
    for n in range(60):
        pages.sy, pages.current = n * (210 * pages.scale + 24), "p%d" % n
        pages.nb.pages.update({pid: {} for pid, *_rest in pages._in_sight()})
        pages.draw()
        pages.forget_far(set())
        assert pages.total() <= paper.PIXELS + paper.SLACK and len(pages.nb.pages) <= paper.READ


def test_who_throws_it_gets_a_small_picture_first():
    pages = Pages(gliding=True)
    done = pages.draw()
    seen = [pid for pid, *_rest in pages._in_sight()]
    assert [pid for pid, _scale in done[:len(seen)]] == seen and all(s == pages.scale / paper.SMALL for _p, s in done[:len(seen)])
    assert {pid for pid, s in done if s == pages.scale} == set(seen), "sharp ones only where one looks"


def test_what_is_not_on_the_disk_stays():
    pages = Pages()
    pages.nb.pages = {pid: {} for pid in pages.nb.page_ids}
    pages.forget_far({"p0", "p59"})
    assert {"p0", "p59", "p20"} <= set(pages.nb.pages) and len(pages.nb.pages) == paper.READ + 2
