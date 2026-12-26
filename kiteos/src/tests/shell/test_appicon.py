"""Which icon an installed app is shown with (kiteshell/appicon.py): a web
app's own picture gives way to the icon theme's drawing of the same name."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell"))

from kiteshell import appicon  # noqa: E402

WEB = "/home/me/.local/share/icons/hicolor/512x512/apps/brave-abc-Default.png"


def test_theme_drawing_wins_over_a_web_apps_picture():
    asked = []

    def lookup(name):
        asked.append(name)
        return "/usr/share/icons/KiteOS/scalable/apps/%s.svg" % name
    assert appicon.themed_name(WEB, lookup) == "brave-abc-Default"
    assert asked == ["brave-abc-Default"]


def test_own_picture_stays_without_a_drawing():
    assert appicon.themed_name(WEB, lambda _n: None) is None
    assert appicon.themed_name(WEB, lambda _n: WEB) is None           # hicolor: the app's own again


def test_other_pictures_are_left_alone():
    def never(_name):
        raise AssertionError("looked up")
    assert appicon.themed_name("/home/me/.local/share/kite/phone/icons/ab12/com.whatsapp.png", never) is None
    assert appicon.themed_name("/usr/share/pixmaps/python3.13.xpm", never) is None
    assert appicon.themed_name(None, never) is None


def test_no_app_no_icon():
    import pytest
    pytest.importorskip("gi")
    assert appicon.of(None) is None


WA = "hnpfjngllnobngcgfapefoaidbinmjnm"


def _theme(*names):
    return lambda n: "/usr/share/icons/KiteOS/scalable/apps/%s.svg" % n if n in names else None


def test_the_apps_name_comes_first():
    """One address, two apps: WhatsApp Business is web.whatsapp.com again."""
    pic = "/home/me/.local/share/icons/hicolor/512x512/apps/brave-%s-Default_2.png" % WA
    look = _theme("whatsapp-business", "whatsapp", "brave-%s-Default" % WA)
    assert appicon.themed_name(pic, look, "WhatsApp Business") == "whatsapp-business"
    pic = pic.replace("Default_2", "Default")
    assert appicon.themed_name(pic, look, "WhatsApp Business") == "whatsapp-business"


def test_another_profile_finds_its_default_twin():
    pic = "/home/me/.local/share/icons/hicolor/128x128/apps/chrome-%s-Profile 1.png" % WA
    assert appicon.themed_name(pic, _theme("chrome-%s-Default" % WA), "My chats") == "chrome-%s-Default" % WA
    assert appicon.themed_name(pic, _theme("brave-%s-Default" % WA), "My chats") is None


def test_the_name_counts_for_web_apps_only():
    asked = []

    def look(name):
        asked.append(name)
        return None
    assert appicon.themed_name("/usr/share/icons/hicolor/48x48/apps/foo.png", look, "WhatsApp") is None
    assert asked == ["foo"]


# ------------------------------------------------------------- the dock --
def drawing(left, top, right, foot):
    """load(size) of an icon that is one block, its edges in parts of its square."""
    import gi
    import pytest
    pytest.importorskip("gi")
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf

    def load(size):
        picture = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, size, size)
        picture.fill(0)
        x, y = round(left * size), round(top * size)
        picture.new_subpixbuf(x, y, round(right * size) - x, round(foot * size) - y).fill(0x336699ff)
        return picture
    return load


def drawn(surface):
    """(filled pixels, the block's edges) of a surface."""
    data, stride, box = bytes(surface.get_data()), surface.get_stride(), surface.get_width()
    dots = [(x, y) for y in range(box) for x in range(box) if data[y * stride + x * 4 + 3] > 12]
    xs, ys = [d[0] for d in dots], [d[1] for d in dots]
    return len(dots), (min(xs), min(ys), max(xs) + 1, max(ys) + 1)


def test_the_docks_icons_are_of_one_size_to_the_eye():
    whole, narrow = drawing(0, 0, 1, 1), drawing(.3, .15, .7, .85)
    (large, edge), (small, inner) = drawn(appicon.balanced(whole, 36)), drawn(appicon.balanced(narrow, 36))
    assert large < 36 * 36 * .85 and small > 36 * 36 * .28 * 1.15       # the one smaller, the other larger
    assert edge[0] == 36 - edge[2] and edge[1] == 36 - edge[3]          # and both in the middle
    assert abs(inner[0] - (36 - inner[2])) <= 1


def test_an_icon_of_the_dock_is_never_cut_off():
    for at in ((0, 0, .3, 1), (.7, 0, 1, 1), (0, .8, 1, 1), (.45, .45, .55, .55)):
        dots, (left, top, right, foot) = drawn(appicon.balanced(drawing(*at), 36))
        assert dots == (right - left) * (foot - top) and right - left >= round((at[2] - at[0]) * 36) - 1, at


def test_the_dock_leaves_other_makers_icons_alone():
    """They fill their square on purpose; and without a screen there is no theme at all."""
    assert appicon.even(None, 36, 1) is None
    code = open(os.path.join(os.path.dirname(appicon.__file__), "appicon.py"), encoding="utf-8").read()
    assert '"/icons/KiteOS/" in' in code
