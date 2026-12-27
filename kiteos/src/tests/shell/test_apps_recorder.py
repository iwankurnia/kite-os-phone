"""Sound Recorder (kite-recorder): file names, the pipeline per format, the
close-while-recording choice, the WAV repair, and a real recording from a
test tone (no microphone) that is paused: no gap and no click."""
import array
import configparser
import os
import struct
import sys
import wave

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
PKG = os.path.join(ROOT, "packages", "kite-shell")
APPS = os.path.join(PKG, "usr", "lib", "kite", "apps")
sys.path.insert(0, APPS)
from kiteapps import recorderdata as rd  # noqa: E402


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    return tmp_path


def test_names_like_windows(tmp_path):
    folder = tmp_path / "Recordings"
    assert rd.next_name(str(folder)) == "Recording.mp3"                 # no folder yet
    folder.mkdir()
    assert rd.next_name(str(folder)) == "Recording.mp3"
    (folder / "Recording.mp3").write_bytes(b"x")
    assert rd.next_name(str(folder)) == "Recording (2).mp3"
    assert rd.next_name(str(folder), "opus") == "Recording (2).opus"      # one name per recording
    (folder / "Recording (2).wav").write_bytes(b"x")
    (folder / "recording (4).MP3").write_bytes(b"x")
    assert rd.next_name(str(folder)) == "Recording (3).mp3"
    (folder / "Recording (3).txt").write_bytes(b"x")                      # not a recording
    assert rd.next_name(str(folder), "wav") == "Recording (3).wav"


def test_recordings_folder(tmp_path):
    assert rd.recordings_dir({"XDG_MUSIC_DIR": "/m"}) == "/m/Recordings"


def test_renames():
    assert rd.valid_new_name("Interview") and not rd.valid_new_name(" ") and not rd.valid_new_name("a/b")
    assert not rd.valid_new_name("..")
    assert rd.renamed_path("/m/Recordings/Recording (2).mp3", " Interview ") == "/m/Recordings/Interview.mp3"


@pytest.mark.parametrize("fmt,quality,want", [
    ("mp3", "high", "lamemp3enc target=bitrate cbr=true bitrate=192 ! filesink"),
    ("mp3", "medium", "lamemp3enc target=bitrate cbr=true bitrate=128 ! filesink"),
    ("opus", "high", "opusenc bitrate=96000 ! oggmux ! filesink"),
    ("wav", "best", "wavenc ! filesink"),
])
def test_pipeline_per_format(fmt, quality, want):
    desc = rd.pipeline_description(fmt, quality, '/m/Recordings/My "talk".%s' % fmt, device="alsa_input.pci-0000_00_1f.3")
    assert desc.startswith('pulsesrc client-name="Sound Recorder" device="alsa_input.pci-0000_00_1f.3" ! ')
    assert "volume name=fade ! level name=level interval=50000000 post-messages=true ! identity name=gate ! " in desc
    assert want in desc
    assert 'location="/m/Recordings/My \\"talk\\".%s" buffer-size=8192' % fmt in desc
    assert ("format=S16LE" in desc) == (fmt == "wav")
    assert "device=" not in rd.pipeline_description(fmt, quality, "/x")       # the default microphone


def test_close_while_recording():
    assert rd.close_choice(rd.RECORDING) == "ask" and rd.close_choice(rd.PAUSED) == "ask"
    assert rd.close_choice(rd.STOPPING) == "wait" and rd.close_choice(rd.IDLE) == "close"
    assert rd.close_answer("stop") == (True, True)                 # Stop and save: the window closes
    assert rd.close_answer("keep") == (False, False)               # Keep recording: nothing changes
    assert rd.close_answer(None) == (False, False)                 # the dialog was closed: keep it too


def test_texts():
    assert rd.length_text(4.6) == "0:05" and rd.length_text(754) == "12:34" and rd.length_text(3723) == "1:02:03"
    assert rd.clock_text(65.9) == "00:01:05"
    assert rd.speed_text(1.0) == "1×" and rd.speed_text(0.75) == "0.75×"
    import time
    now = time.mktime((2026, 12, 20, 15, 0, 0, 0, 0, -1))
    assert rd.date_text(now - 3600, now) == "Today, 14:00"
    assert rd.date_text(now - 86400, now).startswith("Yesterday, ")
    assert rd.date_text(now - 30 * 86400, now) == "20 Nov 2026, 15:00"


def test_list_recordings(tmp_path):
    for i, name in enumerate(("Recording.mp3", "Notes.opus", ".hidden.mp3", "cover.jpg")):
        p = tmp_path / name
        p.write_bytes(b"x" * (i + 1))
        os.utime(p, (1000 + i, 1000 + i))
    got = rd.list_recordings(str(tmp_path))
    assert [r["name"] for r in got] == ["Notes", "Recording"]
    assert rd.list_recordings(str(tmp_path / "none")) == []


