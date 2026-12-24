"""The microphone and camera in-use signs (kiteshell/privacy.py): who records
from `pactl`'s listings (monitors and KiteOS's own noise filter left out),
the shared `pactl subscribe` and its retries (kiteshell/media.py), who holds
a camera or an ALSA capture device from a fake /proc (auto brightness left
out, and nothing that only looks like it), the settle and the second look
before a sign comes on, the device watcher driven through fake inotify
events, timers and pw-dumps, names from .desktop files, the words, and the
signs' place in the tray and their card. No sound server, no camera; the
GTK tests need a screen."""
import json
import os
import struct
import sys
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
PKG = os.path.join(ROOT, "packages", "kite-shell")
SHELL = os.path.join(PKG, "usr", "lib", "kite", "shell")
TASKS = os.path.join(PKG, "usr", "bin", "kite-tasks")
sys.path.insert(0, SHELL)

from kiteshell import privacy as P  # noqa: E402

SHELL_PID = 500


# ------------------------------------------------------------- the words --
def test_tooltip_for_one_two_three_and_more_apps():
    assert P.tip(["Brave"], "microphone") == "Brave is using your microphone"
    assert P.tip(["Brave", "Sound Recorder"], "microphone") == "Brave and Sound Recorder are using your microphone"
    assert P.tip(["Brave", "Zoom", "Camera"], "camera") == "Brave, Zoom and Camera are using your camera"
    assert P.tip(["Brave", "Zoom", "Teams", "Slack"], "camera") == \
        "Brave, Zoom and 2 other apps are using your camera"


def test_tooltip_counts_an_app_once_and_never_says_nothing():
    assert P.tip(["Brave", "Brave"], "microphone") == "Brave is using your microphone"
    assert P.tip([], "camera") == "An app is using your camera"
    assert P.tip(["", None], "microphone") == "An app is using your microphone"


# ------------------------------------------------------------ microphone --
def output(index, source, props, corked=False, client="n/a"):
    lines = ["Source Output #%d" % index, "\tDriver: PipeWire", "\tOwner Module: n/a",
             "\tClient: %s" % client, "\tSource: %d" % source,
             "\tSample Specification: float32le 1ch 48000Hz", "\tChannel Map: mono",
             "\tCorked: %s" % ("yes" if corked else "no"), "\tMute: no",
             "\tVolume: mono: 65536 / 100% / 0.00 dB", "\t        balance 0.00",
             "\tBuffer Latency: 0 usec", "\tProperties:"]
    lines += ['\t\t%s = "%s"' % kv for kv in props.items()]
    return "\n".join(lines) + "\n"


SOURCES = "\n".join([
    "67\talsa_output.pci-0000_00_1f.3.HiFi__Speaker__sink.monitor\tPipeWire\ts32le 2ch 48000Hz\tSUSPENDED",
    "69\talsa_input.pci-0000_00_1f.3.HiFi__Mic1__source\tPipeWire\ts32le 2ch 48000Hz\tRUNNING",
    "97\tkite.mic.input\tPipeWire\tfloat32le 1ch 48000Hz\tRUNNING",
    "98\tkite.mic.reference.monitor\tPipeWire\tfloat32le 1ch 48000Hz\tSUSPENDED",
    "100\tkite.speaker.input.monitor\tPipeWire\tfloat32le 2ch 48000Hz\tRUNNING",
    "166\tbluez_input.77:FF:29:15:EE:FE\tPipeWire\tfloat32le 1ch 48000Hz\tSUSPENDED",
]) + "\n"


def listing():
    return "".join([
        # kite-mic's own capture: uncorked whenever an app records through it
        output(96, 69, {"node.name": "kite.mic.capture", "media.name": "Echo-Cancel Capture",
                        "node.virtual": "true"}),
        # pw-record through the noise filter (wireplumber's smart filter)
        output(1168, 97, {"application.name": "pw-record", "node.name": "pw-record", "media.name": "rec.wav"},
               client="135"),
        # Brave straight from the microphone
        output(1200, 69, {"application.name": "Brave", "application.process.id": "21055",
                          "application.process.binary": "brave", "media.name": "AudioInputStream"},
               client="1199"),
        # a paused stream: not recording
        output(1201, 69, {"application.name": "Zoom", "application.process.binary": "zoom"}, corked=True),
        # a screen recording's sound: what the speaker plays
        output(1202, 67, {"application.name": "wf-recorder", "application.process.binary": "wf-recorder"}),
        output(1203, 100, {"application.name": "OBS", "application.process.binary": "obs"}),
        # the noise filter's reference: KiteOS's own
        output(1204, 98, {"node.name": "kite.mic.reference.capture"}),
        # a headset's microphone
        output(1205, 166, {"application.name": "Teams", "application.process.binary": "teams"}),
    ])


def test_recorders_are_the_apps_on_a_real_source():
    got = P.recorders(listing(), SOURCES)
    assert [r["app"] for r in got] == ["pw-record", "Brave", "Teams"]
    brave = got[1]
    assert brave == {"index": 1200, "app": "Brave", "binary": "brave", "pid": 21055, "icon": ""}


def test_no_recordings_or_no_server_is_nobody():
    assert P.recorders("", SOURCES) == []
    assert P.recorders(output(96, 69, {"node.name": "kite.mic.capture"}), SOURCES) == []
    assert P.recorders(listing(), "") != []           # sources unknown: a stream still counts


def test_sources_short_listing():
    assert P.parse_sources_short(SOURCES)["97"] == "kite.mic.input"
    assert P.parse_sources_short("garbage\n\n") == {}


class FakeTimers:
    """GLib's timers and clock, run by hand: advance(ms) fires what falls due."""

    def __init__(self):
        self.t = 0
        self.due = {}               # id -> (time, fn)
        self.next_id = 1

    def now(self):
        return self.t

    def add(self, ms, fn):
        tid = self.next_id
        self.next_id += 1
        self.due[tid] = (self.t + ms, fn)
        return tid

    def remove(self, tid):
        del self.due[tid]               # as GLib, removing a fired or unknown timer is a mistake

    def advance(self, ms):
        end = self.t + ms
        while True:
            ready = sorted((when, tid) for tid, (when, _fn) in self.due.items() if when <= end)
            if not ready:
                break
            when, tid = ready[0]
            self.t = max(self.t, when)
            _when, fn = self.due.pop(tid)
            fn()
        self.t = end


