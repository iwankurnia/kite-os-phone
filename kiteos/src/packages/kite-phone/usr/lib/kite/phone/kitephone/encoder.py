"""What a phone's video encoder takes, read from the phone itself (`dumpsys
media.player`), so that a window asks for as many pixels as it may have and
never for more (owner, 2026-12-24: "when the request screen is bigger from the
max resolution, please lower the quality (scale), until it inside the maximum
resolution ... when resize scale again as bigger as possible ... the cap is
our manual setting").

An encoder has a largest width and height, a largest number of 16 x 16 blocks
in one picture, and a largest number of blocks a second: the higher the frame
rate, the smaller the largest picture. Measured on one phone (H.265, 60 fps,
979,200 blocks a second): 2744x1616 starts, 2880x1704 ends the stream with
"Capture/encoding error".

The agent reads and keeps the limits (registry.set_encoder_limits) and works
out the size a window opens at; the window (client/window.py) works its size
out again at every resize. Follows kite-phone-windows' EncoderLimits.cs, and
also counts blocks of another size than 16 x 16 and the smallest picture.
"""
import math
import re
from collections import namedtuple

BLOCK = 16
MOST_FPS = 60           # what an unlimited frame rate (0) is taken for: the most a window streams
MAX_SIDE = 1920         # the longest side when the phone does not say (scrcpy's doc/video.md "-m1920")
SMALL_BLOCKS = 3600     # 1280 x 720: an encoder that fails at this or less has another fault than the size
SMALL_RATE = SMALL_BLOCKS * 30      # every Android phone records that much; a lower figure was misread
SHRINK_MOST = 4         # a window is made smaller this often at most before its failure is one
READ_MOST = 4 * 1024 * 1024         # characters of a dump looked at (a real one is about 50,000)


