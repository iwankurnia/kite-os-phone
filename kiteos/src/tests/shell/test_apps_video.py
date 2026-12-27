"""KiteOS Video: subtitle discovery, track names, resume, MPRIS, the launcher
and its defaults, and VLC's removal (no GTK, no GStreamer)."""
import configparser
import os
import sys

import pytest

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
SHELL = os.path.join(ROOT, "packages", "kite-shell")
sys.path.insert(0, os.path.join(SHELL, "usr", "lib", "kite", "apps"))
sys.path.insert(0, os.path.join(SHELL, "usr", "lib", "kite", "shell"))
from kiteapps import videodata  # noqa: E402


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()


# ------------------------------------------------------------- subtitles --
def test_subtitles_beside_the_video():
    names = ["Film.mp4", "film.SRT", "Film.en.srt", "Film.id.ass", "Film.vtt", "Filmmaker.srt",
             "Other.srt", "Film.srt.bak", "Film.", "notes.txt"]
    got = [os.path.basename(p) for p in videodata.find_subtitles("/v/Film.mp4", names)]
    # exact name first (.srt before .vtt), then the tagged ones by name
    assert got == ["film.SRT", "Film.vtt", "Film.en.srt", "Film.id.ass"]
    assert videodata.find_subtitles("/v/Film.mp4", [])[:1] == []


def test_subtitles_from_the_folder(tmp_path):
    (tmp_path / "a b.mkv").write_bytes(b"x")
    (tmp_path / "a b.ssa").write_text("x")
    (tmp_path / "a b.fr.sub").write_text("x")
    got = videodata.find_subtitles(str(tmp_path / "a b.mkv"))
    assert got == [str(tmp_path / "a b.ssa"), str(tmp_path / "a b.fr.sub")]
    assert videodata.find_subtitles(str(tmp_path / "missing" / "x.mkv")) == []


def test_subtitle_labels():
    assert videodata.subtitle_label("/v/Film.mp4", "/v/Film.en.srt") == "English (file)"
    assert videodata.subtitle_label("/v/Film.mp4", "/v/Film.ind.forced.srt") == "Indonesian · forced (file)"
    assert videodata.subtitle_label("/v/Film.mp4", "/v/Film.srt") == "Film.srt"
    assert videodata.subtitle_label("/v/Film.mp4", "/x/other.ass") == "other.ass"
    assert videodata.is_subtitle("/v/a.VTT") and not videodata.is_subtitle("/v/a.mp4")


def test_track_labels():
    assert videodata.track_label("audio", 1, {"language": "eng", "title": "Commentary", "codec": "AAC"}) == \
        "English · Commentary (AAC)"
    assert videodata.track_label("audio", 2, {}) == "Track 2"
    assert videodata.track_label("subtitle", 3, {"language": "und"}) == "Subtitles 3"
    assert videodata.track_label("subtitle", 1, {"language": "id", "title": "Indonesian"}) == "Indonesian"
    assert videodata.track_label("subtitle", 1, {"language": "xx"}) == "xx"


# ------------------------------------------------------------- time, seek --
def test_times_and_seeking():
    assert videodata.format_time(0) == "0:00"
    assert videodata.format_time(65.9) == "1:05"
    assert videodata.format_time(3723) == "1:02:03"
    assert videodata.format_time(None) == "0:00"
    assert videodata.seek_target(3, -5, 100) == 0
    assert videodata.seek_target(98, 60, 100) == 99.5
    assert videodata.seek_target(10, 5, 0) == 15
    assert videodata.clamp_volume(1.4) == 1.0 and videodata.clamp_volume(-1) == 0.0


# ----------------------------------------------------------------- resume --
def test_resume_keeps_the_middle_only(tmp_path):
    store = videodata.Resume(str(tmp_path / "video.json"))
    video = str(tmp_path / "v.mkv")
    assert store.remember(video, 600, 3600, now=1)
    assert store.position(video, 3600) == 600
    assert store.position(video) == 600
    store.save()
    again = videodata.Resume(str(tmp_path / "video.json"))
    assert again.position(video, 3600) == 600
    # near the start or past 95 %: from the beginning, and forgotten
    assert again.remember(video, 3500, 3600) and again.position(video, 3600) == 0
    assert not again.remember(video, 10, 3600)
    assert again.position(str(tmp_path / "other.mkv")) == 0


def test_resume_keeps_the_newest(tmp_path):
    store = videodata.Resume(str(tmp_path / "video.json"))
    for i in range(videodata.RESUME_KEEP + 5):
        store.remember("/v/%d.mp4" % i, 100, 1000, now=i + 1)
    assert len(store.data["places"]) == videodata.RESUME_KEEP
    assert store.position("/v/0.mp4") == 0 and store.position("/v/%d.mp4" % (videodata.RESUME_KEEP + 4)) == 100


