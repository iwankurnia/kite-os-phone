"""The signs that an app is using the microphone or the camera, as Windows 11
shows them: a red microphone and a red camera at the front of the tray,
beside "Your screen is being shared" (kiteshell/screenshare.py), while any app
records sound or has a camera open. Part of kite-shell.

    hover    "Brave Web Browser is using your microphone"
             "Brave Web Browser and Sound Recorder are using your microphone"
    click    a small card with the apps and their icons; the microphone's
             has "Sound settings" under them (Settings > Sound). Settings has
             no camera page, so the camera's card is the list alone.

An app is named as the taskbar names it: the Name of its .desktop file (found
by the stream's own name, its process, or the scope KiteOS or Flatpak started
it in), else the name the stream or the program gives itself. Both signs name
apps the same way.

The microphone, two ways:
  - a PulseAudio "source output" (PipeWire's pulse server shows every
    recording stream of PipeWire's own apps there too) that is not paused
    (corked) and records from a real source, not from a ".monitor" (what a
    sink plays: a screen recording's sound, Windows does not count it
    either). KiteOS's own sound filters are not apps: the microphone's noise
    reduction (kite-mic: its "kite.mic.capture" stream records the microphone
    whenever an app records from it) and the speaker and headphone filters
    (kitesettings.pactl.is_own_filter). Settings > Sound's input level meter
    is counted, as Windows counts its own Settings;
  - a program that opens an ALSA capture device itself (/dev/snd/pcmC*D*c),
    past PipeWire. PipeWire's own processes open those for every recording
    above and are left out.

The camera: a process has a V4L2 capture node (/dev/videoN that udev marks
":capture:"; not the metadata nodes beside them) open. PipeWire holds the
node for apps that use the camera through it (the camera portal): those apps
are the streams linked to a camera node in one `pw-dump`; when no stream is
linked (WirePlumber opens a camera for a few seconds to probe it at sign-in
or when it is plugged in) nothing is shown.

Devices are followed through inotify: the kernel reports every open and
close of a watched node by any process (IN_OPEN, IN_CLOSE_*; checked on a
character device on this kernel). After a burst of events settles (150 ms
after the last, and at most 1 s after the first) one look through
/proc/*/fd says who holds a node. A new holder is shown only when a second
look 300 ms later still finds it, so a program that only lists the cameras
(Brave opens every /dev/video* to do so) or asks one a short question never
lights the sign; one that lets go is taken off at once.

KiteOS's own looks at the room's light are not apps: the shell's auto
brightness runs `python3 .../kiteshell/camlight.py` (this very folder's)
and camlight runs v4l2-ctl. A process counts as one of those only when it is
the shell, a Python interpreter running exactly that camlight.py as a child
of the shell, or a v4l2-ctl whose parent is one of the two; a name or an
argument alone proves nothing. Facial recognition (Howdy at the lock screen,
the sign-in screen or a password prompt) shows no sign, as Windows shows
none for Windows Hello: it runs as root, whose open files the shell cannot
see in /proc, and such a holder is not guessed at.

Battery: nothing new runs while nothing records. The microphone's streams
come from the `pactl subscribe` the shell already runs for the volume
(kiteshell/media.py, watch_events); only recording streams, sources coming
or going and the server lead to a read (two short pactl runs). The devices
are one inotify descriptor (the capture nodes, /dev and /dev/snd for devices
plugged in later) that wakes the shell only when a node is opened or closed.
Timers run only after such an event, a few times, and stop. No polling.

    python3 -m kiteshell.privacy --test-print   follow both, printing every
                                                change, without the shell
"""
import ctypes
import json
import os
import re
import struct
import sys

MIC = "microphone"
CAMERA = "camera"
ICONS = {MIC: "kite-microphone-in-use-symbolic", CAMERA: "kite-camera-in-use-symbolic"}
TITLES = {MIC: "Microphone in use", CAMERA: "Camera in use"}
SOUND_SETTINGS = "Sound settings"
UNKNOWN = "An app"
FALLBACK_ICONS = {MIC: "audio-input-microphone-symbolic", CAMERA: "camera-web-symbolic"}

MIC_SETTLE_MS = 100     # a recording that starts is several events: one read after them
DEVICE_SETTLE_MS = 150  # a device's opens and closes: one look 150 ms after the last
CAP_MS = 1000           # ... and at most this long after the first of a burst
CONFIRM_MS = 300        # a new user is shown when a look this much later still finds it
RESCAN_MS = 1500        # a device node came: udev describes it and opens it up first
RESCAN_TRIES = 3        # a node that cannot be watched yet is tried again this often
SUBSCRIBE_EVENTS = {("new", "source"), ("remove", "source")}

# Recording streams of KiteOS's own that are an app's in all but name:
# the name the stream gives -> the .desktop Name to show.
OWN_STREAM_NAMES = {"KiteOS Settings": "Settings"}
# Programs that record for whoever runs them: their own name says nothing,
# the stream's application.name says more.
GENERIC_PROGRAMS = {"python3", "python", "sh", "bash", "dash", "parec", "pacat", "pw-record", "pw-cat",
                    "arecord", "gst-launch-1.0", "kite-apphost", "ffmpeg"}
