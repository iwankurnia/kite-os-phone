"""Where a photo or video was taken, as the file itself says it: found, and
taken out of a copy that is shared. KiteOS's own Camera writes no place; photos
from other phones and cameras often have one, to a few metres.

    found(path)             does it say so?
    without(path, target)   a copy at TARGET that does not; ValueError when it cannot be made
    unsure(path)            it may say so in a way that is not understood here

    JPEG            Exif, XMP, IPTC; and what comes behind the picture: a second one, a moving photo's film. The copy
                    has the first picture only, whatever the rest is
    HEIC, AVIF      Exif and XMP items; Samsung's film in them; JPEG XL's boxes
    PNG, WebP       their Exif and XMP parts, and the texts ImageMagick puts such things into
    TIFF, RAW       DNG, CR2, NEF, ARW, ORF, PEF, RW2, RAF, and CR3: the file's own GPS block, XMP, and the Exif of the
                    pictures inside
    MP4, MOV        the index. A track of places (action cameras, drones) is not taken out: unsure()
    GIF, WebM, AVI, PSD, JPEG 2000, and whatever is left in those above: the names of the GPS fields, anywhere, make it unsure()

The words are overwritten where they stand, so nothing in the file moves and the
picture is copied as it is, byte for byte; the original is never touched. No
program and no library is needed for it. Everything in a file is taken for a
stranger's. One module for the laptop and the phone (kitemedia/share.py).
"""
import mmap
import os
import re
import struct
import zlib

XMP = b"http://ns.adobe.com/xap/1.0/\0"
XMP_MORE = b"http://ns.adobe.com/xmp/extension/\0"
GPS_IFD, XMP_TAG, IPTC_TAG = 0x8825, 0x02bc, 0x83bb
SIZES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8}
MOOV_MOST = 64 * 1024 * 1024
TAIL_MOST = 256 * 1024 * 1024
MARKS = (b"\xa9xyz", b"loci")               # boxes with a place, in moov/udta
TRACKS = (b"gpmd", b"camm", b"djmd", b"dbgi", b"rtmd")      # tracks that say where, second by second
WORDS = (b"GPS", b"Latitude", b"LocationCreated", b"LocationShown", b"Iptc4xmpCore:Location", b"photoshop:City", b"photoshop:State",
         b"photoshop:Country", b"Iptc4xmpCore:CountryCode")
LEFT = (b"GPSLatitude", b"GpsLatitude", b"GPSLongitude", b"GpsLongitude")       # as XMP, JSON and programs of all kinds call them
LEFT_MOST = 128 * 1024 * 1024
APPLE = b"quicktime.location.ISO6709"
SPOT = re.compile(rb"[+-]\d{1,3}\.\d{2,}[+-]\d{1,3}\.\d{2,}[0-9.+-]*/")      # ISO 6709, as films say it: +52.5200+013.4050/
IPTC_PLACES = (90, 92, 95, 100, 101)        # city, part of it, state, country's code and name
TIFFS = (b"II*\0", b"MM\0*", b"IIU\0", b"IIRO", b"IIRS", b"MMOR")
RAW_XMP = bytes.fromhex("be7acfcb97a942e89c71999491e3afac")


