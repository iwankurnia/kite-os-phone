"""Subtitles that are pictures, for Video: of DVDs (VobSub), Blu-rays (PGS) and television (DVB).

Decoders of our own, without GTK and GStreamer (tests/shell/test_apps_picsub.py). GStreamer has elements for them
(dvdspu, dvbsuboverlay), but these paint into the frames of the film, which then all come out of the graphics chip and
through the processor. What comes out here is drawn over the film by the window, and only when it changes.

    Dvd(palette, size), Pgs(), Dvb()        .feed(data, pts, duration) -> [Step]; .reset() after a jump
    Step(start, end, picture)               from START (ns) this is on, to END or the next step; picture None: nothing
    Picture                                 its canvas and its parts: one byte a pixel, and the colours
    Words                                   the same for subtitles that are words, which go the same way (subwords.py)
    Timeline                                the steps that are known: what is on at a moment, and until when
    place(picture, film, area, bottom)      where its parts go in the window

Files are not to be trusted: every size is checked against what is there and against the limits below, a run of pixels
ends with its line, and what does not make sense is left out. Nothing here raises for damaged data.
"""
import bisect
import re
import struct

SECOND = 1000000000
SIDE, PIXELS = 4096, 4096 * 2304        # the largest canvas, and the most pixels of a part (one byte each)
OBJECTS = 64                            # of one epoch (Blu-ray), regions and objects of a page (television)
STORED = 16 << 20                       # bytes of packed objects that are kept
PARTS = 16                              # of one picture
TOUCH = SECOND // 4                     # words that go no further into the next ones end where those begin
LOW, HIGH = 6, 3                        # lines of words that are on together, at the foot and at the top
SEQUENCES = 512                         # changes in one subtitle of a DVD, or pictures in one packet
WORK, STRINGS = 64 << 20, 192 << 10     # pixels handled for one packet; bytes of television's packing
KEPT, KEPT_BYTES = 4096, 64 << 20       # steps ahead, and the memory for them
GAP = 0.08                              # of the canvas' height: lines so far apart are parts of their own
DVD_WIDTHS, DVD_HEIGHTS = (720, 704, 544, 480, 352), (576, 480, 288, 240)
CLEAR = 255                             # the colour of pixels a line does not have (see-through with Blu-rays)
_ONE = [bytes((n,)) for n in range(256)]
_HIGH, _LOW = bytes(n >> 4 for n in range(256)), bytes(n & 15 for n in range(256))


class Step:
    """SURE: False when some of it was sent before the place the reading began at."""
    __slots__ = ("start", "end", "picture", "sure")

    def __init__(self, start, picture, end=None, sure=True):
        self.start, self.picture, self.end, self.sure = start, picture, end, sure

    def __repr__(self):
        return "Step(%.3f, %s, %s)" % (self.start / SECOND, self.picture, self.end and round(self.end / SECOND, 3))


class Part:
    """A rectangle of the canvas: PIXELS, a byte for each, and COLOURS (colours())."""
    __slots__ = ("x", "y", "width", "height", "pixels", "colours", "drawn")

    def __init__(self, x, y, width, height, pixels, colours):
        self.x, self.y, self.width, self.height, self.pixels, self.colours = x, y, width, height, pixels, colours
        self.drawn = None

    def argb(self):
        """As cairo's ARGB32 has them (this computer's order, colours times alpha)."""
        if self.drawn is None:
            out = bytearray(len(self.pixels) * 4)
            for place, table in enumerate(self.colours[:4]):
                out[place::4] = self.pixels.translate(table)
            self.drawn = out
        return self.drawn

    def __repr__(self):
        return "%dx%d at %d,%d" % (self.width, self.height, self.x, self.y)


class Picture:
    """CANVAS: (width, height) the places count in, None when the file does not say. FILLS: the canvas is the film's
    own picture, however that is shaped (television)."""
    __slots__ = ("canvas", "parts", "fills")

    def __init__(self, canvas, parts, fills=False):
        self.canvas, self.parts, self.fills = canvas, parts, fills

    def ready(self):
        """Made ready to be drawn, before its time and not on the main loop."""
        for part in self.parts:
            part.argb()

    def __repr__(self):
        return "Picture(%s, %s)" % (self.canvas, self.parts)


class Words:
    """Words that are on: LOW at the foot, HIGH at the top (signs, what was asked to stand there); a line each, with Pango's
    markup if it is any."""
    __slots__ = ("low", "high", "piece")
    parts = ()

    def __init__(self, text, top=False, piece=False):
        """PIECE: so short, with a place of its own, that it may be a letter or a syllable of a line that is animated."""
        text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", "", text)
        self.piece = piece
        self.low, self.high = ((), (text,)) if top else ((text,), ())

    @classmethod
    def together(cls, all_of_them):
        """What is on at the same time, in the order it began. The same line twice (a shadow that is a line of its own) is
        there once; of too much, what began last."""
        one = cls("")
        one.low = tuple(dict.fromkeys(line for words in all_of_them for line in words.low))[-LOW:]
        one.high = tuple(dict.fromkeys(line for words in all_of_them for line in words.high))[-HIGH:]
        return one

    @property
    def text(self):
        return "\n".join(self.low)

    def ready(self):
        pass

    def __eq__(self, other):
        return isinstance(other, Words) and (self.low, self.high) == (other.low, other.high)

    def __hash__(self):
        return hash((self.low, self.high))

    def __repr__(self):
        return "Words(%r%s)" % (self.text, ", %r" % (self.high,) if self.high else "")