INTERPRETERS = ("python", "perl", "ruby", "node", "sh", "bash", "dash")
PIPEWIRE = ("pipewire", "wireplumber", "pipewire-pulse")
# auto brightness's reader (kiteshell/autobright.py runs this very file)
CAMLIGHT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "camlight.py")

# inotify (linux/inotify.h)
IN_CLOSE_WRITE = 0x00000008
IN_CLOSE_NOWRITE = 0x00000010
IN_OPEN = 0x00000020
IN_CREATE = 0x00000100
IN_DELETE = 0x00000200
IN_Q_OVERFLOW = 0x00004000
IN_IGNORED = 0x00008000
IN_ONLYDIR = 0x01000000
NODE_MASK = IN_OPEN | IN_CLOSE_WRITE | IN_CLOSE_NOWRITE
DIR_MASK = IN_CREATE | IN_DELETE | IN_ONLYDIR
EVENT = struct.Struct("iIII")
VIDEO_NAME = re.compile(r"^video\d+$")
PCM_CAPTURE_NAME = re.compile(r"^pcmC\d+D\d+c$")


def log(text):
    print("kiteshell.privacy: %s" % text, flush=True)


# ------------------------------------------------------------- the words --
def join_names(names):
    """"Brave", "Brave and Zoom", "Brave, Zoom and Teams" (no comma before
    "and"); four or more: "Brave, Zoom and 2 other apps"."""
    names = [n for n in names if n]
    if not names:
        return ""
    if len(names) == 1:
        return names[0]
    if len(names) <= 3:
        return ", ".join(names[:-1]) + " and " + names[-1]
    rest = len(names) - 2
    return "%s, %s and %d other apps" % (names[0], names[1], rest)


def tip(names, kind):
    """The tooltip: "Brave is using your microphone", "Brave and Sound
    Recorder are using your camera"."""
    names = unique([n for n in names if n]) or [UNKNOWN]
    verb = "is" if len(names) == 1 else "are"
    return "%s %s using your %s" % (join_names(names), verb, kind)


def unique(items):
    out = []
    for item in items:
        if item not in out:
            out.append(item)
    return out


# ------------------------------------------------------------ microphone --
def parse_sources_short(text):
    """`pactl list sources short`: {index (str): name}."""
    out = {}
    for line in (text or "").splitlines():
        parts = line.split("\t")
        if len(parts) >= 2 and parts[0].strip().isdigit():
            out[parts[0].strip()] = parts[1].strip()
    return out


def recorders(outputs_text, sources_text):
    """Who records, from `LC_ALL=C pactl list source-outputs` and `pactl
    list sources short`: [{"index", "app", "binary", "pid", "icon"}] of the
    streams that are not paused, record from a real source (not a monitor)
    and are not one of KiteOS's own filters."""
    from kitesettings import pactl
    sources = parse_sources_short(sources_text)
    out = []
    for block in pactl._blocks(outputs_text):
        if block["kind"] != "Source Output" or block["corked"]:
            continue
        props = block["properties"]
        if pactl.is_own_filter(props.get("node.name"), props):
            continue
        source = sources.get(str(block.get("source") or "").strip(), "")
        if source.endswith(".monitor") or props.get("stream.capture.sink") == "true":
            continue
        if source and pactl.is_own_filter(source, {}) and not source.startswith("kite.mic.input"):
            continue            # the speaker's or headphones' filter: what plays, not a microphone
        try:
            pid = int(props.get("application.process.id") or 0)
        except ValueError:
            pid = 0
        out.append({"index": block["index"], "app": (props.get("application.name") or "").strip(),
                    "binary": (props.get("application.process.binary") or "").strip(),
                    "pid": pid, "icon": (props.get("application.icon_name") or "").strip()})
    return out


def mic_event_matters(event, facility):
    """Does a `pactl subscribe` event change who records? Recording streams
    and the server do; a source only when it comes or goes (its levels and
    state change all through a call)."""
    return facility in ("source-output", "server") or (event, facility) in SUBSCRIBE_EVENTS


MIC_SCRIPT = "pactl list source-outputs; printf '\\036'; pactl list sources short"


# ---------------------------------------------------------------- timing --
class Timers:
    """GLib's one-shot timers and clock; tests give their own with the
    same three methods."""

    def add(self, ms, fn):
        from gi.repository import GLib

        def once():
            fn()
            return False
        return GLib.timeout_add(max(0, int(ms)), once)

    def remove(self, tid):
        from gi.repository import GLib
        GLib.source_remove(tid)

    def now(self):
        from gi.repository import GLib
        return GLib.get_monotonic_time() // 1000


