"""Which strips of a page a window shows, and where (kitemobile/strips.py)."""
import pytest

pytest.importorskip("gi")
try:
    import kitemobile
    strips = kitemobile._load("strips")
except (ImportError, ValueError) as e:
    pytest.skip(str(e), allow_module_level=True)

HIGH = strips.STRIP


@pytest.mark.parametrize("content", (740, 741, 1000, 14824))
def test_the_strips_cover_the_page_and_nothing_else(content):
    height = 740
    for value in [*range(-200, 300, 7), content - height - 1, content - height, content - height + 90]:
        shown = strips.spans(value, height, content)
        y = max(0, -value)                                      # pulled down: the page begins lower
        for index, at, top, high in shown:
            assert at == y and high > 0                         # one under the other, no seam
            assert 0 <= top and top + high <= HIGH              # inside its own picture
            assert index * HIGH + top == at + value             # the right part of the page
            y += high
        assert y == min(height, content - value)                # to the window's foot, or the page's end
        assert len(shown) <= height // HIGH + 2


def test_a_page_shorter_than_its_window():
    assert strips.spans(0, 740, 100) == [(0, 0, 0, HIGH), (1, HIGH, 0, 100 - HIGH)]
    assert strips.spans(5000, 740, 100) == []


@pytest.mark.parametrize("value", (0.0, 1 / 3, 255.0, 255 + 2 / 3, 600 + 1 / 3, -5 - 1 / 3))
def test_between_two_px_the_right_part_of_the_page(value):
    """A screen of three pixels to a px: a slow finger moves a page by one of them, not by three."""
    end = None
    for index, at, top, high in strips.spans(value, 740, 5000):
        assert at == int(at) and high == int(high)              # surfaces stand on whole px
        assert index * HIGH + top == pytest.approx(at + value)
        assert top + high <= HIGH + strips.MORE                 # the picture is this much longer than its part
        assert end is None or at == end                         # no seam
        end = at + high


@pytest.mark.parametrize("x", (0.0, 1 / 3, 100 + 2 / 3, 359.0, -1 / 3, -100.0, -259 - 2 / 3, -359.0))
def test_a_picture_beside_another_stands_on_the_screens_own_pixels(x):
    """Home's pages: the picture has a clear px more at each side, so that a part of one can be cut from it."""
    place, left, wide = strips.beside(x, 360)
    assert place == int(place) and wide == int(wide)            # surfaces stand on whole px
    assert place >= 0 and place + wide <= 360                   # and never beyond the window: its box stays what it was
    assert place - (left - 1) == pytest.approx(x)               # the page is where it belongs
    assert left >= 0 and left + wide <= 362                     # inside its own picture
    assert place + wide >= min(360, 360 + x)                    # all of what is in sight


def test_a_picture_out_of_sight():
    assert strips.beside(360.0, 360) is None and strips.beside(-360.0, 360) is None and strips.beside(-500.0, 360) is None
