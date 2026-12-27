"""Screenshot's screen recording: wf-recorder's command line, the sound and
VA-API devices, file names and one recording's life (no GTK, nothing run)."""
import os
import signal
import types
import subprocess
import sys
import time

import pytest

APPS = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "apps")
sys.path.insert(0, APPS)
from kiteapps import screenrec, shots  # noqa: E402

OUT = "/home/k/Videos/Screen recordings/Screen recording 2026-12-09 10-00-00.mp4"


# ------------------------------------------------------------ the command --
def test_command_hardware_whole_screen():
    assert screenrec.recorder_command(OUT, va_device="/dev/dri/renderD128") == [
        "wf-recorder", "-c", "h264_vaapi", "-d", "/dev/dri/renderD128", "-f", OUT]


def test_command_software_when_no_va_device():
    assert screenrec.recorder_command(OUT) == [
        "wf-recorder", "-c", "libx264", "-p", "preset=veryfast", "-F", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
        "-p", "colorspace=bt709", "-p", "color_primaries=bt709", "-p", "color_trc=bt709", "-p", "color_range=tv", "-f", OUT]


def test_command_area_or_window_geometry():
    cmd = screenrec.recorder_command(OUT, geometry=(10, 20, 640, 480), va_device="/dev/dri/renderD129")
    assert cmd[:3] == ["wf-recorder", "-g", "10,20 640x480"]
    assert cmd[3:7] == ["-c", "h264_vaapi", "-d", "/dev/dri/renderD129"]


@pytest.mark.parametrize("audio, tail", [
    (None, []),
    ("alsa_output.pci-0000_00_1f.3.analog-stereo.monitor",
     ["--audio-backend=pulse", "--audio=alsa_output.pci-0000_00_1f.3.analog-stereo.monitor"]),
    ("kite-mic-nr", ["--audio-backend=pulse", "--audio=kite-mic-nr"]),
])
def test_command_sound(audio, tail):
    cmd = screenrec.recorder_command(OUT, va_device="/dev/dri/renderD128", audio=audio)
    assert cmd[-2:] == ["-f", OUT]
    assert cmd[5:-2] == tail
    assert "-a" not in cmd                     # --audio=DEVICE: the optional argument needs the "="


def test_command_battery_saver_rate():
    assert screenrec.frame_rate("saving") == 30
    for mode in ("balanced", "ac", "full", ""):
        assert screenrec.frame_rate(mode) is None
    cmd = screenrec.recorder_command(OUT, fps=screenrec.frame_rate("saving"))
    assert cmd[cmd.index("-r") + 1] == "30"
    assert "-r" not in screenrec.recorder_command(OUT, fps=screenrec.frame_rate("full"))


def test_command_never_asks_or_overwrites():
    # damage tracking stays on (no -D); one output file, no prompt option needed
    cmd = screenrec.recorder_command(OUT, (1, 2, 3, 4), None, "x", 30)
    assert "-D" not in cmd and "--no-damage" not in cmd and "-y" not in cmd
    assert cmd.count("-f") == 1 and cmd[-1] == OUT


def test_guarded_runs_under_setpriv():
    argv = ["wf-recorder", "-f", "x.mp4"]
    assert screenrec.guarded(argv, which=lambda n: "/usr/bin/setpriv") == \
        ["/usr/bin/setpriv", "--pdeathsig", "INT", "--", "wf-recorder", "-f", "x.mp4"]
    assert screenrec.guarded(argv, which=lambda n: None) == argv


def test_everything_is_in_the_piece_at_once_and_signals_arrive(tmp_path):
    """A stand-in writes a word into the pipe and waits: the word is in the file although it does not end."""
    piece = str(tmp_path / "a 'piece' $1.ts")
    stand_in = ["python3", "-c", "import os, sys, time; os.write(int(sys.argv[-1].split(':')[1]), b'word'); print(sys.argv[1:]); time.sleep(20)"]
    run = subprocess.Popen(screenrec.piped([*stand_in, "-c", "libx264", "-f", piece]), stdout=subprocess.PIPE, text=True)
    end = time.monotonic() + 10
    while not (os.path.exists(piece) and os.path.getsize(piece)) and time.monotonic() < end:
        time.sleep(0.02)
    assert open(piece, "rb").read() == b"word" and run.poll() is None
    run.kill()
    assert run.wait(5) == -signal.SIGKILL
    screenrec.settled(piece)
    assert not screenrec.in_use([piece]) and os.listdir(tmp_path) == [os.path.basename(piece)]


def test_power_mode(tmp_path):
    p = tmp_path / "power"
    p.write_text("saving\n")
    assert screenrec.power_mode(str(p)) == "saving"
    assert screenrec.power_mode(str(tmp_path / "none")) == ""


# ------------------------------------------------------------- VA-API --
def fake_drm(tmp_path, nodes):
    """nodes: {renderD128: kernel driver name or None}"""
    dev = tmp_path / "dev"
    sysd = tmp_path / "sys"
    dev.mkdir()
    for node, driver in nodes.items():
        (dev / node).write_text("")
        if driver:
            d = sysd / node / "device"
            d.mkdir(parents=True)
            target = tmp_path / "drivers" / driver
            target.mkdir(parents=True, exist_ok=True)
            os.symlink(str(target), str(d / "driver"))
    (dev / "card0").write_text("")
    return str(dev), str(sysd)


def va_dir(tmp_path, *names):
    d = tmp_path / "dri"
    d.mkdir(exist_ok=True)
    for n in names:
        (d / ("%s_drv_video.so" % n)).write_text("")
    return [str(d)]


