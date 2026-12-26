"""KiteOS Camera: camera modes from caps, the size Camera picks, file names,
the state machine (shown, hidden, recording, errors), timers, error words,
the microphone level, settings, and the launcher (no GTK, no GStreamer)."""
import configparser
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
SHELL = os.path.join(ROOT, "packages", "kite-shell")
sys.path.insert(0, os.path.join(SHELL, "usr", "lib", "kite", "apps"))
from kiteapps import cameradata as cd  # noqa: E402

# What a typical USB 2 laptop camera says (Gst.Caps.to_string() of its device).
UVC = ("video/x-raw, format=(string)YUY2, width=(int)1280, height=(int)720, pixel-aspect-ratio=(fraction)1/1, "
       "framerate=(fraction)10/1; "
       "video/x-raw, format=(string)YUY2, width=(int)640, height=(int)480, pixel-aspect-ratio=(fraction)1/1, "
       "framerate=(fraction){ 30/1, 15/1 }; "
       "image/jpeg, width=(int)1920, height=(int)1080, pixel-aspect-ratio=(fraction)1/1, "
       "framerate=(fraction){ 30/1, 15/1 }; "
       "image/jpeg, width=(int)1280, height=(int)720, pixel-aspect-ratio=(fraction)1/1, "
       "framerate=(fraction){ 60/1, 30/1 }; "
       "image/jpeg, width=(int)640, height=(int)480, pixel-aspect-ratio=(fraction)1/1, "
       "framerate=(fraction)30/1; "
       "video/x-h264, stream-format=(string)byte-stream, width=(int)1920, height=(int)1080, framerate=(fraction)30/1")
IR = ("video/x-raw, format=(string)GRAY8, width=(int)640, height=(int)360, framerate=(fraction)15/1; "
      "video/x-raw, format=(string)GRAY8, width=(int)340, height=(int)340, framerate=(fraction)15/1")


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()


# ------------------------------------------------------------------ caps --
def test_parse_caps_lists_raw_and_mjpeg_modes():
    modes = cd.parse_caps(UVC)
    kinds = {(m.kind, m.width, m.height, m.fps) for m in modes}
    assert ("raw", 1280, 720, 10.0) in kinds
    assert ("raw", 640, 480, 30.0) in kinds and ("raw", 640, 480, 15.0) in kinds
    assert ("jpeg", 1920, 1080, 30.0) in kinds and ("jpeg", 1280, 720, 60.0) in kinds
    assert not [m for m in modes if m.width == 1920 and m.kind == "raw"]       # H.264 stream left out
    raw = [m for m in modes if m.kind == "raw"][0]
    assert raw.format == "YUY2" and raw.rate == "10/1"


def test_parse_caps_ranges_and_lists():
    text = ("video/x-raw, format=(string){ YUY2, NV12 }, width=(int)[ 1, 2147483647 ], "
            "height=(int)[ 1, 2147483647 ], framerate=(fraction)[ 0/1, 2147483647/1 ]")
    modes = cd.parse_caps(text)
    sizes = sorted({(m.width, m.height) for m in modes})
    assert sizes == [(640, 480), (1280, 720), (1920, 1080)]
    assert {m.fps for m in modes} == {30.0} and {m.format for m in modes} == {"YUY2", "NV12"}
    # caps features and NTSC rates
    modes = cd.parse_caps("video/x-raw(memory:DMABuf), format=(string)NV12, width=(int)1280, height=(int)720, "
                          "framerate=(fraction)30000/1001")
    assert len(modes) == 1 and abs(modes[0].fps - 29.97) < 0.01 and modes[0].rate == "30000/1001"
    assert cd.parse_caps("") == [] and cd.parse_caps("audio/x-raw, rate=(int)48000") == []


def test_infrared_camera_is_left_out():
    assert cd.is_infrared(IR, "Integrated Camera")
    assert cd.parse_caps(IR) == []
    assert not cd.is_infrared(UVC, "Integrated Camera")
    assert cd.is_infrared(UVC, "Integrated IR Camera")


