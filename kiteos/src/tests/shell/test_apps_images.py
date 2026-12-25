"""Image Viewer: folder listing, zoom maths and the wallpaper file (no GTK)."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell",
                                "usr", "lib", "kite", "apps"))
from kiteapps import imglist  # noqa: E402


def make(tmp_path, names):
    for n in names:
        (tmp_path / n).write_bytes(b"x")


def test_natural_order_and_filter(tmp_path):
    make(tmp_path, ["img10.png", "img2.PNG", "Img1.jpg", "notes.txt", ".hidden.png", "b.gif"])
    (tmp_path / "folder.png").mkdir()
    got = [os.path.basename(p) for p in imglist.list_folder(str(tmp_path))]
    assert got == ["b.gif", "Img1.jpg", "img2.PNG", "img10.png"]


def test_list_from_a_file_or_folder(tmp_path):
    make(tmp_path, ["a.png", "b.png"])
    assert imglist.list_folder(str(tmp_path / "b.png")) == imglist.list_folder(str(tmp_path))
    assert imglist.list_folder(str(tmp_path / "missing" / "x.png")) == []


def test_index_of(tmp_path):
    make(tmp_path, ["a.png", "b.png"])
    files = imglist.list_folder(str(tmp_path))
    assert imglist.index_of(files, str(tmp_path / "b.png")) == 1
    assert imglist.index_of(files, str(tmp_path / "." / "a.png")) == 0
    assert imglist.index_of(files, str(tmp_path / "zzz.png")) == -1


def test_step():
    assert imglist.step(0, 5, -1) == 4
    assert imglist.step(4, 5, 1) == 0
    assert imglist.step(4, 5, 1, wrap=False) == 4
    assert imglist.step(2, 0, 1) == -1


def test_fit_zoom():
    assert imglist.fit_zoom(4000, 3000, 1000, 750) == 0.25
    assert imglist.fit_zoom(200, 100, 1000, 750) == 1.0           # small stays at 100 %
    assert imglist.fit_zoom(200, 100, 1000, 750, upscale=True) == 5.0
    assert imglist.fit_zoom(0, 0, 10, 10) == 1.0


def test_offsets():
    assert imglist.clamp_offset(-50, 400, 1000) == 300             # centred
    assert imglist.clamp_offset(50, 2000, 1000) == 0                # no gap at the left
    assert imglist.clamp_offset(-1500, 2000, 1000) == -1000        # no gap at the right
    assert imglist.zoom_about(1.0, 2.0, 0, 100) == -100            # point under the cursor stays
    assert imglist.clamp_zoom(100) == imglist.ZOOM_MAX
    assert imglist.clamp_zoom(0) == imglist.ZOOM_MIN


def test_rotate():
    assert imglist.rotate_degrees(270, 90) == 0
    assert imglist.rotate_degrees(0, -90) == 270


def test_descriptions():
    assert imglist.describe_size(0) == "0 B"
    assert imglist.describe_size(1500) == "1.5 KB"
    assert imglist.describe_size(3_400_000_000) == "3.4 GB"


def test_set_wallpaper_merges(tmp_path):
    cfg = tmp_path / "kite" / "desktop.json"
    cfg.parent.mkdir()
    cfg.write_text(json.dumps({"other": 1, "wallpaper": "/old.jpg"}))
    imglist.set_wallpaper("/pics/new.jpg", str(cfg))
    data = json.loads(cfg.read_text())
    assert data == {"other": 1, "wallpaper": "/pics/new.jpg"}
    assert [p.name for p in cfg.parent.iterdir()] == ["desktop.json"]     # no temp file left


def test_set_wallpaper_creates_and_survives_bad_file(tmp_path):
    cfg = tmp_path / "new" / "desktop.json"
    imglist.set_wallpaper("/a.png", str(cfg))
    assert json.loads(cfg.read_text()) == {"wallpaper": "/a.png"}
    cfg.write_text("garbage")
    imglist.set_wallpaper("/b.png", str(cfg))
    assert json.loads(cfg.read_text()) == {"wallpaper": "/b.png"}


def test_figures_that_are_no_numbers_do_not_stop_the_list(tmp_path):
    make(tmp_path, ["m².png", "²3.png", "a.png"])
    assert len(imglist.list_folder(str(tmp_path))) == 3
