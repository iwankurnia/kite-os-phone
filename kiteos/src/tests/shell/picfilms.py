"""Films with picture subtitles, made here (no film of anybody's): the packing of Blu-ray's (PGS), DVDs' (VobSub) and
television's (DVB) pictures, and the few bytes of Matroska, MPEG-TS and MPEG-PS that carry them, which GStreamer's own
muxers do not take. For test_apps_picsub.py and test_apps_picfilms.py; by hand:

    python3 tests/shell/picfilms.py FOLDER          a small collection to look at
"""
import os
import struct
import sys

S = 1000000000


def block(width, height, *rows):
    """Pixels: ROWS of (lines, [(run, colour), ...])."""
    out = b""
    for lines, runs in rows:
        line = b"".join(bytes((c,)) * n for n, c in runs)
        assert len(line) == width, (len(line), width)
        out += line * lines
    assert len(out) == width * height, (len(out), width * height)
    return out


def runs_of(line):
    i = 0
    while i < len(line):
        end = i + 1
        while end < len(line) and line[end] == line[i]:
            end += 1
        yield end - i, line[i]
        i = end


# ------------------------------------------------------------------- PGS --
def pgs_pack(pixels, width, height):
    out = bytearray()
    for y in range(height):
        for run, colour in runs_of(pixels[y * width:(y + 1) * width]):
            while run:
                n = min(run, 16383)
                run -= n
                if colour and n < 3:
                    out += bytes((colour,)) * n
                    continue
                flags = 0x80 if colour else 0
                out += bytes((0, flags | n)) if n < 64 else bytes((0, flags | 0x40 | n >> 8, n & 255))
                if colour:
                    out.append(colour)
        out += b"\0\0"
    return bytes(out)


def pgs_set(canvas, placed=(), objects=(), palette=None, state=0x80, number=0, palette_id=0, split=60000):
    """[(type, body)]: PLACED [(id, x, y[, crop[, flags]])], OBJECTS [(id, width, height, pixels)], PALETTE {n: (y, cr, cb, a)}."""
    body = struct.pack(">HHBHBBBB", canvas[0], canvas[1], 0x10, number, state, 0 if objects or not placed else 0x80, palette_id, len(placed))
    for thing, x, y, *more in placed:
        crop, flags = more[0] if more else None, more[1] if len(more) > 1 else 0
        body += struct.pack(">HBBHH", thing, 0, flags | (0x80 if crop else 0), x, y) + (struct.pack(">HHHH", *crop) if crop else b"")
    out = [(0x16, body), (0x17, b"\x01" + struct.pack(">BHHHH", 0, 0, 0, *canvas))]
    if palette is not None:
        out.append((0x14, bytes((palette_id, 0)) + b"".join(bytes((n,) + entry) for n, entry in palette.items())))
    for thing, width, height, pixels in objects:
        data = struct.pack(">HH", width, height) + pgs_pack(pixels, width, height)
        pieces = [data[i:i + split] for i in range(0, len(data), split)]
        for i, piece in enumerate(pieces):
            flags = (0x80 if not i else 0) | (0x40 if i == len(pieces) - 1 else 0)
            head = struct.pack(">HBB", thing, 0, flags) + (len(data).to_bytes(3, "big") if not i else b"")
            out.append((0x15, head + piece))
    return out + [(0x80, b"")]


def segments(parts):
    return b"".join(bytes((kind,)) + struct.pack(">H", len(body)) + body for kind, body in parts)


def sup(sets):
    """A .sup file of [(seconds, parts)]."""
    return b"".join(b"PG" + struct.pack(">II", int(at * 90000), 0) + segments([part]) for at, parts in sets for part in parts)


