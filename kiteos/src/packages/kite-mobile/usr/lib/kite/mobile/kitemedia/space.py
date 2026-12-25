"""The distances these screens use: the kit's own (kitemobile.metrics,
docs/PHONE-UX.md "Spacing"), under the name of what they are for here. No
screen writes a number."""
from kitemobile import metrics

INSIDE = MARGIN = metrics.MARGIN        # to the screen's edge, and inside a card, left and right alike
ICON_GAP = metrics.MARGIN               # between a row's picture and its words
HEAD_GAP = metrics.SMALL                # a section's name to its card; what belongs together
SECTION_GAP = metrics.WIDE              # a card to the next section's name
CARD_GAP = TILE_GAP = metrics.GAP       # card to card, tile to tile
PHOTO_GAP = SMALL = metrics.HAIR        # photos, which touch almost; words in a tile
KEY_GAP = metrics.SMALL                 # Calculator's keys: with margins of 16 four of them are exactly 76 wide at 360


def even(width, columns, gap):
    """(first x, cell width) of COLUMNS cells in WIDTH: whole pixels, all the
    same; what cannot be shared out stays half on each side."""
    cell = (width - gap * (columns - 1)) // columns
    return (width - cell * columns - gap * (columns - 1)) // 2, cell