def test_va_device_intel(tmp_path):
    dev, sysd = fake_drm(tmp_path, {"renderD128": "i915"})
    assert screenrec.va_device(dev, sysd, va_dir(tmp_path, "iHD")) == os.path.join(dev, "renderD128")
    assert screenrec.va_device(dev, sysd, va_dir(tmp_path, "i965")) == os.path.join(dev, "renderD128")


def test_va_device_none_without_driver_or_node(tmp_path):
    dev, sysd = fake_drm(tmp_path, {"renderD128": "i915"})
    assert screenrec.va_device(dev, sysd, va_dir(tmp_path)) is None           # no VA driver installed
    assert screenrec.va_device(str(tmp_path / "nodev"), sysd, va_dir(tmp_path, "iHD")) is None


def test_va_device_skips_unusable_nodes(tmp_path):
    dev, sysd = fake_drm(tmp_path, {"renderD128": "nouveau", "renderD129": "amdgpu", "renderD130": "i915"})
    dirs = va_dir(tmp_path, "radeonsi", "iHD", "nouveau")
    assert screenrec.va_device(dev, sysd, dirs) == os.path.join(dev, "renderD129")
    # a node this user may not open is passed over
    no129 = lambda p, m: not p.endswith("renderD129")  # noqa: E731
    assert screenrec.va_device(dev, sysd, dirs, access=no129) == os.path.join(dev, "renderD130")


def test_va_driver_dirs_follow_libva_path():
    assert screenrec.va_driver_dirs({"LIBVA_DRIVERS_PATH": "/a:/b"}) == ["/a", "/b"]
    assert screenrec.va_driver_dirs({})[0].endswith("/dri")


# -------------------------------------------------------------- sound --
class Run:
    def __init__(self, out="", code=0, fail=False):
        self.out, self.code, self.fail, self.calls = out, code, fail, []

    def __call__(self, argv, **kw):
        self.calls.append(argv)
        if self.fail:
            raise FileNotFoundError("pactl")
        return subprocess.CompletedProcess(argv, self.code, self.out, "")


def test_sound_none_asks_nothing():
    run = Run("x")
    assert screenrec.sound_device("none", run) is None
    assert screenrec.sound_device(None, run) is None
    assert run.calls == []


def test_sound_computer_is_the_default_sinks_monitor():
    run = Run("alsa_output.pci-0000_00_1f.3.analog-stereo\n")
    assert screenrec.sound_device("computer", run) == "alsa_output.pci-0000_00_1f.3.analog-stereo.monitor"
    assert run.calls == [["pactl", "get-default-sink"]]


def test_sound_microphone_is_the_default_source():
    run = Run("alsa_input.pci-0000_00_1f.3.analog-stereo\n")
    assert screenrec.sound_device("mic", run) == "alsa_input.pci-0000_00_1f.3.analog-stereo"
    assert run.calls == [["pactl", "get-default-source"]]


@pytest.mark.parametrize("run", [Run("", 0), Run("x", 1), Run(fail=True)])
def test_sound_not_found(run):
    with pytest.raises(screenrec.SoundError):
        screenrec.sound_device("computer", run)
    with pytest.raises(screenrec.SoundError, match="microphone"):
        screenrec.sound_device("mic", run)


# ------------------------------------------------------ names, places --
def test_videos_dir(tmp_path):
    assert screenrec.videos_dir({"XDG_VIDEOS_DIR": "/data/vid"}, str(tmp_path)) == "/data/vid/Screen recordings"
    assert screenrec.videos_dir({}, str(tmp_path)).endswith(os.path.join("", "Screen recordings"))


def test_unique_name_like_screenshots(tmp_path):
    first = screenrec.unique_name(str(tmp_path), now=1_700_000_000)
    assert os.path.basename(first).startswith("Screen recording ") and first.endswith(".mp4")
    stamp = os.path.basename(shots.unique_name(str(tmp_path), now=1_700_000_000))[len("Screenshot "):-4]
    assert os.path.basename(first) == "Screen recording %s.mp4" % stamp
    open(first, "w").close()
    assert screenrec.unique_name(str(tmp_path), now=1_700_000_000).endswith(" (2).mp4")


def test_clock_text():
    assert screenrec.clock_text(0) == "0:00"
    assert screenrec.clock_text(7.9) == "0:07"
    assert screenrec.clock_text(754) == "12:34"
    assert screenrec.clock_text(3723) == "1:02:03"
    assert screenrec.clock_text(-3) == "0:00"


# ------------------------------------------------------- missing tool --
def test_missing_wf_recorder(monkeypatch):
    monkeypatch.setattr(screenrec.shutil, "which", lambda n: None if n == "wf-recorder" else "/usr/bin/" + n)
    assert screenrec.tools_missing("screen") == ["wf-recorder"]
    assert screenrec.tools_missing("area") == ["wf-recorder"]
    assert screenrec.missing_text(["wf-recorder"], True) == \
        "Screen recording needs wf-recorder, which is not installed."


def test_missing_slurp_for_area_and_window(monkeypatch):
    monkeypatch.setattr(screenrec.shutil, "which", lambda n: None)
    assert screenrec.tools_missing("screen") == ["wf-recorder"]
    assert screenrec.tools_missing("window") == ["wf-recorder", "slurp"]
    assert screenrec.missing_text(["wf-recorder", "slurp"], True).endswith("wf-recorder and slurp, which are "
                                                                          "not installed.")