class Settle:
    """FN once a burst of pokes is over: SETTLE_MS after the last one, and
    no later than CAP_MS after the first."""

    def __init__(self, timers, settle_ms, cap_ms, fn):
        self.timers, self.settle_ms, self.cap_ms, self.fn = timers, settle_ms, cap_ms, fn
        self.tid = 0
        self.first = None

    def poke(self):
        now = self.timers.now()
        if self.first is None:
            self.first = now
        self.cancel(keep_first=True)
        wait = max(0, min(self.settle_ms, self.cap_ms - (now - self.first)))
        self.tid = self.timers.add(wait, self.fire)

    def fire(self):
        self.tid = 0
        self.first = None
        self.fn()

    def cancel(self, keep_first=False):
        if self.tid:
            self.timers.remove(self.tid)
            self.tid = 0
        if not keep_first:
            self.first = None


class Shown:
    """Who the sign shows. A user a look finds for the first time is shown
    only when a look CONFIRM_MS later still finds it (LOOK is asked for
    that one); one a look no longer finds goes at once. KEY(user) says when
    two are the same (a stream's number changes when an app reopens it);
    ON_CHANGE(users) hears every change."""

    def __init__(self, timers, look, on_change, confirm_ms=CONFIRM_MS, key=None):
        self.timers, self.look, self.on_change, self.confirm_ms = timers, look, on_change, confirm_ms
        self.key = key or (lambda user: user)
        self.users = []
        self.candidates = []            # [(key, first seen)]
        self.tid = 0

    def propose(self, users):
        now = self.timers.now()
        self.cancel()
        shown = [self.key(u) for u in self.users]
        keep, kept, pending = [], [], []
        for user in users:
            k = self.key(user)
            if k in kept or any(k == pk for pk, _t in pending):
                continue
            since = next((t for ck, t in self.candidates if ck == k), now)
            if k in shown or now - since >= self.confirm_ms:
                keep.append(user)
                kept.append(k)
            else:
                pending.append((k, since))
        self.candidates = pending
        if pending:
            wait = min(self.confirm_ms - (now - t) for _k, t in pending)
            self.tid = self.timers.add(max(1, wait), self.fire)
        self.tell(keep)

    def fire(self):
        self.tid = 0
        self.look()

    def cancel(self):
        if self.tid:
            self.timers.remove(self.tid)
            self.tid = 0

    def clear(self):
        self.cancel()
        self.candidates = []
        self.tell([])

    def tell(self, users):
        if users != self.users:
            self.users = list(users)
            self.on_change(list(users))


def stream_key(stream):
    """A recording stream as the sign tells them apart: its app, not its number."""
    return (stream.get("app"), stream.get("binary"), stream.get("pid"))


class MicWatch:
    """Which apps record, from the sound server's events. READ(done) reads
    MIC_SCRIPT's printout and calls done(text or None); ON_CHANGE(streams)
    gets the recordings (recorders()) when they change. TIMERS: Timers()."""

    def __init__(self, timers, read, on_change):
        self.read = read
        self.settle = Settle(timers, MIC_SETTLE_MS, CAP_MS, self.look)
        self.shown = Shown(timers, self.look, on_change, key=stream_key)
        self.reading = False
        self.again = False
        self.generation = 0             # a read started before the server went is not believed

    @property
    def streams(self):
        return self.shown.users

    def event(self, event, facility):
        if event == "gone" and facility == "server":
            self.generation += 1
            self.settle.cancel()
            self.again = False
            self.shown.clear()
            return
        if mic_event_matters(event, facility):
            self.settle.poke()

    def look(self):
        if self.reading:
            self.again = True
            return
        self.reading = True
        generation = self.generation
        self.read(lambda text: self.done(generation, text))

    def done(self, generation, text):
        self.reading = False
        if generation == self.generation:
            streams = []
            if text:
                outputs, _sep, sources = text.partition("\x1e")
                streams = recorders(outputs, sources)
            self.shown.propose(streams)
        if self.again:
            self.again = False
            self.look()


# --------------------------------------------------------------- devices --
def _read(path, binary=False):
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return None
    return data if binary else data.decode("utf-8", "replace")


def capture_nodes(dev="/dev", sysfs="/sys/class/video4linux", udev="/run/udev/data"):
    """/dev/videoN of every V4L2 node that captures pictures. udev's database
    says which do (ID_V4L_CAPABILITIES=:capture:); a node udev has not
    described yet is taken, so a camera is never missed."""
    out = []
    try:
        names = sorted(os.listdir(sysfs), key=lambda n: (len(n), n))
    except OSError:
        names = []
    for name in names:
        if not VIDEO_NAME.match(name):
            continue
        numbers = (_read(os.path.join(sysfs, name, "dev")) or "").strip()
        caps = None
        for line in (_read(os.path.join(udev, "c" + numbers)) or "").splitlines() if numbers else ():
            if line.startswith("E:ID_V4L_CAPABILITIES="):
                caps = line.split("=", 1)[1]
        if caps is not None and ":capture:" not in caps:
            continue
        out.append(os.path.join(dev, name))
    return out


def pcm_capture_nodes(snd="/dev/snd"):
    """/dev/snd/pcmC<card>D<device>c: every ALSA capture device."""
    try:
        names = sorted(os.listdir(snd))
    except OSError:
        return []
    return [os.path.join(snd, n) for n in names if PCM_CAPTURE_NAME.match(n)]