def wav_bytes(frames, rate=48000, data_size=None):
    data = b"\0\0" * frames
    size = len(data) if data_size is None else data_size
    head = b"RIFF" + struct.pack("<I", 36 + size if data_size is None else 0) + b"WAVE"
    head += b"fmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
    return head + b"data" + struct.pack("<I", size) + data


def test_repair_cut_short_wav(tmp_path):
    p = tmp_path / "Recording.wav"
    p.write_bytes(wav_bytes(48000, data_size=0))              # as wavenc leaves it when killed
    assert rd.wav_seconds(str(p)) == 0
    assert rd.repair_wav(str(p))
    assert rd.wav_seconds(str(p)) == pytest.approx(1.0)
    with wave.open(str(p)) as w:
        assert w.getnframes() == 48000
    assert not rd.repair_wav(str(p))                           # a good one is left alone
    q = tmp_path / "x.mp3"
    q.write_bytes(b"ID3")
    assert not rd.repair_wav(str(q))


def test_recover_after_a_kill(tmp_path):
    p = tmp_path / "Recording.wav"
    p.write_bytes(wav_bytes(24000, data_size=0))
    rd.note_recording(str(p), "wav")
    assert os.path.isfile(rd.state_path())
    assert rd.recover() == str(p) and rd.wav_seconds(str(p)) == pytest.approx(0.5)
    assert not os.path.exists(rd.state_path()) and rd.recover() is None
    empty = tmp_path / "Recording (2).mp3"
    empty.write_bytes(b"")
    rd.note_recording(str(empty), "mp3")
    assert rd.recover() is None and not empty.exists()          # nothing was recorded: no empty file


def test_settings_defaults(tmp_path):
    s = rd.load_settings()
    assert s == {"format": "mp3", "quality": "high", "device": "", "speed": 1.0}


def test_app_files():
    from kiteapps import apphost
    spec = apphost.APPS["recorder"]
    assert spec["app_id"] == "org.kiteos.SoundRecorder" and spec["prgname"] == "kite-recorder"
    launcher = open(os.path.join(PKG, "usr", "bin", "kite-recorder"), encoding="utf-8").read()
    assert "exec /usr/lib/kite/apps/kite-app recorder /usr/lib/kite/apps/kite-recorder " in launcher
    cp = configparser.ConfigParser(interpolation=None)
    cp.read(os.path.join(PKG, "usr", "share", "applications", "kite-recorder.desktop"), encoding="utf-8")
    e = cp["Desktop Entry"]
    assert e["Name"] == "Sound Recorder" and e["Icon"] == "kite-recorder" and e["StartupWMClass"] == "kite-recorder"
    app = open(os.path.join(APPS, "kite-recorder"), encoding="utf-8").read()
    assert 'APP_ID = "org.kiteos.SoundRecorder"' in app
    assert os.path.isfile(os.path.join(PKG, "usr", "share", "kite", "apps", "recorder.css"))


# --------------------------------------------- a real recording, no mic --
def gst_has(*names):
    try:
        import gi
        gi.require_version("Gst", "1.0")
        from gi.repository import Gst
        Gst.init(None)
        return all(Gst.ElementFactory.find(n) for n in names)
    except (ImportError, ValueError):
        return False


@pytest.mark.skipif(not gst_has("audiotestsrc", "lamemp3enc", "opusenc", "oggmux", "wavenc", "level"),
                    reason="GStreamer's plug-ins are not here")
@pytest.mark.parametrize("fmt", ["mp3", "opus", "wav"])
def test_pause_leaves_no_gap(tmp_path, fmt):
    import gi
    gi.require_version("GstPbutils", "1.0")
    from gi.repository import GLib, Gst, GstPbutils
    from kiteapps import recorder
    path = str(tmp_path / ("t" + rd.EXT[fmt]))
    loop = GLib.MainLoop()
    done = []
    eng = recorder.Engine(path, fmt, "high", source="audiotestsrc is-live=true wave=sine freq=440 volume=0.3",
                          on_done=lambda p: (done.append(p), loop.quit()),
                          on_error=lambda t: (done.append("error " + t), loop.quit()))
    assert eng.start()
    GLib.timeout_add(700, lambda: (eng.pause(), False)[1])
    GLib.timeout_add(1300, lambda: (eng.resume(), False)[1])
    GLib.timeout_add(2000, lambda: (eng.stop(), False)[1])
    GLib.timeout_add(8000, loop.quit)
    loop.run()
    assert done == [path]
    seconds = GstPbutils.Discoverer.new(5 * Gst.SECOND).discover_uri("file://" + path).get_duration() / Gst.SECOND
    assert 1.2 < seconds < 1.7, seconds                 # 0.7 + 0.7 s recorded; the 0.6 s pause is not in it
    assert not os.path.exists(rd.state_path())
    if fmt == "wav":
        with wave.open(path) as w:
            samples = array.array("h", w.readframes(w.getnframes()))
            step = w.getnchannels()
        mono = samples[::step]
        biggest = max(abs(mono[i + 1] - mono[i]) for i in range(len(mono) - 1))
        # a 440 Hz sine at 0.3 moves at most ~570 a sample; a hard join would jump further
        assert biggest < 700, biggest


