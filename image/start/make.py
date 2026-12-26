#!/usr/bin/python3
"""The start screen for one size of screen: black, the kite (kite.svg), the name, a turning spinner.

  make.py WIDTHxHEIGHT SCALE FOLDER

Everything that shows it takes its pixels from here, so that nothing moves from the first instruction to the sign-in:

  boot-1080x2220.cover   for kite-splash and the sign-in's compositor (kiteos/src/compositor/kite-wayfire/src/kite-cover-file.h)
  words-1080x2220.words  the few words under the name, one picture for each key of WORDS (kite-splash.c says how)
  loader.bin             the same without the spinner, small, for uniLoader (devices/*/boot: start-picture.c)
  start.png              to look at

Needs rsvg-convert (librsvg2-bin), Inter (fonts-inter), for the loader python3-lz4. Each part is centred by its ink, on whole pixels.
"""
import math
import os
import struct
import subprocess
import sys
import tempfile
import zlib

HERE = os.path.dirname(os.path.realpath(__file__))
# logical pixels, for a screen 740 high; a longer or shorter one keeps the middle where it is
KITE_TOP, KITE_WIDTH = 226, 150         # the kite's ink begins here; kite.svg's own width with the room beside it
NAME_GAP, NAME_SIZE = 28, 32            # from the tail to the name
WORDS_GAP, WORDS_SIZE, WORDS_LINE = 32, 15, 22
WORDS_WIDTH, WORDS_GREY = 336, 0.72
SPIN_Y, SPIN_RADIUS, SPIN_LINE = 606, 13, 3
SPIN_FRAMES, SPIN_MS, SPIN_ARC = 30, 33, 270
WORDS = {                               # 40 letters or so to a line, two lines at most
    "late": "This is taking longer than usual…",
    "stuck": "KiteOS does not seem to start. To try again,\nhold Volume down and Power for 8 seconds.",
    "check": "Checking the phone’s storage…",
    "first": "Getting KiteOS ready. This is done once and\ntakes a minute or two. Leave the phone on.",
    "again": "The last start was not finished.\nTrying again…",
    "careful": "KiteOS did not start twice. Trying again\nwithout Wi-Fi, sound and cameras…",
    "update": "Finishing the update…\nLeave the phone on.",
    "off": "Switching off…",
    "restart": "Restarting…",
}


class Picture:
    """Red, green, blue, 8 bit each, on black."""
    def __init__(self, width, height, data=None):
        self.width, self.height, self.data = width, height, data or bytearray(3 * width * height)

    def ink(self):
        """(left, top, right, bottom) of what is not black, or None."""
        rows = [y for y in range(self.height) if any(self.row(y))]
        if not rows:
            return None
        columns = [x for y in rows for line in (self.row(y),) for x in (
            next(i for i, v in enumerate(line) if v) // 3, (len(line) - 1 - next(i for i, v in enumerate(reversed(line)) if v)) // 3)]
        return min(columns), rows[0], max(columns) + 1, rows[-1] + 1

    def row(self, y):
        return self.data[3 * self.width * y:3 * self.width * (y + 1)]

    def cut(self, left, top, right, bottom):
        return Picture(right - left, bottom - top, bytearray(b"".join(self.row(y)[3 * left:3 * right] for y in range(top, bottom))))

    def put(self, other, x, y):
        for line in range(other.height):
            at = 3 * (self.width * (y + line) + x)
            self.data[at:at + 3 * other.width] = other.row(line)

    def bgrx(self):
        out = bytearray(4 * self.width * self.height)
        out[0::4], out[1::4], out[2::4] = self.data[2::3], self.data[1::3], self.data[0::3]
        return bytes(out)

    def png(self, path):
        def chunk(kind, data):
            return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        lines = b"".join(b"\0" + bytes(self.row(y)) for y in range(self.height))
        with open(path, "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B", self.width, self.height, 8, 2, 0, 0, 0))
                    + chunk(b"IDAT", zlib.compress(lines, 9)) + chunk(b"IEND", b""))