# ---------------------------------------------------------- settle, shown --
def test_settle_waits_for_the_burst_to_end():
    timers = FakeTimers()
    fired = []
    settle = P.Settle(timers, 150, 1000, lambda: fired.append(timers.now()))
    for _ in range(3):
        settle.poke()
        timers.advance(100)                  # each poke starts the wait again
    assert fired == []
    timers.advance(100)
    assert fired == [350]                    # 150 ms after the last of the three


def test_settle_has_a_cap():
    timers = FakeTimers()
    fired = []
    settle = P.Settle(timers, 150, 1000, lambda: fired.append(timers.now()))
    for _ in range(30):                      # an event every 100 ms for 3 s
        settle.poke()
        timers.advance(100)
    assert fired == [1000, 2000, 3000]                 # never longer than the cap


def test_shown_confirms_a_new_user_and_drops_a_gone_one_at_once():
    timers = FakeTimers()
    looks, changes = [], []
    shown = P.Shown(timers, lambda: looks.append(timers.now()), changes.append, confirm_ms=300)
    shown.propose([700])
    assert changes == [] and shown.users == []
    timers.advance(300)
    assert looks == [300]                    # a second look is asked for
    shown.propose([700])                     # ... and still finds it
    assert changes == [[700]]
    shown.propose([])                        # gone: at once, no second look
    assert changes == [[700], []] and timers.due == {}


def test_shown_never_shows_a_holder_that_only_listed_the_cameras():
    timers = FakeTimers()
    changes = []
    shown = P.Shown(timers, lambda: shown.propose([]), changes.append, confirm_ms=300)
    shown.propose([4242])                    # Brave opened every /dev/video* to list them
    timers.advance(400)                      # the second look finds nobody
    assert changes == [] and shown.users == []


def test_shown_keeps_an_app_whose_stream_number_changes():
    timers = FakeTimers()
    changes = []
    shown = P.Shown(timers, lambda: None, changes.append, confirm_ms=300, key=P.stream_key)
    brave = {"index": 1, "app": "Brave", "binary": "brave", "pid": 9, "icon": ""}
    shown.propose([brave])
    timers.advance(300)
    shown.propose([brave])
    assert len(changes) == 1
    shown.propose([dict(brave, index=2)])    # Brave opened its stream again
    assert changes[-1] == [dict(brave, index=2)]       # no gap, no new wait


# ------------------------------------------------------------ microphone --
def make_mic():
    timers = FakeTimers()
    reads = []
    changes = []
    watch = P.MicWatch(timers, reads.append, changes.append)
    return watch, timers, reads, changes


def full():
    return listing() + "\x1e" + SOURCES


def test_mic_reacts_only_to_recordings_sources_coming_or_going_and_the_server():
    watch, timers, reads, _changes = make_mic()
    for event in (("new", "client"), ("change", "sink-input"), ("change", "sink"), ("change", "card"),
                  ("change", "source")):            # a source's state changes all through a call
        watch.event(*event)
    timers.advance(2000)
    assert reads == []
    asked = 0
    for event in (("new", "source-output"), ("remove", "source"), ("new", "source"), ("change", "server")):
        watch.event(*event)
        timers.advance(2000)
        asked += len(reads)
        while reads:
            reads.pop()("\x1e" + SOURCES)                  # nobody records
    assert asked == 4


def test_mic_shows_a_recording_after_a_second_look():
    watch, timers, reads, changes = make_mic()
    watch.event("new", "source-output")
    watch.event("change", "source-output")
    timers.advance(P.MIC_SETTLE_MS)
    assert len(reads) == 1
    reads.pop()(full())
    assert changes == []                                 # not yet: a second look first
    timers.advance(P.CONFIRM_MS)
    assert len(reads) == 1
    reads.pop()(full())
    assert [s["app"] for s in changes[-1]] == ["pw-record", "Brave", "Teams"]
    watch.event("remove", "source-output")
    timers.advance(P.MIC_SETTLE_MS)
    reads.pop()("\x1e" + SOURCES)
    assert changes[-1] == []                             # gone at once


def test_mic_events_during_a_read_read_again():
    watch, timers, reads, changes = make_mic()
    watch.event("new", "source-output")
    timers.advance(P.MIC_SETTLE_MS)
    watch.event("remove", "source-output")               # while the first read runs
    timers.advance(P.MIC_SETTLE_MS)
    assert len(reads) == 1                               # not two at once
    reads.pop()(full())
    assert len(reads) == 1                               # the second follows the first
    reads.pop()("\x1e" + SOURCES)
    assert changes == []


def test_a_read_from_before_the_server_went_is_not_believed():
    watch, timers, reads, changes = make_mic()
    watch.event("new", "server")
    timers.advance(P.MIC_SETTLE_MS)
    first = reads.pop()
    watch.event("gone", "server")                        # pipewire-pulse went while pactl read
    first(full())                                        # the old answer comes in late
    timers.advance(2000)
    assert changes == [] and watch.streams == []


def test_the_sound_server_going_ends_every_recording():
    watch, timers, reads, changes = make_mic()
    watch.event("new", "server")
    timers.advance(P.MIC_SETTLE_MS)
    reads.pop()(full())
    timers.advance(P.CONFIRM_MS)
    reads.pop()(full())
    assert changes[-1]
    watch.event("gone", "server")
    assert changes[-1] == []


# ------------------------------------------------- the shared subscription --
def bare_volume(monkeypatch=None):
    pytest.importorskip("gi")
    from kiteshell import media
    vol = media.Volume.__new__(media.Volume)
    media._Level.__init__(vol)
    vol._event_hooks = {}
    vol._sub = None
    vol._lines = None
    vol._cancel = None
    vol._settle = 0
    vol._retry = 0
    vol._retried = False
    vol._backoff = media.RETRY_MS
    vol._fresh = False
    vol._set_at = 0
    vol._pactl = "/usr/bin/pactl"
    return media, vol


