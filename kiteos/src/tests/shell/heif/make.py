#!/usr/bin/python3
"""Makes iphone.heic: a made-up photo as an iPhone writes one, HEVC tiles in a grid, turned by an "irot", with a
small picture of its own. Needs GStreamer's x265enc. make.py OUT WIDTH HEIGHT QUARTERS [bare: without the small one]"""
import struct
import sys

import gi

gi.require_version("Gst", "1.0")
gi.require_version("GstApp", "1.0")
from gi.repository import Gst, GstApp  # noqa: E402,F401
from PIL import Image, ImageChops, ImageDraw  # noqa: E402

T = 512
Gst.init(None)
out, W, H, turn = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
cols, rows = -(-W // T), -(-H // T)
n = cols * rows


def box(kind, data, full=None):
    if full is not None:
        data = struct.pack(">I", full) + data
    return struct.pack(">I4s", 8 + len(data), kind) + data


def encode(pictures, w, h):
    """([their bytes], the hvcC box's) of I420 pictures of one size."""
    p = Gst.parse_launch('appsrc name=s format=time caps=video/x-raw,format=I420,width=%d,height=%d,framerate=1/1 ! x265enc option-string="keyint=1:bframes=0:crf=30:log-level=none:min-cu-size=8" ! h265parse ! video/x-h265,stream-format=hvc1,alignment=au ! appsink name=k sync=false max-buffers=99' % (w, h))
    s, k = p.get_by_name("s"), p.get_by_name("k")
    p.set_state(Gst.State.PLAYING)
    for i, data in enumerate(pictures):
        b = Gst.Buffer.new_wrapped(data)
        b.pts, b.duration = i * Gst.SECOND, Gst.SECOND
        s.push_buffer(b)
    s.end_of_stream()
    out, box_ = [], b""
    while len(out) < len(pictures):
        m = k.pull_sample()
        box_ = bytes(m.get_caps().get_structure(0).get_value("codec_data").map(Gst.MapFlags.READ)[1].data)
        out.append(bytes(m.get_buffer().map(Gst.MapFlags.READ)[1].data))
    p.set_state(Gst.State.NULL)
    return out, box_


def i420(picture):
    w, h = picture.size
    return picture.tobytes() + bytes([110]) * (w * h // 4) + bytes([150]) * (w * h // 4)


size = (cols * T, rows * T)
lum = ImageChops.add(Image.linear_gradient("L").resize(size), Image.effect_noise(size, 3), 2)
draw = ImageDraw.Draw(lum)
draw.rectangle((W // 50, W // 50, W // 4, W // 4), fill=235)            # the top left corner is bright, before it is turned
draw.ellipse((W * 2 // 5, H // 3, W * 2 // 3, H * 2 // 3), fill=40)
tiles, hv = encode([i420(lum.crop((c * T, r * T, c * T + T, r * T + T))) for r in range(rows) for c in range(cols)], T, T)
(thumb,), thv = encode([i420(lum.crop((0, 0, W, H)).resize((320, 240)))], 320, 240)
grid = struct.pack(">BBBBHH", 0, 0, rows - 1, cols - 1, W, H)
parts = tiles + [grid] + ([thumb] if len(sys.argv) < 6 else [])
N = len(parts)


def infe(i, kind, hidden):
    return box(b"infe", struct.pack(">HH4s", i, 0, kind) + b"\0", (2 << 24) | hidden)


iinf = box(b"iinf", struct.pack(">H", N) + b"".join(infe(i + 1, b"grid" if i == n else b"hvc1", int(i != n)) for i in range(N)), 0)
iref = box(b"iref", box(b"dimg", struct.pack(">HH", n + 1, n) + b"".join(struct.pack(">H", i + 1) for i in range(n))) +
           (box(b"thmb", struct.pack(">HHH", n + 2, 1, n + 1)) if N > n + 1 else b""), 0)
props = box(b"hvcC", hv) + box(b"ispe", struct.pack(">II", T, T), 0) + box(b"ispe", struct.pack(">II", W, H), 0) + \
    box(b"irot", bytes([turn])) + box(b"hvcC", thv) + box(b"ispe", struct.pack(">II", 320, 240), 0)
ipma = box(b"ipma", struct.pack(">I", N) + b"".join(struct.pack(">HBBB", i + 1, 2, 0x81, 0x02) for i in range(n)) +
           struct.pack(">HBBB", n + 1, 2, 0x03, 0x84) + (struct.pack(">HBBBB", n + 2, 3, 0x85, 0x06, 0x84) if N > n + 1 else b""), 0)


def meta(at):
    where = b""
    for i, part in enumerate(parts):
        where += struct.pack(">HHHII", i + 1, 0, 1, at, len(part))
        at += len(part)
    return box(b"meta", box(b"hdlr", b"\0" * 4 + b"pict" + b"\0" * 13, 0) + box(b"pitm", struct.pack(">H", n + 1), 0) +
               box(b"iloc", struct.pack(">BBH", 0x44, 0, N) + where, 0) + iinf + iref + box(b"iprp", box(b"ipco", props) + ipma), 0)


ftyp = box(b"ftyp", b"heic\0\0\0\0mif1heic")
with open(out, "wb") as f:
    f.write(ftyp + meta(len(ftyp) + len(meta(0)) + 8) + box(b"mdat", b"".join(parts)))