def test_nothing_missing(monkeypatch):
    monkeypatch.setattr(screenrec.shutil, "which", lambda n: "/usr/bin/" + n)
    assert screenrec.tools_missing("area") == []
    assert screenrec.missing_text([], True) == ""
    assert screenrec.missing_text(["grim"], False) == "Screenshots need grim, which is not installed."


# --------------------------------------------------- pieces, files --
def mp4(path, complete=True, extra=b""):
    """A tiny file shaped like an MP4: ftyp, mdat and (when COMPLETE) moov."""
    data = (16).to_bytes(4, "big") + b"ftypisom" + b"\0" * 4
    data += (8 + 4).to_bytes(4, "big") + b"mdat" + b"abcd"
    if complete:
        data += (8 + 2).to_bytes(4, "big") + b"moov" + b"xy"
    with open(path, "wb") as f:
        f.write(data + extra)


def ts(path, begun=True):
    """A tiny file shaped like a piece: packets of a transport stream (BEGUN: more than its head)."""
    with open(path, "wb") as f:
        f.write((b"\x47" + b"\0" * 187) * (30 if begun else 3))


def test_parts_and_piece_names(tmp_path):
    target = str(tmp_path / "Screen recording 2026-12-09 10-30-00.mp4")
    parts = screenrec.parts_dir(target)
    assert parts == str(tmp_path / ".Screen recording 2026-12-09 10-30-00.parts")      # hidden, same disk
    assert screenrec.piece_name(parts, 1) == os.path.join(parts, "piece-001.ts")
    assert screenrec.piece_name(parts, 12) == os.path.join(parts, "piece-012.ts")
    names = [os.path.basename(screenrec.piece_name(parts, n)) for n in (1, 2, 10, 100)]
    assert names == sorted(names)                                     # the join reads them in this order
    import fnmatch
    assert all(fnmatch.fnmatch(n, screenrec.PIECE_GLOB) for n in names)
    assert not fnmatch.fnmatch(screenrec.JOINED, screenrec.PIECE_GLOB)
    assert screenrec.kept_dir(target) == str(tmp_path / "Screen recording 2026-12-09 10-30-00 (pieces)")


def test_what_can_be_played_of_a_piece(tmp_path):
    good, bare = str(tmp_path / "a.ts"), str(tmp_path / "b.ts")
    ts(good)
    ts(bare, begun=False)
    os.chmod(good, 0)
    if os.geteuid():                                # what cannot be read just now is not thrown away for it
        with pytest.raises(OSError):
            screenrec.piece_plays(good)
    os.chmod(good, 0o600)
    assert screenrec.piece_plays(good) and not screenrec.piece_plays(bare) and not screenrec.piece_plays(str(tmp_path / "none.ts"))


def test_mp4_complete(tmp_path):
    good, cut, empty = (str(tmp_path / n) for n in ("good.mp4", "cut.mp4", "empty.mp4"))
    mp4(good)
    mp4(cut, complete=False)
    open(empty, "w").close()
    assert screenrec.mp4_complete(good)
    assert not screenrec.mp4_complete(cut) and not screenrec.mp4_complete(empty)
    assert not screenrec.mp4_complete(str(tmp_path / "none.mp4"))
    big = str(tmp_path / "big.mp4")                  # a 64-bit box size before moov
    with open(big, "wb") as f:
        f.write((1).to_bytes(4, "big") + b"mdat" + (24).to_bytes(8, "big") + b"12345678")
        f.write((8).to_bytes(4, "big") + b"moov")
    assert screenrec.mp4_complete(big)


# --------------------------------------------------- one recording --
class FakeProc:
    def __init__(self, argv):
        self.argv, self.signals = argv, []

    def send_signal(self, signum):
        self.signals.append(signum)


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


class Rig:
    """A Session with a fake clock and fake processes that 'write' their piece."""

    def __init__(self, tmp_path, hardware=True):
        self.clock = Clock()
        self.procs = []
        self.session = screenrec.Session(self.spawn, self.clock)
        self.target = str(tmp_path / "Screen recording x.mp4")
        self.hardware = hardware

    def spawn(self, argv):
        self.procs.append(FakeProc(argv))
        return self.procs[-1]

    @staticmethod
    def make_argv(piece, hardware):
        return ["wf-recorder", "-c", "h264_vaapi" if hardware else "libx264", "-f", piece]

    def start(self):
        return self.session.start(self.target, self.make_argv, self.hardware)

    def piece(self):
        return self.procs[-1].argv[-1]

    def finish_piece(self, status=0, log="", complete=True, seconds=0):
        self.clock.t += seconds
        if complete is not None:
            ts(self.piece(), complete)
        return self.session.ended(status, log)


def test_start_records_into_the_hidden_folder(tmp_path):
    rig = Rig(tmp_path)
    rig.start()
    s = rig.session
    assert s.state == screenrec.RECORDING and s.active and not s.paused
    assert os.path.isdir(screenrec.parts_dir(rig.target))
    assert rig.piece() == screenrec.piece_name(screenrec.parts_dir(rig.target), 1)
    with pytest.raises(RuntimeError):
        rig.start()


def test_one_piece_stop_then_saved(tmp_path):
    rig = Rig(tmp_path)
    rig.start()
    rig.clock.t += 42
    assert int(rig.session.elapsed()) == 42
    assert rig.session.stop() is None                        # waits for wf-recorder
    assert rig.procs[0].signals == [signal.SIGINT]
    rig.clock.t += 2                                         # finishing the file is not recorded time
    out = rig.finish_piece()
    assert out.kind == "join" and out.path == rig.target and len(out.pieces) == 1 and int(out.seconds) == 42
    assert rig.session.state == screenrec.SAVING
    result = screenrec.join_now(out.pieces, out.path, audio=False)
    plain = rig.target[:-4] + ".ts"                         # (no player's file, this one: it stays what it is)
    assert result == (True, "", plain) and os.path.exists(plain)
    done = rig.session.joined(*result)
    assert done.kind == "saved" and done.path == plain
    assert not os.path.exists(screenrec.parts_dir(rig.target))               # nothing left behind
    assert not rig.session.active and rig.session.stop() is None