def test_volume_shares_its_pactl_subscribe(monkeypatch):
    """watch_events keeps the one process running and hands it every line;
    the last one gone stops it (as the last `changed` listener does)."""
    media, vol = bare_volume()
    started, stopped = [], []

    def watch():
        started.append(1)
        vol._sub = object()
        vol._tell("new", "server")
    monkeypatch.setattr(vol, "_watch", watch)
    monkeypatch.setattr(vol, "_unwatch", lambda: (stopped.append(1), setattr(vol, "_sub", None)))
    heard = []
    handle = vol.watch_events(lambda *e: heard.append(e))
    assert started == [1] and heard == [("new", "server")]
    second = vol.watch_events(lambda *e: heard.append(("2",) + e))
    assert started == [1]                                # one process for both
    vol._tell("new", "source-output")
    assert ("new", "source-output") in heard and ("2", "new", "source-output") in heard
    vol.unwatch_events(handle)
    assert stopped == []
    vol.unwatch_events(second)
    assert stopped == [1]


class FakeLines:
    """Gio.DataInputStream as _on_line uses it: one line per read."""

    def __init__(self, lines):
        self.lines = list(lines)
        self.asked = 0

    def read_line_finish_utf8(self, _result):
        line = self.lines.pop(0) if self.lines else None
        return line, len(line or "")

    def read_line_async(self, *_a):
        self.asked += 1


class FakeGLib:
    """media's GLib with its timers kept in a list."""

    def __init__(self, real):
        self.real = real
        self.timeouts = []

    def __getattr__(self, name):
        return getattr(self.real, name)

    def timeout_add(self, ms, fn, *a):
        self.timeouts.append((ms, fn))
        return len(self.timeouts)

    def source_remove(self, _tid):
        pass


def test_volume_hands_each_line_to_the_hooks_and_says_when_the_server_goes(monkeypatch):
    media, vol = bare_volume()
    fake = FakeGLib(media.GLib)
    monkeypatch.setattr(media, "GLib", fake)
    heard = []
    vol._event_hooks[object()] = lambda *e: heard.append(e)
    vol._listeners.add(1)
    sub = vol._sub = types.SimpleNamespace(force_exit=lambda: None)
    lines = FakeLines(["Event 'new' on source-output #1168", "Event 'change' on client #3", None])
    vol._on_line(lines, None, sub)
    vol._on_line(lines, None, sub)
    assert heard == [("new", "source-output"), ("change", "client")]
    assert lines.asked == 2                              # it keeps reading
    vol._on_line(lines, None, sub)                       # pactl ended: the server went
    assert heard[-1] == ("gone", "server") and vol._sub is None


def test_volume_keeps_looking_for_the_server_while_hooks_follow_it(monkeypatch):
    media, vol = bare_volume()
    fake = FakeGLib(media.GLib)
    monkeypatch.setattr(media, "GLib", fake)
    vol._event_hooks[object()] = lambda *e: None
    vol._listeners.add(1)
    spawned = []

    def subscribe():
        spawned.append(1)
        vol._sub = types.SimpleNamespace(force_exit=lambda: None)
    monkeypatch.setattr(vol, "_subscribe", subscribe)
    monkeypatch.setattr(vol, "_refresh_async", lambda: None)
    waits = []
    for _ in range(8):                                   # the server stays away
        vol._on_line(FakeLines([None]), None, vol._sub)
        ms, fn = fake.timeouts[-1]
        waits.append(ms)
        fn()
    assert waits == [2000, 4000, 8000, 16000, 32000, 60000, 60000, 60000]
    assert len(spawned) == 8
    vol._on_line(FakeLines(["Event 'new' on server #0"]), None, vol._sub)     # it is back
    assert vol._backoff == media.RETRY_MS


def test_volume_alone_looks_once_more_only(monkeypatch):
    media, vol = bare_volume()
    fake = FakeGLib(media.GLib)
    monkeypatch.setattr(media, "GLib", fake)
    vol._listeners.add(1)                                # a `changed` listener, no hooks
    monkeypatch.setattr(vol, "_subscribe", lambda: setattr(vol, "_sub", types.SimpleNamespace(force_exit=lambda: None)))
    monkeypatch.setattr(vol, "_refresh_async", lambda: None)
    vol._sub = types.SimpleNamespace(force_exit=lambda: None)
    vol._on_line(FakeLines([None]), None, vol._sub)
    fake.timeouts[-1][1]()
    vol._on_line(FakeLines([None]), None, vol._sub)
    assert len(fake.timeouts) == 1


# --------------------------------------------------------------- devices --
def make_proc(root, pid, comm="app", cmdline=("app",), fds=(), ppid=1, exe=None, cgroup=None):
    folder = root / str(pid)
    (folder / "fd").mkdir(parents=True)
    (folder / "comm").write_text(comm + "\n")
    (folder / "cmdline").write_bytes(b"\0".join(a.encode() for a in cmdline) + b"\0")
    (folder / "stat").write_text("%d (%s) S %d 0 0\n" % (pid, comm, ppid))
    for n, target in enumerate(fds):
        os.symlink(target, str(folder / "fd" / str(n + 3)))
    if exe:
        os.symlink(exe, str(folder / "exe"))
    if cgroup:
        (folder / "cgroup").write_text(cgroup + "\n")
    return folder


@pytest.fixture
def proc(tmp_path):
    root = tmp_path / "proc"
    root.mkdir()
    make_proc(root, 1, "systemd", ("/sbin/init",), ("/dev/null",))
    make_proc(root, SHELL_PID, "kite-shell", ("/usr/bin/python3", "/usr/lib/kite/shell/kite-shell"),
              ("/dev/null", "socket:[1]"), exe="/usr/bin/python3.13")
    return root


