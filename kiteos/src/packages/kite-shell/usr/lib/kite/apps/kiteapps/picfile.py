"""Files with subtitles that are pictures, for Video, read without GStreamer (which has no readers for them):

    is_picture(path)            .sup (Blu-ray), .idx with its .sub (VobSub); a .sub is one of them or plain text (MicroDVD)
    reader(path, stop)          the file's Sup or Vobsub, read once for all who ask
    tracks(path, stop)          [(language, number)], and which of them is meant to be first: one .idx has all languages
    PictureFile(path, number)   the pictures around the moment that is played, read ahead in small pieces
    disc(path)                  what the .IFO beside a DVD's .VOB says: colours and languages
    streams(path)               the numbers of the streams in a .vob, by samples

Slow (disk): not on the main loop. STOP(): asked again and again, true when nobody wants it any more. Damaged files: what can be read of them, and never an exception but OSError.
"""
import bisect
import functools
import os
import re
import stat
import struct
import sys
import threading

from kiteapps import picsub

SECOND = picsub.SECOND
TEXT = 16 << 20                 # bytes of an .idx that are read
PICTURE = 4 << 20               # bytes of a .sub in which one subtitle must end (other languages lie between)
WHOLE_SUB = 512 << 20           # a .sub without its .idx is read through once, up to here
SETS = 200000                   # pictures in a file
MISSES = 50                     # places in an .idx one after the other that have nothing: it is the wrong file
BLOCK = 256 << 10               # read at a time
AHEAD = 3                       # steps that are ready before their time
PACK = b"\0\0\1\xba"


class Stopped(Exception):
    """Nobody wants what was being read."""


class Window:
    """A file that is read from front to back, some bytes here and there."""

    def __init__(self, f):
        self.f, self.at, self.data = f, 0, b""

    def get(self, at, size):
        if at < self.at or at + size > self.at + len(self.data):
            self.f.seek(at)
            self.at, self.data = at, self.f.read(max(size, BLOCK))
        return self.data[at - self.at:at - self.at + size]


def beside(path, ending):
    """The file with the same name and another ENDING (any case), or None."""
    folder, name = os.path.split(os.path.abspath(path))
    want = (os.path.splitext(name)[0] + ending).lower()
    try:
        return next((os.path.join(folder, n) for n in sorted(os.listdir(folder)) if n.lower() == want), None)
    except OSError:
        return None


def is_picture(path):
    ending = os.path.splitext(path)[1].lower()
    if ending in (".idx", ".sup"):
        return True
    if ending != ".sub" or not os.path.isfile(path):
        return False
    try:
        with open(path, "rb") as f:
            return f.read(4) == PACK
    except OSError:
        return False


