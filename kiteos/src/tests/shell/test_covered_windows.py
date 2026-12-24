"""Covered windows rest (owner, 2026-12-12): a window hidden behind others is
not asked to draw and its redraws no longer repaint the screen, through
Wayfire's workarounds/enable_opaque_region_damage_optimizations. Measured on
the Fujitsu FARQ27011 at idle with Brave animating behind Claude: 753 display
interrupts a second with it off, 91 with it on (0 with Brave minimised).
Previews (taskbar peek, Alt+Tab, Task view titles) compute their own
visibility, so a covered window stays live in them while they are shown."""
import configparser
import os
import re
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
SRC = os.path.join(REPO, "compositor", "kite-wayfire")
PKG = os.path.join(REPO, "packages", "kite-shell")
SHARE = os.path.join(PKG, "usr", "share", "kite", "shell")
OPTION = "enable_opaque_region_damage_optimizations"


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()


def test_covered_windows_rest_in_wayfire_ini():
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.read_string(read(SHARE, "wayfire.ini").replace("\\#", "#"))
    assert parser["workarounds"][OPTION] == "true"
    stock = "/usr/share/wayfire/metadata/workarounds.xml"
    if os.path.isfile(stock):
        names = {o.get("name") for o in ET.parse(stock).getroot().iter("option")}
        assert OPTION in names


def test_previews_keep_covered_windows_live():
    preview = read(SRC, "src", "kite-preview.hpp")
    refresh = preview[preview.index("void refresh("):]
    refresh = refresh[:refresh.index("run_render_pass")]
    # visibility is computed for the picture's own instances, after they are
    # made and before they are drawn, over the whole window
    made = refresh.index("gen_render_instances")
    seen = refresh.index("compute_visibility")
    assert made < seen
    assert "get_surface_root_node()->get_bounding_box()" in refresh


def test_shell_needs_the_plugins_with_live_previews():
    control = read(PKG, "DEBIAN", "control")
    need = re.search(r"kite-wayfire-plugins \(>= ([0-9.]+)\)", control).group(1)
    have = re.search(r"version: '([0-9.]+)'", read(SRC, "meson.build")).group(1)
    as_tuple = lambda v: tuple(int(p) for p in v.split("."))
    assert as_tuple(need) >= (0, 5, 29)
    assert as_tuple(have) >= as_tuple(need)


def test_phone_windows_keep_frame_callbacks():
    """A KiteOS Phone window's picture is an opaque subsurface over its whole
    GTK window, so the window counted as covered and froze: no resize, no key
    editor (Fujitsu, 2026-12-13). kite-phone-keys sends its frame callbacks
    after each commit of its own surface."""
    frames = read(SRC, "src", "kite-phone-frames.hpp")
    assert "surface->events.commit" in frames
    assert "wlr_surface_send_frame_done" in frames
    assert "is_phone_view(view)" in frames          # phone windows only
    assert "view_unmapped_signal" in frames         # forgotten when they close
    keys = read(SRC, "src", "kite-phone-keys.cpp")
    assert '#include "kite-phone-frames.hpp"' in keys
    assert "frames.init();" in keys and "frames.fini();" in keys