def test_capture_nodes_skip_metadata_nodes(tmp_path):
    sysfs, udev = tmp_path / "sys", tmp_path / "udev"
    udev.mkdir()
    for n, caps in ((0, ":capture:"), (1, ":"), (2, ":capture:"), (3, ":"), (10, None)):
        (sysfs / ("video%d" % n)).mkdir(parents=True)
        (sysfs / ("video%d" % n) / "dev").write_text("81:%d\n" % n)
        if caps is not None:
            (udev / ("c81:%d" % n)).write_text("E:ID_V4L_VERSION=2\nE:ID_V4L_CAPABILITIES=%s\n" % caps)
    (sysfs / "v4l-subdev0").mkdir()
    got = P.capture_nodes("/dev", str(sysfs), str(udev))
    assert got == ["/dev/video0", "/dev/video2", "/dev/video10"]       # video10: udev has not said yet
    assert P.capture_nodes("/dev", str(tmp_path / "none"), str(udev)) == []


def test_pcm_capture_nodes(tmp_path):
    snd = tmp_path / "snd"
    snd.mkdir()
    for name in ("controlC0", "pcmC0D0p", "pcmC0D0c", "pcmC0D6c", "pcmC1D0c", "timer", "seq", "hwC0D0"):
        (snd / name).write_text("")
    assert [os.path.basename(n) for n in P.pcm_capture_nodes(str(snd))] == ["pcmC0D0c", "pcmC0D6c", "pcmC1D0c"]
    assert P.pcm_capture_nodes(str(tmp_path / "none")) == []


def test_holders_from_a_fake_proc(proc):
    make_proc(proc, 700, "brave", ("/opt/brave.com/brave/brave",), ("/dev/null", "/dev/video0", "/dev/video0"))
    make_proc(proc, 701, "kite-camera", ("/usr/bin/python3", "/usr/lib/kite/apps/kite-camera"),
              ("/dev/video2 (deleted)",))                                  # unplugged while open
    make_proc(proc, 702, "other", ("other",), ("/dev/video1",))           # a metadata node: not asked for
    root_only = make_proc(proc, 703, "python3", ("python3", "/lib/security/howdy/compare.py"))
    os.chmod(str(root_only / "fd"), 0)                                       # a root process's
    try:
        assert P.holders(["/dev/video0", "/dev/video2"], str(proc)) == {700: ["/dev/video0"], 701: ["/dev/video2"]}
        assert P.holders([], str(proc)) == {}
    finally:
        os.chmod(str(root_only / "fd"), 0o755)


CAMLIGHT = "/usr/lib/kite/shell/kiteshell/camlight.py"


def own(proc, *pids_):
    return [pid for pid in pids_ if P.own_reader(pid, str(proc), SHELL_PID, CAMLIGHT)]


def test_own_readers_are_the_shell_its_camlight_and_their_v4l2_ctl(proc):
    make_proc(proc, 800, "python3", ("/usr/bin/python3", CAMLIGHT, "Front"), ppid=SHELL_PID,
              exe="/usr/bin/python3.13")
    make_proc(proc, 801, "v4l2-ctl", ("v4l2-ctl", "-d", "/dev/video0", "--stream-mmap"), ppid=800,
              exe="/usr/bin/v4l2-ctl")
    make_proc(proc, 802, "v4l2-ctl", ("v4l2-ctl", "--list-formats-ext"), ppid=SHELL_PID, exe="/usr/bin/v4l2-ctl")
    assert own(proc, SHELL_PID, 800, 801, 802) == [SHELL_PID, 800, 801, 802]
    assert P.is_camlight(800, str(proc), SHELL_PID, CAMLIGHT)


def test_a_camlight_lookalike_is_an_app(proc):
    """A name or an argument proves nothing: only the shell's own
    interpreter running exactly its camlight.py is auto brightness."""
    # `exec -a camlight.py ffmpeg -f v4l2 -i /dev/video0 ...`
    make_proc(proc, 900, "camlight.py", ("camlight.py", "-f", "v4l2", "-i", "/dev/video0"), ppid=SHELL_PID,
              exe="/usr/bin/ffmpeg")
    # the right arguments, the wrong program
    make_proc(proc, 901, "ffmpeg", ("/usr/bin/python3", CAMLIGHT), ppid=SHELL_PID, exe="/usr/bin/ffmpeg")
    # Python, but another camlight.py
    make_proc(proc, 902, "python3", ("/usr/bin/python3", "/tmp/camlight.py"), ppid=SHELL_PID,
              exe="/usr/bin/python3.13")
    # the real camlight.py, but started by someone else
    make_proc(proc, 903, "bash", ("bash",), exe="/usr/bin/bash")
    make_proc(proc, 904, "python3", ("/usr/bin/python3", CAMLIGHT), ppid=903, exe="/usr/bin/python3.13")
    # v4l2-ctl run by another KiteOS program, by someone's shell, by a fake camlight
    make_proc(proc, 910, "kite-settings", ("/usr/bin/python3", "/usr/lib/kite/shell/kite-settings"),
              exe="/usr/bin/python3.13")
    make_proc(proc, 911, "v4l2-ctl", ("v4l2-ctl", "--all"), ppid=910, exe="/usr/bin/v4l2-ctl")
    make_proc(proc, 912, "v4l2-ctl", ("v4l2-ctl", "--stream-mmap"), ppid=903, exe="/usr/bin/v4l2-ctl")
    make_proc(proc, 913, "v4l2-ctl", ("v4l2-ctl", "--stream-mmap"), ppid=902, exe="/usr/bin/v4l2-ctl")
    # a program that only calls itself v4l2-ctl, as the shell's child
    make_proc(proc, 914, "v4l2-ctl", ("v4l2-ctl",), ppid=SHELL_PID, exe="/usr/bin/ffmpeg")
    assert own(proc, 900, 901, 902, 904, 911, 912, 913, 914) == []


def test_the_camera_app_shows_and_auto_brightness_does_not(proc):
    make_proc(proc, 800, "python3", ("/usr/bin/python3", CAMLIGHT), ppid=SHELL_PID, exe="/usr/bin/python3.13")
    make_proc(proc, 801, "v4l2-ctl", ("v4l2-ctl", "-d", "/dev/video0"), ("/dev/video0",), ppid=800,
              exe="/usr/bin/v4l2-ctl")
    nodes = ["/dev/video0"]
    assert P.camera_holders(nodes, str(proc), SHELL_PID, script=CAMLIGHT) == ([], False)
    make_proc(proc, 900, "kite-camera", ("/usr/bin/python3", "/usr/lib/kite/apps/kite-camera"), ("/dev/video0",),
              exe="/usr/bin/python3.13")
    assert P.camera_holders(nodes, str(proc), SHELL_PID, script=CAMLIGHT) == ([900], False)
    make_proc(proc, 1657, "pipewire", ("/usr/bin/pipewire",), ("/dev/video0",), exe="/usr/bin/pipewire")
    assert P.camera_holders(nodes, str(proc), SHELL_PID, script=CAMLIGHT) == ([900], True)