def test_pause_resume_elapsed_leaves_pauses_out(tmp_path):
    rig = Rig(tmp_path)
    rig.start()
    rig.clock.t += 10
    assert rig.session.pause() is True
    assert rig.session.state == screenrec.PAUSING and rig.session.paused
    assert rig.procs[0].signals == [signal.SIGINT]
    out = rig.finish_piece(seconds=1)
    assert out.kind == "paused" and rig.session.state == screenrec.PAUSED
    rig.clock.t += 300                                       # five minutes paused
    assert int(rig.session.elapsed()) == 10
    assert rig.session.pause() is False                      # already paused
    assert rig.session.resume() is True
    assert rig.session.state == screenrec.RECORDING and len(rig.procs) == 2
    assert rig.piece().endswith("piece-002.ts")
    assert rig.procs[1].argv[:3] == rig.procs[0].argv[:3]    # the same command, the next piece
    rig.clock.t += 5
    assert int(rig.session.elapsed()) == 15
    rig.session.stop()
    out = rig.finish_piece()
    assert out.kind == "join" and [os.path.basename(p) for p in out.pieces] == ["piece-001.ts", "piece-002.ts"]
    assert int(out.seconds) == 15


def test_resume_while_the_pause_is_finishing(tmp_path):
    rig = Rig(tmp_path)
    rig.start()
    rig.session.pause()
    assert rig.session.resume() is True and len(rig.procs) == 1     # not yet: the piece is finishing
    out = rig.finish_piece()
    assert out.kind == "resumed" and rig.session.state == screenrec.RECORDING and len(rig.procs) == 2


def test_stop_while_paused_finishes_at_once(tmp_path):
    rig = Rig(tmp_path)
    rig.start()
    rig.clock.t += 3
    rig.session.pause()
    rig.finish_piece()
    out = rig.session.stop()
    assert out.kind == "join" and len(out.pieces) == 1 and int(out.seconds) == 3
    assert len(rig.procs) == 1 and rig.procs[0].signals == [signal.SIGINT]       # nothing more to signal


def test_stop_while_pausing(tmp_path):
    rig = Rig(tmp_path)
    rig.start()
    rig.session.pause()
    rig.session.resume()                                     # wanted ...
    assert rig.session.stop() is None                        # ... but Stop wins
    out = rig.finish_piece()
    assert out.kind == "join" and len(rig.procs) == 1


def test_stop_while_paused_with_nothing_recorded(tmp_path):
    rig = Rig(tmp_path)
    rig.start()
    rig.session.pause()
    rig.finish_piece(complete=None)                          # paused at once: no file at all
    out = rig.session.stop()
    assert out.kind == "failed" and out.message == "No video was written."
    assert not os.path.exists(screenrec.parts_dir(rig.target)) and not rig.session.active


def test_a_cut_off_piece_is_dropped(tmp_path):
    rig = Rig(tmp_path)
    rig.start()
    rig.session.pause()
    out = rig.finish_piece(complete=False)                   # nothing in it to be played
    assert out.kind == "paused" and not os.path.exists(screenrec.piece_name(screenrec.parts_dir(rig.target), 1))
    rig.session.resume()
    assert rig.piece().endswith("piece-001.ts")             # its name is used again
    rig.session.stop()
    assert len(rig.finish_piece().pieces) == 1


def test_error_ends_it_and_keeps_what_was_recorded(tmp_path):
    rig = Rig(tmp_path, hardware=False)
    rig.start()
    rig.session.pause()
    rig.finish_piece(seconds=30)
    rig.session.resume()
    out = rig.finish_piece(1, "Failed to connect to PulseAudio: Connection refused\n", complete=False, seconds=1)
    assert out.kind == "join" and len(out.pieces) == 1
    assert out.message.endswith("Connection refused")
    done = rig.session.joined(*screenrec.join_now(out.pieces, out.path, False))
    assert done.kind == "saved" and done.message.endswith("Connection refused")


def test_error_with_nothing_recorded_fails(tmp_path):
    rig = Rig(tmp_path, hardware=False)
    rig.start()
    out = rig.finish_piece(3, "", complete=None, seconds=30)
    assert out.kind == "failed" and out.message == "wf-recorder stopped with exit status 3."
    assert not rig.session.active and not os.path.exists(screenrec.parts_dir(rig.target))


def test_va_failure_in_the_first_piece_retries_in_software(tmp_path):
    rig = Rig(tmp_path)
    rig.start()
    out = rig.finish_piece(1, "Failed to map vaapi frame", complete=None, seconds=1)
    assert out.kind == "retry" and rig.session.va_broken and rig.session.state == screenrec.RECORDING
    assert rig.procs[-1].argv[2] == "libx264" and rig.piece().endswith("piece-001.ts")
    rig.session.pause()
    rig.finish_piece()
    rig.session.resume()
    assert rig.procs[-1].argv[2] == "libx264"                # every later piece the same codec
    rig.session.stop()
    assert rig.finish_piece().kind == "join" and rig.session.va_broken