# ------------------------------------------------------------------- DVD --
def spu(x, y, width, height, pixels, shades=(0, 1, 2, 3), alphas=(0, 15, 15, 15), seconds=2.0, begin=0.0, fade=()):
    """One subtitle: PIXELS of 0 to 3; FADE: [(seconds, alphas)]."""
    fields = []
    for first in (0, 1):
        half = []
        for line in range(first, height, 2):
            row = list(runs_of(pixels[line * width:(line + 1) * width]))
            for i, (run, colour) in enumerate(row):
                if i == len(row) - 1 and run > 63:
                    half += [0, 0, 0, colour]
                    continue
                while run:
                    n = min(run, 255)
                    run -= n
                    code = n << 2 | colour
                    half += [code >> s & 15 for s in ((0,) if code < 16 else (4, 0) if code < 64 else (8, 4, 0) if code < 256 else (12, 8, 4, 0))]
            half += [0] * (len(half) & 1)
        fields.append(bytes(half[i] << 4 | half[i + 1] for i in range(0, len(half), 2)))
    four = lambda v: bytes((v[3] << 4 | v[2], v[1] << 4 | v[0]))                            # noqa: E731
    x2, y2 = x + width - 1, y + height - 1
    area = bytes((x >> 4, (x & 15) << 4 | x2 >> 8, x2 & 255, y >> 4, (y & 15) << 4 | y2 >> 8, y2 & 255))
    at = 4 + sum(map(len, fields))
    orders = [(begin, b"\x03" + four(shades) + b"\x04" + four(alphas) + b"\x05" + area + b"\x06" +
               struct.pack(">HH", 4, 4 + len(fields[0])) + b"\x01\xff")]
    orders += [(when, b"\x04" + four(a) + b"\xff") for when, a in fade]
    orders += [(seconds, b"\x02\xff")] if seconds else []
    control, here = b"", at
    for i, (when, body) in enumerate(orders):
        after = here + 4 + len(body) if i < len(orders) - 1 else here
        control += struct.pack(">HH", int(when * 90000 / 1024), after) + body
        here = after
    size = at + len(control)
    size += size & 1
    return (struct.pack(">HH", size, at) + fields[0] + fields[1] + control).ljust(size, b"\xff")


def pes(stream, payload, at=None, private=b"", header=None):
    """One packet; AT in seconds."""
    stamp = b""
    if at is not None:
        t = int(round(at * 90000))
        stamp = bytes((0x21 | t >> 29 & 14, t >> 22 & 255, t >> 14 & 254 | 1, t >> 7 & 255, t << 1 & 254 | 1))
    body = bytes((0x81, 0x80 if stamp else 0, len(stamp))) + stamp + private + payload
    return b"\0\0\1" + bytes((stream,)) + struct.pack(">H", len(body) if len(body) < 65536 else 0) + body


def pack_head(at):
    t = int(max(0, at) * 90000)
    n = 1 << 46 | (t >> 30 & 7) << 43 | 1 << 42 | (t >> 15 & 0x7fff) << 27 | 1 << 26 | (t & 0x7fff) << 11 | 1 << 10 | 1
    return b"\0\0\1\xba" + n.to_bytes(6, "big") + bytes((0x01, 0x89, 0xc3, 0xf8))


def spu_packs(data, at, number=0, size=2048):
    """A subtitle as a .vob and a .sub have it: packs of SIZE bytes."""
    out, first = b"", True
    while data:
        room = size - 14 - 9 - (5 if first else 0) - 1
        piece, data = data[:room], data[room:]
        packet = pack_head(at) + pes(0xbd, piece, at if first else None, bytes((0x20 + number,)))
        rest = size - len(packet)
        if rest >= 7:
            packet += b"\0\0\1\xbe" + struct.pack(">H", rest - 6) + b"\xff" * (rest - 6)
        elif rest:                                      # stuffing in the packet's own head
            packet = pack_head(at) + stuffed(piece, at if first else None, number, rest)
        out, first = out + packet, False
    return out


def stuffed(piece, at, number, rest):
    packet = bytearray(pes(0xbd, piece, at, bytes((0x20 + number,))))
    end = 9 + packet[8]
    packet[8] += rest
    packet[end:end] = b"\xff" * rest
    packet[4:6] = struct.pack(">H", len(packet) - 6)
    return bytes(packet)


PALETTE = [0x000000, 0xffffff, 0xff0000, 0x00ff00, 0x0000ff, 0xffff00, 0x808080, 0x00ffff] + [0x101010 * n for n in range(8)]


