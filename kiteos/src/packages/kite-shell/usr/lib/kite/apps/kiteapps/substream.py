"""The subtitles inside a film, and files with words beside it, for Video: from GStreamer to one timeline.

    Tracks(changed)             .watch(element) every element playbin makes; .of(pad) the Stream of one subtitle track
    Stream                      reads its track as it arrives, some seconds ahead of its time and on the film's own thread;
                                .timeline says what is on (kiteapps/picsub.py: words and pictures)
    name_tracks(demuxer, path)  a .mkv or .webm: the kinds of subtitles its demuxer does not know
    before(path, id, seconds, stop)     what is on after a jump into the middle of it: the seconds before it, read once
    WordsFile(path, changed)    a .srt, .ass, .vtt ... beside the film, read once
    announce(demuxer, path)     a .vob: its streams and their languages, before the demuxer stops looking for them

Nothing of the subtitles goes on to a sink of GStreamer's: they are taken out before playbin's choice between the tracks.
A sink waits, for a line's time or for the film to go on, and a jump just after another track was chosen waited for
the sink: Video stood still for good, always when paused, once in some thirty changes otherwise (GStreamer 1.26; seen
with plain words, 27 December 2026).
"""
import os
import re
import sys
import threading
import time

import gi

gi.require_version("Gst", "1.0")
from gi.repository import Gio, GLib, Gst  # noqa: E402

from kiteapps import picfile, picsub, subwords  # noqa: E402

BACK, PATIENCE = 10.0, 3.0              # s: subtitles are seldom on for longer; a slow disk: then there is none
READY = 4                               # so many pictures are made ready to be drawn ahead of their time
LARGE = 200000                          # pixels
UNDECIDED = 1 << 20                     # bytes kept of each track until it is known which one is chosen
LINES, READING = 100000, 30             # of a file with words; s
PICTURES = ("subpicture/x-pgs", "subpicture/x-dvd", "subpicture/x-dvb")
STYLED = ("application/x-ssa", "application/x-ass")     # as they are, while playbin has no text-sink of its own (else as plain lines)
MATROSKA = (".mkv", ".webm", ".mks")
DEMUXERS = dict.fromkeys(MATROSKA, "matroskademux") | dict.fromkeys((".ts", ".mts", ".m2ts"), "tsdemux") | dict.fromkeys(
    (".vob", ".mpg", ".mpeg"), "mpegpsdemux")
EVENTS = Gst.PadProbeType.EVENT_DOWNSTREAM | Gst.PadProbeType.EVENT_FLUSH


def ending(path):
    found = re.search(r"\.[a-z0-9]+$", path.lower())
    return found.group(0) if found else ""


def name_of(caps):
    return caps.get_structure(0).get_name() if caps is not None and caps.get_size() else ""


def decoder_for(caps, path=None):
    """What reads a stream with these CAPS, or None. PATH: the film, for the colours beside a DVD's .VOB."""
    kind = name_of(caps)
    if kind == "text/x-raw" and caps.get_structure(0).has_field("webvtt"):
        return subwords.Web(caps.get_structure(0).get_string("webvtt") == "headed")
    if kind == "text/x-raw":
        return subwords.Lines()
    if kind in STYLED:
        head = caps.get_structure(0)
        return subwords.Styled(data_of(head.get_value("codec_data")).decode("utf-8", "replace") if head.has_field("codec_data") else "")
    if kind == "subpicture/x-pgs":
        return picsub.Pgs()
    if kind == "subpicture/x-dvb":
        return picsub.Dvb()
    if kind != "subpicture/x-dvd":
        return None
    size = palette = None
    value = caps.get_structure(0).get_value("codec_data") if caps.get_structure(0).has_field("codec_data") else None
    if value is not None:                               # Matroska: the head of the .idx it was made from
        size, palette = picsub.vobsub_head(data_of(value).decode("utf-8", "replace"))
    if palette is None and path:
        palette = picfile.disc(path).get("palette")
    return picsub.Dvd(palette, size)


def data_of(buf):
    ok, info = buf.map(Gst.MapFlags.READ)
    if not ok:
        return b""
    try:
        return bytes(info.data)
    finally:
        buf.unmap(info)


def times(buf, segment):
    """(where in the film a buffer belongs, also before a jump's place, or None; how long or None)"""
    pts = None
    if buf.pts != Gst.CLOCK_TIME_NONE:
        pts = buf.pts
        if segment is not None and segment.format == Gst.Format.TIME:
            pts = max(0, pts - segment.start + segment.time)
    return pts, buf.duration if 0 < buf.duration < 600 * Gst.SECOND else None


