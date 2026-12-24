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
