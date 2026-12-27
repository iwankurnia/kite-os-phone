#!/usr/bin/env python3
"""The start screen (owner, 2026-12-26): black, the kite of start-kite.svg, the name in Inter, a thin ring that fades out
behind its head. Everything that shows a part of it before the login page is drawn here:

    render-start.py PLYMOUTH_FOLDER GRUB_SPLASH.png

  watermark.png      the kite and the name (Plymouth, kitelock/cover.py). Its lower part is empty on purpose: Plymouth can
                     place the ring only by a part of the screen's height (kite-plymouth-theme: .6, this picture too), and
                     so the ring turns at .6 of this picture, as far under the name on every screen
  throbber-NNNN.png  the ring: two turns in 60 pictures, which Plymouth plays in two seconds, whatever their number
  splash.png         the USB stick's menu (its entries stand from 360 on)

Needs python3-gi, cairo, Pango, GdkPixbuf's SVG loader and the Inter font."""
import math
import os
import sys

import cairo
import gi
gi.require_version("Gdk", "3.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, GdkPixbuf, PangoCairo  # noqa: E402

KITE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "start-kite.svg")
KITE_WIDE, NAME_PX, GAP = 130, 31, 22           # the kite, the name, from the tail to the name
MARK = (300, 424)
FRAMES, TURNS, SIZE, RADIUS, LINE = 60, 2, 32, 13, 2.6
PARTS = 90                                      # of the fading line, which is 270 degrees long


def words(cr, markup, middle, top):
    """Centred round MIDDLE, its ink from TOP on; where the ink ends."""
    layout = PangoCairo.create_layout(cr)
    PangoCairo.context_set_resolution(layout.get_context(), 96)
    layout.set_markup(markup, -1)
    ink, _logical = layout.get_pixel_extents()
    cr.move_to(round(middle - ink.width / 2 - ink.x), top - ink.y)
    PangoCairo.show_layout(cr, layout)
    return top + ink.height


def kite_and_name(cr, middle, top):
    kite = GdkPixbuf.Pixbuf.new_from_file_at_scale(KITE, KITE_WIDE, -1, True)
    Gdk.cairo_set_source_pixbuf(cr, kite, round(middle - KITE_WIDE / 2), top)
    cr.paint()
    return words(cr, '<span font_family="Inter" font_size="%dpt" weight="300" foreground="#ffffff">Kite<span weight="600">OS</span></span>'
                 % round(NAME_PX * 0.75), middle, top + kite.get_height() + GAP)


def ring(n):
    # drawn four times as large and made smaller: the parts of the line meet without a seam
    big = cairo.ImageSurface(cairo.FORMAT_ARGB32, 4 * SIZE, 4 * SIZE)
    cr = cairo.Context(big)
    cr.scale(4, 4)
    cr.translate(SIZE / 2, SIZE / 2)
    cr.set_line_width(LINE)
    cr.set_operator(cairo.OPERATOR_SOURCE)
    head, part = 2 * math.pi * TURNS * n / FRAMES - math.pi / 2, math.radians(270) / PARTS
    for i in reversed(range(PARTS)):
        cr.set_source_rgba(1, 1, 1, 0.95 * (1 - i / PARTS) ** 1.4)
        cr.arc(0, 0, RADIUS, head - (i + 1) * part, head - i * part)
        cr.stroke()
    cr.set_operator(cairo.OPERATOR_OVER)
    cr.set_source_rgba(1, 1, 1, 0.95)
    cr.arc(RADIUS * math.cos(head), RADIUS * math.sin(head), LINE / 2, head, head + math.pi)
    cr.fill()
    out = cairo.ImageSurface(cairo.FORMAT_ARGB32, SIZE, SIZE)
    cr = cairo.Context(out)
    cr.scale(0.25, 0.25)
    cr.set_source_surface(big, 0, 0)
    cr.get_source().set_filter(cairo.FILTER_BEST)
    cr.paint()
    return out


def main(folder, splash):
    mark = cairo.ImageSurface(cairo.FORMAT_ARGB32, *MARK)
    end = kite_and_name(cairo.Context(mark), MARK[0] / 2, 0)
    assert end < 0.6 * MARK[1] - SIZE / 2, "the ring would stand in the name"
    mark.write_to_png(os.path.join(folder, "watermark.png"))
    for n in range(FRAMES):
        ring(n).write_to_png(os.path.join(folder, "throbber-%04d.png" % (n + 1)))
    menu = cairo.ImageSurface(cairo.FORMAT_RGB24, 800, 600)
    cr = cairo.Context(menu)
    end = kite_and_name(cr, 400, 84)
    words(cr, '<span font_family="Inter" font_size="11pt" foreground="#9aa0a6">Starts automatically in a few seconds</span>', 400, end + 26)
    menu.write_to_png(splash)


main(*sys.argv[1:])