def idx_head(size=(720, 576), palette=PALETTE):
    return "# VobSub index file, v7 (do not modify this line!)\nsize: %dx%d\npalette: %s\n" % (
        size + (", ".join("%06x" % c for c in palette),))


def vobsub(folder, name, languages, size=(720, 576)):
    """NAME.idx and NAME.sub: LANGUAGES [(code, [(seconds, spu)])]."""
    data, text = b"", idx_head(size) + "langidx: 0\n"
    for number, (code, subs) in enumerate(languages):
        text += "\nid: %s, index: %d\n" % (code, number)
        for at, one in subs:
            ms = int(round(at * 1000))
            text += "timestamp: %02d:%02d:%02d:%03d, filepos: %09x\n" % (
                ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000, len(data))
            data += spu_packs(one, at, number)
    with open(os.path.join(folder, name + ".idx"), "w") as f:
        f.write(text)
    with open(os.path.join(folder, name + ".sub"), "wb") as f:
        f.write(data)
    return os.path.join(folder, name + ".idx")


# ------------------------------------------------------------------- DVB --
def dvb_string(line, depth):
    """One line, the simple way: 8 bits a pixel with runs, 4 and 2 bits pixel by pixel."""
    if depth == 8:
        out = b""
        for run, colour in runs_of(line):
            while run:
                n = min(run, 127)
                run -= n
                out += bytes((0, 128 | n, colour)) if colour and n > 2 else bytes((colour,)) * n if colour else bytes((0, n))
        return b"\x12" + out + b"\0\0"
    bits = ""
    for run, colour in runs_of(line):
        while run:
            if colour and depth == 4 and run >= 25:
                n = min(run, 280)
                bits += "0000" + "1" + "1" + "11" + format(n - 25, "08b") + format(colour, "04b")
            elif colour and depth == 2 and run >= 29:
                n = min(run, 284)
                bits += "00" + "0" + "0" + "11" + format(n - 29, "08b") + format(colour, "02b")
            elif colour:
                n = 1
                bits += format(colour, "0%db" % depth)
            else:                                       # two pixels of colour 0, or one
                n = min(run, 2)
                bits += ("0000" + "1" + "1" + ("01" if n == 2 else "00")) if depth == 4 else "00" + "0" + ("001" if n == 2 else "1")
            run -= n
    bits += "00000000" if depth == 4 else "000000"
    bits += "0" * (-len(bits) % 8)
    return bytes((0x11 if depth == 4 else 0x10,)) + int(bits, 2).to_bytes(len(bits) // 8, "big")


def dvb_set(x, y, width, height, pixels, clut, depth=4, canvas=None, seconds=5, page=1, state=2, show=True):
    """One display set in one packet: CLUT {n: (y, cr, cb, transparency)}."""
    def segment(kind, body):
        return b"\x0f" + struct.pack(">BHH", kind, page, len(body)) + body
    out = b""
    if canvas:
        out += segment(0x14, b"\0" + struct.pack(">HH", canvas[0] - 1, canvas[1] - 1))
    out += segment(0x10, bytes((seconds, state << 2)) + (struct.pack(">BBHH", 0, 0, x, y) if show else b""))
    if show:
        code = {2: 1, 4: 2, 8: 3}[depth]
        out += segment(0x11, struct.pack(">BBHHBBBB", 0, 8, width, height, code << 5 | code << 2, 0, 0, 0) + struct.pack(">HHH", 1, 0, 0))
        out += segment(0x12, b"\0\0" + b"".join(bytes((n, {2: 0x80, 4: 0x40, 8: 0x20}[depth] | 1) + entry) for n, entry in clut.items()))
        fields = [b"".join(dvb_string(pixels[line * width:(line + 1) * width], depth) + b"\xf0" for line in range(first, height, 2))
                  for first in (0, 1)]
        out += segment(0x13, struct.pack(">HBHH", 1, 0, len(fields[0]), len(fields[1])) + fields[0] + fields[1])
    return b"\x20\0" + out + segment(0x80, b"") + b"\xff"


# -------------------------------------------------------------- Matroska --
def _size(n):
    for length in range(1, 9):
        if n < (1 << 7 * length) - 1:
            return (n | 1 << 7 * length).to_bytes(length, "big")
    raise ValueError(n)


def el(code, *body):
    data = b"".join(b if isinstance(b, bytes) else b.encode() if isinstance(b, str) else
                    b.to_bytes(max(1, (b.bit_length() + 7) // 8), "big") for b in body)
    return bytes.fromhex(code) + _size(len(data)) + data


def mkv(path, video, size, tracks, codec="V_VP8", display=None, duration=None):
    """VIDEO [(seconds, keyframe, data)], TRACKS [{"codec", "private", "language", "name", "forced", "packets": [(seconds, duration or None, data)]}]."""
    shape = el("b0", size[0]) + el("ba", size[1]) + (el("54b0", display[0]) + el("54ba", display[1]) if display else b"")
    entries = [el("ae", el("d7", 1), el("73c5", 1), el("83", 1), el("9c", 0), el("86", codec), el("e0", shape))]
    packets = [(at, 0, key, None, data, 1) for at, key, data in video]
    for i, track in enumerate(tracks):
        entries.append(el("ae", el("d7", i + 2), el("73c5", i + 2), el("83", 17), el("9c", 0), el("55aa", int(track.get("forced", 0))),
                          el("86", track["codec"]), el("22b59c", track.get("language", "und")),
                          el("536e", track["name"]) if track.get("name") else b"",
                          el("63a2", track["private"]) if track.get("private") else b""))
        packets += [(at, 1, False, dur, data, i + 2) for at, dur, data in track["packets"]]
    packets.sort(key=lambda p: p[:2])
    last = duration or packets[-1][0] + 1
    info = el("1549a966", el("2ad7b1", 1000000), el("4489", struct.pack(">d", last * 1000)), el("4d80", "kite"), el("5741", "kite"))
    head, clusters, cues, start, body = info + el("1654ae6b", *entries), [], [], None, b""
    for at, _order, key, dur, data, number in packets:
        ms = int(round(at * 1000))
        if start is None or (key and ms - start >= 900) or ms - start > 30000:
            if start is not None:
                clusters.append((start, body))
            start, body = ms, el("e7", ms)
        relative = struct.pack(">h", ms - start)
        if dur is None:
            body += el("a3", bytes((0x80 | number,)) + relative + bytes((0x80 if key else 0,)) + data)
        else:
            body += el("a0", el("a1", bytes((0x80 | number,)) + relative + b"\0" + data), el("9b", int(dur * 1000)))
    clusters.append((start, body))
    clusters = [(ms, el("1f43b675", body)) for ms, body in clusters]
    for _ in range(3):                                  # the places depend on the table's own size
        here, cues = len(head) + (len(cues) if cues else 0), []
        for ms, body in clusters:
            cues.append(el("bb", el("b3", ms), el("b7", el("f7", 1), el("f1", here.to_bytes(8, "big")))))
            here += len(body)
        cues = el("1c53bb6b", *cues)
    segment = head + cues + b"".join(body for _ms, body in clusters)
    with open(path, "wb") as f:
        f.write(el("1a45dfa3", el("4286", 1), el("42f7", 1), el("42f2", 4), el("42f3", 8), el("4282", "matroska"), el("4287", 4), el("4285", 2)))
        f.write(bytes.fromhex("18538067") + _size(len(segment)) + segment)
    return path


# --------------------------------------------------------------- MPEG-TS --
def _crc(data):
    crc = 0xffffffff
    for b in data:
        crc ^= b << 24
        for _ in range(8):
            crc = (crc << 1 ^ (0x04c11db7 if crc & 0x80000000 else 0)) & 0xffffffff
    return crc


def ts(path, video, tracks, blu_ray=False):
    """VIDEO: MPEG-2 [(seconds, keyframe, data)]; TRACKS [{"kind": "pgs"|"dvb", "language", "packets": [(seconds, data[, sent])]}]. BLU_RAY: .m2ts."""
    count, out = {}, bytearray()

    def section(table, number, body):
        body = struct.pack(">HBBB", number, 0xc1, 0, 0) + body
        head = bytes((table,)) + struct.pack(">H", 0xb000 | len(body) + 4) + body
        return b"\0" + head + struct.pack(">I", _crc(head))

    def packets(pid, data, clock=None):
        first = True
        while data:
            field = b""
            if first and clock is not None:
                t = int(clock * 90000)
                field = b"\x10" + (t << 15 | 0x7e00).to_bytes(6, "big")
            room = 184 - (len(field) + 1 if field else 0)
            piece, data = data[:room], data[room:]
            if len(piece) < room and not field:
                room -= 1
                piece, data = (piece + data)[:room], (piece + data)[room:]
                fill = room - len(piece)
                field = (b"\0" + b"\xff" * (fill - 1)) if fill else b""
                adapt = bytes((len(field),)) + field
            elif field:
                field += b"\xff" * (room - len(piece))
                adapt = bytes((len(field),)) + field
            else:
                adapt = b""
            n = count[pid] = (count.get(pid, -1) + 1) & 15
            packet = b"\x47" + struct.pack(">H", (0x4000 if first else 0) | pid) + bytes(((0x30 if adapt else 0x10) | n,)) + adapt + piece
            assert len(packet) == 188, len(packet)
            out.extend((b"\0\0\0\0" if blu_ray else b"") + packet)
            first = False
    streams = b"\x02" + struct.pack(">HH", 0xe100, 0xf000)
    for i, track in enumerate(tracks):
        code = track.get("language", "und").encode()
        if track["kind"] == "pgs":
            kind, about = 0x90, b"\x0a\x04" + code + b"\0"
        else:
            kind, about = 0x06, b"\x59\x08" + code + b"\x10" + struct.pack(">HH", 1, 1)
        streams += bytes((kind,)) + struct.pack(">HH", 0xe000 | 0x200 + i, 0xf000 | len(about)) + about
    program = b"\x05\x04HDMV" if any(t["kind"] == "pgs" for t in tracks) else b""
    pat = section(0, 1, struct.pack(">HH", 1, 0xe020))
    pmt = section(2, 1, struct.pack(">HH", 0xe100, 0xf000 | len(program)) + program + streams)
    everything = [(at, 0, 0x100, data, at) for at, _key, data in video]
    for i, track in enumerate(tracks):
        everything += [((more or [at])[0], n + 1, 0x200 + i, data, at) for n, (at, data, *more) in enumerate(track["packets"])]
    ahead = 0.5
    for n, (_sent, _order, pid, data, at) in enumerate(sorted(everything, key=lambda e: e[:3])):
        moving = pid == 0x100
        if n % 10 == 0:
            packets(0, pat.ljust(184, b"\xff"))
            packets(0x20, pmt.ljust(184, b"\xff"))
        packets(pid, pes(0xe0 if moving else 0xbd, data, at + 1), at + 1 - ahead if moving else None)
    with open(path, "wb") as f:
        f.write(out)
    return path


def pgs_packets(at, parts, early=0.1):
    """A display set as a Blu-ray has it: a packet for each part, sent EARLY, the picture's own time only on the first.
    [(time, data, when it is sent)]"""
    return [(at if not i else at - early, segments([part]), at - early) for i, part in enumerate(parts)]


# --------------------------------------------------------------- MPEG-PS --
def vob(path, video, tracks):
    """VIDEO: MPEG-2; TRACKS: {number: [(seconds, spu)]}."""
    everything = [(at, 0, None, data) for at, _key, data in video]
    for number, subs in tracks.items():
        everything += [(at, 1, number, data) for at, data in subs]
    with open(path, "wb") as f:
        for at, _order, number, data in sorted(everything, key=lambda e: e[:2]):
            if number is not None:
                f.write(spu_packs(data, at + 0.5, number))
                continue
            first = True
            while data:
                piece, data = data[:2000], data[2000:]
                f.write(pack_head(at) + pes(0xe0, piece, at + 0.5 if first else None))
                first = False
        f.write(b"\0\0\1\xb9")
    return path


def ifo(path, languages, palette, sound=()):
    """The few fields of a VTS_xx_0.IFO that name the languages and colours. PALETTE: 16 (y, cr, cb)."""
    head = bytearray(b"DVDVIDEO-VTS".ljust(4096, b"\0"))
    struct.pack_into(">I", head, 0xcc, 1)               # where the table of programmes is, in sectors
    struct.pack_into(">H", head, 0x202, len(sound))
    for i, code in enumerate(sound):
        head[0x204 + 8 * i:0x208 + 8 * i] = b"\x04\x01" + code.encode()
    struct.pack_into(">H", head, 0x254, len(languages))
    for i, code in enumerate(languages):
        head[0x256 + 6 * i:0x25a + 6 * i] = b"\x01\0" + code.encode()
    struct.pack_into(">HHI", head, 2048, 1, 0, 0)
    struct.pack_into(">II", head, 2048 + 8, 0x81000000, 16)
    chain = 2048 + 16
    for i in range(len(languages)):
        head[chain + 0x1c + 4 * i:chain + 0x20 + 4 * i] = bytes((0x80 | i, i, i, i))
    for i, (y, cr, cb) in enumerate(palette):
        head[chain + 0xa4 + 4 * i:chain + 0xa8 + 4 * i] = bytes((0, y, cr, cb))
    with open(path, "wb") as f:
        f.write(head)
    return path


# ----------------------------------------------------------------- films --
def frames(Gst, coder, seconds, size, rate=10, pattern="black", more=""):
    """[(seconds, keyframe, data)] of a made picture. CODER: vp8enc ..., avenc_mpeg2video ..."""
    pipe = Gst.parse_launch("videotestsrc num-buffers=%d pattern=%s ! video/x-raw,width=%d,height=%d,framerate=%d/1%s ! videoconvert ! %s ! "
                            "appsink name=out sync=false" % (seconds * rate, pattern, size[0], size[1], rate, more, coder))
    out, sink = [], pipe.get_by_name("out")
    pipe.set_state(Gst.State.PLAYING)
    while True:
        sample = sink.emit("try-pull-sample", 20 * Gst.SECOND)
        if sample is None:
            break
        buf = sample.get_buffer()
        ok, info = buf.map(Gst.MapFlags.READ)
        at = sample.get_segment().to_stream_time(Gst.Format.TIME, buf.pts)      # (some encoders begin at 1000 hours)
        out.append((at / S, not buf.has_flags(Gst.BufferFlags.DELTA_UNIT), bytes(info.data)))
        buf.unmap(info)
    pipe.set_state(Gst.State.NULL)
    assert len(out) >= seconds * rate - 2, len(out)
    return out


VP8 = "vp8enc deadline=1 cpu-used=8 keyframe-max-dist=10"
MPEG2 = "avenc_mpeg2video gop-size=10 max-bframes=0 bitrate=2000000"


def words(text, size, shades=4):
    """TEXT drawn as subtitles of discs are: 0 see-through, 1 black (the outline), up to SHADES - 1, white.
    -> (width, height, pixels)"""
    import cairo
    lines = text.split("\n")
    probe = cairo.Context(cairo.ImageSurface(cairo.FORMAT_A8, 1, 1))
    probe.select_font_face("sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
    probe.set_font_size(size)
    widths = [probe.text_extents(line).x_advance for line in lines]
    width, height = int(max(widths) + size), int(size * 1.25 * len(lines) + size * 0.3)
    layers = []
    for fill in (False, True):
        surface = cairo.ImageSurface(cairo.FORMAT_A8, width, height)
        cr = cairo.Context(surface)
        cr.set_font_face(probe.get_font_face())
        cr.set_font_size(size)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.set_line_width(size / 7)
        for i, line in enumerate(lines):
            cr.move_to((width - widths[i]) / 2, size * (1.05 + 1.25 * i))
            cr.text_path(line)
            cr.fill() if fill else cr.stroke()
        surface.flush()
        layers.append((bytes(surface.get_data()), surface.get_stride()))
    pixels = bytearray(width * height)
    (outline, step), (inside, _step) = layers
    for y in range(height):
        for x in range(width):
            white = inside[y * step + x]
            if white > 32 or outline[y * step + x] > 127:
                pixels[y * width + x] = 1 + (white * (shades - 2) + 127) // 255
    return width, height, bytes(pixels)


GREYS = {0: (16, 128, 128, 0), 1: (16, 128, 128, 255), 2: (125, 128, 128, 255), 3: (235, 128, 128, 255)}


def main(folder):
    import gi
    gi.require_version("Gst", "1.0")
    from gi.repository import Gst
    Gst.init(None)
    os.makedirs(folder, exist_ok=True)
    into = lambda name: os.path.join(folder, name)                                          # noqa: E731

    def talk(canvas, size, start, count, lang):
        """[(from, to, x, y, width, height, pixels)]: a line every four seconds, on for three."""
        out = []
        for n in range(count):
            w, h, pixels = words("%s, line %d\nof a film made for a test" % (lang, n + 1), size)
            out.append((start + 4 * n, start + 4 * n + 3, (canvas[0] - w) // 2 & ~1, canvas[1] - h - canvas[1] // 18 & ~1, w, h, pixels))
        return out

    def blu(lines, canvas):
        out = []
        for n, (at, to, x, y, w, h, pixels) in enumerate(lines):
            out.append((at, pgs_set(canvas, [(0, x, y)], [(0, w, h, pixels)], GREYS, number=2 * n)))
            out.append((to, pgs_set(canvas, state=0, number=2 * n + 1)))
        return out

    def dvd(lines, **more):
        return [(at, spu(x, y, w, h, pixels, (0, 0, 6, 1), seconds=to - at, **more)) for at, to, x, y, w, h, pixels in lines]
    smooth = "smpte"
    hd, wide = (1920, 1080), (1920, 800)
    film = frames(Gst, VP8, 30, wide, pattern=smooth)
    pgs = [{"codec": "S_HDMV/PGS", "language": code, "packets": [(at, None, segments(p)) for at, p in blu(talk(hd, 54, 2, 7, name), hd)]}
           for code, name in (("eng", "English"), ("ger", "Deutsch"))]
    mkv(into("Blu-ray wide.mkv"), film, wide, pgs)
    mkv(into("No subtitles inside.mkv"), film, wide, [])
    with open(into("No subtitles inside.en.sup"), "wb") as f:
        f.write(sup(blu(talk(hd, 54, 2, 7, "Beside it"), hd)))
    pal = (720, 576)
    lines = [dvd(talk(pal, 30, 2, 7, name)) for name in ("English", "Nederlands")]
    old = frames(Gst, MPEG2, 30, pal, pattern=smooth, more=",pixel-aspect-ratio=64/45")
    mkv(into("DVD.mkv"), old, pal, [{"codec": "S_VOBSUB", "language": code, "private": idx_head(), "packets": [(at, 3.0, one) for at, one in subs]}
                                    for code, subs in zip(("eng", "dut"), lines)], codec="V_MPEG2", display=(1024, 576))
    mkv(into("Rip.mkv"), frames(Gst, VP8, 30, (1280, 536), pattern=smooth), (1280, 536), [])
    vobsub(folder, "Rip", [("en", lines[0]), ("nl", lines[1])])
    vob(into("VTS_01_1.VOB"), old, {0: lines[0], 1: lines[1]})
    ifo(into("VTS_01_0.IFO"), ["en", "nl"], [(16, 128, 128), (235, 128, 128)] + [(125, 128, 128)] * 14)
    vob(into("alone.vob"), old, {0: lines[0]})
    full = frames(Gst, MPEG2, 30, (1280, 720), pattern=smooth)
    ts(into("Blu-ray.m2ts"), full, [{"kind": "pgs", "language": "eng", "packets": [
        p for at, parts in blu(talk(hd, 54, 2, 7, "English"), hd) for p in pgs_packets(at, parts)]}], blu_ray=True)
    clut = {n: (y, cr, cb, 255 - a) for n, (y, cr, cb, a) in GREYS.items()}
    ts(into("Television.ts"), old, [{"kind": "dvb", "language": "eng", "packets": [
        (at, dvb_set(x, y, w, h, pixels, clut, seconds=3)) for at, _to, x, y, w, h, pixels in talk(pal, 30, 2, 7, "Television")]}])


if __name__ == "__main__":
    main(sys.argv[1])