class _Look:
    """What is to be overwritten in DATA (bytes or a mapped file) so that it
    says no place: changes [(at, bytes)]."""

    def __init__(self, data):
        self.data, self.end = data, len(data)
        self.changes = []
        self.sums = []                      # (at, size): a PNG's parts whose sum is to be made anew
        self.cut = None                     # where a JPEG's first picture ends, with something behind it
        self.unsure = False
        self.seen = set()
        self.film, self.picture = False, True
        self._whole()
        if self.picture and not self.unsure and not self.film and self.end <= LEFT_MOST:
            self.unsure = self.left()

    def number(self, form, at):
        return struct.unpack_from(form, self.data, at)[0]

    def blank(self, start, stop, fill=b"\0"):
        stop = min(stop, self.end)
        if stop > start >= 0 and self.data[start:stop].strip(fill):
            self.changes.append((start, fill * (stop - start)))

    def left(self):
        """Do the fields' names stand anywhere that is not overwritten or cut off?"""
        for word in LEFT:
            at = -1
            while 0 <= (at := self.data.find(word, at + 1, self.cut or self.end)):
                if not any(start <= at < start + len(new) for start, new in self.changes):
                    return True
        return False

    def _whole(self):
        data = self.data
        if data[:2] == b"\xff\xd8":
            self.jpeg(0)
        elif data[:8] == b"\x89PNG\r\n\x1a\n":
            self.png()
        elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            self.webp()
        elif data[:4] in TIFFS:
            self.tiff(0)
            self.scattered(0, self.end)
        elif data[:8] == b"FUJIFILM":
            self.scattered(0, self.end)
        elif data[4:8] in (b"ftyp", b"moov", b"wide", b"free", b"skip", b"mdat", b"JXL "):
            self.boxes(0, self.end, whole=True)
        else:                                   # (a text about GPS is no photo)
            self.picture = data[:4] in (b"GIF8", b"\x1aE\xdf\xa3", b"RIFF", b"8BPS") or data[4:8] == b"jP  "

    # -- Exif is a TIFF of its own
    def tiff(self, base, gps=False):
        """GPS: its first list is the place itself (CR3)."""
        order = {b"II": "<", b"MM": ">"}.get(bytes(self.data[base:base + 2]))
        if order is None or base in self.seen or base + 8 > self.end:
            return
        self.seen.add(base)
        at = self.number(order + "I", base + 4)
        for _ in range(8):                  # the picture's list, the small one's, those of a RAW file
            if not at or base + at + 2 > self.end:
                return
            if gps:
                self.place(base, at, order)
                return
            for _here, tag, kind, count, where in self.entries(base, at, order):
                if tag == GPS_IFD:
                    self.place(base, where, order)
                elif tag == XMP_TAG:
                    self.xmp(base + where, base + where + SIZES.get(kind, 1) * count)
                elif tag == IPTC_TAG:
                    self.iptc(base + where, base + where + SIZES.get(kind, 1) * count)
            after = base + at + 2 + 12 * self.number(order + "H", base + at)
            if after + 4 > self.end:
                return
            at = self.number(order + "I", after)

    def entries(self, base, at, order):
        start = base + at
        if start + 2 > self.end:
            return
        for n in range(self.number(order + "H", start)):
            here = start + 2 + 12 * n
            if here + 12 > self.end:
                return
            yield (here, *struct.unpack_from(order + "HHI", self.data, here), self.number(order + "I", here + 8))

    def place(self, base, at, order):
        """A list that says where: its values, its names, and how many there are."""
        any_ = False
        for here, name, kind, count, value in self.entries(base, at, order):
            if name == 0:                   # the version of the block, no place
                continue
            size = SIZES.get(kind, 1) * count
            if size > 4:
                self.blank(base + value, base + value + size)
            self.blank(here, here + 12)
            any_ = True
        if any_:
            self.blank(base + at, base + at + 2)

    def xmp(self, start, stop, always=False):
        body = bytes(self.data[start:min(stop, self.end)])
        if b"\0" in body[:64]:                  # in letters of two bytes
            body = body.replace(b"\0", b"")
        if always or any(word in body for word in WORDS):
            self.blank(start, stop, b" ")

    def iptc(self, start, stop):
        """Its parts: 1C 02, a number, a size of two bytes, words."""
        at = start
        while 0 <= (at := self.data.find(b"\x1c\x02", at, min(stop, self.end))) and at + 5 <= self.end:
            size = self.number(">H", at + 3)
            if self.data[at + 2] in IPTC_PLACES and size < 0x8000:
                self.blank(at + 5, min(at + 5 + size, stop), b" ")
            at += 5 if size >= 0x8000 else 5 + size

    # -- JPEG
    def jpeg(self, base):
        data, at, last = self.data, base + 2, base + 2
        while at + 4 <= self.end:
            while data[at] == 0xff and data[at + 1] == 0xff and at + 5 <= self.end:     # FFs may fill up before a part
                at += 1
            if data[at] != 0xff or data[at + 1] in (0xd9, 0xda):
                break
            size = self.number(">H", at + 2)
            start, stop = at + 4, at + 2 + size
            if size < 2 or stop > self.end:
                return
            if data[at + 1] == 0xe1:
                if data[start:start + 6] == b"Exif\0\0":
                    self.tiff(start + 6)
                elif data[start:start + len(XMP)] == XMP:
                    self.xmp(start + len(XMP), stop, b"xmpNote" in data[start:stop])
                elif data[start:start + len(XMP_MORE)] == XMP_MORE:
                    self.xmp(start + len(XMP_MORE), stop, True)
            elif data[at + 1] == 0xed:
                self.iptc(start, stop)
            elif data[at + 1] == 0xeb and any(data.find(word, start, stop) >= 0 for word in WORDS[:2]):
                self.blank(start, stop)     # who made it and how, signed (C2PA): with the place in it
            elif data[start:start + 6] == b"Exif\0\0":        # in a part that is another's
                self.tiff(start + 6)
            elif any(data.find(word, start, stop) >= 0 for word in LEFT):
                self.blank(start, stop, b" ")
            at = last = stop
        if base:
            return
        end = data.find(b"\xff\xd9", last)      # in the picture itself FF D9 cannot stand: it is its end
        if end < 0:
            return
        end += 2
        behind = end
        while behind < self.end:
            if data[behind:behind + 65536].strip(b"\0\n\r "):
                self.cut = end
                if self.end - end > TAIL_MOST:
                    self.unsure = True
                else:
                    self.scattered(end, self.end)
                    for word in LEFT:           # said in no way that is known: it counts, and goes with the rest
                        if (at := data.find(word, end)) >= 0:
                            self.changes.append((at, b" " * len(word)))
                return
            behind += 65536

    def scattered(self, start, stop):
        """Pictures and films that lie somewhere in a file: by how they begin."""
        data = self.data
        for name, far in ((b"Exif\0\0", 6), (b"eXIf", 4), (b"EXIF", 8)):         # JPEG's, PNG's, WebP's
            at = start
            while 0 <= (at := data.find(name, at, stop)):
                self.tiff(at + far)
                at += 4
        at = start
        while 0 <= (at := data.find(XMP, at, stop)):
            close = data.find(b"<?xpacket end", at, stop)
            if close > 0:
                self.xmp(at + len(XMP), close)
            at += len(XMP)
        if data[:4] in TIFFS or data[:8] == b"FUJIFILM":
            return
        at = start
        while 0 <= (at := data.find(b"ftyp", at, stop)):
            if at >= start + 4:
                self.boxes(at - 4, stop)
            at += 4
        for spot in SPOT.finditer(data, start, stop):
            self.blank(spot.start(), spot.end(), b" ")

    # -- PNG and WebP: parts one after the other
    def png(self):
        data, at = self.data, 8
        while at + 12 <= self.end:
            size, kind = self.number(">I", at), data[at + 4:at + 8]
            start, stop = at + 8, at + 8 + size
            if stop + 4 > self.end:
                return
            if kind == b"IEND":
                self.scattered(stop + 4, self.end)
                return
            before = len(self.changes)
            if kind == b"eXIf":
                self.tiff(start)
            elif kind in (b"iTXt", b"tEXt", b"zTXt"):
                if self.told(kind, bytes(data[start:min(stop, start + 8 * 1024 * 1024)])):
                    self.changes += [(at + 4, b"noTe"), (start, b"\0" * size)]      # a part nobody knows is passed over
            if len(self.changes) > before:
                self.sums.append((at, size))
            at = stop + 4

    @staticmethod
    def told(kind, body):
        """Does a text of a PNG say where?"""
        name, _, rest = body.partition(b"\0")
        profile = name.lower().startswith(b"raw profile type")
        if not profile and name != b"XML:com.adobe.xmp":
            return any(word in name for word in WORDS[:2])      # "exif:GPSLatitude"
        packed = kind == b"zTXt"
        if kind == b"iTXt":
            packed, rest = rest[:1] == b"\1", rest[2:].split(b"\0", 2)[-1]
        elif packed:
            rest = rest[1:]
        if packed:
            try:
                rest = zlib.decompressobj().decompress(rest, 16 * 1024 * 1024)
            except zlib.error:
                return True                     # nobody can read it: it need not be there
        if not profile:
            return any(word in rest for word in WORDS)
        try:                                    # "\nexif\n   1234\n" and the bytes in hexadecimal digits
            inner = bytes.fromhex(b"".join(rest.split(b"\n")[3:]).decode("ascii"))
        except (ValueError, UnicodeDecodeError):
            return True
        if name.lower().endswith((b"iptc", b"8bim")):
            look = _Look(b"\xff\xd8")
            look.data, look.end = inner, len(inner)
            look.iptc(0, look.end)
            return bool(look.changes)
        inner = inner[6:] if inner[:6] == b"Exif\0\0" else inner
        return bool(_Look(inner).changes) or any(word in inner for word in WORDS)

    def webp(self):
        data, at, stop = self.data, 12, min(self.end, 8 + self.number("<I", 4))
        if stop < self.end:
            self.scattered(stop, self.end)
        while at + 8 <= stop:
            kind, size = data[at:at + 4], self.number("<I", at + 4)
            if kind == b"EXIF":
                self.tiff(at + 8 + (6 if data[at + 8:at + 14] == b"Exif\0\0" else 0))
            elif kind == b"XMP ":
                self.xmp(at + 8, at + 8 + size)
            at += 8 + size + size % 2

    # -- boxes in boxes: HEIC, AVIF, JPEG XL, CR3, MP4, MOV
    def box(self, at, stop):
        """(kind, where its content begins, where it ends), or None."""
        if at + 8 > stop:
            return None
        size, kind, start = self.number(">I", at), bytes(self.data[at + 4:at + 8]), at + 8
        if size == 1 and at + 16 <= stop:
            size, start = self.number(">Q", at + 8), at + 16
        elif size == 0:
            size = stop - at
        if size < start - at:
            return None
        return kind, start, min(at + size, stop)

    def boxes(self, at, stop, whole=False):
        """WHOLE: the file itself, which may have something behind its boxes, or in one of its maker's own."""
        if at in self.seen:
            return
        self.seen.add(at)
        for _ in range(4096):
            found = self.box(at, stop)
            if found is None:
                if whole and at < stop and not self.film:
                    self.scattered(at, stop)
                return
            kind, start, end = found
            if kind in (b"moov", b"udta"):
                self.film = self.film or whole
                self.moov(start, end)
            elif kind == b"meta":
                self.items(start + 4, end)
            elif kind == b"mpvd":               # Samsung's moving photo: a whole film
                self.boxes(start, end)
            elif kind == b"Exif":               # JPEG XL
                self.exif_item(start, end)
            elif kind == b"xml ":
                self.xmp(start, end)
            elif kind == b"brob" and self.data[start:start + 4] in (b"Exif", b"xml "):
                self.unsure = True
            elif kind == b"uuid" and self.data[start:start + 16] == RAW_XMP:
                self.xmp(start + 16, end)
            elif whole and not self.film and kind not in (b"ftyp", b"mdat", b"free", b"skip", b"jxlc", b"jxlp", b"JXL "):
                self.scattered(start, end)
            at = end

    def moov(self, start, stop):
        if stop - start > MOOV_MOST:
            self.unsure = True
            return
        data = self.data
        for mark in MARKS:                      # a box called "free" is passed over; its words go too
            at = start
            while 0 <= (at := data.find(mark, at, stop)):
                size = self.number(">I", at - 4)
                if 8 < size <= stop - at + 4:
                    self.changes.append((at, b"free" + b"\0" * (size - 8)))
                at += 4
        spots = 0
        for spot in SPOT.finditer(data, start, stop):       # Apple's: a list of names, the values elsewhere
            if not any(at <= spot.start() < at + len(new) for at, new in self.changes):
                self.blank(spot.start(), spot.end(), b" ")
                spots += 1
        named, at, blanked = 0, start, 0
        while 0 <= (at := data.find(APPLE, at, stop)):      # more names than values: written otherwise, or second by second
            named, at = named + 1, at + 1
        if named > spots:
            at = start                                      # ... or taken out already
            blanked = len(re.findall(rb"data\0\0\0\x01.{4} {12,}", data[start:stop], re.DOTALL))
            self.unsure = self.unsure or named > spots + blanked
        at = start
        while 0 <= (at := data.find(b"CMT4", at, stop)):    # Canon's CR3
            self.tiff(at + 4, gps=True)
            at += 4
        if any(data.find(b"stsd" + b"\0" * 7, start, stop) >= 0 and data.find(name, start, stop) >= 0 for name in TRACKS):
            self.unsure = True

    def items(self, at, stop):
        """The things in a HEIC: which are Exif or XMP, and where they lie."""
        kinds, places, idat = {}, None, None
        while (found := self.box(at, stop)) is not None:
            kind, start, at = found
            if kind == b"iinf":
                inner = start + (6 if self.data[start] == 0 else 8)
                while (one := self.box(inner, at)) is not None:
                    self.item_kind(one, kinds)
                    inner = one[2]
            elif kind == b"iloc":
                places = (start, at)
            elif kind == b"idat":
                idat = start
        for name, parts in (self.item_places(*places, idat) if places else ()):
            if name not in kinds:
                continue
            if len(parts) != 1:
                self.unsure = True              # in several pieces: nobody does that
                continue
            start, size = parts[0]
            end = start + size if size else self.end
            (self.exif_item if kinds[name] == b"Exif" else self.xmp)(start, end)

    def item_kind(self, one, kinds):
        kind, start, end = one
        version = self.data[start]
        if kind != b"infe" or version < 2:
            return
        name = self.number(">H" if version == 2 else ">I", start + 4)
        at = start + (8 if version == 2 else 10)
        what = bytes(self.data[at:at + 4])
        if what == b"Exif" or (what == b"mime" and b"rdf+xml" in self.data[at:end]):
            kinds[name] = what

    def item_places(self, start, stop, idat):
        version = self.data[start]
        sizes = self.number(">H", start + 4)
        offset_size, length_size, base_size, index_size = (sizes >> n & 15 for n in (12, 8, 4, 0))
        at = start + 6

        def take(size):
            nonlocal at
            at += size
            return int.from_bytes(self.data[at - size:at], "big")
        for _ in range(take(2 if version < 2 else 4)):
            if at >= stop:
                return
            name = take(2 if version < 2 else 4)
            way = take(2) & 15 if version else 0
            take(2)
            base, parts = take(base_size), []
            for _part in range(take(2)):
                if at >= stop:
                    return
                if version and index_size:
                    take(index_size)
                where, size = take(offset_size), take(length_size)
                parts.append((base + where + (idat or 0 if way == 1 else 0), size))
            yield name, parts if way < 2 else ()        # inside another thing: nobody does that

    def exif_item(self, start, end):
        if start + 4 <= min(end, self.end):
            begin = start + 4 + self.number(">I", start)
            self.tiff(begin + (6 if self.data[begin:begin + 6] == b"Exif\0\0" else 0))