def test_facial_recognition_shows_no_sign(proc, monkeypatch):
    """Howdy runs as root: its files cannot be read, and as Windows for
    Windows Hello the sign stays off. (The fd folder is made unreadable by
    a stand-in listdir: chmod does not stop root, which runs the tests in CI.)"""
    root_only = make_proc(proc, 950, "python3", ("/usr/bin/python3", "/lib/security/howdy/compare.py", "eyvan"),
                          ("/dev/video2",))
    closed = str(root_only / "fd")
    real_listdir = os.listdir

    def listdir(path="."):
        if os.fspath(path) == closed:
            raise PermissionError(13, "Permission denied", closed)
        return real_listdir(path)
    monkeypatch.setattr(os, "listdir", listdir)
    assert P.camera_holders(["/dev/video2"], str(proc), SHELL_PID, script=CAMLIGHT) == ([], False)
    assert not hasattr(P, "FACE")


def test_alsa_capture_past_pipewire(proc):
    nodes = ["/dev/snd/pcmC0D0c"]
    make_proc(proc, 1657, "pipewire", ("/usr/bin/pipewire",), nodes, exe="/usr/bin/pipewire")
    assert P.pcm_holders(nodes, str(proc)) == ([], False)            # PipeWire's own: the streams say who
    make_proc(proc, 1700, "arecord", ("arecord", "-D", "hw:0"), nodes, exe="/usr/bin/arecord")
    assert P.pcm_holders(nodes, str(proc)) == ([1700], False)


def ev(node_wd, mask, name=""):
    raw = name.encode() + b"\0" * (16 - len(name)) if name else b""
    return struct.pack("iIII", node_wd, mask, 0, len(raw)) + raw


def test_inotify_bytes_are_read():
    data = ev(1, P.IN_OPEN) + ev(7, P.IN_CREATE, "video4") + ev(1, P.IN_CLOSE_NOWRITE)
    assert P.parse_events(data) == [(1, P.IN_OPEN, ""), (7, P.IN_CREATE, "video4"), (1, P.IN_CLOSE_NOWRITE, "")]
    assert P.parse_events(b"") == []


class FakeInotify:
    def __init__(self):
        self.watched = {}           # wd -> path
        self.refuse = set()         # paths that cannot be watched yet
        self.next_wd = 1
        self.closed = False

    def add(self, path, mask):
        if path in self.refuse:
            return None
        self.watched[self.next_wd] = path
        self.next_wd += 1
        return self.next_wd - 1

    def wd(self, path):
        return max(w for w, p in self.watched.items() if p == path)

    def close(self):
        self.closed = True


class Rig:
    """A DeviceWatch with a fake kernel, clock, /proc look and pw-dump."""

    def __init__(self, tmp_path, holders=(), through=False):
        self.dev = tmp_path / "dev"
        self.dev.mkdir()
        self.nodes = [self.dev / "video0", self.dev / "video2"]
        for node in self.nodes:
            node.write_text("")
        self.timers = FakeTimers()
        self.inotify = FakeInotify()
        self.holders = list(holders)
        self.through = through
        self.scans = 0
        self.dumps = []             # done callbacks of the pw-dumps asked for
        self.changes = []
        self.watch = P.DeviceWatch(self.changes.append, lambda: [str(n) for n in self.nodes], str(self.dev),
                                   P.VIDEO_NAME, self.scan, dump=self.dumps.append, timers=self.timers,
                                   inotify=self.inotify)

    def scan(self, paths):
        self.scans += 1
        assert set(paths) <= {str(n) for n in self.nodes}
        return list(self.holders), self.through

    def event(self, path, mask):
        self.watch.on_events([(self.inotify.wd(str(path)), mask, "")])

    def settle(self):
        """Let the look and its second look run."""
        self.timers.advance(P.DEVICE_SETTLE_MS + P.CONFIRM_MS + 10)


def test_device_watch_shows_an_app_after_two_looks_and_drops_it_at_once(tmp_path):
    rig = Rig(tmp_path)
    rig.timers.advance(1000)                            # the look at start finds nobody
    assert rig.changes == []
    rig.holders = [900]
    rig.event(rig.nodes[0], P.IN_OPEN)
    rig.timers.advance(P.DEVICE_SETTLE_MS)
    assert rig.changes == []                            # one look is not enough
    rig.timers.advance(P.CONFIRM_MS)
    assert rig.changes == [[900]]
    rig.holders = []
    rig.event(rig.nodes[0], P.IN_CLOSE_WRITE)
    rig.timers.advance(P.DEVICE_SETTLE_MS)
    assert rig.changes == [[900], []]                   # off without a second look


def test_device_watch_never_flashes_for_a_listing(tmp_path):
    """Brave lists the cameras by opening every node for a moment: the
    burst settles, and a holder seen once only is not shown."""
    rig = Rig(tmp_path)
    rig.timers.advance(1000)
    rig.holders = [4242]
    for node in rig.nodes:
        rig.event(node, P.IN_OPEN)
        rig.timers.advance(20)
        rig.event(node, P.IN_CLOSE_NOWRITE)
        rig.timers.advance(20)
    scans = rig.scans
    rig.timers.advance(P.DEVICE_SETTLE_MS - 30)
    assert rig.scans == scans                           # still settling: the wait starts at each event
    rig.timers.advance(40)
    assert rig.scans == scans + 1                       # one look for the whole burst
    rig.holders = []                                    # (that look still saw Brave: it was slow to close)
    rig.timers.advance(P.CONFIRM_MS)
    assert rig.changes == []


