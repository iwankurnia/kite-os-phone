"""How large a picture a phone window asks for: the phone's encoder limits
read from `dumpsys media.player` (kitephone/encoder.py), the size at opening
and at every resize, a smaller window when the encoder still fails, and a
companion that does not answer. A fake adb and stand-ins for the windows (no
phone, no picture)."""
import os
import sys
import time
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "packages", "kite-phone", "usr", "lib", "kite", "phone"))

from kitephone import agent as ag  # noqa: E402
from kitephone import encoder, registry, sessions  # noqa: E402
from kitephone.client import geometry  # noqa: E402
from test_phone_agent import FakeProc, dev, make  # noqa: E402

# `dumpsys media.player` of one phone, shortened: a decoder of the same type comes first
DUMP = """
Media type 'video/hevc':
  Decoder "c2.qti.hevc.decoder" supports
        string size-range = "64x64-8192x8192"
Media type 'video/avc':
  Encoder "c2.qti.avc.encoder" supports
        string block-count-range = "16-34560"
        string performance-point-1920x1088-range = "120-120"
        string size-range = "64x64-4096x2304"
Media type 'video/hevc':
  Encoder "c2.qti.hevc.encoder" supports
      encoder: 1,
        string alignment = "2x2"
        string block-count-range = "36-34816"
        string block-size = "16x16"
        string blocks-per-second-range = "64-1044480"
        int32_t feature-can-swap-width-height = 1
        string measured-frame-rate-3840x2160-range = "31-44"
        string performance-point-1280x720-range = "240-240"
        string performance-point-1920x1088-range = "120-120"
        string performance-point-3840x2160-range = "30-30"
        string size-range = "128x72-4096x4096"
  Encoder "c2.qti.hevc.encoder.cq" supports
        string size-range = "64x64-512x512"
"""
# an Android 17 emulator's (software encoders), shortened
SOFTWARE = """
Media type 'video/avc':
  Encoder "c2.android.avc.encoder" supports
        string block-count-range = "1-8192"
        string block-size = "16x16"
        string blocks-per-second-range = "1-245760"
        string size-range = "16x16-2048x2048"
Media type 'video/hevc':
  Encoder "c2.android.hevc.encoder" supports
        string block-count-range = "1-4096"
        string block-size = "8x8"
        string blocks-per-second-range = "1-259200"
        string size-range = "2x2-512x512"
"""
ONE = encoder.Limits(4096, 4096, 34816, 979200, True, 128, 72)


# ------------------------------------------------------------- reading them --
def test_limits_as_the_phone_says_them():
    assert encoder.parse(DUMP, "h265") == ONE           # the lower of its claim and its performance points
    assert encoder.parse(DUMP, "h264") == encoder.Limits(4096, 2304, 34560, 979200, False, 64, 64)
    assert encoder.parse(DUMP.replace("\n", "\r\n"), "h265") == ONE
    assert encoder.parse(SOFTWARE, "h264") == encoder.Limits(2048, 2048, 8192, 245760, False, 16, 16)
    assert encoder.parse(SOFTWARE, "h265") is None      # 512 x 512: no window streams from that
    # as the phone itself did, 2026-12-24
    assert ONE.fits(2648, 1560, 60) and ONE.fits(2744, 1616, 60) is False     # over the performance points
    assert not ONE.fits(2880, 1704, 60) and ONE.fits(2880, 1704, 30)
    assert not ONE.fits(4400, 2600, 15)
    assert ONE.fits(1000, 2000, 0) and not ONE.fits(2880, 1704, 0)            # no frame rate said: 60


@pytest.mark.parametrize("text", [
    None, "", "Media type 'video/avc':\n", "Media type 'video/hevc':\n  Encoder \"x\" supports\n",
    DUMP.replace("4096x4096", "0x0"), DUMP.replace("128x72-4096x4096", "4096"),
    DUMP.replace("4096x4096", "9" * 5000 + "x" + "9" * 5000),
    DUMP.replace("36-34816", "0-1"), DUMP.replace("64-1044480", "1-1"),
    "Can't find service: media.player\n", "\0\xff" * 1000, "Media type 'video/hevc':\n" + "x" * 100000,
])
def test_malformed_dumps_say_nothing(text):
    assert encoder.parse(text, "h265") is None