def test_best_mode_prefers_uncompressed_at_the_same_rate():
    modes = cd.parse_caps(UVC)
    m = cd.best_mode(modes, 640, 480)
    assert m.kind == "raw" and m.fps == 30.0                 # YUY2 30 beats MJPEG 30: nothing to decode
    m = cd.best_mode(modes, 1280, 720)
    assert m.kind == "jpeg" and m.fps == 30.0                # 30 fps MJPEG beats 10 fps YUY2; 60 is over the cap
    assert cd.best_mode(modes, 1, 1) is None


def test_sizes_largest_first_without_slow_ones():
    choices = cd.sizes(cd.parse_caps(UVC))
    assert [(w, h) for w, h, _m in choices] == [(1920, 1080), (1280, 720), (640, 480)]
    slow = cd.parse_caps("video/x-raw, format=(string)YUY2, width=(int)1600, height=(int)1200, "
                         "framerate=(fraction)5/1; " + UVC)
    assert (1600, 1200) not in [(w, h) for w, h, _m in cd.sizes(slow)]
    only_slow = cd.parse_caps("video/x-raw, format=(string)YUY2, width=(int)1600, height=(int)1200, "
                              "framerate=(fraction)5/1")
    assert [(w, h) for w, h, _m in cd.sizes(only_slow)] == [(1600, 1200)]


def test_auto_size_full_hd_or_hd_in_battery_saver():
    choices = cd.sizes(cd.parse_caps(UVC))
    assert cd.auto_size(choices)[:2] == (1920, 1080)
    assert cd.auto_size(choices, True)[:2] == (1280, 720)
    assert cd.auto_size(choices, "saving")[:2] == (1280, 720)
    assert cd.auto_size(choices, "balanced")[:2] == (1280, 720)   # no MJPEG 1080p decode on Balanced
    assert cd.auto_size(choices, "ac")[:2] == (1920, 1080)
    assert cd.auto_size(choices, "full")[:2] == (1920, 1080)
    four_k = cd.parse_caps("image/jpeg, width=(int)3840, height=(int)2160, framerate=(fraction)30/1; " + UVC)
    assert cd.auto_size(cd.sizes(four_k))[:2] == (1920, 1080)
    assert cd.auto_size([]) is None
    slow = cd.sizes(cd.parse_caps("video/x-raw, format=(string)YUY2, width=(int)1280, height=(int)720, "
                                  "framerate=(fraction)15/1; video/x-raw, format=(string)YUY2, width=(int)640, "
                                  "height=(int)480, framerate=(fraction)20/1"))
    assert cd.auto_size(slow)[:2] == (640, 480)               # nothing smooth: the quickest


def test_size_keys_labels_and_caps():
    choices = cd.sizes(cd.parse_caps(UVC))
    assert cd.find_size(choices, "1280x720")[:2] == (1280, 720)
    assert cd.find_size(choices, "auto") is None and cd.find_size(None, "1x1") is None
    assert cd.short_size(1920, 1080) == "Full HD" and cd.short_size(1280, 800) == "1280 × 800"
    assert cd.size_label(1280, 720, 30.0) == "1280 × 720 · HD · 30 fps"
    assert cd.size_label(1280, 800) == "1280 × 800 · 16:10"
    assert cd.size_label(800, 600, 29.97) == "800 × 600 · 4:3 · 30 fps"
    m = cd.best_mode(cd.parse_caps(UVC), 640, 480)
    assert cd.caps_string(m) == "video/x-raw,format=YUY2,width=640,height=480,framerate=30/1"
    m = cd.best_mode(cd.parse_caps(UVC), 1920, 1080)
    assert cd.caps_string(m) == "image/jpeg,width=1920,height=1080,framerate=30/1"


