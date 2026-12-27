"""The desktop icons' data code (kiteshell.desktopdata): the grid, where
icons go, dragging, arrow keys, the rubber band, sorting, new names,
desktop.json and the next wallpaper. No screen."""
import json
import os
import sys
from types import SimpleNamespace as E

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell")
sys.path.insert(0, os.path.abspath(SHELL))

from kiteshell import desktopdata as d  # noqa: E402


# ------------------------------------------------------------------ grid --
def test_sizes_and_grid_at_1366x768():
    assert d.cell_size("small") == (72, 74)
    assert d.icon_px("medium") == 48 and d.cell_size("medium") == (72, 90)
    assert d.icon_px("large") == 96 and d.icon_px("small") == 32
    assert d.cell_size("nonsense") == d.cell_size("medium")
    assert d.cell_size("medium", 1.25) == (83, 98) and d.cell_size("medium", 0.9) == (72, 90)
    # 1366 x 768 less the 40 px taskbar
    cols, rows = d.grid_size(1366, 728, d.cell_size("medium"))
    assert (cols, rows) == (18, 8)
    assert d.grid_size(10, 10, (72, 90)) == (1, 1)


def test_radius_scales_with_the_cell():
    # kite-ui.css's named steps: every icon cell is the panel step, 8 px.
    assert [d.highlight_radius(d.cell_size(s)[1]) for s in ("small", "medium", "large")] == [8, 8, 8]
    assert [d.highlight_radius(h) for h in (20, 32, 40, 48, 80, 400)] == [3, 4, 5, 6, 8, 8]


def test_cell_rect_and_point():
    assert d.cell_rect((0, 0), (72, 90)) == (4, 4, 72, 90)
    assert d.cell_rect((2, 1), (72, 90)) == (148, 94, 72, 90)
    assert d.point_to_cell(148, 94, (72, 90)) == (2, 1)
    assert d.point_to_cell(150, 140, (72, 90)) == (2, 2)
    assert d.point_to_cell(-30, -30, (72, 90)) == (0, 0)
    assert d.point_to_cell(112, 49, (72, 90), align=False) == (1.5, 0.5)


