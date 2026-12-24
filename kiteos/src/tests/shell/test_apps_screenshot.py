"""Screenshot: names, window rectangles, command lines (no GTK)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell",
                                "usr", "lib", "kite", "apps"))
from kiteapps import shots  # noqa: E402

VIEWS = [
    {"app-id": "kite-wallpaper", "layer": "background", "mapped": True,
     "geometry": {"x": 0, "y": 0, "width": 1366, "height": 768}},
    {"app-id": "kite-panel", "layer": "top", "mapped": True,
     "geometry": {"x": 0, "y": 728, "width": 1366, "height": 40}},
    {"app-id": "kite-terminal", "title": "Terminal", "layer": "workspace", "mapped": True, "role": "toplevel",
     "geometry": {"x": 253, "y": 78, "width": 860, "height": 573}},
    {"app-id": "kite-text", "title": "Hidden", "layer": "workspace", "mapped": True, "minimized": True,
     "geometry": {"x": 0, "y": 0, "width": 100, "height": 100}},
    {"app-id": "kite-calc", "title": "Zero", "layer": "workspace", "mapped": True,
     "geometry": {"x": 0, "y": 0, "width": 0, "height": 0}},
    {"app-id": "kite-screenshot", "title": "Screenshot", "layer": "workspace", "mapped": True,
     "geometry": {"x": 10, "y": 10, "width": 500, "height": 400}},
    {"app-id": "kite-preview", "title": "Preview", "layer": "workspace", "mapped": False,
     "geometry": {"x": 1, "y": 1, "width": 50, "height": 50}},
    "junk",
]


def test_window_rects_keep_only_real_windows():
    assert shots.window_rects(VIEWS) == [(253, 78, 860, 573, "Terminal")]
    assert shots.window_rects(None) == []


def test_window_rects_count_over_all_screens():
    outputs = [{"id": 1, "geometry": {"x": 0, "y": 1080, "width": 1536, "height": 960}},
               {"id": 2, "geometry": {"x": 0, "y": 0, "width": 1920, "height": 1080}}]

    def view(output, x, title):
        return {"app-id": "a", "title": title, "layer": "workspace", "output-id": output,
                "geometry": {"x": x, "y": 40, "width": 600, "height": 400}}
    views = [view(1, 100, "below"), view(2, 100, "above"), view(1, 1636, "next desktop"), view(1, -200, "at the edge")]
    assert shots.window_rects(views, outputs) == [
        (100, 1120, 600, 400, "below"), (100, 40, 600, 400, "above"), (-200, 1120, 600, 400, "at the edge")]


def test_slurp_input_and_parse():
    text = shots.slurp_input([(1, 2, 30, 40, "a"), (5, 6, 7, 8, "b")])
    assert text == "1,2 30x40\n5,6 7x8\n"
    assert shots.parse_geometry("10,20 300x200\n") == (10, 20, 300, 200)
    assert shots.parse_geometry("garbage") is None
    assert shots.parse_geometry("1,2 0x5") is None


def test_grim_command():
    assert shots.grim_command("/t/x.png") == ["grim", "/t/x.png"]
    assert shots.grim_command("/t/x.png", (1, 2, 3, 4)) == ["grim", "-g", "1,2 3x4", "/t/x.png"]


def test_unique_name_never_overwrites(tmp_path):
    first = shots.unique_name(str(tmp_path), now=1_700_000_000)
    open(first, "w").close()
    second = shots.unique_name(str(tmp_path), now=1_700_000_000)
    assert first != second and second.endswith(" (2).png")
    open(second, "w").close()
    assert shots.unique_name(str(tmp_path), now=1_700_000_000).endswith(" (3).png")


def test_pictures_dir(tmp_path):
    assert shots.pictures_dir({"XDG_PICTURES_DIR": "/data/pics"}, str(tmp_path)) == "/data/pics/Screenshots"
    got = shots.pictures_dir({}, str(tmp_path))
    assert got.endswith("Screenshots")


def test_delays():
    assert shots.DELAYS == (0, 3, 10)


def test_unique_name_for_other_words(tmp_path):
    got = shots.unique_name(str(tmp_path), now=1_700_000_000, word="Screen recording", ext=".mp4")
    assert os.path.basename(got).startswith("Screen recording ") and got.endswith(".mp4")
    assert os.path.basename(shots.unique_name(str(tmp_path), now=1_700_000_000)).startswith("Screenshot ")


def test_user_dir(tmp_path, monkeypatch):
    def no_xdg_user_dir(*a, **kw):
        raise FileNotFoundError("xdg-user-dir")
    monkeypatch.setattr(shots.subprocess, "run", no_xdg_user_dir)
    assert shots.user_dir("VIDEOS", "Videos", {"XDG_VIDEOS_DIR": "/v"}, str(tmp_path)) == "/v"
    assert shots.user_dir("NOSUCHKIND", "Fallback", {}, str(tmp_path)) == os.path.join(str(tmp_path), "Fallback")


def test_result_page_fits_a_long_screenshot_instead_of_scrolling():
    """Owner, 2026-12-13: "when take long screenshot, just fit that in the
    window instead of scrolling". The result page never scrolls; the picture
    takes the room left beside the caption and buttons (down to MIN_HEIGHT)
    and is drawn whole inside it, from a copy big enough to stay sharp."""
    app = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "lib",
                       "kite", "apps", "kite-screenshot-app")
    with open(app, encoding="utf-8") as f:
        text = f.read()
    result = text[text.index("def _build_result(self):"):text.index("def _build_recording(self):")]
    assert "page(box, width=520, margin=20, scroll=False)" in result
    assert "self.preview.set_valign(Gtk.Align.FILL)" in result
    picture = text[text.index("class Picture(Gtk.DrawingArea):"):text.index("class Shooter(kiteui.Window):")]
    assert "MIN_HEIGHT" in picture and "return min(h, self.MIN_HEIGHT), h" in picture
    assert "new_from_file_at_scale(path, 1600, 1600, True)" in text