def test_bitrate_and_names():
    assert 3500 <= cd.bitrate_kbps(1280, 720, 30) <= 4500
    assert cd.bitrate_kbps(320, 240, 15) == 800
    assert cd.bitrate_kbps(3840, 2160, 60) == 12000
    assert cd.clean_name("Integrated Camera: Integrated C") == "Integrated Camera"
    assert cd.clean_name("HD Webcam C270") == "HD Webcam C270"
    assert cd.clean_name("") == "Camera"


# ----------------------------------------------------------------- files --
def test_capture_names_never_overwrite(tmp_path):
    t = 1764765933            # any fixed time
    first = cd.capture_path(str(tmp_path), cd.PHOTO, now=t)
    name = os.path.basename(first)
    assert name.startswith("Photo ") and name.endswith(".jpg") and ":" not in name
    open(first, "w").close()
    second = cd.capture_path(str(tmp_path), cd.PHOTO, now=t)
    assert second.endswith(" (2).jpg")
    video = cd.capture_path(str(tmp_path), cd.VIDEO, now=t)
    assert os.path.basename(video).startswith("Video ") and video.endswith(".mp4")


def test_special_dirs(tmp_path):
    home = str(tmp_path)
    assert cd.special_dir(cd.PHOTO, home=home, environ={}) == os.path.join(home, "Pictures", "Camera")
    assert cd.special_dir(cd.VIDEO, home=home, environ={}) == os.path.join(home, "Videos", "Camera")
    conf = tmp_path / ".config"
    conf.mkdir()
    (conf / "user-dirs.dirs").write_text('XDG_PICTURES_DIR="$HOME/Gambar"\nXDG_VIDEOS_DIR="$HOME"\n')
    assert cd.special_dir(cd.PHOTO, home=home, environ={}) == os.path.join(home, "Gambar", "Camera")
    assert cd.special_dir(cd.VIDEO, home=home, environ={}) == os.path.join(home, "Videos", "Camera")
    assert cd.special_dir(cd.PHOTO, home=home, environ={"XDG_PICTURES_DIR": "/p"}) == os.path.join("/p", "Camera")


def test_newest_capture(tmp_path):
    pics, vids = tmp_path / "p", tmp_path / "v"
    pics.mkdir()
    vids.mkdir()
    a = pics / "Photo 2026-12-01 10-00-00.jpg"
    b = vids / "Video 2026-12-02 10-00-00.mp4"
    other = pics / "holiday.jpg"
    for p, t in ((a, 100), (b, 200), (other, 300)):
        p.write_bytes(b"x")
        os.utime(p, (t, t))
    assert cd.newest_capture([str(pics), str(vids)]) == str(b)
    os.utime(a, (400, 400))
    assert cd.newest_capture([str(pics), str(vids), str(tmp_path / "missing")]) == str(a)
    assert cd.newest_capture([str(tmp_path / "missing")]) is None
    assert cd.capture_kind("x.JPG") == cd.PHOTO and cd.capture_kind("x.mp4") == cd.VIDEO
    assert cd.capture_kind("x.txt") is None


def test_thumbnail_path():
    p = cd.thumbnail_path("file:///home/a/Videos/Camera/Video%201.mp4", cache="/c")
    assert p.startswith(os.path.join("/c", "thumbnails", "normal")) and p.endswith(".png") and len(
        os.path.basename(p)) == 36


# --------------------------------------------------------------- timers --
def test_timer_cycle_and_countdown():
    assert cd.next_timer(0) == 3 and cd.next_timer(3) == 10 and cd.next_timer(10) == 0
    assert cd.next_timer(7) == 0
    assert cd.countdown(3) == [3, 2, 1] and cd.countdown(0) == []
    assert cd.timer_label(0) == "Timer off" and cd.timer_label(10) == "Timer: 10 s"
    assert cd.format_elapsed(0) == "0:00" and cd.format_elapsed(75.9) == "1:15"
    assert cd.format_elapsed(3725) == "1:02:05"