def test_column_major_order():
    assert d.column_major(2, 3) == [(0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (1, 2)]


# ---------------------------------------------------------------- layout --
def test_layout_fills_down_the_columns():
    ids = ["::home", "::trash", "a", "b", "c"]
    out = d.layout(ids, {}, 3, 2)
    assert out == {"::home": (0, 0), "::trash": (0, 1), "a": (1, 0), "b": (1, 1), "c": (2, 0)}


def test_layout_keeps_remembered_places_and_fills_around_them():
    out = d.layout(["a", "b", "c"], {"b": [0, 0], "c": [2, 1]}, 3, 3)
    assert out["b"] == (0, 0) and out["c"] == (2, 1)
    assert out["a"] == (0, 1)                       # the first free cell


def test_layout_taken_place_goes_to_the_nearest_free_cell():
    out = d.layout(["a", "b"], {"a": [1, 1], "b": [1, 1]}, 3, 3)
    assert out["a"] == (1, 1)
    assert out["b"] != (1, 1)
    assert abs(out["b"][0] - 1) + abs(out["b"][1] - 1) == 1


def test_layout_off_screen_places_come_into_view():
    out = d.layout(["a"], {"a": [30, 20]}, 5, 4)
    assert out["a"] == (4, 3)


def test_layout_align_rounds_and_free_keeps_fractions():
    assert d.layout(["a"], {"a": [1.4, 0.6]}, 4, 4, align=True)["a"] == (1, 1)
    assert d.layout(["a"], {"a": [1.4, 0.6]}, 4, 4, align=False)["a"] == (1.4, 0.6)


def test_layout_auto_arrange_ignores_places():
    out = d.layout(["a", "b", "c"], {"a": [3, 3]}, 2, 2, auto_arrange=True)
    assert out == {"a": (0, 0), "b": (0, 1), "c": (1, 0)}


def test_layout_more_icons_than_cells_share_the_last():
    out = d.layout(["a", "b", "c"], {}, 1, 2)
    assert out["a"] == (0, 0) and out["b"] == (0, 1) and out["c"] == (0, 1)


# ------------------------------------------------------------------ drag --
def test_drop_moves_a_block_and_keeps_its_shape():
    current = {"a": (0, 0), "b": (0, 1), "c": (1, 0)}
    out = d.drop(current, {"a", "b"}, (3, 2), 6, 6)
    assert out == {"a": (3, 2), "b": (3, 3), "c": (1, 0)}


def test_drop_on_a_taken_cell_takes_the_nearest_free():
    current = {"a": (0, 0), "b": (2, 2)}
    out = d.drop(current, {"a"}, (2.2, 1.9), 5, 5)
    assert out["b"] == (2, 2)
    assert out["a"] != (2, 2)
    assert abs(out["a"][0] - 2) + abs(out["a"][1] - 2) == 1


def test_drop_off_screen_stays_on_screen():
    out = d.drop({"a": (0, 0)}, {"a"}, (40, -5), 4, 3)
    assert out["a"] == (3, 0)


def test_drop_without_grid_keeps_the_exact_place():
    out = d.drop({"a": (0, 0)}, {"a"}, (1.37, 2.5), 5, 5, align=False)
    assert out["a"] == (1.37, 2.5)


def test_reorder_for_auto_arrange():
    assert d.reorder(["a", "b", "c", "d"], {"d"}, "b") == ["a", "d", "b", "c"]
    assert d.reorder(["a", "b", "c"], {"a"}, None) == ["b", "c", "a"]
    assert d.reorder(["a", "b", "c"], {"a", "c"}, "b") == ["a", "c", "b"]


# ---------------------------------------------------- hits, band, arrows --
def test_hit():
    places = {"a": (0, 0), "b": (1, 0)}
    assert d.hit(places, 10, 10, (72, 90)) == "a"
    assert d.hit(places, 80, 50, (72, 90)) == "b"
    assert d.hit(places, 300, 300, (72, 90)) is None


def test_rubber_band_any_direction():
    places = {"a": (0, 0), "b": (0, 1), "c": (3, 3)}
    assert sorted(d.in_band(places, (0, 0, 60, 150), (72, 90))) == ["a", "b"]
    assert sorted(d.in_band(places, (60, 150, -60, -150), (72, 90))) == ["a", "b"]
    assert d.in_band(places, (500, 500, 5, 5), (72, 90)) == []


def test_arrow_keys():
    places = {"a": (0, 0), "b": (0, 1), "c": (1, 0), "d": (2, 1)}
    assert d.neighbour(places, None, "down") == "a"
    assert d.neighbour(places, "a", "down") == "b"
    assert d.neighbour(places, "a", "right") == "c"
    assert d.neighbour(places, "b", "up") == "a"
    assert d.neighbour(places, "b", "right") == "d"      # same row first
    assert d.neighbour(places, "a", "left") == "a"       # nothing that way
    assert d.neighbour({}, None, "down") is None


def test_shift_click_range_runs_down_the_columns():
    places = {"a": (0, 0), "b": (0, 1), "c": (1, 0), "d": (1, 1)}
    assert d.select_range(places, "b", "c") == ["b", "c"]
    assert d.select_range(places, "d", "a") == ["a", "b", "c", "d"]
    assert d.select_range(places, "x", "c") == ["c"]


# --------------------------------------------------------------- sorting --
def entry(ident, is_dir=False, size=0, mtime=0, type_name=""):
    return E(id=ident, name=ident, is_dir=is_dir, size=size, mtime=mtime, type_name=type_name,
             content_type="")


def test_sort_specials_then_folders_then_files():
    entries = [entry("zeta.txt"), entry("::trash"), entry("Alpha", True), entry("file 10.txt"),
               entry("file 2.txt"), entry("::home")]
    assert d.sort_ids(entries, "name") == ["::home", "::trash", "Alpha", "file 2.txt", "file 10.txt",
                                           "zeta.txt"]


def test_sort_size_date_type():
    entries = [entry("a", size=5, mtime=30, type_name="Text"), entry("b", size=50, mtime=10, type_name="Image"),
               entry("c", size=1, mtime=20, type_name="Audio")]
    assert d.sort_ids(entries, "size") == ["b", "a", "c"]          # largest first
    assert d.sort_ids(entries, "date") == ["a", "c", "b"]          # newest first
    assert d.sort_ids(entries, "type") == ["c", "b", "a"]
    assert d.sort_ids(entries, "bogus") == ["a", "b", "c"]


# ------------------------------------------------------------- new names --
def test_new_names(tmp_path):
    folder = str(tmp_path)
    assert d.new_name(folder, d.NEW_FOLDER, True) == "New folder"
    os.mkdir(os.path.join(folder, "New folder"))
    assert d.new_name(folder, d.NEW_FOLDER, True) == "New folder (2)"
    open(os.path.join(folder, d.NEW_TEXT), "w").close()
    assert d.new_name(folder, d.NEW_TEXT) == "New text document (2).txt"


def test_rename_check(tmp_path):
    folder = str(tmp_path)
    open(os.path.join(folder, "a.txt"), "w").close()
    open(os.path.join(folder, "b.txt"), "w").close()
    assert d.rename_check(folder, "a.txt", "c.txt") is None
    assert d.rename_check(folder, "a.txt", "A.txt") is None         # case only
    assert "already" in d.rename_check(folder, "a.txt", "b.txt")
    with open(os.path.join(folder, "A.txt"), "w"):                  # another file on a drive that tells them apart
        assert "already" in d.rename_check(folder, "a.txt", "A.txt")
    assert d.rename_check(folder, "a.txt", "x/y")
    assert d.rename_check(folder, "a.txt", "  ")
    assert d.stem_length("Report v2.pdf") == len("Report v2")
    assert d.stem_length("photos.tar.gz") == len("photos")
    assert d.stem_length("My.folder", is_dir=True) == len("My.folder")


# ---------------------------------------------------------- desktop.json --
def test_settings_defaults_and_cleaning():
    s = d.icon_settings({})
    assert s == {"size": "medium", "auto_arrange": False, "align": True, "show": True, "sort": "name",
                 "positions": {}}
    s = d.icon_settings({"icons": {"size": "huge", "show": "no", "align": False, "sort": "date",
                                   "positions": {"a": [1, 2], "b": [1], "c": "x", "d": [-1, 0],
                                                 "e": [True, 1], "f": [1.5, 0.25]}}})
    assert s["size"] == "medium" and s["show"] is True and s["align"] is False and s["sort"] == "date"
    assert s["positions"] == {"a": [1, 2], "f": [1.5, 0.25]}
    assert d.icon_settings({"icons": "broken"})["positions"] == {}
    assert d.icon_settings(None)["size"] == "medium"


def test_save_keeps_the_other_keys(tmp_path):
    path = str(tmp_path / "kite" / "desktop.json")
    os.makedirs(os.path.dirname(path))
    with open(path, "w") as f:
        json.dump({"wallpaper": "/x.jpg", "taskbar_align": "left", "automount": False}, f)
    s = d.icon_settings({})
    s["positions"] = {"a": (1, 2), "b": [0.5, 1.0]}
    s["size"] = "large"
    d.save_icons(s, path)
    raw = json.load(open(path))
    assert raw["wallpaper"] == "/x.jpg" and raw["taskbar_align"] == "left" and raw["automount"] is False
    assert raw["icons"]["size"] == "large"
    assert raw["icons"]["positions"] == {"a": [1, 2], "b": [0.5, 1]}
    assert d.icon_settings(raw)["positions"]["a"] == [1, 2]
    assert not [n for n in os.listdir(os.path.dirname(path)) if n.endswith(".tmp")]
    # Another writer's change survives ours.
    d.write_config(path, wallpaper="/y.jpg")
    assert json.load(open(path))["icons"]["size"] == "large"
    d.write_config(path, taskbar_align=None)
    assert "taskbar_align" not in json.load(open(path))


def test_this_computer_becomes_home():
    s = d.icon_settings({"icons": {"positions": {"::computer": [3, 2], "a": [0, 0]}}})
    assert s["positions"] == {"::home": [3, 2], "a": [0, 0]}
    # A Home place already kept wins over the old one.
    s = d.icon_settings({"icons": {"positions": {"::computer": [3, 2], "::home": [1, 1]}}})
    assert s["positions"] == {"::home": [1, 1]}
    assert d.SPECIALS == ("::home", "::trash")


def test_broken_config_reads_empty(tmp_path):
    path = tmp_path / "desktop.json"
    path.write_text("{not json")
    assert d.read_config(str(path)) == {}
    path.write_text("[1, 2]")
    assert d.read_config(str(path)) == {}
    assert d.read_config(str(tmp_path / "missing.json")) == {}


def test_desktop_dir(tmp_path):
    home = str(tmp_path)
    assert d.desktop_dir(home, os.path.join(home, ".config")) == os.path.join(home, "Desktop")
    os.makedirs(os.path.join(home, ".config"))
    with open(os.path.join(home, ".config", "user-dirs.dirs"), "w") as f:
        f.write('XDG_DESKTOP_DIR="$HOME/Bureau"\n')
    assert d.desktop_dir(home, os.path.join(home, ".config")) == os.path.join(home, "Bureau")


def test_scan_hides_dot_files(tmp_path):
    for n in ("a.txt", ".hidden", "b~"):
        open(os.path.join(str(tmp_path), n), "w").close()
    os.mkdir(os.path.join(str(tmp_path), "Folder"))
    found = {e.name: e for e in d.scan(str(tmp_path))}
    assert sorted(found) == ["Folder", "a.txt"]
    assert found["Folder"].is_dir and not found["a.txt"].is_dir
    assert sorted(e.name for e in d.scan(str(tmp_path), show_hidden=True)) == [".hidden", "Folder", "a.txt", "b~"]
    assert d.scan(str(tmp_path / "missing")) == []


# ------------------------------------------------------------ wallpapers --
def test_next_wallpaper(tmp_path):
    folder = str(tmp_path)
    for n in ("bloom.jpg", "aurora.jpg", "login-dusk.jpg", "notes.txt", "coast.png"):
        open(os.path.join(folder, n), "w").close()
    pics = d.pictures_in(folder)
    assert [os.path.basename(p) for p in pics] == ["aurora.jpg", "bloom.jpg", "coast.png"]
    assert d.next_wallpaper(os.path.join(folder, "aurora.jpg"), folder).endswith("bloom.jpg")
    assert d.next_wallpaper(os.path.join(folder, "coast.png"), folder).endswith("aurora.jpg")
    assert d.next_wallpaper("/elsewhere/x.jpg", folder).endswith("aurora.jpg")
    assert d.next_wallpaper(None, folder).endswith("aurora.jpg")
    assert d.next_wallpaper(None, str(tmp_path / "none")) is None


def test_is_picture():
    assert d.is_picture("image/jpeg") and d.is_picture("image/png")
    assert not d.is_picture("text/plain")
    assert d.is_picture("", "photo.JPG") and not d.is_picture("", "notes.txt")


def test_a_name_that_is_no_utf8_is_drawn():
    """GTK refuses such a name, and with it the whole desktop was not drawn."""
    with open(os.path.join(SHELL, "kiteshell", "desktop.py"), encoding="utf-8") as f:
        source = f.read()
    assert "return names.shown(self.name)" in source and "set_text(names.shown(item.entry.name))" in source