def test_odd_dumps():
    # blocks counted in 8 x 8, as some encoders do
    small = DUMP.replace("16x16", "8x8").replace("36-34816", "36-139264").replace("64-1044480", "256-4177920")
    assert encoder.parse(small, "h265") == ONE
    # cut off within the encoder: what was read counts, the sides being the last thing said
    assert encoder.parse(DUMP[:DUMP.index("128x72")], "h265") is None
    # nothing about blocks: only the sides
    bare = "Media type 'video/avc':\n  Encoder \"a\" supports\n        string size-range = \"16x16-1920x1088\"\n"
    assert encoder.parse(bare, "h264") == encoder.Limits(1920, 1088, 0, 0, False, 16, 16)
    began = time.monotonic()
    encoder.parse("Media type 'video/hevc':\n  Encoder \"a\" supports\n" + "        string a = \"1-2\"\n" * 2000000, "h265")
    assert time.monotonic() - began < 10                # 50 MB: only its start is read


def test_limits_kept_as_text():
    assert encoder.from_text(ONE.text()) == ONE
    for bad in (None, 5, "", "4096 4096", "0 0 1 1 1 0 0", "a b c d e f g", "-1 4096 0 0 0 0 0",
                "4096 4096 34816 979200 1 128 72 9", "9" * 20 + " 4096 0 0 0 0 0"):
        assert encoder.from_text(bad) is None
    less = ONE
    for _ in range(4):
        less = less.below(1280, 736, 60)
        assert encoder.from_text(less.text()) == less   # a learnt limit reaches the window too


# ---------------------------------------------------------------- the size --
def test_picture_as_large_as_the_encoder_takes():
    def at(w, h, quality, fps=60, scale=1.0):
        return geometry.display_pixels(w, h, scale * quality, limits=ONE, fps=fps)
    # inside the maximum: the quality chosen by hand, no more
    assert at(784, 1640, 1) == (784, 1640)
    assert at(2880, 1700, 0.8) == (2304, 1360)
    assert at(1440, 850, 0.8, scale=2.0) == (2304, 1360)
    # a full-screen window at 100 % asks for more than the encoder takes: lowered, the same shape
    w, h = at(2880, 1704, 1)
    assert ONE.fits(w, h, 60) and 2560 < w < 2880 and abs(w / h - 2880 / 1704) < 0.02
    assert not ONE.fits(w + 32, h + 24, 60)             # and as large as it can be
    assert at(2880, 1704, 1, fps=30) == (2880, 1704)    # Battery saver's 30: the whole of it
    assert at(784, 1640, 1) == (784, 1640)              # smaller again: the whole quality again
    # every size: never more than asked for, always inside, multiples of 8
    for x in range(200, 5200, 173):
        for y in range(200, 3200, 211):
            a, b = at(x, y, 0.9)
            assert ONE.fits(a, b, 60) and a <= x * 0.9 + 4 and b <= y * 0.9 + 4 and a % 8 == b % 8 == 0
            assert at(y, x, 0.9) == (b, a) or min(x, y) * 0.9 < 128     # a tall window as a wide one
    # nothing, one point, and a shape no encoder makes
    assert at(0, 10, 1) is None and at(10, -1, 1) is None and at(10, 10, 0) is None
    assert at(1, 1, 0.5) == (72, 72)                    # raised to the encoder's smallest
    assert ONE.fits(*at(100000, 1, 1), 60)


def test_without_limits_as_before():
    assert geometry.display_pixels(1470, 923, 1.4) == (1920, 1206)
    assert geometry.display_pixels(403, 821, 1) == (403, 821)


