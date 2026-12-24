"""A tooltip's border is a solid colour (2026-12-17: black lines and stray
pixels round tooltips, seen in DBeaver).

GTK 3 tells the compositor that the whole tooltip is opaque, border included,
so nothing is repainted under it. A see-through border was then drawn over
itself on every frame of the fade-in and went dark.
"""
import os
import re

SHARE = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "share", "kite")
PALETTE = os.path.join(SHARE, "ui", "kite-palette.css")
SHEETS = (os.path.join(SHARE, "shell", "gtk-apps.css"), os.path.join(SHARE, "ui", "kite-dark.css"))


def read(path):
    with open(path, encoding="utf-8") as f:
        return re.sub(r"/\*.*?\*/", "", f.read(), flags=re.S)


def test_tooltip_borders_are_solid():
    see_through = set(re.findall(r"@define-color\s+(\w+)\s+(?:rgba|alpha)\(", read(PALETTE)))
    assert "kite_dark_stroke_strong" in see_through          # the palette is read as meant
    for path in SHEETS:
        borders = [value for sel, body in re.findall(r"([^{}]+)\{([^}]*)\}", read(path))
                   if "tooltip.background" in sel
                   for value in re.findall(r"border(?:-color)?:\s*([^;]+);", body)]
        assert borders, path
        for value in borders:
            assert not re.search(r"\b(?:rgba|alpha)\(|transparent", value), (path, value)
            assert not see_through & set(re.findall(r"@(\w+)", value)), (path, value)