def blocks(w, h):
    """The 16 x 16 blocks of a picture."""
    return ((w + BLOCK - 1) // BLOCK) * ((h + BLOCK - 1) // BLOCK)


def _eight(v, down=False):
    return max(8, int(math.floor(v / 8.0 + (0 if down else 0.5))) * 8)


class Limits(namedtuple("Limits", "width height blocks rate swaps min_width min_height",
                        defaults=(False, 0, 0))):
    """An encoder's largest picture: its sides in pixels, blocks a picture and
    blocks a second (0: not said), whether width and height may change
    places, and its smallest sides."""
    __slots__ = ()

    def fits(self, w, h, fps, turns=False):
        """W x H at FPS frames a second is inside the limits. TURNS: also when
        the phone turns the picture on its side, and with the shorter side up
        to a block longer: the phone is told the longer one only (--max-size)."""
        def sides(a, b):
            return (a <= self.width and b <= self.height) or (self.swaps and a <= self.height and b <= self.width)
        if not sides(w, h) or (turns and not sides(h, w)):
            return False
        n = blocks(w, h) + (max(w, h) + BLOCK - 1) // BLOCK * (1 if turns and min(w, h) % BLOCK == 0 else 0)
        return ((self.blocks <= 0 or n <= self.blocks) and
                (self.rate <= 0 or n * (fps if fps > 0 else MOST_FPS) <= self.rate))

    def largest(self, w, h, fps, turns=False):
        """The largest picture of W x H's shape, at most W x H, that fits at
        FPS; multiples of 8, rounded down where it had to shrink. A picture
        under the encoder's smallest is raised to that."""
        size = _eight(w), _eight(h)
        if not self.fits(*size, fps, turns):
            # the largest scale that fits, to a thousandth (what fits at one
            # scale fits at every smaller one)
            low, high = 0, 1000
            while high - low > 1:
                mid = (low + high) // 2
                if self.fits(_eight(w * mid / 1000.0, True), _eight(h * mid / 1000.0, True), fps, turns):
                    low = mid
                else:
                    high = mid
            size = _eight(w * low / 1000.0, True), _eight(h * low / 1000.0, True)
        least = self.min_width, self.min_height
        if self.swaps:
            least = min(least), min(least)
        return tuple(max(v, -(-m // 8) * 8) for v, m in zip(size, least))

    def below(self, w, h, fps):
        """After the encoder failed at W x H and FPS although that should have
        fitted (another app uses it too, or it says more than it can): three
        quarters of that load from now on, and never more than before."""
        rate = max(1, blocks(w, h) * (fps if fps > 0 else MOST_FPS) * 3 // 4)
        return self._replace(rate=min(rate, self.rate) if self.rate > 0 else rate)

    def text(self):
        """As phones.json and the window's environment carry it:
        "4096 4096 34816 979200 1 128 72"."""
        return "%d %d %d %d %d %d %d" % (self.width, self.height, self.blocks, self.rate, 1 if self.swaps else 0,
                                         self.min_width, self.min_height)


def for_power(limits, mode):
    """LIMITS as a window may use them in power mode MODE: in Battery saver no
    side over MAX_SIDE. Its 30 frames a second leave the encoder room for
    larger pictures, and those would cost both batteries more, not less."""
    if limits is None or mode != "saving":
        return limits
    return limits._replace(width=min(limits.width, MAX_SIDE), height=min(limits.height, MAX_SIDE))


UNKNOWN = Limits(MAX_SIDE, MAX_SIDE, 0, 0)      # what below() starts from when the phone did not say

_TYPE = re.compile(r"^Media type 'video/(avc|hevc)':")
_COMPONENT = re.compile(r"^\s+(Encoder|Decoder) \"[^\"]+\" supports")
# numbers of more than 15 digits are no sizes: such a line does not match
_RANGE = re.compile(r"\bstring (\S+) = \"(\d{1,15})(?:x(\d{1,15}))?-(\d{1,15})(?:x(\d{1,15}))?\"")
_POINT = re.compile(r"^performance-point-(\d{1,5})x(\d{1,5})-range$")
_BLOCK_SIZE = re.compile(r"\bstring block-size = \"(\d{1,3})x(\d{1,3})\"")


def _checked(limits):
    """LIMITS, or None when no encoder of a phone can have them: then the
    text was misread, and a window keeps to MAX_SIDE as if none were said."""
    if max(limits.width, limits.height) < 1280 or min(limits.width, limits.height) < 720 or \
            max(limits.width, limits.height) > 0xFFF8 or min(limits[:4]) < 0 or \
            0 < limits.blocks < SMALL_BLOCKS or 0 < limits.rate < SMALL_RATE or \
            not (0 <= limits.min_width <= 720 and 0 <= limits.min_height <= 720):
        return None
    return limits


def parse(dump, codec):
    """The limits of the first encoder for CODEC ("h264", "h265") in `dumpsys
    media.player`, the one Android gives scrcpy; None when it is not there or
    does not read."""
    mine = "hevc" if codec == "h265" else "avc"
    ours = inside = swaps = False
    width = height = min_w = min_h = most = rate = points = 0
    block = BLOCK * BLOCK
    for line in (dump or "")[:READ_MOST].splitlines():
        if line.startswith("Media type"):
            if inside:
                break
            m = _TYPE.match(line)
            ours = bool(m) and m.group(1) == mine
            continue
        m = _COMPONENT.match(line)
        if m:
            if inside:
                break
            inside = ours and m.group(1) == "Encoder"
            continue
        if not inside:
            continue
        if "feature-can-swap-width-height = 1" in line:
            swaps = True
        m = _BLOCK_SIZE.search(line)
        if m:
            block = int(m.group(1)) * int(m.group(2)) or block
            continue
        m = _RANGE.search(line)
        if not m:
            continue
        name, upper = m.group(1), int(m.group(4))
        if name == "size-range" and m.group(3) and m.group(5):
            min_w, min_h = int(m.group(2)), int(m.group(3))
            width, height = min(upper, 0xFFF8), min(int(m.group(5)), 0xFFF8)
        elif name == "block-count-range":
            most = upper
        elif name == "blocks-per-second-range":
            rate = upper
        else:
            p = _POINT.match(name)
            if p:
                points = max(points, blocks(int(p.group(1)), int(p.group(2))) * upper)
    # some encoders count in blocks of another size (8 x 8)
    most, rate = (n * block // (BLOCK * BLOCK) for n in (most, rate))
    # the lower of what it claims and what it is measured to keep up with
    if points:
        rate = min(rate, points) if rate else points
    if min_w > width or min_h > height:
        min_w = min_h = 0
    return _checked(Limits(width, height, most, rate, swaps, min_w, min_h))


def from_text(text):
    """Limits.text() read back, or None."""
    parts = text.split(" ") if isinstance(text, str) else []
    if len(parts) != 7 or not all(re.fullmatch(r"[0-9]{1,15}", p) for p in parts):
        return None
    n = [int(p) for p in parts]
    # as below() may have left it: a rate under SMALL_RATE is no fault here
    limits = Limits(n[0], n[1], n[2], n[3], n[4] == 1, n[5], n[6])
    return limits if _checked(limits._replace(rate=0)) else None


def capped_display(size, limits, fps):
    """--new-display's "WxH/dpi" as large as LIMITS allow at FPS. The dpi
    shrinks with it, so the app lays out as in the larger one."""
    m = re.fullmatch(r"(\d+)x(\d+)/(\d+)", size or "")
    if not limits or not m:
        return size
    w, h, dpi = (int(g) for g in m.groups())
    cw, ch = limits.largest(w, h, fps)
    if (cw, ch) == (w, h):
        return size
    return "%dx%d/%d" % (cw, ch, max(60, round(dpi * max(cw, ch) / float(max(w, h)))))