def test_a_late_pw_dump_does_not_bring_the_sign_back(tmp_path):
    """PipeWire holds the camera; its pw-dump is slow; the camera closes and
    a newer look finds nobody: the old dump's answer must not count."""
    rig = Rig(tmp_path)
    rig.timers.advance(1000)
    rig.holders, rig.through = [], True
    rig.event(rig.nodes[0], P.IN_OPEN)
    rig.timers.advance(P.DEVICE_SETTLE_MS)
    slow = rig.dumps.pop()                              # pw-dump still running
    rig.through = False
    rig.event(rig.nodes[0], P.IN_CLOSE_NOWRITE)
    rig.timers.advance(P.DEVICE_SETTLE_MS)              # a newer look: nobody, no dump asked
    assert rig.dumps == []
    slow(json.dumps(FIREFOX_ON_CAMERA))                 # the old answer comes in
    rig.timers.advance(2000)
    assert rig.changes == [] and rig.watch.users == []


def test_pipewire_users_need_two_looks_and_a_bare_probe_shows_nothing(tmp_path):
    rig = Rig(tmp_path)
    rig.timers.advance(1000)
    rig.through = True
    rig.event(rig.nodes[0], P.IN_OPEN)
    rig.timers.advance(P.DEVICE_SETTLE_MS)
    rig.dumps.pop()("[]")                               # WirePlumber probing: no stream linked
    rig.timers.advance(2000)
    assert rig.changes == [] and rig.dumps == []
    rig.event(rig.nodes[0], P.IN_OPEN)                  # Firefox through the camera portal
    rig.timers.advance(P.DEVICE_SETTLE_MS)
    rig.dumps.pop()(json.dumps(FIREFOX_ON_CAMERA))
    rig.timers.advance(P.CONFIRM_MS)
    rig.dumps.pop()(json.dumps(FIREFOX_ON_CAMERA))
    assert rig.changes == [[{"app": "Firefox", "binary": "firefox-esr", "pid": 4321, "icon": ""}]]


def test_a_camera_plugged_in_again_is_watched_again(tmp_path):
    """Unplugged while an app holds it, the old node lives on (no
    IN_IGNORED); the new one under the same name is a new watch."""
    rig = Rig(tmp_path)
    old_wd = rig.inotify.wd(str(rig.nodes[0]))
    held = open(str(rig.nodes[0]))                      # the app still holds the old node: its inode stays in use
    rig.nodes[0].unlink()
    rig.nodes[0].write_text("")                         # the same name, a new node (a new inode on any file system)
    rig.watch.on_events([(rig.watch.dir_wd, P.IN_CREATE, "video0")])
    rig.timers.advance(P.RESCAN_MS)
    new_wd = rig.inotify.wd(str(rig.nodes[0]))
    assert new_wd != old_wd and rig.watch.watches[new_wd] == str(rig.nodes[0])
    held.close()
    rig.watch.on_events([(old_wd, P.IN_IGNORED, "")])   # the old one goes at last: the new one stays
    assert rig.watch.watches.get(new_wd) == str(rig.nodes[0])
    assert old_wd not in rig.watch.watches


def test_a_node_udev_has_not_opened_up_yet_is_tried_again(tmp_path):
    rig = Rig(tmp_path)
    late = rig.dev / "video4"
    late.write_text("")
    rig.nodes.append(late)
    rig.inotify.refuse.add(str(late))                   # still root's: inotify_add_watch fails
    rig.watch.on_events([(rig.watch.dir_wd, P.IN_CREATE, "video4")])
    rig.timers.advance(P.RESCAN_MS)
    assert str(late) not in rig.watch.watches.values()
    rig.inotify.refuse.clear()                          # udev's rule gave the video group access
    rig.timers.advance(P.RESCAN_MS)
    assert str(late) in rig.watch.watches.values()


def test_a_queue_overflow_looks_again(tmp_path):
    rig = Rig(tmp_path)
    rig.timers.advance(1000)
    scans = rig.scans
    rig.watch.on_events([(-1, P.IN_Q_OVERFLOW, "")])
    rig.timers.advance(P.DEVICE_SETTLE_MS)
    assert rig.scans == scans + 1
    rig.watch.close()
    assert rig.inotify.closed and rig.timers.due == {}


def pw(oid, kind, props=None, out_node=None, in_node=None):
    obj = {"id": oid, "type": "PipeWire:Interface:" + kind, "info": {}}
    if props is not None:
        obj["info"]["props"] = props
    if kind == "Link":
        obj["info"].update({"output-node-id": out_node, "input-node-id": in_node})
    return obj


FIREFOX_ON_CAMERA = [
    pw(109, "Node", {"media.class": "Video/Source", "device.api": "v4l2", "media.role": "Camera"}),
    pw(130, "Node", {"media.class": "Stream/Input/Video", "application.name": "Firefox",
                     "application.process.binary": "firefox-esr", "application.process.id": "4321"}),
    pw(140, "Link", out_node=109, in_node=130),
]


def test_pipewire_camera_users_are_the_streams_linked_to_a_camera():
    dump = [
        pw(109, "Node", {"media.class": "Video/Source", "device.api": "v4l2", "media.role": "Camera",
                         "node.name": "v4l2_input.pci-0000_00_14.0-usb-0_8_1.0"}),
        pw(120, "Node", {"media.class": "Video/Source", "node.name": "xdpw_screencast"}),
        pw(130, "Node", {"media.class": "Stream/Input/Video", "application.name": "Firefox",
                         "application.process.binary": "firefox-esr", "application.process.id": "4321"}),
        pw(131, "Node", {"media.class": "Stream/Input/Video", "application.name": "Brave"}),
        pw(140, "Link", out_node=109, in_node=130),
        pw(141, "Link", out_node=120, in_node=131),         # a screen share, not a camera
    ]
    assert P.pw_camera_users(dump) == [{"app": "Firefox", "binary": "firefox-esr", "pid": 4321, "icon": ""}]
    import json
    assert P.pw_camera_users(json.dumps(dump)) == P.pw_camera_users(dump)
    assert P.pw_camera_users("not json") == [] and P.pw_camera_users([]) == []