def test_no_retry_after_the_first_piece_or_its_first_seconds(tmp_path):
    rig = Rig(tmp_path)
    rig.start()
    rig.session.pause()
    rig.finish_piece()
    rig.session.resume()
    out = rig.finish_piece(1, "vaapi", complete=None, seconds=1)          # piece 2 failed at once
    assert out.kind == "join" and out.message == "vaapi" and not rig.session.va_broken
    os.makedirs(str(tmp_path / "late"))
    rig2 = Rig(tmp_path / "late")
    rig2.start()
    out = rig2.finish_piece(1, "lost", complete=None, seconds=screenrec.FALLBACK_SECONDS + 1)
    assert out.kind == "failed" and not rig2.session.va_broken


def test_software_retry_failing_too_clears_the_blame(tmp_path):
    rig = Rig(tmp_path)
    rig.start()
    assert rig.finish_piece(1, "PulseAudio", complete=None).kind == "retry"
    out = rig.finish_piece(1, "PulseAudio", complete=None)
    assert out.kind == "failed" and not rig.session.va_broken             # the chip is tried next time


def test_join_failure_keeps_the_pieces_visible(tmp_path):
    rig = Rig(tmp_path)
    rig.start()
    rig.session.pause()
    rig.finish_piece()
    rig.session.resume()
    rig.session.stop()
    out = rig.finish_piece()
    with open(os.path.join(screenrec.parts_dir(rig.target), screenrec.JOINED), "w") as f:
        f.write("half")
    done = rig.session.joined(False, "Internal data stream error")
    kept = screenrec.kept_dir(rig.target)
    assert done.kind == "failed" and kept in done.message and "Internal data stream error" in done.message
    assert sorted(os.listdir(kept)) == ["piece-001.ts", "piece-002.ts"]  # the half join is gone
    assert not os.path.exists(screenrec.parts_dir(rig.target)) and not rig.session.active
    assert len(out.pieces) == 2


def test_abandon_while_recording_the_only_piece(tmp_path):
    rig = Rig(tmp_path)
    rig.start()
    ts(rig.piece())                                         # being written
    where = rig.target[:-4] + ".ts"
    assert rig.session.abandon() == where                    # renamed under the video's name
    assert rig.procs[0].signals == [signal.SIGINT]           # wf-recorder finishes it there
    assert os.path.exists(where) and not os.path.exists(screenrec.parts_dir(rig.target))
    assert not rig.session.active and rig.session.abandon() is None


def test_abandon_while_paused(tmp_path):
    rig = Rig(tmp_path)
    rig.start()
    rig.session.pause()
    rig.finish_piece()
    assert rig.session.abandon() == rig.target[:-4] + ".ts"        # one piece: it is the video
    assert len(rig.procs) == 1 and rig.procs[0].signals == [signal.SIGINT]        # nothing else signalled


def test_abandon_while_paused_with_several_pieces(tmp_path):
    rig = Rig(tmp_path)
    rig.start()
    rig.session.pause()
    rig.finish_piece()
    rig.session.resume()
    rig.session.pause()
    rig.finish_piece()
    kept = rig.session.abandon()
    assert kept == screenrec.kept_dir(rig.target)
    assert sorted(os.listdir(kept)) == ["piece-001.ts", "piece-002.ts"]
    assert not os.path.exists(rig.target)


def test_abandon_while_paused_with_nothing(tmp_path):
    rig = Rig(tmp_path)
    rig.start()
    rig.session.pause()
    rig.finish_piece(complete=None)
    assert rig.session.abandon() is None
    assert os.listdir(str(tmp_path)) == []


def test_abandon_while_recording_a_later_piece(tmp_path):
    rig = Rig(tmp_path)
    rig.start()
    rig.session.pause()
    rig.finish_piece()
    rig.session.resume()
    kept = rig.session.abandon()
    assert kept == screenrec.kept_dir(rig.target) and rig.procs[1].signals == [signal.SIGINT]


def test_spawn_failure_leaves_it_idle(tmp_path):
    def spawn(argv):
        raise OSError("no such program")
    s = screenrec.Session(spawn)
    target = str(tmp_path / "x.mp4")
    with pytest.raises(OSError):
        s.start(target, Rig.make_argv, False)
    assert not s.active and os.listdir(str(tmp_path)) == []


def test_ended_without_a_process_is_ignored(tmp_path):
    rig = Rig(tmp_path)
    assert rig.session.ended(0) is None
    rig.start()
    rig.session.pause()
    rig.finish_piece()
    assert rig.session.ended(0) is None                      # paused: no process


# ------------------------------------------------------------- joining --
def test_join_description():
    desc = screenrec.join_description("/v/.Screen recording x.parts", "/v/.Screen recording x.parts/joined.mp4",
                                      True)
    assert desc == ('splitmuxsrc name=src location="/v/.Screen recording x.parts/whole-*.mp4" '
                    'mp4mux name=mux ! filesink location="/v/.Screen recording x.parts/joined.mp4" '
                    'src.video_0 ! queue ! h264parse ! mux.video_0 '
                    'src.audio_0 ! queue ! aacparse ! mux.audio_0')
    assert "aacparse" not in screenrec.join_description("/p", "/p/joined.mp4", False)
    assert "aacparse" not in screenrec.whole_description("/p/piece-001.ts", "/p/joined.mp4", False)
    assert "avdec" not in desc and "enc" not in desc                     # nothing decoded or encoded


def test_gst_quote():
    assert screenrec.gst_quote('a "b" c\\d') == '"a \\"b\\" c\\\\d"'