def test_resume_survives_a_broken_file(tmp_path):
    path = tmp_path / "video.json"
    path.write_text("{not json")
    assert videodata.Resume(str(path)).position("/v/a.mp4") == 0
    path.write_text('{"places": [1, 2]}')
    assert videodata.Resume(str(path)).data["places"] == {}


# ------------------------------------------------------------------ GPU --
def fake_drm(tmp_path, driver):
    drm = tmp_path / "drm"
    dev = tmp_path / "devices" / "gpu"
    (dev).mkdir(parents=True)
    (tmp_path / "drivers" / driver).mkdir(parents=True)
    (drm / "renderD128").mkdir(parents=True)
    os.symlink(str(dev), str(drm / "renderD128" / "device"))
    os.symlink(str(tmp_path / "drivers" / driver), str(dev / "driver"))
    return str(drm)


def test_gl_only_on_a_real_gpu(tmp_path):
    intel = fake_drm(tmp_path / "a", "i915")
    virtual = fake_drm(tmp_path / "b", "virtio_gpu")
    assert videodata.gpu_drawing(intel, {}) is True
    assert videodata.gpu_drawing(virtual, {}) is False
    assert videodata.gpu_drawing(str(tmp_path / "none"), {}) is False
    assert videodata.gpu_drawing(intel, {"LIBGL_ALWAYS_SOFTWARE": "1"}) is False
    # under the window with a real one; a switch for one start, and one for good, that beats the guess
    assert videodata.picture_kind({}, intel, {}) == "under" and videodata.picture_kind({}, virtual, {}) == "cairo"
    assert videodata.picture_kind({}, virtual, {"KITE_VIDEO_SINK": "gl"}) == "gl"
    assert videodata.picture_kind({"picture": "gl"}, intel, {}) == "gl"
    assert videodata.picture_kind({"picture": "gl"}, intel, {"KITE_VIDEO_SINK": "cairo"}) == "cairo"
    assert videodata.picture_kind({"picture": 7}, intel, {"KITE_VIDEO_SINK": "x"}) == "under"
    assert [videodata.next_kind(k) for k in videodata.PICTURE] == ["gl", "cairo", None]


# ----------------------------------------------------------------- MPRIS --
def test_mpris_names_match_the_shell():
    from kiteshell import mpris
    assert videodata.MPRIS_NAME.startswith(mpris.PREFIX)
    assert mpris.app_name(videodata.MPRIS_NAME) == "kitevideo"
    meta = videodata.mpris_metadata("/home/k/My Film.mkv", 90.5)
    assert meta["xesam:title"] == "My Film"
    assert meta["xesam:url"] == "file:///home/k/My%20Film.mkv"
    assert meta["mpris:length"] == 90500000
    assert mpris.read_metadata(meta)["title"] == "My Film"
    assert videodata.mpris_metadata(None) == {"mpris:trackid": videodata.TRACK_ID}
    src = read(SHELL, "usr", "lib", "kite", "apps", "kite-video")
    for name in ("org.mpris.MediaPlayer2.Player", "PlaybackStatus", "PlayPause", "PropertiesChanged", "Seeked"):
        assert name in src


# ------------------------------------------------------- launcher, defaults --
def test_desktop_file_and_launcher():
    cp = configparser.ConfigParser(interpolation=None)
    cp.optionxform = str
    cp.read(os.path.join(SHELL, "usr", "share", "applications", "kite-video.desktop"), encoding="utf-8")
    entry = cp["Desktop Entry"]
    assert entry["Name"] == "Video" and entry["Icon"] == "kite-video"
    assert entry["Exec"].split()[0] == "kite-video" and entry["StartupWMClass"] == "kite-video"
    mimes = entry["MimeType"].rstrip(";").split(";")
    for m in ("video/mp4", "video/x-matroska", "video/webm", "video/x-msvideo", "video/quicktime", "video/mp2t"):
        assert m in mimes
    launcher = read(SHELL, "usr", "bin", "kite-video")
    assert "exec /usr/lib/kite/apps/kite-video" in launcher and "kite-app " not in launcher
    src = read(SHELL, "usr", "lib", "kite", "apps", "kite-video")
    assert 'kiteui.init("kite-video"' in src and videodata.APP_ID == "org.kiteos.Video"
    assert os.path.isfile(os.path.join(SHELL, "usr", "share", "icons", "KiteOS", "scalable", "apps", "kite-video.svg"))
    # its own process: not one of the shared app host's apps
    from kiteapps import apphost
    assert "org.kiteos.Video" not in read(SHELL, "usr", "lib", "kite", "apps", "kiteapps", "apphost.py")
    assert "video" not in apphost.APPS