def _look(path):
    with open(path, "rb") as f:
        if os.fstat(f.fileno()).st_size < 12:
            return None
        with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
            look = _Look(data)
            look.data = None
            return look


def unsure(path):
    """It may say where, and this module cannot tell or cannot take it out."""
    try:
        look = _look(path)
    except (struct.error, ValueError, IndexError, BufferError):
        return True
    except OSError:
        return False
    return look is not None and look.unsure


def found(path):
    try:
        look = _look(path)
    except (OSError, struct.error, ValueError, IndexError, BufferError):
        return False
    return look is not None and bool(look.changes)


def without(path, target):
    import shutil
    try:
        look = _look(path)
        if look is not None and look.unsure:
            raise ValueError("it holds places in a way that cannot be taken out")
        shutil.copyfile(path, target)
        if look is not None:
            with open(target, "r+b") as f:
                for at, data in look.changes:
                    f.seek(at)
                    f.write(data)
                for at, size in look.sums:
                    f.seek(at + 4)
                    now = zlib.crc32(f.read(4 + size))
                    f.seek(at + 8 + size)
                    f.write(struct.pack(">I", now))
                if look.cut is not None:
                    f.truncate(look.cut)
        if found(target) or unsure(target):
            raise ValueError("the place is still in it")
    except (OSError, struct.error, ValueError, IndexError, BufferError) as e:
        try:
            os.unlink(target)
        except OSError:
            pass
        if isinstance(e, OSError):
            raise
        raise ValueError(str(e)) from e
    return target
