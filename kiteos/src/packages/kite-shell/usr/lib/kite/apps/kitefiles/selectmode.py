"""Selection mode, for a touch screen (no GTK here; tested without a screen).

Files' Select button and the desktop's Select (its right-click or long-press
menu) turn it on: every item shows a round tick box and a tap (or a click)
ticks or unticks it instead of opening it, so several items can be picked
with a finger and then copied, cut, moved, deleted or opened together with
the usual commands, which act on what is ticked. A bar (Files) or a small
floating pill (the desktop) says how many are ticked and offers Select all
and Done; Done or Escape ends the mode and keeps what is ticked selected.
A long press stays the right-click menu (the compositor's kite-touchpad turns
it into a right click); in selection mode the item pressed joins the ticked
ones instead of replacing them, so the menu acts on all of them.
"""

HINT = "Tap items to select them"


def count_text(count):
    """The words for COUNT ticked items."""
    if count <= 0:
        return HINT
    return "%d selected" % count


def toggled(selected, item):
    """SELECTED (a set) with ITEM ticked or unticked; a new set."""
    out = set(selected)
    if item in out:
        out.discard(item)
    else:
        out.add(item)
    return out


def menu_pick(selected, item, select_mode):
    """What is selected after a right click or long press on ITEM: in
    selection mode ITEM joins the ticked ones; otherwise an unselected ITEM
    becomes the only one (as a mouse's right click always did)."""
    if item is None:
        return set(selected) if select_mode else set()
    if item in selected:
        return set(selected)
    if select_mode:
        return set(selected) | {item}
    return {item}


def menu_entry(select_mode):
    """The selection entry of a right-click or long-press menu, as (label,
    turn_on): "Select" starts selection mode; in the mode the item pressed
    has already joined the ticked ones (menu_pick), so the entry reads "Done
    selecting" and ends the mode, the ticked items staying selected. Never a
    ticked "Select": after a long press on an item it read as "add this one"
    but turned the mode off."""
    if select_mode:
        return "Done selecting", False
    return "Select", True