class Stream:
    """One subtitle track of the film. CHANGED() is called from another thread when the timeline has something new."""

    def __init__(self, changed, path=None):
        self.changed, self.path = changed, path
        self.wanted, self.held, self.holds = None, [], 0        # None: not known yet, what comes is kept as it is
        self.timeline, self.lock = picsub.Timeline(), threading.Lock()          # held for a moment only
        self.decoder, self.decoding = None, threading.Lock()                    # held while a picture is unpacked
        self.pictures = False
        self.segment, self.turn, self.id = None, 0, None

    # ---- the application's side
    def want(self, wanted):
        """Is this the track that is shown? The others are not read: after a change the film must be sent again (a jump)."""
        before, self.wanted = self.wanted, wanted
        if before is None and self.held:
            threading.Thread(target=self._catch_up, daemon=True).start()
        elif not wanted:
            self.clear()

    def jump(self, _now):
        """The film jumps: what is known is over, and it is sent again."""
        self.clear()

    def tidy(self, now):
        with self.lock:
            self.timeline.forget(now)

    def more(self, now):
        """The next pictures are made ready to be drawn, when that would hold the window up (a full HD one: 20 ms)."""
        with self.lock:
            coming = [s.picture for s in self.timeline.next(now, 2) if s.picture is not None]
        large = [p for p in coming if sum(len(part.pixels) for part in p.parts if part.drawn is None) > LARGE]
        if large:
            threading.Thread(target=lambda: [p.ready() for p in large], daemon=True).start()

    def close(self):
        self.want(False)

    # ---- the stream's
    def clear(self):
        with self.lock:
            self.turn += 1
            self.timeline.clear()

    def passes(self, _pad, info):
        """Whatever comes, by itself or in a list: nothing of it goes on, but the events do."""
        if info.type & Gst.PadProbeType.BUFFER:
            self._take(info.get_buffer())
            return Gst.PadProbeReturn.DROP
        event = info.get_event()
        if event.type == Gst.EventType.GAP:
            return Gst.PadProbeReturn.DROP
        if event.type == Gst.EventType.SEGMENT:
            self.segment = event.parse_segment().copy()
        elif event.type == Gst.EventType.CAPS:
            caps = event.parse_caps()
            if name_of(caps).startswith(("video/", "audio/")):
                return Gst.PadProbeReturn.REMOVE        # never again
            with self.decoding:
                self.decoder, self.pictures = decoder_for(caps, self.path), name_of(caps) in PICTURES
        elif event.type == Gst.EventType.STREAM_START:
            self.id = event.parse_stream_start()
        elif event.type == Gst.EventType.FLUSH_STOP:
            self.clear()
            with self.decoding:
                self.held, self.holds = [], 0
                if self.decoder is not None:
                    self.decoder.reset()
        elif event.type == Gst.EventType.CUSTOM_DOWNSTREAM_STICKY and isinstance(self.decoder, picsub.Dvd) and self.decoder.palette is None:
            told = event.get_structure()                # an .mp4 has its colours here
            entries = [told.get_int("clut%02d" % n) for n in range(16)] if told is not None else []
            if entries and all(ok for ok, _v in entries):
                self.decoder.palette = [picsub.rgb(v >> 16 & 255, v >> 8 & 255, v & 255) for _ok, v in entries]
        return Gst.PadProbeReturn.OK

    def _take(self, buf):
        if self.wanted is False or self.decoder is None:
            return
        turn, packet = self.turn, (data_of(buf),) + times(buf, self.segment)
        if self.wanted is None:
            with self.decoding:
                if self.holds < UNDECIDED:
                    self.held.append(packet)
                    self.holds += len(packet[0])
            return
        self._read([packet], turn)

    def _catch_up(self):
        self._read([], self.turn)

    def _read(self, packets, turn):
        steps = []
        try:
            with self.decoding:
                packets, self.held, self.holds = self.held + packets, [], 0
                for packet in packets if self.wanted else []:
                    steps += self.decoder.feed(*packet)
                self._ready(steps)
        except Exception as e:                          # never: but a film must not end for its subtitles
            print("kite-video: subtitle: %r" % e, file=sys.stderr)
        self._add(steps, turn)

    def _ready(self, steps):
        room = READY - self.timeline.after(0)
        for step in steps:
            if step.picture is not None and room > 0:
                step.picture.ready()
                room -= 1

    def _add(self, steps, turn):
        with self.lock:
            if turn != self.turn or not steps:
                return
            self.timeline.add(steps)
        self.changed()

    def learn(self, steps, older, turn):
        """What before() found: STEPS, and what its decoder OLDER knows of things that later pictures use again.
        Slow: not on the main loop."""
        with self.decoding:
            if turn != self.turn or self.decoder is None:
                return
            steps = steps + (self.decoder.learn(older) if type(older) is type(self.decoder) else [])
            self._ready(steps)
        self._add(steps, turn)


