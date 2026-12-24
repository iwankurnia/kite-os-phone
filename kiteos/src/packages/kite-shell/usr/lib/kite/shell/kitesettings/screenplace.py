"""Settings > Display: where the second screen is, as a small picture.

    picture(first, second, where, on_choose)    a widget

Screen 1 is in the middle; the four places round it are buttons as large as
screen 2, in the proportion the two have on the desktop (scale and rotation
counted). The one in use looks like a screen and says 2, the others say where
they are. A press, a tap, or Tab and Space put the second screen there:
ON_CHOOSE(one of randr.SIDES). They line up as the screens will (randr.places):
at the top beside each other, in the middle one above the other.
"""
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

import kiteui  # noqa: E402

from . import randr  # noqa: E402

WORDS = {"left": "Left", "above": "Above", "below": "Below", "right": "Right"}
CELL = {"left": (0, 1), "above": (1, 0), "below": (1, 2), "right": (2, 1)}       # column, row
MOST = (92, 58)                 # pixels the larger screen takes
LEAST = (56, 36)                # and the smaller one: a finger has to hit it


def sizes(first, second):
    """((w, h), (w, h)) of the two in the picture, from their size on the desktop."""
    one, two = randr.logical_size(first), randr.logical_size(second)
    k = min(MOST[0] / float(max(one[0], two[0], 1)), MOST[1] / float(max(one[1], two[1], 1)))
    return tuple((max(LEAST[0], int(w * k)), max(LEAST[1], int(h * k))) for w, h in (one, two))


def toggled(button, side, on_choose):
    button.get_child().set_text("2" if button.get_active() else WORDS[side])     # the page is not built again yet
    if button.get_active():
        on_choose(side)


def picture(first, second, where, on_choose):
    one, two = sizes(first, second)
    grid = Gtk.Grid(column_spacing=6, row_spacing=6, halign=Gtk.Align.CENTER)
    kiteui.add_class(grid, "kite-screens")
    middle = Gtk.Label(label="1")
    middle.set_size_request(*one)
    middle.set_tooltip_text(randr.title(first))
    kiteui.add_class(middle, "kite-screen")
    beside = where in ("left", "right")
    middle.set_valign(Gtk.Align.START if beside else Gtk.Align.CENTER)
    middle.set_halign(Gtk.Align.CENTER)
    grid.attach(middle, 1, 1, 1, 1)
    group = None
    for side in ("left", "above", "below", "right"):
        chosen = side == where
        button = Gtk.RadioButton.new_from_widget(group)
        group = group or button
        button.set_mode(False)                   # looks like a button, not a dot
        button.set_size_request(*two)
        button.add(Gtk.Label(label="2" if chosen else WORDS[side]))
        button.set_tooltip_text("%s: %s" % (randr.title(second), WORDS[side].lower()))
        button.get_accessible().set_name("%s of screen 1" % WORDS[side] if side in ("left", "right") else
                                         "%s screen 1" % WORDS[side])
        kiteui.add_class(button, "kite-screen-place")
        button.set_halign(Gtk.Align.CENTER)
        button.set_valign(Gtk.Align.START if side in ("left", "right") else Gtk.Align.CENTER)
        button.set_active(chosen)
        grid.attach(button, CELL[side][0], CELL[side][1], 1, 1)
        button.connect("toggled", toggled, side, on_choose)
    grid.show_all()
    return grid
