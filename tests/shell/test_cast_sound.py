"""A cast whose sound is promised and does not come, comes late or stops: the picture goes on (kiteshell.cast.media)."""
import os

import pytest
from test_cast_media import RtpReceiver, gst_or_skip, media, run_loop, ts_pids


class Source:
    """Pictures and sound into one pipe, as wf-recorder writes them; SOUND says when the sound is let through:
    "never", "late" or "stops" (the list of contents names it in each case)."""

    def __init__(self, sound, pictures=True):
        self.sound, self.pictures, self.pipeline, self.fd = sound, pictures, None, None

    def start(self, write_fd):
        from gi.repository import GLib, Gst
        self.fd = os.dup(write_fd)
        self.pipeline = Gst.parse_launch(
            "videotestsrc is-live=true pattern=snow ! video/x-raw,width=320,height=240,framerate=30/1 ! "
            "x264enc tune=zerolatency speed-preset=ultrafast key-int-max=30 bframes=0 bitrate=600 ! "
            "video/x-h264,profile=constrained-baseline ! valve name=pictures ! mpegtsmux name=m latency=200000000 ! fdsink fd=%d sync=false "
            "audiotestsrc is-live=true ! audio/x-raw,rate=48000,channels=2 ! avenc_aac ! aacparse ! valve name=sound ! m." % self.fd)
        valve = self.pipeline.get_by_name("sound")
        self.pipeline.get_by_name("pictures").set_property("drop", not self.pictures)
        shut = {"never": (300, True), "stops": (1500, True)}.get(self.sound)
        if self.sound == "late":
            GLib.timeout_add(300, lambda: valve.set_property("drop", True))
            GLib.timeout_add(4500, lambda: valve.set_property("drop", False))
        elif shut:
            GLib.timeout_add(shut[0], lambda: valve.set_property("drop", shut[1]))
        self.pipeline.set_state(Gst.State.PLAYING)

    def pid(self):
        return None

    def stop(self, wait=3.0):
        from gi.repository import Gst
        if self.pipeline is not None:
            self.pipeline.set_state(Gst.State.NULL)
            self.pipeline = None
            os.close(self.fd)


@pytest.mark.parametrize("sound", ["never", "late", "stops"])
def test_the_picture_goes_on_without_its_sound(sound):
    gst_or_skip()
    rx, failed = RtpReceiver(), []
    cap = media.Capture(lambda on_exit: Source(sound), "127.0.0.1", rx.port, media.free_udp_port(), True, failed.append)
    cap.start()
    run_loop(5)
    rx.packets.clear()
    run_loop(2)
    cap.stop()
    pids = ts_pids(rx.ts())
    rx.close()
    assert not failed and pids.get(media.VIDEO_PID, 0) > 100, (failed, pids)


def test_no_picture_at_all_is_said(monkeypatch):
    gst_or_skip()
    monkeypatch.setattr(media, "NO_PICTURE_MS", 2000)
    rx, failed = RtpReceiver(), []
    cap = media.Capture(lambda on_exit: Source("on", pictures=False), "127.0.0.1", rx.port, media.free_udp_port(), True, failed.append)
    cap.start()
    run_loop(5)
    cap.stop()
    rx.close()
    assert failed and "no picture" in failed[0], failed
