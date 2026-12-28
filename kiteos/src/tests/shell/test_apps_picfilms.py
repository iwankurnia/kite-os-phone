"""Subtitles inside films, words and pictures, as Video gets them from GStreamer: kiteapps/substream.py with a real
playbin and films made in picfilms.py."""
import gc
import os
import shutil
import subprocess
import sys
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.join(HERE, "..", "..", "packages", "kite-shell")
APPS = os.path.join(SHELL, "usr", "lib", "kite", "apps")
sys.path.insert(0, APPS)
sys.path.insert(0, HERE)

try:
    import gi
    gi.require_version("Gst", "1.0")
    from gi.repository import Gst
    Gst.init(None)
except (ImportError, ValueError):
    pytest.skip("no GStreamer here", allow_module_level=True)
NEEDED = ("vp8enc", "vp8dec", "avenc_mpeg2video", "matroskademux", "tsdemux", "mpegpsdemux", "subparse", "ssaparse", "playbin", "appsink")
if not all(Gst.ElementFactory.find(name) for name in NEEDED):
    pytest.skip("GStreamer has not all that is needed to make these films", allow_module_level=True)

import picfilms as make  # noqa: E402
from kiteapps import picsub, substream  # noqa: E402

S = Gst.SECOND
HD, PAL = (1920, 1080), (720, 576)
BOX = b"\1" * 96
GREY = {1: (235, 128, 128, 255)}


def blu(x, state=0x80):
    return make.pgs_set(HD, [(0, x, 0)], [(0, 12, 8, BOX)], GREY) if state else make.pgs_set(HD, state=0)


def spu(x):
    return make.spu(x, 0, 12, 8, BOX, (0, 1, 1, 1), seconds=2)


@pytest.fixture(scope="module")
def films(tmp_path_factory):
    """Subtitles at 2, 7 and 12 s in each, for two seconds; the place says which, and the track (100)."""
    folder = str(tmp_path_factory.mktemp("films"))
    small = (160, 96)
    new, old = make.frames(Gst, make.VP8, 16, small), make.frames(Gst, make.MPEG2, 16, small)
    whens = (2, 7, 12)
    out = {}
    out["pgs.mkv"] = make.mkv(folder + "/pgs.mkv", new, small, [
        {"codec": "S_HDMV/PGS", "language": code, "packets": [(at + off, None, make.segments(blu(at + 100 * n, not off))) for at in whens for off in (0, 2)]}
        for n, code in enumerate(("eng", "ger"))])
    out["dvd.mkv"] = make.mkv(folder + "/dvd.mkv", new, small, [
        {"codec": "S_VOBSUB", "language": code, "private": make.idx_head(), "packets": [(at, 2, spu(at + 100 * n)) for at in whens]}
        for n, code in enumerate(("eng", "ger"))])
    out["words.mkv"] = make.mkv(folder + "/words.mkv", new, small, [
        {"codec": "S_TEXT/UTF8", "language": code, "packets": [(at, 2, b"<i>%d</i>" % (at + 100 * n)) for at in whens]} for n, code in enumerate(("eng", "ger"))])
    for name, codec, start in (("web.webm", "D_WEBVTT/SUBTITLES", b"name\nline:90%\n"), ("web.mkv", "S_TEXT/WEBVTT", b"")):     # by ffmpeg and by mkvmerge
        out[name] = make.mkv(folder + "/" + name, new, small, [
            {"codec": codec, "language": code, "private": "" if start else "WEBVTT", "packets": [
                (at, 2, start + b"<v Somebody>%d</v>" % (at + 100 * n)) for at in whens]} for n, code in enumerate(("eng", "ger"))])
    out["dvb.mkv"] = make.mkv(folder + "/dvb.mkv", new, small, [
        {"codec": "S_DVBSUB", "language": code, "packets": [
            (at, 2, make.dvb_set(at + 100 * n, 0, 12, 8, BOX, {1: (235, 128, 128, 0)}, seconds=2)[2:-1]) for at in whens]} for n, code in enumerate(("eng", "ger"))])
    head = ("[Script Info]\nScriptType: v4.00+\n\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize\nStyle: Default,Arial,20\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    out["styles.mkv"] = make.mkv(folder + "/styles.mkv", new, small, [
        {"codec": "S_TEXT/ASS", "language": code, "private": head,
         "packets": [(at + more, 2, b"%d,0,Default,,0,0,0,,%s" % (at, words)) for at in whens for more, words in (
             (0, b"{\\fs9}%d" % (at + 100 * n)), (0.5, b"{\\p1}m 0 0 l 100 0 100 100{\\p0}"), (0.5, b"{\\pos(5,9)}SIGN"))]} for n, code in enumerate(("eng", "ger"))])
    out["pgs.m2ts"] = make.ts(folder + "/pgs.m2ts", old, [{"kind": "pgs", "language": "eng", "packets": [
        p for at in whens for off in (0, 2) for p in make.pgs_packets(at + off, blu(at, not off))]}], blu_ray=True)
    out["dvb.ts"] = make.ts(folder + "/dvb.ts", old, [{"kind": "dvb", "language": "eng", "packets": [
        (at, make.dvb_set(at, 0, 12, 8, BOX, {1: (235, 128, 128, 0)}, seconds=2)) for at in whens]}])
    os.mkdir(folder + "/disc")
    out["disc.vob"] = make.vob(folder + "/disc/VTS_01_1.VOB", old, {0: [(at, spu(at)) for at in whens], 3: [(at, spu(at + 100)) for at in whens]})
    make.ifo(folder + "/disc/VTS_01_0.IFO", ["en", "nl", "de", "fr"], [(16, 128, 128), (81, 240, 90)] + [(16, 128, 128)] * 14)
    out["bare.vob"] = make.vob(folder + "/bare.vob", old, {0: [(at, spu(at)) for at in whens[1:]]})
    out["none.mkv"] = make.mkv(folder + "/none.mkv", new, small, [])
    return out