# --------------------------------------------------------- microphone --
def test_level_message():
    text = ("level, endtime=(guint64)1000000000, timestamp=(guint64)900000000, "
            "rms=(double){ -30.5, -28.25 }, peak=(double){ -12.5, -9.75 }, decay=(double){ -12.5, -9.75 };")
    assert cd.parse_level(text) == -9.75
    assert cd.parse_level("level, peak=(double)< -20.0 >;") == -20.0
    # As GStreamer on trixie writes it (seen in the test VM).
    assert cd.parse_level("level, rms=(GValueArray)< -4.9 >, peak=(GValueArray)< -1.9386, -3.5 >, "
                          "decay=(GValueArray)< -1.9 >;") == -1.9386
    assert cd.parse_level("level, rms=(double){ -1.0 }") is None
    assert cd.level_fraction(0) == 1.0 and cd.level_fraction(-60) == 0.0 and cd.level_fraction(None) == 0.0
    assert abs(cd.level_fraction(-30) - 0.5) < 1e-9 and cd.level_fraction(-120) == 0.0


# ---------------------------------------------------------------- errors --
def test_errors_are_told_apart():
    res = "gst-resource-error-quark"
    assert cd.classify_error(res, 4, "Device '/dev/video0' is busy") == cd.BUSY
    assert cd.classify_error(res, 7, "Could not open device '/dev/video0' for reading and writing. "
                                     "system error: Permission denied") == cd.DENIED
    assert cd.classify_error(res, 9, "Could not read from resource. poll error 1: No such device (19)") == cd.GONE
    assert cd.classify_error(res, 3, "Cannot identify device") == cd.GONE
    assert cd.classify_error(res, 14, "Error while writing to file") == "disk-full"
    assert cd.classify_error(res, 6, "Could not open file for writing") == "cannot-save"
    assert cd.classify_error("gst-stream-error-quark", 1, "Internal data stream error") == cd.FAILED


def test_state_texts():
    for state in (cd.NONE, cd.BUSY, cd.DENIED, cd.GONE, cd.FAILED, cd.PAUSED, cd.STARTING):
        icon, title, _text, _button = cd.state_text(state, "Integrated Camera")
        assert icon.endswith("-symbolic") and title
    assert "Integrated Camera" in cd.state_text(cd.BUSY, "Integrated Camera")[2]
    assert cd.state_text(cd.BUSY, "x")[3] == "Try again"
    assert cd.state_text(cd.GONE, "the camera", "HD Webcam")[3] == "Use HD Webcam"
    assert cd.state_text(cd.GONE, "the camera")[3] is None
    assert cd.state_text(cd.GONE, "the camera")[2].startswith("The camera")
    assert cd.state_text(cd.NONE)[3] is None
    assert cd.state_text(cd.FAILED, "x")[3] == "Try again"
    assert cd.state_text(cd.FAILED, "x", fixed_size=True)[3] == "Use Automatic"


# -------------------------------------------------------- state machine --
def ready(visible=True):
    m = cd.Machine()
    assert m.set_camera(True) == []                     # not shown yet: nothing runs
    assert m.state == cd.PAUSED
    if visible:
        assert m.show() == ["start"]
        assert m.started() == [] and m.state == cd.LIVE
    return m


def test_runs_only_while_shown():
    m = ready()
    assert m.hide() == ["stop"] and m.state == cd.PAUSED
    assert m.hide() == []
    assert m.show() == ["start"] and m.state == cd.STARTING
    assert m.hide() == ["stop"]                          # hidden while starting: off again


def test_no_camera_then_plugged_in():
    m = cd.Machine()
    assert m.show() == [] and m.state == cd.NONE
    assert m.set_camera(True) == ["start"] and m.state == cd.STARTING


