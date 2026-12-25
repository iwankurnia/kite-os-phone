"""Icons and small pictures are sharp at every size and screen scale (owner,
2026-12-16): the shared kitepic module, and no code that goes round it."""
import os
import re
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
KITE = os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite")
sys.path.insert(0, os.path.join(KITE, "ui"))
sys.path.insert(0, os.path.join(KITE, "apps"))


@pytest.fixture
def pic():
    pytest.importorskip("cairo")
    gi = pytest.importorskip("gi")
    try:
        gi.require_version("Gdk", "3.0")
        gi.require_version("GdkPixbuf", "2.0")
    except ValueError as e:
        pytest.skip(str(e))
    import kitepic
    return kitepic


def pixbuf(w, h):
    from gi.repository import GdkPixbuf
    return GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, w, h)


def units(surface):
    return tuple(round(n / k) for n, k in zip((surface.get_width(), surface.get_height()), surface.get_device_scale()))


def test_more_pixels_make_it_sharper_not_larger(pic):
    s = pic.surface(pixbuf(192, 96), 96)
    assert (s.get_width(), s.get_height()) == (192, 96) and units(s) == (96, 48)
    s = pic.surface(pixbuf(117, 78), 88)                  # a photo on a 125 % screen
    assert units(s) == (88, 59)


def test_a_small_picture_keeps_its_size(pic):
    assert units(pic.surface(pixbuf(40, 30), 96)) == (40, 30)


def test_a_file_is_read_at_the_screens_pixels(pic, tmp_path):
    svg = tmp_path / "a.svg"
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16"><rect width="16" height="16"/></svg>')
    s = pic.file_surface(str(svg), 48, 2)
    assert s.get_width() == 96 and units(s) == (48, 48)
    from gi.repository import GLib
    with pytest.raises(GLib.Error):
        pic.file_surface(str(tmp_path / "none.png"), 48, 2)


def test_files_photos_are_sharper_without_four_times_the_memory():
    source = open(os.path.join(KITE, "apps", "kitefiles", "view.py"), encoding="utf-8").read()
    ns = {"THUMB_DENSITY": 4 / 3.0}
    exec(re.search(r"def thumb_pixels.*?\n\n", source, re.S).group(0), ns)
    assert ns["thumb_pixels"](192, 1) == 192              # a 100 % screen: as before
    assert ns["thumb_pixels"](192, 2) == 256              # and exactly the cache's "large"
    assert ns["thumb_pixels"](88, 2) <= 128               # still its "normal"


def programs():
    for top, _dirs, names in os.walk(os.path.join(ROOT, "packages")):
        if "__pycache__" in top or "DEBIAN" in top:
            continue
        for n in names:
            path = os.path.join(top, n)
            with open(path, "rb") as f:
                if not n.endswith(".py") and not re.match(rb"#!.*python", f.read(60)):
                    continue
            with open(path, encoding="utf-8") as f:
                yield os.path.relpath(path, ROOT).replace(os.sep, "/"), f.read()


# These show a screenshot at its own size, or have made a surface where the scale is not 1.
ALLOWED = {
    "packages/kite-shell/usr/lib/kite/apps/kite-screenshot-app",       # its own widget, which fits the picture
    "packages/kite-mobile/usr/lib/kite/mobile/kitemedia/screenshot.py",     # the same on a phone
    "packages/kite-storage/usr/bin/kite-app-centre",                   # app_image: at scale 1 only
}


def test_nothing_shows_a_plain_pixbuf():
    """A pixbuf in a Gtk.Image, a cell or a drag is stretched on a scaled
    screen: kitepic.surface() or an icon name instead."""
    plain = re.compile(r"new_from_pixbuf\(|set_from_pixbuf\(|drag_set_icon_pixbuf\(|add_attribute\([^)]*\"pixbuf\"")
    found = {name for name, text in programs() if plain.search(re.sub(r"#.*", "", text))}
    assert found <= ALLOWED, sorted(found - ALLOWED)


def test_nothing_asks_the_primary_monitor_for_its_scale():
    """Wayland has no primary monitor: the answer was always 1."""
    bad = re.compile(r"get_primary_monitor\(\)\s*\.")
    assert not [name for name, text in programs() if bad.search(text)]


def test_window_switcher_takes_a_picture_with_enough_pixels():
    source = open(os.path.join(ROOT, "compositor", "kite-wayfire", "src", "kite-preview.hpp"), encoding="utf-8").read()
    find = source[source.index("inline std::string find_icon_file"):]
    find = find[:find.index("\n}\n")]
    assert find.index("s >= size") < find.index("sizes[i] < size")        # large enough first, then the largest
    assert "find_icon_file(name, size)" in source