class Player:
    """What kite-video does with playbin, without its window."""

    def __init__(self, path):
        self.path, self.came = path, []
        self.playbin = Gst.ElementFactory.make("playbin")
        self.playbin.set_property("flags", 1 | 2 | 16)
        self.playbin.set_property("uri", Gst.filename_to_uri(path))
        sink = Gst.ElementFactory.make("fakesink")
        sink.set_property("sync", True)
        self.playbin.set_property("video-sink", sink)
        self.tracks = substream.Tracks(lambda: self.came.append(1))
        self.tracks.path = path
        self.playbin.connect("deep-element-added", self._element)
        self.playbin.set_state(Gst.State.PAUSED)
        self.wait()

    def _element(self, _bin, _sub, element):
        self.tracks.watch(element)
        substream.announce(element, self.path)
        substream.name_tracks(element, self.path)

    def wait(self, kind=Gst.MessageType.ASYNC_DONE):
        message = self.playbin.get_bus().timed_pop_filtered(20 * S, kind | Gst.MessageType.ERROR)
        assert message is not None and message.type == kind, message and message.parse_error()

    def stream(self, n):
        return self.tracks.of(self.playbin.emit("get-text-pad", n))

    def languages(self):
        tags = [self.playbin.emit("get-text-tags", n) for n in range(self.playbin.get_property("n-text"))]
        return [t.get_string("language-code")[1] if t is not None else None for t in tags]

    def choose(self, n):
        self.tracks.want(self.stream(n))
        return self.stream(n)

    def jump(self, seconds):
        for stream in self.tracks.streams.values():
            stream.jump(0)
        self.playbin.seek_simple(Gst.Format.TIME, Gst.SeekFlags.FLUSH | Gst.SeekFlags.ACCURATE, int(seconds * S))
        self.wait()

    def close(self):
        self.playbin.set_state(Gst.State.NULL)


def until(what, seconds=10):
    end = time.monotonic() + seconds
    while not what() and time.monotonic() < end:
        time.sleep(0.02)
    return what()


def here(stream, seconds):
    """What is on: the place of the picture or the words."""
    with stream.lock:
        step = stream.timeline.at(int(seconds * S))[0]
    if step is None:
        return None
    return step.picture.text if isinstance(step.picture, picsub.Words) else step.picture.parts[0].x


KINDS = [("pgs.mkv", ["en", "de"], 0), ("dvd.mkv", ["en", "de"], 0), ("words.mkv", ["en", "de"], 0), ("styles.mkv", ["en", "de"], 0),
         ("web.webm", ["en", "de"], 0), ("web.mkv", ["en", "de"], 0), ("dvb.mkv", ["en", "de"], 0),
         ("pgs.m2ts", ["en"], 0),
         ("dvb.ts", ["en"], 0), ("disc.vob", ["en", "nl", "de", "fr"], 0.5), ("bare.vob", [None], 0.5)]