def test_recording_is_saved_when_hidden():
    m = ready()
    assert m.record() == ["record"] and m.state == cd.RECORDING
    assert m.record() == []
    assert m.hide() == ["finish"] and m.state == cd.SAVING
    assert m.show() == [] and m.state == cd.SAVING       # waits for the file to close
    assert m.finished() == ["start"] and m.state == cd.STARTING


def test_recording_hidden_stays_off_after_saving():
    m = ready()
    m.record()
    m.hide()
    assert m.finished() == [] and m.state == cd.PAUSED
    assert m.show() == ["start"]


def test_stop_recording_back_to_preview():
    m = ready()
    m.record()
    assert m.stop_recording() == ["finish"] and m.state == cd.SAVING
    assert m.stop_recording() == []
    assert m.finished() == ["start"]


def test_unplugged_while_recording_saves_and_says_so():
    m = ready()
    m.record()
    assert m.set_camera(False) == ["finish"] and m.state == cd.GONE
    assert m.finished() == [] and m.state == cd.GONE
    assert m.set_camera(True) == ["start"] and m.state == cd.STARTING


def test_unplugged_while_live_and_while_hidden():
    m = ready()
    assert m.set_camera(False) == ["stop"] and m.state == cd.GONE
    m = ready(visible=False)
    assert m.set_camera(False) == [] and m.state == cd.NONE


def test_errors_stop_and_retry():
    m = ready()
    assert m.error(cd.BUSY) == ["stop"] and m.state == cd.BUSY
    assert m.show() == []                                # an error stays until Try again
    assert m.retry() == ["start"] and m.state == cd.STARTING
    assert m.error("strange") == ["stop"] and m.state == cd.FAILED
    m.hide()
    assert m.retry() == [] and m.state == cd.PAUSED


def test_error_while_recording_and_while_saving():
    m = ready()
    m.record()
    assert m.error(cd.GONE) == ["finish"] and m.state == cd.GONE
    m = ready()
    m.record()
    m.stop_recording()
    assert m.error(cd.DENIED) == [] and m.state == cd.SAVING
    assert m.finished() == [] and m.state == cd.DENIED


def test_restart_on_another_camera_or_size():
    m = ready()
    assert m.restart() == ["stop", "start"] and m.state == cd.STARTING
    m.started()
    m.record()
    assert m.restart() == []                             # not while recording
    m = ready()
    m.error(cd.BUSY)
    assert m.restart() == ["start"]


def test_visibility_reasons():
    v = cd.Visibility()
    assert not v.visible                                 # not mapped yet
    assert v.set("unmapped", False) and v.visible
    assert v.set("minimised", True) and not v.visible
    assert not v.set("sleep", True)                      # already out of sight
    assert not v.set("minimised", False)
    assert v.set("sleep", False) and v.visible


# ------------------------------------------------------------ settings --
def test_prefs(tmp_path):
    p = cd.Prefs(str(tmp_path / "camera.json"))
    assert p.get("mirror_preview") is True and p.get("mirror_saved") is False and p.get("timer") == 0
    assert p.get("mode") == cd.PHOTO and p.size_for("cam") == "auto"
    p.set("timer", 10)
    p.set_size("cam", "1280x720")
    q = cd.Prefs(str(tmp_path / "camera.json"))
    assert q.get("timer") == 10 and q.size_for("cam") == "1280x720"
    q.set_size("cam", "auto")
    assert cd.Prefs(str(tmp_path / "camera.json")).size_for("cam") == "auto"
    (tmp_path / "bad.json").write_text('{"timer": 7, "mode": "x", "sizes": [], "sound": "yes"}')
    bad = cd.Prefs(str(tmp_path / "bad.json"))
    assert bad.get("timer") == 0 and bad.get("mode") == cd.PHOTO and bad.get("sizes") == {}
    assert bad.get("sound") is True