def test_join_nothing_or_missing():
    assert screenrec.join_now([], "/x.mp4", False)[0] is False


def aac(Gst):
    return next((name for name in ("avenc_aac", "voaacenc", "fdkaacenc") if Gst.ElementFactory.find(name)), None)


def gst():
    gi = pytest.importorskip("gi")
    try:
        gi.require_version("Gst", "1.0")
    except ValueError:
        pytest.skip("no GStreamer")
    from gi.repository import Gst
    Gst.init(None)
    if aac(Gst) is None:
        pytest.skip("no AAC encoder")
    for name in ("x264enc", "mpegtsmux", "tsdemux", "mp4mux", "splitmuxsrc", "h264parse", "aacparse"):
        if Gst.ElementFactory.find(name) is None:
            pytest.skip("no %s" % name)
    return Gst


def make_piece(Gst, path, seconds, audio=True, pattern=0):
    """A transport stream like wf-recorder's (H.264 + AAC), made from test patterns: no screen is captured."""
    desc = ('videotestsrc num-buffers=%d pattern=%d ! video/x-raw,width=320,height=240,framerate=30/1 '
            '! x264enc speed-preset=ultrafast ! h264parse ! mpegtsmux name=m ! filesink location=%s'
            % (int(seconds * 30), pattern, screenrec.gst_quote(path)))
    if audio:
        desc += (' audiotestsrc num-buffers=%d ! audio/x-raw,rate=48000,channels=2 ! %s ! aacparse ! m.'
                 % (int(seconds * 48000 / 1024), aac(Gst)))
    p = Gst.parse_launch(desc)
    p.set_state(Gst.State.PLAYING)
    msg = p.get_bus().timed_pop_filtered(30 * Gst.SECOND, Gst.MessageType.EOS | Gst.MessageType.ERROR)
    p.set_state(Gst.State.NULL)
    assert msg is not None and msg.type == Gst.MessageType.EOS


def probe(Gst, path):
    """(seconds, ["audio", "video"]) of what a player gets out of PATH; nothing is decoded."""
    pipe = Gst.parse_launch("filesrc location=%s ! %s name=d" % (screenrec.gst_quote(path), "tsdemux" if path.endswith(".ts") else "qtdemux"))
    kinds, end = [], [0]

    def seen(_sink, buffer, _pad):
        end[0] = max(end[0], buffer.pts + (0 if buffer.duration == Gst.CLOCK_TIME_NONE else buffer.duration))

    def added(_demux, pad):
        kinds.append(pad.get_name().split("_")[0])
        sink = Gst.ElementFactory.make("fakesink", None)
        for name, value in (("signal-handoffs", True), ("sync", False), ("async", False)):
            sink.set_property(name, value)
        sink.connect("handoff", seen)
        pipe.add(sink)
        sink.sync_state_with_parent()
        pad.link(sink.get_static_pad("sink"))
    pipe.get_by_name("d").connect("pad-added", added)
    pipe.set_state(Gst.State.PLAYING)
    message = pipe.get_bus().timed_pop_filtered(20 * Gst.SECOND, Gst.MessageType.EOS | Gst.MessageType.ERROR)
    pipe.set_state(Gst.State.NULL)
    assert message is not None and message.type == Gst.MessageType.EOS, message and message.parse_error()
    return end[0] / Gst.SECOND, sorted(kinds)


@pytest.mark.parametrize("audio", [True, False])
def test_join_for_real(tmp_path, audio):
    Gst = gst()
    target = str(tmp_path / "Screen recording [x] 2026.mp4")          # spaces and glob signs in the name
    parts = screenrec.parts_dir(target)
    os.makedirs(parts)
    pieces = [screenrec.piece_name(parts, 1), screenrec.piece_name(parts, 2)]
    make_piece(Gst, pieces[0], 2.0, audio, 0)
    make_piece(Gst, pieces[1], 1.5, audio, 18)
    ok, msg, made = screenrec.join_now(pieces, target, audio)
    assert ok and made == target, msg
    length, streams = probe(Gst, target)
    assert abs(length - 3.5) < 0.05, length
    assert streams == (["audio", "video"] if audio else ["video"])
    assert not os.path.exists(os.path.join(parts, screenrec.JOINED))    # renamed into place
    assert screenrec.mp4_complete(target)


def test_join_failure_for_real(tmp_path):
    Gst = gst()
    target = str(tmp_path / "v.mp4")
    parts = screenrec.parts_dir(target)
    os.makedirs(parts)
    pieces = [screenrec.piece_name(parts, 1), screenrec.piece_name(parts, 2)]
    for p in pieces:
        with open(p, "wb") as f:
            f.write(b"not a video at all" * 10)
    ok, msg, _made = screenrec.join_now(pieces, target, True)
    assert not ok and msg and not os.path.exists(target)