@pytest.mark.skipif(not gst_has("audiotestsrc", "wavenc", "level"), reason="GStreamer's plug-ins are not here")
@pytest.mark.parametrize("at_once", [False, True])
def test_a_pause_lets_go_of_the_microphone(tmp_path, at_once):
    """The source rests after the fade; Stop from there does not wake it, and the file is whole."""
    from gi.repository import Gst
    from kiteapps import recorder
    path, done = str(tmp_path / "t.wav"), []
    eng = recorder.Engine(path, "wav", "high", source="audiotestsrc name=mic is-live=true volume=0.3", on_done=done.append)
    mic = eng.pipeline.get_by_name("mic")
    woken = []
    assert eng.start()
    run_for(500)
    eng.pause()
    run_for(recorder.REST_MS + 100)
    assert mic.get_state(Gst.SECOND)[1] == Gst.State.PAUSED and eng.state == rd.PAUSED
    was = eng.seconds()
    mic.get_static_pad("src").add_probe(Gst.PadProbeType.BUFFER, lambda *_a: (woken.append(1), Gst.PadProbeReturn.OK)[1])
    run_for(700)
    assert eng.seconds() == was and not woken
    (eng.finish_now if at_once else eng.stop)()
    run_for(300)
    assert done == [path] and not woken, (done, woken)
    with wave.open(path) as w:
        assert abs(w.getnframes() / w.getframerate() - was) < 0.05 and 0.3 < was < 0.8


# ------------------------------------------------- review fixes (2026-12-20) --
def run_for(ms):
    from gi.repository import GLib
    loop = GLib.MainLoop()
    GLib.timeout_add(ms, loop.quit)
    loop.run()


@pytest.mark.skipif(not gst_has("audiotestsrc", "lamemp3enc", "opusenc", "oggmux", "wavenc", "level"),
                    reason="GStreamer's plug-ins are not here")
@pytest.mark.parametrize("fmt", ["wav", "mp3", "opus"])
def test_finishing_without_a_main_loop_saves_a_whole_file(tmp_path, fmt):
    """Sign-out during a recording: the window goes and the main loop with
    it; the file is finished at once (EOS waited for on the bus)."""
    import gi
    gi.require_version("GstPbutils", "1.0")
    from gi.repository import Gst, GstPbutils
    from kiteapps import recorder
    path = str(tmp_path / ("t" + rd.EXT[fmt]))
    eng = recorder.Engine(path, fmt, "high", source="audiotestsrc is-live=true wave=sine volume=0.3")
    assert eng.start()
    run_for(800)
    eng.finish_now()                       # no main loop runs after this
    assert eng.state == rd.IDLE and not os.path.exists(rd.state_path())
    seconds = GstPbutils.Discoverer.new(5 * Gst.SECOND).discover_uri("file://" + path).get_duration() / Gst.SECOND
    assert 0.5 < seconds < 1.2, seconds
    if fmt == "wav":
        with wave.open(path) as w:
            assert w.getnframes() > 0
        assert not rd.repair_wav(path)     # the header was already right


@pytest.mark.skipif(not gst_has("audiotestsrc", "wavenc", "level"), reason="GStreamer's plug-ins are not here")
def test_a_stop_that_never_finishes_is_given_up_and_repaired(tmp_path):
    """No end-of-stream in time (finish_now with no wait): the pipeline is
    stopped, the WAV's header set from its length, the note cleared."""
    from kiteapps import recorder
    path = str(tmp_path / "t.wav")
    done = []
    eng = recorder.Engine(path, "wav", "high", source="audiotestsrc is-live=true volume=0.3",
                          on_done=done.append)
    assert eng.start()
    run_for(600)
    eng.finish_now(timeout=0)
    assert eng.state == rd.IDLE and done == [path] and not os.path.exists(rd.state_path())
    with wave.open(path) as w:
        frames = w.getnframes()
        assert frames > 0 and abs(frames * w.getsampwidth() * w.getnchannels() - (os.path.getsize(path) - 44)) <= 4