def test_power_saving(tmp_path, monkeypatch):
    f = tmp_path / "power"
    f.write_text("saving\n")
    monkeypatch.setenv("KITE_POWER_FILE", str(f))
    assert cd.power_saving()
    f.write_text("ac\n")
    assert not cd.power_saving()
    assert cd.power_mode() == "ac"
    f.write_text("balanced\n")
    assert cd.power_mode() == "balanced"
    monkeypatch.setenv("KITE_POWER_FILE", str(tmp_path / "none"))
    assert not cd.power_saving() and cd.power_mode() == "full"


def test_test_source_switch():
    assert cd.test_setup({}) is None and cd.test_setup({"KITE_CAMERA_TEST": "0"}) is None
    assert cd.test_setup({"KITE_CAMERA_TEST": "videotestsrc"}) == {"count": 1, "fail": None, "tone": False}
    assert cd.test_setup({"KITE_CAMERA_TEST": "videotestsrc,2,busy,tone"}) == {"count": 2, "fail": "busy",
                                                                               "tone": True}
    assert cd.test_setup({"KITE_CAMERA_TEST": "none"})["count"] == 0
    assert [(w, h) for w, h, _m in cd.sizes(cd.parse_caps(cd.TEST_CAPS))] == [(1920, 1080), (1280, 720),
                                                                              (640, 480)]


# --------------------------------------------------------------- launcher --
def test_launcher_and_desktop_file():
    launcher = read(SHELL, "usr", "bin", "kite-camera")
    assert launcher.startswith("#!/bin/sh") and "exec /usr/lib/kite/apps/kite-camera" in launcher
    assert "kite-app " not in launcher                    # its own process, not the app host
    app = read(SHELL, "usr", "lib", "kite", "apps", "kite-camera")
    assert app.startswith("#!/usr/bin/python3")
    assert 'kiteui.init("kite-camera"' in app
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.optionxform = str
    cfg.read(os.path.join(SHELL, "usr", "share", "applications", "kite-camera.desktop"), encoding="utf-8")
    entry = cfg["Desktop Entry"]
    assert entry["Name"] == "Camera" and entry["Icon"] == "kite-camera" and entry["StartupWMClass"] == "kite-camera"
    assert entry["Exec"].split()[0] == "kite-camera"
    icon = os.path.join(SHELL, "usr", "share", "icons", "KiteOS", "scalable", "apps", "kite-camera.svg")
    assert os.path.isfile(icon)
    for name in ("kite-camera-switch", "kite-camera-timer", "camera-disabled"):
        assert os.path.isfile(os.path.join(SHELL, "usr", "share", "icons", "KiteOS", "symbolic", "actions"
                                           if name.startswith("kite") else "status", name + "-symbolic.svg")), name


def test_not_in_the_app_host():
    from kiteapps import apphost
    assert "camera" not in apphost.APPS and "kite-camera" not in apphost.APPS


def test_battery_rules_in_the_app():
    """No timer while idle: the only repeating one is the out-of-sight check,
    armed only while the camera runs; per-frame work is one probe for one frame."""
    app = read(SHELL, "usr", "lib", "kite", "apps", "kite-camera")
    assert app.count("timeout_add_seconds(1,") == 1
    assert "Gst.PadProbeReturn.REMOVE" in app
    assert "_disarm_watch()" in app and "def _drop_pipeline" in app
    assert "PrepareForSleep" in app and "view-minimized" in app


# ---- the picture upright when the screen turns (2026-12-10) ----
def test_screen_quarter_reads_the_built_in_screen():
    text = ('[{"name": "HDMI-A-1", "enabled": true, "transform": "180"},'
            ' {"name": "eDP-1", "enabled": true, "transform": "90"}]')
    assert cd.screen_quarter(text) == 1
    assert cd.screen_quarter('[{"name": "eDP-1", "enabled": true, "transform": "flipped-270"}]') == 3
    assert cd.screen_quarter("not json") == 0 and cd.screen_quarter("") == 0
    assert cd.screen_quarter('[{"name": "HDMI-A-1", "enabled": true, "transform": "90"}]') == 0


