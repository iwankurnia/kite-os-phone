"""Sound Recorder's recording engine: one GStreamer pipeline (no GTK).

    rec = Engine(path, fmt, quality, device, on_level, on_done, on_error)
    rec.start(); rec.pause(); rec.resume(); rec.stop()
    rec.seconds()          what has been recorded so far
    rec.set_levels(on)     the level meter's messages on or off

Pause without a gap or a click. At Pause, the sound fades out over FADE_MS (a GstController ramp on
the `fade` volume, from LEAD_MS ahead, which no captured buffer has reached
yet) and the buffers after it are left out at the `gate`; at Resume it fades
in again. The first buffer after a pause is moved up in time to follow the
last one written exactly, so the encoder and the file see one unbroken
stream: no silence where the pause was, and the two pieces meet in silence.
While paused nothing is written; the level meter is off.

Paused, nobody listens: REST_MS after Pause, when the fade has been written,
the pipeline rests too. GStreamer's time stands still with it, and the sound
server lets go of the microphone, so its sign in the status bar and the tray
goes out, as it should: people pause to say something that is not for the
recording. Until 2026-12-27 it stayed open. Resume opens it again, which takes
a tenth of a second.

Battery: while recording, the capture and the encoder run (MP3 at 48 kHz:
about 1 % of one core on the Fujitsu); the level meter posts a message
every 50 ms only while the window is in sight (set_levels). Nothing runs
when no recording is being made.
"""
import os
import sys

import gi

gi.require_version("Gst", "1.0")
gi.require_version("GstController", "1.0")
from gi.repository import GLib, Gst, GstController  # noqa: E402

from . import common, recorderdata as rd  # noqa: E402

FADE_MS = 15
LEAD_MS = 30
REST_MS = 300                   # after Pause: the fade is in the file by then
_ready = False


def init():
    global _ready
    if not _ready:
        Gst.init(None)
        _ready = True