@pytest.mark.parametrize("name, languages, late", KINDS)
def test_each_kind_of_film(films, name, languages, late):
    """The languages, what is on, in the middle after a jump, and another track. LATE: these films begin at half a second."""
    say = {"words.mkv": lambda n: "<i>%d</i>" % n, "styles.mkv": str, "web.webm": str, "web.mkv": str}.get(name, lambda n: n)
    player = Player(films[name])
    try:
        assert until(lambda: player.languages() == languages), player.languages()       # (they come with the first pieces)
        if name in ("pgs.m2ts", "dvb.ts"):              # their clock begins with the first picture
            late = 0
        stream = player.choose(0)
        assert stream.pictures == (name not in ("words.mkv", "styles.mkv", "web.webm", "web.mkv"))
        if name != "bare.vob":
            assert until(lambda: here(stream, 3 + late) == say(2)) and here(stream, 1) is None
            assert until(lambda: here(stream, 5 + late) is None)      # (its end comes with a later piece of the film)
        for n in [0] + [len(languages) - 1] * (len(languages) > 1):
            stream = player.choose(n)
            player.jump(8 + late)
            until(lambda: stream.timeline.knows(int((8 + late) * S)), 0.5)
            if not stream.timeline.knows(int((8 + late) * S)):
                found = substream.before(films[name], stream.id, 8 + late)
                stream.learn(found[0], found[1], stream.turn)
            assert here(stream, 8 + late) == say(7 + 100 * (n > 0))
            assert until(lambda: here(stream, 13 + late) == say(12 + 100 * (n > 0)))
            others = [s for s in player.tracks.streams.values() if s is not stream and s.decoder]
            assert not any(s.timeline.steps or s.held for s in others)                      # nobody reads those
        assert player.came
    finally:
        player.close()


def test_a_dvds_colours(films):
    for name, colour in (("disc.vob", (254, 0, 0)), ("bare.vob", (255, 255, 255)), ("dvd.mkv", (255, 255, 255))):
        player = Player(films[name])
        try:
            stream = player.choose(0)
            assert until(lambda: any(s.picture for s in stream.timeline.steps))
            b, g, r, a = next(s for s in stream.timeline.steps if s.picture).picture.parts[0].argb()[:4]
            assert (r, g, b, a) == colour + (255,), name
        finally:
            player.close()


@pytest.mark.parametrize("name", ("words.mkv", "dvd.mkv", "pgs.m2ts", "bare.vob"))
def test_looking_back_leaves_nothing_behind(films, name):
    """Each jump kept a pipeline and two open files for good; after some 500 of them GStreamer began to fail (audit, 27 December 2026)."""
    player = Player(films[name])
    try:
        stream = player.choose(0).id
        counts = []
        for _turn in range(3):
            for _ in range(12):
                assert substream.before(films[name], stream, 8.5) is not None
            counts.append(len(os.listdir("/proc/self/fd")))
        assert counts[2] <= counts[0] + 1, counts
    finally:
        player.close()


def test_a_look_back_ends_when_nobody_wants_it(films):
    """Only the last of several quick jumps reads the seconds before it."""
    player = Player(films["words.mkv"])
    try:
        asked = []
        assert substream.before(films["words.mkv"], player.choose(0).id, 8.5, lambda: asked.append(1) or True) is None and len(asked) == 1
        assert substream.before(films["words.mkv"], player.choose(0).id, 8.5, lambda: False) is not None
    finally:
        player.close()


def test_a_look_back_that_ran_out_of_time_says_nothing(films, monkeypatch):
    """What it had read so far may be over by then: a picture whose end was not read yet was put up."""
    player = Player(films["pgs.m2ts"])
    stream = player.choose(0).id
    player.close()
    real = time.monotonic
    whole = substream.before(films["pgs.m2ts"], stream, 9.5)
    assert whole is not None and whole[0][-1].picture is None            # over since 9 s
    late = []

    class Clock:                                        # the time runs out as soon as the reading begins
        @staticmethod
        def monotonic():
            return real() + (1000 if late else 0)
    monkeypatch.setattr(substream, "time", Clock)
    seek = Gst.Pipeline.seek
    monkeypatch.setattr(Gst.Pipeline, "seek", lambda *a: late.append(1) or seek(*a))
    monkeypatch.setattr(substream.picsub.Pgs, "feed", lambda *_a: time.sleep(0.05) or [])
    assert substream.before(films["pgs.m2ts"], stream, 9.5) is None and late


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="no ffmpeg here")
@pytest.mark.parametrize("ending", ("webm", "mkv"))
def test_web_subtitles_by_ffmpeg(tmp_path, ending):
    (tmp_path / "a.vtt").write_text("WEBVTT\n\n00:02.000 --> 00:05.000\nsaid\n\n00:06.000 --> 00:09.000\nand said again\n")
    path = str(tmp_path / ("a." + ending))
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=160x96:r=10:d=12", "-i", str(tmp_path / "a.vtt"),
                    "-c:v", "libvpx", "-g", "10", "-c:s", "webvtt", path], check=True, timeout=60)
    player = Player(path)
    try:
        stream = player.choose(0)
        assert until(lambda: here(stream, 3) == "said" and here(stream, 7) == "and said again")
    finally:
        player.close()