def pids(proc="/proc"):
    try:
        return sorted(int(n) for n in os.listdir(proc) if n.isdigit())
    except OSError:
        return []


def holders(nodes, proc="/proc"):
    """{pid: [nodes it has open]} of the processes whose open files can be
    read (the person's own); a root process's cannot. A node that was
    unplugged while open still counts ("/dev/video0 (deleted)")."""
    wanted = set(nodes)
    out = {}
    if not wanted:
        return out
    for pid in pids(proc):
        folder = os.path.join(proc, str(pid), "fd")
        try:
            fds = os.listdir(folder)
        except OSError:
            continue
        for fd in fds:
            try:
                target = os.readlink(os.path.join(folder, fd))
            except OSError:
                continue
            if target.endswith(" (deleted)"):
                target = target[:-len(" (deleted)")]
            if target in wanted:
                out.setdefault(pid, [])
                if target not in out[pid]:
                    out[pid].append(target)
    return out


def cmdline(pid, proc="/proc"):
    raw = _read(os.path.join(proc, str(pid), "cmdline"), binary=True)
    return [a.decode("utf-8", "replace") for a in (raw or b"").split(b"\0") if a]


def comm(pid, proc="/proc"):
    return (_read(os.path.join(proc, str(pid), "comm")) or "").strip()


def exe_name(pid, proc="/proc"):
    """The program file's name (/proc/PID/exe), which a process cannot
    choose as it can its argv; "" when it cannot be read."""
    try:
        return os.path.basename(os.readlink(os.path.join(proc, str(pid), "exe")).replace(" (deleted)", ""))
    except OSError:
        return ""


def parent(pid, proc="/proc"):
    stat = _read(os.path.join(proc, str(pid), "stat")) or ""
    try:
        return int(stat[stat.rfind(")") + 2:].split()[1])
    except (IndexError, ValueError):
        return 0


def is_camlight(pid, proc="/proc", shell_pid=None, script=None):
    """Is PID auto brightness's reading: a Python interpreter running
    exactly the shell's camlight.py, started by the shell?"""
    shell_pid = os.getpid() if shell_pid is None else shell_pid
    argv = cmdline(pid, proc)
    return (exe_name(pid, proc).startswith("python") and len(argv) >= 2 and argv[1] == (script or CAMLIGHT)
            and parent(pid, proc) == shell_pid)


def own_reader(pid, proc="/proc", shell_pid=None, script=None):
    """One of KiteOS's own looks at the room's light: the shell itself, its
    camlight.py, or a v4l2-ctl one of those two runs."""
    shell_pid = os.getpid() if shell_pid is None else shell_pid
    if pid == shell_pid or is_camlight(pid, proc, shell_pid, script):
        return True
    if exe_name(pid, proc) == "v4l2-ctl":
        up = parent(pid, proc)
        return up == shell_pid or is_camlight(up, proc, shell_pid, script)
    return False


def pipewire_holder(pid, proc="/proc"):
    return exe_name(pid, proc) in PIPEWIRE or comm(pid, proc) in PIPEWIRE


def pw_camera_users(dump):
    """The apps that take pictures from a camera through PipeWire, from
    `pw-dump`'s JSON (text or parsed): [{"app", "binary", "pid", "icon"}] of
    the nodes linked from a camera's node (device.api v4l2 or libcamera,
    or media.role Camera); not a screen share's."""
    if isinstance(dump, (str, bytes)):
        try:
            dump = json.loads(dump)
        except ValueError:
            return []
    nodes, links = {}, []
    for obj in dump if isinstance(dump, list) else []:
        kind = str(obj.get("type") or "")
        info = obj.get("info") or {}
        if kind.endswith(":Node"):
            nodes[obj.get("id")] = info.get("props") or {}
        elif kind.endswith(":Link"):
            links.append((info.get("output-node-id"), info.get("input-node-id")))

    def camera(props):
        return (str(props.get("media.class") or "").startswith("Video/Source")
                and (props.get("device.api") in ("v4l2", "libcamera") or props.get("media.role") == "Camera"))

    cams = {nid for nid, props in nodes.items() if camera(props)}
    out = []
    for src, dst in links:
        if src in cams and dst in nodes and dst not in cams:
            props = nodes[dst]
            try:
                pid = int(props.get("application.process.id") or props.get("pipewire.sec.pid") or 0)
            except ValueError:
                pid = 0
            user = {"app": str(props.get("application.name") or "").strip(),
                    "binary": str(props.get("application.process.binary") or "").strip(),
                    "pid": pid, "icon": str(props.get("application.icon_name") or "").strip()}
            if user not in out:
                out.append(user)
    return out


def parse_events(data):
    """inotify's bytes: [(wd, mask, name)]."""
    out = []
    i = 0
    while i + EVENT.size <= len(data):
        wd, mask, _cookie, length = EVENT.unpack_from(data, i)
        name = data[i + EVENT.size:i + EVENT.size + length].split(b"\0", 1)[0].decode("utf-8", "replace")
        out.append((wd, mask, name))
        i += EVENT.size + length
    return out