def test_a_picture_that_turns_fits_both_ways():
    avc = encoder.parse(DUMP, "h264")                   # 4096 x 2304, and not 2304 x 4096
    assert avc.largest(1440, 3200, 30)[1] <= 2304
    assert avc.largest(3200, 1440, 30) == (3200, 1440)
    w, h = avc.largest(3200, 1440, 30, turns=True)
    assert avc.fits(w, h, 30) and avc.fits(h, w, 30) and w == 2304
    # told the longer side only, the phone makes the shorter one up to 7 longer than ours
    for side in range(400, 4000, 57):
        w, h = ONE.largest(side * 1080 / 2340, side, 60, turns=True)
        assert ONE.fits(-(-h * 1080 // 2340), h, 60)


def test_the_display_keeps_its_layout():
    assert encoder.capped_display("824x1800/320", ONE, 60) == "824x1800/320"
    assert encoder.capped_display("824x1800/320", None, 60) == "824x1800/320"
    weak = encoder.Limits(1920, 1920, 8160, 244800)     # 1080p at 30
    size, dpi = encoder.capped_display("824x1800/320", weak, 60).split("/")
    w, h = (int(x) for x in size.split("x"))
    assert weak.fits(w, h, 60) and h < 1800
    assert abs(w * 160 / int(dpi) - 412) < 6 and abs(h * 160 / int(dpi) - 900) < 6     # as many dp


# --------------------------------------------------------- read once, kept --
def answer(fake, wanted, reply):
    real = fake.run

    def run(*args, **kw):
        if " ".join(args).startswith(wanted):
            fake.calls.append((kw.get("serial"),) + args)
            return reply() if callable(reply) else reply
        return real(*args, **kw)
    fake.run = run


def asked(fake, words):
    return sum(words in " ".join(str(x) for x in c) for c in fake.calls)


def test_limits_are_read_once_and_kept(tmp_path, monkeypatch):
    a, fake = make(tmp_path, monkeypatch)
    fake.props["AQ1"] = ("AQ1SERIAL", "M", "17", "")
    says = {"rc": 1, "out": ""}
    answer(fake, "shell dumpsys media.player", lambda: (says["rc"], says["out"], ""))
    a.on_devices([dev("AQ1")])
    assert asked(fake, "dumpsys media.player") == 1 and "encoder_limits" not in a.reg.phones["aq1serial"]
    a.on_devices([])
    says.update(rc=0, out="Can't find service: media.player\n")
    a.on_devices([dev("AQ1")])                          # no answer the first time: asked again
    assert asked(fake, "dumpsys media.player") == 2 and "encoder_limits" not in a.reg.phones["aq1serial"]
    a.on_devices([])
    says.update(out=DUMP)
    a.on_devices([dev("AQ1")])
    assert a.limits_of("aq1serial", "h265") == ONE and a.limits_of("aq1serial", "h264").height == 2304
    assert registry.Registry().encoder_limits("aq1serial", "h265") == ONE
    a.on_devices([])
    a.on_devices([dev("AQ1")])
    assert asked(fake, "dumpsys media.player") == 3 and not a.reading_limits
    # a file changed by hand
    for bad in ("x", [], {"h265": 5}, None):
        a.reg.phones["aq1serial"]["encoder_limits"] = bad
        assert a.limits_of("aq1serial", "h265") is None
    assert a.limits_of("gone", "h265") is None


# ------------------------------------------------------ opening, and failing --
class Ended:
    def __init__(self, status):
        self.status = status

    def wait_finish(self, res):
        pass

    def get_if_exited(self):
        return True

    def get_exit_status(self):
        return self.status


def opened(tmp_path, monkeypatch, codec="h265", limits=ONE, own=True, screen=(1.0, 1720), max_fps=60):
    """An agent with one phone whose windows are caught as they start:
    (agent, [(argv, env)])."""
    a, fake = make(tmp_path, monkeypatch)
    fake.props["AQ1"] = ("AQ1SERIAL", "M", "17", "")
    a.on_devices([dev("AQ1")])
    a.reg.set_screen("aq1serial", [1080, 2340, 440])
    a.reg.set_codec("aq1serial", codec)
    if limits:
        a.reg.set_encoder_limits("aq1serial", {codec: limits.text()})
    a.settings["max_fps"] = max_fps
    a.own_window = {"h264": own, "h265": own}
    a.await_window = a.await_no_more = lambda s: None
    a.splash = lambda s: None
    monkeypatch.setattr(ag.sessions, "screen", lambda: screen)
    started = []

    class Launcher:
        def __init__(self, flags):
            pass

        new = classmethod(lambda cls, flags: cls(flags))

        def set_environ(self, env):
            self.env = dict(e.split("=", 1) for e in env)

        def spawnv(self, argv):
            if "logcat" not in argv:        # (watch_drops)
                started.append((argv, self.env))
            p = FakeProc()
            p.wait_async = lambda *args: None
            p.get_stdout_pipe = lambda: None
            return p
    monkeypatch.setattr(ag, "Gio", types.SimpleNamespace(
        SubprocessLauncher=Launcher, SubprocessFlags=ag.Gio.SubprocessFlags,
        DataInputStream=types.SimpleNamespace(new=lambda pipe: types.SimpleNamespace(
            read_line_async=lambda *args: None))))
    return a, started


def option(argv, name):
    return next((x.split("=", 1)[1] for x in argv if x.startswith(name + "=")), None)


def launch(a, package="com.x"):
    a.m_LaunchApp("aq1serial", package)
    return a.sessions[("aq1serial", package)]


def test_a_window_opens_at_what_fits(tmp_path, monkeypatch):
    a, started = opened(tmp_path, monkeypatch, screen=(2.0, 1100))
    s = launch(a)
    argv, env = started[-1]
    assert option(argv, "--new-display") == "632x1360/256"      # 393 x 851 dp at 2 x 80 %, as before
    assert env["KITE_PHONE_LIMITS"] == ONE.text() and "KITE_PHONE_POINTS" not in env
    assert s.asked == (632, 1360) and s.max_fps == 60
    # a weak encoder: a smaller picture in a window as large
    weak = encoder.Limits(1920, 1920, 8160, 122400, True)
    a.reg.set_encoder_limits("aq1serial", {"h265": weak.text()})
    launch(a, "com.weak")
    argv, env = started[-1]
    w, h = sessions.pixels(option(argv, "--new-display"))
    assert weak.fits(w, h, 60) and h < 1360
    assert env["KITE_PHONE_POINTS"] == "395x850"
    # kept at the phone's own size, and the phone's own screen: the video is capped
    sessions.keep_phone_size("com.kept", True)
    launch(a, "com.kept")
    argv, env = started[-1]
    most = int(option(argv, "--max-size"))
    assert option(argv, "--new-display") == "1080x2340/440" and weak.fits(-(-most * 1080 // 2340), most, 60)
    a.m_MirrorScreen("aq1serial")
    assert int(option(started[-1][0], "--max-size")) == most
    # Battery saver's 30 frames: twice the picture
    a.settings["max_fps"] = 30
    launch(a, "com.slow")
    assert option(started[-1][0], "--new-display") == "632x1360/256"


def test_without_limits_nothing_changes(tmp_path, monkeypatch):
    a, started = opened(tmp_path, monkeypatch, limits=None)
    s = launch(a)
    argv, env = started[-1]
    assert "KITE_PHONE_LIMITS" not in env and "KITE_PHONE_POINTS" not in env and s.asked == (392, 848)
    del a.reg.phones["aq1serial"]["screen"]
    a.m_MirrorScreen("aq1serial")
    assert option(started[-1][0], "--max-size") is None
    assert a.sessions[("aq1serial", sessions.SCREEN)].asked is None


def test_scrcpy_opens_at_the_same_size(tmp_path, monkeypatch):
    weak = encoder.Limits(1920, 1920, 8160, 122400, True)
    a, started = opened(tmp_path, monkeypatch, limits=weak, own=False, screen=(2.0, 1100))
    s = launch(a)
    assert not s.own and weak.fits(*sessions.pixels(option(started[-1][0], "--new-display")), 60)
    # its server's words come through scrcpy: opened smaller too
    a.session_line(s, "[server] ERROR: Capture/encoding error: java.lang.IllegalStateException")
    before = s.asked
    a.on_session_end(Ended(1), None, s)
    assert len(started) == 2 and encoder.blocks(*s.asked) <= encoder.blocks(*before)


ERROR = "WARN: server: [server] ERROR: Capture/encoding error: java.lang.IllegalStateException"


def test_an_encoder_that_fails_gets_a_smaller_picture(tmp_path, monkeypatch):
    a, started = opened(tmp_path, monkeypatch)
    s = launch(a)
    a.session_line(s, "SIZE: 2648x1560")                # made full screen
    assert s.asked == (2648, 1560) and "SIZE" not in s.log
    s.started -= 60                                     # not a quick failure: the window worked before
    a.session_line(s, ERROR)
    a.session_line(s, "SIZE: 400x800")                  # dragged small again before the stream ended
    a.session_line(s, ERROR)
    a.on_session_end(Ended(1), None, s)
    assert len(started) == 2 and s.codec == "h265" and s.encoder_options and not s.restarted
    assert a.reg.phones["aq1serial"]["codec"] == "h265"     # the codec is not to blame
    less = encoder.from_text(started[-1][1]["KITE_PHONE_LIMITS"])
    assert less.rate == encoder.blocks(2648, 1560) * 60 * 3 // 4 and not less.fits(2648, 1560, 60)
    assert a.reg.encoder_limits("aq1serial", "h265") == ONE     # learnt, not written down
    assert not [m for m in a.messages if m[0] == "error"]
    # the phone's other windows have it too, its other codec has not
    assert a.limits_of("aq1serial", "h265") == less and a.limits_of("aq1serial", "h264") is None
    # it ends after a few steps, whatever the window asks for
    n = 0
    while ("aq1serial", "com.x") in a.sessions:
        n += 1
        assert n < 10
        s.started -= 60
        a.session_line(s, "SIZE: 2648x1560")
        a.session_line(s, ERROR)
        a.on_session_end(Ended(1), None, s)
    assert s.shrunk == encoder.SHRINK_MOST and n == encoder.SHRINK_MOST
    assert a.messages[-1] == ("error", "com.x: The phone could not send the picture.")


def test_when_a_failure_is_not_the_size(tmp_path, monkeypatch):
    a, started = opened(tmp_path, monkeypatch)

    def end(size="2648x1560", error=True, status=1, ago=0, closing=False, there=True):
        s = launch(a)
        a.session_line(s, "SIZE: " + size)
        if error:
            a.session_line(s, ERROR)
            s.encode_error = (s.encode_error[0] - ago, s.encode_error[1])
        s.started -= 60
        s.closing = closing
        n = len(started)
        if not there:
            a.live.clear()
        a.on_session_end(Ended(status), None, s)
        assert len(started) == n and not a.encoder_less and ("aq1serial", "com.x") not in a.sessions
    end(size="1280x720")                                # small already: another fault
    end(error=False)                                    # nothing about the encoder
    end(ago=30)                                         # an error it got over long ago
    end(closing=True)                                   # closed by the person
    end(status=0)
    end(there=False)                                    # the cable was pulled
    # small and quick: the usual retries, the encoder's options first
    a.on_devices([])
    a.on_devices([dev("AQ1")])
    s = launch(a)
    a.session_line(s, "SIZE: 640x480")
    a.session_line(s, ERROR)
    a.on_session_end(Ended(1), None, s)
    assert not s.encoder_options and s.codec == "h265" and not s.shrunk


def test_a_phone_that_did_not_say_gets_smaller_too(tmp_path, monkeypatch):
    a, started = opened(tmp_path, monkeypatch, limits=None)
    s = launch(a)
    a.session_line(s, "SIZE: 1920x1200")
    a.session_line(s, ERROR)
    a.on_session_end(Ended(1), None, s)
    less = encoder.from_text(started[-1][1]["KITE_PHONE_LIMITS"])
    assert less.width == encoder.MAX_SIDE and not less.fits(1920, 1200, 60) and less.fits(1600, 1000, 60)


def test_two_phones_keep_their_own(tmp_path, monkeypatch):
    a, started = opened(tmp_path, monkeypatch)
    a.reg.add("other", "Other", "OT1")
    a.reg.set_encoder_limits("other", {"h265": ONE.text()})
    s = launch(a)
    a.session_line(s, "SIZE: 2648x1560")
    a.session_line(s, ERROR)
    a.on_session_end(Ended(1), None, s)
    assert a.limits_of("other", "h265") == ONE != a.limits_of("aq1serial", "h265")


def test_lines_of_the_stream_before_are_not_heard(tmp_path, monkeypatch):
    a, started = opened(tmp_path, monkeypatch)
    s = launch(a)
    old = s.lines
    old.read_line_finish_utf8 = lambda res: (ERROR, len(ERROR))
    a.spawn(s)
    a.on_session_line(old, None, s)
    assert s.encode_error is None and s.lines is not old


# ------------------------------------------------- a companion that is silent --
def test_a_companion_that_cannot_be_read_is_not_installed_over(tmp_path, monkeypatch):
    a, fake = make(tmp_path, monkeypatch)
    waits, installed = [], []
    monkeypatch.setattr(ag.time, "sleep", waits.append)
    apk = tmp_path / "companion.apk"
    apk.write_bytes(b"apk")
    monkeypatch.setattr(ag.companion, "APK", str(apk))
    fake.install = lambda serial, path: installed.append(serial) or True
    good = "package:%s versionCode:%d\n" % (ag.companion.PACKAGE, ag.companion.MIN_VERSION)
    replies = [(1, "", "device offline"), (1, "", "device offline")]
    answer(fake, "shell pm list packages --show-versioncode", lambda: replies.pop(0))
    assert not a.ensure_companion("AQ1")
    assert waits == [2] and not installed and not replies and a.companion_silent == {"AQ1"}
    assert not asked(fake, "pm grant")
    # the second time it answers
    replies[:] = [(124, "", "timed out"), (0, good, "")]
    assert a.ensure_companion("AQ1") and not installed and not a.companion_silent
    # it answers that there is none: installed, without a wait
    replies[:] = [(0, "", "")]
    del waits[:]
    assert a.ensure_companion("AQ1") and installed == ["AQ1"] and not waits


def test_a_silent_companion_is_asked_again_later(tmp_path, monkeypatch):
    # its lock runs already, so nothing else would start its notifications
    a, fake = make(tmp_path, monkeypatch)
    fake.props["AQ1"] = ("AQ1SERIAL", "M", "17", "")
    monkeypatch.setattr(ag.companion, "read_state",
                        lambda data: {"lock": True, "auto_connect": False, "usb_on_demand": True})
    timers, on = [], []
    monkeypatch.setattr(ag.GLib, "timeout_add_seconds", lambda s, f, *x: timers.append((f, x)) or len(timers))
    monkeypatch.setattr(a, "extras_on", lambda pid, serial: on.append(pid))
    silent = {"now": True}

    def ensure(serial):
        (a.companion_silent.add if silent["now"] else a.companion_silent.discard)(serial)
        return not silent["now"]
    monkeypatch.setattr(a, "ensure_companion", ensure)
    a.on_devices([dev("AQ1")])
    again = [f for f, _ in timers if f.__name__ == "again"]
    assert "aq1serial" in a.linked and not on and len(again) == 1
    silent["now"] = False
    again[0]()
    assert on == ["aq1serial"] and len([f for f, _ in timers if f.__name__ == "again"]) == 1


def test_refreshing_without_an_answer_keeps_the_apps(tmp_path, monkeypatch):
    a, fake = make(tmp_path, monkeypatch)
    monkeypatch.setattr(ag.time, "sleep", lambda s: None)
    a.reg.add("p1", "P", "AQ1")
    a.reg.save_apps("p1", [{"package": "com.a", "label": "A", "icon_hash": "1"}], "companion")
    listed = []
    a.run_scrcpy_list = lambda serial: listed.append(serial) or (1, "", "")
    answer(fake, "shell pm list packages", (1, "", "device offline"))
    a.refreshing.add("p1")
    ag.Agent.apps_worker(a, "p1", "AQ1")
    assert a.reg.apps("p1")[0]["icon_hash"] == "1" and not listed and not a.refreshing
    assert "did not answer" in a.messages[-1][1]


def test_battery_saver_never_asks_for_larger_pictures():
    limits = encoder.Limits(4096, 4096, 34816, 979200, True)
    assert encoder.for_power(None, "saving") is None
    for mode in ("balanced", "ac", "full", None):
        assert encoder.for_power(limits, mode) == limits
    saving = encoder.for_power(limits, "saving")
    for w, h in ((2880, 1720), (1720, 2880), (3840, 1080), (1200, 800)):
        small = saving.largest(w, h, 30)
        assert max(small) <= encoder.MAX_SIDE and small <= limits.largest(w, h, 30)
        assert encoder.from_text(saving.text()).largest(w, h, 30) == small      # as the window reads it
    assert saving.largest(1200, 800, 30) == (1200, 800)