def test_facings_sharpest_of_two_faces_away():
    assert cd.facings([]) == [] and cd.facings([2_000_000]) == ["front"]       # a laptop's webcam
    assert cd.facings([5_000_000, 2_000_000]) == ["back", "front"]           # the Fujitsu: FJ 5M, FJ
    assert cd.facings([1_000_000, 8_000_000, 2_000_000]) == ["front", "back", "front"]


def test_front_and_back_turn_opposite_ways_and_upright_needs_none():
    for facing in ("front", "back"):
        assert cd.image_turn(0, facing) == 0
    assert {cd.image_turn(1, "front"), cd.image_turn(1, "back")} == {1, 3}     # tried on the Fujitsu
    assert cd.image_turn(2, "front") == cd.image_turn(2, "back") == 2


def test_turn_and_mirror_make_one_direction():
    assert cd.video_direction(0, False) == "identity" and cd.video_direction(0, True) == "horiz"
    assert cd.video_direction(1, False) == "90r" and cd.video_direction(3, False) == "90l"
    assert cd.video_direction(1, True) == "ul-lr" and cd.video_direction(3, True) == "ur-ll"
    assert cd.video_direction(2, True) == "vert" and cd.video_direction(5, False) == "90r"
    assert [cd.pixbuf_turn(t) for t in range(4)] == [0, 270, 180, 90]        # GdkPixbuf turns anticlockwise


def test_only_the_front_camera_is_mirrored():
    """The back camera came out mirrored (owner, 2026-12-10): mirroring is for
    the camera that faces the person."""
    code = open(os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "apps", "kite-camera"), encoding="utf-8").read()
    assert 'return bool(self.prefs.get(key)) and self.facing() == "front"' in code
    assert 'self.mirrors("mirror_preview")' in code and code.count('self.mirrors("mirror_saved")') == 2
    assert '"Mirror the front camera\'s preview"' in code


# ------------------------------------------------------ writing a photo --
def test_a_new_photo_is_whole_and_takes_nobodys_place(tmp_path):
    from kiteapps import common
    names = iter(["Photo 1.jpg", "Photo 2.jpg", "Photo 3.jpg"])
    (tmp_path / "Photo 1.jpg").write_bytes(b"the first")

    def write(data, error=None):
        def go(tmp):
            assert os.path.basename(tmp).startswith(".")        # not under its name before it is whole
            with open(tmp, "wb") as f:
                f.write(data)
            if error:
                raise error
        return go
    made = common.write_new(lambda: str(tmp_path / next(names)), write(b"new"))
    assert made.endswith("Photo 2.jpg") and (tmp_path / "Photo 1.jpg").read_bytes() == b"the first"
    try:
        common.write_new(lambda: str(tmp_path / next(names)), write(b"ha", OSError(28, "No space left")))
    except OSError as e:
        assert e.errno == 28
    else:
        raise AssertionError("a full disk was not told")
    assert sorted(os.listdir(tmp_path)) == ["Photo 1.jpg", "Photo 2.jpg"]


def test_camera_saves_that_way():
    app = read(SHELL, "usr", "lib", "kite", "apps", "kite-camera")
    assert "common.write_new(" in app and "photo.wait(5)" in app


def test_the_lock_screen_ends_the_picture():
    """The window goes on being painted under it: the camera, and its light, would stay on."""
    with open(os.path.join(os.path.dirname(os.path.dirname(cd.__file__)), "kite-camera"), encoding="utf-8") as f:
        text = f.read()
    assert 'LOCK_NAME = "org.kiteos.Lock"' in text and 'self._reason("locked", True)' in text
    vis = cd.Visibility()
    vis.set("unmapped", False)
    assert vis.set("locked", True) and not vis.visible
    assert vis.set("locked", False) and vis.visible