# ----------------------------------------------------------------- names --
def desktop(folder, did, name, exe, icon=None, wmclass=None):
    lines = ["[Desktop Entry]", "Type=Application", "Name=%s" % name, "Exec=%s" % exe,
             "Icon=%s" % (icon or did)]
    if wmclass:
        lines.append("StartupWMClass=%s" % wmclass)
    (folder / (did + ".desktop")).write_text("\n".join(lines) + "\n")


@pytest.fixture
def namer(tmp_path, proc):
    from kiteshell import hang
    tasks = hang.load_tasks(TASKS)
    apps = tmp_path / "apps"
    apps.mkdir()
    desktop(apps, "brave-browser", "Brave Web Browser", "/usr/bin/brave-browser-stable %U", wmclass="brave-browser")
    desktop(apps, "kite-recorder", "Sound Recorder", "kite-recorder")
    desktop(apps, "kite-settings", "Settings", "kite-settings")
    desktop(apps, "kite-camera", "Camera", "kite-camera")
    desktop(apps, "com.spotify.Client", "Spotify", "/usr/bin/flatpak run com.spotify.Client")
    desktop(apps, "kite-terminal", "Terminal", "kite-terminal")
    make_proc(proc, 21055, "brave", ("/opt/brave.com/brave/brave", "--type=utility"),
              exe="/opt/brave.com/brave/brave")
    make_proc(proc, 900, "kite-camera", ("/usr/bin/python3", "/usr/lib/kite/apps/kite-camera"),
              exe="/usr/bin/python3.13")
    make_proc(proc, 3000, "spotify", ("/app/extra/share/spotify/spotify",), exe="/app/extra/share/spotify/spotify",
              cgroup="0::/user.slice/user-1000.slice/user@1000.service/app.slice/"
                     "app-flatpak-com.spotify.Client-3000.scope")
    make_proc(proc, 3100, "pw-record", ("pw-record", "x.wav"), exe="/usr/bin/pw-record",
              cgroup="0::/user.slice/user-1000.slice/user@1000.service/app.slice/"
                     "app-kite-kite\\x2dterminal-3090.scope")
    return P.Namer(tasks.AppIndex([str(apps)]), str(proc))


def test_names_come_from_the_desktop_files(namer):
    assert namer.name("Sound Recorder", "python3", 0) == {"name": "Sound Recorder", "icon": "kite-recorder"}
    assert namer.name("KiteOS Settings", "parec", 0)["name"] == "Settings"     # the input level meter
    # the taskbar's name, whatever the stream calls itself, in both signs
    assert namer.name("Brave", "brave", 21055) == {"name": "Brave Web Browser", "icon": "brave-browser"}
    assert namer.name("Chromium input", "brave", 21055)["name"] == "Brave Web Browser"
    assert namer.name(pid=21055, kind=P.CAMERA)["name"] == "Brave Web Browser"
    assert not namer.missed
    assert namer.name(pid=900, kind=P.CAMERA) == {"name": "Camera", "icon": "kite-camera"}
    assert namer.name("Spotify", "spotify", 3000)["icon"] == "com.spotify.Client"    # Flatpak's scope


def test_names_without_a_desktop_file(namer):
    assert namer.name("pw-record", "", 0) == {"name": "pw-record", "icon": P.FALLBACK_ICONS[P.MIC]}
    assert namer.missed                                  # Signs reads the .desktop files again later
    assert namer.name("", "", 0, kind=P.CAMERA) == {"name": P.UNKNOWN, "icon": P.FALLBACK_ICONS[P.CAMERA]}
    # a pid that is not the stream's own process here (a sandbox's number) is not used
    assert namer.name("Spotify", "spotify", 21055)["name"] == "Spotify"
    # a recorder run in a terminal the shell started: the terminal
    assert namer.name(pid=3100)["name"] == "pw-record"
    assert P.scope_app(3100, namer.proc) == "kite-terminal"


def test_one_entry_per_app(namer):
    users = [{"app": "Brave", "binary": "brave", "pid": 21055, "icon": ""},
             {"app": "Brave", "binary": "brave", "pid": 21055, "icon": ""},
             {"app": "Sound Recorder", "binary": "python3", "pid": 0, "icon": ""}]
    assert [u["name"] for u in P.name_users(namer, users, P.MIC)] == ["Brave Web Browser", "Sound Recorder"]


def test_namer_without_task_manager():
    n = P.Namer(None, "/nonexistent")
    assert n.name("Brave", "brave", 0) == {"name": "Brave", "icon": P.FALLBACK_ICONS[P.MIC]}


# ------------------------------------------------------- in the tray --
class FakeBox:
    def __init__(self):
        self.children = []
        self.visible = None

    def pack_start(self, widget, *_a):
        self.children.append(widget)

    def reorder_child(self, widget, position):
        self.children.remove(widget)
        self.children.insert(position, widget)

    def set_visible(self, on):
        self.visible = on


class FakeSign:
    def __init__(self, tray, kind="screen"):
        self.widget = "sign:" + kind
        self.kind = kind
        self.users = []
        self.size = None

    @property
    def on(self):
        return bool(self.users)

    def set_icon_size(self, px):
        self.size = px


def bare_tray():
    from kiteshell import tray as T
    t = T.Tray.__new__(T.Tray)
    t.order, t.items = [], {}
    t.inline, t.more, t.widget = FakeBox(), FakeBox(), FakeBox()
    t.chevron = types.SimpleNamespace(set_pixel_size=lambda px: None)
    t.icon_size = 16
    return T, t


def test_the_tray_puts_the_signs_after_the_screen_share_sign(monkeypatch):
    T, t = bare_tray()
    from kiteshell import castui, screenshare
    monkeypatch.setattr(castui, "Sign", lambda tray: FakeSign(tray, "cast"))      # casting, at the very front
    monkeypatch.setattr(screenshare, "Sign", lambda tray: FakeSign(tray, "screen"))
    monkeypatch.setattr(P, "Sign", FakeSign)
    started = []
    monkeypatch.setattr(P, "start_mic", lambda on_change: started.append("mic"))
    monkeypatch.setattr(P, "pcm_watch", lambda on_change: started.append("pcm"))
    monkeypatch.setattr(P, "camera_watch", lambda on_change: started.append("camera"))
    t.widget.pack_start("inline-icons")
    t.add_signs()
    assert t.widget.children == ["sign:cast", "sign:screen", "sign:microphone", "sign:camera", "inline-icons"]
    assert [s.kind for s in t.signs] == ["cast", "screen", P.MIC, P.CAMERA]
    assert started == ["mic", "pcm", "camera"]
    t.set_icon_size(24)                                  # Settings' taskbar size
    assert [s.size for s in t.signs] == [24, 24, 24, 24]