# ------------------------------------------------------------------ .sup --
class Sup:
    """Blu-ray's pictures one after the other, each piece with "PG" and its time before it."""

    def __init__(self, path, stop=None):
        self.path, self.sets = path, []                 # [(time, where, where it ends, begins anew)]
        with open(path, "rb") as f:
            begun, at, end, window, turn = None, 0, os.fstat(f.fileno()).st_size, Window(f), 0
            while at + 13 <= end and len(self.sets) < SETS:
                turn += 1
                if stop is not None and not turn & 4095 and stop():
                    raise Stopped
                head = window.get(at, 24)
                if len(head) < 13 or head[:2] != b"PG":
                    break
                size = head[11] << 8 | head[12]
                if head[10] == 0x16:
                    begun = (struct.unpack_from(">I", head, 2)[0] * SECOND // 90000, at, len(head) > 20 and bool(head[20] & 0xc0))
                at += 13 + size
                if begun and head[10] == 0x80:
                    self.sets.append((begun[0], begun[1], min(at, end), begun[2]))
                    begun = None
        self.sets.sort(key=lambda s: s[0])

    def tracks(self):
        return [("", 0)] if self.sets else [], 0

    def steps(self, _number, at):
        """What is on AT (ns), and everything after it. None now and then: a moment to stop at."""
        i = max(0, bisect.bisect_right([s[0] for s in self.sets], at) - 1)
        first = i
        while first and not self.sets[first][3]:
            first -= 1
        decoder = picsub.Pgs()
        with open(self.path, "rb") as f:
            for n in range(first, len(self.sets)):
                pts, where, end, _new = self.sets[n]
                f.seek(where)
                data, pieces, k = f.read(min(end - where, picsub.STORED)), [], 0
                while k + 13 <= len(data):
                    size = 13 + (data[k + 11] << 8 | data[k + 12])
                    pieces.append(data[k + 10:k + size])
                    k += size
                decoder.quiet = n < i                   # only what the picture at that moment needs
                yield from decoder.feed(b"".join(pieces), pts) or (None,)


# ----------------------------------------------------------- .idx + .sub --
def packets(f, at, end):
    """(where, stream, its piece, time or None) of the private packets of an MPEG programme stream from AT on: the
    streams 0x20 to 0x3f are subtitles. None now and then: there is much else."""
    pack, turn = at, 0
    window = Window(f)
    while at + 4 <= end:
        head = window.get(at, 300)
        if len(head) < 6 or head[:3] != b"\0\0\1":
            return
        kind = head[3]
        if kind == 0xba:
            pack = at
            at += 14 + (head[13] & 7) if len(head) > 13 and head[4] >> 6 == 1 else 12
            continue
        if kind == 0xb9:
            return
        size = head[4] << 8 | head[5]
        turn += 1
        if not turn & 1023:
            yield None
        if kind == 0xbd and len(head) > 9 + head[8] and 9 + head[8] < 6 + size:
            begin, pts = 9 + head[8], None
            if head[7] & 0x80 and head[8] >= 5:
                pts = (head[9] >> 1 & 7) << 30 | head[10] << 22 | head[11] >> 1 << 15 | head[12] << 7 | head[13] >> 1
            if 0x20 <= head[begin] < 0x40:
                yield pack, head[begin] & 31, window.get(at + begin + 1, 6 + size - begin - 1), pts
        at += 6 + size


class Vobsub:
    def __init__(self, path, stop=None):
        self.palette = self.size = None
        self.lists, self.names, self.first = {}, {}, 0          # number -> [(time, where in the .sub)], language
        if path.lower().endswith(".idx"):
            self.path = beside(path, ".sub")
            if self.path is None:
                raise FileNotFoundError(path)
            with open(path, "rb") as f:
                self._read(f.read(TEXT).decode("utf-8", "replace"))
        else:
            self.path = path
            self._search(stop)

    def _read(self, text):
        number, late, always = 0, 0, 0
        self.size, self.palette = picsub.vobsub_head(text)
        for line in text.splitlines():
            key, _colon, value = line.strip().partition(":")
            key, value = key.strip().lower(), value.strip()
            if key == "timestamp":
                m = re.match(r"(-?\d{1,4}):(\d\d):(\d\d):(\d{3}).*filepos:\s*([0-9a-fA-F]{1,12})", value)
                mine = self.lists.setdefault(number, [])
                if m and len(mine) < SETS:
                    mine.append(((_ms(*m.groups()[:4]) + late + always) * SECOND // 1000, int(m.group(5), 16)))
            elif key == "id":
                m = re.match(r"([^,]*),\s*index:\s*(\d{1,2})", value)
                if m:
                    number, late = int(m.group(2)) & 31, 0
                    self.names.setdefault(number, m.group(1).strip().strip("-"))
            elif key == "delay":
                m = re.match(r"([-+]?)\s*(-?\d{1,4}):(\d\d):(\d\d):(\d{3})", value)
                if m:
                    late += _ms(*m.groups()[1:]) * (-1 if m.group(1) == "-" else 1)
            elif key == "langidx" and value.isdigit():
                self.first = int(value)
            elif key == "time offset" and re.fullmatch(r"-?\d{1,9}", value):
                always = int(value)
        for mine in self.lists.values():
            mine.sort()

    def _search(self, stop):
        """No .idx: the .sub's own times, and colours by guess."""
        with open(self.path, "rb") as f:
            end = min(os.fstat(f.fileno()).st_size, WHOLE_SUB)
            for packet in packets(f, 0, end):
                if packet is None:
                    if stop is not None and stop():
                        raise Stopped
                    continue
                where, number, _data, pts = packet
                mine = self.lists.setdefault(number, [])
                if pts is not None and len(mine) < SETS:
                    mine.append((pts * SECOND // 90000, where))
        for mine in self.lists.values():
            mine.sort()

    def tracks(self):
        found = [(self.names.get(n, ""), n) for n in sorted(self.lists) if self.lists[n]]
        return found, self.first

    def steps(self, number, at):
        """As Sup.steps(). A file of another film, or damaged, may have nothing at its places: it is given up then."""
        mine = self.lists.get(number, [])
        i = max(0, bisect.bisect_right([when for when, _where in mine], at) - 1)
        with open(self.path, "rb") as f:
            end, misses = os.fstat(f.fileno()).st_size, 0
            for when, where in mine[i:]:
                decoder, pts, steps = picsub.Dvd(self.palette, self.size), when, []
                for packet in packets(f, where, min(end, where + PICTURE)):
                    if packet is None:
                        yield None
                        continue
                    _pack, stream, data, _pts = packet
                    if stream != number:
                        continue
                    steps, pts = decoder.feed(data, pts), None
                    if steps or not decoder.held:
                        break
                misses = 0 if steps else misses + 1
                if misses >= MISSES:
                    return
                yield from steps or (None,)


def _ms(hours, minutes, seconds, thousandths):
    whole = (abs(int(hours)) * 3600 + int(minutes) * 60 + int(seconds)) * 1000 + int(thousandths)
    return -whole if hours.startswith("-") else whole


_open, _opening = {}, threading.Lock()                  # the last few files: the menu and the film ask for the same one


def reader(path, stop=None):
    about = os.stat(path)
    if not stat.S_ISREG(about.st_mode):                 # a pipe would never answer
        raise OSError("not a file")
    key = path, about.st_size, about.st_mtime_ns
    with _opening:
        if key not in _open:
            found = (Sup if path.lower().endswith(".sup") else Vobsub)(path, stop)
            while len(_open) > 3:
                del _open[next(iter(_open))]
            _open[key] = found
        return _open[key]


def tracks(path, stop=None):
    try:
        return reader(path, stop).tracks()
    except (OSError, ValueError, Stopped):
        return [], 0


END = object()


class PictureFile:
    """The pictures of one file for the time that is played. NUMBER: the language, None for the one the file puts
    first. CHANGED() is called from another thread when some came."""

    def __init__(self, path, number, changed):
        self.path, self.number, self.changed = path, number, changed
        self.timeline, self.lock = picsub.Timeline(), threading.Lock()
        self.reader = self.source = None
        self.turn, self.working, self.over = 0, False, False
        self.start, self.closed = 0, False
        self.gave, self.failed = False, False           # did anything come of it? Nothing can be read in it

    def jump(self, now):
        """From NOW (ns) on."""
        with self.lock:
            self.turn += 1
            self.source, self.start, self.over = None, now, False
            self.timeline.clear()
        self.more(now)

    def close(self):
        self.closed = True
        with self.lock:
            self.turn += 1
            self.source, self.over = None, True
            self.timeline.clear()

    def tidy(self, now):
        with self.lock:
            self.timeline.forget(now)

    def more(self, now):
        """Read on, if there is little left after NOW."""
        with self.lock:
            if self.working or self.over or self.timeline.after(now) >= AHEAD:
                return
            self.working = True
        threading.Thread(target=self._work, args=(now,), daemon=True).start()

    def _work(self, now):
        turn = None
        try:
            while True:
                with self.lock:
                    if turn != self.turn:
                        turn, now, source = self.turn, max(now, self.start) if turn is None else self.start, self.source
                    if self.over or self.timeline.after(now) >= AHEAD:
                        self.working = False
                        break
                if source is None:
                    if self.reader is None:
                        self.reader = reader(self.path, lambda: self.closed)
                    if self.number is None:
                        found, first = self.reader.tracks()
                        numbers = [n for _language, n in found]
                        self.number = first if first in numbers else (numbers or [0])[0]
                    source = self.reader.steps(self.number, self.start)
                step = next(source, END)
                if step is not None and step is not END and step.picture is not None:
                    step.picture.ready()
                with self.lock:
                    if turn != self.turn:
                        continue
                    self.source = source
                    self.gave = self.gave or step not in (None, END)
                    if step is END:
                        self.over, self.failed = True, not self.gave
                    elif step is not None and not self.timeline.add([step]):
                        self.over = True                # (far too much for one moment: not a real file)
        except Stopped:
            with self.lock:
                self.working = False
        except Exception as e:                          # a stick that was pulled out: no more pictures, but the film goes on
            print("kite-video: %s: %s" % (self.path, e), file=sys.stderr)
            with self.lock:
                self.working, self.over, self.failed = False, True, not self.gave
        self.changed()


# ------------------------------------------------------------------ DVDs --
def disc(path):
    """{"palette": 16 (r, g, b) or None, "subtitles": {number: language}, "sound": {number: language}} of VTS_01_0.IFO
    beside VTS_01_1.VOB; {} without one. The numbers are those of the streams in the .VOB."""
    m = re.fullmatch(r"(vts_\d\d)_[1-9]\.vob", os.path.basename(path), re.IGNORECASE)
    ifo = beside(os.path.join(os.path.dirname(path), m.group(1) + "_0.vob"), ".ifo") if m else None
    if ifo is None:
        return {}
    try:
        with open(ifo, "rb") as f:
            data = f.read(4 << 20)
    except OSError:
        return {}
    if data[:12] != b"DVDVIDEO-VTS" or len(data) < 0x400:
        return {}

    def code(at):
        text = data[at + 2:at + 4]
        return text.decode().lower() if text.isalpha() and data[at + 2:at + 4].isascii() else ""
    sound = {i: code(0x204 + 8 * i) for i in range(min(8, data[0x203]))}
    names = {i: code(0x256 + 6 * i) for i in range(min(32, data[0x255]))}
    out = {"palette": None, "subtitles": dict(names), "sound": dict(sound)}
    table = struct.unpack_from(">I", data, 0xcc)[0] * 2048
    if not table or table + 16 > len(data):
        return out
    chain = table + struct.unpack_from(">I", data, table + 12)[0]
    if chain + 0xe4 > len(data):
        return out
    numbers = {}
    for i, name in names.items():
        four = data[chain + 0x1c + 4 * i:chain + 0x20 + 4 * i]
        if four[0] & 0x80:                              # for 4:3, wide, with black bars, cut at the sides
            for number in dict.fromkeys(b & 31 for b in four):
                numbers.setdefault(number, name)
    if numbers:
        out["subtitles"] = numbers
    numbers = {data[chain + 0x0c + 2 * i] & 7: name for i, name in sound.items() if data[chain + 0x0c + 2 * i] & 0x80}
    if numbers:
        out["sound"] = numbers
    clut = [data[chain + 0xa4 + 4 * i:chain + 0xa8 + 4 * i] for i in range(16)]
    if any(any(entry) for entry in clut):
        out["palette"] = [picsub.rgb(y, cr, cb) for _nil, y, cr, cb in clut]
    return out


HEAD, SAMPLES, SAMPLE = 4 << 20, 24, 1 << 20


def streams(path, everywhere=True):
    """The numbers of the streams of sound and subtitles in a programme stream, by its beginning and (EVERYWHERE) by
    samples: a language is first heard of when somebody speaks, long after the film began."""
    about = os.stat(path)
    return _streams(path, everywhere, about.st_size, about.st_mtime_ns)


@functools.lru_cache(4)                                 # asked again after jumps
def _streams(path, everywhere, end, _changed):
    found = set()
    with open(path, "rb") as f:
        places = [(0, HEAD)] + [(HEAD + (end - HEAD) * n // SAMPLES, SAMPLE) for n in range(SAMPLES) if everywhere and end > HEAD]
        for at, size in places:
            f.seek(at)
            data = f.read(size)
            i = data.find(PACK)                         # (a sample begins anywhere)
            while 0 <= i < len(data) - 9:
                kind = data[i + 3]
                if kind == 0xbd and data[i + 6] >> 6 == 2 and i + 9 + data[i + 8] < len(data):
                    found.add(data[i + 9 + data[i + 8]])
                elif 0xc0 <= kind < 0xe0 and data[i + 6] >> 6 == 2:
                    found.add(kind)
                if kind in (0xbd, 0xbe, 0xbf) or 0xc0 <= kind < 0xf0:
                    i += 6 + (data[i + 4] << 8 | data[i + 5]) - 1
                i = data.find(b"\0\0\1", i + 1)
    return frozenset(n for n in found if 0x20 <= n < 0x40 or 0x80 <= n < 0x90 or 0xa0 <= n < 0xa8 or 0xc0 <= n < 0xe0)
