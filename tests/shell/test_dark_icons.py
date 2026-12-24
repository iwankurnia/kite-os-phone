"""Icons on dark surfaces (owner, 2026-12-02): kitedarkicons.py makes a
filtered copy of any icon theme (coloured icons only), and kitetheme.py
says which processes use it in which mode."""
import os
import sys

import pytest

LIB = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "ui")
sys.path.insert(0, LIB)

import kitedarkicons as kdi  # noqa: E402
import kitetheme as kt  # noqa: E402

SQUARE = ('<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16">'
          '<rect x="2" y="2" width="12" height="12" fill="%s"/></svg>')


def theme(root, name, inherits, dirs):
    folder = root / name
    lines = ["[Icon Theme]", "Name=" + name, "Inherits=" + inherits, "Directories=" + ",".join(dirs), ""]
    for d, context in dirs.items():
        lines += ["[%s]" % d, "Context=" + context, "Size=16", "Type=Scalable", ""]
        (folder / d).mkdir(parents=True)
    (folder / "index.theme").write_text("\n".join(lines))
    return folder


@pytest.fixture
def icons(tmp_path):
    root = tmp_path / "icons"
    t = theme(root, "Third", "hicolor", {"scalable/apps": "Applications", "scalable/mimetypes": "MimeTypes",
                                          "symbolic/apps": "Applications", "scalable/actions": "Actions"})
    (t / "scalable/apps/bright.svg").write_text(SQUARE % "#e08020")
    (t / "scalable/apps/dark.svg").write_text(SQUARE % "#202020")
    (t / "scalable/mimetypes/text-x-generic.svg").write_text(SQUARE % "#fafafa")
    (t / "symbolic/apps/bright-symbolic.svg").write_text(SQUARE % "#000000")
    (t / "scalable/actions/edit-copy.svg").write_text(SQUARE % "#e08020")
    h = theme(root, "hicolor", "", {"scalable/apps": "Applications"})
    (h / "scalable/apps/bright.svg").write_text(SQUARE % "#0000ff")      # the theme's own wins
    (h / "scalable/apps/brand.svg").write_text(SQUARE % "#2060c0")
    return root, tmp_path / "cache"


def test_another_name_of_a_picture_is_a_link(icons):
    root, cache = icons
    apps = root / "Third" / "scalable" / "apps"
    (apps / "zbright.svg").symlink_to("bright.svg")
    out = os.path.join(kdi.build("Third", str(cache), dirs=[str(root)]), "scalable", "applications")
    assert os.path.islink(os.path.join(out, "zbright.svg")) and not os.path.islink(os.path.join(out, "bright.svg"))
    assert open(os.path.join(out, "zbright.svg")).read() == open(os.path.join(out, "bright.svg")).read()


def test_copy_of_a_third_party_theme(icons):
    root, cache = icons
    out = kdi.build("Third", str(cache), dirs=[str(root)])
    names = {f for _d, _s, fs in os.walk(out) for f in fs}
    assert {"bright.svg", "dark.svg", "text-x-generic.svg", "brand.svg"} <= names
    assert "bright-symbolic.svg" not in names and "edit-copy.svg" not in names
    index = open(os.path.join(out, "index.theme")).read()
    assert "Inherits=Third,hicolor" in index and "Hidden=true" in index
    dark = open(os.path.join(out, "scalable/applications/dark.svg")).read()
    bright = open(os.path.join(out, "scalable/applications/bright.svg")).read()
    page = open(os.path.join(out, "scalable/mimetypes/text-x-generic.svg")).read()
    assert "feMorphology" in dark and "feMorphology" not in bright      # the light edge: dark icons only
    assert 'slope="%s"' % kdi.BRIGHTEN in bright and 'slope="1.0"' in page  # no glare on white pages
    assert 'values="%s"' % kdi.SATURATE in page


def test_a_theme_ready_for_dark_is_left_as_drawn(icons):
    """X-Kite-Dark=ready: no copies of its icons, nor of another theme's under
    the same names; what only an app brings itself is still filtered."""
    root, cache = icons
    index = root / "Third" / "index.theme"
    index.write_text(index.read_text().replace("Name=Third", "Name=Third\nX-Kite-Dark=ready"))
    out = kdi.build("Third", str(cache), dirs=[str(root)])
    names = {f for _d, _s, fs in os.walk(out) for f in fs if f.endswith(".svg")}
    assert names == {"brand.svg"}


def test_a_drawing_goes_in_as_it_is():
    """An embedded <image> is drawn at 48 px and stretched: blurred at 144 px."""
    out = kdi.inline_svg((SQUARE % "#e08020").encode())
    assert 'viewBox="0 0 16 16"' in out and 'width="48"' in out and "#e08020" in out
    boxed = kdi.inline_svg(b'<?xml version="1.0"?><svg xmlns="http://www.w3.org/2000/svg" width="9mm" viewBox="1 2 3 4"/>')
    assert 'viewBox="1 2 3 4"' in boxed and "<?xml" not in boxed
    assert kdi.inline_svg(b"<svg") is None and kdi.inline_svg(b"<html/>") is None
    assert kdi.inline_svg(b'<svg xmlns="http://www.w3.org/2000/svg" width="100%"/>') is None      # no known size


def test_copy_is_sharp_at_a_large_size(icons):
    """The square's edge (2 of 16 units: 18 of 144 px) is one clean step."""
    gi = pytest.importorskip("gi")
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf
    root, cache = icons
    out = kdi.build("Third", str(cache), dirs=[str(root)])
    pb = GdkPixbuf.Pixbuf.new_from_file_at_size(os.path.join(out, "scalable/applications/bright.svg"), 144, 144)
    row = pb.get_pixels()[72 * pb.get_rowstride():]
    alpha = [row[x * 4 + 3] for x in range(144)]
    assert alpha[17] == 0 and alpha[18] == 255


def test_kept_until_the_theme_changes(icons):
    root, cache = icons
    out = kdi.build("Third", str(cache), dirs=[str(root)])
    first = os.stat(os.path.join(out, "index.theme")).st_mtime_ns
    assert kdi.build("Third", str(cache), dirs=[str(root)]) == out
    assert os.stat(os.path.join(out, "index.theme")).st_mtime_ns == first
    assert kdi.build("Missing", str(cache), dirs=[str(root)]) is None


@pytest.mark.parametrize("scope,mode,shell,whole,wanted", [
    ("shell", "light", "light", False, False),
    ("shell", "dark", "dark", True, True),
    ("shell", "mixed", "dark", True, True),
    ("app", "light", "light", False, False),
    ("app", "dark", "dark", True, True),
    ("app", "mixed", "dark", False, True),       # content plain; the title bar asks icon by icon
])
def test_who_uses_the_copy(scope, mode, shell, whole, wanted):
    assert kt.icons_dark(scope, mode, shell) is whole
    assert kt.wants_copy(scope, mode, shell) is wanted