def read_png(data):
    """What rsvg-convert writes: 8 bit, colours with alpha, not interlaced. Laid on black."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    at, packed, head = 8, b"", None
    while at < len(data):
        length, kind = struct.unpack(">I4s", data[at:at + 8])
        body = data[at + 8:at + 8 + length]
        at += 12 + length
        if kind == b"IHDR":
            head = struct.unpack(">2I5B", body)
        elif kind == b"IDAT":
            packed += body
    width, height, *form = head
    if form not in ([8, 6, 0, 0, 0], [8, 2, 0, 0, 0]):
        raise SystemExit("start screen: a PNG of another kind: %s" % form)
    size = 4 if form[1] == 6 else 3
    raw, stride, before, out = zlib.decompress(packed), size * width, bytearray(size * width), Picture(width, height)
    for y in range(height):
        how, line = raw[y * (stride + 1)], bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride) if how else ():
            left, up = line[i - size] if i >= size else 0, before[i]
            corner = before[i - size] if i >= size else 0
            if how == 4:
                p = left + up - corner
                a, b, c = abs(p - left), abs(p - up), abs(p - corner)
                add = left if a <= b and a <= c else up if b <= c else corner
            else:
                add = (left, up, (left + up) // 2)[how - 1]
            line[i] = (line[i] + add) & 255
        before = line
        for x in range(width):
            r, g, b, *rest = line[size * x:size * (x + 1)]
            alpha = rest[0] if rest else 255
            if alpha:
                out.data[3 * (y * width + x):3 * (y * width + x) + 3] = bytes((v * alpha + 127) // 255 for v in (r, g, b))
    return out


def draw(svg, width, height, rows=False):
    """SVG (text) on black, WIDTH x HEIGHT pixels, cut down to its ink. ROWS: only at its sides."""
    with tempfile.NamedTemporaryFile("w", suffix=".svg", encoding="utf-8") as f:
        f.write(svg)
        f.flush()
        data = subprocess.run(["rsvg-convert", "-f", "png", "-w", str(width), "-h", str(height), f.name], check=True,
                              stdout=subprocess.PIPE).stdout
    picture = read_png(data)
    ink = picture.ink()
    if not ink:
        raise SystemExit("start screen: nothing was drawn")
    return picture.cut(ink[0], 0, ink[2], height) if rows else picture.cut(*ink)


def text(spans, size, scale, grey=1.0, line=0):
    """SPANS: (words, weight) one after the other. LINE: as high as that, the letters where they stand in a line of text."""
    width, height = 400 * scale, (line or 3 * size) * scale
    inside = "".join('<tspan font-weight="%d">%s</tspan>' % (weight, words) for words, weight in spans)
    level = "#" + "%02x" % round(255 * grey) * 3
    return draw('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d"><text x="50%%" y="%.1f" text-anchor="middle" '
                'font-family="Inter" font-size="%d" fill="%s">%s</text></svg>' % (width, height, (line * 0.72 if line else 2 * size) * scale, size * scale, level, inside),
                width, height, bool(line))


def has_inter():
    found = subprocess.run(["fc-match", "-f", "%{family}|%{style}", "Inter:weight=50"], stdout=subprocess.PIPE, encoding="utf-8").stdout
    return found.startswith("Inter")


def spinner(scale):
    """One turn: an arc whose tail fades away, a round head. By distance and angle for each pixel, so without a seam."""
    side = 2 * math.ceil((SPIN_RADIUS + SPIN_LINE / 2 + 1) * scale)
    middle, radius, half, arc = side / 2, SPIN_RADIUS * scale, SPIN_LINE * scale / 2, math.radians(SPIN_ARC)
    frames = []
    for n in range(SPIN_FRAMES):
        head = 2 * math.pi * n / SPIN_FRAMES - math.pi / 2
        hx, hy = middle + radius * math.cos(head), middle + radius * math.sin(head)
        frame = Picture(side, side)
        for y in range(side):
            for x in range(side):
                dx, dy = x + .5 - middle, y + .5 - middle
                line = min(1, max(0, half + .5 - abs(math.hypot(dx, dy) - radius)))
                behind = (head - math.atan2(dy, dx)) % (2 * math.pi)
                light = line * (1 - behind / arc) ** 1.4 if behind < arc else 0
                light = max(light, min(1, max(0, half + .5 - math.hypot(x + .5 - hx, y + .5 - hy))))
                frame.data[3 * (y * side + x):3 * (y * side + x) + 3] = bytes([round(.95 * 255 * light)]) * 3
        frames.append(frame)
    return frames


def loader(picture):
    """For uniLoader: "KITEPIC1", the screen's width and height, where the part that is not black is and its size, the length of
    what follows, a checksum of it (start-picture.c). Then for each byte its difference from what the bytes left, above
    and left above let one expect (all blue ones, all green ones, all red ones), packed as one LZ4 block."""
    import lz4.block                                    # python3-lz4
    left, top, right, bottom = picture.ink()
    part = picture.cut(left, top, right, bottom)
    out = bytearray()
    for colour in (2, 1, 0):
        plane, before = part.data[colour::3], bytes(part.width)
        for y in range(part.height):
            line = plane[y * part.width:(y + 1) * part.width]
            expect = [0] + [line[x - 1] + before[x] - before[x - 1] for x in range(1, part.width)]
            expect[0] = before[0]
            out += bytes((v - e) & 255 for v, e in zip(line, expect))
            before = line
    packed = lz4.block.compress(bytes(out), mode="high_compression", compression=12, store_size=False)
    return struct.pack("<8s8I", b"KITEPIC1", picture.width, picture.height, left, top, part.width, part.height,
                       len(packed), zlib.crc32(packed)) + packed


def main(args):
    if len(args) != 3:
        print(__doc__)
        return 2
    width, height = (int(n) for n in args[0].split("x"))
    scale, folder = int(args[1]), args[2]
    if not has_inter():
        raise SystemExit("start screen: the font Inter is not installed (fonts-inter)")
    os.makedirs(folder, exist_ok=True)
    down = (height - 740 * scale) // 2
    still = Picture(width, height)

    def middle(part, top):
        still.put(part, round((width - part.width) / 2), top)
        return top + part.height
    with open(os.path.join(HERE, "kite.svg"), encoding="utf-8") as f:
        # a width by which the kite's folds, at eighths of its own, fall between two pixels
        wide = 64 * round(KITE_WIDTH * scale / 64)
        bottom = middle(draw(f.read(), wide, wide * 560 // 512), down + KITE_TOP * scale)
    bottom = middle(text([("Kite", 300), ("OS", 600)], NAME_SIZE, scale), bottom + NAME_GAP * scale)

    ring = spinner(scale)
    side = ring[0].width
    spin = ((width - side) // 2, down + SPIN_Y * scale - side // 2)
    name = "%dx%d" % (width, height)
    with open(os.path.join(folder, "boot-%s.cover" % name), "wb") as f:
        f.write(struct.pack("<8s8I", b"KITECOV1", width, height, *spin, side, side, len(ring), SPIN_MS))
        f.write(still.bgrx())
        for frame in ring:
            f.write(frame.bgrx())

    top, wide, high = bottom + WORDS_GAP * scale, WORDS_WIDTH * scale, 2 * WORDS_LINE * scale
    if top + high > spin[1]:
        raise SystemExit("start screen: no room for words between the name and the spinner")
    with open(os.path.join(folder, "words-%s.words" % name), "wb") as f:
        f.write(struct.pack("<8s7I", b"KITEWRD1", width, height, (width - wide) // 2, top, wide, high, len(WORDS)))
        f.write(b"".join(struct.pack("<16s", key.encode()) for key in WORDS))
        for key, words in WORDS.items():
            box = Picture(wide, high)
            for n, line in enumerate(words.split("\n")):
                part = text([(line, 400)], WORDS_SIZE, scale, WORDS_GREY, WORDS_LINE)
                if part.width > wide:
                    raise SystemExit("start screen: too long for a line: %s" % line)
                box.put(part, (wide - part.width) // 2, n * WORDS_LINE * scale)
            f.write(box.data[0::3])
    try:
        small = loader(still)
        with open(os.path.join(folder, "loader.bin"), "wb") as f:
            f.write(small)
    except ImportError:                                 # kernel/make-boot.sh misses the file then
        print("start screen: no python3-lz4, nothing for the boot loader")
    look = Picture(width, height, bytearray(still.data))
    look.put(ring[3], *spin)
    look.png(os.path.join(folder, "start.png"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