def test_a_power_cut_costs_the_last_seconds_only(tmp_path):
    """The last piece ends in the middle of something: found again, all that is there is an MP4 with its sound."""
    Gst = gst()
    parts = screenrec.parts_dir(str(tmp_path / "Screen recording 9.mp4"))
    os.makedirs(parts)
    pieces = [screenrec.piece_name(parts, 1), screenrec.piece_name(parts, 2)]
    make_piece(Gst, pieces[0], 2.0)
    make_piece(Gst, pieces[1], 6.0)
    whole = os.path.getsize(pieces[1])
    os.truncate(pieces[1], whole * 2 // 3)
    for path in (*pieces, parts):
        os.utime(path, (1000000000, 1000000000))
    assert screenrec.rescue(str(tmp_path)) == [str(tmp_path / "Screen recording 9.mp4")]
    length, streams = probe(Gst, str(tmp_path / "Screen recording 9.mp4"))
    assert 4.5 < length < 7 and streams == ["audio", "video"], (length, streams)
    assert os.listdir(tmp_path) == ["Screen recording 9.mp4"]


def test_without_room_one_piece_stays_what_it_is(tmp_path, monkeypatch):
    target = str(tmp_path / "v.mp4")
    piece = str(tmp_path / "piece-001.ts")
    ts(piece)
    monkeypatch.setattr(screenrec.shutil, "disk_usage", lambda _path: types.SimpleNamespace(free=1000))
    assert screenrec.join_now([piece], target, False) == (True, "", str(tmp_path / "v.ts"))
    two = [str(tmp_path / n) for n in ("piece-001.ts", "piece-002.ts")]
    for path in two:
        ts(path)
    ok, words, _made = screenrec.join_now(two, target, False)
    assert not ok and "room" in words and all(map(os.path.exists, two))


# ------------------------------------------------------ the tray buttons --
class FakeInvocation:
    def __init__(self):
        self.returned = []

    def return_value(self, value):
        self.returned.append(value)


class FakeConn:
    def __init__(self, name_reply=1):
        self.name_reply = name_reply
        self.objects = {}
        self.calls = []
        self.signals = []
        self.unregistered = []
        self.closed = False

    def register_object(self, path, info, call, get, _set):
        self.objects[path] = (info, call, get)
        return 7

    def unregister_object(self, reg):
        self.unregistered.append(reg)

    def call_sync(self, dest, path, iface, method, params, _rtype, _flags, _timeout, _cancel):
        from gi.repository import GLib
        self.calls.append((dest, method, params.unpack()))
        return GLib.Variant("(u)", (self.name_reply,))

    def call(self, dest, path, iface, method, params, *_rest):
        self.calls.append((dest, method, params.unpack()))

    def emit_signal(self, _dest, path, iface, name, params):
        self.signals.append((path, iface, name))

    def close_sync(self, _cancel):
        self.closed = True


def glib():
    gi = pytest.importorskip("gi")
    from gi.repository import GLib
    return GLib


def test_tray_look():
    assert screenrec.tray_look("pause") == ("media-playback-pause-symbolic", "Pause recording")
    assert screenrec.tray_look("pause", paused=True) == ("media-record-symbolic", "Resume recording")
    assert screenrec.tray_look("stop") == ("media-playback-stop-symbolic", "Stop recording")
    assert screenrec.tray_look("stop", paused=True) == ("media-playback-stop-symbolic", "Stop recording")
    assert screenrec.tray_name(1234, 2) == "org.kde.StatusNotifierItem-1234-2"


def test_tray_icons_exist_in_the_theme():
    theme = os.path.join(APPS, "..", "..", "..", "share", "icons", "KiteOS", "symbolic")
    present = {n[:-4] for _root, _d, names in os.walk(theme) for n in names if n.endswith(".svg")}
    for kind, paused in (("pause", False), ("pause", True), ("stop", False)):
        assert screenrec.tray_look(kind, paused)[0] in present


def test_tray_item_registers_and_answers(tmp_path):
    GLib = glib()
    conn = FakeConn()
    clicks = []
    item = screenrec.TrayItem("pause", 1, lambda: clicks.append("pause"), connect=lambda: conn, pid=4321)
    assert item.show() is True and item.show() is True                    # once
    assert ("org.freedesktop.DBus", "RequestName", ("org.kde.StatusNotifierItem-4321-1", 4)) in conn.calls
    assert ("org.kde.StatusNotifierWatcher", "RegisterStatusNotifierItem",
            ("org.kde.StatusNotifierItem-4321-1",)) in conn.calls
    info, call, get = conn.objects["/StatusNotifierItem"]
    assert info.name == "org.kde.StatusNotifierItem"
    props = {p: get(conn, ":1.9", "/StatusNotifierItem", info.name, p) for p in screenrec.TRAY_TYPES}
    assert props["IconName"].unpack() == "media-playback-pause-symbolic"
    assert props["ToolTip"].unpack() == ("", [], "Pause recording", "")
    assert props["Status"].unpack() == "Active" and props["ItemIsMenu"].unpack() is False
    assert props["Id"].unpack() == "kite-screenshot-pause"
    for name, value in props.items():
        assert value.get_type_string() == screenrec.TRAY_TYPES[name]
    assert get(conn, ":1.9", "/StatusNotifierItem", info.name, "Nonsense") is None
    # a left click
    inv = FakeInvocation()
    call(conn, ":1.9", "/StatusNotifierItem", info.name, "Activate", GLib.Variant("(ii)", (0, 0)), inv)
    assert inv.returned == [None]
    ctx = GLib.MainContext.default()
    while ctx.iteration(False):
        pass
    assert clicks == ["pause"]
    for other in ("SecondaryActivate", "ContextMenu"):
        inv = FakeInvocation()
        call(conn, ":1.9", "/StatusNotifierItem", info.name, other, GLib.Variant("(ii)", (0, 0)), inv)
        assert inv.returned == [None]
    while ctx.iteration(False):
        pass
    assert clicks == ["pause"]
    # paused: a new icon and tooltip, said once
    item.set_paused(True)
    item.set_paused(True)
    assert [s[2] for s in conn.signals] == ["NewIcon", "NewToolTip"]
    assert get(conn, "", "", "", "IconName").unpack() == "media-record-symbolic"
    assert get(conn, "", "", "", "ToolTip").unpack()[2] == "Resume recording"
    # gone
    item.hide()
    assert conn.unregistered == [7] and conn.closed and item.conn is None
    item.hide()                                                           # twice is fine


def test_tray_stop_item_does_not_change_on_pause():
    glib()
    conn = FakeConn()
    item = screenrec.TrayItem("stop", 2, lambda: None, connect=lambda: conn, pid=1)
    item.show()
    item.set_paused(True)
    assert conn.signals == []
    assert item.properties()["ToolTip"][2] == "Stop recording"


def test_tray_item_name_taken_or_no_bus():
    GLib = glib()
    conn = FakeConn(name_reply=3)                                         # EXISTS: someone has it
    item = screenrec.TrayItem("stop", 2, lambda: None, connect=lambda: conn, pid=1)
    assert item.show() is False and conn.closed and item.conn is None

    def no_bus():
        raise GLib.Error("no session bus")
    assert screenrec.TrayItem("stop", 2, lambda: None, connect=no_bus, pid=1).show() is False


# ------------------------------------------------------ the app's code --
def read_app():
    with open(os.path.join(APPS, "kite-screenshot-app"), encoding="utf-8") as f:
        return f.read()


def test_app_keeps_recording_when_closed_and_stops_cleanly():
    code = read_app()
    delete = code[code.index("def on_delete"):code.index("def on_destroy")]
    assert "self.session.active" in delete and "self.hide()" in delete and "return True" in delete
    destroy = code[code.index("def on_destroy"):code.index("# ---- taking the picture ----")]
    assert "self.session.abandon()" in destroy
    assert "screenrec.guarded(screenrec.piped(argv))" in code                # the parent-death signal
    assert "self.hide_tray()" in destroy                     # the taskbar buttons go with it
    assert "set_stderr_file_path" in code                    # never a pipe that can fill
    assert "wait_async" in code                              # the child watch, no polling


def test_app_counts_time_only_while_seen():
    code = read_app()
    tick = code[code.index("def update_tick"):code.index("def _tick")]
    assert "get_mapped()" in tick and '"recording"' in tick
    assert "screenrec.RECORDING" in tick                     # paused: no ticking
    assert "self.ticker = ticker.Ticker(" in code            # nobody tells a Wayland window that it is minimised:
    assert "ICONIFIED" not in code and "timeout_add_seconds(1," not in code      # the ticker rests without frames


def test_app_notification_has_stop():
    code = read_app()
    assert '"stop", "Stop"' in code and '"Recording the screen"' in code
    assert '"x-kite-file"' in code                          # the saved card's Open / Show in folder


def test_app_has_pause_and_tray():
    code = read_app()
    assert "screenrec.TrayItem(screenrec.TRAY_PAUSE, 1, self.toggle_pause)" in code
    assert "screenrec.TrayItem(screenrec.TRAY_STOP, 2, self.stop_recording)" in code
    assert "screenrec.join_now" in code and "kiteui.run_async(lambda: screenrec.join_now" in code
    stop = code[code.index("def stop_recording"):code.index("def _watch_overdue")]
    assert "self.hide_tray()" in stop


# ------------------------------------------- recordings that were cut off --
WHOLE = b"\0\0\0\x08ftyp\0\0\0\x08moov"


def cut_off(folder, name, pieces, when=1000000000):
    parts = folder / (".Screen recording %s.parts" % name)
    parts.mkdir(parents=True)
    for n, data in enumerate(pieces, 1):
        path = parts / ("piece-%03d.mp4" % n)
        path.write_bytes(data)
        if when:
            os.utime(path, (when, when))
    if when:
        os.utime(parts, (when, when))
    return parts


def test_a_recording_whose_app_died_is_found_again(tmp_path):
    cut_off(tmp_path, "1", [WHOLE])
    cut_off(tmp_path, "2", [WHOLE, WHOLE])
    cut_off(tmp_path, "3", [WHOLE, b"cut off"])
    cut_off(tmp_path, "4", [b"cut off"])
    cut_off(tmp_path, "5", [])
    cut_off(tmp_path, "6", [WHOLE], when=None)                  # it begins just now
    (tmp_path / "Screen recording 7.mp4").write_bytes(b"there")
    cut_off(tmp_path, "7", [WHOLE])                             # its name is taken: nothing is written over
    (tmp_path / ".hidden.parts").mkdir()                        # not ours
    found = [os.path.basename(p) for p in screenrec.rescue(str(tmp_path))]
    assert found == ["Screen recording 1.mp4", "Screen recording 2 (pieces)", "Screen recording 3.mp4",
                     "Screen recording 7 (pieces)"]
    assert sorted(os.listdir(tmp_path)) == sorted(found + [".Screen recording 6.parts", "Screen recording 7.mp4",
                                                           ".hidden.parts"])
    assert (tmp_path / "Screen recording 7.mp4").read_bytes() == b"there"
    assert screenrec.rescue(str(tmp_path / "missing")) == []


def test_a_recording_that_still_runs_is_left_alone(tmp_path):
    """wf-recorder writes only when the picture changes: old is not dead."""
    parts = cut_off(tmp_path, "1", [WHOLE, b"half"])
    with open(parts / "piece-002.mp4", "rb"):
        assert screenrec.rescue(str(tmp_path)) == []
        assert sorted(os.listdir(parts)) == ["piece-001.mp4", "piece-002.mp4"]


def test_screenshot_looks_for_them():
    with open(os.path.join(APPS, "kite-screenshot-app"), encoding="utf-8") as f:
        assert "screenrec.rescue(screenrec.videos_dir())" in f.read()
