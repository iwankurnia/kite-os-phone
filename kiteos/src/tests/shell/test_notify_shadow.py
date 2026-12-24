"""The shell's one soft shadow (work package B): Start's drawer and its open
folder, the volume pop-up and each notification card carry the same shadow as
the panel's pop-ups, and each keeps enough clear room for it. No screen."""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr")
SHELL = os.path.join(ROOT, "lib", "kite", "shell")
SHARE = os.path.join(ROOT, "share", "kite", "shell")
sys.path.insert(0, os.path.abspath(SHELL))

from kiteshell import notify, start  # noqa: E402

# Named since dark mode (shell-dark.css deepens it by name): the names and
# their light values are the same in every sheet that uses them.
SHADOW = "0 8px 24px @shell_shadow, 0 2px 6px @shell_shadow_near"
SHADOW_NAMES = {"shell_shadow": "alpha(black, 0.14)", "shell_shadow_near": "alpha(black, 0.08)"}


def css(name):
    with open(os.path.join(SHARE, name), encoding="utf-8") as f:
        return re.sub(r"/\*.*?\*/", "", f.read(), flags=re.S)


def rule(sheet, selector):
    """The declarations of the rule whose selector list has SELECTOR."""
    for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", sheet):
        if selector in [s.strip() for s in selectors.split(",")]:
            return body
    raise AssertionError("no rule for %s" % selector)


def shadow_of(sheet, selector):
    found = re.search(r"box-shadow:\s*([^;]+);", rule(sheet, selector))
    return " ".join(found.group(1).split()) if found else None


def outer_shadow(sheet, selector):
    """The shadow outside the box: SHADOW, without the inset glass-edge shine
    the frosted surfaces carry inside (2.1.31, owner: "a thin top border like
    glass edge"); "none" when nothing is left."""
    value = shadow_of(sheet, selector) or "none"
    parts = [p.strip() for p in value.split(",") if not p.strip().startswith("inset")]
    return ", ".join(parts) if parts else "none"


def test_same_shadow_as_the_panels_popups():
    # shell.css is the panel's; ours must say the same.
    panel = os.path.join(SHARE, "shell.css")
    if os.path.exists(panel):
        assert SHADOW in " ".join(css("shell.css").split())
    assert outer_shadow(css("start.css"), ".kite-start") == SHADOW
    assert outer_shadow(css("start.css"), ".kite-start .folder") == SHADOW
    assert shadow_of(css("notify.css"), ".kite-osd .pill") == SHADOW
    assert shadow_of(css("notify.css"), ".kite-notify .card-shadow") == SHADOW
    for name in ("shell.css", "start.css", "notify.css"):
        defined = dict(re.findall(r"@define-color\s+(\w+)\s+([^;]+);", css(name)))
        for colour, value in SHADOW_NAMES.items():
            assert defined.get(colour) == value, (name, colour)


def test_the_card_leaves_its_shadow_to_the_painter():
    # A card slides in inside a clipping box: its shadow is painted on the
    # window (notify.py, draw_shadows), not by the card. (The card's only
    # shadow is the glass edge's shine, inside it.)
    assert outer_shadow(css("notify.css"), ".kite-notify .card") == "none"
    assert "border-radius: 8px" in rule(css("notify.css"), ".kite-notify .card-shadow")


def test_shadows_are_never_animated():
    for sheet in (css("start.css"), css("notify.css")):
        for _selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", sheet):
            for found in re.findall(r"transition:\s*([^;]+);", body):
                assert "box-shadow" not in found and not found.strip().startswith("all")


def test_room_for_the_shadow():
    # GTK draws a 24 px blur some 40 px wide; less room shows as a straight edge.
    assert notify.ROOM >= 40
    with open(os.path.join(SHELL, "kiteshell", "osd.py"), encoding="utf-8") as f:
        assert int(re.search(r"^ROOM = (\d+)", f.read(), flags=re.M).group(1)) >= 40
    top, side, bottom = start.FOLDER_ROOM
    assert side >= 34 and top >= 26 and bottom >= top + 8
    # the folder card with its room still fits the drawer: it is never wider
    # than its apps, at most FOLDER_COLUMNS compact tiles where the drawer
    # holds COLUMNS full ones (and the overlay cuts it to the drawer anyway)
    assert start.FOLDER_COLUMNS < start.COLUMNS
    assert not hasattr(start, "PANEL_W")


def test_radius_steps():
    # kite-ui.css names the steps: Start a surface (12 px), cards (8 px), the
    # open folder rounder (24 px, owner 2026-12-12: "more rounded", then "make
    # rounded to 24"), the volume pop-up a capsule.
    assert "border-radius: 12px" in rule(css("start.css"), ".kite-start")
    assert "border-radius: 24px" in rule(css("start.css"), ".kite-start .folder")
    assert "border-radius: 8px" in rule(css("notify.css"), ".kite-notify .card")
    assert "border-radius: 999px" in rule(css("notify.css"), ".kite-osd .pill")