class Engine:
    def __init__(self, path, fmt, quality, device="", on_level=None, on_done=None, on_error=None, source=None):
        init()
        self.path, self.fmt = path, fmt
        self.on_level, self.on_done, self.on_error = on_level, on_done, on_error
        self.state = rd.IDLE
        self.pipeline = Gst.parse_launch(rd.pipeline_description(fmt, quality, path, device, source))
        self.fade = self.pipeline.get_by_name("fade")
        self.level = self.pipeline.get_by_name("level")
        self.control = GstController.InterpolationControlSource()
        self.control.set_property("mode", GstController.InterpolationMode.LINEAR)
        self.fade.add_control_binding(GstController.DirectControlBinding.new_absolute(self.fade, "volume", self.control))
        self.control.set(0, 1.0)
        # the gate's state, used from GStreamer's streaming thread
        self.rest = 0                   # the timer that lets go of the microphone in a pause
        self.resting = False            # it has
        self.safe = lambda: None        # ends what writes the file out while it grows
        self.drop_from = None           # ns: buffers from here are left out (a pause)
        self.resume_at = None           # ns: ... until here (the resume)
        self.shift = 0                  # ns the stream is moved up by (the pauses so far)
        self.next_out = 0               # ns: where the last buffer written ended, in the file's time
        gate = self.pipeline.get_by_name("gate").get_static_pad("src")
        gate.add_probe(Gst.PadProbeType.BUFFER, self._gate)
        bus = self.pipeline.get_bus()
        bus.add_signal_watch()
        self.bus_handler = bus.connect("message", self._message)

    # ---- the streaming thread ----
    def _gate(self, _pad, info):
        buf = info.get_buffer()
        pts, dur = buf.pts, buf.duration
        if pts == Gst.CLOCK_TIME_NONE:
            return Gst.PadProbeReturn.OK
        if dur == Gst.CLOCK_TIME_NONE:
            dur = 0
        if self.drop_from is not None and pts >= self.drop_from:
            if self.resume_at is None or pts + dur <= self.resume_at:
                return Gst.PadProbeReturn.DROP
            # the first buffer of the resumed sound: right after the last one written
            self.shift = pts - self.next_out
            self.drop_from = self.resume_at = None
        buf.pts = pts - self.shift
        self.next_out = buf.pts + dur
        return Gst.PadProbeReturn.OK

    # ---- control ----
    def running_time(self):
        clock = self.pipeline.get_clock()
        if clock is None:
            return 0
        return max(0, clock.get_time() - self.pipeline.get_base_time())

    def start(self):
        try:
            rd.note_recording(self.path, self.fmt)
        except OSError as e:            # a full disk: the recording itself says so
            print("kite-recorder: %s" % e, file=sys.stderr)
        if self.pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            self._fail("The microphone could not be opened.")
            return False
        self.state = rd.RECORDING
        self.safe = common.safe_meanwhile(lambda: self.path if self.state == rd.RECORDING else None)
        return True

    def pause(self):
        if self.state != rd.RECORDING:
            return
        t = self.running_time() + LEAD_MS * Gst.MSECOND
        self.control.unset_all()
        self.control.set(t, 1.0)
        self.control.set(t + FADE_MS * Gst.MSECOND, 0.0)
        self.resume_at = None
        self.drop_from = t + FADE_MS * Gst.MSECOND
        self.state = rd.PAUSED
        self.set_levels(False)
        self.rest = GLib.timeout_add(REST_MS, self._let_go)

    def _let_go(self):
        self.rest = 0
        if self.state == rd.PAUSED and self.pipeline is not None:
            self.resting = self.pipeline.set_state(Gst.State.PAUSED) != Gst.StateChangeReturn.FAILURE
        return False

    def _no_rest(self):
        if self.rest:
            GLib.source_remove(self.rest)
            self.rest = 0

    def resume(self):
        if self.state != rd.PAUSED:
            return
        self._no_rest()
        if self.resting:
            self.resting = False
            if self.pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
                self._fail("The microphone could not be opened again.")
                return
        t = max(self.running_time() + LEAD_MS * Gst.MSECOND, (self.drop_from or 0) + Gst.MSECOND)
        self.control.unset_all()
        self.control.set(t, 0.0)
        self.control.set(t + FADE_MS * Gst.MSECOND, 1.0)
        self.resume_at = t
        self.state = rd.RECORDING

    def stop(self):
        """Finish the file (the encoder's last frames, a WAV's header); then
        on_done(path)."""
        if self.state not in (rd.RECORDING, rd.PAUSED):
            return
        self._end()

    def _end(self):
        """The end of the stream, from the microphone on; from the gate on when that rests, so that it stays shut."""
        self._no_rest()
        self.state = rd.STOPPING
        self.set_levels(False)
        if not self.resting:
            self.pipeline.send_event(Gst.Event.new_eos())
            return
        self.resting = False
        sources = self.pipeline.iterate_sources()
        while (found := sources.next())[0] == Gst.IteratorResult.OK:
            found[1].set_locked_state(True)
            found[1].set_state(Gst.State.NULL)
        self.pipeline.set_state(Gst.State.PLAYING)
        self.pipeline.get_by_name("gate").get_static_pad("sink").send_event(Gst.Event.new_eos())

    def finish_now(self, timeout=2.0):
        """Finish the file at once, with no main loop to come (the window is
        going: sign-out, the app host told to stop): end-of-stream is sent
        and waited for on the bus for up to TIMEOUT seconds, so the encoder
        writes its last frames and a WAV its header. If it does not come in
        time, the pipeline is stopped all the same and a WAV's header is set
        from its length. Then on_done(path)."""
        if self.pipeline is None or self.state not in (rd.RECORDING, rd.PAUSED, rd.STOPPING):
            return
        if self.state != rd.STOPPING:
            self._end()
        msg = self.pipeline.get_bus().timed_pop_filtered(int(max(0.0, timeout) * Gst.SECOND),
                                                         Gst.MessageType.EOS | Gst.MessageType.ERROR)
        if msg is not None and msg.type == Gst.MessageType.ERROR:
            err, _debug = msg.parse_error()
            print("kite-recorder: %s" % err.message, file=sys.stderr)
        self.close()
        self.state = rd.IDLE
        if os.path.isfile(self.path):
            if os.path.getsize(self.path) == 0:
                os.unlink(self.path)
            elif self.path.endswith(".wav"):
                rd.repair_wav(self.path)          # a no-op when the header was written
        rd.clear_note()
        if self.on_done:
            self.on_done(self.path)

    def set_levels(self, on):
        self.level.set_property("post-messages", bool(on) and self.state == rd.RECORDING)

    def seconds(self):
        if self.state == rd.PAUSED and self.drop_from is not None:
            return max(0, min(self.next_out, self.drop_from - self.shift)) / Gst.SECOND
        return self.next_out / Gst.SECOND

    def close(self):
        self.safe()
        self.safe = lambda: None
        self._no_rest()
        if self.pipeline is not None:
            self.pipeline.set_state(Gst.State.NULL)
            bus = self.pipeline.get_bus()
            bus.disconnect(self.bus_handler)
            bus.remove_signal_watch()
            self.pipeline = None

    # ---- messages, on the main loop ----
    def _message(self, _bus, message):
        t = message.type
        if t == Gst.MessageType.EOS:
            self.close()
            self.state = rd.IDLE
            common.written_out(self.path)
            rd.clear_note()
            if self.on_done:
                self.on_done(self.path)
        elif t == Gst.MessageType.ERROR:
            err, debug = message.parse_error()
            print("kite-recorder: %s (%s)" % (err.message, debug), file=sys.stderr)
            self._fail(err.message)
        elif t == Gst.MessageType.ELEMENT and self.on_level is not None:
            s = message.get_structure()
            if s is not None and s.get_name() == "level":
                peaks = s.get_value("peak")
                if peaks:
                    self.on_level(max(peaks))

    def _fail(self, text):
        was = self.state
        self.close()
        self.state = rd.IDLE
        rd.clear_note()
        if was in (rd.RECORDING, rd.PAUSED, rd.STOPPING) and os.path.isfile(self.path):
            if os.path.getsize(self.path) == 0:
                os.unlink(self.path)
            elif self.path.endswith(".wav"):
                rd.repair_wav(self.path)
        if self.on_error:
            GLib.idle_add(lambda: (self.on_error(text), False)[1])