def camera_holders(nodes, proc="/proc", shell_pid=None, found=None, script=None):
    """(pids of the apps that hold a camera, whether PipeWire holds one):
    KiteOS's own light readings left out."""
    found = holders(nodes, proc) if found is None else found
    apps = [pid for pid in sorted(found) if not own_reader(pid, proc, shell_pid, script)]
    through = [pid for pid in apps if pipewire_holder(pid, proc)]
    return [pid for pid in apps if pid not in through], bool(through)


def pcm_holders(nodes, proc="/proc", found=None):
    """(pids of the programs that hold an ALSA capture device themselves,
    False): PipeWire's own processes, which hold it for every stream the
    sound server already lists, left out."""
    found = holders(nodes, proc) if found is None else found
    return [pid for pid in sorted(found) if not pipewire_holder(pid, proc)], False


# ----------------------------------------------------------------- names --
def program(pid, proc="/proc"):
    """What PID runs: the script for an interpreter, else the program (as
    Task Manager names it)."""
    try:
        exe = os.path.basename(os.readlink(os.path.join(proc, str(pid), "exe")).replace(" (deleted)", ""))
    except OSError:
        exe = ""
    argv = cmdline(pid, proc)
    if exe.startswith(INTERPRETERS) and len(argv) > 1:
        args = iter(argv[1:])
        for a in args:
            if a == "-c":                       # a program on the command line: the interpreter
                break
            if a == "-m":                       # python3 -m module
                return next(args, exe)
            if not a.startswith("-"):
                return os.path.basename(a)
    return exe or (os.path.basename(argv[0]) if argv else "") or comm(pid, proc)


def scope_app(pid, proc="/proc"):
    """The desktop id of the scope the app runs in, when KiteOS's shell
    (app-kite-<id>-<pid>.scope, kiteshell/appscope.py) or Flatpak
    (app-flatpak-<id>-<n>.scope) made it, else None."""
    text = _read(os.path.join(proc, str(pid), "cgroup")) or ""
    for line in text.splitlines():
        m = re.search(r"/app-(kite|flatpak)-(.+)-\d+\.scope(/|$)", line)
        if m:
            return re.sub(r"\\x([0-9a-fA-F]{2})", lambda x: chr(int(x.group(1), 16)), m.group(2))
    return None


def app_dirs():
    """The folders of .desktop files, the person's first, Flatpak's too."""
    data_home = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    dirs = [os.path.join(data_home, "applications"),
            os.path.join(data_home, "flatpak", "exports", "share", "applications")]
    for d in (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":"):
        if d:
            dirs.append(os.path.join(d, "applications"))
    dirs.append("/var/lib/flatpak/exports/share/applications")
    return unique(dirs)


_tasks = None


def app_index(dirs=None):
    """Task Manager's index of .desktop files (kite-tasks AppIndex), read
    now; None without Task Manager."""
    global _tasks
    if _tasks is None:
        from . import hang
        _tasks = hang.load_tasks() or False
    if not _tasks:
        return None
    try:
        return _tasks.AppIndex(dirs or app_dirs())
    except Exception as e:
        log("app index: %s" % e)
        return None


class Namer:
    """A user's name and icon: the Name and Icon of the app's .desktop file
    where one can be found (as the taskbar shows it), else what the stream
    or process says. INDEX: a kite-tasks
    AppIndex (or None); PROC: /proc."""

    def __init__(self, index, proc="/proc"):
        self.index = index
        self.proc = proc
        self.made = 0.0                 # when the index was read (Signs)
        self.missed = False             # an app was named without a .desktop file
        self.by_name = {}
        if index is not None:
            for _did, app in getattr(index, "ids", []):
                self.by_name.setdefault(app["name"].lower(), app)

    def _live_pid(self, pid, binary):
        """PID when it is the stream's process here, else 0: a Flatpak app
        gives its sandbox's own number, which is another process here."""
        if not pid or not os.path.isdir(os.path.join(self.proc, str(pid))):
            return 0
        if not binary:
            return pid
        try:
            exe = os.path.basename(os.readlink(os.path.join(self.proc, str(pid), "exe")))
        except OSError:
            exe = ""
        names = {comm(pid, self.proc), program(pid, self.proc), exe}
        return pid if binary in names or binary[:15] in names else 0

    def _from_pid(self, pid):
        if self.index is None or not pid:
            return None
        prog = program(pid, self.proc)
        if prog not in GENERIC_PROGRAMS:
            scoped = scope_app(pid, self.proc)
            if scoped:
                app = self.index.find_id(scoped)
                if app:
                    return app
        if prog in GENERIC_PROGRAMS:
            return None
        return self.index.find(prog, comm(pid, self.proc))

    def name(self, app_name="", binary="", pid=0, icon="", kind=MIC):
        """{"name", "icon"} for a stream or process."""
        app_name = OWN_STREAM_NAMES.get(app_name, app_name)
        found = self.by_name.get(app_name.lower()) if app_name else None
        if found is None:
            found = self._from_pid(self._live_pid(pid, binary))
        if found is None and self.index is not None and binary and binary not in GENERIC_PROGRAMS:
            found = self.index.find(binary, binary)
        if found is not None:                   # the taskbar's name for it
            return {"name": found["name"], "icon": found.get("icon") or icon or FALLBACK_ICONS[kind]}
        self.missed = True
        label = app_name or (program(pid, self.proc) if pid and os.path.isdir(os.path.join(self.proc, str(pid)))
                             else "") or binary or UNKNOWN
        return {"name": label, "icon": icon or FALLBACK_ICONS[kind]}


