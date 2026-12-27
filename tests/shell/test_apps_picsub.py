"""Subtitles that are pictures: kiteapps/picsub.py and picfile.py, by pixels and with damaged files (no GStreamer)."""
import os
import random
import struct
import sys
import time
import tracemalloc

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.join(HERE, "..", "..", "packages", "kite-shell")
sys.path.insert(0, os.path.join(SHELL, "usr", "lib", "kite", "apps"))
sys.path.insert(0, HERE)

import picfilms as make  # noqa: E402
from kiteapps import picfile, picsub, videodata  # noqa: E402

S = picsub.SECOND
HD, PAL = (1920, 1080), (720, 576)
BOX = make.block(12, 8, (2, [(12, 0)]), (4, [(3, 0), (5, 1), (3, 2), (1, 0)]), (2, [(12, 0)]))      # 8 x 4 can be seen, at 3, 2
SHADES = {0: (16, 128, 128, 0), 1: (235, 128, 128, 255), 2: (81, 240, 90, 128)}
RGB = [tuple(c.to_bytes(3, "big")) for c in make.PALETTE]


def dots(part):
    """{(r, g, b, alpha)} in lines, colours times alpha."""
    data, wide = part.argb(), part.width
    return [[(data[i + 2], data[i + 1], data[i], data[i + 3]) for i in range(y * wide * 4, (y + 1) * wide * 4, 4)] for y in range(part.height)]


def told(steps):
    return [s for s in steps if s is not None]


def one(steps):
    assert len(steps) == 1, steps
    return steps[0]


# ------------------------------------------------------------- decoders --
def test_colours():
    assert picsub.rgb(16, 128, 128) == (0, 0, 0) and picsub.rgb(235, 128, 128, True) == (255, 255, 255)
    assert picsub.rgb(81, 240, 90) == (254, 0, 0)                       # red, as DVDs have it
    assert picsub.rgb(63, 240, 102, True) == (255, 1, 0)                # and as Blu-rays do
    assert picsub.rgb(81, 240, 90, True) != picsub.rgb(81, 240, 90)


