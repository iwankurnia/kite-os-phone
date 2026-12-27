"""Look for codes in the camera's picture while somebody aims it.

    looking = Looking(pipeline's tee, on_found)      ON_FOUND([words]) on the main loop, after each look
    looking.stop()

What it costs: nothing without a viewfinder. With one, a look three times a second at most, on every second point of the picture, in a
thread of its own; and after a look that took long, a pause of eight times as long: never more than an eighth of one core."""
import threading
import time

from gi.repository import GLib, Gst

from . import find

APART = 0.33                    # seconds from look to look, at least
REST = 8                        # ... and this many times what the look took
ENOUGH = 900                    # points on the shorter side: a code half a metre away still has three for each of its squares
KINDS = {"NV12": (0, 1), "NV21": (0, 1), "I420": (0, 1), "YV12": (0, 1), "GRAY8": (0, 1), "YUY2": (0, 2), "YVYU": (0, 2), "UYVY": (1, 2),
         "RGB": (1, 3), "BGR": (1, 3), "RGBx": (1, 4), "BGRx": (1, 4), "RGBA": (1, 4), "BGRA": (1, 4), "xRGB": (2, 4), "xBGR": (2, 4),
         "ARGB": (2, 4), "ABGR": (2, 4)}        # where the brightness (or green) is, and how far it is to the next


def grey(buf, caps):
    """(bytes, width, height) of the brightness of a picture, smaller by whole steps; None when it is of an unknown kind."""
    s = caps.get_structure(0)
    width, height, kind = s.get_value("width"), s.get_value("height"), s.get_value("format") or ""
    if kind not in KINDS or not width or not height:
        return None
    first, apart = KINDS[kind]
    step = max(1, min(width, height) // ENOUGH)
    stride = _stride(buf, caps, width, apart)
    ok, info = buf.map(Gst.MapFlags.READ)
    if not ok:
        return None
    try:
        data = memoryview(info.data)
        if len(data) < stride * (height - 1) + (width - 1) * apart + first + 1:
            return None
        rows = [bytes(data[y * stride + first:y * stride + first + (width - 1) * apart + 1:apart * step]) for y in range(0, height, step)]
    finally:
        buf.unmap(info)
    return b"".join(rows), len(rows[0]), len(rows)


def _stride(buf, caps, width, apart):
    """From one row to the next: as the picture says it, or as GStreamer lays it out."""
    try:
        import gi
        gi.require_version("GstVideo", "1.0")
        from gi.repository import GstVideo
        meta = GstVideo.buffer_get_video_meta(buf)
        if meta is not None:
            return meta.stride[0]
        info = GstVideo.VideoInfo.new_from_caps(caps)
        return info.stride[0]
    except (ImportError, ValueError, AttributeError, TypeError):
        return (width * apart + 3) & ~3


class Looking:
    def __init__(self, tee, on_found, clock=time.monotonic):
        self.tee, self.on_found, self.clock = tee, on_found, clock
        self.picture, self.next, self.over = None, 0.0, False
        self.looks = 0
        self.there = threading.Condition()
        self.pad = tee.get_static_pad("sink")
        self.probe = self.pad.add_probe(Gst.PadProbeType.BUFFER, self._passes)
        threading.Thread(target=self._work, name="qr", daemon=True).start()

    def _passes(self, pad, info):
        """In the camera's own thread: it hands the picture over and goes on."""
        if self.picture is None and self.clock() >= self.next:
            buf, caps = info.get_buffer(), pad.get_current_caps()
            if buf is not None and caps is not None:
                with self.there:
                    self.picture = (buf, caps)
                    self.there.notify()
        return Gst.PadProbeReturn.OK

    def _work(self):
        while True:
            with self.there:
                while self.picture is None and not self.over:
                    self.there.wait()
                if self.over:
                    self.picture = None
                    return
                buf, caps = self.picture
            began = self.clock()
            try:
                small = grey(buf, caps)
                buf = None                      # the camera has few of them
                found = find.find(*small) if small else []
            except Exception as e:              # noqa: BLE001 - the viewfinder goes on whatever a picture was
                print("kite-camera: looking for a code: %s: %s" % (type(e).__name__, e), flush=True)
                found = []
            now = self.clock()
            self.looks += 1
            self.next = max(began + APART, now + REST * (now - began))
            self.picture = None
            GLib.idle_add(self._tell, found)

    def _tell(self, found):
        if not self.over:
            self.on_found(found)
        return False

    def stop(self):
        with self.there:
            self.over = True
            self.there.notify()
        self.pad.remove_probe(self.probe)
