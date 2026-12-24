"""The sizes at which one-colour icons are sharp.

The icon theme has Fluent's own drawings for 16, 20 and 24 px (artwork/icons/symbols.py); twice
those are exact too. Anything between is one of them stretched, with lines of 1.4 px. What follows
the size of something else (the taskbar, a key) goes through nearest().
"""
SIZES = (16, 20, 24, 32, 40, 48)


def nearest(px):
    """The size of SIZES closest to PX, the smaller of two."""
    return min(SIZES, key=lambda s: (abs(s - px), s))