class Tracks:
    """The subtitle tracks of what one playbin plays."""

    def __init__(self, changed):
        self.changed, self.path = changed, None
        self.streams = {}                               # playbin's own pad for the track -> Stream

    def watch(self, element):
        """Every new element (on the film's threads): playbin has one that chooses between the tracks of a kind."""
        factory = element.get_factory()
        if factory is not None and factory.get_name() == "input-selector":
            element.connect("pad-added", self._added)
            element.connect("pad-removed", lambda _element, pad: self.streams.pop(pad, None))

    def _added(self, _selector, pad):
        if pad.get_direction() == Gst.PadDirection.SINK:
            stream = self.streams[pad] = Stream(self.changed, self.path)
            pad.add_probe(Gst.PadProbeType.BUFFER | EVENTS, stream.passes)

    def of(self, pad):
        return self.streams.get(pad)

    def want(self, wanted):
        """This Stream is shown, or none."""
        for stream in list(self.streams.values()):
            if stream.wanted is not (stream is wanted):
                stream.want(stream is wanted)


def same(one, other):
    """The same stream of a film in two pipelines? (The beginning of the name is made from the file's address.)"""
    return bool(one and other) and one[64:] == other[64:]


def codecs(path):
    """{the track's number: what Matroska calls the way it is written} of a .mkv or .webm."""
    def number(data, at, whole):
        """(an EBML number, where it ends); WHOLE: with its mark, as the names of elements are."""
        length = 9 - data[at].bit_length()
        if length > 8 or at + length > len(data):
            raise ValueError("no such number")
        value = int.from_bytes(data[at:at + length], "big")
        return value if whole else value & (1 << 7 * length) - 1, at + length

    def children(data):
        at = 0
        while at < len(data):
            name, at = number(data, at, True)
            size, at = number(data, at, False)
            yield name, data[at:at + size]
            at += size
    found, at = {}, 0
    try:
        with open(path, "rb") as f:
            for _ in range(64):                                 # the tracks stand near the beginning
                f.seek(at)
                head = f.read(16)
                name, begin = number(head, 0, True)
                size, begin = number(head, begin, False)
                if name == 0x1f43b675:                          # the film itself
                    break
                if name == 0x1654ae6b:
                    f.seek(at + begin)
                    for entry, body in children(f.read(min(size, 4 << 20))):
                        about = dict(children(body)) if entry == 0xae else {}
                        if 0xd7 in about and 0x86 in about:
                            found[int.from_bytes(about[0xd7], "big")] = about[0x86].rstrip(b"\0").decode("latin-1")
                    break
                at += begin + (0 if name == 0x18538067 else size)
    except (OSError, ValueError, IndexError):
        pass
    return found


def name_tracks(demuxer, path):
    """GStreamer's demuxer for Matroska calls WebVTT "unknown", and playbin lets such tracks fall. They get the name of plain
    words before playbin sees them, television's pictures (DVB) their own. -> the number of the handler, or None."""
    factory = demuxer.get_factory()
    if factory is None or factory.get_name() != "matroskademux":
        return None
    known = []

    def added(_demuxer, pad):
        if name_of(pad.get_current_caps()) != "application/x-subtitle-unknown":
            return
        if not known:
            known.append(codecs(path))
        found = re.search(r"/0*(\d+):\d+$", pad.get_stream_id() or "")
        codec = known[0].get(int(found.group(1)), "") if found else ""
        name = {"D_WEBVTT/SUBTITLES": "text/x-raw,format=pango-markup,webvtt=headed", "S_TEXT/WEBVTT": "text/x-raw,format=pango-markup,webvtt=plain",
                "D_WEBVTT/CAPTIONS": "text/x-raw,format=pango-markup,webvtt=headed", "S_DVBSUB": "subpicture/x-dvb"}.get(codec)
        if name:
            pad.push_event(Gst.Event.new_caps(Gst.Caps.from_string(name)))
    return demuxer.connect("pad-added", added)