def name_users(namer, users, kind):
    """[{"name", "icon"}] for USERS (dicts with app/binary/pid/icon, or
    pids), one entry per app."""
    out = []
    for user in users:
        if isinstance(user, int):
            entry = namer.name(pid=user, kind=kind)
        else:
            entry = namer.name(user.get("app", ""), user.get("binary", ""), user.get("pid", 0),
                               user.get("icon", ""), kind)
        if entry["name"] not in [e["name"] for e in out]:
            out.append(entry)
    return out


# --------------------------------------------------- the watchers, in GLib --
class Inotify:
    """One inotify descriptor in the main loop; ON_EVENTS([(wd, mask,
    name)]) for what it reads. Nothing runs while it is silent."""

    def __init__(self, on_events):
        from gi.repository import GLib
        self.libc = ctypes.CDLL(None, use_errno=True)
        self.fd = self.libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
        if self.fd < 0:
            raise OSError(ctypes.get_errno(), "inotify_init1")
        self.on_events = on_events
        self.source = GLib.unix_fd_add_full(GLib.PRIORITY_DEFAULT, self.fd, GLib.IOCondition.IN, self.ready)

    def add(self, path, mask):
        wd = self.libc.inotify_add_watch(self.fd, os.fsencode(path), mask)
        return wd if wd >= 0 else None

    def remove(self, wd):
        self.libc.inotify_rm_watch(self.fd, wd)

    def ready(self, _fd, _condition):
        try:
            data = os.read(self.fd, 64 * 1024)
        except BlockingIOError:
            return True
        except OSError as e:
            log("inotify: %s" % e)
            return False
        self.on_events(parse_events(data))
        return True

    def close(self):
        from gi.repository import GLib
        if self.source:
            GLib.source_remove(self.source)
            self.source = 0
        if self.fd >= 0:
            os.close(self.fd)
            self.fd = -1


class DeviceWatch:
    """Device nodes followed through inotify, for one sign. NODES(): the
    paths to watch now; FOLDER, NAME: where new ones appear and what they
    are called; SCAN(paths): (pids of the users, whether PipeWire holds
    one); DUMP(done): `pw-dump`'s text to done(text), asked only when
    PipeWire holds a node (None: never asked). ON_CHANGE(users): pids, and
    PipeWire's users as dicts. TIMERS and INOTIFY (an object with add(path,
    mask) -> wd or None, and close()) are GLib's and the kernel's unless a
    test gives its own; it calls on_events itself."""

    def __init__(self, on_change, nodes, folder, name, scan, dump=None, timers=None, inotify=None):
        self.nodes, self.name, self.scan, self.dump = nodes, name, scan, dump
        self.timers = timers or Timers()
        self.settle = Settle(self.timers, DEVICE_SETTLE_MS, CAP_MS, self.look)
        self.shown = Shown(self.timers, self.look, on_change)
        self.watches = {}               # wd -> path
        self.inodes = {}                # path -> (st_dev, st_ino, st_rdev) of the node watched for it
        self.generation = 0             # a look's number: an answer to an older one is not believed
        self.rescan_tid = 0
        self.tries = 0
        self.inotify = inotify if inotify is not None else Inotify(self.on_events)
        self.dir_wd = self.inotify.add(folder, DIR_MASK) if os.path.isdir(folder) else None
        if self.watch_nodes():
            self.schedule_rescan()
        self.settle.poke()              # a device already in use when the shell starts

    @property
    def users(self):
        return self.shown.users

    def paths(self):
        return sorted(set(self.watches.values()))

    def watch_nodes(self):
        """Watch every node not watched yet, or that is a new node under an
        old name (a camera plugged in again while an app still holds the old
        one). True when one could not be watched (udev has not opened it up
        to the person yet)."""
        missed = False
        for node in self.nodes():
            try:
                st = os.stat(node)
            except OSError:
                continue
            ident = (st.st_dev, st.st_ino, st.st_rdev)
            if self.inodes.get(node) == ident:
                continue
            wd = self.inotify.add(node, NODE_MASK)
            if wd is None:
                missed = True
                continue
            self.watches[wd] = node
            self.inodes[node] = ident
        return missed

    def schedule_rescan(self):
        if not self.rescan_tid:
            self.rescan_tid = self.timers.add(RESCAN_MS, self.rescan)

    def rescan(self):
        self.rescan_tid = 0
        if self.watch_nodes() and self.tries < RESCAN_TRIES:
            self.tries += 1
            self.schedule_rescan()
        else:
            self.tries = 0
        self.settle.poke()

    def on_events(self, events):
        moved = False
        for wd, mask, name in events:
            if mask & IN_Q_OVERFLOW:
                moved = True
            elif wd == self.dir_wd and wd is not None:
                if self.name.match(name or ""):
                    self.schedule_rescan()
            elif wd in self.watches:
                if mask & IN_IGNORED:
                    node = self.watches.pop(wd)
                    if node not in self.watches.values():
                        self.inodes.pop(node, None)
                    self.schedule_rescan()
                moved = True
        if moved:
            self.settle.poke()

    def look(self):
        self.generation += 1
        generation = self.generation
        users, through = self.scan(self.paths())
        if through and self.dump is not None:
            self.dump(lambda text: self.dumped(generation, users, text))
        else:
            self.found(generation, users)

    def dumped(self, generation, users, text):
        if generation == self.generation:
            self.found(generation, list(users) + pw_camera_users(text or "[]"))

    def found(self, generation, users):
        if generation == self.generation:
            self.shown.propose(users)

    def close(self):
        self.settle.cancel()
        self.shown.cancel()
        if self.rescan_tid:
            self.timers.remove(self.rescan_tid)
            self.rescan_tid = 0
        self.generation += 1
        self.inotify.close()


