"""The subtitle that is on at one moment of a Matroska file (.mkv, .webm), for Video after a jump.

GStreamer's demuxer sends a line only when it passes the line's start, so a jump into the middle of one showed
nothing until the next. Subtitle files beside the video and .mp4 do not have this: their readers go back by
themselves. Here a second demuxer, without any decoder, reads the seconds before the moment as fast as the disk
gives them and is gone again (about 10 MB of a full HD film; nothing runs between jumps).

    line_at(path, index, seconds) -> (text, end in nanoseconds), or None      slow: not on the main loop
"""
import time

BACK = 10.0                     # s: lines are seldom on for longer
PATIENCE = 3.0                  # s: a slow disk or share: then there is no line, as before


def line_at(path, index, seconds, back=BACK):
    """INDEX: the subtitle track, counted among those in the file."""
    from gi.repository import Gst
    Gst.init(None)
    at = int(seconds * Gst.SECOND)
    pipeline = Gst.Pipeline()
    source, demux = Gst.ElementFactory.make("filesrc"), Gst.ElementFactory.make("matroskademux")
    if source is None or demux is None:
        return None
    source.set_property("location", path)
    pipeline.add(source)
    pipeline.add(demux)
    source.link(demux)
    lines, tracks = [], [0]

    def passed(_pad, info):
        buf = info.get_buffer()
        if buf.pts == Gst.CLOCK_TIME_NONE or buf.duration == Gst.CLOCK_TIME_NONE:
            return Gst.PadProbeReturn.OK
        if buf.pts <= at < buf.pts + buf.duration:
            ok, data = buf.map(Gst.MapFlags.READ)
            if ok:
                text = bytes(data.data).decode("utf-8", "replace").strip("\x00").strip()
                buf.unmap(data)
                if text:
                    lines.append((text, buf.pts + buf.duration))
        return Gst.PadProbeReturn.OK

    def track(_demux, pad):
        sink = Gst.ElementFactory.make("fakesink")
        sink.set_property("async", False)
        pipeline.add(sink)
        sink.sync_state_with_parent()
        end = sink.get_static_pad("sink")
        if pad.get_name().startswith("subtitle"):
            mine, tracks[0] = tracks[0] == index, tracks[0] + 1
            caps = pad.get_current_caps() or pad.query_caps(None)
            kind = caps.get_structure(0).get_name() if caps is not None and caps.get_size() else ""
            if mine and kind in ("application/x-ssa", "application/x-ass"):
                parse = Gst.ElementFactory.make("ssaparse")
                if parse is not None:
                    pipeline.add(parse)
                    parse.sync_state_with_parent()
                    parse.link(sink)
                    parse.get_static_pad("src").add_probe(Gst.PadProbeType.BUFFER, passed)
                    end = parse.get_static_pad("sink")
            elif mine and kind.startswith("text/"):
                pad.add_probe(Gst.PadProbeType.BUFFER, passed)
        pad.link(end)

    demux.connect("pad-added", track)
    bus = pipeline.get_bus()
    ends = time.monotonic() + PATIENCE
    try:
        pipeline.set_state(Gst.State.PAUSED)
        while time.monotonic() < ends:          # the tracks are known once the demuxer has read the head
            message = bus.timed_pop_filtered(20 * Gst.MSECOND, Gst.MessageType.ERROR | Gst.MessageType.EOS)
            if message is not None and message.type == Gst.MessageType.ERROR:
                return None
            if tracks[0] > index and demux.query_position(Gst.Format.TIME)[0]:
                break
        else:
            return None
        lines.clear()
        if not pipeline.seek(1.0, Gst.Format.TIME, Gst.SeekFlags.FLUSH | Gst.SeekFlags.KEY_UNIT, Gst.SeekType.SET,
                             max(0, at - int(back * Gst.SECOND)), Gst.SeekType.SET, at + Gst.MSECOND):
            return None
        pipeline.set_state(Gst.State.PLAYING)
        bus.timed_pop_filtered(int(max(0.1, ends - time.monotonic()) * Gst.SECOND),
                               Gst.MessageType.ERROR | Gst.MessageType.EOS)
    finally:
        pipeline.set_state(Gst.State.NULL)
    return lines[-1] if lines else None
