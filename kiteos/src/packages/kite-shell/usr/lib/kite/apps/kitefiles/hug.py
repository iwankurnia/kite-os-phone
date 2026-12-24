"""The highlight of an item in the icon grid, as Windows 11's Explorer
draws it: a rounded rectangle that hugs the icon and its name, not the whole
grid cell. No GTK here (tested without a screen); view.py measures the
item and draws the box.

    hug_box(cell_x, cell_w, icon_top, icon_w, icon_h, text_top, text_w, text_h)
        -> (x, y, w, h): the box, centred in the cell, never wider than it
"""

PAD_X = 7           # space round the widest of icon and name, each side
PAD_Y = 4           # above the icon and below the name
RADIUS = 5          # a box of about 40 px and more: "m" in kite-ui.css's steps
MAX_LINES = 2       # a name in the grid shows on two lines at most (owner, 2026-12-04)


def icon_top(cell_y, cell_h, ypad, icon_h):
    """Top of an icon drawn at the bottom of its cell (yalign 1). icon_h is the
    pixbuf's own height: a pixbuf cell draws one pixel per unit at any GTK
    scale, so it is never divided by the scale factor."""
    return cell_y + cell_h - ypad - icon_h


def hug_box(cell_x, cell_w, icon_top, icon_w, icon_h, text_top, text_w, text_h, pad_x=PAD_X, pad_y=PAD_Y):
    width = min(cell_w, max(icon_w, text_w) + 2 * pad_x)
    x = cell_x + (cell_w - width) / 2.0
    top = min(icon_top, text_top) - pad_y
    bottom = max(icon_top + icon_h, text_top + text_h) + pad_y
    return int(round(x)), int(round(top)), int(round(width)), int(round(bottom - top))


def rounded(cr, x, y, w, h, r=RADIUS):
    """Trace a rounded rectangle on a cairo context (half-pixel lines)."""
    import math
    r = max(0.0, min(r, w / 2.0, h / 2.0))
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()