def before(path, stream, seconds, stop=None, back=BACK):
    """([the steps before SECONDS that can matter], the decoder that has read them), or None. Slow. STREAM: the
    stream's name (Stream.id). STOP(): asked meanwhile, true when nobody wants it any more. Here a second demuxer, without any decoder, reads as fast as the disk gives it and is
    gone again (about 10 MB of a full HD film): demuxers send a subtitle only when they pass its beginning."""
    Gst.init(None)
    pipeline = Gst.Pipeline()
    source, demux = Gst.ElementFactory.make("filesrc"), Gst.ElementFactory.make(DEMUXERS.get(ending(path), "matroskademux"))
    if source is None or demux is None:
        return None
    at = int(seconds * Gst.SECOND)
    source.set_property("location", path)
    pipeline.add(source)
    pipeline.add(demux)
    source.link(demux)
    # What these functions keep must not lead back to the pipeline or its pads: Python cannot see such a ring through
    # GStreamer, and all of it stayed for good, with its open files, after each jump.
    found, known = {"decoder": None, "past": False, "segment": None}, picsub.Timeline()

    def passed(_pad, info):
        if info.type & Gst.PadProbeType.BUFFER:
            pts, duration = times(info.get_buffer(), found["segment"])
            if pts is not None and pts > at:
                found["past"] = True
            if not found["past"]:
                known.add(found["decoder"].feed(data_of(info.get_buffer()), pts, duration))
                known.forget(at)
            return Gst.PadProbeReturn.OK
        event = info.get_event()
        if event.type == Gst.EventType.SEGMENT:
            found["segment"] = event.parse_segment().copy()
        elif event.type == Gst.EventType.FLUSH_STOP:
            found["decoder"].reset()
            found["past"] = False
            known.clear()
        return Gst.PadProbeReturn.OK

    def track(_demux, pad):
        sink = Gst.ElementFactory.make("fakesink")
        sink.set_property("async", False)
        sink.set_property("sync", False)
        pipeline.add(sink)
        sink.sync_state_with_parent()
        if same(pad.get_stream_id(), stream) and found["decoder"] is None:
            found["decoder"] = decoder_for(pad.get_current_caps(), path)
            if found["decoder"] is not None:
                pad.add_probe(Gst.PadProbeType.BUFFER | EVENTS, passed)
        pad.link(sink.get_static_pad("sink"))

    handlers = [name_tracks(demux, path), demux.connect("pad-added", track), announce(demux, path)]
    bus, ends = pipeline.get_bus(), time.monotonic() + PATIENCE
    try:
        pipeline.set_state(Gst.State.PAUSED)
        while time.monotonic() < ends:
            if stop is not None and stop():
                return None
            message = bus.timed_pop_filtered(20 * Gst.MSECOND, Gst.MessageType.ERROR | Gst.MessageType.EOS)
            if message is not None and message.type == Gst.MessageType.ERROR:
                return None
            if found["decoder"] is not None and demux.query_duration(Gst.Format.TIME)[0]:
                break
        else:
            return None
        if not pipeline.seek(1.0, Gst.Format.TIME, Gst.SeekFlags.FLUSH | Gst.SeekFlags.KEY_UNIT, Gst.SeekType.SET,
                             max(0, at - int(back * Gst.SECOND)), Gst.SeekType.SET, at + Gst.MSECOND):
            return None
        pipeline.set_state(Gst.State.PLAYING)
        while bus.timed_pop_filtered(20 * Gst.MSECOND, Gst.MessageType.ERROR | Gst.MessageType.EOS) is None:
            if time.monotonic() >= ends or (stop is not None and stop()):
                return None                             # not read to the end: what seems to be on may be over
    finally:
        pipeline.set_state(Gst.State.NULL)
        for handler in handlers:
            if handler is not None:
                demux.disconnect(handler)
    return known.steps, found["decoder"]