def test_the_signs_come_even_when_the_cast_and_screen_share_signs_cannot(monkeypatch):
    T, t = bare_tray()
    from kiteshell import castui, screenshare

    def broken(_tray):
        raise OSError("no runtime folder")
    monkeypatch.setattr(castui, "Sign", broken)
    monkeypatch.setattr(screenshare, "Sign", broken)
    monkeypatch.setattr(P, "Sign", FakeSign)
    for name in ("start_mic", "pcm_watch", "camera_watch"):
        monkeypatch.setattr(P, name, lambda on_change: None)
    t.add_signs()
    assert t.widget.children == ["sign:microphone", "sign:camera"]


def test_a_sign_alone_shows_the_tray():
    """relayout: the tray's box shows with no tray icons while any sign is
    on (screen share, microphone or camera), so it also goes to the tablet
    layout's status bar, which takes the whole box."""
    T, t = bare_tray()
    mic = FakeSign(None, P.MIC)
    t.signs = [FakeSign(None, "screen"), mic, FakeSign(None, P.CAMERA)]
    t.relayout()
    assert t.widget.visible is False
    mic.users = [{"name": "Brave"}]
    t.relayout()
    assert t.widget.visible is True


def test_the_mic_sign_joins_streams_and_alsa_devices(monkeypatch):
    monkeypatch.setattr(P, "Sign", FakeSign)
    for name in ("start_mic", "pcm_watch", "camera_watch"):
        monkeypatch.setattr(P, name, lambda on_change: None)
    tray = types.SimpleNamespace(widget=FakeBox())
    signs = P.Signs(tray)
    told = []
    signs.mic.set_users = told.append
    built = []

    class StubNamer:
        missed = False
        made = 0.0

        def name(self, app_name="", binary="", pid=0, icon="", kind=P.MIC):
            return {"name": app_name or "pid %d" % pid, "icon": ""}
    monkeypatch.setattr(P, "Namer", lambda index: built.append(1) or StubNamer())
    monkeypatch.setattr(P, "app_index", lambda: None)
    signs.on_mic_streams([{"app": "Brave", "binary": "brave", "pid": 9, "icon": ""}])
    signs.on_mic_devices([1700])
    assert [u["name"] for u in told[-1]] == ["Brave", "pid 1700"]
    signs.on_mic_streams([])
    signs.on_mic_devices([])
    signs.on_mic_streams([{"app": "Zoom", "binary": "zoom", "pid": 10, "icon": ""}])
    assert told[-2] == [] and built == [1]               # one namer for all the recordings


def test_the_signs_are_red_like_the_screen_share_sign():
    css = open(os.path.join(PKG, "usr", "share", "kite", "shell", "shell.css"), encoding="utf-8").read()
    assert "window.kite-panel button.privacy-sign image,\nwindow.kite-statusbar button.privacy-sign image" \
        " { color: #e0323b; }" in css
    assert ".kite-popup-card.kite-privacy" in css


def test_the_signs_have_their_icons():
    folder = os.path.join(PKG, "usr", "share", "icons", "KiteOS", "symbolic", "status")
    for icon in P.ICONS.values():
        assert os.path.isfile(os.path.join(folder, icon + ".svg")), icon


# -------------------------------------------------------- with a screen --
def gtk_or_skip():
    gi = pytest.importorskip("gi")
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk
    if Gdk.Display.get_default() is None:
        pytest.skip("no screen")


def gtk_tray():
    relayouts = []
    tray = types.SimpleNamespace(icon_size=16, relayout=lambda: relayouts.append(1), app=None)
    return tray, relayouts


def test_sign_tooltip_and_visibility_with_gtk():
    gtk_or_skip()
    tray, relayouts = gtk_tray()
    sign = P.Sign(tray, P.MIC)
    assert not sign.widget.get_visible() and not sign.on
    sign.set_users([{"name": "Brave Web Browser", "icon": "brave-browser"}, {"name": "Sound Recorder", "icon": ""}])
    assert sign.widget.get_visible() and sign.on and relayouts
    # wrapped as every shell tooltip is (kiteshell/tips.py)
    assert sign.widget.get_tooltip_text().replace("\n", " ") == \
        "Brave Web Browser and Sound Recorder are using your microphone"
    sign.set_users([])
    assert not sign.widget.get_visible()


def labels(widget):
    from gi.repository import Gtk
    out = []
    if isinstance(widget, Gtk.Label):
        out.append(widget.get_text())
    if isinstance(widget, Gtk.Container):
        for child in widget.get_children():
            out.extend(labels(child))
    return out


def test_the_card_lists_the_apps_and_follows_them():
    gtk_or_skip()
    tray, _r = gtk_tray()
    mic = P.Sign(tray, P.MIC)
    mic.set_users([{"name": "Brave Web Browser", "icon": "brave-browser"},
                   {"name": "Sound Recorder", "icon": "kite-recorder"}])
    card = P.card(mic)
    content = card.build()
    assert labels(content) == ["Microphone in use", "Brave Web Browser", "Sound Recorder", "Sound settings"]
    mic.set_users([{"name": "Sound Recorder", "icon": "kite-recorder"}])
    assert labels(content) == ["Microphone in use", "Sound Recorder", "Sound settings"]
    closed = []
    card.is_open = True
    card.close = lambda *a: closed.append(1)
    mic.set_users([])                                    # the last one stopped: the card goes
    assert closed == [1]
    camera = P.Sign(tray, P.CAMERA)
    camera.set_users([{"name": "Camera", "icon": "kite-camera"}])
    assert labels(P.card(camera).build()) == ["Camera in use", "Camera"]     # no settings link