def test_mimeapps_video_and_audio_defaults():
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    cp.optionxform = str
    cp.read(os.path.join(SHELL, "etc", "xdg", "mimeapps.list"), encoding="utf-8")
    defaults = cp["Default Applications"]
    desktop = configparser.ConfigParser(interpolation=None)
    desktop.optionxform = str
    desktop.read(os.path.join(SHELL, "usr", "share", "applications", "kite-video.desktop"), encoding="utf-8")
    declared = desktop["Desktop Entry"]["MimeType"].rstrip(";").split(";")
    video = [m for m in defaults if m.startswith("video/")]
    assert len(video) >= 10 and all(defaults[m] == "kite-video.desktop" for m in video)
    assert all(m in declared for m in video)
    audio = [m for m in defaults if m.startswith("audio/")]
    assert audio and all(defaults[m] == "kite-music.desktop" for m in audio)
    assert "vlc" not in read(SHELL, "etc", "xdg", "mimeapps.list")


def test_no_vlc_on_the_iso():
    lists = os.path.join(ROOT, "live", "config", "package-lists")
    for name in os.listdir(lists):
        words = [ln.strip() for ln in read(lists, name).splitlines() if ln.strip() and not ln.startswith("#")]
        assert "vlc" not in words and "qt5-gtk-platformtheme" not in words, name
    control = read(SHELL, "DEBIAN", "control")
    for pkg in ("gstreamer1.0-libav", "gstreamer1.0-gtk3", "gir1.2-gstreamer-1.0", "gstreamer1.0-plugins-good"):
        assert pkg in control
    assert "vlc" not in control


# -------------------------------------------------------------- controls --
def test_control_card_width():
    full = videodata.CONTROLS_MAX + 2 * videodata.CONTROLS_MARGIN
    assert videodata.controls_width(1920) == full          # full screen: centred, not edge to edge
    assert videodata.controls_width(1366) == full
    assert videodata.controls_width(600) == 600            # a small window: its width (margins inside)
    assert videodata.controls_width(-5) == 0
    assert 640 <= videodata.CONTROLS_MAX <= 720
    # a narrow card (a phone-wide window) folds the volume slider into a button
    assert videodata.controls_narrow(videodata.controls_width(360))
    assert not videodata.controls_narrow(videodata.controls_width(960))
    css = read(SHELL, "usr", "share", "kite", "apps", "video.css")
    assert "margin: 0 %dpx %dpx %dpx" % ((videodata.CONTROLS_MARGIN,) * 3) in css


def test_subtitle_files_are_in_the_order_of_their_numbers():
    names = ["Film.part 10.srt", "Film.part 2.srt", "Film.part 1.srt", "Film.srt"]
    found = [os.path.basename(p) for p in videodata.find_subtitles("/v/Film.mkv", names)]
    assert found == ["Film.srt", "Film.part 1.srt", "Film.part 2.srt", "Film.part 10.srt"]


def test_the_line_that_is_on_after_a_jump(tmp_path):
    """A subtitle in an .mkv is sent only when its start is passed: kiteapps/subline.py finds the one a jump lands in."""
    gi = pytest.importorskip("gi")
    try:
        gi.require_version("Gst", "1.0")
        from gi.repository import Gst
    except (ValueError, ImportError):
        pytest.skip("no GStreamer")
    Gst.init(None)
    if not all(Gst.ElementFactory.find(n) for n in ("matroskamux", "matroskademux", "subparse", "jpegenc", "videotestsrc")):
        pytest.skip("GStreamer has not all that is needed to make a film")
    from kiteapps import subline
    (tmp_path / "a.srt").write_text("1\n00:00:02,000 --> 00:00:12,000\nlong one\n\n2\n00:00:14,000 --> 00:00:15,000\nshort\n\n")
    film = str(tmp_path / "a film.mkv")
    make = Gst.parse_launch("videotestsrc num-buffers=200 ! video/x-raw,width=64,height=48,framerate=10/1 ! jpegenc ! queue ! "
                            "matroskamux name=m ! filesink name=out filesrc name=in ! subparse ! queue ! m.")
    make.get_by_name("out").set_property("location", film)
    make.get_by_name("in").set_property("location", str(tmp_path / "a.srt"))
    make.set_state(Gst.State.PLAYING)
    message = make.get_bus().timed_pop_filtered(30 * Gst.SECOND, Gst.MessageType.EOS | Gst.MessageType.ERROR)
    make.set_state(Gst.State.NULL)
    assert message is not None and message.type == Gst.MessageType.EOS
    assert subline.line_at(film, 0, 8) == ("long one", 12 * Gst.SECOND)
    assert subline.line_at(film, 0, 14.5) == ("short", 15 * Gst.SECOND)
    assert subline.line_at(film, 0, 13) is None and subline.line_at(film, 0, 1) is None
    assert subline.line_at(film, 1, 8) is None                                     # no such track
    assert subline.line_at(str(tmp_path / "gone.mkv"), 0, 8) is None