class WordsFile:
    """A subtitle file with words: .ass and .ssa, and any of the kinds GStreamer reads; read once, for a film of three
    hours has some two thousand lines."""

    def __init__(self, path, changed):
        self.path, self.number, self.changed = path, None, changed
        self.timeline, self.lock = picsub.Timeline(LINES), threading.Lock()
        self.begun = self.closed = self.failed = False

    def jump(self, _now):
        if not self.begun:
            self.begun = True
            threading.Thread(target=self._read, daemon=True).start()

    def tidy(self, _now):
        pass

    def more(self, _now):
        pass

    def close(self):
        self.closed = True

    def _read(self):
        try:
            steps = self._lines()
        except Exception as e:                          # what it says is not to be trusted either
            print("kite-video: %s: %r" % (self.path, e), file=sys.stderr)
            steps = []
        self.failed = not steps                         # nothing can be read in it
        with self.lock:
            self.timeline.add(steps)
        if not self.closed:
            self.changed()

    def _lines(self):
        if not os.path.isfile(self.path):               # a pipe would never answer
            raise OSError("not a file")
        with open(self.path, "rb") as f:
            text = subwords.decoded(f.read(picfile.TEXT))
        if ending(self.path) in (".ass", ".ssa"):
            return subwords.Styled().file(text)[:LINES]
        if ending(self.path) == ".vtt":
            return subwords.Web().file(text)[:LINES]
        steps = subwords.subrip(text)[:LINES] if ending(self.path) == ".srt" else []
        if steps or not text.strip("\0 \r\n\t"):
            return steps
        file, source, sink = (Gst.ElementFactory.make(name) for name in ("giostreamsrc", "decodebin", "appsink"))
        if file is None or source is None or sink is None:
            return []
        file.set_property("stream", Gio.MemoryInputStream.new_from_bytes(GLib.Bytes.new(text.encode("utf-8", "replace"))))
        source.set_property("caps", Gst.Caps.from_string("text/x-raw"))
        sink.set_property("caps", Gst.Caps.from_string("text/x-raw"))
        sink.set_property("sync", False)
        sink.set_property("max-buffers", 64)
        pipeline = Gst.Pipeline()
        for element in (file, source, sink):
            pipeline.add(element)
        file.link(source)

        def track(_source, pad):
            if not sink.get_static_pad("sink").is_linked():
                pad.link(sink.get_static_pad("sink"))
        handler = source.connect("pad-added", track)
        steps, words, ends, bus = [], subwords.Lines(), time.monotonic() + READING, pipeline.get_bus()
        try:
            pipeline.set_state(Gst.State.PLAYING)
            while time.monotonic() < ends and len(steps) < LINES and not self.closed:
                sample = sink.emit("try-pull-sample", Gst.SECOND // 5)
                if sample is not None:
                    pts, duration = times(sample.get_buffer(), sample.get_segment())
                    steps += words.feed(data_of(sample.get_buffer()), pts, duration)
                elif sink.get_property("eos") or bus.pop_filtered(Gst.MessageType.ERROR) is not None:
                    break
        finally:
            pipeline.set_state(Gst.State.NULL)
            source.disconnect(handler)
        return steps


def announce(demuxer, path):
    """GStreamer's demuxer for a .vob only takes the streams that begin in the film's first two seconds, and nobody
    speaks there. It takes a list of them too, as from a DVD player: made here from the file itself, with the
    languages of the .IFO beside it. When its first stream is there, for before that it does not listen.
    -> the number of the handler, if there is one."""
    factory = demuxer.get_factory()
    if factory is None or factory.get_name() != "mpegpsdemux":
        return None
    once = []

    def first(demuxer, _pad):                           # (its own argument: the function must not hold the element)
        if once:
            return
        once.append(1)
        try:
            about = picfile.disc(path)
            names, sound = about.get("subtitles", {}), about.get("sound", {})
            numbers = picfile.streams(path, everywhere=not names)
        except OSError:
            return
        pictures = sorted({n - 0x20 for n in numbers if 0x20 <= n < 0x40} | set(names))
        if not pictures:
            return
        told = Gst.Structure.new_empty("application/x-gst-dvd")
        told.set_value("event", "dvd-lang-codes")
        for i, n in enumerate(sorted(n for n in numbers if n >= 0x80)[:8]):
            start, kind = next((s, k) for s, k in ((0xc0, 2), (0xa0, 4), (0x88, 6), (0x80, 0)) if n >= s)
            told.set_value("audio-%d-format" % i, kind)
            told.set_value("audio-%d-stream" % i, n - start)
            if sound.get(n - start):
                told.set_value("audio-%d-language" % i, sound[n - start])
        for i, n in enumerate(pictures):
            told.set_value("subpicture-%d-format" % i, 0)
            told.set_value("subpicture-%d-stream" % i, n)
            if names.get(n):
                told.set_value("subpicture-%d-language" % i, names[n])
        demuxer.get_static_pad("sink").send_event(Gst.Event.new_custom(Gst.EventType.CUSTOM_DOWNSTREAM, told))
    return demuxer.connect_after("pad-added", first)
