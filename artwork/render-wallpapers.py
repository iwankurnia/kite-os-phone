#!/usr/bin/python3
"""Render the KiteOS wallpapers and login backgrounds as 1920 x 1200 JPEGs.

1920 x 1200 (16:10) is pixel-sharp on 16:10 monitors; on 16:9 screens (the
Chromebook's 1366 x 768, 1920 x 1080) the desktop's zoom trims a thin band at
the top and bottom and scales down, which stays sharp. A 1920 x 1080 picture
would instead be enlarged 11 % on a 1920 x 1200 monitor.

  artwork/render-wallpapers.py OUTPUT_DIR [NAME...]

The pictures are drawn by backdrops.py beside this file, a margin larger on
every side, which is cut off here. NAME -> NAME.jpg; the login backgrounds are
the names that begin with login-. Some come in pairs that suit the light and
dark modes: NAME and NAME-dark. Uses GdkPixbuf's SVG loader (librsvg).
"""
import os
import sys

import gi
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import backdrops  # noqa: E402

QUALITY = "88"


def render(name, out):
    loader = GdkPixbuf.PixbufLoader.new_with_type("svg")
    loader.write(backdrops.PICTURES[name]().svg().encode())
    loader.close()
    whole, edge = loader.get_pixbuf(), backdrops.MARGIN
    whole.new_subpixbuf(edge, edge, backdrops.W, backdrops.H).savev(
        os.path.join(out, name + ".jpg"), "jpeg", ["quality"], [QUALITY])


def main(argv):
    if not argv:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    out, names = argv[0], argv[1:] or backdrops.PICTURES
    os.makedirs(out, exist_ok=True)
    for n in names:
        render(n, out)
        print("rendered", n)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