def test_films_that_were_closed_leave_nothing_open(films):
    for name in ("bare.vob", "words.mkv"):
        counts = []
        for _turn in range(3):
            for _ in range(5):
                player = Player(films[name])
                player.close()
                player.playbin.get_bus().set_flushing(True)
                del player
            gc.collect()
            counts.append(sum(os.path.basename(os.readlink("/proc/self/fd/" + fd)) == name for fd in os.listdir("/proc/self/fd")
                              if os.path.islink("/proc/self/fd/" + fd)))
        assert counts == [0, 0, 0], (name, counts)


def test_a_film_without_subtitles_has_nothing_to_read(films):
    player = Player(films["none.mkv"])
    try:
        assert not any(s.decoder for s in player.tracks.streams.values()) and not player.came
    finally:
        player.close()


def test_large_pictures_are_ready_before_their_time():
    """What came far ahead of its time is not made ready at once; the last ones before their time are, not on the main loop."""
    stream = substream.Stream(lambda: None)
    stream.wanted, stream.decoder = True, picsub.Pgs()
    wide = make.block(1000, 400, (400, [(1000, 1)]))
    for n in range(12):
        stream._read([(make.segments(make.pgs_set(HD, [(0, 0, 0)], [(0, 1000, 400, wide)], GREY)), n * S, None)], stream.turn)
    drawn = [s.picture.parts[0].drawn is not None for s in stream.timeline.steps]
    assert drawn[0] and not any(drawn[6:])
    stream.more(7 * S)
    assert until(lambda: all(s.picture.parts[0].drawn is not None for s in stream.timeline.steps[8:10]), 5)
    assert stream.timeline.steps[10].picture.parts[0].drawn is None


def test_the_end_of_a_film_is_told(films):
    player = Player(films["pgs.mkv"])
    try:
        player.choose(1)
        player.jump(15.5)
        player.playbin.set_state(Gst.State.PLAYING)
        player.wait(Gst.MessageType.EOS)
    finally:
        player.close()


CHANGES = """
import sys, time
sys.path[:0] = %r
import test_apps_picfilms as t
from gi.repository import Gst
player = t.Player(sys.argv[1])
for turn in range(80):
    if turn == 40:
        player.playbin.set_state(Gst.State.PLAYING)
    player.choose(turn %% 2)
    player.jump((3, 7.5, 9)[turn %% 3])
    if turn %% 4 == 0:
        time.sleep(0.05)
print("fine")
sys.stdout.flush()
"""


@pytest.mark.parametrize("name", ("words.mkv", "pgs.mkv"))
def test_choosing_another_track_never_stands_still(films, name):
    """Subtitles went to a sink of GStreamer's: when Video was paused, choosing others hung it for good at the first time
    (27 December 2026)."""
    done = subprocess.run([sys.executable, "-c", CHANGES % [HERE, APPS], films[name]], timeout=120, capture_output=True, text=True)
    assert "fine" in done.stdout, done.stderr


def test_a_line_around_another_one(films):
    """After a jump behind the short line inside it, and with drawings and signs beside it (audit, 27 December 2026)."""
    folder = os.path.dirname(films["none.mkv"])
    video = make.frames(Gst, make.VP8, 12, (160, 96))
    path = make.mkv(folder + "/nested.mkv", video, (160, 96), [{"codec": "S_TEXT/UTF8", "packets": [
        (5, 4, b"two long"), (6, 1, b"inside two"), (10, 1, b"last")]}])
    player = Player(path)
    try:
        stream = player.choose(0)
        assert until(lambda: here(stream, 6.5) == "two long\ninside two") and here(stream, 8) == "two long"
        for at in (8, 6.5):
            player.jump(at)
            found = substream.before(path, stream.id, at)
            stream.learn(found[0], found[1], stream.turn)
            assert here(stream, at) == ("two long" if at == 8 else "two long\ninside two")
            stream.tidy(int(at * S))
            assert here(stream, at).startswith("two long")
    finally:
        player.close()
    player = Player(films["styles.mkv"])
    try:
        stream = player.choose(0)
        # (the words, and the sign that is on with them, are read one after the other)
        assert until(lambda: stream.timeline.steps and here(stream, 3) == "2" and stream.timeline.at(3 * S)[0].picture.high)
        assert stream.timeline.at(3 * S)[0].picture.high == ("SIGN",)
    finally:
        player.close()


