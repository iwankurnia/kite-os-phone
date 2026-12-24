"""The distances these screens use (docs/PHONE-UX.md, "Spacing"), under one name
each. The kit's own names are used where it has them; no screen writes a number."""
from kitemobile import metrics


def _of(name, value):
    return getattr(metrics, name, value)


MARGIN = 16                     # to the screen's edge, and inside a card, left and right alike
INSIDE = 16
ICON_GAP = 16                   # between a row's picture and its words
HEAD_GAP = 8                    # a section's name to its card
SECTION_GAP = 24                # a card to the next section's name
CARD_GAP = 12                   # a card to the next card
TILE_GAP = 12                   # tiles side by side and one under the other
PHOTO_GAP = 4                   # photos, which touch almost
KEY_GAP = 8                     # Calculator: with margins of 16 four keys are exactly 76 wide at 360
PAGE_GAP = 16                   # a title to what follows
SMALL = 4
TOUCH = _of("TARGET", 48)
OFTEN = _of("OFTEN", 56)


def even(width, columns, gap):
    """(first x, cell width) of COLUMNS cells in WIDTH: whole pixels, all the
    same; what cannot be shared out stays half on each side."""
    cell = (width - gap * (columns - 1)) // columns
    return (width - cell * columns - gap * (columns - 1)) // 2, cell