def pw_dump(done):
    """`pw-dump` without waiting for it: done(its JSON text, or None)."""
    from gi.repository import Gio, GLib
    try:
        proc = Gio.Subprocess.new(["pw-dump"], Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
    except GLib.Error:
        done(None)
        return

    def finished(p, result):
        try:
            _ok, out, _err = p.communicate_utf8_finish(result)
        except GLib.Error:
            out = None
        done(out)

    proc.communicate_utf8_async(None, None, finished)


def camera_watch(on_change, shell_pid=None):
    """The cameras' watcher: KiteOS's own light readings left out,
    PipeWire's users asked of PipeWire."""
    shell_pid = os.getpid() if shell_pid is None else shell_pid
    return DeviceWatch(on_change, capture_nodes, "/dev", VIDEO_NAME,
                       lambda paths: camera_holders(paths, shell_pid=shell_pid), dump=pw_dump)


def pcm_watch(on_change):
    """ALSA capture devices opened past PipeWire."""
    return DeviceWatch(on_change, pcm_capture_nodes, "/dev/snd", PCM_CAPTURE_NAME, pcm_holders)


def start_mic(on_change):
    """The microphone's streams, from the volume's `pactl subscribe`.
    Returns (MicWatch, handle) or None without a sound server's tools."""
    import shutil
    from gi.repository import Gio, GLib
    from . import media
    if not shutil.which("pactl"):
        return None

    def read(done):
        launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
        launcher.setenv("LC_ALL", "C", True)
        try:
            proc = launcher.spawnv(["sh", "-c", MIC_SCRIPT])
        except GLib.Error:
            done(None)
            return

        def finished(p, result):
            try:
                ok, out, _err = p.communicate_finish(result)
                text = out.get_data().decode("utf-8", "replace") if ok and out is not None else None
            except GLib.Error:
                text = None
            done(text)

        proc.communicate_async(None, None, finished)

    watch = MicWatch(Timers(), read, on_change)
    handle = media.volume().watch_events(watch.event)
    watch.event("new", "server")          # what records now (the shell may start mid-call)
    return watch, handle


# ------------------------------------------------------------- the signs --
class Sign:
    """One sign in the tray: a red icon while USERS is not empty, its
    tooltip naming them, a card listing them on a click. TRAY:
    kiteshell.tray.Tray."""

    def __init__(self, tray, kind):
        from gi.repository import Gtk
        self.tray = tray
        self.kind = kind
        self.users = []                 # [{"name", "icon"}]
        self.widget = Gtk.Button()
        self.widget.set_valign(Gtk.Align.CENTER)
        self.widget.set_no_show_all(True)
        for cls in ("tray-item", "privacy-sign"):
            self.widget.get_style_context().add_class(cls)
        self.image = Gtk.Image.new_from_icon_name(ICONS[kind], Gtk.IconSize.MENU)
        self.image.set_pixel_size(tray.icon_size)
        self.widget.add(self.image)
        self.image.show()
        self.widget.connect("clicked", lambda b: card(self).toggle(b))
        self.card = None

    @property
    def on(self):
        return bool(self.users)

    def set_icon_size(self, px):
        self.image.set_pixel_size(px)

    def set_users(self, users):
        from . import popup
        if users == self.users:
            return
        self.users = users
        popup.set_tip(self.widget, tip([u["name"] for u in users], self.kind))
        self.widget.set_visible(bool(users))
        self.tray.relayout()
        if self.card is not None:
            self.card.refresh()
            if not users and self.card.is_open:
                self.card.close()


def card(sign):
    if sign.card is None:
        sign.card = _make_card(sign)
    return sign.card


def _make_card(sign):
    from gi.repository import Gtk, Pango
    from . import popup, tips

    class Card(popup.Popup):
        """The apps that use the microphone or the camera; for the
        microphone, a way to Settings > Sound."""
        name = "privacy"

        def __init__(self, app):
            super().__init__(app)
            self.rows = None

        def build(self):
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            title = Gtk.Label(label=TITLES[sign.kind], xalign=0)
            title.get_style_context().add_class("privacy-title")
            box.pack_start(title, False, False, 0)
            self.rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            self.rows.get_style_context().add_class("privacy-list")
            box.pack_start(self.rows, False, False, 0)
            if sign.kind == MIC:
                link = Gtk.Button()
                link.get_style_context().add_class("link-row")
                label = Gtk.Label(label=SOUND_SETTINGS, xalign=0)
                link.add(label)
                link.connect("clicked", lambda _b: self.open_sound())
                box.pack_start(link, False, False, 0)
            self.refresh()
            return box

        def refresh(self):
            if self.rows is None:
                return
            for child in self.rows.get_children():
                child.destroy()
            for user in sign.users:
                row = Gtk.Box(spacing=12)
                row.get_style_context().add_class("privacy-row")
                image = Gtk.Image.new_from_icon_name(user.get("icon") or FALLBACK_ICONS[sign.kind],
                                                     Gtk.IconSize.LARGE_TOOLBAR)
                image.set_pixel_size(24)
                row.pack_start(image, False, False, 0)
                label = Gtk.Label(label=user["name"], xalign=0)
                label.set_ellipsize(Pango.EllipsizeMode.END)
                label.set_max_width_chars(32)
                tips.when_cut(label, label)
                label.get_style_context().add_class("privacy-app")
                row.pack_start(label, True, True, 0)
                self.rows.pack_start(row, False, False, 0)
            self.rows.show_all()

        def shown(self):
            self.refresh()

        def open_sound(self):
            from . import quick
            self.close()
            quick.run(["kite-settings", "sound"])

    return Card(sign.tray.app)


class Signs:
    """The microphone's and the camera's signs in TRAY, after the screen's
    (screenshare.Sign), and their watchers. The names of the apps come from
    one Namer kept for the shell's life (made at the first recording); it
    reads the .desktop files again when an app could not be named and the
    last reading is over NAMER_AGE_S old (an app installed since)."""

    NAMER_AGE_S = 600

    def __init__(self, tray, position=1):
        self.tray = tray
        self.mic = Sign(tray, MIC)
        self.camera = Sign(tray, CAMERA)
        for offset, sign in enumerate((self.mic, self.camera)):
            tray.widget.pack_start(sign.widget, False, False, 0)
            tray.widget.reorder_child(sign.widget, position + offset)
        self.namer = None
        self.mic_streams = []
        self.mic_devices = []
        self.mic_watch = self.pcm_watch = self.camera_watch = None
        for attr, start in (("mic_watch", lambda: start_mic(self.on_mic_streams)),
                            ("pcm_watch", lambda: pcm_watch(self.on_mic_devices)),
                            ("camera_watch", lambda: camera_watch(self.on_camera))):
            try:
                setattr(self, attr, start())
            except Exception as e:
                log("%s: %s: %s" % (attr, type(e).__name__, e))

    def names(self, users, kind):
        import time
        if not users:
            return []
        now = time.monotonic()
        if self.namer is None or (self.namer.missed and now - self.namer.made > self.NAMER_AGE_S):
            self.namer = Namer(app_index())
            self.namer.made = now
        return name_users(self.namer, users, kind)

    def on_mic_streams(self, streams):
        self.mic_streams = streams
        self.mic.set_users(self.names(self.mic_streams + self.mic_devices, MIC))

    def on_mic_devices(self, pids_):
        self.mic_devices = pids_
        self.mic.set_users(self.names(self.mic_streams + self.mic_devices, MIC))

    def on_camera(self, users):
        self.camera.set_users(self.names(users, CAMERA))

    @property
    def signs(self):
        return [self.mic, self.camera]


# ------------------------------------------------------------- test print --
def test_print():
    """Follow the microphone and the camera without the shell; print each
    change (`python3 -m kiteshell.privacy --test-print`)."""
    import signal
    import time
    from gi.repository import GLib
    loop = GLib.MainLoop()
    namer = Namer(app_index())
    state = {MIC + "s": [], MIC + "d": []}

    def say(kind, users):
        named = name_users(namer, users, kind)
        print("%s %s: %s" % (time.strftime("%H:%M:%S"), kind,
                             tip([n["name"] for n in named], kind) if named else "not in use"), flush=True)

    def mic(part, users):
        state[MIC + part] = users
        say(MIC, state[MIC + "s"] + state[MIC + "d"])

    start_mic(lambda streams: mic("s", streams))
    pcm = pcm_watch(lambda users: mic("d", users))
    cam = camera_watch(lambda users: say(CAMERA, users))
    print("watching %s; Ctrl+C ends" % ", ".join(cam.paths() + pcm.paths() or ["nothing"]), flush=True)
    for signum in (signal.SIGINT, signal.SIGTERM):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signum, lambda *_a: loop.quit() or False)
    loop.run()
    cam.close()
    pcm.close()         # media's atexit stops its `pactl subscribe`


if __name__ == "__main__":
    if "--test-print" in sys.argv[1:]:
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        test_print()
    else:
        print(__doc__)