# --------------------------------------------------------------- colours --
def rgb(y, cr, cb, hd=False):
    """RGB of a colour in the narrow range of films (black 16, white 235), BT.709 for HD, BT.601 otherwise."""
    y, cr, cb = 1.16438 * (y - 16), cr - 128, cb - 128
    r, g, b = ((y + 1.79274 * cr, y - 0.21325 * cb - 0.53291 * cr, y + 2.11240 * cb) if hd else
               (y + 1.59603 * cr, y - 0.39176 * cb - 0.81297 * cr, y + 2.01723 * cb))
    return tuple(max(0, min(255, round(v))) for v in (r, g, b))


def colours(entries):
    """ENTRIES: {number: (r, g, b, alpha)}; what is not in it is see-through. Tables for blue, green, red and alpha
    (the colours times alpha), and one that says 1 for what can be seen."""
    tables = [bytearray(256) for _ in range(5)]
    for number, (r, g, b, a) in entries.items():
        for table, value in zip(tables, (b * a // 255, g * a // 255, r * a // 255, a, a > 0)):
            table[number] = value
    return tuple(bytes(t) for t in tables)


def parts_of(x, y, width, height, pixels, tables, canvas_height):
    """The parts that can be seen of one rectangle: without the see-through edges, and lines that are far apart
    each for itself (a DVD has the sign at the top and the words at the bottom in one rectangle)."""
    seen = pixels.translate(tables[4])
    bands, last, gap = [], None, max(8, int(canvas_height * GAP))
    for line in range(height):
        left = seen.find(1, line * width, (line + 1) * width)
        if left < 0:
            continue
        right = seen.rfind(1, line * width, (line + 1) * width) - line * width
        left -= line * width
        if last is None or line - last > gap:
            bands.append([left, line, right, line])
        else:
            band = bands[-1]
            band[0], band[2], band[3] = min(band[0], left), max(band[2], right), line
        last = line
    out = []
    for left, top, right, bottom in bands[:PARTS]:
        wide = right - left + 1
        cut = pixels[top * width:(bottom + 1) * width] if wide == width else b"".join(
            [pixels[line * width + left:line * width + right + 1] for line in range(top, bottom + 1)])
        out.append(Part(x + left, y + top, wide, bottom - top + 1, bytes(cut), tables))
    return out


def fits(width, height):
    return 0 < width <= SIDE and 0 < height <= SIDE and width * height <= PIXELS


# ---------------------------------------------------------- DVD (VobSub) --
def guessed(shades, alphas):
    """Colours when the palette is not known (it is in another file of the disc): black, grey and white in the order
    of the four kinds of pixels, the see-through ones left out. As ffmpeg, and so mpv and VLC, do it."""
    used = list(dict.fromkeys(shade for shade, alpha in zip(shades, alphas) if alpha))
    levels = {1: (255,), 2: (0, 255), 3: (0, 128, 255), 4: (0, 85, 170, 255)}.get(len(used), ())
    return dict(zip(used, levels))


def dvd_pixels(data, starts, width, height):
    """The pixels of a DVD's subtitle: runs of one to four half bytes, the even and the odd lines each for itself."""
    lines = [b""] * height
    for field, at in enumerate(starts):
        part = data[at:] if 0 <= at < len(data) else b""
        half = bytearray(len(part) * 2 + 4)             # four more: a code at the very end
        half[0:len(part) * 2:2], half[1:len(part) * 2:2] = part.translate(_HIGH), part.translate(_LOW)
        i, end = 0, len(part) * 2
        for line in range(field, height, 2):
            runs, have = [], 0
            while have < width and i < end:
                code = half[i]
                i += 1
                if code < 4:
                    code = code << 4 | half[i]
                    i += 1
                    if code < 16:
                        code = code << 4 | half[i]
                        i += 1
                        if code < 64:
                            code = code << 4 | half[i]
                            i += 1
                            if code < 4:                # to the end of the line
                                code |= width << 2
                run = min(code >> 2, width - have)
                runs.append(_ONE[code & 3] * run)
                have += run
            i += i & 1
            lines[line] = b"".join(runs).ljust(width, b"\0")
    return b"".join(lines)


def vobsub_head(text):
    """(size, palette) that an .idx names; its head is in a Matroska film with such subtitles too. None, None."""
    size = re.search(r"^\s*size:\s*(\d{1,5})\s*x\s*(\d{1,5})", text, re.MULTILINE | re.IGNORECASE)
    size = (int(size.group(1)), int(size.group(2))) if size else None
    line = re.search(r"^\s*palette:(.*)$", text, re.MULTILINE | re.IGNORECASE)
    entries = re.findall(r"[0-9a-fA-F]{6}", line.group(1)) if line else []
    palette = [tuple(bytes.fromhex(entry)) for entry in entries[:16]] if len(entries) >= 16 else None
    return size if size and fits(*size) else None, palette


class Dvd:
    """PALETTE: 16 (r, g, b), None when it is not known. SIZE: the canvas, None likewise."""

    def __init__(self, palette=None, size=None):
        self.palette, self.size = palette, size
        self.reset()

    def reset(self):
        self.held, self.since, self.parts = b"", None, {}

    def feed(self, data, pts, duration=None):
        """A subtitle may come in several pieces, the later ones without a time."""
        if not self.held or (pts is not None and pts != self.since):
            self.held, self.since = b"", pts
        self.held += data
        if len(self.held) < 4 or self.since is None:
            if self.since is None or len(self.held) < 2:
                self.held = b""
            return []
        size, control = struct.unpack_from(">HH", self.held)
        if size < 4 or control >= size:
            self.held = b""
            return []
        if len(self.held) < size:
            return []
        whole, self.held = self.held[:size], b""
        return self._steps(whole, control, self.since, duration)

    def _steps(self, data, at, pts, duration):
        steps, shades, alphas, area, starts = [], [0, 1, 2, 3], [0, 0, 0, 0], None, None
        shown, pixels, work = False, None, 0
        for _ in range(SEQUENCES):
            if at + 4 > len(data):
                break
            wait, after = struct.unpack_from(">HH", data, at)
            when, i = pts + wait * 1024 * SECOND // 90000, at + 4
            begins = ends = changed = False
            while i < len(data):
                command = data[i]
                i += 1
                size = {3: 2, 4: 2, 5: 6, 6: 4}.get(command, 0)
                part = data[i:i + size]
                i += size
                if command == 0xff or len(part) < size:
                    break
                if command in (0, 1):
                    begins = True
                elif command == 2:
                    ends = True
                elif command in (3, 4):
                    four, changed = [part[1] & 15, part[1] >> 4, part[0] & 15, part[0] >> 4], True
                    if command == 3:
                        shades = four
                    else:
                        alphas = four
                elif command == 5:
                    area, pixels, changed = (part[0] << 4 | part[1] >> 4, part[3] << 4 | part[4] >> 4,
                                             (part[1] & 15) << 8 | part[2], (part[4] & 15) << 8 | part[5]), None, True
                elif command == 6:
                    starts, pixels, changed = struct.unpack(">HH", part), None, True
                elif command == 7 and i + 2 <= len(data):   # other colours in the middle of a line: not done
                    i += max(2, struct.unpack_from(">H", data, i)[0])
                else:
                    break
            if ends:
                if shown:
                    steps.append(Step(when, None))
                shown = False
            elif begins or (shown and changed):
                width, height = (area[2] - area[0] + 1, area[3] - area[1] + 1) if area else (0, 0)
                if starts and fits(width, height):
                    if pixels is None:
                        work += width * height
                        if work > WORK:
                            break
                        pixels, self.parts = dvd_pixels(data, starts, width, height), {}
                    shown = True
                    steps.append(Step(when, self._picture(area, width, height, pixels, shades, alphas)))
            if after <= at:
                break
            at = after
        if shown and duration and pts + duration > steps[-1].start:
            steps[-1].end = pts + duration
        return steps

    def _picture(self, area, width, height, pixels, shades, alphas):
        if self.palette:
            colour = [self.palette[shade] for shade in shades]
        else:
            levels = guessed(shades, alphas)
            colour = [(levels.get(shade, 0),) * 3 for shade in shades]
        tables = colours({n: colour[n] + (alphas[n] * 17,) for n in range(4)})
        canvas = self.size
        if canvas and (area[2] >= canvas[0] or area[3] >= canvas[1]):
            canvas = None
        if tables[4] not in self.parts:                 # (a fade: the same pixels in other colours)
            self.parts[tables[4]] = parts_of(area[0], area[1], width, height, pixels, tables, canvas[1] if canvas else 576)
        parts = [Part(p.x, p.y, p.width, p.height, p.pixels, tables) for p in self.parts[tables[4]]]
        return Picture(canvas, parts) if parts else None

    @staticmethod
    def learn(_older):
        return []                           # each subtitle is whole in itself


# --------------------------------------------------------- Blu-ray (PGS) --
def pgs_pixels(data, width, height):
    lines, runs, have, i, end = [], [], 0, 0, len(data)
    while i < end and len(lines) < height:
        nil = data.find(0, i)
        if nil != i:                                    # pixels as they are, up to the next code
            nil = end if nil < 0 else nil
            if have < width:
                runs.append(data[i:min(nil, i + width - have)])
                have += nil - i
            i = nil
            continue
        if i + 1 >= end:
            break
        code = data[i + 1]
        i += 2
        if not code:                                    # the line's end
            lines.append(b"".join(runs).ljust(width, _ONE[CLEAR]))
            runs, have = [], 0
            continue
        run = code & 63
        if code & 64:
            run = run << 8 | (data[i] if i < end else 0)
            i += 1
        colour = 0
        if code & 128:
            colour = data[i] if i < end else 0
            i += 1
        if have < width:
            runs.append(_ONE[colour] * min(run, width - have))
            have += run
    if runs and len(lines) < height:
        lines.append(b"".join(runs).ljust(width, _ONE[CLEAR]))
    lines.append(_ONE[CLEAR] * (width * (height - len(lines))))
    return b"".join(lines)


class _Object:
    __slots__ = ("width", "height", "data", "whole", "pixels")

    def __init__(self, width, height):
        self.width, self.height, self.data, self.whole, self.pixels = width, height, bytearray(), False, None

    def decoded(self):
        if self.pixels is None and self.whole:
            self.pixels = pgs_pixels(bytes(self.data), self.width, self.height)
        return self.pixels


class Pgs:
    """A picture is a composition of up to two objects; objects and palettes stay for the pictures after it, until an
    epoch begins or everything is sent again (an acquisition point)."""

    def __init__(self):
        self.quiet = False                  # only what later pictures need: nothing is drawn
        self.reset()

    def reset(self):
        self.objects, self.palettes, self.stored = {}, {}, 0
        self.open = None                    # the composition that is being told: (pts, canvas, palette, [objects])
        self.growing = None                 # the object that is
        self.lacking = []                   # compositions that needed what was sent before the jump
        self.work = 0

    def feed(self, data, pts, _duration=None):
        steps, i, self.work = [], 0, 0
        while i + 3 <= len(data) and len(steps) < SEQUENCES:
            kind, size = data[i], data[i + 1] << 8 | data[i + 2]
            body = data[i + 3:i + 3 + size]
            i += 3 + size
            if len(body) < size:
                break
            if kind == 0x16:
                steps += self._finish()
                self._composition(body, pts)
            elif kind == 0x14:
                self._palette(body)
            elif kind == 0x15:
                self._object(body)
            elif kind == 0x80:
                steps += self._finish()
        return steps

    def _composition(self, body, pts):
        if len(body) < 11 or pts is None:
            return
        width, height, _rate, _number, state, _update, palette, count = struct.unpack_from(">HHBHBBBB", body)
        if state & 0xc0:
            self.objects, self.palettes, self.stored, self.growing = {}, {}, 0, None
        placed, i = [], 11
        for _ in range(count):
            if i + 8 > len(body):
                break
            number, _window, flags, x, y = struct.unpack_from(">HBBHH", body, i)
            i += 8
            crop = None
            if flags & 0x80:
                if i + 8 > len(body):
                    break
                crop = struct.unpack_from(">HHHH", body, i)
                i += 8
            if len(placed) < PARTS:
                placed.append((number, x, y, crop))
        self.open = (pts, (width, height), palette, placed) if fits(width, height) else (pts, None, 0, [])

    def _palette(self, body):
        if len(body) < 2:
            return
        table = self.palettes.setdefault(body[0], {})
        for i in range(2, len(body) - 4, 5):
            table[body[i]] = (body[i + 1], body[i + 2], body[i + 3], body[i + 4])

    def _object(self, body):
        if len(body) < 4:
            return
        number, flags = body[0] << 8 | body[1], body[3]
        if flags & 0x80:
            self.growing = None
            if len(body) < 11:
                return
            width, height = struct.unpack_from(">HH", body, 7)
            old = self.objects.pop(number, None)
            if old is not None:
                self.stored -= len(old.data)
            if not fits(width, height) or len(self.objects) >= OBJECTS:
                return
            self.objects[number] = _Object(width, height)
            self.growing, data = number, body[11:]
        else:
            data = body[4:]
        thing = self.objects.get(number) if self.growing == number else None
        if thing is None or self.stored + len(data) > STORED:
            return
        thing.data += data
        self.stored += len(data)
        if flags & 0x40:
            thing.whole, self.growing = True, None

    def _finish(self):
        told, self.open = self.open, None
        if told is None:
            return []
        sure = all(number in self.objects and self.objects[number].whole for number, *_ in told[3]) \
            and (not told[3] or told[2] in self.palettes)
        if not sure:
            self.lacking = self.lacking[-31:] + [told]
        return [] if self.quiet else [self._step(told, sure)]

    def _step(self, told, sure=True):
        pts, canvas, palette, placed = told
        if not placed or not canvas:
            return Step(pts, None)
        hd = canvas[1] > 576
        tables = colours({n: rgb(y, cr, cb, hd) + (a,) for n, (y, cr, cb, a) in self.palettes.get(palette, {}).items()})
        parts, wanted = [], {number for number, *_ in placed}
        for number, thing in self.objects.items():
            if number not in wanted:
                thing.pixels = None                     # packed again: only what is on is kept unpacked
        for number, x, y, crop in placed:
            thing = self.objects.get(number)
            self.work += thing.width * thing.height if thing is not None else 0
            pixels = thing.decoded() if thing is not None and self.work <= WORK else None
            if pixels is None:
                continue
            width, height = thing.width, thing.height
            if crop is not None:
                left, top = min(crop[0], width), min(crop[1], height)
                wide, high = min(crop[2], width - left), min(crop[3], height - top)
                if not wide or not high:
                    continue
                pixels = b"".join([pixels[line * width + left:line * width + left + wide] for line in range(top, top + high)])
                width, height = wide, high
            parts += parts_of(x, y, width, height, pixels, tables, canvas[1])
        return Step(pts, Picture(canvas, parts[:PARTS]) if parts else None, sure=sure)

    def learn(self, older):
        """OLDER, a decoder that has read what came before the jump: what is missing here is taken from it.
        -> the steps that could not be drawn until now."""
        lacking, self.lacking, self.work = self.lacking, [], 0
        for number, thing in older.objects.items():
            if number not in self.objects and self.stored + len(thing.data) <= STORED:
                self.objects[number] = thing
                self.stored += len(thing.data)
        for number, table in older.palettes.items():
            self.palettes[number] = {**table, **self.palettes.get(number, {})}
        return [self._step(told) for told in lacking]


# ------------------------------------------------------ television (DVB) --
def _default_colours(depth):
    """The colours of EN 300 743 for a depth of 2, 4 or 8 bits, when a page names none."""
    table = {}
    if depth == 2:
        return {1: (255, 255, 255, 255), 2: (0, 0, 0, 255), 3: (127, 127, 127, 255)}
    if depth == 4:
        for n in range(1, 16):
            level = 255 if n < 8 else 127
            table[n] = tuple(level if n & bit else 0 for bit in (1, 2, 4)) + (255,)
        return table
    for n in range(1, 256):
        if n < 8:
            table[n] = tuple(255 if n & bit else 0 for bit in (1, 2, 4)) + (63,)
            continue
        low, high, base, alpha = {0x00: (85, 170, 0, 255), 0x08: (85, 170, 0, 127),
                                  0x80: (43, 85, 127, 255), 0x88: (43, 85, 0, 255)}[n & 0x88]
        table[n] = tuple(base + (low if n & bit else 0) + (high if n & bit << 4 else 0) for bit in (1, 2, 4)) + (alpha,)
    return table


class _Region:
    __slots__ = ("width", "height", "depth", "clut", "pixels", "placed")

    def __init__(self, width, height, depth, fill):
        self.width, self.height, self.depth, self.clut, self.placed = width, height, depth, 0, []
        self.pixels = bytearray(_ONE[fill] * (width * height))


class Dvb:
    """A page is made of regions, into which objects are written; regions stay as they are until something is written
    over them. A picture ends after the page's time-out."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.regions, self.cluts, self.page, self.others = {}, {}, None, set()
        self.canvas, self.corner, self.told, self.drawn, self.work = (720, 576), (0, 0), None, 0, 0
        self.where = None                               # {object: [(region, x, y)]}, made when it is asked for

    def feed(self, data, pts, _duration=None):
        steps, i = [], 2 if data[:1] == b"\x20" else 0
        self.drawn = self.work = 0
        while i + 6 <= len(data) and data[i] == 0x0f and len(steps) < SEQUENCES:
            kind, page, size = struct.unpack_from(">BHH", data, i + 1)
            body = data[i + 6:i + 6 + size]
            i += 6 + size
            if len(body) < size:
                break
            if kind == 0x10:                            # one stream may carry the pages of several languages
                self.page = page if self.page is None else self.page
                if page != self.page:
                    self.others.add(page)
            if page in self.others:
                continue
            if kind == 0x10:
                steps += self._finish()
                self._composition(body, pts)
            elif kind == 0x11:
                self._region(body)
            elif kind == 0x12:
                self._clut(body)
            elif kind == 0x13:
                self._object(body)
            elif kind == 0x14:
                self._display(body)
            elif kind == 0x80:
                steps += self._finish()
        return steps + self._finish()

    def _display(self, body):
        if len(body) < 5:
            return
        width, height = struct.unpack_from(">HH", body, 1)
        if fits(width + 1, height + 1):
            self.canvas, self.corner = (width + 1, height + 1), (0, 0)
            if body[0] & 8 and len(body) >= 13:
                left, _right, top, _bottom = struct.unpack_from(">HHHH", body, 5)
                self.corner = (left, top)

    def _composition(self, body, pts):
        if len(body) < 2 or pts is None:
            return
        if body[1] >> 2 & 3:                            # everything is sent again
            self.regions, self.cluts, self.where = {}, {}, None
        self.told = (pts, body[0], [struct.unpack_from(">BxHH", body, i) for i in range(2, len(body) - 5, 6)][:OBJECTS])

    def _region(self, body):
        if len(body) < 10:
            return
        number, flags, width, height, depth, clut, fill8, fill4 = struct.unpack_from(">BBHHBBBB", body)
        depth = {1: 2, 2: 4, 3: 8}.get(depth >> 2 & 7)
        others = sum(len(r.pixels) for n, r in self.regions.items() if n != number)
        if not fits(width, height) or depth is None or others + width * height > PIXELS or len(self.regions) > OBJECTS:
            return
        fill = {2: fill4 >> 2 & 3, 4: fill4 >> 4, 8: fill8}[depth]
        region = self.regions.get(number)
        if region is None or flags & 8 or (region.width, region.height, region.depth) != (width, height, depth):
            region = self.regions[number] = _Region(width, height, depth, fill if flags & 8 else 0)
        region.clut, region.placed, i, self.where = clut, [], 10, None
        while i + 6 <= len(body) and len(region.placed) < OBJECTS:
            thing, x, y = struct.unpack_from(">HHH", body, i)
            region.placed.append((thing, x & 0xfff, y & 0xfff))
            i += 8 if x >> 14 in (1, 2) else 6

    def _clut(self, body):
        if len(body) < 2:
            return
        table, i = self.cluts.setdefault(body[0], {2: {}, 4: {}, 8: {}}), 2
        while i + 4 <= len(body):
            number, flags = body[i], body[i + 1]
            if flags & 1:
                if i + 6 > len(body):
                    break
                y, cr, cb, clear = body[i + 2:i + 6]
                i += 6
            else:
                word = body[i + 2] << 8 | body[i + 3]
                y, cr, cb, clear = word >> 8 & 0xfc, word >> 2 & 0xf0, word << 2 & 0xf0, (word & 3) * 85
                i += 4
            colour = rgb(y, cr, cb) + (255 - clear if y else 0,)
            for bit, depth in ((0x80, 2), (0x40, 4), (0x20, 8)):
                if flags & bit:
                    table[depth][number] = colour

    def _object(self, body):
        if len(body) < 7 or body[2] >> 2 & 3:           # (letters by their number, and packed otherwise: not done)
            return
        number, top, bottom = body[0] << 8 | body[1], body[3] << 8 | body[4], body[5] << 8 | body[6]
        fields = body[7:7 + top], body[7 + top:7 + top + bottom] or body[7:7 + top]
        if self.where is None:
            self.where = {}
            for region in self.regions.values():
                for thing, x, y in region.placed:
                    self.where.setdefault(thing, []).append((region, x, y))
        for region, x, y in self.where.get(number, ()):
            self.drawn += max(64, len(body))
            if self.drawn > STRINGS:
                break
            for field, data in enumerate(fields):
                self._write(region, x, y + field, data)

    @staticmethod
    def _write(region, left, y, data):
        """One field of an object: strings of 2, 4 or 8 bits a pixel into every other line of the region."""
        x, i, maps = left, 0, {}
        while i < len(data) and y < region.height:
            kind = data[i]
            i += 1
            if kind == 0xf0:
                x, y = left, y + 2
            elif kind in (0x20, 0x21, 0x22):
                size = {0x20: 2, 0x21: 4, 0x22: 16}[kind]
                table = data[i:i + size]
                i += size
                maps[kind] = [n for b in table for n in (b >> 4, b & 15)] if kind == 0x20 else list(table)
            elif kind in (0x10, 0x11, 0x12):
                depth = {0x10: 2, 0x11: 4, 0x12: 8}[kind]
                runs, i = _strings(data, i, depth)
                table = None
                if depth < region.depth:
                    table = maps.get({(2, 4): 0x20, (2, 8): 0x21, (4, 8): 0x22}[depth, region.depth]) or (
                        [0, 7, 8, 15] if region.depth == 4 else [0, 0x77, 0x88, 0xff] if depth == 2 else [n * 17 for n in range(16)])
                    if len(table) < 1 << depth:
                        return
                for run, colour in runs:
                    wide = min(run, region.width - x)
                    if wide > 0:
                        at = y * region.width + x
                        region.pixels[at:at + wide] = _ONE[(table[colour] if table else colour) & (1 << region.depth) - 1] * wide
                    x += run
            else:
                return

    def _finish(self):
        told, self.told = self.told, None
        if told is None:
            return []
        pts, seconds, placed = told
        parts, sure = [], all(number in self.regions for number, _x, _y in placed)
        for number, x, y in placed:
            region = self.regions.get(number)
            if region is None or self.work > WORK:
                continue
            self.work += len(region.pixels)
            own = self.cluts.get(region.clut, {}).get(region.depth)
            tables = colours({**_default_colours(region.depth), **(own or {})})
            parts += parts_of(x + self.corner[0], y + self.corner[1], region.width, region.height, bytes(region.pixels),
                              tables, self.canvas[1])
        return [Step(pts, Picture(self.canvas, parts[:PARTS], True) if parts else None, pts + max(1, seconds) * SECOND, sure)]

    def learn(self, older):
        """As Pgs.learn: the regions that were made before the jump, for what is written into them later."""
        self.regions, self.where = {**older.regions, **self.regions}, None
        self.cluts = {**older.cluts, **self.cluts}
        return []


def _strings(data, i, depth):
    """([(run, colour)], where it ends) of a pixel string: EN 300 743, 7.2.5.2."""
    runs = []
    if depth == 8:
        while i < len(data):
            colour = data[i]
            i += 1
            if colour:
                runs.append((1, colour))
                continue
            code = data[i] if i < len(data) else 0
            i += 1
            if not code:
                break
            if code & 128:
                runs.append((code & 127, data[i] if i < len(data) else 0))
                i += 1
            else:
                runs.append((code, 0))
        return runs, min(i, len(data))
    end, at = len(data) * 8, i * 8

    def take(bits):
        nonlocal at
        value = 0
        for _ in range(bits):
            value = value << 1 | (data[at >> 3] >> 7 - (at & 7) & 1 if at < end else 0)
            at += 1
        return value
    while at < end:
        colour = take(depth)
        if colour:
            runs.append((1, colour))
        elif depth == 2:
            if take(1):
                runs.append((take(3) + 3, take(2)))
            elif take(1):
                runs.append((1, 0))
            else:
                more = take(2)
                if not more:
                    break
                runs.append((2, 0) if more == 1 else (take(4) + 12, take(2)) if more == 2 else (take(8) + 29, take(2)))
        elif not take(1):
            run = take(3)
            if not run:
                break
            runs.append((run + 2, 0))
        elif not take(1):
            runs.append((take(2) + 4, take(4)))
        else:
            more = take(2)
            runs.append((more + 1, 0) if more < 2 else (take(4) + 9, take(4)) if more == 2 else (take(8) + 25, take(4)))
    return runs, min((at + 7) >> 3, len(data))


# ------------------------------------------------------------------ time --
class Timeline:
    """The steps that are known, in their order. KEPT: how many at most. A picture is on until the next one or its own
    end; words until their own end, whatever begins meanwhile."""

    def __init__(self, kept=KEPT):
        self.kept = kept
        self.clear()

    def clear(self):
        self.steps, self.starts, self.size = [], [], 0
        self.longest = 0                                # ns: how long the longest of the words are on

    @staticmethod
    def _bytes(step):
        return sum(5 * len(part.pixels) for part in step.picture.parts) if step.picture else 0     # (ready to be drawn or not)

    def add(self, steps):
        """False: there is no room for all of them."""
        for step in steps:
            if len(self.steps) >= self.kept or self.size + self._bytes(step) > KEPT_BYTES:
                return False
            at = bisect.bisect_left(self.starts, step.start)
            if isinstance(step.picture, Words):
                end = bisect.bisect_right(self.starts, step.start)
                if any(s.picture == step.picture and s.end == step.end for s in self.steps[max(at, end - 32):end]):
                    continue                            # told again
                self.longest = max(self.longest, step.end - step.start)
                self.starts.insert(end, step.start)
                self.steps.insert(end, step)
                continue
            if at < len(self.starts) and self.starts[at] == step.start:     # told again, better
                self.size -= self._bytes(self.steps[at])
                self.steps[at] = step
            else:
                self.starts.insert(at, step.start)
                self.steps.insert(at, step)
            self.size += self._bytes(step)
        return True

    def after(self, now):
        """How many steps come after NOW."""
        return len(self.starts) - bisect.bisect_right(self.starts, now)

    def next(self, now, count):
        """The first COUNT steps after NOW."""
        i = bisect.bisect_right(self.starts, now)
        return self.steps[i:i + count]

    def at(self, now):
        """(the step that is on or None, the step after it or None, when something changes or None)"""
        i = bisect.bisect_right(self.starts, now)
        after = self.steps[i] if i < len(self.steps) else None
        step = self.steps[i - 1] if i else None
        change = after.start if after else None
        if step is not None and isinstance(step.picture, Words):
            on = self._apart([s for s in self.steps[self._first(now):i] if s.end > now])
            if any(s.picture.piece for s in on) and self._pieces(i, now):
                on = [s for s in on if not s.picture.piece]
            if not on:
                return None, after, change
            ends = min(s.end for s in on)
            return (Step(on[-1].start, Words.together([s.picture for s in on]), ends), after,
                    ends if change is None else min(change, ends))
        if step is not None and step.end is not None:
            if step.end <= now:
                step = None
            elif change is None or step.end < change:
                change = step.end
        return (step if step is not None and step.picture else None), after, change

    @staticmethod
    def _apart(on):
        """Without the lines that only just touch the next one: files are often careless there, and two lines for a moment
        are a flash. A line around another, and two that are said together, stay."""
        last = {bool(s.picture.high): s for s in on}
        return [s for s in on for next_ in (last[bool(s.picture.high)],)
                if not (s.start < next_.start and s.end - next_.start < TOUCH and next_.end > s.end)]

    def _pieces(self, i, now):
        """Is a line put together from letters or syllables around NOW (step I)? It would be a column of them."""
        near = [s.picture.text or "".join(s.picture.high) for s in self.steps[max(0, i - 24):i + 24]
                if isinstance(s.picture, Words) and s.picture.piece and abs(s.start - now) < 3 * SECOND]
        return len(near) >= 5 or sum(len(text) <= 2 for text in near) >= 3

    def _first(self, now):
        """The number of the first step that can still be on."""
        return bisect.bisect_left(self.starts, now - self.longest) if self.longest else 0

    def knows(self, now):
        """Is it known what is on at NOW (also: nothing)?"""
        i = bisect.bisect_right(self.starts, now)
        return i > 0 and self.steps[i - 1].sure

    def forget(self, now):
        """What was over before NOW."""
        i = bisect.bisect_right(self.starts, now) - 1
        if i > 0:
            self.size -= sum(map(self._bytes, self.steps[:i]))
            still = [s for s in self.steps[:i] if s.end is not None and s.end > now] if self.longest else []     # (words only)
            self.steps[:i], self.starts[:i] = still, [s.start for s in still]


# ----------------------------------------------------------------- place --
def film_rect(film, area):
    """(x, y, width, height) of the film in an AREA (width, height), as the sinks put it: whole, in the middle.
    FILM: (width, height as stored, shape as shown) or None."""
    wide, high = area
    shape = film[2] if film else wide / max(1, high)
    if wide > high * shape:
        width, height = high * shape, high
    else:
        width, height = wide, wide / shape
    return (wide - width) / 2, (high - height) / 2, width, height


def canvas_rect(picture, film, area):
    """Where the whole canvas lies. The same shape as the film: on it. A canvas of 1920x1080 for a film that was stored
    without its black bars (1920x800): as wide as the film and higher, so that the letters are as large as they were
    made. Pixels of a DVD are not square: its canvas is 16:9 or 4:3."""
    x, y, width, height = film_rect(film, area)
    canvas = picture.canvas
    if canvas is None:                                  # the film's own, when it is a DVD's
        needs = [max(edges) for edges in zip(*((p.x + p.width, p.y + p.height) for p in picture.parts))]
        canvas = film[:2] if film and film[0] in DVD_WIDTHS and film[1] in DVD_HEIGHTS else (720, 480 if needs[1] <= 480 else 576)
        canvas = max(canvas[0], needs[0]), max(canvas[1], needs[1])
    if not picture.fills and film and tuple(canvas) != tuple(film[:2]) and height > 0:
        shape = canvas[0] / canvas[1]
        if canvas[0] in DVD_WIDTHS and canvas[1] in DVD_HEIGHTS:
            shape = 16 / 9 if film[2] > 1.5 else 4 / 3
        w, h = (width, width / shape) if shape <= width / height else (height * shape, height)
        x, y, width, height = x + (width - w) / 2, y + (height - h) / 2, w, h
    return x, y, width / canvas[0], height / canvas[1]


def place(picture, film, area, bottom=None):
    """[(x, y, width, height)] of the picture's parts in the AREA. BOTTOM: nothing below this line (the controls).
    What would lie outside (the canvas is higher than the film) or under the controls is moved, the
    lines in the lower half together, those in the upper half together."""
    x0, y0, sx, sy = canvas_rect(picture, film, area)
    rects = [[x0 + p.x * sx, y0 + p.y * sy, p.width * sx, p.height * sy] for p in picture.parts]
    edge = area[1] * 0.02
    floor = area[1] if bottom is None else min(bottom, area[1])
    for lower in (False, True):
        group = [r for r in rects if (r[1] + r[3] / 2 > area[1] / 2) == lower]
        if not group:
            continue
        top, end = min(r[1] for r in group), max(r[1] + r[3] for r in group)
        move = 0
        if end > area[1]:
            move = area[1] - edge - end
        elif top < 0:
            move = edge - top
        if end + move > floor:
            move = floor - end
        if top + move < 0:                              # too high for the room there is: its beginning
            move = -top
        for r in group:
            r[1] += move
    for r in rects:
        if r[2] <= area[0]:
            r[0] = max(0, min(r[0], area[0] - r[2]))
    return [tuple(r) for r in rects]