def test_playbin_is_not_asked_to_show_subtitles():
    with open(os.path.join(APPS, "kite-video"), encoding="utf-8") as f:
        code = f.read()
    assert "\nFLAGS = 1 | 2 | 16 | 512 " in code and "text-sink" not in code and '"current-text"' not in code and "suburi" not in code


@pytest.mark.parametrize("name, text, said", [
    ("a.srt", "1\n00:00:02,000 --> 00:00:04,500\none\n\n2\n00:00:14,000 --> 00:00:15,000\ncaf\u00e9 <i>two</i>\n\n", ["one", "caf\u00e9 <i>two</i>"]),
    ("a.vtt", "WEBVTT\n\n00:02.000 --> 00:04.500\none\n\n00:14.000 --> 00:15.000\ntwo\n\n", ["one", "two"]),
    ("a.ass", "\ufeff[Script Info]\nTitle: x\n\n[Events]\nFormat: Layer, Start, End, Style, Text\nDialogue: 0,0:00:02.00,0:00:04.50,D,{\\i1}one{\\i0}\n"
     "Comment: 0,0:00:05.00,0:00:06.00,D,no\nDialogue: 0,0:00:14.00,0:00:15.00,D,a, <b>\\Ntwo\nDialogue: 0,x,0:00:15.00,D,no\n", ["one", "a, &lt;b&gt;\ntwo"]),
    ("a.sub", "{50}{112}one\n{350}{375}two\n", ["<span>one</span>", "<span>two</span>"]),
])
def test_files_with_words(tmp_path, name, text, said):
    (tmp_path / name).write_text(text, encoding="utf-8")
    came = []
    words = substream.WordsFile(str(tmp_path / name), lambda: came.append(1))
    words.jump(0)
    assert until(lambda: came)
    assert [s.picture.text for s in words.timeline.steps] == said
    assert abs(words.timeline.steps[0].start - 2 * S) < S // 5 and here(words, 3) == said[0] and here(words, 9) is None


@pytest.mark.parametrize("name", ("cp1251", "cp1253", "gb18030", "utf-16-le"))
def test_letters_of_other_countries(tmp_path, name):
    said = {"cp1251": "\u041f\u0440\u0438\u0432\u0435\u0442, \u043a\u0430\u043a \u0434\u0435\u043b\u0430? \u042d\u0442\u043e \u043d\u0435 \u043e\u043d.",
            "cp1253": "\u039a\u03b1\u03bb\u03b7\u03bc\u03ad\u03c1\u03b1, \u03c4\u03b9 \u03ba\u03ac\u03bd\u03b5\u03b9\u03c2 \u03c3\u03ae\u03bc\u03b5\u03c1\u03b1;",
            "gb18030": "\u4f60\u597d\uff0c\u4eca\u5929\u5929\u6c14\u5f88\u597d\u3002", "utf-16-le": "\u041f\u0440\u0438\u0432\u0435\u0442 caf\u00e9"}[name]
    (tmp_path / "a.srt").write_bytes(("1\n00:00:02,000 --> 00:00:04,500\n%s\n\n" % said).encode(name))
    (tmp_path / "a.ass").write_bytes(("[Events]\nDialogue: 0,0:00:02.00,0:00:04.50,D,,0,0,0,,%s\n" % said).encode(name))
    for ending in ("srt", "ass"):
        steps = substream.WordsFile(str(tmp_path / ("a." + ending)), lambda: None)._lines()
        assert [s.picture.text for s in steps] == [said]


def test_a_damaged_file_with_words(tmp_path):
    (tmp_path / "a.srt").write_bytes(b"\0\xff\xfe" * 500)
    words = substream.WordsFile(str(tmp_path / "a.srt"), lambda: None)
    assert words._lines() == []
    words._read()
    assert words.failed
    assert substream.before(str(tmp_path / "gone.mkv"), "x", 8) is None
