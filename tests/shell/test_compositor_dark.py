"""kite-wayfire 0.5.9: the compositor's cards and title bars in dark and mixed
mode. The shell's theme engine writes dark colours into the plug-ins' options;
every plug-in redraws once when they change (no polling), and whatever is not
an option (hairlines, hover fills, shadows, the tile close button) follows the
surface it is drawn on, so the light defaults give exactly the light look."""
import importlib
import os
import re
import sys
import xml.etree.ElementTree as ET

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
SRC = os.path.join(REPO, "compositor", "kite-wayfire")
SHELL = os.path.join(REPO, "packages", "kite-shell", "usr", "lib", "kite", "shell")


def read(*parts):
    with open(os.path.join(SRC, *parts), encoding="utf-8") as f:
        return f.read()


def defaults(plugin):
    root = ET.parse(os.path.join(SRC, "metadata", plugin + ".xml")).getroot()
    return {o.get("name"): o.findtext("default") for o in root.iter("option")}


def is_dark(hex_colour):
    """kite::preview::is_dark, in Python."""
    h = hex_colour.lstrip("\\").lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b < 0.5


def test_version():
    m = re.search(r"version: '(\d+)\.(\d+)\.(\d+)'", read("meson.build"))
    assert m and tuple(int(x) for x in m.groups()) >= (0, 5, 9)


@pytest.mark.parametrize("plugin, options", [
    ("kite-decor", {"active_color": "#F3F3F3FF", "inactive_color": "#FAFAFAFF",
                    "text_color": "#1B1B1BFF", "inactive_text_color": "#6E6E6EFF",
                    "border_color": "#0000001A"}),
    ("kite-switcher", {"card_color": "#F3F3F3FF", "text_color": "#1B1B1BFF",
                       "accent_color": "#1A73E8FF"}),
    ("kite-peek", {"card_color": "#ECECECFF", "text_color": "#1B1B1BFF"}),
    ("kite-overview", {"backdrop_color": "#E6E8EBFF", "pill_color": "#FFFFFFFF", "text_color": "#1B1B1BFF"}),
])
def test_every_colour_is_an_option_with_the_light_default(plugin, options):
    # nothing changes until the engine writes dark values
    found = defaults(plugin)
    for name, value in options.items():
        assert found.get(name, "").upper() == value, (plugin, name)


def test_the_helpers_follow_the_surface():
    preview = read("src", "kite-preview.hpp")
    for name in ("inline bool is_dark(", "inline void set_ink(", "inline wf::color_t tinted(",
                 "inline double shadow_strength(", "inline void set_close_red("):
        assert name in preview, name
    # card_shadow takes the scheme; light keeps its old strength
    assert "bool dark = false)" in preview and "return dark ? 1.8 : 1.0;" in preview
    assert "0.2126 * c.r + 0.7152 * c.g + 0.0722 * c.b < 0.5" in preview


def test_light_and_dark_values_are_told_apart():
    for light in ("#F3F3F3", "#FAFAFA", "#ECECEC", "#FFFFFF"):
        assert not is_dark(light), light
    for dark in ("#202020", "#2B2B2B", "#2C2C2C", "#3A3A3A"):
        assert is_dark(dark), dark


def test_engine_values_land_on_the_right_side():
    """The engine's own table (agent A, kiteshell/thememode.py), when it is
    there: its light surfaces must read as light here and its dark ones as
    dark, or the hairlines and hover fills would go the wrong way."""
    if not os.path.exists(os.path.join(SHELL, "kiteshell", "thememode.py")):
        pytest.skip("kiteshell/thememode.py not there yet")
    sys.path.insert(0, SHELL)
    try:
        tm = importlib.import_module("kiteshell.thememode")
    finally:
        sys.path.remove(SHELL)
    surfaces = {"kite-decor": ("active_color", "inactive_color"), "kite-switcher": ("card_color",),
                "kite-peek": ("card_color",), "kite-overview": ("backdrop_color",)}
    for scheme, dark in (("light", False), ("dark", True)):
        table = tm.COMPOSITOR[scheme]
        for plugin, keys in surfaces.items():
            for key in keys:
                assert is_dark(table[plugin][key]) == dark, (scheme, plugin, key)


def test_decor_redraws_live_and_goes_white_on_dark():
    code = read("src", "kite-decor.cpp")
    for opt in ("active_color", "inactive_color", "text_color", "inactive_text_color", "border_color"):
        assert "&theme->" + opt in code
    assert "opt->set_callback(restyle);" in code
    # hover and pressed: black on light, white on dark, 6 % and 9 %
    assert "kite::preview::set_ink(cr, bg, is_pr ? 0.09 : 0.06, is_pr ? 0.09 : 0.06);" in code
    assert "cairo_set_source_rgba(cr, 0, 0, 0, is_pr ? 0.09 : 0.06);" not in code
    # the shared shadow pictures are made again when the scheme flips
    assert "(shadow_dark == want_dark)" in code


def test_switcher_redraws_live():
    code = read("src", "kite-switcher.cpp")
    for opt in ("card_color", "text_color", "font"):
        assert opt + ".set_callback(restyle);" in code
    assert "preview::set_ink(cr, surface, 0.10, 0.08);" in code
    assert "cairo_set_source_rgba(cr, 0, 0, 0, 0.10);" not in code
    assert "cairo_set_source_rgba(cr, 0, 0, 0, 0.08);" not in code
    # minimised pictures fade towards the card colour, whatever it is
    assert "preview::veil(target, it->pic, d, card_color," in code


def test_peek_redraws_live_and_lightens_the_hovered_tile_on_dark():
    code = read("src", "kite-peek.cpp")
    for opt in ("card_color", "text_color", "font"):
        assert opt + ".set_callback(restyle);" in code
    assert "preview::tinted(c, (i == pressed) ? 0.09 : 0.06)" in code
    assert "shadow_dirty = true; // stronger on a dark card" in code
    assert "cairo_set_source_rgba(cr, 0, 0, 0, 0.10);" not in code


def test_task_view_redraws_live_with_a_dark_close_button():
    code = read("src", "kite-overview.cpp") + read("src", "kite-overview-parts.hpp")
    for opt in ("backdrop_color", "pill_color", "text_color", "font"):
        assert '"kite-overview/%s"' % opt in code
    # read again and drawn again when the settings change, the accent too
    assert "wf::reload_config_signal> on_config" in code and "look = look_t::read();" in code
    assert '"kite-switcher/accent_color"' in code
    # resting close button: #3A3A3A with a white X on a dark pill, #F3F3F3 with #1B1B1B on light
    assert "0x3a / 255.0, 0x3a / 255.0, 0x3a / 255.0" in code
    assert "0xf3 / 255.0, 0xf3 / 255.0, 0xf3 / 255.0" in code
    # the ring's inner line is the pill colour (white in light mode, as before)
    assert "painter.outline(ring.grown(-RING_W), 1, look.pill" in code


def test_no_polling_was_added():
    for name in ("kite-decor", "kite-switcher", "kite-peek", "kite-overview"):
        code = read("src", name + ".cpp")
        # option callbacks only: no timers or per-frame hooks for the theme
        assert "theme_timer" not in code and "poll" not in code.lower().replace("polling", ""), name