def test_a_blu_ray_picture_by_its_pixels():
    data = make.segments(make.pgs_set(HD, [(7, 100, 900)], [(7, 12, 8, BOX)], SHADES))
    step = one(picsub.Pgs().feed(data, 5 * S))
    part = one(step.picture.parts)
    assert (step.start, step.picture.canvas) == (5 * S, HD)
    assert (part.x, part.y, part.width, part.height) == (103, 902, 8, 4)                    # without its see-through edges
    red = picsub.rgb(81, 240, 90, True)
    assert dots(part) == [[(255, 255, 255, 255)] * 5 + [tuple(c * 128 // 255 for c in red) + (128,)] * 3] * 4


def test_blu_ray_pictures_stay_fade_and_end():
    reader = picsub.Pgs()
    assert one(reader.feed(make.segments(make.pgs_set(HD, [(0, 0, 0)], [(0, 12, 8, BOX)], SHADES)), S)).picture
    faded = {n: (y, cr, cb, a // 2) for n, (y, cr, cb, a) in SHADES.items()}
    step = one(reader.feed(make.segments(make.pgs_set(HD, [(0, 0, 0)], palette=faded, state=0)), 2 * S))      # colours only
    assert dots(step.picture.parts[0])[0][0] == (127, 127, 127, 127)
    assert one(reader.feed(make.segments(make.pgs_set(HD, [(0, 50, 60, (3, 2, 5, 4))], state=0)), 3 * S)).picture.parts[0].width == 5       # cut
    assert one(reader.feed(make.segments(make.pgs_set(HD, state=0)), 4 * S)).picture is None
    lost = one(reader.feed(make.segments(make.pgs_set(HD, [(0, 0, 0)], state=0x80)), 5 * S))     # an epoch forgets all
    assert lost.picture is None and not lost.sure


def test_blu_ray_two_objects_and_pieces():
    parts = make.pgs_set(HD, [(0, 10, 20), (1, 10, 1000)], [(0, 12, 8, BOX), (1, 12, 8, BOX)], SHADES, split=20)
    assert sum(kind == 0x15 for kind, _body in parts) > 4
    reader, steps = picsub.Pgs(), []
    for part in parts:                                  # one packet each, as in an .m2ts
        steps += reader.feed(make.segments([part]), S if part[0] == 0x16 else None)
    assert [(p.x, p.y) for p in one(steps).picture.parts] == [(13, 22), (13, 1002)]


def test_a_jump_into_an_epoch_is_mended_by_what_came_before():
    begin = make.segments(make.pgs_set(HD, [(0, 0, 0)], [(0, 12, 8, BOX)], SHADES))
    again = make.segments(make.pgs_set(HD, [(0, 300, 0)], state=0))
    late, before = picsub.Pgs(), picsub.Pgs()
    line = picsub.Timeline()
    line.add(late.feed(again, 9 * S))
    assert not line.knows(9 * S)
    before.feed(begin, S)
    line.add(late.learn(before))
    assert line.knows(9 * S) and line.at(9 * S)[0].picture.parts[0].x == 303


def test_a_dvd_picture_by_its_pixels():
    data = make.spu(200, 400, 12, 8, BOX, shades=(0, 1, 2, 3), alphas=(0, 15, 8, 0), seconds=2, begin=0.5)
    begin, end = picsub.Dvd(RGB, PAL).feed(data, 10 * S)
    assert abs(begin.start - 10.5 * S) < S // 80 and abs(end.start - 12 * S) < S // 80 and end.picture is None
    part = one(begin.picture.parts)
    assert (part.x, part.y, part.width, part.height) == (203, 402, 8, 4)
    assert dots(part) == [[(255, 255, 255, 255)] * 5 + [(136, 0, 0, 136)] * 3] * 4


def test_a_dvd_picture_in_pieces_with_a_fade():
    data = make.spu(0, 0, 12, 8, BOX, alphas=(0, 15, 15, 0), seconds=2, fade=[(1.0, (0, 9, 9, 0)), (1.5, (0, 3, 3, 0))])
    reader = picsub.Dvd(RGB, PAL)
    assert reader.feed(data[:30], S) == [] and reader.feed(data[30:50], None) == []
    steps = reader.feed(data[50:], None)
    assert [dots(s.picture.parts[0])[0][0][3] if s.picture else None for s in steps] == [255, 153, 51, None]
    assert steps[0].picture.parts[0].pixels is steps[1].picture.parts[0].pixels             # the pixels are there once


def test_a_dvd_without_its_end_or_colours():
    data = make.spu(0, 0, 12, 8, BOX, alphas=(0, 15, 15, 15), seconds=0)
    assert one(picsub.Dvd(None, PAL).feed(data, S, 3 * S)).end == 4 * S                     # the film's own length
    step = one(picsub.Dvd().feed(data, S))
    assert step.end is None and step.picture.canvas is None
    assert [dots(step.picture.parts[0])[0][n][:3] for n in (0, 5)] == [(0, 0, 0), (128, 128, 128)]      # guessed, as ffmpeg does


def test_what_lies_far_apart_moves_apart():
    pixels = make.block(12, 300, (4, [(12, 1)]), (292, [(12, 0)]), (4, [(12, 1)]))
    step = picsub.Dvd(RGB, PAL).feed(make.spu(100, 200, 12, 300, pixels), S)[0]
    assert [(p.y, p.height) for p in step.picture.parts] == [(200, 4), (496, 4)]


@pytest.mark.parametrize("depth", (2, 4, 8))
def test_a_television_picture_by_its_pixels(depth):
    clut = {0: (0, 0, 0, 255), 1: (235, 128, 128, 0), 2: (81, 240, 90, 127)}
    wide = make.block(400, 8, (8, [(300, 1), (60, 0), (40, 2)]))
    step = one(picsub.Dvb().feed(make.dvb_set(100, 500, 400, 8, wide, clut, depth, seconds=3), S))
    part = one(step.picture.parts)
    assert step.end == 4 * S and (part.x, part.y, part.width, part.height) == (100, 500, 400, 8) and step.picture.canvas == PAL
    row = dots(part)[5]
    assert row[0] == row[299] == (255, 255, 255, 255) and row[300][3] == row[359][3] == 0 and row[360] == row[399] == (127, 0, 0, 128)


def test_television_pages():
    clut = {1: (235, 128, 128, 0)}
    box = make.block(12, 8, (8, [(12, 1)]))
    reader = picsub.Dvb()
    assert one(reader.feed(make.dvb_set(0, 0, 12, 8, box, clut, canvas=HD, page=1), S)).picture.canvas == HD
    assert reader.feed(make.dvb_set(0, 0, 12, 8, box, clut, page=2), 2 * S) == []           # another language in the same stream
    assert one(reader.feed(make.dvb_set(0, 0, 12, 8, box, clut, page=1, show=False), 3 * S)).picture is None


# ------------------------------------------------------------- damage --
def samples():
    clut = {n: (y, cr, cb, 255 - a) for n, (y, cr, cb, a) in SHADES.items()}
    return [(picsub.Pgs, make.segments(make.pgs_set(HD, [(0, 5, 5), (1, 9, 900, (1, 1, 5, 5))], [(0, 12, 8, BOX), (1, 12, 8, BOX)], SHADES))),
            (lambda: picsub.Dvd(RGB, PAL), make.spu(3, 5, 12, 8, BOX, fade=[(1, (0, 3, 3, 3))])),
            (picsub.Dvd, make.spu(3, 5, 12, 8, BOX, fade=[(1, (0, 3, 3, 3))]))] + [
            (picsub.Dvb, make.dvb_set(3, 5, 12, 8, BOX, clut, depth, canvas=HD)) for depth in (2, 4, 8)]


def draw(steps):
    for step in steps:
        for part in step.picture.parts if step.picture else ():
            assert len(part.pixels) == part.width * part.height and len(part.argb()) == 4 * len(part.pixels)
        if step.picture:
            picsub.place(step.picture, (720, 576, 16 / 9), (960, 600), 500)


@pytest.mark.parametrize("which", range(6))
def test_damaged_data_never_raises(which):
    dice = random.Random(which)
    new, data = samples()[which]
    for turn in range(1500):
        reader, bad = new(), bytearray(data)
        for _ in range(dice.randint(1, 6)):
            at = dice.randrange(len(bad))
            if dice.random() < 0.7:
                bad[at] = dice.choice((0, 1, 0x7f, 0x80, 0xff, dice.randrange(256)))
            elif dice.random() < 0.5:
                del bad[at:at + dice.randint(1, 9)]
            else:
                bad[at:at] = bytes(dice.randrange(256) for _ in range(dice.randint(1, 9)))
        draw(reader.feed(bytes(bad), S, S))
        draw(reader.feed(bytes(bad[:dice.randrange(len(bad) + 1)]), None))
        draw(reader.feed(data, 2 * S))


def memory(work):
    tracemalloc.start()
    begun = time.monotonic()
    try:
        kept = work()
        return tracemalloc.get_traced_memory()[1], time.monotonic() - begun, kept
    finally:
        tracemalloc.stop()


def test_hostile_blu_ray_data_takes_neither_memory_nor_time():
    for wide, high in ((65535, 65535), (1920, 1080)):
        canvas = struct.pack(">HHBHBBBB", wide, high, 16, 0, 0x80, 0, 0, 1) + struct.pack(">HBBHH", 0, 0, 0, 0, 0)
        size = b"\xff\xff\xff" + struct.pack(">HH", 20000, 20000)
        far = make.segments([(0x16, canvas), (0x15, struct.pack(">HBB", 0, 0, 0xc0) + size + b"\0\xff\xff\1" * 9), (0x80, b"")])
        most, _took, steps = memory(lambda far=far: picsub.Pgs().feed(far, S))
        assert one(steps).picture is None and most < 1 << 20

    def objects():
        reader = picsub.Pgs()
        for n in range(700):                            # without end, 60 KB each
            reader.feed(make.segments([(0x15, struct.pack(">HBB", n, 0, 0x80) + b"\0\xff\xff" + struct.pack(">HH", 4096, 2304) + b"\1" * 60000)]), S)
            reader.feed(make.segments([(0x15, struct.pack(">HBB", n, 0, 0) + b"\1" * 60000)]), S)
        endless = picsub.Pgs()                          # and one that never ends
        for n in range(1000):
            endless.feed(make.segments([(0x15, struct.pack(">HBB", 0, 0, 0 if n else 0x80) + b"\0\xff\xff" + struct.pack(">HH", 1920, 1080) + b"\1" * 60000)]), S)
        assert endless.objects[0].data and len(endless.objects[0].data) <= picsub.STORED
        return reader
    most, _took, reader = memory(objects)
    assert most < 2.5 * picsub.STORED and len(reader.objects) <= picsub.OBJECTS

    big = make.pgs_set((4096, 2304), [(0, 0, 0)] * 9, [(0, 4096, 2304, b"")], {1: (235, 128, 128, 255)})
    big = [(k, b[:11] + (b"\0\x7f\xff\1" + b"\0\0") * 2304 if k == 0x15 else b) for k, b in big]
    many = make.segments(big + [p for p in big if p[0] in (0x16, 0x80)] * 400)

    def pictures():
        line = picsub.Timeline()
        line.add(picsub.Pgs().feed(many, S))
        return line
    most, took, _line = memory(pictures)
    assert most < 400 << 20 and took < 30


def test_hostile_dvd_data_takes_neither_memory_nor_time():
    orders = b""
    for n in range(2900):                               # another area each time, all of 4096 x 2304
        body = b"\x05\x00\x0f\xff\x00\x08\xff" + b"\x06\0\4\0\4" + b"\x04\xff\xff" + b"\x01\xff"
        orders += struct.pack(">HH", n, 4 + len(orders) + 4 + len(body)) + body
    data = (struct.pack(">HH", 4 + len(orders), 4) + orders)[:65535]
    data = struct.pack(">H", len(data)) + data[2:]
    most, took, steps = memory(lambda: picsub.Dvd(RGB, PAL).feed(data, S))
    assert most < 400 << 20 and took < 20 and len(steps) <= picsub.SEQUENCES


def test_hostile_television_data_takes_neither_memory_nor_time():
    def segment(kind, body):
        return b"\x0f" + struct.pack(">BHH", kind, 1, len(body)) + body
    regions = b"".join(segment(0x11, struct.pack(">BBHHBBBB", n, 8, 4096, 2304, 0x6c, 0, 0, 0) + struct.pack(">HHH", 1, 0, 0) * 900) for n in range(200))
    page = segment(0x10, b"\5\x08" + b"".join(struct.pack(">BBHH", n % 256, 0, 0, 0) for n in range(900)))
    things = segment(0x13, struct.pack(">HBHH", 1, 0, 60000, 0) + b"\x11" + b"\x12" * 59999) * 40
    most, took, _steps = memory(lambda: picsub.Dvb().feed(b"\x20\0" + page + regions + things, S))
    assert most < 400 << 20 and took < 30


# ------------------------------------------------------------- the time --
def test_the_timeline():
    line, picture = picsub.Timeline(), picsub.Picture(None, [])
    line.add([picsub.Step(2 * S, picture), picsub.Step(5 * S, None), picsub.Step(8 * S, picture, 9 * S)])
    assert line.at(S)[0] is None and line.at(S)[2] == 2 * S and not line.knows(S)
    assert line.at(3 * S)[0].picture is picture and line.at(3 * S)[2] == 5 * S
    assert line.at(6 * S)[0] is None and line.knows(6 * S) and line.at(6 * S)[2] == 8 * S
    assert line.at(8 * S)[2] == 9 * S and line.at(9 * S)[::2] == (None, None)
    line.add([picsub.Step(2 * S, None)])
    assert line.at(3 * S)[0] is None and len(line.steps) == 3
    line.forget(6 * S)
    assert [s.start for s in line.steps] == [5 * S, 8 * S]
    line.add([picsub.Step(n * S, picture) for n in range(20, 6000)])
    assert len(line.steps) == picsub.KEPT


# ----------------------------------------------------------- the place --
def part(x, y, width, height):
    return picsub.Part(x, y, width, height, b"", ())


def near(one, other):
    return all(abs(a - b) < 0.6 for a, b in zip(one, other))


def test_places_in_the_window():
    low = picsub.Picture(HD, [part(660, 950, 600, 60)])
    full = (1920, 1080, 16 / 9)
    assert near(picsub.place(low, full, (1920, 1080))[0], (660, 950, 600, 60))
    assert near(picsub.place(low, full, (960, 600))[0], (330, 30 + 475, 300, 30))           # black above and below
    assert near(picsub.place(low, full, (960, 600), 520)[0], (330, 490, 300, 30))           # over the controls
    # a film without its black bars: as large as it was made, in the bar where there is one, else moved in
    wide = (1920, 800, 2.4)
    assert near(picsub.place(low, wide, (1920, 1080))[0], (660, 950, 600, 60))
    assert near(picsub.place(low, wide, (1920, 800))[0], (660, 800 - 16 - 60, 600, 60))
    assert near(picsub.place(low, (1280, 534, 1280 / 534), (1920, 1080))[0], (660, 950, 600, 60))
    # both halves by themselves
    two = picsub.Picture(HD, [part(660, 20, 600, 60), part(660, 1000, 600, 60)])
    top, bottom = picsub.place(two, wide, (1920, 800))
    assert near(top, (660, 16, 600, 60)) and near(bottom, (660, 724, 600, 60))
    # a small window: the beginning is seen
    assert picsub.place(picsub.Picture(HD, [part(0, 500, 1920, 580)]), full, (360, 200), 60)[0][1] >= 0


def test_the_pixels_of_a_dvd_are_not_square():
    low = picsub.Picture(PAL, [part(180, 480, 360, 48)])
    assert near(picsub.place(low, (720, 576, 16 / 9), (1920, 1080))[0], (480, 900, 960, 90))
    assert near(picsub.place(low, (720, 576, 4 / 3), (1920, 1080))[0], (240 + 360, 900, 720, 90))
    # copied to a film of other pixels, its bars cut away
    assert near(picsub.place(low, (1280, 536, 1280 / 536), (1920, 1080))[0], (480, 900, 960, 90))
    unknown = picsub.Picture(None, low.parts)
    assert near(picsub.place(unknown, (720, 576, 16 / 9), (1920, 1080))[0], (480, 900, 960, 90))
    television = picsub.Picture(HD, [part(0, 0, 1920, 1080)], True)
    assert near(picsub.place(television, (1440, 1080, 16 / 9), (960, 540))[0], (0, 0, 960, 540))


# ------------------------------------------------------------- the files --
def test_a_vobsub_pair(tmp_path):
    idx = make.vobsub(str(tmp_path), "film", [("en", [(1, make.spu(0, 0, 12, 8, BOX, seconds=1)), (4, make.spu(0, 0, 12, 8, BOX, seconds=1))]),
                                              ("nl", [(2, make.spu(100, 0, 12, 8, BOX, seconds=1))])])
    assert picfile.is_picture(idx) and picfile.is_picture(str(tmp_path / "film.sub"))
    assert picfile.tracks(idx) == ([("en", 0), ("nl", 1)], 0)
    steps = list(picfile.reader(idx).steps(0, 0))
    assert [round(s.start / S) for s in steps] == [1, 2, 4, 5] and dots(steps[0].picture.parts[0])[0][0] == (255, 255, 255, 255)
    assert [s.picture.parts[0].x for s in picfile.reader(idx).steps(1, 9 * S) if s.picture] == [103]
    os.remove(idx)                                      # without the .idx: the .sub's own times
    assert picfile.tracks(str(tmp_path / "film.sub")) == ([("", 0), ("", 1)], 0)
    assert [round(s.start / S) for s in picfile.reader(str(tmp_path / "film.sub")).steps(0, 4 * S)] == [4, 5]


def test_an_idx_of_a_large_picture(tmp_path):
    """One subtitle over many packs, the other language between them."""
    noise = bytes(random.Random(3).choices((0, 1, 2, 3), k=300 * 60))
    long = make.spu(10, 10, 300, 60, noise)
    assert len(long) > 6000
    idx = make.vobsub(str(tmp_path), "a", [("en", [(1, long)])])
    part = next(picfile.reader(idx).steps(0, 0)).picture.parts[0]
    assert part.pixels == noise


def test_an_idx_that_is_late(tmp_path):
    idx = make.vobsub(str(tmp_path), "a", [("en", [(1, make.spu(0, 0, 12, 8, BOX))])])
    with open(idx) as f:
        text = f.read()
    with open(idx, "w") as f:
        f.write(text.replace("index: 0\n", "index: 0\ndelay: 00:00:02:500\n").replace("langidx: 0", "langidx: 7\ntime offset: 250"))
    assert next(picfile.reader(idx).steps(0, 0)).start == 3.75 * S


def test_a_sup(tmp_path):
    path = str(tmp_path / "film.sup")
    sets = [(1, make.pgs_set(HD, [(0, 0, 0)], [(0, 12, 8, BOX)], SHADES)), (3, make.pgs_set(HD, [(0, 200, 0)], state=0)), (5, make.pgs_set(HD, state=0)),
            (7, make.pgs_set(HD, [(0, 400, 0)], [(0, 12, 8, BOX)], SHADES))]
    with open(path, "wb") as f:
        f.write(make.sup(sets))
    assert picfile.tracks(path) == ([("", 0)], 0)
    steps = told(picfile.reader(path).steps(0, 4 * S))                                       # the epoch began before
    assert [(s.start // S, s.picture and s.picture.parts[0].x) for s in steps] == [(3, 203), (5, None), (7, 403)]


def test_a_file_in_which_nothing_can_be_read_says_so(tmp_path):
    (tmp_path / "alone.idx").write_text(make.idx_head())
    (tmp_path / "bad.sup").write_bytes(b"no such thing")
    good = make.vobsub(str(tmp_path), "good", [("en", [(1, make.spu(0, 0, 12, 8, BOX))])])
    for path, failed in ((str(tmp_path / "alone.idx"), True), (str(tmp_path / "bad.sup"), True), (str(tmp_path / "none.sup"), True), (good, False)):
        came = []
        pictures = picfile.PictureFile(path, None, lambda came=came: came.append(1))
        pictures.jump(100 * S)
        end = time.monotonic() + 5
        while not came and time.monotonic() < end:
            time.sleep(0.01)
        assert came and pictures.failed is failed, path


def test_a_file_is_read_ahead_in_pieces(tmp_path):
    path = str(tmp_path / "film.sup")
    with open(path, "wb") as f:
        f.write(make.sup([(n, make.pgs_set(HD, [(0, n, 0)], [(0, 12, 8, BOX)], SHADES)) for n in range(1, 400)]))
    came = []
    pictures = picfile.PictureFile(path, None, lambda: came.append(1))

    def until(what):
        end = time.monotonic() + 10
        while not what() and time.monotonic() < end:
            time.sleep(0.01)
        return what()
    for now in (0, 200 * S, 50 * S):
        pictures.jump(now)
        assert until(lambda now=now: not pictures.working and pictures.timeline.after(now) >= picfile.AHEAD)
        assert len(pictures.timeline.steps) <= picfile.AHEAD + 1
    assert pictures.timeline.at(50 * S)[0].picture.parts[0].x == 53 and pictures.number == 0 and came
    pictures.tidy(53 * S)
    pictures.more(53 * S)
    assert until(lambda: pictures.timeline.after(53 * S) >= picfile.AHEAD)
    os.remove(path)
    pictures.close()
    gone = picfile.PictureFile(path, 0, lambda: came.append(2))
    gone.jump(0)
    assert until(lambda: 2 in came) and not gone.timeline.steps


def seconds_of_work(work):
    begun = time.process_time()
    work()
    return time.process_time() - begun


def wrong_idx(folder, places):
    """An .idx of many PLACES, and a .sub of 6 MB in which there is nothing for it."""
    empty = make.pack_head(0) + b"\0\0\1\xbe" + struct.pack(">H", 2028) + b"\xff" * 2028
    with open(str(folder / "a.sub"), "wb") as f:
        f.write(empty * 3000)
    with open(str(folder / "a.idx"), "w") as f:
        f.write(make.idx_head() + "id: en, index: 0\n" + "".join(
            "timestamp: %02d:%02d:%02d:000, filepos: 000000000\n" % (n // 3600, n // 60 % 60, n % 60) for n in range(places)))
    return str(folder / "a.idx")


def test_an_idx_with_nothing_at_its_places_is_given_up(tmp_path, monkeypatch):
    """It kept a whole core busy until the window was closed (audit, 27 December 2026)."""
    path = wrong_idx(tmp_path, 5000)
    pictures = picfile.PictureFile(path, 0, lambda: None)
    begun = time.monotonic()
    pictures.jump(0)
    while pictures.working and time.monotonic() - begun < 20:
        time.sleep(0.01)
    assert not pictures.working and time.monotonic() - begun < 5
    monkeypatch.setattr(picfile, "MISSES", 10 ** 9)     # and at the change of film, whatever it finds
    pictures = picfile.PictureFile(path, 0, lambda: None)
    pictures.jump(0)
    time.sleep(0.2)
    assert pictures.working
    pictures.close()
    time.sleep(0.2)
    assert not pictures.working and seconds_of_work(lambda: time.sleep(0.3)) < 0.1


def test_reading_can_be_stopped_and_is_done_once(tmp_path):
    (tmp_path / "a.sup").write_bytes((b"PG" + b"\0" * 8 + b"\x80\0\0") * 400000)
    empty = make.pack_head(0) + b"\0\0\1\xbe" + struct.pack(">H", 2028) + b"\xff" * 2028
    (tmp_path / "b.sub").write_bytes(empty * 20000)
    for name in ("a.sup", "b.sub"):
        asked = []
        assert picfile.tracks(str(tmp_path / name), lambda: asked.append(1) or len(asked) > 2) == ([], 0) and len(asked) == 3
        assert picfile.reader(str(tmp_path / name)) is picfile.reader(str(tmp_path / name))
    os.mkfifo(str(tmp_path / "c.sup"))
    os.mkfifo(str(tmp_path / "d.sub"))
    assert picfile.tracks(str(tmp_path / "c.sup")) == ([], 0) and not picfile.is_picture(str(tmp_path / "d.sub"))


def test_tiny_television_objects_cost_little():
    """65 KB of them for 60 regions held the film's thread up for 0.7 s."""
    def segment(kind, body):
        return b"\x0f" + struct.pack(">BHH", kind, 1, len(body)) + body
    regions = b"".join(segment(0x11, struct.pack(">BBHHBBBB", n, 8, 16, 16, 0x48, 0, 0, 0) + struct.pack(">HHH", 1, 0, 0) * 60) for n in range(60))
    data = b"\x20\0" + regions + segment(0x13, struct.pack(">HBHH", 2, 0, 0, 0)) * 3000 + segment(0x13, struct.pack(">HBHH", 1, 0, 1, 0) + b"\xf0") * 3000
    assert seconds_of_work(lambda: picsub.Dvb().feed(data, S)) < 0.3


def test_the_size_that_is_kept_is_told_right():
    line = picsub.Timeline()
    for n in range(20):
        step = one(picsub.Pgs().feed(make.segments(make.pgs_set(HD, [(0, 0, 0)], [(0, 12, 8, BOX)], SHADES)), n * S))
        line.add([step])
        step.picture.ready()
        line.forget(n * S)
    assert line.size == 5 * len(line.steps[0].picture.parts[0].pixels)


def test_damaged_files(tmp_path):
    dice = random.Random(5)
    make.vobsub(str(tmp_path), "a", [("en", [(1, make.spu(0, 0, 12, 8, BOX)), (4, make.spu(0, 0, 12, 8, BOX))])])
    make.ifo(str(tmp_path / "VTS_01_0.IFO"), ["en", "nl"], [(235, 128, 128)] * 16, ["en"])
    (tmp_path / "a.sup").write_bytes(make.sup([(1, make.pgs_set(HD, [(0, 0, 0)], [(0, 12, 8, BOX)], SHADES)), (3, make.pgs_set(HD, state=0))]))
    (tmp_path / "VTS_01_1.VOB").write_bytes((tmp_path / "a.sub").read_bytes())
    whole = {name: (tmp_path / name).read_bytes() for name in ("a.idx", "a.sub", "a.sup", "VTS_01_0.IFO", "VTS_01_1.VOB")}
    for _ in range(400):
        name = dice.choice(list(whole))
        bad = bytearray(whole[name])
        for _n in range(dice.randint(1, 5)):
            bad[dice.randrange(len(bad))] = dice.randrange(256)
        (tmp_path / name).write_bytes(bad[:dice.randint(0, len(bad))] if dice.random() < 0.3 else bad)
        for path in (str(tmp_path / "a.idx"), str(tmp_path / "a.sub"), str(tmp_path / "a.sup")):
            for _language, number in picfile.tracks(path)[0]:
                draw(told(picfile.reader(path).steps(number, S)))
        picfile.disc(str(tmp_path / "VTS_01_1.VOB"))
        picfile.streams(str(tmp_path / "VTS_01_1.VOB"))
        (tmp_path / name).write_bytes(whole[name])
    assert picfile.tracks(str(tmp_path / "none.idx")) == ([], 0)


def test_what_is_beside_a_dvds_vob(tmp_path):
    vob = str(tmp_path / "VTS_01_2.VOB")
    assert picfile.disc(vob) == {}
    make.ifo(str(tmp_path / "vts_01_0.ifo"), ["en", "nl"], [(16, 128, 128), (235, 128, 128)] + [(81, 240, 90)] * 14, ["en", "de"])
    about = picfile.disc(vob)
    assert about["subtitles"] == {0: "en", 1: "nl"} and about["sound"] == {0: "en", 1: "de"}
    assert about["palette"][:3] == [(0, 0, 0), (255, 255, 255), (254, 0, 0)]
    assert picfile.disc(str(tmp_path / "film.vob")) == {}


def test_which_streams_a_vob_has(tmp_path, monkeypatch):
    monkeypatch.setattr(picfile, "HEAD", 100000)
    monkeypatch.setattr(picfile, "SAMPLE", 20000)
    path = str(tmp_path / "a.vob")
    fill = b"".join(make.pack_head(n) + make.pes(0xe0, b"\1" * 2000) for n in range(20))
    sound = make.pack_head(0) + make.pes(0xbd, b"x" * 90, 0, b"\x80") + make.pack_head(0) + make.pes(0xc0, b"x" * 90, 0)
    with open(path, "wb") as f:
        f.write(sound + fill * 20 + b"".join(fill + make.spu_packs(b"\0\7\0\5abc", 9, 3) for _ in range(20)))
    assert picfile.streams(path) == {0x80, 0xc0, 0x23} and picfile.streams(path, everywhere=False) == {0x80, 0xc0}


# ------------------------------------------------------------- the menu --
def test_files_beside_the_film():
    names = ["film.sub", "film.idx", "film.srt", "film.en.sup", "film.nl.sub", "film.de.idx"]
    found = [os.path.basename(p) for p in videodata.find_subtitles("/v/film.mkv", names)]
    assert found == ["film.srt", "film.idx", "film.en.sup", "film.nl.sub"]                  # a pair once; an .idx alone is nothing
    assert videodata.is_subtitle("a.SUP") and videodata.is_subtitle("a.idx")
    assert videodata.picture_label("/v/film.mkv", "/v/film.idx", "nl", True) == "Dutch (file)"
    assert videodata.picture_label("/v/film.mkv", "/v/film.en.sup", "", False) == "English (file)"
    assert videodata.picture_label("/v/film.mkv", "/v/film.idx", "", False) == "film.idx"


def test_a_sub_is_words_or_pictures(tmp_path):
    (tmp_path / "words.sub").write_text("{0}{50}Hello\n")
    assert not picfile.is_picture(str(tmp_path / "words.sub"))
    assert not picfile.is_picture(str(tmp_path / "none.sub")) and picfile.is_picture("/v/film.sup")
